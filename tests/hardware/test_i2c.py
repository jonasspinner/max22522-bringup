# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check the I2C signals of the MAX22522. The EEPROM has to be connected with the shunts of J20.

The tests only read from the EEPROM.
"""

from collections.abc import Callable
from itertools import pairwise
from statistics import median

import pytest
from conftest import SCL, SDA
from evkit import Evkit
from i2c_decoder import decode
from logic_analyzer import Capture, LogicAnalyzer

pytestmark = pytest.mark.drivers("i2c")

EEPROM_ID = 0x58
MISSING = 0x51
ID = bytes([0x20, 0xE0, 0x0E])

EIO = 5
ENOTSUP = 134

# Limits of the I2C specification for the low and the high time of SCL
LIMITS = {100: (4.7e-6, 4.0e-6), 400: (1.3e-6, 0.6e-6), 1000: (0.5e-6, 0.26e-6)}


def transfer(
    evkit: Evkit,
    analyzer: LogicAnalyzer,
    address: int,
    data: bytes,
    read: int,
    rate: float = 20e6,
    samples: int = 160000,
) -> tuple[int, bytes, Capture]:
    # The capture has to wait for the START before the command is sent
    capture = analyzer.capture_during(
        lambda: evkit.i2c_start(address, data, read),
        rate=rate,
        samples=samples,
        mask=1 << SCL | 1 << SDA,
        trigger=(SDA, "fall", 2000),
    )
    return *evkit.i2c_result(), capture


def get_bytes(capture: Capture) -> str:
    """The START is the trigger, so it is not in the capture."""
    text = "S " + " ".join(text for _, _, text in decode(capture, SCL, SDA))
    # i2c_bitbang of Zephyr begins every transfer with an additional START and STOP
    return text.removeprefix("S P ")


@pytest.mark.parametrize("speed", [100, 400, 1000])
def test_register_read(
    i2c_evkit: Evkit, analyzer: LogicAnalyzer, speed: int, add_value: Callable[..., None]
) -> None:
    """Read with a repeated START. SCL keeps the limits of the I2C specification."""
    if i2c_evkit.i2c_speed(speed) == -ENOTSUP and speed == 1000:
        pytest.skip("speed is not supported by the driver")
    # The higher rate resolves the shorter periods, but its capture is too short for 100 kHz
    rate, samples = (20e6, 160000) if speed == 100 else (60e6, 32000)
    result, data, capture = transfer(
        i2c_evkit, analyzer, EEPROM_ID, bytes(2), 3, rate=rate, samples=samples
    )
    i2c_evkit.i2c_speed(100)
    assert (result, data) == (0, ID)
    assert get_bytes(capture) == "S B0 ACK 00 ACK 00 ACK S B1 ACK 20 ACK E0 ACK 0E NACK P"

    levels = capture.levels(SCL)
    low = [b - a for (a, level), (b, _) in pairwise(levels) if not level]
    high = [b - a for (a, level), (b, _) in pairwise(levels[1:]) if level]
    period = median(b - a for a, b in pairwise(capture.edges(SCL, 1))) / capture.rate
    add_value("scl", 1e-3 / period, "kHz")
    add_value("shortest_low", min(low) / capture.rate * 1e6, "us")
    add_value("shortest_high", min(high) / capture.rate * 1e6, "us")
    assert 1 / period < speed * 1e3
    # One sample is the resolution
    assert (min(low) + 1) / capture.rate >= LIMITS[speed][0]
    assert (min(high) + 1) / capture.rate >= LIMITS[speed][1]


@pytest.mark.parametrize("read", [0, 2])
def test_missing_device(i2c_evkit: Evkit, analyzer: LogicAnalyzer, read: int) -> None:
    """A transfer ends after the address if no device answers, and returns an error."""
    result, _, capture = transfer(i2c_evkit, analyzer, MISSING, bytes(2), read)
    assert result == -EIO
    assert get_bytes(capture) == "S A2 NACK P"


def test_read_without_write(i2c_evkit: Evkit, analyzer: LogicAnalyzer) -> None:
    """The controller cannot do this. The driver has to use software or return an error."""
    i2c_evkit.i2c_start(EEPROM_ID, bytes(2))
    assert i2c_evkit.i2c_result()[0] == 0
    i2c_evkit.i2c_start(EEPROM_ID, b"", 3)
    result, data = i2c_evkit.i2c_result()
    assert (result, data) in ((0, ID), (-ENOTSUP, b""))


@pytest.mark.parametrize("pin", [SCL, SDA], ids=["SCL", "SDA"])
def test_stuck_line(i2c_evkit: Evkit, analyzer: LogicAnalyzer, pin: int) -> None:
    """The driver must return while the Nucleo holds a line low, and work again afterwards."""
    analyzer.pin(pin, "od0")
    i2c_evkit.i2c_start(EEPROM_ID, bytes(2), 3)
    result, data = i2c_evkit.i2c_result()
    analyzer.pin(pin, "in")
    print(f"result {result}, data {data.hex()}")
    assert result < 0 or data != ID
    i2c_evkit.i2c_start(EEPROM_ID, bytes(2), 3)
    assert i2c_evkit.i2c_result() == (0, ID)
