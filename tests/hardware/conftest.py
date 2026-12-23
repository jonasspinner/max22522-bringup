# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0

from collections.abc import Generator, Iterator
from datetime import datetime
from pathlib import Path

import pytest
from evkit import Evkit
from i2c_decoder import decode
from logic_analyzer import Capture, LogicAnalyzer
from recorder import Record, Recorder, describe_firmware

RECORDER = pytest.StashKey[Recorder]()
RECORD = pytest.StashKey[Record]()
REPORT = pytest.StashKey[Path]()

DEVICES = "usb-STMicroelectronics_STLINK-V3_*-if02"

# (bank, pin) of the MAX22522 and the pin of port E it is connected to
BANK1 = {(1, 0): 9, (1, 1): 11, (1, 2): 13, (1, 3): 0, (1, 4): 14, (1, 5): 8, (1, 6): 7}
SCL, SDA = BANK1[1, 1], BANK1[1, 2]
BANK2 = {(2, 0): 10, (2, 1): 4, (2, 2): 2, (2, 3): 5, (2, 4): 6}


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--analyzer", help="serial port of the logic analyzer")
    parser.addoption("--evkit", type=Path, help="build directory of apps/evkit_shell")
    parser.addoption(
        "--ztest",
        type=Path,
        action="append",
        default=[],
        help="build directory of a Zephyr test for the MAX22522, can be repeated",
    )
    parser.addoption("--note", default="", help="describe the setup or purpose in the report")
    parser.addoption(
        "--i2c",
        type=Path,
        action="append",
        default=[],
        help="build directory of apps/evkit_shell with i2c.conf, can be repeated",
    )
    parser.addoption(
        "--spi",
        type=Path,
        action="append",
        default=[],
        help="build directory of apps/evkit_shell with spi.conf, can be repeated",
    )
    parser.addoption(
        "--loopback", type=Path, help="build directory of tests/drivers/spi/spi_loopback of Zephyr"
    )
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
    recorder = Recorder("Hardware tests", config.getoption("--note"))
    builds = [config.getoption("--evkit"), config.getoption("--loopback")]
    for option in ("--ztest", "--i2c", "--spi"):
        builds += config.getoption(option)
    for build_dir in filter(None, builds):
        if not (build_dir / "zephyr" / "zephyr.elf").exists():
            raise pytest.UsageError(f"no zephyr.elf in {build_dir}")
        recorder.setup[f"Program {build_dir.name}"] = describe_firmware(build_dir)
    config.stash[RECORDER] = recorder


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if call.when == "setup" and not report.skipped:
        item.config.stash[RECORDER].records.append(get_record(item))
    record = get_record(item)
    record.seconds += report.duration
    if report.failed:
        record.outcome = "failed"
        record.message += report.longreprtext
    elif report.skipped:
        record.outcome = "skipped"
    record.log = "\n".join(text for name, text in report.sections if "log" in name).strip()
    return report


def pytest_sessionfinish(session: pytest.Session) -> None:
    recorder = session.config.stash.get(RECORDER, None)
    if recorder is not None and any(r.outcome != "skipped" for r in recorder.records):
        session.config.stash[REPORT] = recorder.save()


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    if REPORT in config.stash:
        terminalreporter.write_line(f"Report: {config.stash[REPORT]}")


def get_record(item: pytest.Item) -> Record:
    if RECORD not in item.stash:
        function = getattr(item, "function", None)
        description = " ".join((getattr(function, "__doc__", None) or "").split())
        start = datetime.now().strftime("%H:%M:%S")
        item.stash[RECORD] = Record(item.name, description, start)
    return item.stash[RECORD]


def name_pins(config: pytest.Config, mask: int) -> dict[int, str]:
    wires: dict[int, str] = {}
    if any(config.getoption(option) for option in ("--evkit", "--i2c", "--spi")):
        bank2 = config.getoption("--bank2") or config.getoption("--spi")
        connected = BANK1 | (BANK2 if bank2 else {})
        wires = {port_pin: f"GPIO{bank}_{pin}, " for (bank, pin), port_pin in connected.items()}
    return {pin: f"{wires.get(pin, '')}PE{pin}" for pin in range(16) if mask >> pin & 1}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if not config.getoption("--disconnected"):
        for item in items:
            if item.get_closest_marker("disconnected"):
                item.add_marker(pytest.mark.skip(reason="needs --disconnected"))


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "ztest" in metafunc.fixturenames:
        builds = metafunc.config.getoption("--ztest")
        metafunc.parametrize("ztest", builds, ids=[build_dir.name for build_dir in builds])
    for bus in ("i2c", "spi"):
        if f"{bus}_evkit" in metafunc.fixturenames:
            builds = metafunc.config.getoption(f"--{bus}")
            ids = [build_dir.name for build_dir in builds]
            metafunc.parametrize(f"{bus}_evkit", builds, ids=ids, indirect=True, scope="module")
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
def analyzer(
    request: pytest.FixtureRequest, analyzer_session: LogicAnalyzer
) -> Iterator[LogicAnalyzer]:
    """Logic analyzer, all pins are inputs before and after the test."""

    def store(capture: Capture, mask: int) -> None:
        recorder = request.config.stash[RECORDER]
        record = get_record(request.node)
        title = f"Capture {len(record.waveforms) + 1}"
        notes = None
        if analyzer_session.decoder is not None:
            notes = analyzer_session.decoder(capture)
        elif mask == 1 << SCL | 1 << SDA:
            notes = decode(capture, SCL, SDA)
        recorder.add_capture(record, title, capture, name_pins(request.config, mask), notes)

    analyzer_session.on_capture = store
    for pin in range(16):
        analyzer_session.pin(pin, "in")
    yield analyzer_session
    for pin in range(16):
        analyzer_session.pin(pin, "in")
    analyzer_session.on_capture = None
    analyzer_session.decoder = None


# Not for the whole session, because other tests load their own programs
@pytest.fixture(scope="module")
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


@pytest.fixture(scope="module")
def i2c_evkit(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Evkit]:
    evkit = Evkit(request.param, tmp_path_factory.mktemp("evkit"))
    yield evkit
    evkit.close()


@pytest.fixture(scope="module")
def spi_evkit(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Evkit]:
    evkit = Evkit(request.param, tmp_path_factory.mktemp("evkit"))
    yield evkit
    evkit.close()


@pytest.fixture
def loopback(request: pytest.FixtureRequest) -> Path:
    build_dir = request.config.getoption("--loopback")
    if build_dir is None:
        pytest.skip("needs --loopback")
    return Path(build_dir)
