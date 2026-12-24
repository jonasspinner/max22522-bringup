# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Control apps/logic_analyzer on a Nucleo H563ZI over its ST-LINK serial port."""

import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import serial

PROMPT = b"uart:~$ "
# Answer of the SPI target
SPI_REPLY = bytes((0x3C + 7 * i) % 256 for i in range(1024))

logger = logging.getLogger(__name__)


class AnalyzerError(Exception):
    pass


@dataclass
class Capture:
    """Recording of the port, stored as (sample index, port value) for every change."""

    rate: float
    samples: int
    changes: list[tuple[int, int]]

    def levels(self, pin: int) -> list[tuple[int, int]]:
        """Return (sample index, level) for the first sample and every edge of a pin."""
        result: list[tuple[int, int]] = []
        for index, value in self.changes:
            level = value >> pin & 1
            if not result or result[-1][1] != level:
                result.append((index, level))
        return result

    def edges(self, pin: int, level: int) -> list[int]:
        """Return the sample indices at which a pin changes to the level."""
        return [index for index, new in self.levels(pin)[1:] if new == level]

    def write_vcd(self, path: Path, names: dict[int, str]) -> None:
        """Write the named pins to a file for GTKWave, PulseView and similar viewers."""
        lines = ["$timescale 1ps $end"]
        lines += [f"$var wire 1 {chr(33 + pin)} {name} $end" for pin, name in names.items()]
        lines.append("$enddefinitions $end")
        last = None
        for index, value in self.changes:
            changed = [p for p in names if last is None or (last ^ value) >> p & 1]
            if changed:
                lines.append(f"#{round(index / self.rate * 1e12)}")
                lines += [f"{value >> pin & 1}{chr(33 + pin)}" for pin in changed]
            last = value
        lines.append(f"#{round(self.samples / self.rate * 1e12)}")
        path.write_text("\n".join(lines) + "\n")


class LogicAnalyzer:
    PWM_PIN = 9
    COUNTER_PIN = 0

    def __init__(self, port: str) -> None:
        # Called with every capture and the pins that were recorded
        self.on_capture: Callable[[Capture, int], None] | None = None
        # Adds the notes to the plot of a capture in the report
        self.decoder: Callable[[Capture], list[tuple[int, int, str]]] | None = None
        self.serial = serial.Serial(port, 921600, timeout=0.02)
        self.serial.write(b"\r")
        time.sleep(0.1)
        self.serial.reset_input_buffer()
        info = self.command("info")
        match = re.search(r"logic_analyzer 1 clock (\d+) samples (\d+)", info)
        if match is None:
            raise AnalyzerError(f"unexpected answer: {info!r}")
        self.clock, self.max_samples = int(match[1]), int(match[2])

    def close(self) -> None:
        self.serial.close()

    def command(
        self, command: str, timeout: float = 10, during: Callable[[], None] | None = None
    ) -> str:
        """Run a shell command and return its output without echo and prompt."""
        self.serial.write(f"la {command}\r".encode())
        if during is not None:
            self.serial.flush()
            time.sleep(0.01)
            try:
                during()
            finally:
                output = self._read_output(command, timeout)
        else:
            output = self._read_output(command, timeout)
        shown = output.strip() if len(output) < 200 else f"{len(output.splitlines())} lines"
        logger.debug("Nucleo: %s%s", command, f" -> {shown}" if shown else "")
        if "error:" in output:
            raise AnalyzerError(f"{command}: {output.strip()}")
        return output

    def _read_output(self, command: str, timeout: float) -> str:
        data = bytearray()
        deadline = time.monotonic() + timeout
        while not data.endswith(PROMPT):
            if time.monotonic() > deadline:
                raise AnalyzerError(f"no answer to {command!r}: {bytes(data[-200:])!r}")
            data += self.serial.read(max(1, self.serial.in_waiting))
        return data[: -len(PROMPT)].decode().replace("\r", "").partition("\n")[2]

    def pin(self, pin: int, mode: str) -> None:
        """Set a pin to in, up, down, 0, 1, od0 or od1."""
        self.command(f"pin {pin} {mode}")

    def pull(self, pin: int, direction: str) -> None:
        self.command(f"pull {pin} {direction}")

    def read(self) -> int:
        return int(self.command("read").split()[1], 16)

    def pwm(self, period: int, pulse: int) -> None:
        """Generate a signal on PE9, period and pulse are in cycles of the clock."""
        self.command(f"pwm {period} {pulse}")

    def voltage(self, millivolts: int | None) -> float:
        """Output a voltage on PA5 and return the measured millivolts, None turns it off."""
        output = self.command(f"voltage {'off' if millivolts is None else millivolts}")
        if millivolts is None:
            return 0
        match = re.search(r"voltage (\d+) uV", output)
        if match is None:
            raise AnalyzerError(f"unexpected answer: {output!r}")
        return int(match[1]) / 1000

    def sine(self, offset: int, amplitude: int, frequency: int) -> None:
        """Output a sine with values in mV and Hz on PA5, until the next call of voltage()."""
        self.command(f"sine {offset} {amplitude} {frequency}")

    def follow(self, pin: int, millivolts: int) -> None:
        """Output a voltage on PA5 while a pin is high, until the next call of voltage()."""
        self.command(f"follow {pin} {millivolts}")

    def capture(
        self,
        rate: float,
        samples: int,
        mask: int = 0xFFFF,
        trigger: tuple[int, str, int] | None = None,
    ) -> Capture:
        """Record the port. The trigger is (pin, "rise" or "fall", timeout in ms)."""
        return self.capture_during(lambda: None, rate, samples, mask, trigger)

    def spi_target(
        self, action: Callable[[], None], mode: int, size: int, chip_select: int
    ) -> bytes:
        """Be the target of the SPI transfer caused by an action and return the received data.

        The target answers with SPI_REPLY.
        """
        output = self.command(f"spi {mode} {size} {chip_select} 2000", during=action)
        header, *lines = output.splitlines()
        _, count, _, errors = header.split()
        if errors != "0":
            raise AnalyzerError(f"SPI errors {errors}")
        data = bytes.fromhex("".join(lines))
        if len(data) != int(count):
            raise AnalyzerError(f"{count} bytes instead of {size}")
        return data

    def capture_during(
        self,
        action: Callable[[], None],
        rate: float,
        samples: int,
        mask: int = 0xFFFF,
        trigger: tuple[int, str, int] | None = None,
    ) -> Capture:
        """Record the port and run an action after the command was sent."""
        extra = " {} {} {}".format(*trigger) if trigger else ""
        output = self.command(f"capture {round(rate)} {samples}{extra}", during=action)
        match = re.search(r"rate ([\d.]+)", output)
        if match is None:
            raise AnalyzerError(f"unexpected answer: {output!r}")
        *lines, end = self.command(f"dump {mask}", timeout=60).split("\n")[:-1]
        changes = [(int(i), int(v, 16)) for i, v in (line.split() for line in lines)]
        if end != f"end {len(changes)}":
            raise AnalyzerError(f"dump incomplete: {end!r} after {len(changes)} lines")
        capture = Capture(float(match[1]), samples, changes)
        if self.on_capture is not None:
            self.on_capture(capture, mask)
        return capture

    def count_start(self) -> None:
        """Count rising edges on PE0."""
        self.command("count start")

    def count_stop(self) -> tuple[int, float]:
        """Return the number of edges and the time in seconds."""
        edges, cycles = re.findall(r"\d+", self.command("count stop"))[:2]
        return int(edges), int(cycles) / self.clock
