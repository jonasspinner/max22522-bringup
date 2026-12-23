# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Run the SPI loopback test of Zephyr without a wire between MOSI and MISO."""

from pathlib import Path

import pytest
from evkit import Target
from logic_analyzer import LogicAnalyzer


@pytest.mark.drivers("spi")
def test_loopback(loopback: Path, analyzer: LogicAnalyzer, tmp_path: Path) -> None:
    """Run tests/drivers/spi/spi_loopback of Zephyr, the Nucleo connects MOSI to MISO."""
    output: list[str] = []

    def run() -> None:
        target = Target(loopback, tmp_path)
        try:
            data = target.read(b"PROJECT EXECUTION ", 12) + target.read(b"\n", 2)
        finally:
            target.close()
        output.append((target.console + data).decode(errors="replace").replace("\r", ""))

    analyzer.command("loopback 12000", timeout=20, during=run)
    print(output[0])
    assert "PROJECT EXECUTION SUCCESSFUL" in output[0]
