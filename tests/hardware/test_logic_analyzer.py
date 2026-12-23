# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check the logic analyzer with its own signals. Nothing may be connected to port E."""

from itertools import pairwise
from pathlib import Path

import pytest
from logic_analyzer import AnalyzerError, LogicAnalyzer

pytestmark = pytest.mark.disconnected

PWM = LogicAnalyzer.PWM_PIN
COUNTER = LogicAnalyzer.COUNTER_PIN


@pytest.mark.parametrize("pin", range(16))
def test_pin(analyzer: LogicAnalyzer, pin: int) -> None:
    if pin == 1:
        pytest.skip("PE1 is not on the headers and does not react")
    for mode, level in (("up", 1), ("down", 0), ("1", 1), ("0", 0), ("od0", 0)):
        analyzer.pin(pin, mode)
        assert analyzer.read() >> pin & 1 == level, mode


@pytest.mark.parametrize("rate", [1e6, 4e6, 10e6, 16e6, 20e6, 24e6, 30e6, 40e6, 48e6, 60e6])
def test_capture_rate(analyzer: LogicAnalyzer, rate: float) -> None:
    """Every edge has to be where the PWM signal puts it, within one sample."""
    period, pulse = 24 * 97, 24 * 31
    analyzer.pwm(period, pulse)
    capture = analyzer.capture(rate, 32000, 1 << PWM)
    rising = capture.edges(PWM, 1)
    falling = capture.edges(PWM, 0)
    samples_per_period = period / analyzer.clock * capture.rate
    assert len(rising) == pytest.approx(32000 / samples_per_period, abs=1)
    for n, index in enumerate(rising):
        assert index - rising[0] == pytest.approx(n * samples_per_period, abs=1)
    for n, index in enumerate(falling):
        assert index - falling[0] == pytest.approx(n * samples_per_period, abs=1)
    width = next(f for f in falling if f > rising[0]) - rising[0]
    assert width == pytest.approx(pulse / analyzer.clock * capture.rate, abs=1)


@pytest.mark.parametrize("rate", [1e6, 10e6, 20e6])
def test_capture_full_buffer(analyzer: LogicAnalyzer, rate: float) -> None:
    """The buffer consists of several DMA blocks, no sample may be lost between them."""
    period = 24 * 1009
    analyzer.pwm(period, period // 2)
    capture = analyzer.capture(rate, analyzer.max_samples, 1 << PWM)
    rising = capture.edges(PWM, 1)
    samples_per_period = period / analyzer.clock * capture.rate
    assert len(rising) == pytest.approx(analyzer.max_samples / samples_per_period, abs=1)
    for n, index in enumerate(rising):
        assert index - rising[0] == pytest.approx(n * samples_per_period, abs=1)


@pytest.mark.parametrize(("rate", "samples"), [(80e6, 1000), (24e6, 32001)])
def test_capture_too_fast(analyzer: LogicAnalyzer, rate: float, samples: int) -> None:
    with pytest.raises(AnalyzerError, match="rate too high"):
        analyzer.capture(rate, samples)


@pytest.mark.parametrize("edge", ["rise", "fall"])
def test_trigger(analyzer: LogicAnalyzer, edge: str) -> None:
    """The capture starts less than 1 us after the edge."""
    analyzer.pwm(48000, 24000)
    for _ in range(5):
        capture = analyzer.capture(10e6, 3000, 1 << PWM, (PWM, edge, 100))
        levels = capture.levels(PWM)
        assert levels[0] == (0, int(edge == "rise"))
        assert 990 <= levels[1][0] <= 1000


def test_trigger_timeout(analyzer: LogicAnalyzer) -> None:
    analyzer.pin(3, "down")
    with pytest.raises(AnalyzerError, match="no trigger"):
        analyzer.capture(1e6, 100, trigger=(3, "rise", 50))


def test_counter(analyzer: LogicAnalyzer) -> None:
    """Generate edges with the pulls of the pin, so that no wire is needed."""
    analyzer.pin(COUNTER, "down")
    analyzer.count_start()
    for _ in range(25):
        analyzer.pull(COUNTER, "up")
        analyzer.pull(COUNTER, "down")
    edges, seconds = analyzer.count_stop()
    assert edges == 25
    assert 0.01 < seconds < 5


def test_vcd(analyzer: LogicAnalyzer, tmp_path: Path) -> None:
    analyzer.pwm(2400, 600)
    capture = analyzer.capture(10e6, 1000, 1 << PWM)
    path = tmp_path / "pwm.vcd"
    capture.write_vcd(path, {PWM: "pwm"})
    text = path.read_text()
    times = [int(line[1:]) for line in text.splitlines() if line.startswith("#")]
    assert "$var wire 1 * pwm $end" in text
    assert times[-1] == 100_000_000
    assert all(a < b for a, b in pairwise(times))
