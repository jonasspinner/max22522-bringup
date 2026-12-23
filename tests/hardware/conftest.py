# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0

from collections.abc import Iterator
from pathlib import Path

import pytest
from evkit import Evkit
from logic_analyzer import LogicAnalyzer

DEVICES = "usb-STMicroelectronics_STLINK-V3_*-if02"

# (bank, pin) of the MAX22522 and the pin of port E it is connected to
BANK1 = {(1, 0): 9, (1, 1): 11, (1, 2): 13, (1, 3): 0, (1, 4): 14, (1, 5): 8, (1, 6): 7}
BANK2 = {(2, 0): 10, (2, 1): 4, (2, 2): 2, (2, 3): 5, (2, 4): 6}


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--analyzer", help="serial port of the logic analyzer")
    parser.addoption("--evkit", type=Path, help="build directory of apps/evkit_shell")
    parser.addoption("--bank2", action="store_true", help="bank 2 is connected")
    parser.addoption(
        "--disconnected",
        action="store_true",
        help="nothing is connected to port E, run the tests that drive all its pins",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "disconnected: drives all pins of port E")
    if config.getoption("--disconnected") and config.getoption("--evkit"):
        raise pytest.UsageError("--disconnected and --evkit exclude each other")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if not config.getoption("--disconnected"):
        for item in items:
            if item.get_closest_marker("disconnected"):
                item.add_marker(pytest.mark.skip(reason="needs --disconnected"))


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "wire" in metafunc.fixturenames:
        wires = BANK1 | (BANK2 if metafunc.config.getoption("--bank2") else {})
        metafunc.parametrize(
            "wire",
            [(*pin, port_pin) for pin, port_pin in wires.items()],
            ids=[f"GPIO{bank}_{pin}" for bank, pin in wires],
        )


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


@pytest.fixture(scope="session")
def evkit_session(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Evkit]:
    build_dir = request.config.getoption("--evkit")
    if build_dir is None:
        pytest.skip("needs --evkit")
    evkit = Evkit(build_dir, tmp_path_factory.mktemp("evkit"))
    yield evkit
    evkit.close()


@pytest.fixture
def evkit(evkit_session: Evkit, analyzer: LogicAnalyzer) -> Iterator[Evkit]:
    """MAX22522EVKIT, all pins are inputs before and after the test."""
    evkit_session.release()
    yield evkit_session
    evkit_session.release()
