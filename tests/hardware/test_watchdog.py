# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Measure when the watchdog resets the MAX22522. The program stays in RAM and starts again.

This needs dts/overlays/ram_split.overlay, otherwise the program crashes after the reset.
"""

import logging
from collections.abc import Callable

import pytest
from conftest import BANK1
from evkit import Evkit
from logic_analyzer import LogicAnalyzer

pytestmark = pytest.mark.drivers("watchdog")

logger = logging.getLogger(__name__)

RUNNING, FEED = BANK1[1, 0], BANK1[1, 4]
RATE = 10e3
# Error of the raw oscillator
TOLERANCE = 0.05


def run(
    evkit: Evkit, analyzer: LogicAnalyzer, window: tuple[int, int], feeds: list[int]
) -> tuple[float, list[float]]:
    """Return the times of the reset and of the feeds in ms after the start."""
    length = sum(feeds) + window[1] * 1.1 + 20
    capture = analyzer.capture_during(
        lambda: evkit.watchdog(*window, feeds),
        RATE,
        round(length * RATE / 1000),
        1 << RUNNING | 1 << FEED,
        (RUNNING, "rise", 1000),
    )
    evkit.wait_for_reset()
    resets = capture.edges(RUNNING, 0)
    assert len(resets) == 1, "no reset"
    scale = 1000 / capture.rate
    return resets[0] * scale, [index * scale for index in capture.edges(FEED, 0)]


def test_timeout(
    watchdog_evkit: Evkit,
    analyzer: LogicAnalyzer,
    add_chart: Callable[..., None],
    add_value: Callable[..., None],
) -> None:
    """Without feeding, the reset comes after the timeout."""
    points = []
    for timeout in (5, 20, 100, 250, 500, 1000, 1500, 2000):
        reset, _ = run(watchdog_evkit, analyzer, (0, timeout), [])
        points.append((timeout, (reset / timeout - 1) * 100))
        add_value(f"reset_{timeout}_ms", reset, "ms")
        # One period of the capture and the start of the watchdog
        assert reset == pytest.approx(timeout, rel=TOLERANCE, abs=0.3)
    add_chart(
        "Error of the timeout",
        "Timeout in ms",
        "Error in %",
        [("Measured", points)],
    )


def test_feed(watchdog_evkit: Evkit, analyzer: LogicAnalyzer) -> None:
    """Every feed starts the timeout again."""
    reset, feeds = run(watchdog_evkit, analyzer, (0, 100), [70] * 6)
    assert len(feeds) == 6
    assert reset - feeds[-1] == pytest.approx(100, rel=TOLERANCE)


def test_window(watchdog_evkit: Evkit, analyzer: LogicAnalyzer) -> None:
    """Feeding within the window is accepted, and feeding too early causes a reset."""
    reset, feeds = run(watchdog_evkit, analyzer, (50, 200), [60, 100, 180, 60, 40])
    # The reset can come before the pulse of the last feed ends
    assert len(feeds) == 5
    assert abs(reset - feeds[-1]) < 1


@pytest.mark.drivers("hwinfo", "watchdog")
def test_reset_cause(watchdog_evkit: Evkit, analyzer: LogicAnalyzer) -> None:
    """The cause stays set until it is cleared, also after the watchdog was started again."""
    show = "hwinfo reset_cause show"
    run(watchdog_evkit, analyzer, (0, 20), [])
    assert "watchdog" in watchdog_evkit.command(show)
    watchdog_evkit.command("hwinfo reset_cause clear")
    assert "No reset cause set" in watchdog_evkit.command(show)
    run(watchdog_evkit, analyzer, (0, 20), [])
    assert "watchdog" in watchdog_evkit.command(show)
