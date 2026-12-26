# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Pictures of the MAX22522EVKIT and of its wires to the Nucleo, from wiring.yaml.

- ``board-figure``: the board with its headers and jumpers. The arguments are parts to emphasize,
  without arguments all jumpers. The option ``settings`` selects the jumpers and switches.
- ``wiring-figure``: both boards with the wires of the arguments.
- ``wiring-table``: the same wires as a table.
- ``setup-figure``: the devices of the test setup.

The wires are compared with the pins in tests/hardware/conftest.py.
"""

import ast
from html import escape
from pathlib import Path
from typing import Any

import yaml
from docutils import nodes
from docutils.parsers.rst import directives
from sphinx.application import Sphinx
from sphinx.util import logging
from sphinx.util.docutils import SphinxDirective

DOC = Path(__file__).resolve().parents[1]
SOURCE = DOC / "wiring.yaml"
CONFTEST = DOC.parent / "tests" / "hardware" / "conftest.py"
logger = logging.getLogger(__name__)

PITCH = 21.9
COLORS = 8
# Labels where wires leave little space: offset to the pin and anchor
LABELS = {
    "J2.8": (0, 20, "middle"),
    "J3.2": (0, -8, "middle"),
    "J3.3": (4, -7, "start"),
    "J3.5": (-4, 23, "end"),
    "J3.6": (4, -7, "start"),
}
Point = tuple[float, float]


def load() -> dict[str, Any]:
    return dict(yaml.safe_load(SOURCE.read_text()))


def split_pin(pin: str) -> tuple[str, int]:
    header, number = pin.split(".")
    return header, int(number)


def text(
    x: float, y: float, content: str, css: str = "", anchor: str = "start", turn: bool = False
) -> str:
    rotation = f' transform="rotate(-90 {x:.1f} {y:.1f})"' if turn else ""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" class="{css}" text-anchor="{anchor}"{rotation}>'
        f"{escape(content)}</text>"
    )


def printed(signal: str) -> str:
    """The name on the board, for example GP10 for GPIO1_0."""
    return signal.replace("GPIO", "GP").replace("_", "") if "GPIO" in signal else signal


def rect(x1: float, y1: float, x2: float, y2: float, css: str, radius: float = 2) -> str:
    return (
        f'<rect x="{min(x1, x2):.1f}" y="{min(y1, y2):.1f}" width="{abs(x2 - x1):.1f}" '
        f'height="{abs(y2 - y1):.1f}" rx="{radius}" class="{css}"/>'
    )


def circle(x: float, y: float, radius: float, css: str) -> str:
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" class="{css}"/>'


class Board:
    """Converts positions on a board to positions in the picture."""

    def __init__(self, data: dict[str, Any], x: float, y: float, scale: float) -> None:
        self.data = data
        self.x, self.y, self.scale = x, y, scale
        self.left, self.top, self.right, self.bottom = data["size"]

    def place(self, x: float, y: float) -> Point:
        return self.x + (x - self.left) * self.scale, self.y + (y - self.top) * self.scale

    def outline(self) -> str:
        return rect(
            *self.place(self.left, self.top), *self.place(self.right, self.bottom), "board", 8
        )


class Evkit(Board):
    def pin(self, header: str, number: int) -> Point:
        part = self.data["headers"][header]
        column, row = number - 1, 0
        if "row" in part:
            column, row = divmod(number - 1, 2)
        dx, dy = part["step"]
        rx, ry = part.get("row", (0, 0))
        x, y = part["pin1"]
        return self.place(x + column * dx + row * rx, y + column * dy + row * ry)

    def count(self, header: str) -> int:
        part = self.data["headers"][header]
        return int(part.get("count") or len(part.get("pins", "12")) * (2 if "row" in part else 1))

    def header(self, name: str, css: str) -> list[str]:
        pins = [self.pin(name, number + 1) for number in range(self.count(name))]
        half = PITCH / 2 * self.scale * (0.5 if name == "J1" else 1)
        xs, ys = [x for x, _ in pins], [y for _, y in pins]
        parts = [
            rect(min(xs) - half, min(ys) - half, max(xs) + half, max(ys) + half, f"header {css}")
        ]
        for number, (x, y) in enumerate(pins):
            if number == 0:
                size = half * 0.42
                parts.append(rect(x - size, y - size, x + size, y + size, "pin first", 0))
            else:
                parts.append(circle(x, y, half * 0.36, "pin"))
        return parts

    def shunts(self, name: str, setting: str, css: str) -> list[str]:
        if setting == "rows":
            pairs = [(n, n + 1) for n in range(1, self.count(name), 2)]
        else:
            first, second = setting.split("-")
            pairs = [(int(first), int(second))]
        half = PITCH * 0.36 * self.scale
        parts = []
        for pair in pairs:
            (x1, y1), (x2, y2) = (self.pin(name, number) for number in pair)
            parts.append(
                rect(
                    min(x1, x2) - half,
                    min(y1, y2) - half,
                    max(x1, x2) + half,
                    max(y1, y2) + half,
                    f"shunt {css}",
                    half / 2,
                )
            )
        return parts

    def label(self, name: str, number: int, css: str, side: str | None = None) -> str:
        """The signal of a pin, next to the header."""
        part = self.data["headers"][name]
        signal = printed(part["pins"][(number - 1) // 2 if "row" in part else number - 1])
        side = side or part["side"]
        x, y = self.pin(name, number)
        gap = PITCH * 0.62 * self.scale + 2
        if side == "right":
            if "row" in part:
                x += part["row"][0] * self.scale
            return text(x + gap, y + 3, signal, css)
        if side == "below":
            return text(x + 3, y + gap, signal, css, "end", turn=True)
        return text(x + 3, y - gap, signal, css, "start", turn=True)

    def draw(
        self,
        shunts: dict[str, str],
        emphasized: set[str],
        switches: list[int] | None = None,
    ) -> list[str]:
        """The board. With switches, it also has the signals of all pins and the test points."""
        detailed = switches is not None

        def css(name: str) -> str:
            return "strong" if name in emphasized else "weak"

        parts = [self.outline()]
        parts += [
            circle(*self.place(*hole), 12 * self.scale, "hole") for hole in self.data["holes"]
        ]
        for name, (x1, y1, x2, y2, title) in self.data["chips"].items():
            parts.append(rect(*self.place(x1, y1), *self.place(x2, y2), "chip"))
            if detailed:
                x, y = self.place((x1 + x2) / 2, y2)
                parts.append(text(x, y + 11, f"{name} {title}".strip(), "note", "middle"))
        # IO-Link and USB
        parts.append(circle(*self.place(703, 295), 50 * self.scale, "chip"))
        parts.append(rect(*self.place(632, 10), *self.place(690, 60), "chip"))
        for name in self.data["headers"]:
            parts += self.header(name, css(name))
        for name, setting in shunts.items():
            parts += self.shunts(name, setting, css(name))
        if detailed:
            parts += self.details(css, switches or [])
        for name, part in self.data["headers"].items():
            x, y, title = part["name"]
            if not detailed:
                title = title.split()[0]
                x, y = part.get("short", (x, y))
            parts.append(text(*self.place(x, y), title, f"name {css(name)}"))
        return parts

    def details(self, css: Any, switches: list[int]) -> list[str]:
        parts = [
            text(*self.place(703, 362), "J13 IO-Link", "name weak", "middle"),
            text(*self.place(661, 76), "J16 USB, 5 V only", "name weak", "middle"),
        ]
        for name, (x, y, signal) in self.data["test_points"].items():
            style = "gnd" if signal == "GND" else "supply" if signal != "CQ" else ""
            parts.append(circle(*self.place(x, y), 13 * self.scale, f"test-point {style}"))
            parts.append(text(*self.place(x, y - 17), f"{name} {signal}", "note", "middle"))
        for name, part in self.data["headers"].items():
            for number in range(1, self.count(name) + 1, 2 if "row" in part else 1):
                if "pins" in part:
                    parts.append(self.label(name, number, f"signal {css(name)}"))
        # SW1 at SWD
        parts.append(rect(*self.place(510, 57), *self.place(612, 115), f"header {css('SW3')}"))
        for number, x in enumerate((528, 550, 571, 592)):
            parts.append(rect(*self.place(x - 6, 66), *self.place(x + 6, 98), "slot"))
            y = 66 if number + 1 in switches else 83
            parts.append(
                rect(*self.place(x - 6, y), *self.place(x + 6, y + 15), f"shunt {css('SW3')}")
            )
            parts.append(text(*self.place(x, 111), str(number + 1), "inverse", "middle"))
        parts.append(text(*self.place(561, 130), "SW3, on is up", f"name {css('SW3')}", "middle"))
        parts.append(rect(*self.place(457, 480), *self.place(580, 526), f"header {css('SW1')}"))
        parts.append(rect(*self.place(495, 492), *self.place(540, 514), "slot"))
        parts.append(rect(*self.place(495, 492), *self.place(518, 514), f"shunt {css('SW1')}"))
        parts.append(
            text(*self.place(518, 542), "SW1  SWD ← → I2C", f"name {css('SW1')}", "middle")
        )
        return parts


class Nucleo(Board):
    def pin(self, header: str, number: int) -> Point:
        x, y = self.data["headers"][header]["pin1"]
        row, column = divmod(number - 1, 2)
        return self.place(x + column * PITCH, y + row * PITCH)

    def draw(self) -> list[str]:
        parts = [self.outline()]
        parts.append(rect(*self.place(378, -8), *self.place(440, 85), "chip"))
        parts.append(text(*self.place(368, 45), "ST-LINK (USB)", "note", "end"))
        parts.append(rect(*self.place(190, 415), *self.place(350, 580), "chip"))
        parts.append(rect(*self.place(300, 1010), *self.place(460, 1122), "chip"))
        parts.append(text(*self.place(290, 1080), "Ethernet", "note", "end"))
        half = PITCH / 2 * self.scale
        for name, part in self.data["headers"].items():
            pins = [self.pin(name, number + 1) for number in range(part["rows"] * 2)]
            x1, y1 = pins[0]
            x2, y2 = pins[-1]
            parts.append(rect(x1 - half, y1 - half, x2 + half, y2 + half, "header weak"))
            parts += [circle(x, y, half * 0.32, "pin") for x, y in pins]
            below = name in ("CN9", "CN10")
            y = y2 + half + 10 if below else y1 - half - 4
            parts.append(text((x1 + x2) / 2, y, name, "name", "middle"))
        return parts


class Wiring:
    """Both boards next to each other, with the wires between them."""

    SCALE = 0.465
    WIDTH, HEIGHT = 742, 548

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.nucleo = Nucleo(data["nucleo"], 26, 8, self.SCALE)
        self.evkit = Evkit(data["evkit"], 376, 138, self.SCALE)

    def pin(self, pin: str) -> Point:
        header, number = split_pin(pin)
        board = self.nucleo if header.startswith("CN") else self.evkit
        return board.pin(header, number)

    def resolve(self, step: str) -> tuple[str, float]:
        axis, position = step.split()
        lane = float(position[1:])
        if position[0] == "e":
            return axis, self.evkit.place(lane, lane)["xy".index(axis)]
        first, distance = {"g": (278, 9), "c": (96, 8), "t": (107, -9)}[position[0]]
        return axis, first + lane * distance

    def path(self, wire: dict[str, Any]) -> list[Point]:
        x, y = self.pin(wire["from"])
        end_x, end_y = self.pin(wire["to"])
        points = [(x, y)]
        header, number = split_pin(wire["from"])
        if header.startswith("CN") and number % 2 and wire["route"][0].startswith("x"):
            # Between the pins of the right column
            y += PITCH / 2 * self.SCALE
            points.append((x, y))
        axis = ""
        for step in wire["route"]:
            axis, position = self.resolve(step)
            x, y = (position, y) if axis == "x" else (x, position)
            points.append((x, y))
        points.append((x, end_y) if axis == "x" else (end_x, y))
        points.append((end_x, end_y))
        return points

    def label(self, names: list[str], pin: str) -> str:
        header, number = split_pin(pin)
        if header.startswith("CN"):
            x, y = self.nucleo.pin(header, (number - 1) // 2 * 2 + 1)
            row = [
                self.data["wires"][n] for n in names if self.same_row(self.data["wires"][n], pin)
            ]
            row.sort(key=lambda w: split_pin(w["from"])[1])
            titles = [w["port"] + (f" ({w['arduino']})" if "arduino" in w else "") for w in row]
            return text(x - 9, y + 3, " | ".join(dict.fromkeys(titles)), "signal", "end")
        if pin in LABELS:
            x, y = self.pin(pin)
            dx, dy, anchor = LABELS[pin]
            signal = self.data["evkit"]["headers"][header]["pins"][number - 1]
            return text(x + dx, y + dy, printed(signal), "signal", anchor)
        return self.evkit.label(header, number, "signal")

    @staticmethod
    def same_row(wire: dict[str, Any], pin: str) -> bool:
        (header, number), (other, second) = split_pin(wire["from"]), split_pin(pin)
        return header == other and (number - 1) // 2 == (second - 1) // 2

    def draw(self, names: list[str], jumpers: list[str]) -> str:
        wires = {name: self.data["wires"][name] for name in names}
        ends = {end for wire in wires.values() for end in (wire["from"], wire["to"])}
        used = {split_pin(end)[0] for end in ends}
        alone = not any(header.startswith("CN") for header in used)
        parts = [] if alone else self.nucleo.draw()
        parts += self.evkit.draw(self.data["shunts"]["tests"], {*used, "J6", "J7", *jumpers})
        lines, labels, dots = [], {}, []
        starts: dict[str, int] = {}
        sources = [wire["from"] for wire in wires.values()]
        for wire in wires.values():
            if wire.get("port") != "GND":
                starts.setdefault(wire["from"], len(starts))
        for wire in wires.values():
            points = self.path(wire)
            color = "gnd" if wire.get("port") == "GND" else f"w{starts[wire['from']] % COLORS}"
            corners = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
            title = f"{wire['from'].replace('.', ' pin ')} to {wire['to'].replace('.', ' pin ')}"
            # The wide line in the color of the background separates crossing wires
            lines.append(
                f'<g><title>{escape(title)}</title><polyline class="gap" points="{corners}"/>'
                f'<polyline class="wire {color}" points="{corners}"/></g>'
            )
            dots += [circle(*points[0], 3, f"end {color}"), circle(*points[-1], 3, f"end {color}")]
            if sources.count(wire["from"]) > 1:
                dots.append(circle(*points[1], 2.6, f"end {color}"))
            if "resistor" in wire:
                title, x, y = wire["resistor"]
                x, y = self.evkit.place(x, y)
                dots.append(rect(x - 10, y - 3.5, x + 10, y + 3.5, f"resistor {color}", 0))
                dots.append(text(x, y - 6, title, "signal", "middle"))
            for end in (wire["from"], wire["to"]):
                labels[end] = self.label(names, end)
        parts += [*lines, *dots, *labels.values()]
        if not alone:
            parts.append(text(self.nucleo.x + 4, self.HEIGHT - 6, "Nucleo H563ZI", "title"))
        x, y = self.evkit.place(self.evkit.left, self.evkit.bottom)
        parts.append(text(x + 4, y + 16, "MAX22522EVKIT", "title"))
        left = self.evkit.x - 24 if alone else 0
        top = self.evkit.y - 8 if alone else 0
        bottom = y + 24 if alone else self.HEIGHT
        return make_svg(left, top, self.WIDTH, bottom, parts, f"Wires: {', '.join(names)}")


def make_svg(
    left: float, top: float, right: float, bottom: float, parts: list[str], title: str
) -> str:
    width, height = right - left, bottom - top
    return (
        f'<div class="board-figure" style="max-width: {width:.0f}px">'
        f'<svg viewBox="{left:.0f} {top:.0f} {width:.0f} {height:.0f}" role="img" '
        f'aria-label="{escape(title)}">{"".join(parts)}</svg></div>'
    )


def check_wires(data: dict[str, Any]) -> list[str]:
    """Differences between the wires and the pins that the tests use."""
    found: dict[str, Any] = {}
    for node in ast.parse(CONFTEST.read_text()).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ("BANK1", "BANK2", "CMPO"):
                found[name] = ast.literal_eval(node.value)
    expected = {f"GPIO{b}_{p}": f"PE{e}" for (b, p), e in (found["BANK1"] | found["BANK2"]).items()}
    expected["CMPO"] = f"PE{found['CMPO']}"
    problems = []
    for name, port in expected.items():
        wire = data["wires"][name]
        header, number = split_pin(wire["to"])
        signal = data["evkit"]["headers"][header]["pins"][number - 1]
        if (signal, wire["port"]) != (name, port):
            problems.append(f"{name}: {signal} to {wire['port']}, but the tests use {port}")
    return problems


class WiringDirective(SphinxDirective):
    optional_arguments = 1
    final_argument_whitespace = True

    def start(self) -> tuple[dict[str, Any], list[str]]:
        self.env.note_dependency(str(SOURCE))
        self.env.note_dependency(__file__)
        return load(), self.arguments[0].split() if self.arguments else []


class BoardFigureDirective(WiringDirective):
    option_spec = {"settings": directives.unchanged}

    def run(self) -> list[nodes.Node]:
        data, names = self.start()
        setting = self.options.get("settings", "default")
        shunts = data["shunts"][setting]
        emphasized = set(names) or {*data["shunts"]["tests"], "J9", "SW1", "SW3"}
        evkit = Evkit(data["evkit"], 4, 10, 0.93)
        parts = evkit.draw(shunts, emphasized, data["switches"][setting])
        svg = make_svg(0, 0, 722, 602, parts, "Headers and jumpers of the MAX22522EVKIT")
        return [nodes.raw("", svg, format="html")]


class WiringFigureDirective(WiringDirective):
    """The option ``jumpers`` emphasizes more jumpers than J6 and J7."""

    required_arguments = 1
    optional_arguments = 0
    option_spec = {"jumpers": str.split}

    def run(self) -> list[nodes.Node]:
        data, names = self.start()
        self.env.note_dependency(str(CONFTEST))
        for problem in check_wires(data):
            logger.warning("wiring.yaml: %s", problem, location=self.get_location())
        return [
            nodes.raw("", Wiring(data).draw(names, self.options.get("jumpers", [])), format="html")
        ]


class WiringTableDirective(WiringDirective):
    required_arguments = 1
    optional_arguments = 0

    def run(self) -> list[nodes.Node]:
        data, names = self.start()

        def describe(pin: str, wire: dict[str, Any]) -> str:
            header, number = split_pin(pin)
            if header.startswith("CN"):
                arduino = f", {wire['arduino']}" if "arduino" in wire else ""
                return f"Nucleo {header} pin {number} ({wire['port']}{arduino})"
            signal = data["evkit"]["headers"][header]["pins"][number - 1]
            return f"{header} pin {number} ({signal})"

        wires = [data["wires"][name] for name in names]
        with_purpose = any("purpose" in wire for wire in wires)
        lines = [".. list-table::", "   :header-rows: 1", "", "   * - From", "     - To"]
        lines += ["     - Purpose"] * with_purpose
        for wire in wires:
            lines += [
                f"   * - {describe(wire['to'], wire)}",
                f"     - {describe(wire['from'], wire)}",
            ]
            lines += [f"     - {wire.get('purpose', '')}"] * with_purpose
        return self.parse_text_to_nodes("\n".join(lines) + "\n")


class SetupFigureDirective(WiringDirective):
    """The computer, the debug probe, both boards and the supply."""

    def run(self) -> list[nodes.Node]:
        self.start()
        boxes = [
            (4, 62, 134, 118, "Computer", "pytest, west"),
            (230, 4, 380, 60, "J-Link", "loads programs, RTT"),
            (230, 122, 380, 178, "Nucleo H563ZI", "logic analyzer, sources"),
            (520, 62, 680, 118, "MAX22522EVKIT", "device under test"),
        ]
        lines = [
            ("134,80 182,80 182,32 230,32", 140, 26, "USB"),
            ("134,100 182,100 182,150 230,150", 140, 164, "USB (ST-LINK)"),
            ("380,32 560,32 560,62", 390, 26, "SWD, 10 pins, to J1"),
            ("380,150 460,150 460,90 520,90", 390, 164, "wires to J2 to J5, J8"),
            ("70,118 70,214 600,214 600,118", 390, 208, "USB to J16, only for the supply"),
        ]
        parts = []
        for points, x, y, label in lines:
            parts += [f'<polyline class="wire w0" points="{points}"/>', text(x, y, label, "signal")]
        for x1, y1, x2, y2, title, note in boxes:
            parts.append(rect(x1, y1, x2, y2, "board", 6))
            parts.append(text((x1 + x2) / 2, (y1 + y2) / 2 - 2, title, "title", "middle"))
            parts.append(text((x1 + x2) / 2, (y1 + y2) / 2 + 14, note, "signal", "middle"))
        return [nodes.raw("", make_svg(0, 0, 742, 228, parts, "Test setup"), format="html")]


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_directive("board-figure", BoardFigureDirective)
    app.add_directive("wiring-figure", WiringFigureDirective)
    app.add_directive("wiring-table", WiringTableDirective)
    app.add_directive("setup-figure", SetupFigureDirective)
    app.add_css_file("wiring.css")
    return {"parallel_read_safe": True, "parallel_write_safe": True}
