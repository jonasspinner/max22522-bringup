#!/usr/bin/env python3
# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Let Twister run tests on the MAX22522EVKIT, whose console is RTT instead of a serial port.

Without arguments, this is the script for --device-serial-pty: it waits for a program, loads it and
prints its output. With the arguments of --flash-command, it passes the program to the first one.
"""

import argparse
import signal
import socket
import sys
import tempfile
import time
from pathlib import Path

from evkit import EvkitError, Target

SOCKET = Path(tempfile.gettempdir()) / "max22522_twister_console"


def console() -> None:
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    SOCKET.unlink(missing_ok=True)
    with (
        socket.socket(socket.AF_UNIX) as server,
        tempfile.TemporaryDirectory() as log_dir,
    ):
        server.bind(str(SOCKET))
        server.listen()
        connection, _ = server.accept()
        SOCKET.unlink()
        with connection:
            build_dir = Path(connection.recv(4096).decode())
            try:
                target = Target(build_dir, Path(log_dir), first_output=b"")
            except EvkitError as error:
                connection.sendall(str(error).encode())
                return
            connection.sendall(b"loaded")
        try:
            while True:
                sys.stdout.buffer.write(target.receive())
                sys.stdout.buffer.flush()
        finally:
            target.close()


def load(build_dir: Path) -> int:
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(50)
        # Twister starts the console at the same time
        for _ in range(100):
            try:
                client.connect(str(SOCKET))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                time.sleep(0.1)
        client.sendall(str(build_dir.resolve()).encode())
        answer = client.recv(4096).decode()
    if answer != "loaded":
        print(answer or "no answer", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-dir", type=Path)
    parser.add_argument("--board-id")
    options = parser.parse_args()
    if options.build_dir:
        return load(options.build_dir)
    console()
    return 0


if __name__ == "__main__":
    sys.exit(main())
