# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Behavior of the watchdog, measured with direct register accesses."""

import signal
import time
from collections.abc import Callable

import pytest
from evkit import Evkit
from logic_analyzer import LogicAnalyzer
from test_watchdog import FEED, RUNNING, run

pytestmark = [pytest.mark.drivers("watchdog"), pytest.mark.registers]

BASE = 0x40020000
MAX, ENABLE, LOCK, CLEAR, MIN, STATUS = (BASE + 4 * n for n in range(6))
TICKS_PER_SECOND = 32768


def test_max_while_enabled(watchdog_evkit: Evkit, add_value: Callable[..., None]) -> None:
    """WDT_MAX keeps its value while the watchdog is enabled."""
    watchdog_evkit.write_register(STATUS, 1)
    watchdog_evkit.write_register(MAX, 0xFFFF)
    watchdog_evkit.write_register(ENABLE, 1)
    watchdog_evkit.write_register(MAX, 0x8000)
    enabled = watchdog_evkit.read_register(MAX)
    watchdog_evkit.write_register(ENABLE, 0)
    watchdog_evkit.write_register(MAX, 0x8000)
    disabled = watchdog_evkit.read_register(MAX)
    add_value("after_write_while_enabled", f"{enabled:#x}")
    add_value("after_write_while_disabled", f"{disabled:#x}")
    assert (enabled, disabled) == (0xFFFF, 0x8000)


def test_status_blocks_reset(watchdog_evkit: Evkit, analyzer: LogicAnalyzer) -> None:
    """There is no further reset while WDT_RESET of the previous one is set."""
    run(watchdog_evkit, analyzer, (0, 20), [])
    assert watchdog_evkit.read_register(STATUS) == 1
    watchdog_evkit.write_register(MAX, TICKS_PER_SECOND // 10)
    watchdog_evkit.write_register(ENABLE, 1)
    time.sleep(0.5)
    # The program still runs, and a reset would have cleared the register
    assert watchdog_evkit.read_register(ENABLE) == 1
    watchdog_evkit.write_register(ENABLE, 0)
    watchdog_evkit.write_register(STATUS, 1)
    watchdog_evkit.write_register(ENABLE, 1)
    watchdog_evkit.wait_for_reset()


def test_registers_after_reset(watchdog_evkit: Evkit, analyzer: LogicAnalyzer) -> None:
    """A reset by the watchdog clears its registers, except for WDT_STATUS."""
    run(watchdog_evkit, analyzer, (10, 20), [])
    values = [watchdog_evkit.read_register(address) for address in (MAX, ENABLE, MIN, STATUS)]
    assert values == [0, 0, 0, 1]


def test_halted_core(
    watchdog_evkit: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]
) -> None:
    """The watchdog also counts while the debugger halts the core.

    The program would feed it after 600 ms. This does not happen, because the core is halted before.
    """
    timeout = 1000
    debugger = watchdog_evkit.processes[-1]

    def start_and_halt() -> None:
        watchdog_evkit.watchdog(0, timeout, [600])
        time.sleep(0.3)
        debugger.send_signal(signal.SIGINT)

    capture = analyzer.capture_during(
        start_and_halt, 10e3, 15000, 1 << RUNNING | 1 << FEED, (RUNNING, "rise", 1000)
    )
    assert debugger.stdin is not None
    debugger.stdin.write(b"continue\n")
    debugger.stdin.flush()
    watchdog_evkit.wait_for_reset()
    assert capture.edges(FEED, 1) == [], "the core was not halted"
    (reset,) = capture.edges(RUNNING, 0)
    add_value("reset_after", reset / capture.rate * 1000, "ms")
    assert reset / capture.rate * 1000 == pytest.approx(timeout, rel=0.05)


def test_lock(watchdog_evkit: Evkit, add_value: Callable[..., None]) -> None:
    """With WDT_LOCK, the watchdog can be enabled, but not changed or disabled until a reset."""
    watchdog_evkit.write_register(STATUS, 1)
    watchdog_evkit.write_register(MAX, 0xFFFF)
    watchdog_evkit.write_register(LOCK, 1)
    watchdog_evkit.write_register(MAX, 0x8000)
    watchdog_evkit.write_register(LOCK, 0)
    maximum, lock = watchdog_evkit.read_register(MAX), watchdog_evkit.read_register(LOCK)
    watchdog_evkit.write_register(ENABLE, 1)
    watchdog_evkit.write_register(ENABLE, 0)
    enable = watchdog_evkit.read_register(ENABLE)
    if not enable:
        watchdog_evkit.write_register(ENABLE, 1)
    watchdog_evkit.wait_for_reset()
    after = watchdog_evkit.read_register(LOCK)
    add_value("max", f"{maximum:#x}")
    add_value("lock", lock)
    add_value("enable_after_writing_0", enable)
    add_value("lock_after_reset", after)
    assert after == 0
    assert (maximum, lock) == (0xFFFF, 1)
