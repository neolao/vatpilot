"""Checks that the layers hold everything the STL shows.

PrusaSlicer does not slice the supports from their mesh: it recomputes each shape (SupportTreeSlicer.cpp). When the
two disagree, the STL and the contact sheet show a support the printer will not print (the anchors defect,
docs/prusaslicer-fixes.md). This check rasterises sections of the STL on the pixel grid of the printer and reports
every region the layer misses.
"""

import io
import zipfile
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image, ImageDraw
from scipy import ndimage

from vatpilot.uvtools import Display

# Every tenth layer (0.35 mm with 0.035 mm layers): a missing support element is several millimetres tall.
LAYER_STEP = 10
# Pixels ignored along every edge: antialiasing and rounding of the rasteriser.
EDGE_PIXELS = 3
# The first layers are shrunk by the elephant foot compensation: wider margin there.
BOTTOM_LAYERS = 10
BOTTOM_EDGE_PIXELS = 15
# Smallest region reported, in mm²: well under the section of a Ø1 mm pillar (0.79 mm²).
MIN_AREA_MM2 = 0.1


def _rings_to_pixels(rings: list[np.ndarray], display: Display) -> list[list[tuple[float, float]]]:
    return [[display.to_pixels(x, y) for x, y in ring] for ring in rings]


def rasterise(meshes: list[trimesh.Trimesh], z: float, display: Display) -> np.ndarray:
    """Sections of the meshes at height z, filled with their holes, on the pixel grid of the display."""
    image = Image.new("1", (display.pixels_x, display.pixels_y), 0)
    for mesh in meshes:
        section = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
        if section is None:
            continue
        planar, to_3d = section.to_2D()
        for polygon in planar.polygons_full:
            mask = Image.new("1", image.size, 0)
            drawing = ImageDraw.Draw(mask)
            rings = [np.array(polygon.exterior.coords)] + [np.array(ring.coords) for ring in polygon.interiors]
            in_print = [(np.column_stack([r, np.zeros(len(r)), np.ones(len(r))]) @ to_3d.T)[:, :2] for r in rings]
            pixels = _rings_to_pixels(in_print, display)
            drawing.polygon(pixels[0], fill=1)
            for hole in pixels[1:]:
                drawing.polygon(hole, fill=0)
            image.paste(1, mask=mask)
    return np.array(image, dtype=bool)


def missing_regions(expected: np.ndarray, layer: np.ndarray, edge_pixels: int, display: Display) -> list[dict]:
    """Regions of `expected` absent from `layer`, larger than MIN_AREA_MM2."""
    missing = ndimage.binary_erosion(expected & ~layer, iterations=edge_pixels)
    labels, count = ndimage.label(missing)
    if count == 0:
        return []
    pixel_area = (display.width_mm / display.pixels_x) * (display.height_mm / display.pixels_y)
    # Eroded regions are smaller than the real ones: grow the area back by the eroded rim.
    regions = []
    for index, (rows, columns) in enumerate(ndimage.find_objects(labels), start=1):
        region = labels[rows, columns] == index
        height = rows.stop - rows.start + 2 * edge_pixels
        width = columns.stop - columns.start + 2 * edge_pixels
        area = (region.sum() + edge_pixels * (height + width)) * pixel_area
        if area < MIN_AREA_MM2:
            continue
        centre = display.to_mm((columns.start + columns.stop) / 2, (rows.start + rows.stop) / 2)
        regions.append({"centre_mm": [round(centre[0], 2), round(centre[1], 2)], "area_mm2": round(area, 3)})
    return regions


def check(sl1: Path, part_stl: Path, supports_stl: Path, display: Display) -> dict:
    """Compares the layers of a .sl1 with the STL of the part and of its supports (pad included)."""
    meshes = [trimesh.load(part_stl), trimesh.load(supports_stl)]
    bottom = min(mesh.bounds[0][2] for mesh in meshes)
    missing = []
    checked = 0
    with zipfile.ZipFile(sl1) as archive:
        layers = sorted(name for name in archive.namelist() if name.endswith(".png") and "/" not in name)
        for index in range(0, len(layers), LAYER_STEP):
            z = bottom + (index + 0.5) * display.layer_height
            expected = rasterise(meshes, z, display)
            layer = np.array(Image.open(io.BytesIO(archive.read(layers[index])))) > 127
            edge = EDGE_PIXELS
            if index < BOTTOM_LAYERS:
                edge = BOTTOM_EDGE_PIXELS
            for region in missing_regions(expected, layer, edge, display):
                missing.append({"layer": index, "z_mm": round(z, 3), **region})
            checked += 1
    return {"checked_layers": checked, "layer_step": LAYER_STEP, "missing_from_layers": missing}
