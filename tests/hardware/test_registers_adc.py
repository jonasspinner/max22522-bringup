# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Behavior of the ADC, measured with direct register accesses."""

from collections.abc import Callable

import pytest
from conftest import BANK1
from evkit import Evkit
from logic_analyzer import LogicAnalyzer
from test_adc import MILLIVOLTS

pytestmark = [pytest.mark.drivers("adc"), pytest.mark.registers]

BASE = 0x40050000
CONV, DATA, INT, AVERAGE = BASE, BASE + 0x04, BASE + 0x14, BASE + 0x20
IRQ = 2

EN_TSENSE, START, SOFTWARE = 1 << 24, 1 << 15, 1 << 9
# Positive input through the buffer, negative input
BUFFER, AGND, ADN = 2 << 6, 2 << 4, 0
CLIP = 1 << 15
CONV_INT = 1 << 2


def convert(evkit: Evkit, inputs: int) -> int:
    """Return ADC_DATA for the average of 32 samples, which settle for 1000 cycles."""
    evkit.disable_irq(IRQ)
    evkit.write_register(CONV, 0)
    evkit.write_register(AVERAGE, 1000 << 3 | 5)
    evkit.write_register(CONV, START | SOFTWARE | inputs)
    data = evkit.read_register(DATA)
    evkit.write_register(CONV, 0)
    return data


def test_range(adc_evkit: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]) -> None:
    """A voltage far above the range gives a value above 4096 and sets ADC_CONV_CLIP."""
    analyzer.pin(BANK1[1, 3], "1")
    data = convert(adc_evkit, BUFFER | AGND | 0x4)
    add_value("maximum", data & 0x1FFF)
    add_value("maximum_voltage", (data & 0x1FFF) * MILLIVOLTS, "mV")
    assert data & CLIP
    assert 4096 < data & 0x1FFF < 8191


def test_negative_value(
    analog_evkit: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]
) -> None:
    """Negative values are two's complement numbers with the sign in bit 13."""
    voltage = analyzer.voltage(600)
    data = convert(analog_evkit, BUFFER | ADN | 0x0)
    add_value("data", f"{data:#06x}")
    add_value("applied", -voltage, "mV")
    add_value("twos_complement", ((data & 0x3FFF) - 0x4000) * MILLIVOLTS, "mV")
    add_value("sign_and_magnitude", -(data & 0x1FFF) * MILLIVOLTS, "mV")
    assert data >> 13 & 1
    assert ((data & 0x3FFF) - 0x4000) * MILLIVOLTS == pytest.approx(-voltage, abs=15)


def test_temperature_enable(adc_evkit: Evkit, add_value: Callable[..., None]) -> None:
    """The temperature sensor only gives its voltage with ADC_EN_TSENSE."""
    enabled = (convert(adc_evkit, EN_TSENSE | BUFFER | AGND | 0xE) & 0x1FFF) * MILLIVOLTS
    data = convert(adc_evkit, BUFFER | AGND | 0xE)
    add_value("enabled", enabled, "mV")
    add_value("disabled", (data & 0x1FFF) * MILLIVOLTS, "mV")
    assert 545 < enabled < 700
    assert not 545 < (data & 0x1FFF) * MILLIVOLTS < 700


@pytest.mark.parametrize(("mode", "edge"), [(0b010, None), (0b011, None), (0b100, "both")])
def test_trigger_edge(
    adc_evkit: Evkit,
    analyzer: LogicAnalyzer,
    mode: int,
    edge: str | None,
    add_value: Callable[..., None],
) -> None:
    """Edges at GPIO1_0 that start a conversion."""
    adc_evkit.disable_irq(IRQ)
    pin = BANK1[1, 0]
    analyzer.pin(pin, "0")
    adc_evkit.write_register(CONV, 0)
    adc_evkit.write_register(AVERAGE, 0)
    adc_evkit.write_register(CONV, mode << 9 | BUFFER | AGND | 0xF)
    edges = []
    for name, level in (("rising", "1"), ("falling", "0")):
        adc_evkit.write_register(INT, CONV_INT)
        assert adc_evkit.read_register(INT) & CONV_INT == 0
        analyzer.pin(pin, level)
        if adc_evkit.read_register(INT) & CONV_INT:
            edges.append(name)
    adc_evkit.write_register(CONV, 0)
    add_value("edges", " and ".join(edges) or "none")
    assert len(edges) == (2 if edge == "both" else 1)
