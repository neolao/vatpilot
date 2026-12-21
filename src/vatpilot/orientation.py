"""Orientation that keeps the keep-clear zones free of supports (`--orient clear`).

Supports land on the faces that look down. Among directions spread over the sphere, the one chosen to face the film
(up) leaves the least downward area inside the keep-clear zones, then the least downward area in all.
"""

from dataclasses import dataclass

import numpy as np
import trimesh

# A face looks down, and gets supports, when its normal is within 60° of straight down.
DOWNWARD = -0.5
DIRECTIONS = 2000
# Directions whose downward area in the zones exceeds the best one by less than this are equally clear.
ZONE_TOLERANCE_MM2 = 0.5
CHUNK = 50
# Faces are counted in a zone by their centre: longer edges are split first, so that a coarse mesh fills small zones.
MAX_EDGE_MM = 1.0


@dataclass(frozen=True)
class Zone:
    centre: np.ndarray
    radius: float

    @classmethod
    def parse(cls, text: str) -> "Zone":
        values = [float(value) for value in text.split(",")]
        if len(values) != 4 or values[3] <= 0:
            raise ValueError(f"expected x,y,z,radius: {text}")
        return cls(np.array(values[:3]), values[3])


@dataclass(frozen=True)
class Choice:
    up: np.ndarray
    downward_in_zones_mm2: float
    downward_mm2: float

    def orientation(self) -> str:
        """The --orient value of vatpilot-slicer."""
        return "up:" + ",".join(f"{value:.4f}" for value in self.up)


def spread_directions(count: int = DIRECTIONS) -> np.ndarray:
    """Unit vectors spread evenly over the sphere (Fibonacci lattice)."""
    rank = np.arange(count) + 0.5
    polar = np.arccos(1 - 2 * rank / count)
    turn = np.pi * (1 + 5**0.5) * rank
    return np.c_[np.cos(turn) * np.sin(polar), np.sin(turn) * np.sin(polar), np.cos(polar)]


def in_zones(points: np.ndarray, zones: list[Zone]) -> np.ndarray:
    inside = np.zeros(len(points), dtype=bool)
    for zone in zones:
        inside |= np.linalg.norm(points - zone.centre, axis=1) <= zone.radius
    return inside


def downward_areas(mesh: trimesh.Trimesh, zones: list[Zone], ups: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each up direction: the downward area in the zones, and in all (mm²)."""
    mesh = mesh.subdivide_to_size(MAX_EDGE_MM)
    normals = mesh.face_normals.astype(np.float32)
    areas = mesh.area_faces.astype(np.float32)
    zoned = in_zones(mesh.triangles_center, zones)
    in_zone_areas = []
    total_areas = []
    for start in range(0, len(ups), CHUNK):
        down = normals @ ups[start : start + CHUNK].T.astype(np.float32) < DOWNWARD
        total_areas.append(areas @ down)
        in_zone_areas.append(areas[zoned] @ down[zoned])
    return np.concatenate(in_zone_areas), np.concatenate(total_areas)


def clear_up(mesh: trimesh.Trimesh, zones: list[Zone]) -> Choice:
    """The up direction, in the frame of the mesh, that best keeps the zones free of supports."""
    if not zones:
        raise ValueError("--orient clear needs at least one --keep-clear zone")
    ups = spread_directions()
    in_zone_areas, total_areas = downward_areas(mesh, zones, ups)
    clear_enough = in_zone_areas <= in_zone_areas.min() + ZONE_TOLERANCE_MM2
    best = np.flatnonzero(clear_enough)[np.argmin(total_areas[clear_enough])]
    return Choice(ups[best], round(float(in_zone_areas[best]), 1), round(float(total_areas[best]), 1))


def object_frame(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """The mesh centred on its bounding box: the object frame of vatpilot-slicer."""
    centred = mesh.copy()
    centred.apply_translation(-centred.bounds.mean(axis=0))
    return centred
