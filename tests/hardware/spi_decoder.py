# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Decode SPI transfers in a capture."""

from logic_analyzer import Capture

# Start and end sample, and the bytes of MOSI and MISO
Event = tuple[int, int, str]


def decode(capture: Capture, sclk: int, mosi: int, miso: int, mode: int) -> list[Event]:
    """Sample both lines at the edge that the mode defines."""
    sample_level = 1 if mode in (0, 3) else 0
    events: list[Event] = []
    bits: list[tuple[int, int, int]] = []
    previous: int | None = None
    for index, value in capture.changes:
        # The data lines may change in the same sample as the clock, so use the value before it
        if (
            previous is not None
            and (previous ^ value) >> sclk & 1
            and value >> sclk & 1 == sample_level
        ):
            bits.append((index, previous >> mosi & 1, previous >> miso & 1))
            if len(bits) == 8:
                sent = int("".join(str(bit) for _, bit, _ in bits), 2)
                received = int("".join(str(bit) for _, _, bit in bits), 2)
                events.append((bits[0][0], index, f"{sent:02X} {received:02X}"))
                bits = []
        previous = value
    if bits:
        events.append((bits[0][0], bits[-1][0], f"{len(bits)} bits"))
    return events
