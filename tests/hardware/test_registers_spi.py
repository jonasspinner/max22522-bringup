# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Behavior of the SPI controller, measured with direct register accesses.

The SPI EEPROM contains the firmware of the kit. If it is selected, it only gets read commands.
"""

from collections.abc import Callable, Iterator

import pytest
from conftest import BANK2
from evkit import SPI_PATTERN, Evkit
from logic_analyzer import SPI_REPLY, LogicAnalyzer

pytestmark = [pytest.mark.drivers("spi"), pytest.mark.registers]

BASE = 0x48009000
GEN_CONFIG, SCLK_CONFIG, TRANSFER_CONFIG = BASE + 0x04, BASE + 0x08, BASE + 0x10
RD_BUFF, WR_BUFF = BASE + 0x2C, BASE + 0x3C
GPIO2_ALT_FUNC = 0x40000028
GPIO2_CS1 = 0x01
IRQ = 3
HCLK = 36.864e6

START = 0x11
CS1_ENABLE, CS0_ENABLE, CS_POL = 0x10, 0x08, 0x04

CS_GPIO, CS0, SCLK, MISO, MOSI = (BANK2[2, pin] for pin in range(5))
# Read from address 0 of the EEPROM
READ = b"\x03\x00\x00\x00"


@pytest.fixture
def controller(spi_evkit: Evkit, analyzer: LogicAnalyzer) -> Iterator[Evkit]:
    """The controller without the interrupt handler of the driver, all chip selects are inactive."""
    spi_evkit.disable_irq(IRQ)
    spi_evkit.write_register(TRANSFER_CONFIG, CS_POL)
    yield spi_evkit
    spi_evkit.write_register(TRANSFER_CONFIG, CS_POL)


def write_block(evkit: Evkit, data: bytes) -> None:
    """The first byte is the lowest one of the first register."""
    data += bytes(-len(data) % 4)
    for offset in range(0, len(data), 4):
        evkit.write_register(WR_BUFF + offset, int.from_bytes(data[offset : offset + 4], "little"))


def start(evkit: Evkit, config: int, size: int) -> None:
    evkit.write_register(TRANSFER_CONFIG, config | (8 * size - 1) << 8)
    evkit.write_register(GEN_CONFIG, START)


@pytest.mark.parametrize("polarity", [1, 0])
def test_chip_select_polarity(
    controller: Evkit, analyzer: LogicAnalyzer, polarity: int, add_value: Callable[..., None]
) -> None:
    """CS0 is active low if CS_POL is 1, and active high if it is 0."""
    write_block(controller, READ)
    controller.write_register(SCLK_CONFIG, 36)
    capture = analyzer.capture_during(
        lambda: start(controller, CS0_ENABLE | (CS_POL if polarity else 0), len(READ)),
        20e6,
        2000,
        1 << CS0 | 1 << SCLK | 1 << MOSI,
        (CS0, "fall" if polarity else "rise", 2000),
    )
    clocks = capture.edges(SCLK, 1)
    assert len(clocks) == 8 * len(READ)
    levels = capture.levels(CS0)
    assert len(levels) == 2, "chip select is not released after the transfer"
    active, (release, idle) = levels[0][1], levels[1]
    add_value("active_level", active)
    assert clocks[-1] < release
    assert (active, idle) == (1 - polarity, polarity)


@pytest.mark.parametrize("polarity", [1, 0])
def test_disabled_chip_select(controller: Evkit, analyzer: LogicAnalyzer, polarity: int) -> None:
    """Disabled chip selects have the level of CS_POL, for both CS0 and CS1."""
    alt_func = controller.read_register(GPIO2_ALT_FUNC)
    controller.write_register(GPIO2_ALT_FUNC, alt_func | GPIO2_CS1)
    controller.write_register(TRANSFER_CONFIG, CS_POL if polarity else 0)
    pins = analyzer.read()
    controller.write_register(TRANSFER_CONFIG, CS_POL)
    controller.write_register(GPIO2_ALT_FUNC, alt_func)
    assert (pins >> CS0 & 1, pins >> CS_GPIO & 1) == (polarity, polarity)


def test_divider(
    controller: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]
) -> None:
    """SCLK is HCLK divided by CLK_DIV without its lowest bit."""
    write_block(controller, READ)
    for divider in (4, 5, 6, 7, 10, 37, 254):
        # Chip select settles for 256 cycles, because the analyzer starts late after its trigger
        controller.write_register(SCLK_CONFIG, 0xFF << 8 | divider)
        capture = analyzer.capture_during(
            lambda: start(controller, CS0_ENABLE | CS_POL, len(READ)),
            60e6,
            20000,
            1 << CS0 | 1 << SCLK,
            (CS0, "fall", 2000),
        )
        clocks = capture.edges(SCLK, 1)
        assert len(clocks) == 8 * len(READ)
        measured = HCLK * (clocks[-1] - clocks[0]) / (len(clocks) - 1) / capture.rate
        add_value(f"measured_divider_{divider}", measured)
        assert measured == pytest.approx(divider & ~1, rel=0.02)


@pytest.mark.parametrize("divider", [4, 6])
@pytest.mark.parametrize("mode", range(4))
def test_last_bit(
    controller: Evkit,
    analyzer: LogicAnalyzer,
    mode: int,
    divider: int,
    add_value: Callable[..., None],
) -> None:
    """With a divider of 4, modes 1 and 3 do not store the last received bit of a transfer.

    It keeps the value that the buffer had there before, here 0.
    """
    size = 16
    data = SPI_PATTERN[:size]
    config = CS_POL | mode
    # Fill the whole buffer with zeros, without a selected device. It cannot be written directly.
    analyzer.pin(MISO, "0")
    controller.write_register(SCLK_CONFIG, 36)
    start(controller, CS_POL, size)
    assert controller.read_register(RD_BUFF + size - 4) == 0
    analyzer.pin(MISO, "in")
    controller.write_register(SCLK_CONFIG, divider)
    controller.write_register(TRANSFER_CONFIG, config)
    write_block(controller, data)

    def transfer() -> None:
        # The driver has configured the pin as active low
        controller.set(2, 0, 1)
        start(controller, config, size)
        controller.set(2, 0, 0)

    sent = analyzer.spi_target(transfer, mode, size, CS_GPIO)
    received = b"".join(
        controller.read_register(RD_BUFF + offset).to_bytes(4, "little")
        for offset in range(0, size, 4)
    )
    wrong = int.from_bytes(received, "big") ^ int.from_bytes(SPI_REPLY[:size], "big")
    add_value("wrong_bits", f"{wrong:#x}")
    assert sent == data
    if divider == 4 and mode & 1:
        assert wrong == 1
    else:
        assert wrong == 0
