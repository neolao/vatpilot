"""Drain holes of a hollowed part, in a PrusaSlicer project (.3mf) written by `vatpilot prepare --hollow`.

Coordinates are in the object frame: the .3mf vertices recentred on the centre of their bounding box, the frame in
which PrusaSlicer reads the holes.

A hole is checked by a section along its axis, never by counting the bodies of the mesh: the part stays in one
piece as soon as one hole opens into the cavity, and would look fine while another one is blind.
"""

import re
import shutil
import tempfile
import zipfile
from pathlib import Path

import matplotlib
import numpy as np
import trimesh

from vatpilot.tools import Profiles, run, slicer

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HOLES_FILE = "Metadata/Slic3r_PE_sla_drain_holes.txt"
RADIUS = 1.5
# Like the PrusaSlicer GUI: the hole starts 1 mm outside the surface to cross it cleanly.
STICK_OUT = 1.0
# Rays cast from below on the axis and around the rim of the hole: it must start under the lowest surface it meets.
RIM_RAYS = 12
MAP_DEPTH = 6.0
IDENTITY = "1 0 0 0 1 0 0 0 1 0 0 0"
SECTION_MARGIN = 15.0


class HoleError(Exception):
    """A hole cannot be drilled where asked."""


def _vertices(archive: zipfile.ZipFile) -> np.ndarray:
    xml = archive.read("3D/3dmodel.model").decode()
    return np.array(re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', xml), dtype=float)


def object_vertices(project: Path) -> np.ndarray:
    """Vertices of the part in the object frame."""
    with zipfile.ZipFile(project) as archive:
        points = _vertices(archive)
    return points - (points.min(0) + points.max(0)) / 2


def object_mesh(project: Path) -> trimesh.Trimesh:
    """The part in the object frame."""
    with zipfile.ZipFile(project) as archive:
        xml = archive.read("3D/3dmodel.model").decode()
    faces = np.array(re.findall(r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', xml), dtype=int)
    return trimesh.Trimesh(object_vertices(project), faces, process=False)


def lowest_surface(mesh: trimesh.Trimesh, x: float, y: float) -> float | None:
    """Height of the lowest surface met by vertical rays on the axis and the rim of a hole at (x, y)."""
    angles = np.linspace(0, 2 * np.pi, RIM_RAYS, endpoint=False)
    rays_x = np.concatenate([[x], x + RADIUS * np.cos(angles)])
    rays_y = np.concatenate([[y], y + RADIUS * np.sin(angles)])
    start = mesh.bounds[0][2] - 1
    origins = np.column_stack([rays_x, rays_y, np.full(len(rays_x), start)])
    directions = np.tile([0.0, 0.0, 1.0], (len(rays_x), 1))
    hits, _, _ = mesh.ray.intersects_location(origins, directions)
    if len(hits) == 0:
        return None
    return float(hits[:, 2].min())


def read_holes(project: Path) -> list[dict]:
    """Holes of format 1: position, direction, radius, length, in the object frame."""
    with zipfile.ZipFile(project) as archive:
        if HOLES_FILE not in archive.namelist():
            return []
        lines = archive.read(HOLES_FILE).decode().strip().splitlines()
    values = [float(v) for v in lines[1].split("|")[1].split()]
    holes = []
    for i in range(0, len(values), 8):
        chunk = values[i : i + 8]
        holes.append({"position": chunk[0:3], "direction": chunk[3:6], "radius": chunk[6], "length": chunk[7]})
    return holes


def draw_map(project: Path, output: Path) -> None:
    """The underside of the part seen from above, coloured by height, to choose where to drill."""
    points = object_vertices(project)
    floor = points[:, 2].min()
    low = points[points[:, 2] < floor + MAP_DEPTH]
    figure, axis = plt.subplots(figsize=(9, 8))
    cloud = axis.scatter(low[:, 0], low[:, 1], c=low[:, 2] - floor, s=0.5, cmap="viridis_r")
    figure.colorbar(cloud, ax=axis, label="height above the lowest point (mm)")
    axis.set_aspect("equal")
    axis.grid(alpha=0.3)
    axis.set_title(f"Underside of the part, seen from above (vertices within {MAP_DEPTH:g} mm)")
    axis.set_xlabel("x (mm)")
    axis.set_ylabel("y (mm)")
    figure.savefig(output, dpi=80)
    plt.close(figure)


def drill(project: Path, output: Path, length: float, positions: list[tuple[float, float]]) -> list[dict]:
    """Writes a vertical hole of Ø3 entering through the lowest surface under each (x, y)."""
    if read_holes(project):
        raise HoleError(f"{project} already has holes: start again from the project without holes")
    mesh = object_mesh(project)
    values = []
    drilled = []
    for x, y in positions:
        surface = lowest_surface(mesh, x, y)
        if surface is None:
            raise HoleError(f"no surface of the part under ({x:g}, {y:g})")
        drilled.append({"x": x, "y": y, "surface_z": round(surface, 3)})
        values += [x, y, surface - STICK_OUT, 0, 0, 1, RADIUS, length + STICK_OUT]
    shutil.copy(project, output)
    text = " ".join(f"{v:.6f}" for v in values)
    with zipfile.ZipFile(output, "a") as archive:
        archive.writestr(HOLES_FILE, f"drain_holes_format_version=1\nobject_id=1|{text}\n")
    return drilled


def _straight_copy(project: Path, destination: Path) -> None:
    """The project without the rotation of the part: the section then reads in the object frame."""
    with zipfile.ZipFile(project) as source, zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as target:
        for entry in source.infolist():
            data = source.read(entry.filename)
            if entry.filename == "3D/3dmodel.model":
                text = re.sub(r'(<item [^>]*transform=")[^"]*(")', rf"\g<1>{IDENTITY}\2", data.decode())
                data = text.encode()
            target.writestr(entry, data)


def draw_sections(project: Path, output: Path, profiles: Profiles) -> int:
    """One section per hole, through the vertical plane holding its axis; returns the number of holes.

    The wall of the hollowed part is drawn in black, the axis in red: an open hole cuts the wall up to the cavity,
    a blind one stops under a closed line.
    """
    holes = read_holes(project)
    if not holes:
        return 0
    with zipfile.ZipFile(project) as archive:
        points = _vertices(archive)
    object_min = -(points.max(0) - points.min(0)) / 2
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        straight = Path(work) / "straight.3mf"
        _straight_copy(project, straight)
        command = [slicer(), *profiles.arguments(), "--hollow", "--sl1", f"{work}/straight.sl1"]
        run([*command, "--stl", f"{work}/straight", str(straight)], quiet=True)
        part = trimesh.load(f"{work}/straight-part.stl")
    # The part rests on the bed: the holes, given in the object frame, are brought there.
    offset = part.bounds[0] - object_min
    figure, axes = plt.subplots(1, len(holes), figsize=(7 * len(holes), 7), squeeze=False)
    for number, (axis, hole) in enumerate(zip(axes[0], holes, strict=True), start=1):
        _draw_section(axis, number, part, hole, offset)
    figure.suptitle("Sections along the drain hole axes: wall of the hollowed part in black")
    figure.savefig(output, dpi=80)
    plt.close(figure)
    return len(holes)


def _draw_section(axis, number: int, part: trimesh.Trimesh, hole: dict, offset: np.ndarray) -> None:
    position = np.array(hole["position"]) + offset
    direction = np.array(hole["direction"])
    # Vertical plane holding the axis (plane of constant x if the axis is vertical).
    horizontal = np.cross(direction, [0, 0, 1])
    if np.linalg.norm(horizontal) < 1e-6:
        horizontal = np.array([1.0, 0.0, 0.0])
    normal = horizontal / np.linalg.norm(horizontal)
    along = np.cross([0, 0, 1], normal)
    section = part.section(plane_origin=position, plane_normal=normal)
    if section is None:
        axis.set_title(f"Hole {number}: the section misses the part")
        return
    for segment in section.discrete:
        axis.plot((segment - position) @ along, segment[:, 2] - part.bounds[0, 2], color="black", linewidth=0.8)
    end = direction * hole["length"]
    entry = position[2] - part.bounds[0, 2]
    axis.plot([0, end @ along], [entry, entry + end[2]], color="tab:red", linewidth=1.2)
    axis.set_title(f"Hole {number}: Ø{2 * hole['radius']:g} mm, {hole['length']:g} mm, axis in red")
    axis.set_xlim(-SECTION_MARGIN, SECTION_MARGIN)
    axis.set_ylim(entry - SECTION_MARGIN / 2, entry + 1.5 * SECTION_MARGIN)
    axis.set_aspect("equal")
    axis.grid(alpha=0.3)
    axis.set_xlabel("along the section (mm)")
    axis.set_ylabel("height in the frame of the part (mm)")
