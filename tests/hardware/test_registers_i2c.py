# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Behavior of the I2C controller, measured with direct register accesses."""

import time
from collections.abc import Callable, Iterator
from itertools import pairwise
from statistics import median

import pytest
from conftest import SCL, SDA
from evkit import Evkit
from logic_analyzer import Capture, LogicAnalyzer
from test_i2c import EEPROM_ID, ID, MISSING, get_bytes

pytestmark = [pytest.mark.drivers("i2c"), pytest.mark.registers]

BASE = 0x40010000
PRESCALE, CTRL, RX_FIFO, STATUS, TX_FIFO, CMD, RX_NUM_BYTES, CLR_RX_FIFO, READ_ADD_BYTES = (
    BASE + 4 * n for n in range(9)
)
HCLK = 36.864e6

ENABLE, RESET = 0x80, 0x01
NACK, BUSY, IRQ = 0x80, 0x40, 0x01
START, STOP, READ, WRITE, INT_ACK = 0x80, 0x40, 0x20, 0x10, 0x01

ADDRESS_W, ADDRESS_R = EEPROM_ID << 1, EEPROM_ID << 1 | 1


@pytest.fixture
def controller(i2c_evkit: Evkit, analyzer: LogicAnalyzer) -> Iterator[Evkit]:
    """The controller without interrupts, reset before and after the test."""

    def reset() -> None:
        i2c_evkit.write_register(CTRL, ENABLE | RESET)
        i2c_evkit.write_register(CTRL, ENABLE)
        i2c_evkit.write_register(PRESCALE, 72)

    reset()
    yield i2c_evkit
    reset()


def release_bus(analyzer: LogicAnalyzer) -> None:
    """End a read that was interrupted, otherwise the EEPROM could hold SDA low."""
    for _ in range(9):
        analyzer.pin(SCL, "od0")
        analyzer.pin(SCL, "od1")
    analyzer.pin(SCL, "od0")
    analyzer.pin(SDA, "od0")
    analyzer.pin(SCL, "od1")
    analyzer.pin(SDA, "od1")
    assert analyzer.read() >> SDA & 1


def run(
    evkit: Evkit,
    analyzer: LogicAnalyzer,
    data: list[int],
    command: int,
    rate: float = 20e6,
    samples: int = 30000,
) -> Capture:
    for byte in data:
        evkit.write_register(TX_FIFO, byte)
    return analyzer.capture_during(
        lambda: evkit.write_register(CMD, command),
        rate,
        samples,
        1 << SCL | 1 << SDA,
        (SDA, "fall", 2000),
    )


def test_scl_period(
    controller: Evkit,
    analyzer: LogicAnalyzer,
    add_chart: Callable[..., None],
    add_value: Callable[..., None],
) -> None:
    """A period of SCL is longer than the formula of the reference manual gives."""
    points = []
    for prescale in (5, 6, 7, 10, 17, 35, 72):
        controller.write_register(PRESCALE, prescale)
        capture = run(controller, analyzer, [ADDRESS_W, 0, 0], START | STOP | WRITE, 60e6, 32000)
        assert get_bytes(capture) == "S B0 ACK 00 ACK 00 ACK P"
        period = median(b - a for a, b in pairwise(capture.edges(SCL, 1))) / capture.rate
        calculated = 5 * (prescale + 1) / HCLK
        add_value(f"calculated_{prescale}", 1e-3 / calculated, "kHz")
        add_value(f"measured_{prescale}", 1e-3 / period, "kHz")
        points.append((prescale, (period - calculated) * 1e9))
        assert 50e-9 < period - calculated < 1.2e-6
    add_value("smallest_delay", min(delay for _, delay in points), "ns")
    add_value("largest_delay", max(delay for _, delay in points), "ns")
    add_chart(
        "Difference between the measured and the calculated period of SCL",
        "Value of I2C_CLK_PRESCALE",
        "Difference in ns",
        [("Measured", points)],
    )


def test_stop_without_flag(
    controller: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]
) -> None:
    """Without the STOP flag, the controller ends a transfer with a START and a STOP."""
    capture = run(controller, analyzer, [ADDRESS_W, 0, 0], START | WRITE)
    add_value("bus", get_bytes(capture))
    assert get_bytes(capture) == "S B0 ACK 00 ACK 00 ACK S P"


def test_nack_flag(
    controller: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]
) -> None:
    """Bit 7 of I2C_STATUS is 1 if the device did not acknowledge."""
    for name, address, expected in (("present", EEPROM_ID, 0), ("missing", MISSING, NACK)):
        run(controller, analyzer, [address << 1], START | STOP | WRITE)
        status = controller.read_register(STATUS)
        add_value(f"status_{name}", f"{status:#04x}")
        assert status & (NACK | BUSY) == expected


def test_interrupt_acknowledge(
    controller: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]
) -> None:
    """I2C_INT_ACK_CMD in the command that starts a transfer suppresses the flag at its end."""
    for name, flag, expected in (("without", 0, IRQ), ("with", INT_ACK, 0)):
        controller.write_register(CMD, INT_ACK)
        assert controller.read_register(STATUS) & IRQ == 0
        run(controller, analyzer, [ADDRESS_W, 0, 0], START | STOP | WRITE | flag)
        status = controller.read_register(STATUS)
        add_value(f"status_{name}_acknowledge", f"{status:#04x}")
        assert status & (BUSY | IRQ) == expected


def test_read_command_of_manual(
    controller: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]
) -> None:
    """The command 0xD0 of the read example writes all bytes of the FIFO and reads nothing."""
    controller.write_register(READ_ADD_BYTES, 2)
    controller.write_register(RX_NUM_BYTES, 1)
    # The EEPROM only receives two address bytes, so it does not store anything
    capture = run(controller, analyzer, [ADDRESS_W, 0, ADDRESS_R], 0xD0)
    add_value("bus", get_bytes(capture))
    assert get_bytes(capture) == "S B0 ACK 00 ACK B1 ACK P"


def test_read(controller: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]) -> None:
    """A read needs I2C_READ, and I2C_READ_ADD_BYTES without the bytes with the device address."""
    controller.write_register(READ_ADD_BYTES, 2)
    controller.write_register(RX_NUM_BYTES, 3)
    capture = run(controller, analyzer, [ADDRESS_W, 0, 0, ADDRESS_R], START | STOP | READ)
    add_value("bus", get_bytes(capture))
    assert get_bytes(capture) == "S B0 ACK 00 ACK 00 ACK S B1 ACK 20 ACK E0 ACK 0E NACK P"
    assert bytes(controller.read_register(RX_FIFO) for _ in range(3)) == ID


def test_read_without_write(
    controller: Evkit, analyzer: LogicAnalyzer, add_value: Callable[..., None]
) -> None:
    """A read that does not begin with a write stops after the address and never ends."""
    controller.write_register(READ_ADD_BYTES, 0)
    controller.write_register(RX_NUM_BYTES, 3)
    capture = run(controller, analyzer, [ADDRESS_R], START | STOP | READ)
    time.sleep(0.1)
    status = controller.read_register(STATUS)
    add_value("bus", get_bytes(capture))
    add_value("status_after_100_ms", f"{status:#04x}")
    controller.write_register(CTRL, ENABLE | RESET)
    release_bus(analyzer)
    assert "P" not in get_bytes(capture)
    assert status & BUSY
