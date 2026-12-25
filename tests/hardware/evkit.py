# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Load programs to the MAX22522EVKIT with a J-Link and use their console over RTT."""

import logging
import re
import socket
import subprocess
import time
from pathlib import Path

PROMPT = b"rtt:~$ "
GDB_PORT = 2331
RTT_PORT = 19021
R3_REG = 0x40060018
# Data that evkit_shell sends to an SPI device
SPI_PATTERN = bytes((0xA1 + 13 * i) % 256 for i in range(256))

logger = logging.getLogger(__name__)


class EvkitError(Exception):
    pass


class Target:
    """A program that runs on the MAX22522, with its console."""

    def __init__(
        self,
        build_dir: Path,
        log_dir: Path,
        registers: dict[int, int] | None = None,
        first_output: bytes = b"*** Booting",
    ) -> None:
        """Load and start a program, and wait for the first output.

        The registers are written before it starts.
        """
        self.build_dir = build_dir
        cache = (build_dir / "CMakeCache.txt").read_text()
        match = re.search(r"^CMAKE_GDB:\w+=(.+)$", cache, re.MULTILINE)
        if match is None:
            raise EvkitError(f"no debugger in {build_dir}")
        self.processes: list[subprocess.Popen[bytes]] = []
        self.socket: socket.socket | None = None
        self.received = b""
        server = ["JLinkGDBServer", "-select", "usb", "-if", "swd", "-speed", "4000"]
        server += ["-device", "Cortex-M0", "-port", str(GDB_PORT), "-silent", "-singlerun"]
        server += ["-nogui", "-rtttelnetport", str(RTT_PORT)]
        commands = [
            "set confirm off",
            f"target remote :{GDB_PORT}",
            "monitor halt",
            "monitor reset",
            "load",
            "monitor reset",
            # DAC_OUT is connected to ADP, which tolerates 1.8 V. R3 as load limits the voltage.
            *(
                f"set {{unsigned int}}{address:#x} = {value:#x}"
                for address, value in ({R3_REG: 1} | (registers or {})).items()
            ),
            # A program does not set up its RTT block if the RAM still contains the ID of a previous one,
            # even if another program has overwritten the rest
            "set {unsigned int}&_SEGGER_RTT = 0",
            'eval "monitor exec SetRTTAddr %p", &_SEGGER_RTT',
            "continue",
        ]
        gdb = [match[1], "-q", "-nx", str(build_dir / "zephyr" / "zephyr.elf")]
        gdb += [argument for command in commands for argument in ("-ex", command)]
        try:
            self._start(server, log_dir / "gdbserver.log")
            try:
                self.socket = self._connect()
            except EvkitError:
                # Sometimes the J-Link disconnects from USB for about a second
                if b"Could not connect to J-Link" not in (log_dir / "gdbserver.log").read_bytes():
                    raise
                logger.warning("no connection to the J-Link, second attempt")
                time.sleep(3)
                self.processes.pop().wait()
                self._start(server, log_dir / "gdbserver.log")
                self.socket = self._connect()
            self._start(gdb, log_dir / "gdb.log")
            self.console = self.read(first_output, 15) if first_output else b""
        except BaseException:
            self.close()
            for log in ("gdbserver.log", "gdb.log"):
                if (log_dir / log).exists():
                    logger.error("%s:\n%s", log, (log_dir / log).read_text(errors="replace"))
            raise

    def _start(self, command: list[str], log: Path) -> None:
        with log.open("wb") as file:
            self.processes.append(
                subprocess.Popen(
                    command,
                    stdin=subprocess.PIPE,
                    stdout=file,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            )

    def _connect(self) -> socket.socket:
        deadline = time.monotonic() + 10
        while True:
            try:
                connection = socket.create_connection(("localhost", RTT_PORT), 1)
                connection.settimeout(0.05)
                return connection
            except OSError:
                if time.monotonic() > deadline or self.processes[0].poll() is not None:
                    raise EvkitError("no connection to the J-Link GDB Server") from None
                time.sleep(0.1)

    def receive(self) -> bytes:
        """Return new data, which can be empty."""
        assert self.socket is not None
        try:
            return self.socket.recv(65536)
        except TimeoutError:
            return b""

    def read(self, end: bytes, timeout: float) -> bytes:
        """Return the received data up to and including the end."""
        deadline = time.monotonic() + timeout
        while end not in self.received:
            if time.monotonic() > deadline:
                raise EvkitError(f"no {end!r} in {self.received[-300:]!r}")
            self.received += self.receive()
        data, _, self.received = self.received.partition(end)
        return data + end

    def close(self) -> None:
        if self.socket is not None:
            self.socket.close()
        for process in reversed(self.processes):
            process.terminate()
            try:
                process.wait(3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


class Evkit(Target):
    """The shell of apps/evkit_shell."""

    def __init__(self, build_dir: Path, log_dir: Path) -> None:
        super().__init__(build_dir, log_dir)
        assert self.socket is not None
        try:
            # The shell starts before the boot message if the init of a driver sleeps
            if PROMPT in self.console:
                self.socket.sendall(b"evkit release\n")
                self.read(b"evkit release", 5)
            self.read(PROMPT, 5)
        except BaseException:
            self.close()
            raise

    def send(self, command: str) -> None:
        """Start a shell command, wait() returns its output."""
        assert self.socket is not None
        logger.debug("MAX22522: %s", command)
        self.socket.sendall(command.encode() + b"\n")

    def wait(self, timeout: float = 5) -> str:
        output = self.read(PROMPT, timeout).decode().replace("\r", "")
        output = output.partition("\n")[2].removesuffix(PROMPT.decode())
        if output.strip():
            logger.debug("MAX22522 -> %s", output.strip())
        if re.search(r"error|not found|wrong parameter|Failed", output, re.IGNORECASE):
            raise EvkitError(output.strip())
        return output

    def command(self, command: str, timeout: float = 5) -> str:
        self.send(command)
        return self.wait(timeout)

    def read_register(self, address: int) -> int:
        return int(self.command(f"devmem {address:#x} 32").split()[-1], 16)

    def write_register(self, address: int, value: int) -> None:
        self.command(f"devmem {address:#x} 32 {value:#x}")

    def disable_irq(self, number: int) -> None:
        """Keep the interrupt handler of a driver from reacting to direct register accesses."""
        self.write_register(0xE000E180, 1 << number)

    def release(self) -> None:
        """Make all pins inputs."""
        self.command("evkit release")

    def configure(self, bank: int, pin: int, mode: str) -> None:
        """Configure a pin, the mode is the one of the command "gpio conf"."""
        self.command(f"gpio conf gpio{bank} {pin} {mode}")

    def set(self, bank: int, pin: int, level: int) -> None:
        self.command(f"gpio set gpio{bank} {pin} {level}")

    def get(self, bank: int, pin: int) -> int:
        return int(self.command(f"gpio get gpio{bank} {pin}").split()[-1])

    def i2c_speed(self, kilohertz: int) -> int:
        """Return the result of the driver."""
        return int(self.command(f"evkit i2c speed {kilohertz}").split()[1])

    def i2c_start(self, address: int, data: bytes, read: int = 0) -> None:
        """Start a transfer, i2c_result() returns the result."""
        self.send(f"evkit i2c transfer {address:02x} {data.hex() or '-'} {read}")

    def i2c_result(self) -> tuple[int, bytes]:
        """Return the result of the driver and the received data."""
        _, result, *data = self.wait().split()
        return int(result), bytes.fromhex("".join(data))

    def adc(
        self,
        positive: int,
        negative: int | None = None,
        cycles: int = 1000,
        oversampling: int = 0,
        count: int = 1,
        interval: int = 0,
    ) -> tuple[list[int], int]:
        """Read an ADC input, which settles for the cycles, and return the cycles per second too.

        The interval between the readings is in µs.
        """
        inputs = f"{positive} {'-' if negative is None else negative}"
        output = self.command(f"evkit adc {inputs} {cycles} {oversampling} {count} {interval}")
        match = re.search(r"result (-?\d+) rate (\d+)\n([-\d\s]*)", output)
        if match is None or int(match[1]) != 0:
            raise EvkitError(f"no reading: {output!r}")
        readings = [int(value) for value in match[3].split()]
        if len(readings) != count:
            raise EvkitError(f"{len(readings)} instead of {count} readings")
        return readings, int(match[2])

    def dac(self, value: int, loaded: bool = True) -> None:
        """Set the DAC output, R3 can be used as load."""
        output = self.command(f"evkit dac {value} {int(loaded)}")
        if output.strip() != "result 0":
            raise EvkitError(output.strip())

    def comparator(self) -> int:
        """Return the output of the comparator."""
        return int(self.command("evkit comparator read").split()[1])

    def comparator_start(self, edge: str) -> None:
        """Count edges and show the output of the comparator at GPIO1_0."""
        self.command(f"evkit comparator start {edge}")

    def comparator_stop(self) -> int:
        """Return the number of edges."""
        return int(self.command("evkit comparator stop").split()[1])

    def watchdog(self, minimum: int, maximum: int, feeds: list[int]) -> None:
        """Start the watchdog, feed it after the times in ms, and stop feeding.

        wait_for_reset() has to follow.
        """
        self.send(f"evkit watchdog {minimum} {maximum} {' '.join(map(str, feeds))}".strip())

    def wait_for_reset(self) -> None:
        self.read(b"*** Booting", 5)
        self.read(PROMPT, 5)

    def pwm(self, period: int, pulse: int, inverted: bool = False) -> tuple[int, int]:
        """Set the PWM output in cycles and return the result and the cycles per second."""
        command = f"evkit pwm {period} {pulse}{' inverted' if inverted else ''}"
        match = re.search(r"result (-?\d+) rate (\d+)", self.command(command))
        if match is None:
            raise EvkitError("no result")
        return int(match[1]), int(match[2])

    def spi_config(self, chip_select: int, mode: int, frequency: float) -> None:
        self.command(f"evkit spi config {chip_select} {mode} {round(frequency)}")

    def spi_transfer(self, size: int) -> None:
        """Start a transfer of SPI_PATTERN, spi_result() returns the result."""
        self.send(f"evkit spi transfer {size}")

    def spi_read(self, size: int) -> None:
        """Start to read from the EEPROM, spi_result() returns the result."""
        self.send(f"evkit spi read {size}")

    def spi_result(self) -> tuple[int, bytes]:
        """Return the result of the driver and the received data."""
        _, result, *data = self.wait().split()
        return int(result), bytes.fromhex("".join(data))

    def irq_start(self, bank: int, edge: str) -> None:
        self.command(f"evkit irq start {bank} {edge}")

    def irq_stop(self) -> tuple[int, float]:
        """Return the number of edges and the time in seconds."""
        count, us = re.findall(r"\d+", self.command("evkit irq stop"))
        return int(count), int(us) / 1e6
