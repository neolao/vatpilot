"""Reads UVtools output: file properties and the issues it finds layer by layer, located in mm."""

import re
from dataclasses import dataclass

from vatpilot.tools import run, uvtools

ISSUE = re.compile(
    r"^(?P<kind>\w+), (?P<first>\d+)(?:-(?P<last>\d+))?(?:\s+\(\d+\))?, (?P<size>\d+)px(?P<unit>[²³]), "
    r"\{X=(?P<x>\d+),Y=(?P<y>\d+),Width=(?P<width>\d+),Height=(?P<height>\d+)\}"
)
KINDS = {"Island": "island", "SuctionCup": "suction_cup", "ResinTrap": "resin_trap", "Overhang": "overhang"}


@dataclass(frozen=True)
class Display:
    """How layer pixels map to the print frame (the frame of the exported STL)."""

    width_mm: float
    height_mm: float
    pixels_x: int
    pixels_y: int
    mirror_x: bool
    mirror_y: bool
    layer_height: float

    @classmethod
    def from_properties(cls, properties: dict[str, str]) -> "Display":
        mirror = properties.get("DisplayMirror", "None")
        return cls(
            width_mm=float(properties["DisplayWidth"]),
            height_mm=float(properties["DisplayHeight"]),
            pixels_x=int(properties["ResolutionX"]),
            pixels_y=int(properties["ResolutionY"]),
            mirror_x=mirror in ("Horizontally", "Both"),
            mirror_y=mirror in ("Vertically", "Both"),
            layer_height=float(properties["LayerHeight"]),
        )

    def to_mm(self, x_pixels: float, y_pixels: float) -> tuple[float, float]:
        """Pixel to print frame. Image rows grow downwards, so y is flipped unless the display mirrors it."""
        x = x_pixels * self.width_mm / self.pixels_x
        y = y_pixels * self.height_mm / self.pixels_y
        if self.mirror_x:
            x = self.width_mm - x
        if not self.mirror_y:
            y = self.height_mm - y
        return x, y

    def to_pixels(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        """Print frame to pixel, the inverse of to_mm."""
        if self.mirror_x:
            x_mm = self.width_mm - x_mm
        if not self.mirror_y:
            y_mm = self.height_mm - y_mm
        return x_mm * self.pixels_x / self.width_mm, y_mm * self.pixels_y / self.height_mm


def parse_properties(text: str) -> dict[str, str]:
    properties = {}
    for line in text.splitlines():
        key, separator, value = line.partition(": ")
        if separator and key.isidentifier():
            properties[key] = value.strip()
    return properties


def parse_issues(text: str, display: Display, bottom_z: float) -> list[dict]:
    """Issues in the print frame. bottom_z: height of the bottom of the first layer (the pad underside)."""
    issues = []
    for line in text.splitlines():
        match = ISSUE.match(line.strip())
        if match is None:
            continue
        first = int(match["first"])
        last = int(match["last"] or first)
        left, top = int(match["x"]), int(match["y"])
        width, height = int(match["width"]), int(match["height"])
        corner_a = display.to_mm(left, top)
        corner_b = display.to_mm(left + width, top + height)
        pixel_area = (display.width_mm / display.pixels_x) * (display.height_mm / display.pixels_y)
        issue = {
            "kind": KINDS.get(match["kind"], match["kind"]),
            "layers": [first, last],
            "z_mm": [
                round(bottom_z + first * display.layer_height, 3),
                round(bottom_z + (last + 1) * display.layer_height, 3),
            ],
            "centre_mm": [round((corner_a[0] + corner_b[0]) / 2, 2), round((corner_a[1] + corner_b[1]) / 2, 2)],
            "size_mm": [round(abs(corner_b[0] - corner_a[0]), 2), round(abs(corner_b[1] - corner_a[1]), 2)],
        }
        if match["unit"] == "²":
            issue["area_mm2"] = round(int(match["size"]) * pixel_area, 3)
        else:
            issue["volume_mm3"] = round(int(match["size"]) * pixel_area * display.layer_height, 3)
        issues.append(issue)
    return issues


def properties(path: str) -> dict[str, str]:
    return parse_properties(run([uvtools(), "--no-progress", "print-properties", path], quiet=True))


def issues(path: str, display: Display, bottom_z: float) -> list[dict]:
    output = run([uvtools(), "--no-progress", "print-issues", "--sort-area", path], quiet=True)
    return parse_issues(output, display, bottom_z)


def convert(source: str, file_format: str, destination: str) -> None:
    run([uvtools(), "--no-progress", "convert", source, file_format, destination], quiet=True)
