#!/usr/bin/env python3
# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Copy the results of a complete test run to evidence/, which the documentation uses.

The run has to be made from committed sources and must not have failures. Times and logs are left
out, because they are different in every run and do not support a statement about the hardware.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from recorder import RESULTS
from run import read_programs

EVIDENCE = RESULTS.parent / "evidence"
LEFT_OUT = ("start", "seconds", "log", "message")


def find_problems(run: dict[str, Any]) -> list[str]:
    problems = [f"uncommitted changes, see {name}" for name in run["modified"]]
    problems += [
        f"{record['name']}: {record['outcome']}"
        for record in run["records"]
        if record["outcome"] not in ("passed", "skipped")
    ]
    problems += [f"{name}: program not used" for name in read_programs().keys() - run["programs"]]
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="directory in test-results/")
    source: Path = parser.parse_args().results
    run = json.loads((source / "results.json").read_text())
    problems = find_problems(run)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1

    records = [
        {key: value for key, value in record.items() if key not in LEFT_OUT}
        for record in run["records"]
        if record["outcome"] == "passed"
    ]
    files = EVIDENCE / "files"
    shutil.rmtree(files, ignore_errors=True)
    files.mkdir(parents=True)
    for record in records:
        for name in [s["vcd"] for s in record["signals"]] + [c["csv"] for c in record["charts"]]:
            shutil.copyfile(source / name, files / name)
    exported = {key: run[key] for key in ("commits", "trees", "programs")} | {"tests": records}
    (EVIDENCE / "results.json").write_text(json.dumps(exported, indent=1) + "\n")
    print(f"{len(records)} tests, {len(list(files.iterdir()))} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
