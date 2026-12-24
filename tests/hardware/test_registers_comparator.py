# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Behavior of the comparator, measured with direct register accesses."""

from collections.abc import Iterator

import pytest
from conftest import CMPO
from evkit import Evkit
from logic_analyzer import LogicAnalyzer

pytestmark = [pytest.mark.drivers("comparator"), pytest.mark.registers]

CMP1, CMP_INT_SET, CMP_INT = 0x40060000, 0x40060020, 0x40060024
IRQ = 9
ENABLE, OUTPUT = 1 << 15, 1 << 14
FLAG = 1
RISING, BOTH = 0, 2
# About 0.6 V, between the voltages of the test
THRESHOLD = 8
LOW, HIGH = 100, 1200


@pytest.fixture
def comparator(comparator_evkit: Evkit, comparator_input: LogicAnalyzer) -> Iterator[Evkit]:
    comparator_evkit.disable_irq(IRQ)
    comparator_evkit.dac(THRESHOLD, loaded=False)
    control = comparator_evkit.read_register(CMP1) & ~OUTPUT
    yield comparator_evkit
    comparator_evkit.write_register(CMP1, control)
    comparator_evkit.write_register(CMP_INT_SET, RISING)
    comparator_evkit.write_register(CMP_INT, FLAG)
    comparator_evkit.dac(0)


def test_flag_without_interrupt(comparator: Evkit, comparator_input: LogicAnalyzer) -> None:
    """CMPO1_INT is also set while CMPO1_INT_EN is 0, and writing 1 clears it."""
    comparator.write_register(CMP_INT_SET, RISING)
    comparator_input.voltage(LOW)
    comparator.write_register(CMP_INT, FLAG)
    assert comparator.read_register(CMP_INT) == 0
    comparator_input.voltage(HIGH)
    assert comparator.read_register(CMP_INT) == FLAG
    comparator.write_register(CMP_INT, FLAG)
    assert comparator.read_register(CMP_INT) == 0


def test_disabled_output(comparator: Evkit, comparator_input: LogicAnalyzer) -> None:
    """A disabled comparator has a low output. Disabling it can therefore set CMPO1_INT."""
    comparator.write_register(CMP_INT_SET, BOTH)
    comparator_input.voltage(HIGH)
    comparator.write_register(CMP_INT, FLAG)
    control = comparator.read_register(CMP1)
    assert control & OUTPUT
    comparator_input.pull(CMPO, "up")
    assert comparator_input.read() >> CMPO & 1
    comparator.write_register(CMP1, control & ~(ENABLE | OUTPUT))
    assert comparator.read_register(CMP1) & OUTPUT == 0
    # The pull-up of the Nucleo would win against a high impedance
    assert comparator_input.read() >> CMPO & 1 == 0
    assert comparator.read_register(CMP_INT) == FLAG
