"""Run Zephyr tests on the MAX22522 and keep their output."""

import logging
import re
from collections.abc import Callable
from pathlib import Path

from evkit import Target
from ztest_output import read_cases, read_values

logger = logging.getLogger(__name__)


def test_ztest(
    ztest: Path,
    tmp_path: Path,
    add_cases: Callable[..., None],
    add_value: Callable[..., None],
) -> None:
    """All test cases of a program that runs on the chip."""
    target = Target(ztest, tmp_path)
    try:
        output = target.read(b"PROJECT EXECUTION ", 120) + target.read(b"\n", 2)
    finally:
        target.close()
    text = (target.console + output).decode(errors="replace").replace("\r", "")
    logger.info("%s", text)
    add_cases(read_cases(text, ztest))
    for value in read_values(text):
        add_value(value.name, value.value, value.unit)
    assert "PROJECT EXECUTION SUCCESSFUL" in text
    assert re.search(r"^ PASS - ", text, re.MULTILINE), "no test was run"
