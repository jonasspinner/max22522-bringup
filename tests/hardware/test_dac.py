# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check the DAC of the MAX22522 with its ADC. DAC_OUT is connected to ADP and R3A."""

from collections.abc import Callable
from itertools import pairwise
from statistics import linear_regression, mean

import pytest
from evkit import Evkit
from logic_analyzer import LogicAnalyzer
from test_adc import MILLIVOLTS

pytestmark = pytest.mark.drivers("dac")

ADP = 0x10
ADN = 0x0
# Highest value without load, because of the limit of ADP
MAX_UNLOADED = 20
# Voltage on ADN, extends the range of the ADC to more than 1.8 V
OFFSET = 600


def measure(evkit: Evkit, value: int, loaded: bool, offset: float) -> float:
    """Return the output voltage in mV."""
    evkit.dac(value, loaded)
    # The source has a high resistance and needs a long time to settle
    return mean(evkit.adc(ADP, ADN, cycles=5000, count=32)[0]) * MILLIVOLTS + offset


def test_linearity(
    analog_evkit: Evkit,
    analyzer: LogicAnalyzer,
    add_chart: Callable[..., None],
    add_value: Callable[..., None],
) -> None:
    """Without load, the output is proportional to the value. V5A is the full scale."""
    offset = analyzer.voltage(OFFSET)
    values = range(MAX_UNLOADED + 1)
    voltages = [measure(analog_evkit, value, False, offset) for value in values]
    step, start = linear_regression(values, voltages)
    errors = [(voltage - start - step * n) / step for n, voltage in enumerate(voltages)]
    add_value("step", step, "mV")
    add_value("full_scale", step * 64, "mV")
    add_value("offset", start, "mV")
    add_value("largest_deviation", max(map(abs, errors)), "steps")
    add_chart(
        "Output of the DAC without load",
        "Value of the DAC",
        "Voltage in mV",
        [
            ("Measured", list(enumerate(voltages))),
            ("Ideal with V5A = 5 V", [(n, n * 5000 / 64) for n in values]),
        ],
    )
    add_chart(
        "Deviation of the output from a straight line",
        "Value of the DAC",
        "Deviation in steps",
        [("Without load", list(zip(values, errors, strict=True)))],
    )
    # Limits of the data sheet for the linearity and V5
    assert max(map(abs, errors)) < 0.35
    assert 4500 < step * 64 < 5500
    assert abs(start) < 10


def test_all_values(
    analog_evkit: Evkit,
    analyzer: LogicAnalyzer,
    add_chart: Callable[..., None],
    add_value: Callable[..., None],
) -> None:
    """R3 as load limits the voltage, so that all values can be set. The curve is not linear."""
    offset = analyzer.voltage(OFFSET)
    loaded = [measure(analog_evkit, value, True, offset) for value in range(64)]
    analog_evkit.dac(0)
    unloaded = [measure(analog_evkit, n, False, offset) for n in range(MAX_UNLOADED + 1)]
    add_chart(
        "Output of the DAC",
        "Value of the DAC",
        "Voltage in mV",
        [("With R3 as load", list(enumerate(loaded))), ("No load", list(enumerate(unloaded)))],
    )
    for value in (5, 10, 20):
        add_value(f"unloaded_{value}", unloaded[value], "mV")
        add_value(f"loaded_{value}", loaded[value], "mV")
    add_value("loaded_63", loaded[63], "mV")
    # The resistance of the output is not constant, a few steps are about -4 mV
    assert all(after > before - 10 for before, after in pairwise(loaded))
    # Every bit changes the output
    assert all(loaded[n + 4] > loaded[n] + 10 for n in range(60))
    assert loaded[0] < 10
    assert 1000 < loaded[63] < 1800
