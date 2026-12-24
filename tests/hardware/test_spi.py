# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check the SPI signals of the MAX22522. Bank 2 has to be connected to the Nucleo.

The tests only read from the SPI EEPROM at chip select CS0. Other data is sent with GPIO2_0 as chip
select, where the Nucleo is the target.
"""

from collections.abc import Callable
from itertools import pairwise
from statistics import mean, median

import pytest
from conftest import BANK2
from evkit import SPI_PATTERN, Evkit
from logic_analyzer import SPI_REPLY, LogicAnalyzer
from spi_decoder import decode

pytestmark = pytest.mark.drivers("spi")

CS_GPIO, CS0, SCLK, MISO, MOSI = (BANK2[2, pin] for pin in range(5))
EINVAL = 22


@pytest.mark.parametrize("size", [1, 16, 17, 100])
@pytest.mark.parametrize("frequency", [200e3, 1e6, 10e6])
@pytest.mark.parametrize("mode", range(4))
def test_target(
    spi_evkit: Evkit, analyzer: LogicAnalyzer, mode: int, frequency: float, size: int
) -> None:
    """Compare the data in both directions with the Nucleo as target."""
    spi_evkit.spi_config(1, mode, frequency)
    received = analyzer.spi_target(lambda: spi_evkit.spi_transfer(size), mode, size, CS_GPIO)
    assert spi_evkit.spi_result() == (0, SPI_REPLY[:size])
    assert received == SPI_PATTERN[:size]


@pytest.mark.parametrize("mode", range(4))
def test_signals(
    spi_evkit: Evkit, analyzer: LogicAnalyzer, mode: int, add_value: Callable[..., None]
) -> None:
    """Check polarity, phase, frequency, and chip select over three blocks of the controller."""
    size = 40
    spi_evkit.spi_config(1, mode, 1e6)
    # Sets the idle level of SCLK
    spi_evkit.spi_transfer(1)
    assert spi_evkit.spi_result()[0] == 0
    mask = 1 << CS_GPIO | 1 << CS0 | 1 << SCLK | 1 << MISO | 1 << MOSI
    analyzer.decoder = lambda capture: decode(capture, SCLK, MOSI, MISO, mode)
    capture = analyzer.capture_during(
        lambda: spi_evkit.spi_transfer(size), 20e6, 20000, mask, (CS_GPIO, "fall", 2000)
    )
    assert spi_evkit.spi_result()[0] == 0

    sent = [int(text.split()[0], 16) for _, _, text in decode(capture, SCLK, MOSI, MISO, mode)]
    assert bytes(sent) == SPI_PATTERN[:size]

    edges = capture.edges(SCLK, 1)
    assert len(edges) == 8 * size
    frequency = capture.rate / median(b - a for a, b in pairwise(edges))
    add_value("sclk", frequency / 1e3, "kHz")
    assert 0.9e6 < frequency < 1.02e6

    assert capture.levels(SCLK)[0][1] == capture.levels(SCLK)[-1][1] == mode >> 1
    (release,) = capture.edges(CS_GPIO, 1)
    assert release > capture.levels(SCLK)[-1][0]
    assert capture.levels(CS0) == [(0, 1)], "the EEPROM was selected"


@pytest.mark.parametrize("frequency", [200e3, 1e6, 10e6])
def test_eeprom(
    spi_evkit: Evkit,
    analyzer: LogicAnalyzer,
    frequency: float,
    add_value: Callable[..., None],
) -> None:
    """Chip select CS0 of the controller has to stay active over several blocks."""
    size = 40
    spi_evkit.spi_config(0, 0, frequency)
    mask = 1 << CS0 | 1 << SCLK | 1 << MISO | 1 << MOSI
    analyzer.decoder = lambda capture: decode(capture, SCLK, MOSI, MISO, 0)
    # The Nucleo can only record fast signals for a short time
    rate, samples = (60e6, 30000) if frequency > 3e6 else (20e6, 90000)
    capture = analyzer.capture_during(
        lambda: spi_evkit.spi_read(size), rate, samples, mask, (CS0, "fall", 2000)
    )
    result, data = spi_evkit.spi_result()
    events = decode(capture, SCLK, MOSI, MISO, 0)
    periods = [b - a for a, b in pairwise(capture.edges(SCLK, 1))]
    # Without the pauses between the blocks. The rounding to samples needs the mean of all others.
    periods = [period for period in periods if period < 1.5 * min(periods)]
    add_value("sclk", capture.rate / mean(periods) / 1e3, "kHz")
    pairs = [bytes.fromhex(text) for _, _, text in events]
    assert result == 0
    assert bytes(sent for sent, _ in pairs) == b"\x03" + bytes(3 + size)
    assert bytes(received for _, received in pairs)[4:] == data
    assert len(capture.edges(CS0, 1)) == 1
    assert len(capture.edges(CS0, 0)) == 0
