# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check the ADC of the MAX22522 with its internal sources and with levels from the Nucleo."""

import cmath
import logging
import math
from collections.abc import Callable
from statistics import mean, pstdev

import pytest
from conftest import BANK1
from evkit import Evkit
from logic_analyzer import LogicAnalyzer

pytestmark = pytest.mark.drivers("adc")

logger = logging.getLogger(__name__)

# Values of zephyr/dt-bindings/adc/max22522-adc.h
BUF_GPIO1 = {3: 0x04, 4: 0x05, 5: 0x06, 6: 0x07}
BUF_AGND = 0x00
BUF_REF = 0x0F
REF = 0x13
ADN = 0x0

MILLIVOLTS = 1250 / 4096
# Limits of the data sheet for the internal voltage
REF_MIN, REF_MAX = 712, 725
DEFAULT_ACQUISITION_TIME = 10e-6


def test_settling(
    adc_evkit: Evkit, add_chart: Callable[..., None], add_value: Callable[..., None]
) -> None:
    """The reading depends on the acquisition time. After the default of 10 µs, it is settled."""
    times = [0, 10, 20, 30, 40, 50, 60, 80, 100, 120, 140, 160, 180, 200, 250, 300, 369, 450, 550]
    series = []
    for name, source in (("Through the buffer", BUF_REF), ("Without buffer", REF)):
        readings = {}
        for cycles in (*times, 5000):
            values, rate = adc_evkit.adc(source, cycles=cycles, count=32)
            readings[cycles / rate * 1e6] = mean(values) * MILLIVOLTS
        *points, (_, settled) = readings.items()
        series.append((name, points))
        key = "buffered" if source == BUF_REF else "unbuffered"
        add_value(f"{key}_without_delay", points[0][1], "mV")
        add_value(f"{key}_settled", settled, "mV")
        for time, voltage in points:
            if time >= DEFAULT_ACQUISITION_TIME * 1e6:
                assert voltage == pytest.approx(settled, abs=1)
        # Offset and gain errors of ADC and buffer
        assert REF_MIN - 12 < settled < REF_MAX + 12
    add_chart(
        "Reading of the internal reference after a measurement of AGND",
        "Acquisition time in \u00b5s",
        "Reading in mV",
        series,
        [("Data sheet minimum", REF_MIN), ("Data sheet maximum", REF_MAX)],
        [("Default of the driver", DEFAULT_ACQUISITION_TIME * 1e6)],
    )


def test_noise(
    adc_evkit: Evkit, add_chart: Callable[..., None], add_value: Callable[..., None]
) -> None:
    """Oversampling reduces the noise."""
    series = []
    noise = []
    for name, oversampling in (("1 sample", 0), ("Average of 32 samples", 5)):
        values, _ = adc_evkit.adc(BUF_REF, oversampling=oversampling, count=256)
        noise.append(pstdev(values))
        add_value(f"noise_{1 << oversampling}_samples", noise[-1], "LSB")
        series.append((name, [(n + 1, v * MILLIVOLTS) for n, v in enumerate(values)]))
    add_chart("Repeated readings of the internal reference", "Reading", "Voltage in mV", series)
    assert noise[0] < 4
    assert noise[1] < noise[0]


def test_sine(
    analog_evkit: Evkit,
    analyzer: LogicAnalyzer,
    add_chart: Callable[..., None],
    add_value: Callable[..., None],
) -> None:
    """Sampling with an interval of 1 ms records the sine that the Nucleo generates at ADN."""
    frequency, interval, periods = 20, 1000, 2
    count = 1000000 // interval // frequency
    analyzer.sine(600, 500, frequency)
    # Only differential readings can use ADN, so the readings are negative
    values, _ = analog_evkit.adc(BUF_AGND, ADN, count=periods * count, interval=interval)
    voltages = [-value * MILLIVOLTS for value in values]
    add_chart(
        f"Readings of a sine with {frequency} Hz",
        "Time in ms",
        "Voltage of ADN in mV",
        [("Readings", [(n * interval / 1000, v) for n, v in enumerate(voltages)])],
    )

    def fit(part: list[float]) -> complex:
        """Amplitude and phase over complete periods."""
        rotations = (cmath.exp(-2j * math.pi * n / count) for n in range(len(part)))
        return 2 * sum(v * r for v, r in zip(part, rotations, strict=True)) / len(part)

    # A different frequency shifts the phase from one period to the next
    shift = cmath.phase(fit(voltages[count:]) / fit(voltages[:count]))
    measured = frequency * (1 + shift / (2 * math.pi))
    sine, offset = fit(voltages), mean(voltages)
    errors = [
        v - offset - (sine * cmath.exp(2j * math.pi * n / count)).real
        for n, v in enumerate(voltages)
    ]
    add_value("frequency", measured, "Hz")
    add_value("amplitude", abs(sine), "mV")
    add_value("offset", offset, "mV")
    add_value("largest_deviation", max(map(abs, errors)), "mV")
    assert measured == pytest.approx(frequency, rel=0.01)
    assert abs(sine) == pytest.approx(500, rel=0.03)
    assert offset == pytest.approx(600, rel=0.03)
    # The Nucleo changes its output in steps
    assert max(map(abs, errors)) < 15


@pytest.mark.parametrize("pin", BUF_GPIO1, ids=lambda pin: f"GPIO1_{pin}")
def test_gpio_input(adc_evkit: Evkit, analyzer: LogicAnalyzer, pin: int) -> None:
    """Only the selected pin is measured. 3.3 V are above the range and give the maximum."""
    for level in (0, 1):
        for other in BUF_GPIO1:
            analyzer.pin(BANK1[1, other], str(level if other == pin else 1 - level))
        values, _ = adc_evkit.adc(BUF_GPIO1[pin], count=16)
        if level:
            assert min(values) == 4095
        else:
            assert max(values) * MILLIVOLTS < 12


def test_differential(
    analog_evkit: Evkit,
    analyzer: LogicAnalyzer,
    add_chart: Callable[..., None],
    add_value: Callable[..., None],
) -> None:
    """Differences of the internal sources and ADN, which the Nucleo sets and measures."""
    sources = (("AGND - ADN", BUF_AGND), ("Internal reference - ADN", REF))
    levels = [mean(analog_evkit.adc(source, count=32)[0]) * MILLIVOLTS for _, source in sources]
    errors: list[list[tuple[float, float]]] = [[], []]
    # Voltages on ADN above 1.8 V are not allowed
    for target in (*range(50, 1200, 50), *range(1300, 1800, 50)):
        voltage = analyzer.voltage(target)
        for (name, source), level, points in zip(sources, levels, errors, strict=True):
            values, _ = analog_evkit.adc(source, ADN, count=32)
            if level - voltage < -1260:
                assert set(values) == {-4096}
                continue
            points.append((voltage, mean(values) * MILLIVOLTS - (level - voltage)))
            logger.info("ADN %.1f mV, %s: error %.1f mV", voltage, name, points[-1][1])
    add_chart(
        "Error of differential readings",
        "Voltage on ADN in mV, measured by the Nucleo",
        "Error in mV",
        [(name, points) for (name, _), points in zip(sources, errors, strict=True)],
    )
    # Offset errors of ADC and buffer, and errors of the reference and of the Nucleo
    largest = max(abs(error) for points in errors for _, error in points)
    add_value("largest_error", largest, "mV")
    assert largest < 10
