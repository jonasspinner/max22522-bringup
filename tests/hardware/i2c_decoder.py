# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Decode I2C transfers in a capture."""

from logic_analyzer import Capture

# Start and end sample, and "S", "P", or a byte with its acknowledge bit
Event = tuple[int, int, str]


def decode(capture: Capture, scl: int, sda: int) -> list[Event]:
    events: list[Event] = []
    bits: list[tuple[int, int]] = []
    previous: tuple[int, int] | None = None
    for index, value in capture.changes:
        current = (value >> scl & 1, value >> sda & 1)
        if previous is not None:
            if previous[0] and current[0] and previous[1] != current[1]:
                events.append((index, index, "P" if current[1] else "S"))
                bits = []
            elif not previous[0] and current[0]:
                bits.append((index, current[1]))
                if len(bits) == 9:
                    byte = int("".join(str(bit) for _, bit in bits[:8]), 2)
                    acknowledge = "NACK" if bits[8][1] else "ACK"
                    events.append((bits[0][0], bits[8][0], f"{byte:02X} {acknowledge}"))
                    bits = []
        previous = current
    return events
