# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0

import re
from collections.abc import Callable, Generator, Iterator
from datetime import datetime
from functools import partial
from pathlib import Path

import pytest
import yaml
from evkit import Evkit
from i2c_decoder import decode
from logic_analyzer import Capture, LogicAnalyzer
from recorder import WORKSPACE, Record, Recorder, Value

RECORDER = pytest.StashKey[Recorder]()
RECORD = pytest.StashKey[Record]()
REPORT = pytest.StashKey[Path]()

DEVICES = "usb-STMicroelectronics_STLINK-V3_*-if02"

# (bank, pin) of the MAX22522 and the pin of port E it is connected to
BANK1 = {(1, 0): 9, (1, 1): 11, (1, 2): 13, (1, 3): 0, (1, 4): 14, (1, 5): 8, (1, 6): 7}
SCL, SDA = BANK1[1, 1], BANK1[1, 2]
PWM = BANK1[1, 3]
# Output of the comparator, through 10 kOhm
CMPO = 15
BANK2 = {(2, 0): 10, (2, 1): 4, (2, 2): 2, (2, 3): 5, (2, 4): 6}

# Names of the signals in the report, in the order of the plot
SIGNALS = {
    "i2c_evkit": {SCL: "SCL", SDA: "SDA"},
    "comparator_evkit": {
        BANK1[1, 6]: "Input",
        CMPO: "CMPO",
        BANK1[1, 0]: "Handler",
    },
    "comparator_loopback": {BANK1[1, 6]: "Input", CMPO: "CMPO"},
    "pwm_evkit": {PWM: "PWM"},
    "watchdog_evkit": {BANK1[1, 0]: "Running", BANK1[1, 4]: "Feed"},
    "spi_evkit": {
        BANK2[2, 0]: "CS (GPIO)",
        BANK2[2, 1]: "CS0",
        BANK2[2, 2]: "SCLK",
        BANK2[2, 4]: "MOSI",
        BANK2[2, 3]: "MISO",
    },
}


# Fixtures with a program for the MAX22522, and the option with its build directory
PROGRAMS = {
    "evkit_session": "--evkit",
    "i2c_evkit": "--i2c",
    "spi_evkit": "--spi",
    "pwm_evkit": "--pwm",
    "adc_evkit": "--adc",
    "comparator_evkit": "--comparator",
    "watchdog_evkit": "--watchdog",
    "loopback": "--loopback",
    "comparator_loopback": "--comparator-loopback",
    "ztest": "--ztest",
}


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
    parser.addoption("--adc", type=Path, help="build directory of apps/evkit_shell with adc.conf")
    parser.addoption(
        "--comparator",
        type=Path,
        action="append",
        default=[],
        help="build directory of apps/evkit_shell with comparator.conf, can be repeated",
    )
    parser.addoption(
        "--comparator-loopback",
        type=Path,
        help="build directory of tests/drivers/comparator/gpio_loopback of Zephyr",
    )
    parser.addoption("--pwm", type=Path, help="build directory of apps/evkit_shell with pwm.conf")
    parser.addoption(
        "--loopback", type=Path, help="build directory of tests/drivers/spi/spi_loopback of Zephyr"
    )
    parser.addoption(
        "--watchdog", type=Path, help="build directory of apps/evkit_shell with watchdog.conf"
    )
    parser.addoption("--bank2", action="store_true", help="bank 2 is connected")
    parser.addoption(
        "--analog",
        action="store_true",
        help="DAC_OUT is connected to ADP, R3A and CIN, and PA5 of the Nucleo to ADN and CIP",
    )
    parser.addoption(
        "--disconnected",
        action="store_true",
        help="nothing is connected to port E, run the tests that drive all its pins",
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "disconnected: drives all pins of port E")
    config.addinivalue_line("markers", "drivers(*names): driver classes the test focuses on")
    config.addinivalue_line("markers", "registers: checks the hardware without the driver")
    if config.getoption("--disconnected") and config.getoption("--evkit"):
        raise pytest.UsageError("--disconnected and --evkit exclude each other")
    recorder = Recorder("Hardware tests", config.getoption("--note"))
    for option in dict.fromkeys(PROGRAMS.values()):
        value = config.getoption(option)
        for build_dir in value if isinstance(value, list) else filter(None, [value]):
            if not (build_dir / "zephyr" / "zephyr.elf").exists():
                raise pytest.UsageError(f"no zephyr.elf in {build_dir}")
            recorder.add_program(build_dir, option)
    config.stash[RECORDER] = recorder


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if call.when == "setup" and not report.skipped:
        # Stays like this if the run is aborted before the test ends
        get_record(item).outcome = "interrupted"
        item.config.stash[RECORDER].records.append(get_record(item))
    record = get_record(item)
    if call.when == "call" and report.passed:
        record.outcome = "passed"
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
        marker = item.get_closest_marker("drivers")
        drivers = list(marker.args) if marker else []
        fixtures = getattr(item, "fixturenames", [])
        item.stash[RECORD] = Record(
            item.name,
            description,
            start,
            module=item.path.name,
            function=getattr(item, "originalname", item.name),
            program=get_program(item),
            options=["--analog"] * bool({"analog_evkit", "comparator_input"} & set(fixtures))
            + ["--bank2"] * (item.name.startswith("test_") and "GPIO2" in item.name),
            registers=item.get_closest_marker("registers") is not None,
            drivers=drivers,
        )
    return item.stash[RECORD]


def get_program(item: pytest.Item) -> str:
    """The name of the build directory that the test uses."""
    parameters = getattr(getattr(item, "callspec", None), "params", {})
    for fixture, option in PROGRAMS.items():
        if fixture in getattr(item, "fixturenames", []):
            build_dir = parameters.get(fixture) or item.config.getoption(option)
            return build_dir.name if isinstance(build_dir, Path) else ""
    return ""


def get_drivers(build_dir: Path) -> list[str]:
    """The tags of a Zephyr test that are names of driver classes."""
    cache = (build_dir / "CMakeCache.txt").read_text()
    match = re.search(r"^APPLICATION_SOURCE_DIR:PATH=(.+)$", cache, re.MULTILINE)
    tags: set[str] = set()
    for name in ("tests.yaml", "testcase.yaml"):
        path = Path(match[1]) / name if match else None
        if path is None or not path.exists():
            continue
        content = yaml.safe_load(path.read_text())
        for entry in (content.get("common", {}), *content["tests"].values()):
            value = entry.get("tags", [])
            tags.update(value.split() if isinstance(value, str) else value)
    return sorted(tag for tag in tags if (WORKSPACE / "zephyr" / "drivers" / tag).is_dir())


def name_pins(config: pytest.Config, mask: int, signals: dict[int, str]) -> dict[int, str]:
    wires: dict[int, str] = {}
    programs = ("--evkit", "--i2c", "--spi", "--comparator", "--comparator-loopback")
    if any(config.getoption(option) for option in (*programs, "--pwm", "--adc", "--watchdog")):
        bank2 = config.getoption("--bank2") or config.getoption("--spi")
        connected = BANK1 | (BANK2 if bank2 else {})
        wires = {port_pin: f"GPIO{bank}_{pin}, " for (bank, pin), port_pin in connected.items()}
    pins = [*signals, *(pin for pin in range(16) if pin not in signals)]
    return {
        pin: f"{signals[pin] + ', ' if pin in signals else ''}{wires.get(pin, '')}PE{pin}"
        for pin in pins
        if mask >> pin & 1
    }


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if not config.getoption("--disconnected"):
        for item in items:
            if item.get_closest_marker("disconnected"):
                item.add_marker(pytest.mark.skip(reason="needs --disconnected"))


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "ztest" in metafunc.fixturenames:
        builds = metafunc.config.getoption("--ztest")
        parameters = [
            pytest.param(
                build_dir, id=build_dir.name, marks=pytest.mark.drivers(*get_drivers(build_dir))
            )
            for build_dir in builds
        ]
        metafunc.parametrize("ztest", parameters)
    for name in ("i2c", "spi", "comparator"):
        if f"{name}_evkit" in metafunc.fixturenames:
            builds = metafunc.config.getoption(f"--{name}")
            ids = [build_dir.name for build_dir in builds]
            metafunc.parametrize(f"{name}_evkit", builds, ids=ids, indirect=True, scope="module")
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
            title += ", bytes are MOSI and MISO"
        elif mask == 1 << SCL | 1 << SDA:
            notes = decode(capture, SCL, SDA)
        signals = {}
        for fixture, names in SIGNALS.items():
            if fixture in request.fixturenames:
                signals = names
        pins = name_pins(request.config, mask, signals)
        recorder.add_capture(record, title, capture, pins, notes)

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


@pytest.fixture(scope="module")
def comparator_evkit(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Evkit]:
    evkit = Evkit(request.param, tmp_path_factory.mktemp("evkit"))
    yield evkit
    evkit.close()


@pytest.fixture(scope="module")
def pwm_evkit(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Evkit]:
    build_dir = request.config.getoption("--pwm")
    if build_dir is None:
        pytest.skip("needs --pwm")
    evkit = Evkit(build_dir, tmp_path_factory.mktemp("evkit"))
    yield evkit
    evkit.close()


@pytest.fixture(scope="module")
def adc_evkit(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Evkit]:
    build_dir = request.config.getoption("--adc")
    if build_dir is None:
        pytest.skip("needs --adc")
    evkit = Evkit(build_dir, tmp_path_factory.mktemp("evkit"))
    yield evkit
    evkit.close()


@pytest.fixture(scope="module")
def watchdog_evkit(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Evkit]:
    build_dir = request.config.getoption("--watchdog")
    if build_dir is None:
        pytest.skip("needs --watchdog")
    evkit = Evkit(build_dir, tmp_path_factory.mktemp("evkit"))
    yield evkit
    evkit.close()


@pytest.fixture
def analog_evkit(
    request: pytest.FixtureRequest, adc_evkit: Evkit, analyzer: LogicAnalyzer
) -> Iterator[Evkit]:
    """MAX22522EVKIT with the analog wires. The DAC and the voltage of the Nucleo are off after."""
    if not request.config.getoption("--analog"):
        pytest.skip("needs --analog")
    adc_evkit.dac(0)
    yield adc_evkit
    adc_evkit.dac(0)
    analyzer.voltage(None)


@pytest.fixture
def comparator_input(
    request: pytest.FixtureRequest, analyzer: LogicAnalyzer
) -> Iterator[LogicAnalyzer]:
    """The Nucleo, connected to the input CIP. Its voltage is off after the test."""
    if not request.config.getoption("--analog"):
        pytest.skip("needs --analog")
    yield analyzer
    analyzer.voltage(None)


@pytest.fixture
def comparator_loopback(request: pytest.FixtureRequest) -> Path:
    build_dir = request.config.getoption("--comparator-loopback")
    if build_dir is None:
        pytest.skip("needs --comparator-loopback")
    return Path(build_dir)


@pytest.fixture
def add_chart(request: pytest.FixtureRequest) -> Callable[..., None]:
    """Add a chart to the report, with the arguments of Recorder.add_chart() after the record."""
    return partial(request.config.stash[RECORDER].add_chart, get_record(request.node))


@pytest.fixture
def add_value(request: pytest.FixtureRequest) -> Callable[..., None]:
    """Add a measured value to the report, with the arguments of Value."""

    def add(name: str, value: float | str, unit: str = "") -> None:
        get_record(request.node).values.append(Value(name, value, unit))

    return add


@pytest.fixture
def add_cases(request: pytest.FixtureRequest) -> Callable[..., None]:
    """Add the results of the cases of a Zephyr test to the report."""
    return get_record(request.node).cases.extend


@pytest.fixture
def loopback(request: pytest.FixtureRequest) -> Path:
    build_dir = request.config.getoption("--loopback")
    if build_dir is None:
        pytest.skip("needs --loopback")
    return Path(build_dir)
