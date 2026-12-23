# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0

from collections.abc import Iterator
from pathlib import Path

import pytest
from logic_analyzer import LogicAnalyzer

DEVICES = "usb-STMicroelectronics_STLINK-V3_*-if02"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--analyzer", help="serial port of the logic analyzer")


@pytest.fixture(scope="session")
def analyzer_session(request: pytest.FixtureRequest) -> Iterator[LogicAnalyzer]:
    port = request.config.getoption("--analyzer")
    if port is None:
        ports = sorted(Path("/dev/serial/by-id").glob(DEVICES))
        if len(ports) != 1:
            pytest.skip(f"{len(ports)} ST-LINK serial ports found, use --analyzer")
        port = str(ports[0])
    analyzer = LogicAnalyzer(port)
    yield analyzer
    analyzer.close()


@pytest.fixture
def analyzer(analyzer_session: LogicAnalyzer) -> Iterator[LogicAnalyzer]:
    """Logic analyzer, all pins are inputs before and after the test."""
    for pin in range(16):
        analyzer_session.pin(pin, "in")
    yield analyzer_session
    for pin in range(16):
        analyzer_session.pin(pin, "in")
