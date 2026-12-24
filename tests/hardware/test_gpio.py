# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check the GPIO driver of the MAX22522 with the logic analyzer."""

import time
from collections.abc import Callable
from itertools import pairwise
from statistics import median

import pytest
from evkit import Evkit
from logic_analyzer import LogicAnalyzer

Wire = tuple[int, int, int]


@pytest.mark.drivers("gpio")
def test_output(evkit: Evkit, analyzer: LogicAnalyzer, wire: Wire) -> None:
    """Only the pin of the Nucleo that is connected follows the output."""
    bank, pin, port_pin = wire
    for n in range(16):
        analyzer.pin(n, "down")
    evkit.configure(bank, pin, "oh0")
    low = analyzer.read()
    evkit.set(bank, pin, 1)
    high = analyzer.read()
    assert low >> port_pin & 1 == 0
    assert low ^ high == 1 << port_pin


@pytest.mark.drivers("gpio")
def test_input(evkit: Evkit, analyzer: LogicAnalyzer, wire: Wire) -> None:
    """The input follows the connected pin of the Nucleo."""
    bank, pin, port_pin = wire
    for level in (1, 0, 1, 0):
        analyzer.pin(port_pin, str(level))
        assert evkit.get(bank, pin) == level


@pytest.mark.parametrize(("edge", "edges"), [("rise", 25), ("fall", 25), ("both", 50)])
@pytest.mark.parametrize("bank", [1, 2])
@pytest.mark.drivers("gpio")
def test_interrupt_count(
    request: pytest.FixtureRequest,
    evkit: Evkit,
    analyzer: LogicAnalyzer,
    bank: int,
    edge: str,
    edges: int,
) -> None:
    """Every selected edge at GPIO1_0 and GPIO2_0 causes one interrupt."""
    if bank == 2 and not request.config.getoption("--bank2"):
        pytest.skip("needs --bank2")
    port_pin = {1: 9, 2: 10}[bank]
    analyzer.pin(port_pin, "0")
    evkit.irq_start(bank, edge)
    for _ in range(25):
        analyzer.pin(port_pin, "1")
        analyzer.pin(port_pin, "0")
    assert evkit.irq_stop()[0] == edges


@pytest.mark.parametrize("frequency", [4000, 10000, 20000])
@pytest.mark.drivers("gpio")
def test_interrupt_rate(
    evkit: Evkit, analyzer: LogicAnalyzer, frequency: int, add_value: Callable[..., None]
) -> None:
    """Interrupts are counted at a constant frequency. The clocks may differ by 3 %."""
    period = round(analyzer.clock / frequency)
    analyzer.pwm(period, period // 2)
    evkit.irq_start(1, "rise")
    time.sleep(0.5)
    edges, seconds = evkit.irq_stop()
    add_value("counted", edges / seconds, "Hz")
    assert edges / seconds == pytest.approx(frequency, rel=0.03)


@pytest.mark.drivers("clock_control")
def test_busy_wait(evkit: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]) -> None:
    """Compare the clock of the MAX22522 with the one of the Nucleo.

    The difference between two waits does not contain the time to change the pin, and the median
    ignores the waits that were extended by an interrupt.
    """
    evkit.configure(1, 3, "oh0")
    widths = []
    for half_period in (500, 1500):
        evkit.send(f"evkit square 1 3 {half_period} 40")
        capture = analyzer.capture(1e6, 60 * half_period, 1 << 0, (0, "rise", 1000))
        evkit.wait()
        edges = [index for index, _ in capture.levels(0)[1:]]
        assert len(edges) >= 50
        widths.append(median(b - a for a, b in pairwise(edges)) / capture.rate)
    add_value("wait_1_ms", (widths[1] - widths[0]) * 1e3, "ms")
    assert widths[1] - widths[0] == pytest.approx(1e-3, rel=0.03)
