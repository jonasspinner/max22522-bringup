# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Clock registers after a system reset, read by the debugger before the program runs."""

import signal
import struct
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from evkit import Evkit

pytestmark = [pytest.mark.drivers("clock_control"), pytest.mark.registers]

# CLK_CTRL_SOURCE, CLK_CTRL_PLL_CFG and CLK_CTRL_OPT
START, END = 0x40030004, 0x40030010


# This program can start again after a reset
def test_system_reset(
    watchdog_evkit: Evkit, tmp_path: Path, add_value: Callable[..., None]
) -> None:
    """A system reset keeps the source and the divider of the clock."""
    debugger = watchdog_evkit.processes[-1]
    assert debugger.stdin is not None
    # The driver uses a divider of 1, so a divider of 2 cannot come from it
    source = watchdog_evkit.read_register(START)
    assert source & 0xF == 0
    debugger.send_signal(signal.SIGINT)
    files = [tmp_path / "before", tmp_path / "after"]
    commands = [
        f"set {{unsigned int}}{START:#x} = {source | 1:#x}",
        f"dump binary memory {files[0]} {START:#x} {END:#x}",
        "monitor reset",
        f"dump binary memory {files[1]} {START:#x} {END:#x}",
        "continue",
    ]
    debugger.stdin.write("".join(f"{command}\n" for command in commands).encode())
    debugger.stdin.flush()
    end = time.monotonic() + 5
    while not files[1].exists() or files[1].stat().st_size < END - START:
        assert time.monotonic() < end, "no answer of the debugger"
        time.sleep(0.05)
    watchdog_evkit.wait_for_reset()
    before, after = (struct.unpack("<3I", file.read_bytes()) for file in files)
    for number, name in enumerate(("source", "pll_cfg", "opt")):
        add_value(f"{name}_before", f"{before[number]:#x}")
        add_value(f"{name}_after", f"{after[number]:#x}")
    assert before[0] == source | 1
    assert after == before
    # The driver has set up the clock again
    assert watchdog_evkit.read_register(START) == source
