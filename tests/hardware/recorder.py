# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Write a report about a test run, with the recorded signals."""

import csv
import hashlib
import html
import json
import re
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import mean, median, pstdev
from typing import Any

from logic_analyzer import Capture

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[2]
RESULTS = HERE.parents[1] / "test-results"


@dataclass
class Waveform:
    title: str
    vcd: str
    rate: float
    samples: int
    # Name, level at the start and sample index of every edge
    lanes: list[tuple[str, int, list[int]]]
    # First sample, last sample and text, for example a decoded byte
    notes: list[tuple[int, int, str]] = field(default_factory=list)


@dataclass
class Chart:
    """Measured values, for example voltages, over any quantity."""

    title: str
    csv: str
    x_label: str
    y_label: str
    # Name and points of up to two series
    series: list[tuple[str, list[tuple[float, float]]]]
    # Name and value of horizontal and vertical reference lines
    y_marks: list[tuple[str, float]] = field(default_factory=list)
    x_marks: list[tuple[str, float]] = field(default_factory=list)


@dataclass
class Value:
    """A single result of a measurement."""

    name: str
    value: float | str
    unit: str = ""


@dataclass
class Case:
    """Result of a single case of a Zephyr test."""

    name: str
    outcome: str
    description: str = ""


@dataclass
class Record:
    name: str
    description: str
    start: str
    # File and function of the test
    module: str = ""
    function: str = ""
    # Build directory of the program for the MAX22522, and more options of pytest that are needed
    program: str = ""
    options: list[str] = field(default_factory=list)
    # The test accesses registers directly, without the driver
    registers: bool = False
    seconds: float = 0
    outcome: str = "passed"
    message: str = ""
    log: str = ""
    # Zephyr driver classes that the test focuses on, for example "spi"
    drivers: list[str] = field(default_factory=list)
    values: list[Value] = field(default_factory=list)
    cases: list[Case] = field(default_factory=list)
    waveforms: list[Waveform] = field(default_factory=list)
    charts: list[Chart] = field(default_factory=list)


def run_git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repository), *arguments], capture_output=True, text=True, check=False
    )
    return result.stdout.rstrip()


def describe_program(build_dir: Path, option: str) -> dict[str, Any]:
    """Return what is needed to build the program again, without the path of the user."""
    cache = (build_dir / "CMakeCache.txt").read_text()
    match = re.search(r"^APPLICATION_SOURCE_DIR:PATH=(.+)$", cache, re.MULTILINE)
    source = Path(match[1]).relative_to(WORKSPACE) if match else Path()
    arguments = [
        f"-D{name}={value.replace(f'{WORKSPACE}/', '')}"
        for name, value in re.findall(
            r"^(EXTRA_CONF_FILE|EXTRA_DTC_OVERLAY_FILE):\w+=(.+)$", cache, re.MULTILINE
        )
    ]
    arguments += [
        f"-D{name}={value}"
        for name, value in re.findall(r"^CLI_(CONFIG_\w+):INTERNAL=(.+)$", cache, re.MULTILINE)
    ]
    elf = build_dir / "zephyr" / "zephyr.elf"
    return {
        "option": option,
        "source": str(source),
        "arguments": arguments,
        "sha256": hashlib.sha256(elf.read_bytes()).hexdigest(),
    }


def describe_signal(waveform: Waveform) -> dict[str, Any]:
    """The file and the decoded bytes, whose times have the unit of the file."""
    notes = [
        [*(round(index / waveform.rate * 1e12) for index in (first, last)), text]
        for first, last, text in waveform.notes
    ]
    return {"title": waveform.title, "vcd": waveform.vcd} | ({"notes": notes} if notes else {})


class Recorder:
    def __init__(self, title: str, note: str = "", results: Path = RESULTS) -> None:
        self.title = title
        self.start = datetime.now().astimezone()
        self.directory = results / self.start.strftime("%Y-%m-%d_%H-%M-%S")
        self.setup = {"Started": self.start.isoformat(" ", "seconds")}
        if note:
            self.setup["Note"] = note
        self.patches: dict[str, str] = {}
        self.commits: dict[str, str] = {}
        # The tree stays the same if only commit messages change
        self.trees: dict[str, str] = {}
        self.programs: dict[str, dict[str, Any]] = {}
        for repository in (WORKSPACE / "max22522-bringup", WORKSPACE / "zephyr"):
            commit = run_git(repository, "log", "-1", "--format=%h %s")
            self.commits[repository.name] = run_git(repository, "rev-parse", "HEAD")
            self.trees[repository.name] = run_git(repository, "rev-parse", "HEAD^{tree}")
            changed = run_git(repository, "status", "--short").splitlines()
            if changed:
                commit += f" + {len(changed)} uncommitted files"
                self.patches[f"{repository.name}.patch"] = (
                    "\n".join(f"# {line}" for line in changed)
                    + "\n"
                    + run_git(repository, "diff", "HEAD")
                    + "\n"
                )
            self.setup[repository.name] = commit
        self.records: list[Record] = []

    def add_program(self, build_dir: Path, option: str) -> None:
        program = describe_program(build_dir, option)
        self.programs[build_dir.name] = program
        self.setup[f"Program {build_dir.name}"] = f"SHA-256 {program['sha256'][:16]}"

    def add_capture(
        self,
        record: Record,
        title: str,
        capture: Capture,
        names: dict[int, str],
        notes: list[tuple[int, int, str]] | None = None,
    ) -> None:
        """Store a capture as VCD file and for the report."""
        self.directory.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^\w.-]+", "_", f"{record.name}_{len(record.waveforms) + 1}").strip("_")
        capture.write_vcd(self.directory / f"{slug}.vcd", names)
        lanes = []
        for pin, name in names.items():
            levels = capture.levels(pin)
            lanes.append((name, levels[0][1], [index for index, _ in levels[1:]]))
        record.waveforms.append(
            Waveform(title, f"{slug}.vcd", capture.rate, capture.samples, lanes, notes or [])
        )

    def add_chart(
        self,
        record: Record,
        title: str,
        x_label: str,
        y_label: str,
        series: list[tuple[str, list[tuple[float, float]]]],
        y_marks: list[tuple[str, float]] | None = None,
        x_marks: list[tuple[str, float]] | None = None,
    ) -> None:
        """Store measured values as CSV file and for the report."""
        self.directory.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^\w.-]+", "_", f"{record.name}_chart_{len(record.charts) + 1}").strip("_")
        with (self.directory / f"{slug}.csv").open("w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["Series", x_label, y_label])
            writer.writerows((name, x, y) for name, points in series for x, y in points)
        record.charts.append(
            Chart(title, f"{slug}.csv", x_label, y_label, series, y_marks or [], x_marks or [])
        )

    def save(self) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        for name, patch in self.patches.items():
            (self.directory / name).write_text(patch)
        results = {
            "title": self.title,
            "setup": self.setup,
            "commits": self.commits,
            "trees": self.trees,
            "modified": sorted(self.patches),
            "programs": self.programs,
            "records": [
                {k: v for k, v in asdict(record).items() if k not in ("waveforms", "charts")}
                | {"signals": [describe_signal(w) for w in record.waveforms]}
                | {
                    "charts": [
                        {k: v for k, v in asdict(chart).items() if k != "series"}
                        for chart in record.charts
                    ]
                }
                for record in self.records
            ],
        }
        (self.directory / "results.json").write_text(json.dumps(results, indent=1) + "\n")
        report = self.directory / "index.html"
        report.write_text(self._render())
        write_index(self.directory.parent)
        return report

    def _render(self) -> str:
        waveforms = [w for record in self.records for w in record.waveforms]
        charts = [c for record in self.records for c in record.charts]
        data = json.dumps(
            {"waveforms": [asdict(w) for w in waveforms], "charts": [asdict(c) for c in charts]}
        ).replace("<", "\\u003c")
        setup = "".join(
            f"<tr><th>{html.escape(k)}</th><td>{html.escape(v)}</td></tr>"
            for k, v in self.setup.items()
        )
        body = []
        number = chart_number = 0
        for record in self.records:
            plots = ""
            for chart in record.charts:
                plots += render_chart(chart, chart_number)
                chart_number += 1
            for waveform in record.waveforms:
                plots += render_waveform(waveform, number)
                number += 1
            plots = render_values(record.values) + plots
            message = f"<pre>{html.escape(record.message)}</pre>" if record.message else ""
            log = ""
            if record.log:
                log = (
                    f"<details><summary>Log</summary><pre>{html.escape(record.log)}</pre></details>"
                )
            is_open = " open" if record.outcome in ("failed", "interrupted") else ""
            body.append(
                f"<details class=test{is_open}><summary>{badge(record.outcome)}"
                f"<span class=name>{html.escape(record.name)}</span>{render_tags(record.drivers)}"
                f"<span class=time>{'plots, ' if plots else ''}{record.start}, "
                f"{record.seconds:.2f} s</span></summary><div class=body>"
                f"<p>{html.escape(record.description)}</p>{message}{plots}{log}</div></details>"
            )
        page = (HERE / "report.html").read_text()
        for key, value in (
            ("TITLE", html.escape(self.title)),
            ("SUMMARY", summarize([r.outcome for r in self.records])),
            ("SETUP", setup),
            ("RECORDS", "\n".join(body)),
            ("DATA", data),
        ):
            page = page.replace(f"<!--{key}-->", value)
        return page


def badge(outcome: str) -> str:
    symbol = {
        "passed": "\u2713",
        "failed": "\u2717",
        "interrupted": "\u2717",
        "observed": "\u2022",
    }.get(outcome, "\u2013")
    return f"<span class='badge {outcome}'>{symbol} {outcome}</span>"


def render_tags(names: list[str]) -> str:
    tags = "".join(f"<span class=tag>{html.escape(name)}</span>" for name in names)
    return f"<span class=tags>{tags}</span>" if tags else ""


def render_values(values: list[Value]) -> str:
    if not values:
        return ""
    rows = "".join(
        f"<tr><td>{html.escape(v.name)}</td>"
        f"<td>{html.escape(f'{format_value(v.value)} {v.unit}'.strip())}</td></tr>"
        for v in values
    )
    return f"<table><tr><th>Measured</th><th>Value</th></tr>{rows}</table>"


def format_value(value: float | str) -> str:
    return value if isinstance(value, str) else f"{value:.4g}"


def summarize(outcomes: list[str]) -> str:
    return ", ".join(f"{outcomes.count(o)} {o}" for o in dict.fromkeys(sorted(outcomes)))


def render_waveform(waveform: Waveform, number: int) -> str:
    """The table has the numbers of the plot, which the script of the page draws."""
    rows = ""
    for name, _, edges in waveform.lanes:
        periods = [b - a for a, b in zip(edges, edges[2:], strict=False)]
        if periods:
            microseconds = [p / waveform.rate * 1e6 for p in (min(periods), max(periods))]
            typical = median(periods) / waveform.rate * 1e6
            period = f"{typical:.4g} \u00b5s ({microseconds[0]:.4g} to {microseconds[1]:.4g})"
        else:
            period = "\u2013"
        rows += f"<tr><td>{html.escape(name)}</td><td>{len(edges)}</td><td>{period}</td></tr>"
    return (
        f"<figure><figcaption>{html.escape(waveform.title)}, "
        f"{waveform.rate / 1e6:.4g} MHz sampling rate, "
        f"<a href='{html.escape(waveform.vcd)}'>VCD file</a></figcaption>"
        f"<div class=plot data-number={number}></div>"
        "<table><tr><th>Signal</th><th>Edges</th><th>Period, median (range)</th></tr>"
        f"{rows}</table></figure>"
    )


def render_chart(chart: Chart, number: int) -> str:
    """The script of the page draws the chart. The table only has short series completely."""
    rows = ""
    for name, points in chart.series:
        values = [y for _, y in points]
        numbers = f"{min(values):.2f}</td><td>{max(values):.2f}</td><td>{mean(values):.2f}"
        rows += (
            f"<tr><td>{html.escape(name)}</td><td>{len(points)}</td><td>{numbers}</td>"
            f"<td>{pstdev(values):.2f}</td></tr>"
        )
    unit = html.escape(chart.y_label)
    table = (
        f"<table><tr><th>{unit}</th><th>Points</th><th>Minimum</th><th>Maximum</th><th>Mean</th>"
        f"<th>Standard deviation</th></tr>{rows}</table>"
    )
    if max(len(points) for _, points in chart.series) <= 60:
        columns = [dict(points) for _, points in chart.series]
        head = "".join(f"<th>{html.escape(name)}</th>" for name, _ in chart.series)
        rows = ""
        for x in sorted(set().union(*columns)):
            cells = "".join(
                f"<td>{column[x]:.2f}</td>" if x in column else "<td></td>" for column in columns
            )
            rows += f"<tr><td>{x:.4g}</td>{cells}</tr>"
        table = (
            f"<details><summary>Values, {unit}</summary><table>"
            f"<tr><th>{html.escape(chart.x_label)}</th>{head}</tr>{rows}</table></details>"
        )
    return (
        f"<figure><figcaption>{html.escape(chart.title)}, "
        f"<a href='{html.escape(chart.csv)}'>CSV file</a></figcaption>"
        f"<div class=chart data-number={number}></div>{table}</figure>"
    )


def write_index(results: Path) -> None:
    """List all runs, the latest first."""
    rows = ""
    for path in sorted(results.glob("*/results.json"), reverse=True):
        run: dict[str, Any] = json.loads(path.read_text())
        outcomes = [record["outcome"] for record in run["records"]]
        state = (
            "failed"
            if "failed" in outcomes
            else "interrupted"
            if "interrupted" in outcomes
            else "passed"
            if "passed" in outcomes
            else "observed"
        )
        # Older runs have no drivers
        drivers = {
            driver
            for record in run["records"]
            if record["outcome"] != "skipped"
            for driver in record.get("drivers", [])
        }
        rows += (
            f"<tr><td><a href='{path.parent.name}/index.html'>{path.parent.name}</a></td>"
            f"<td>{badge(state)}</td><td>{summarize(outcomes)}</td>"
            f"<td>{render_tags(sorted(drivers))}</td>"
            f"<td>{html.escape(run['title'])}</td>"
            f"<td>{html.escape(run['setup'].get('Note', ''))}</td></tr>"
        )
    page = (HERE / "report.html").read_text()
    head = "<tr><th>Run</th><th>Result</th><th>Tests</th><th>Drivers</th><th>Title</th><th>Note</th></tr>"
    for key, value in (
        ("TITLE", "Hardware test runs"),
        ("SUMMARY", ""),
        ("SETUP", head + rows),
        ("RECORDS", ""),
        ("DATA", '{"waveforms": [], "charts": []}'),
    ):
        page = page.replace(f"<!--{key}-->", value)
    (results / "index.html").write_text(page)
