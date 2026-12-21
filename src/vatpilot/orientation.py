"""Orientation that keeps the keep-clear zones free of supports (`--orient clear`).

Supports land on the faces that look down. Among directions spread over the sphere, the one chosen to face the film
(up) leaves the least downward area inside the keep-clear zones, then inside the few-supports zones, then in all.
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
    downward_in_keep_clear_mm2: float
    downward_in_few_supports_mm2: float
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


def downward_areas(
    mesh: trimesh.Trimesh, zone_sets: list[list[Zone]], ups: np.ndarray
) -> tuple[list[np.ndarray], np.ndarray]:
    """For each up direction: the downward area in each set of zones, and in all (mm²)."""
    mesh = mesh.subdivide_to_size(MAX_EDGE_MM)
    normals = mesh.face_normals.astype(np.float32)
    areas = mesh.area_faces.astype(np.float32)
    zoned = [in_zones(mesh.triangles_center, zones) for zones in zone_sets]
    in_zone_areas = [[] for _ in zone_sets]
    total_areas = []
    for start in range(0, len(ups), CHUNK):
        down = normals @ ups[start : start + CHUNK].T.astype(np.float32) < DOWNWARD
        total_areas.append(areas @ down)
        for found, inside in zip(in_zone_areas, zoned, strict=True):
            found.append(areas[inside] @ down[inside])
    return [np.concatenate(found) for found in in_zone_areas], np.concatenate(total_areas)


def _least(areas: np.ndarray, candidates: np.ndarray) -> np.ndarray:
    """The candidates whose area exceeds the least one by less than the tolerance."""
    return candidates[areas[candidates] <= areas[candidates].min() + ZONE_TOLERANCE_MM2]


def clear_up(mesh: trimesh.Trimesh, keep_clear: list[Zone], few_supports: list[Zone]) -> Choice:
    """The up direction, in the frame of the mesh, that best keeps the zones free of supports."""
    if not keep_clear and not few_supports:
        raise ValueError("--orient clear needs at least one --keep-clear or --few-supports zone")
    ups = spread_directions()
    (clear_areas, few_areas), total_areas = downward_areas(mesh, [keep_clear, few_supports], ups)
    candidates = _least(few_areas, _least(clear_areas, np.arange(len(ups))))
    best = candidates[np.argmin(total_areas[candidates])]
    return Choice(
        ups[best],
        round(float(clear_areas[best]), 1),
        round(float(few_areas[best]), 1),
        round(float(total_areas[best]), 1),
    )


def object_frame(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """The mesh centred on its bounding box: the object frame of vatpilot-slicer."""
    centred = mesh.copy()
    centred.apply_translation(-centred.bounds.mean(axis=0))
    return centred
