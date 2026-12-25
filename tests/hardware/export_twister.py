#!/usr/bin/env python3
# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Copy the results of Twister runs on the MAX22522EVKIT to evidence/twister.json.

Twister needs the option --report-filtered. If a test is in several runs, the best result counts,
because later runs give programs more RAM.
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from recorder import RESULTS

RANK = ("filtered", "not built", "too large", "skipped", "failed", "passed")


def get_reason(suite: dict[str, Any]) -> str:
    """Why Twister does not run a test, without the names of the missing features."""
    reason = suite.get("reason", "")
    if reason.startswith("No hardware support"):
        return "hardware"
    if reason.startswith("Not enough"):
        return "memory"
    if reason == "runtime filter":
        return "configuration"
    return "platform"


def read_suite(suite: dict[str, Any]) -> dict[str, Any]:
    outcome = suite["status"]
    if "overflow" in suite.get("reason", ""):
        outcome = "too large"
    elif outcome == "error" and "uild failure" in suite.get("reason", ""):
        outcome = "not built"
    result = {
        "name": suite["name"].split("/")[-1],
        "path": suite["path"].removeprefix("tests/"),
        "outcome": outcome,
    }
    if outcome == "filtered":
        result["reason"] = get_reason(suite)
        result["missing"] = re.findall(r"'(\w+)'", suite.get("reason", ""))
    elif outcome not in ("too large", "not built"):
        cases = Counter(case["status"] for case in suite["testcases"])
        result["cases"] = {name: cases[name] for name in ("passed", "failed", "skipped")}
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, nargs="+", help="output directories of Twister")
    best: dict[tuple[str, str], dict[str, Any]] = {}
    versions = set()
    for directory in parser.parse_args().results:
        report = json.loads((directory / "twister.json").read_text())
        versions.add(report["environment"]["zephyr_version"])
        for suite in report["testsuites"]:
            result = read_suite(suite)
            key = result["path"], result["name"]
            if key not in best or RANK.index(result["outcome"]) > RANK.index(best[key]["outcome"]):
                best[key] = result
    if len(versions) != 1:
        parser.error(f"runs of different versions: {', '.join(sorted(versions))}")

    tests = [r for _, r in sorted(best.items()) if r["outcome"] != "filtered"]
    # The tests for other boards are too many to list them
    filtered: dict[str, dict[str, Any]] = {}
    for (path, _), result in sorted(best.items()):
        if result["outcome"] == "filtered":
            entry = filtered.setdefault(path, {"reasons": Counter(), "missing": set()})
            entry["reasons"][result["reason"]] += 1
            entry["missing"].update(result["missing"])
    for entry in filtered.values():
        entry["missing"] = sorted(entry["missing"])
    content = {"version": versions.pop(), "tests": tests, "filtered": filtered}
    target = RESULTS.parent / "evidence" / "twister.json"
    target.write_text(json.dumps(content, indent=1) + "\n")
    print(Counter(test["outcome"] for test in tests), len(filtered), "directories with other tests")


if __name__ == "__main__":
    main()
