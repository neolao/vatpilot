"""Writes mushroom.stl: a slab with a post holding a mushroom cap.

Printed on the pad (no elevation), the slab needs no support; the cone under the cap does, and its supports cannot
reach the bed through the slab: PrusaSlicer lands them on the part with anchors (reversed tips), the support element
of the anchors defect (docs/prusaslicer-fixes.md). The cone grows from the post, so the cap starts no island.

    uv run python tests/fixtures/make_mushroom.py
"""

from pathlib import Path

import numpy as np
import trimesh

move = trimesh.transformations.translation_matrix
slope = np.tan(np.radians(30))
slab = trimesh.creation.box(extents=(24, 24, 3), transform=move((0, 0, 1.5)))
post = trimesh.creation.cylinder(radius=2, height=6, transform=move((0, 0, 5.5)))
# Cone under the cap, from the post (r = 2 at z = 8) up to the rim (r = 9 at z = 8 + 7 tan 30°): 30° from horizontal.
cone = trimesh.creation.cone(radius=9, height=9 * slope, sections=64)
cone.apply_transform(trimesh.transformations.rotation_matrix(np.pi, (1, 0, 0)))
cone.apply_translation((0, 0, 8 - 2 * slope + 9 * slope))
rim = trimesh.creation.cylinder(radius=9, height=2, sections=64, transform=move((0, 0, 8 + 7 * slope + 1)))
piece = trimesh.boolean.union([slab, post, cone, rim], engine="manifold")
assert piece.is_watertight
piece.export(Path(__file__).with_name("mushroom.stl"))
