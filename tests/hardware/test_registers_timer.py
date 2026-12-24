# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Behavior of the clock control and the enhanced timer, measured at its output GPIO1_3."""

from collections.abc import Callable, Iterator

import pytest
from conftest import PWM
from evkit import Evkit
from logic_analyzer import LogicAnalyzer
from test_pwm import measure

pytestmark = pytest.mark.registers

CLOCK = 0x40030000
SOURCE, PLL_CFG, OPT = CLOCK + 0x04, CLOCK + 0x08, CLOCK + 0x0C
CLK_CTRL_EN = 0x40
EXT_NOT_INT = 0x20
COMMIT, PLL_OUT_SEL = 0x80, 0x01

TIMER = 0x40080000
LIMIT, COMPARE, CONFIG = TIMER + 0x04, TIMER + 0x08, TIMER + 0x0C
PWM_CONTINUOUS = 0x03
CYCLES = 1000


def set_clock(evkit: Evkit, opt: int, source: int, pll_cfg: int) -> None:
    evkit.write_register(OPT, 0)
    evkit.write_register(SOURCE, 0)
    if opt:
        evkit.write_register(OPT, opt)
    evkit.write_register(SOURCE, source)
    if opt:
        evkit.write_register(PLL_CFG, COMMIT | pll_cfg)
        assert evkit.read_register(PLL_CFG) & COMMIT == 0


@pytest.fixture
def timer(pwm_evkit: Evkit, analyzer: LogicAnalyzer) -> Iterator[Evkit]:
    pwm_evkit.write_register(LIMIT, CYCLES - 1)
    pwm_evkit.write_register(COMPARE, CYCLES // 2)
    pwm_evkit.write_register(CONFIG, PWM_CONTINUOUS)
    yield pwm_evkit
    pwm_evkit.write_register(CONFIG, 0)
    # The clock that the program was built for
    set_clock(pwm_evkit, CLK_CTRL_EN, EXT_NOT_INT, PLL_OUT_SEL)


@pytest.mark.drivers("clock_control", "pwm", "counter")
@pytest.mark.parametrize(
    ("opt", "source", "pll_cfg", "expected"),
    [
        pytest.param(CLK_CTRL_EN, EXT_NOT_INT, PLL_OUT_SEL, 36.864e6, id="pll_precision"),
        pytest.param(CLK_CTRL_EN, EXT_NOT_INT | 1, PLL_OUT_SEL, 18.432e6, id="pll_precision_div2"),
        pytest.param(CLK_CTRL_EN, 0, 19 << 2 | PLL_OUT_SEL, 36.864e6, id="pll_raw"),
        pytest.param(0, 0, 0, 18.432e6, id="raw"),
        pytest.param(0, 2, 0, 6.144e6, id="raw_div3"),
        pytest.param(0, 15, 0, 1.152e6, id="raw_div16"),
    ],
)
def test_clock(
    timer: Evkit,
    analyzer: LogicAnalyzer,
    opt: int,
    source: int,
    pll_cfg: int,
    expected: float,
    add_value: Callable[..., None],
) -> None:
    """The timer follows HCLK for all clock sources. MCU_CLK_DIV also works if CLK_CTRL_EN is 0."""
    set_clock(timer, opt, source, pll_cfg)
    period = CYCLES / expected
    capture = analyzer.capture(5e6, round(20 * period * 5e6), 1 << PWM)
    frequency = CYCLES / measure(capture)[0]
    add_value("hclk", frequency / 1e6, "MHz")
    add_value("nominal", expected / 1e6, "MHz")
    # Limits of the data sheet for the raw oscillator
    assert frequency == pytest.approx(expected, rel=0.01 if source & EXT_NOT_INT else 0.05)


@pytest.mark.drivers("pwm")
def test_compare_zero(
    timer: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]
) -> None:
    """TIMER_COMPARE = 0 gives the same pulse of one cycle as 1."""
    for compare in (0, 1, 2):
        timer.write_register(COMPARE, compare)
        period, high = measure(analyzer.capture(60e6, 32000, 1 << PWM))
        cycles = CYCLES * high / period
        add_value(f"pulse_{compare}", cycles, "cycles")
        assert cycles == pytest.approx(max(compare, 1), abs=0.3)


@pytest.mark.drivers("pwm")
def test_constant_levels(timer: Evkit, analyzer: LogicAnalyzer) -> None:
    """The output is high if TIMER_COMPARE is above TIMER_LIMIT, and low without the timer."""
    timer.write_register(COMPARE, CYCLES)
    assert analyzer.capture(20e6, 10000, 1 << PWM).levels(PWM) == [(0, 1)]
    timer.write_register(CONFIG, 0)
    assert analyzer.capture(20e6, 10000, 1 << PWM).levels(PWM) == [(0, 0)]
