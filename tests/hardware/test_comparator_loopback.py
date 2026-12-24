# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Run the comparator loopback test of Zephyr without a wire from GPIO1_6 to CIP."""

from pathlib import Path

import pytest
from conftest import BANK1
from evkit import Target
from logic_analyzer import LogicAnalyzer

DRIVE = BANK1[1, 6]
DAC1_REG = 0x40060008
DAC1_EN = 0x8000


@pytest.mark.drivers("comparator")
def test_loopback(
    comparator_loopback: Path, comparator_input: LogicAnalyzer, tmp_path: Path
) -> None:
    """Run tests/drivers/comparator/gpio_loopback of Zephyr, the Nucleo connects GPIO1_6 to CIP."""
    comparator_input.follow(DRIVE, 1500)
    # The test has no threshold of its own
    target = Target(comparator_loopback, tmp_path, {DAC1_REG: DAC1_EN | 20})
    try:
        data = target.read(b"PROJECT EXECUTION ", 12) + target.read(b"\n", 2)
    finally:
        target.close()
    output = (target.console + data).decode(errors="replace").replace("\r", "")
    print(output)
    assert "PROJECT EXECUTION SUCCESSFUL" in output
