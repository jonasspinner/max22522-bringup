#!/usr/bin/env python3
# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Build the programs of programs.yaml and run all hardware tests with them.

Activate the virtual environment of the workspace first. The boards have to be connected as
described in the documentation, including the wires of bank 2 and of the analog signals.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml
from recorder import WORKSPACE

HERE = Path(__file__).resolve().parent
BUILD = WORKSPACE / "build"


def read_programs() -> dict[str, dict[str, Any]]:
    content = yaml.safe_load((HERE / "programs.yaml").read_text())
    for program in content["programs"].values():
        program["arguments"] = [*content["defaults"]["arguments"], *program.get("arguments", [])]
    return dict(content["programs"])


def build(name: str, program: dict[str, Any], jobs: int) -> bool:
    # CMake looks for overlays relative to the application
    arguments = [
        re.sub(r"=(?=(?:max22522-bringup|zephyr)/)", f"={WORKSPACE}/", argument)
        for argument in program["arguments"]
    ]
    command = ["west", "build", "-p", "always", "-b", "max22522evkit", "-d", str(BUILD / name)]
    command += [f"-o=-j{jobs}", program["source"], "--", *arguments]
    log = BUILD / f"{name}.log"
    with log.open("w") as file:
        result = subprocess.run(
            command,
            cwd=WORKSPACE,
            env=os.environ | {"CMAKE_BUILD_PARALLEL_LEVEL": str(jobs)},
            stdout=file,
            stderr=subprocess.STDOUT,
            check=False,
        )
    print(f"{name}: {'built' if result.returncode == 0 else f'failed, see {log}'}", flush=True)
    return result.returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="build the programs before")
    parser.add_argument("--build-only", action="store_true", help="do not run the tests")
    parser.add_argument(
        "--only", nargs="+", metavar="PROGRAM", help="programs to build and use, default all"
    )
    parser.add_argument("--jobs", type=int, default=2, help="jobs for each of two builds")
    parser.add_argument("pytest", nargs="*", help="more options of pytest, after --")
    options = parser.parse_args()

    programs = read_programs()
    if options.only:
        unknown = set(options.only) - set(programs)
        if unknown:
            parser.error(f"unknown programs: {', '.join(sorted(unknown))}")
        programs = {name: programs[name] for name in programs if name in options.only}
    if options.build or options.build_only:
        if shutil.which("west") is None:
            parser.error("west not found, activate the virtual environment")
        BUILD.mkdir(exist_ok=True)
        with ThreadPoolExecutor(2) as executor:
            jobs = [
                executor.submit(build, name, program, options.jobs)
                for name, program in programs.items()
            ]
        if not all(job.result() for job in jobs):
            return 1
    if options.build_only:
        return 0
    command = [sys.executable, "-m", "pytest", "--bank2", "--analog"]
    command += [f"{p['option']}={BUILD / name}" for name, p in programs.items()]
    return subprocess.run([*command, *options.pytest], cwd=HERE, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
