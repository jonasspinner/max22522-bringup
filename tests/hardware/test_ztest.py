# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Run Zephyr tests on the MAX22522 and keep their output."""

import logging
import re
from pathlib import Path

from evkit import Target

logger = logging.getLogger(__name__)


def test_ztest(ztest: Path, tmp_path: Path) -> None:
    target = Target(ztest, tmp_path)
    try:
        output = target.read(b"PROJECT EXECUTION ", 120) + target.read(b"\n", 2)
    finally:
        target.close()
    text = (target.console + output).decode(errors="replace").replace("\r", "")
    logger.info("%s", text)
    assert "PROJECT EXECUTION SUCCESSFUL" in text
    assert re.search(r"^ PASS - ", text, re.MULTILINE), "no test was run"
