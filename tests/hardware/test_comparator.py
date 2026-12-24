# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check the comparator of the MAX22522. The DAC sets the threshold, the Nucleo the input."""

import logging
from collections.abc import Callable
from statistics import mean

import pytest
from conftest import BANK1, CMPO
from evkit import Evkit
from logic_analyzer import LogicAnalyzer
from test_adc import MILLIVOLTS

pytestmark = pytest.mark.drivers("comparator")

logger = logging.getLogger(__name__)

ADP = 0x10
ADN = 0x0
# Voltage on ADN, which extends the range of the ADC
OFFSET = 600
# Lowest output voltage of the Nucleo
MIN_VOLTAGE = 20

DRIVE, HANDLER = BANK1[1, 6], BANK1[1, 0]
# Limits of the data sheet for the offset, plus errors of the ADC and the Nucleo
MAX_OFFSET = 20 + 10
WINDOW = 80


def find_threshold(
    evkit: Evkit, analyzer: LogicAnalyzer, expected: float, rising: bool
) -> float | None:
    """Return the input voltage at which the output changes, always coming from the same side."""
    start = max(round(expected) + (-WINDOW if rising else WINDOW), MIN_VOLTAGE)
    # Distances from the start without and with a change of the output
    before, after = 0, 2 * WINDOW
    voltage = None
    changed = True
    while after - before > 1:
        distance = (before + after) // 2
        # The output has to change back, otherwise the hysteresis has an effect
        if changed:
            analyzer.voltage(start)
            if evkit.comparator() == int(rising):
                return None
        measured = analyzer.voltage(start + distance if rising else start - distance)
        changed = evkit.comparator() == int(rising)
        if changed:
            after, voltage = distance, measured
        else:
            before = distance
    return voltage


def test_threshold(
    comparator_evkit: Evkit,
    comparator_input: LogicAnalyzer,
    add_chart: Callable[..., None],
    add_value: Callable[..., None],
) -> None:
    """The output changes when the input crosses the voltage from the DAC."""
    rising: list[tuple[float, float]] = []
    falling: list[tuple[float, float]] = []
    # The values that are possible without a load
    for value in range(1, 21):
        comparator_evkit.dac(value, loaded=False)
        offset = comparator_input.voltage(OFFSET)
        readings, _ = comparator_evkit.adc(ADP, ADN, cycles=5000, count=32)
        threshold = mean(readings) * MILLIVOLTS + offset
        for points, direction in ((rising, True), (falling, False)):
            voltage = find_threshold(comparator_evkit, comparator_input, threshold, direction)
            assert voltage is not None
            points.append((threshold, voltage - threshold))
        logger.info(
            "Threshold %.1f mV: rising %+.1f mV, falling %+.1f mV",
            threshold,
            rising[-1][1],
            falling[-1][1],
        )
    comparator_evkit.dac(0)
    add_chart(
        "Input voltage at which the output changes",
        "Voltage from the DAC in mV",
        "Difference to the voltage from the DAC in mV",
        [("Rising input", rising), ("Falling input", falling)],
    )
    hysteresis = mean(r[1] - f[1] for r, f in zip(rising, falling, strict=True))
    offsets = [abs(r[1] + f[1]) / 2 for r, f in zip(rising, falling, strict=True)]
    add_value("hysteresis", hysteresis, "mV")
    add_value("largest_offset", max(offsets), "mV")
    add_value("highest_threshold", rising[-1][0], "mV")
    # Typically 25 mV in the data sheet and 37 mV in the reference manual
    if "adi,hysteresis;" in (comparator_evkit.build_dir / "zephyr" / "zephyr.dts").read_text():
        assert 15 < hysteresis < 60
    else:
        assert abs(hysteresis) < 15
    assert max(offsets) < MAX_OFFSET


@pytest.mark.parametrize("edge", ["rise", "fall", "both"])
def test_interrupt(
    comparator_evkit: Evkit,
    comparator_input: LogicAnalyzer,
    edge: str,
    add_value: Callable[..., None],
) -> None:
    """GPIO1_6 drives the input through the Nucleo. The handler copies the output to GPIO1_0."""
    pulses = 5
    comparator_evkit.dac(8, loaded=False)
    comparator_evkit.configure(1, 6, "o0")
    comparator_input.follow(DRIVE, 1500)
    comparator_evkit.comparator_start(edge)
    mask = 1 << DRIVE | 1 << CMPO | 1 << HANDLER
    capture = comparator_input.capture_during(
        lambda: comparator_evkit.send(f"evkit square 1 6 100 {pulses}"),
        10e6,
        30000,
        mask,
        (DRIVE, "rise", 1000),
    )
    comparator_evkit.wait()
    count = comparator_evkit.comparator_stop()
    add_value("interrupts", count)
    assert count == (2 * pulses if edge == "both" else pulses)
    # The recording starts with the first rising edge, so only the falling edges are complete
    ends = capture.edges(DRIVE, 0)
    assert len(ends) == len(capture.edges(CMPO, 0)) == len(capture.edges(CMPO, 1)) == pulses
    if edge == "both":
        handled = capture.edges(HANDLER, 0)
        assert len(handled) == pulses
        delays = [(b - a) / capture.rate * 1e6 for a, b in zip(ends, handled, strict=True)]
        add_value("longest_delay_of_handler", max(delays), "us")
        assert 0 < min(delays) and max(delays) < 30
    comparator_evkit.dac(0)
