# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Show the evidence of the directory evidence/ in the documentation.

Nothing about a result is written in the documentation itself. It only refers to the evidence:

- ``:test:`test_spi.test_signals``` links to a test. The name can contain the parameters,
  ``test_spi.test_signals[shell_spi-0]``, and wildcards.
- ``:case:`adc.test_async``` links to a case of a program that runs on the chip.
- ``:cite:`spi-cs-pol``` links to a quote of a document.
- ``:observed:`led-visible``` links to an observation.
- ``:value:`test_spi.test_signals[*] sclk .0f``` inserts measured values. With several matches, it
  inserts the range.
- ``:outcome:`passed 3``` shows a result with its symbol, and optionally a number.

The directives are described at their classes. References to unknown evidence are warnings, which
``-W`` turns into errors.
"""

import csv
import html
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import yaml
from docutils import nodes
from sphinx.addnodes import pending_xref
from sphinx.application import Sphinx
from sphinx.util import logging
from sphinx.util.docutils import SphinxDirective, SphinxRole

logger = logging.getLogger(__name__)

EVIDENCE = Path(__file__).resolve().parents[2] / "evidence"
FILES = "_evidence"
# Pages of tests that are not on the one of their first driver
PAGES = {"die_temp": "sensor"}
ZEPHYR, BRINGUP = "Zephyr", "this repository"
# The export of the evidence refuses failed tests
SYMBOLS = {
    "passed": "\N{CHECK MARK}",
    "skipped": "\N{EN DASH}",
}


@dataclass
class Case:
    """A test case of a program that runs on the chip."""

    program: str
    name: str
    outcome: str
    description: str


@dataclass
class Group:
    """A test function with all its parameters, or a program with all its cases."""

    key: str
    module: str
    function: str
    records: list[dict[str, Any]] = field(default_factory=list)
    cases: list[Case] = field(default_factory=list)

    @property
    def drivers(self) -> list[str]:
        return list(dict.fromkeys(d for r in self.records for d in r["drivers"]))

    @property
    def programs(self) -> list[str]:
        return list(dict.fromkeys(r["program"] for r in self.records if r["program"]))

    @property
    def registers(self) -> bool:
        return self.records[0]["registers"] or self.programs[0].startswith("registers")

    @property
    def description(self) -> str:
        return str(self.records[0]["description"])


class Evidence:
    def __init__(self) -> None:
        results = json.loads((EVIDENCE / "results.json").read_text())
        self.commits: dict[str, str] = results["commits"]
        self.trees: dict[str, str] = results["trees"]
        self.programs: dict[str, dict[str, Any]] = results["programs"]
        content = yaml.safe_load((EVIDENCE / "references.yaml").read_text())
        self.documents: dict[str, dict[str, str]] = content["documents"]
        self.references: dict[str, dict[str, Any]] = content["references"]
        self.observations = yaml.safe_load((EVIDENCE / "observations.yaml").read_text())
        self.twister = json.loads((EVIDENCE / "twister.json").read_text())
        self.groups: dict[str, Group] = {}
        for record in results["tests"]:
            module = record["module"].removesuffix(".py")
            key = f"{module}.{record['function']}"
            if record["cases"]:
                key = record["program"]
            group = self.groups.setdefault(key, Group(key, record["module"], record["function"]))
            group.records.append(record)
            group.cases += [
                Case(record["program"], case["name"], case["outcome"], case["description"])
                for case in record["cases"]
            ]

    def origin(self, program: str) -> str:
        return ZEPHYR if self.programs[program]["source"].startswith("zephyr/") else BRINGUP

    def find_records(self, pattern: str) -> list[dict[str, Any]]:
        """Records of a test, or of the program with this name."""
        pattern = pattern.replace("[", "[[]")
        return [
            record
            for group in self.groups.values()
            for record in group.records
            if fnmatchcase(get_name(record), pattern)
            or fnmatchcase(get_name(record).partition("[")[0], pattern)
            or (record["cases"] and fnmatchcase(record["program"], pattern))
        ]

    def find_cases(self, driver: str, only: list[str]) -> list[Case]:
        return [
            case
            for group in self.groups.values()
            if driver in group.drivers
            for case in group.cases
            if not only or any(fnmatchcase(f"{case.program}.{case.name}", o) for o in only)
        ]


def get_name(record: dict[str, Any]) -> str:
    parameters = record["name"].removeprefix(record["function"])
    return f"{record['module'].removesuffix('.py')}.{record['function']}{parameters}"


def get_variant(record: dict[str, Any]) -> str:
    return str(record["name"]).removeprefix(record["function"]).strip("[]")


def make_label(kind: str, name: str) -> str:
    return "evidence-" + nodes.make_id(f"{kind}-{name}")


EVIDENCE_DATA = Evidence()


# -- Roles ----------------------------------------------------------------


def make_link(label: str, text: str, docname: str) -> nodes.Node:
    link = pending_xref(
        "", refdomain="std", reftype="ref", reftarget=label, refexplicit=True, refwarn=True
    )
    link["refdoc"] = docname
    link += nodes.inline("", text)
    return nodes.inline("", "", link, classes=["evidence"])


class EvidenceRole(SphinxRole):
    kind = ""

    def find(self, name: str) -> tuple[str, str] | None:
        """Return the target and the text of the link."""
        raise NotImplementedError

    def run(self) -> tuple[list[nodes.Node], list[nodes.system_message]]:
        found = self.find(self.text)
        if found is None:
            logger.warning("no %s %r", self.kind, self.text, location=self.get_location())
            return [nodes.problematic(self.text, self.text)], []
        return [make_link(*found, self.env.docname)], []


class TestRole(EvidenceRole):
    kind = "passed test"

    def find(self, name: str) -> tuple[str, str] | None:
        records = EVIDENCE_DATA.find_records(name)
        if not records:
            return None
        record = records[0]
        if record["cases"]:
            return make_label("test", record["program"]), record["program"]
        key = get_name(record).partition("[")[0]
        return make_label("test", key), record["function"]


class CaseRole(EvidenceRole):
    kind = "passed case"

    def find(self, name: str) -> tuple[str, str] | None:
        program, _, case = name.partition(".")
        group = EVIDENCE_DATA.groups.get(program)
        for found in group.cases if group else []:
            if found.name == case and found.outcome == "passed":
                return make_label("case", name), case
        return None


class CiteRole(EvidenceRole):
    kind = "reference"

    def find(self, name: str) -> tuple[str, str] | None:
        entry = EVIDENCE_DATA.references.get(name)
        if entry is None:
            return None
        return make_label("cite", name), f"{entry['document']} p. {entry['page']}"


class ObservedRole(EvidenceRole):
    kind = "observation"

    def find(self, name: str) -> tuple[str, str] | None:
        if name not in EVIDENCE_DATA.observations:
            return None
        return make_label("observed", name), "observed by hand"


class ValueRole(SphinxRole):
    """Pattern of the test, pattern of the value, and optionally a format and a factor."""

    def run(self) -> tuple[list[nodes.Node], list[nodes.system_message]]:
        test, name, *rest = self.text.split()
        spec = rest[0] if rest else ".4g"
        factor = float(rest[1]) if len(rest) > 1 else 1
        unit = rest[2] if len(rest) > 2 else None
        found = [
            value
            for record in EVIDENCE_DATA.find_records(test)
            for value in record["values"]
            if fnmatchcase(value["name"], name)
        ]
        if not found:
            logger.warning("no value %r", self.text, location=self.get_location())
            return [nodes.problematic(self.text, self.text)], []
        if isinstance(found[0]["value"], str):
            return [nodes.literal("", found[0]["value"])], []
        numbers = [format(v["value"] * factor, spec) for v in found]
        low = min(numbers, key=float)
        high = max(numbers, key=float)
        text = low if low == high else f"{low} to {high}"
        unit = found[0]["unit"] if unit is None else unit
        text = f"{text} {unit}".strip().replace("-", "\N{MINUS SIGN}")
        return [nodes.inline("", text.replace(" us", " µs"), classes=["measured"])], []


class OutcomeRole(SphinxRole):
    """An outcome, or an outcome and the number of tests that have it."""

    def run(self) -> tuple[list[nodes.Node], list[nodes.system_message]]:
        outcome, _, count = self.text.partition(" ")
        if outcome not in SYMBOLS:
            logger.warning("no outcome %r", self.text, location=self.get_location())
            return [nodes.problematic(self.text, self.text)], []
        classes = ["outcome", "none" if count == "0" else outcome]
        text = count if count == "0" else f"{SYMBOLS[outcome]} {count or outcome}"
        return [nodes.inline("", text, classes=classes)], []


def render_outcome(outcome: str) -> str:
    return f"<span class='outcome {outcome}'>{SYMBOLS[outcome]} {outcome}</span>"


# -- Directives -----------------------------------------------------------


class ClaimsDirective(SphinxDirective):
    """A list of statements. Each of them needs evidence, directly or in every item below it."""

    has_content = True

    def run(self) -> list[nodes.Node]:
        node = nodes.container(classes=["claims"])
        self.state.nested_parse(self.content, self.content_offset, node)
        items = [
            item
            for item in node.findall(nodes.list_item)
            if not any(isinstance(child, nodes.bullet_list) for child in item.children)
        ]
        rows = [row for body in node.findall(nodes.tbody) for row in body.findall(nodes.row)]
        for item in items + rows:
            if not any("evidence" in inline["classes"] for inline in item.findall(nodes.inline)):
                text = item.astext()[:60]
                logger.warning("statement without evidence: %s", text, location=self.get_location())
        if not items and not rows:
            logger.warning("no statements", location=self.get_location())
        return [node]


class GeneratedDirective(SphinxDirective):
    """Parse generated reStructuredText and HTML."""

    def parse(self, lines: list[str]) -> list[nodes.Node]:
        return self.parse_text_to_nodes("\n".join(lines) + "\n", allow_section_headings=True)


def split_names(argument: str) -> list[str]:
    return argument.split()


def make_table(title: str, head: list[str], rows: list[list[str]], widths: str) -> list[str]:
    lines = [f".. list-table:: {title}".rstrip(), "   :header-rows: 1", f"   :widths: {widths}", ""]
    for row in [head, *rows]:
        for number, cell in enumerate(row):
            first, *more = cell.split("\n")
            lines.append(f"   {'* -' if number == 0 else '  -'} {first}")
            lines += [f"       {line}" for line in more]
    return [*lines, ""]


def escape(text: str) -> str:
    """Show the text as it is, with names of registers and files as literals."""
    text = re.sub(r"([\\*`|_])", r"\\\1", text)
    return re.sub(r"(?<![\w/])((?:[A-Za-z0-9]+\\_)+[A-Za-z0-9]+(?:\\_)?)", r"\1", text)


@dataclass
class Row:
    """A test in the tables of the drivers."""

    label: str
    name: str
    program: str
    description: str
    outcome: str
    variants: int = 1


class DriverTestsDirective(GeneratedDirective):
    """The tests of a driver: a summary of the programs, and collapsed lists for each origin.

    The option ``only`` selects cases of programs that also test other drivers.
    """

    required_arguments = 1
    option_spec = {"only": split_names}

    def run(self) -> list[nodes.Node]:
        driver = self.arguments[0]
        tests = select_tests(driver, self.options.get("only", []))
        if not any(tests.values()):
            logger.warning("no tests for %s", driver, location=self.get_location())
        summary = []
        details: list[nodes.Node] = []
        for (origin, registers), rows in tests.items():
            programs: dict[str, list[Row]] = {}
            for row in rows:
                programs.setdefault(row.program, []).append(row)
            for program, part in programs.items():
                kind = f"{origin}, without the driver" if registers else origin
                summary.append([program, kind, *count_outcomes(part)])
            title = {
                (ZEPHYR, False): "Tests from Zephyr",
                (BRINGUP, False): "Tests from this repository",
                (BRINGUP, True): "Register tests from this repository, without the driver",
            }[origin, registers]
            if rows:
                details += self.make_details(title, rows)
            elif not registers:
                details += self.parse([f"{title}: none.", ""])
        head = ["Program", "From", "Passed", "Skipped"]
        return [*self.parse(make_table("", head, summary, "32 38 15 15")), *details]

    def make_details(self, title: str, rows: list[Row]) -> list[nodes.Node]:
        lines = []
        for row in rows:
            outcome = f":outcome:`{row.outcome}`"
            if row.variants > 1:
                outcome += f"\n({row.variants} variants)"
            description = escape(row.description) or "*Not described in its source*"
            test = f":ref:`{row.name} <{row.label}>`"
            lines.append([outcome, test, row.program, description])
        table = make_table("", ["Result", "Test", "Program", "Checks"], lines, "13 31 18 38")
        summary = f"{html.escape(title)} ({len(rows)})"
        return [
            make_html(f"<details class=tests><summary>{summary}</summary>"),
            *self.parse(table),
            make_html("</details>"),
        ]


def count_outcomes(rows: list[Row]) -> list[str]:
    return [f":outcome:`{name} {sum(row.outcome == name for row in rows)}`" for name in SYMBOLS]


def select_tests(driver: str, only: list[str]) -> dict[tuple[str, bool], list[Row]]:
    tests: dict[tuple[str, bool], list[Row]] = {
        (ZEPHYR, False): [],
        (BRINGUP, False): [],
        (BRINGUP, True): [],
    }
    for case in EVIDENCE_DATA.find_cases(driver, only):
        group = EVIDENCE_DATA.groups[case.program]
        label = make_label("case", f"{case.program}.{case.name}")
        tests[EVIDENCE_DATA.origin(case.program), group.registers].append(
            Row(label, case.name, case.program, case.description, case.outcome)
        )
    for group in EVIDENCE_DATA.groups.values():
        if group.cases or driver not in group.drivers:
            continue
        label = make_label("test", group.key)
        outcomes = {record["outcome"] for record in group.records}
        outcome = next(name for name in SYMBOLS if name in outcomes)
        tests[BRINGUP, group.registers].append(
            Row(
                label,
                group.function,
                group.module,
                group.description,
                outcome,
                len(group.records),
            )
        )
    return tests


class DriverOverviewDirective(GeneratedDirective):
    """Table of all drivers: one line with the name of the page, and optionally ``only``."""

    has_content = True

    def run(self) -> list[nodes.Node]:
        lines = []
        for line in self.content:
            page, driver, *only = line.split()
            tests = select_tests(driver, only)
            passed = [count_outcomes(rows)[0] for rows in tests.values()]
            every = [row for rows in tests.values() for row in rows]
            lines.append([f":doc:`{page}`", *passed, *count_outcomes(every)[1:]])
        head = ["Driver", "From Zephyr", "From this repository", "Register tests", "Skipped"]
        return self.parse(make_table("", head, lines, "28 18 18 18 18"))


class DriverExampleDirective(GeneratedDirective):
    """The first chart or signal of a test. The content describes it.

    The option ``bytes`` limits a signal to its first decoded bytes.
    """

    required_arguments = 1
    has_content = True
    option_spec = {"bytes": int}

    def run(self) -> list[nodes.Node]:
        name = self.arguments[0]
        records = [
            record
            for record in EVIDENCE_DATA.find_records(name)
            if record["charts"] or record["signals"]
        ]
        if not records:
            logger.warning("no signal of %r", name, location=self.get_location())
            return []
        record = records[0]
        prefix = "../" * self.env.docname.count("/") + FILES + "/"
        if record["signals"]:
            signal = {**record["signals"][0], "title": "Recorded signals"}
            plot = render_signals(signal, prefix, self.options.get("bytes"))
        else:
            plot = render_chart(record["charts"][0], prefix)
        text = [*self.content, f":test:`{get_name(record).partition('[')[0]}`", ""]
        return [*self.parse(text), make_html(plot)]


class ReproduceDirective(GeneratedDirective):
    """Commands that repeat the tests of a driver, with the versions."""

    required_arguments = 1
    option_spec = {"only": split_names}

    def run(self) -> list[nodes.Node]:
        driver = self.arguments[0]
        only = [name.partition(".")[0] for name in self.options.get("only", [])]
        groups = [
            group
            for group in EVIDENCE_DATA.groups.values()
            if driver in group.drivers and (not group.cases or not only or group.key in only)
        ]
        programs = list(dict.fromkeys(p for group in groups for p in group.programs))
        lines = [
            "Connect the boards as described in :ref:`hardware-tests`. From the workspace, with its",
            "virtual environment:",
            "",
            *make_commands(programs, groups),
            "",
            ".. rst-class:: tested-version",
            "",
            *make_versions(),
            "",
        ]
        rows = [
            [
                f"``{name}``",
                EVIDENCE_DATA.origin(name),
                f"``{EVIDENCE_DATA.programs[name]['source']}``",
            ]
            for name in programs
        ]
        table = make_table("Programs", ["Program", "From", "Source"], rows, "25 25 50")
        return self.parse([*lines, *table])


def make_commands(programs: list[str], groups: list[Group]) -> list[str]:
    tests = []
    for group in groups:
        if group.module == "test_ztest.py":
            tests.append("test_ztest.py")
        else:
            tests.append(group.module)
    unique = " ".join(dict.fromkeys(tests))
    return [
        ".. code-block:: console",
        "",
        "   cd max22522-bringup/tests/hardware",
        f"   python run.py --build --only {' '.join(programs)} -- {unique}",
    ]


def make_versions() -> list[str]:
    names = ", ".join(
        f"{name} ``{commit[:12]}`` (tree ``{EVIDENCE_DATA.trees[name][:12]}``)"
        for name, commit in EVIDENCE_DATA.commits.items()
    )
    return [f"Tested version: {names}."]


def make_build_command(name: str) -> list[str]:
    program = EVIDENCE_DATA.programs[name]
    lines = [f"west build -b max22522evkit -d build/{name} {program['source']}"]
    arguments = [
        re.sub(r"=(?=(?:max22522-bringup|zephyr)/)", "=$PWD/", a) for a in program["arguments"]
    ]
    if arguments:
        lines[0] += " --"
        lines += [f"  {argument}" for argument in arguments]
    return [line + " \\" * (n < len(lines) - 1) for n, line in enumerate(lines)]


class EvidenceTestsDirective(GeneratedDirective):
    """All tests whose first driver is the argument, with values, charts and signals."""

    required_arguments = 1

    def run(self) -> list[nodes.Node]:
        result: list[nodes.Node] = []
        for group in EVIDENCE_DATA.groups.values():
            if PAGES.get(group.key, next(iter(group.drivers), "")) == self.arguments[0]:
                section = nodes.section(ids=[make_label("test", group.key)])
                section += nodes.title("", group.key)
                self.add_label(make_label("test", group.key))
                section += self.describe(group)
                result.append(section)
        if not result:
            logger.warning("no tests", location=self.get_location())
        return result

    def add_label(self, name: str) -> None:
        domain = self.env.domains.standard_domain
        domain.anonlabels[name] = (self.env.docname, name)
        domain.labels[name] = (self.env.docname, name, name)

    def describe(self, group: Group) -> list[nodes.Node]:
        source = (
            EVIDENCE_DATA.programs[group.key]["source"]
            if group.cases
            else f"max22522-bringup/tests/hardware/{group.module}"
        )
        origin = EVIDENCE_DATA.origin(group.key) if group.cases else BRINGUP
        lines = [escape(group.description), "", f"From {origin}, ``{source}``.", ""]
        content = self.parse(lines)
        for case in group.cases:
            self.add_label(make_label("case", f"{case.program}.{case.name}"))
        if group.cases:
            content.append(self.make_cases(group.cases))
        prefix = "../" * self.env.docname.count("/") + FILES + "/"
        plain = []
        for record in group.records:
            described = self.describe_record(group, record, prefix)
            content += described
            if not described:
                plain.append(get_variant(record))
        if len(group.records) > 1 and plain:
            text = f"{'Also passed' if len(plain) < len(group.records) else 'Passed'}: "
            content.append(nodes.paragraph("", text + ", ".join(plain), classes=["variant"]))
        content += self.parse(self.reproduce(group))
        return content

    def make_cases(self, cases: list[Case]) -> nodes.Node:
        rows = "".join(
            f"<tr id='{make_label('case', f'{c.program}.{c.name}')}'><td>{render_code(c.name)}</td>"
            f"<td>{html.escape(c.description)}</td><td>{render_outcome(c.outcome)}</td></tr>"
            for c in cases
        )
        return make_html(
            "<table class='docutils evidence-table'><tr><th>Case</th><th>Checks</th><th>Result"
            f"</th></tr>{rows}</table>"
        )

    def describe_record(
        self, group: Group, record: dict[str, Any], prefix: str
    ) -> list[nodes.Node]:
        body = ""
        if record["values"]:
            rows = "".join(
                f"<tr><td>{render_code(v['name'])}</td><td>{html.escape(format_value(v))}</td></tr>"
                for v in record["values"]
            )
            body += (
                "<table class='docutils evidence-table'><tr><th>Measured</th><th>Value</th></tr>"
                f"{rows}</table>"
            )
        body += "".join(render_chart(chart, prefix) for chart in record["charts"])
        body += "".join(render_signals(signal, prefix) for signal in record["signals"])
        name = get_variant(record)
        if not body:
            return []
        if len(group.records) == 1:
            return [make_html(body)]
        return [
            make_html(
                f"<details><summary>{html.escape(name)}: "
                f"{render_outcome(record['outcome'])}</summary>{body}</details>"
            )
        ]

    def reproduce(self, group: Group) -> list[str]:
        lines = [".. code-block:: console", "   :caption: Reproduce", ""]
        for program in group.programs:
            lines += [f"   {line}" for line in make_build_command(program)]
        test = group.module + (f"::{group.function}" if not group.cases else "")
        lines += [
            "   cd max22522-bringup/tests/hardware",
            f"   python run.py --only {' '.join(group.programs)} -- {test}",
            "",
        ]
        return lines


class EvidenceCitationsDirective(GeneratedDirective):
    """All quotes of the documents."""

    def run(self) -> list[nodes.Node]:
        lines = []
        for name, document in EVIDENCE_DATA.documents.items():
            lines += [
                f"{name}",
                f"   `{document['title']} <{document['url']}>`__, {document['revision']}",
                "",
            ]
        rows = []
        used = defaultdict(list)
        for name, entry in EVIDENCE_DATA.references.items():
            used[entry["document"]].append((name, entry))
        for name, entry in (item for group in used.values() for item in group):
            label = make_label("cite", name)
            domain = self.env.domains.standard_domain
            domain.anonlabels[label] = (self.env.docname, label)
            domain.labels[label] = (self.env.docname, label, label)
            quote = re.sub(r"\s*\|[\s|]*", " \N{HORIZONTAL ELLIPSIS} ", entry["quote"])
            rows.append(
                f"<tr id='{label}'><td>{entry['document']}</td><td>{entry['page']}</td>"
                f"<td>{html.escape(entry['section'])}</td><td>{html.escape(quote)}</td></tr>"
            )
        table = make_html(
            "<table class='docutils evidence-table'><tr><th>Document</th><th>Page</th>"
            f"<th>Section</th><th>Quote</th></tr>{''.join(rows)}</table>"
        )
        return [*self.parse(lines), table]


class EvidenceObservationsDirective(GeneratedDirective):
    """All observations that were made by hand."""

    def run(self) -> list[nodes.Node]:
        lines = []
        for name, entry in EVIDENCE_DATA.observations.items():
            lines += [f".. _{make_label('observed', name)}:", "", f".. rubric:: {name}", ""]
            lines += [escape(entry["text"].strip()), ""]
            lines += [
                f"- Method: {escape(entry['method'])}",
                f"- Repeat: {escape(entry['repeat'])}",
            ]
            lines += [f"- Recorded in commit ``{entry['recorded'][:12]}`` of this repository", ""]
        return self.parse(lines)


class EvidenceVersionsDirective(GeneratedDirective):
    """The versions of all test results."""

    def run(self) -> list[nodes.Node]:
        rows = [
            [name, kind, f"``{versions[name]}``"]
            for name in EVIDENCE_DATA.commits
            for kind, versions in (("Commit", EVIDENCE_DATA.commits), ("Tree", EVIDENCE_DATA.trees))
        ]
        return self.parse(
            make_table("Tested versions", ["Repository", "Object", "Hash"], rows, "25 15 60")
        )


# -- Tests of Zephyr --------------------------------------------------------


def count_cases(tests: list[dict[str, Any]]) -> list[str]:
    """Programs that passed, and the passed and skipped cases in them."""
    passed = [test for test in tests if test["outcome"] == "passed"]
    cases = [sum(test["cases"][name] for test in passed) for name in ("passed", "skipped")]
    return [
        str(len(passed)),
        f":outcome:`passed {cases[0]}`",
        f":outcome:`skipped {cases[1]}`" if cases[1] else "",
    ]


def find_twister_tests(path: str) -> list[dict[str, Any]]:
    return [
        test
        for test in EVIDENCE_DATA.twister["tests"]
        if test["path"] == path or test["path"].startswith(f"{path}/")
    ]


class ZephyrBoardTestsDirective(GeneratedDirective):
    """Table of tests that use the hardware of the board: a page, the test, and what it checks.

    A test without a passed result is a warning, so that the table only has tests that were run.
    """

    has_content = True

    def run(self) -> list[nodes.Node]:
        rows = []
        for line in self.content:
            page, path, text = line.split(maxsplit=2)
            source = f"zephyr/tests/{path}"
            programs = {n for n, p in EVIDENCE_DATA.programs.items() if p["source"] == source}
            outcomes = [
                case["outcome"]
                for group in EVIDENCE_DATA.groups.values()
                for record in group.records
                if record["program"] in programs
                for case in record["cases"]
            ]
            cases = [f":outcome:`{n} {outcomes.count(n)}`" for n in SYMBOLS if n in outcomes]
            run_by = "``run.py``"
            if not outcomes:
                _, passed, skipped = count_cases(find_twister_tests(path))
                cases = [cell for cell in (passed, skipped) if cell and not cell.endswith(" 0`")]
                run_by = "Twister"
            if not cases:
                logger.warning("no passed result of %s", path, location=self.get_location())
            name = path.removeprefix("drivers/")
            rows.append([f":doc:`drivers/{page}`", f"``{name}``", text, " ".join(cases), run_by])
        head = ["Driver", "Test in ``tests/drivers``", "Checks", "Cases", "Run by"]
        return self.parse(make_table("", head, rows, "14 26 34 14 12"))


class ZephyrTestsDirective(GeneratedDirective):
    """Table of the tests in directories, one line for each: the directory and a description."""

    has_content = True

    def run(self) -> list[nodes.Node]:
        rows = []
        for line in self.content:
            path, text = line.split(maxsplit=1)
            tests = find_twister_tests(path)
            if not any(test["outcome"] == "passed" for test in tests):
                logger.warning("no passed result of %s", path, location=self.get_location())
            others = [
                f"{number} {outcome}"
                for outcome, number in Counter(test["outcome"] for test in tests).items()
                if outcome != "passed"
            ]
            rows.append([f"``{path}``", text, *count_cases(tests), ", ".join(others)])
        head = ["Directory", "Checks", "Programs", "Passed", "Skipped", "Not passed"]
        return self.parse(make_table("", head, rows, "22 36 10 10 10 12"))


class ZephyrVersionDirective(GeneratedDirective):
    """The version of Zephyr whose tests were run with Twister."""

    def run(self) -> list[nodes.Node]:
        return self.parse([f"Tested version with Twister: ``{EVIDENCE_DATA.twister['version']}``."])


class ZephyrMissingDirective(GeneratedDirective):
    """Table of the driver classes without tests for this board: the reason, a colon, the classes.

    A class without a passed result that is not in the table is a warning.
    """

    has_content = True

    def run(self) -> list[nodes.Node]:
        filtered = EVIDENCE_DATA.twister["filtered"]
        known = {path.split("/")[1] for path in filtered if path.startswith("drivers/")}
        known.discard("build_all")
        listed = set()
        rows = []
        for line in self.content:
            reason, _, names = line.partition(": ")
            classes = names.split()
            listed.update(classes)
            rows.append([reason, ", ".join(f"``{name}``" for name in classes)])
        tested = {
            test["path"].split("/")[1]
            for test in EVIDENCE_DATA.twister["tests"]
            if test["path"].startswith("drivers/") and test["outcome"] == "passed"
        } | {
            program["source"].split("/")[3]
            for program in EVIDENCE_DATA.programs.values()
            if program["source"].startswith("zephyr/tests/drivers/")
        }
        for name in sorted(known - listed - tested):
            logger.warning("no reason for driver class %s", name, location=self.get_location())
        for name in sorted(listed - known):
            logger.warning("unknown driver class %s", name, location=self.get_location())
        head = ["Reason", "Directories in ``tests/drivers``"]
        return self.parse(make_table("", head, rows, "40 60"))


# -- Charts and signals ---------------------------------------------------

WIDTH, LEFT, RIGHT = 760, 70, 20


def make_html(text: str) -> nodes.Node:
    return nodes.raw("", text, format="html")


def render_code(text: str) -> str:
    return f"<code class='docutils literal'><span class=pre>{html.escape(text)}</span></code>"


def format_value(value: dict[str, Any]) -> str:
    number = value["value"]
    text = number if isinstance(number, str) else f"{number:.5g}"
    return f"{text} {value['unit']}".strip().replace(" us", " µs")


def get_ticks(low: float, high: float, count: int = 6) -> list[float]:
    raw = (high - low) / count
    power = 10.0 ** int(f"{raw:e}".partition("e")[2])
    step = next(s * power for s in (1, 2, 5, 10) if s * power >= raw)
    first = int(low / step) - 1
    ticks = [n * step for n in range(first, first + 3 * count)]
    return [t for t in ticks if low - step * 1e-6 <= t <= high + step * 1e-6]


def render_chart(chart: dict[str, Any], prefix: str) -> str:
    series: dict[str, list[tuple[float, float]]] = {}
    with (EVIDENCE / "files" / chart["csv"]).open(newline="") as file:
        reader = csv.reader(file)
        next(reader)
        for name, x, y in reader:
            series.setdefault(name, []).append((float(x), float(y)))
    points = [point for part in series.values() for point in part]
    xs = [x for x, _ in points] + [x for _, x in chart["x_marks"]]
    ys = [y for _, y in points] + [y for _, y in chart["y_marks"]]
    x_low, x_high = min(xs), max(xs) if max(xs) > min(xs) else min(xs) + 1
    margin = (max(ys) - min(ys)) * 0.06 or 1
    y_low, y_high = min(ys) - margin, max(ys) + margin
    top, height = 24, 230
    bottom = top + height

    def px(x: float) -> float:
        return LEFT + (x - x_low) / (x_high - x_low) * (WIDTH - LEFT - RIGHT)

    def py(y: float) -> float:
        return bottom - (y - y_low) / (y_high - y_low) * height

    out = [f"<text x='{LEFT}' y='12'>{html.escape(chart['y_label'])}</text>"]
    for tick in get_ticks(y_low, y_high):
        out.append(f"<path class=grid d='M{LEFT} {py(tick):.1f}H{WIDTH - RIGHT}'/>")
        out.append(f"<text x='{LEFT - 6}' y='{py(tick) + 4:.1f}' text-anchor=end>{tick:g}</text>")
    for tick in get_ticks(x_low, x_high):
        out.append(f"<text x='{px(tick):.1f}' y='{bottom + 16}' text-anchor=middle>{tick:g}</text>")
    middle = (LEFT + WIDTH - RIGHT) / 2
    label = html.escape(chart["x_label"])
    out.append(f"<text x='{middle}' y='{bottom + 34}' text-anchor=middle>{label}</text>")
    lowest = min((value for _, value in chart["y_marks"]), default=0)
    for name, value in chart["y_marks"]:
        # Limits can be close together, so the lowest one has its name below
        text_y = py(value) + (16 if value == lowest and len(chart["y_marks"]) > 1 else -5)
        out.append(f"<path class=mark d='M{LEFT} {py(value):.1f}H{WIDTH - RIGHT}'/>")
        out.append(
            f"<text x='{WIDTH - RIGHT}' y='{text_y:.1f}' text-anchor=end>{html.escape(name)}</text>"
        )
    for name, value in chart["x_marks"]:
        out.append(f"<path class=mark d='M{px(value):.1f} {top}V{bottom}'/>")
        out.append(f"<text x='{px(value) + 5:.1f}' y='{bottom - 8}'>{html.escape(name)}</text>")
    for number, (name, part) in enumerate(series.items()):
        path = "L".join(f"{px(x):.1f} {py(y):.1f}" for x, y in part)
        out.append(f"<path class='line s{number}' d='M{path}'/>")
        if len(part) <= 100:
            out += [
                f"<circle class=s{number} cx='{px(x):.1f}' cy='{py(y):.1f}' r=4><title>"
                f"{html.escape(name)}: {x:g}, {y:.4g}</title></circle>"
                for x, y in part
            ]
    legend = ""
    if len(series) > 1:
        legend = "<div class=legend>" + "".join(
            f"<span><i class=s{number}></i>{html.escape(name)}</span>"
            for number, name in enumerate(series)
        )
        legend += "</div>"
    return (
        f"<figure class=evidence-plot><figcaption>{html.escape(chart['title'])}, "
        f"<a href='{prefix}{chart['csv']}' download>CSV file</a></figcaption>{legend}"
        f"<svg viewBox='0 0 {WIDTH} {bottom + 42}' role=img "
        f"aria-label='{html.escape(chart['title'], quote=True)}'>{''.join(out)}</svg></figure>"
    )


def read_vcd(path: Path) -> tuple[float, dict[str, list[tuple[int, int]]], int]:
    """Return the time unit, the changes of every signal, and the time of the end."""
    text = path.read_text()
    match = re.search(r"\$timescale\s+(\d+)\s*(\w+)\s+\$end", text)
    assert match, path
    unit = int(match[1]) * {"s": 1, "ms": 1e-3, "us": 1e-6, "ns": 1e-9, "ps": 1e-12}[match[2]]
    names = dict(
        (identifier, re.sub(r"(GPIO\d) ", r"\1_", name.replace("_", " ")))
        for identifier, name in re.findall(r"\$var \w+ 1 (\S+) (.+?) \$end", text)
    )
    signals: dict[str, list[tuple[int, int]]] = {name: [] for name in names.values()}
    time = 0
    for line in text.partition("$enddefinitions $end")[2].split():
        if line[0] == "#":
            time = int(line[1:])
        elif line[0] in "01" and line[1:] in names:
            signals[names[line[1:]]].append((time, int(line[0])))
    return unit, signals, time


def render_signals(signal: dict[str, Any], prefix: str, count: int | None = None) -> str:
    """Draw the signals and the decoded bytes, optionally only the first ones."""
    unit, signals, end = read_vcd(EVIDENCE / "files" / signal["vcd"])
    notes: list[tuple[int, int, str]] = [tuple(note) for note in signal.get("notes", [])]
    signals = {n: c for n, c in signals.items() if len(c) > 1} or dict(list(signals.items())[:2])
    edges = sorted(time for changes in signals.values() for time, _ in changes[1:])
    limit = end
    if len(edges) > 160:
        limit = edges[160]
    start = 0
    # A single edge needs the time around it
    if len(edges) > 1:
        space = (min(limit, edges[-1]) - edges[0]) * 0.03
        start = max(0, int(edges[0] - space))
        if len(edges) <= 160:
            limit = min(end, int(edges[-1] + space) + 1)
    bytes_ = [note for note in notes if note[1] > note[0]]
    if count is not None and count < len(bytes_):
        # Up to the middle of the space between two bytes
        limit = (bytes_[count - 1][1] + bytes_[count][0]) // 2
    limit = max(limit, start + 1)
    notes = [note for note in notes if start <= note[0] and note[1] <= limit]
    lane, high, left = 30, 18, 190

    def px(time: float) -> float:
        return left + (time - start) / (limit - start) * (WIDTH - left - RIGHT)

    out = []
    bottom = 8 + lane * (len(signals) + bool(notes))
    scale, name = next(
        (s, n)
        for s, n in ((1e3, "ms"), (1e6, "µs"), (1e9, "ns"))
        if (limit - start) * unit * s >= 5 or n == "ns"
    )
    for tick in get_ticks(0, (limit - start) * unit * scale):
        x = px(start + tick / unit / scale)
        out.append(f"<path class=grid d='M{x:.1f} 4V{bottom}'/>")
        out.append(f"<text x='{x:.1f}' y='{bottom + 16}' text-anchor=middle>{tick:g}</text>")
    out.append(f"<text x='{WIDTH - RIGHT}' y='{bottom + 32}' text-anchor=end>{name}</text>")
    for number, (title, changes) in enumerate(signals.items()):
        base = 8 + lane * number + high + 4
        level = changes[0][1] if changes else 0
        path = ""
        for time, value in changes:
            if time <= start:
                level = value
        path = f"M{left} {base - high * level}"
        for time, value in changes:
            if start < time <= limit:
                path += f"H{px(time):.1f}V{base - high * value}"
        path += f"H{WIDTH - RIGHT}"
        out.append(f"<text x=0 y='{base - 4}'>{html.escape(title)}</text>")
        out.append(f"<path class='line s0' d='{path}'/>")
    if notes:
        base = 8 + lane * len(signals) + high + 4
        out.append(f"<text x=0 y='{base - 4}'>Bytes</text>")
    for first, last, text in notes:
        x, width = px(first), px(last) - px(first)
        if last > first:
            out.append(
                f"<rect class=byte x='{x:.1f}' y='{base - high}' width='{width:.1f}' "
                f"height='{high}' rx=3 />"
            )
            x += width / 2
        anchor = {"S": "end", "P": "start"}.get(text, "middle")
        out.append(f"<text x='{x:.1f}' y='{base - 5}' text-anchor={anchor}>{text}</text>")
    part = ", first part" if edges and limit < edges[-1] else ""
    return (
        f"<figure class=evidence-plot><figcaption>{html.escape(signal['title'])}{part}, "
        f"<a href='{prefix}{signal['vcd']}' download>VCD file</a></figcaption>"
        f"<svg viewBox='0 0 {WIDTH} {bottom + 38}' role=img aria-label='Recorded signals'>"
        f"{''.join(out)}</svg></figure>"
    )


# -- Sphinx ---------------------------------------------------------------


def copy_files(app: Sphinx, exception: Exception | None) -> None:
    if exception is None and app.builder.format == "html":
        target = Path(app.outdir) / FILES
        target.mkdir(exist_ok=True)
        for path in (EVIDENCE / "files").iterdir():
            (target / path.name).write_bytes(path.read_bytes())


def reread_pages(app: Sphinx, env: Any, *_: Any) -> list[str]:
    """Pages depend on the evidence, whose changes Sphinx does not notice."""
    changed = max(path.stat().st_mtime_ns for path in EVIDENCE.glob("*.*"))
    if getattr(env, "evidence_changed", None) == changed:
        return []
    env.evidence_changed = changed
    return [
        name
        for name in env.found_docs
        if name.startswith(("drivers/", "evidence/", "zephyr_tests"))
    ]


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_role("test", TestRole())
    app.add_role("case", CaseRole())
    app.add_role("cite", CiteRole(), override=True)
    app.add_role("observed", ObservedRole())
    app.add_role("value", ValueRole())
    app.add_role("outcome", OutcomeRole())
    app.add_directive("claims", ClaimsDirective)
    app.add_directive("driver-tests", DriverTestsDirective)
    app.add_directive("driver-overview", DriverOverviewDirective)
    app.add_directive("driver-example", DriverExampleDirective)
    app.add_directive("driver-reproduce", ReproduceDirective)
    app.add_directive("evidence-tests", EvidenceTestsDirective)
    app.add_directive("evidence-citations", EvidenceCitationsDirective)
    app.add_directive("evidence-observations", EvidenceObservationsDirective)
    app.add_directive("zephyr-board-tests", ZephyrBoardTestsDirective)
    app.add_directive("zephyr-tests", ZephyrTestsDirective)
    app.add_directive("zephyr-version", ZephyrVersionDirective)
    app.add_directive("zephyr-missing", ZephyrMissingDirective)
    app.add_directive("evidence-versions", EvidenceVersionsDirective)
    app.connect("env-get-outdated", reread_pages)
    app.connect("build-finished", copy_files)
    app.add_css_file("evidence.css")
    return {"parallel_read_safe": True, "parallel_write_safe": True}
