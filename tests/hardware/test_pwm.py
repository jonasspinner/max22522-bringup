# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check the PWM output of the MAX22522 at GPIO1_3."""

from collections.abc import Callable
from statistics import mean

import pytest
from conftest import PWM
from evkit import Evkit
from logic_analyzer import Capture, LogicAnalyzer

pytestmark = pytest.mark.drivers("pwm")

EINVAL = 22


def record(analyzer: LogicAnalyzer, period: float) -> Capture:
    """Record at least 10 periods, given in seconds. A cycle of 27 ns needs the highest rate."""
    rate = 60e6 if period < 40e-6 else 5e6
    return analyzer.capture(rate, max(1000, round(12 * period * rate)), 1 << PWM)


def measure(capture: Capture) -> tuple[float, float]:
    """Return the period and the duration of the high level in seconds."""
    rising, falling = capture.edges(PWM, 1), capture.edges(PWM, 0)
    falling = [index for index in falling if index > rising[0]]
    high = mean(b - a for a, b in zip(rising, falling, strict=False))
    return (rising[-1] - rising[0]) / (len(rising) - 1) / capture.rate, high / capture.rate


@pytest.mark.parametrize("inverted", [False, True], ids=["normal", "inverted"])
@pytest.mark.parametrize(
    ("period", "pulse"),
    [(100000, 25000), (1000, 1), (1000, 250), (1000, 999), (20, 7)],
)
def test_signal(
    pwm_evkit: Evkit,
    analyzer: LogicAnalyzer,
    period: int,
    pulse: int,
    inverted: bool,
    add_value: Callable[..., None],
) -> None:
    """Measure period and pulse, whose resolution is one cycle of the system clock."""
    result, rate = pwm_evkit.pwm(period, pulse, inverted)
    assert result == 0
    capture = record(analyzer, period / rate)
    measured, high = measure(capture)
    add_value("frequency", 1e-3 / measured, "kHz")
    add_value("high", 100 * high / measured, "%")
    assert measured == pytest.approx(period / rate, rel=0.01)
    expected = (period - pulse if inverted else pulse) / rate
    assert high == pytest.approx(expected, rel=0.01, abs=0.5 / rate)


@pytest.mark.parametrize("inverted", [False, True], ids=["normal", "inverted"])
@pytest.mark.parametrize("pulse", [0, 1000])
def test_constant(pwm_evkit: Evkit, analyzer: LogicAnalyzer, pulse: int, inverted: bool) -> None:
    """A duty cycle of 0 % and 100 % has no edges, also after another duty cycle."""
    for before in (500, 0, 1000):
        assert pwm_evkit.pwm(1000, before)[0] == 0
        assert pwm_evkit.pwm(1000, pulse, inverted)[0] == 0
        capture = analyzer.capture(20e6, 10000, 1 << PWM)
        assert capture.levels(PWM) == [(0, int((pulse == 1000) != inverted))]


def test_change(pwm_evkit: Evkit, analyzer: LogicAnalyzer) -> None:
    """A shorter period starts immediately, also if the counter is already above it."""
    for _ in range(5):
        # About two minutes, so the counter is far above the next period
        assert pwm_evkit.pwm(2**32 - 1, 2**31)[0] == 0
        result, rate = pwm_evkit.pwm(1000, 250)
        assert result == 0
        measured, high = measure(record(analyzer, 1000 / rate))
        assert measured == pytest.approx(1000 / rate, rel=0.01)
        assert high / measured == pytest.approx(0.25, abs=0.01)


def test_invalid(pwm_evkit: Evkit) -> None:
    """A period of 0 and a pulse longer than the period return an error."""
    assert pwm_evkit.pwm(0, 0)[0] == -EINVAL
    assert pwm_evkit.pwm(1000, 1001)[0] == -EINVAL
