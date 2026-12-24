# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check the logic analyzer on a pin without a wire, while the others stay connected."""

import pytest
from logic_analyzer import AnalyzerError, LogicAnalyzer

# PE12 is not connected
PIN = 12


def test_capture_after_timeout(analyzer: LogicAnalyzer) -> None:
    """A capture that got no trigger does not affect the next one."""
    analyzer.pin(PIN, "down")
    with pytest.raises(AnalyzerError, match="no trigger"):
        analyzer.capture(1e6, 5000, 1 << PIN, (PIN, "rise", 10))
    analyzer.pin(PIN, "up")
    for samples in (100, 2000):
        capture = analyzer.capture(1e6, samples, 1 << PIN)
        assert capture.levels(PIN) == [(0, 1)]
