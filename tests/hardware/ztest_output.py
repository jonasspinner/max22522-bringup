# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Read the results of Zephyr tests from their output."""

import re
from pathlib import Path

from recorder import WORKSPACE, Case, Value, describe_program

OUTCOMES = {"PASS": "passed", "FAIL": "failed", "SKIP": "skipped"}


def read_cases(output: str, build_dir: Path) -> list[Case]:
    descriptions = read_descriptions(WORKSPACE / describe_program(build_dir, "")["source"])
    results = re.findall(r"^ (PASS|FAIL|SKIP) - (\w+) in ", output, re.MULTILINE)
    # Zephyr runs some suites more than once
    return [
        Case(name, OUTCOMES[outcome], descriptions.get(name, ""))
        for name, outcome in dict((name, outcome) for outcome, name in results).items()
    ]


def read_values(output: str) -> list[Value]:
    """Lines with the word VALUE, a name, the value and optionally a unit."""
    return [
        Value(name, float(value), unit)
        for name, value, unit in re.findall(r"^VALUE (\w+) (-?[\d.]+) ?(\S*)", output, re.MULTILINE)
    ]


def read_descriptions(source: Path) -> dict[str, str]:
    """The comments directly before the test cases."""
    pattern = re.compile(
        r"^/\*((?:(?!\*/).)*)\*/\s*ZTEST(?:_USER|_F|_USER_F)?\(\s*\w+\s*,\s*(\w+)\s*\)",
        re.DOTALL | re.MULTILINE,
    )
    descriptions = {}
    for path in sorted(source.glob("src/**/*.c")):
        for comment, name in pattern.findall(path.read_text()):
            text = re.sub(r"^[ \t]*\*+[ \t]?", "", comment, flags=re.MULTILINE).strip("* \n\t")
            # Only the description, without other Doxygen commands
            text = re.split(r"^\s*@(?!brief)", text.replace("@brief", ""), flags=re.MULTILINE)[0]
            paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text)]
            descriptions[name] = " ".join(p if p[-1] in ".:" else f"{p}." for p in paragraphs if p)
    return descriptions
