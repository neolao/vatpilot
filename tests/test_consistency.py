import numpy as np
import pytest
import trimesh

from vatpilot.consistency import missing_regions, rasterise
from vatpilot.uvtools import Display

# 0.05 mm pixels over 20 x 10 mm, mirrored like a Mars 4 Ultra.
SMALL = Display(width_mm=20, height_mm=10, pixels_x=400, pixels_y=200, mirror_x=True, mirror_y=False, layer_height=0.05)


def _part():
    return trimesh.creation.box(extents=(6, 4, 4), transform=trimesh.transformations.translation_matrix((6, 5, 2)))


def _pillar():
    return trimesh.creation.cylinder(
        radius=0.5, height=4, transform=trimesh.transformations.translation_matrix((14, 5, 2))
    )


def test_a_support_missing_from_the_layer_is_found_where_it_stands():
    layer = rasterise([_part()], 1.0, SMALL)
    expected = rasterise([_part(), _pillar()], 1.0, SMALL)

    regions = missing_regions(expected, layer, edge_pixels=3, display=SMALL)

    assert len(regions) == 1
    assert regions[0]["centre_mm"] == pytest.approx([14, 5], abs=0.1)
    assert regions[0]["area_mm2"] == pytest.approx(np.pi * 0.5**2, rel=0.15)


def test_a_layer_holding_the_whole_stl_misses_nothing():
    expected = rasterise([_part(), _pillar()], 1.0, SMALL)

    assert missing_regions(expected, expected.copy(), edge_pixels=3, display=SMALL) == []


def test_a_rim_thinner_than_the_edge_margin_is_ignored():
    expected = rasterise([_part()], 1.0, SMALL)
    shrunk = np.zeros_like(expected)
    shrunk[2:-2, 2:-2] = expected[:-4, :-4] & expected[4:, 4:]

    assert missing_regions(expected, shrunk, edge_pixels=3, display=SMALL) == []


def test_a_cavity_is_not_expected_in_the_layer():
    hollow = trimesh.boolean.difference(
        [
            _part(),
            trimesh.creation.box(extents=(4, 2, 2), transform=trimesh.transformations.translation_matrix((6, 5, 2))),
        ],
        engine="manifold",
    )

    image = rasterise([hollow], 2.0, SMALL)

    assert not image[100, SMALL.pixels_x - 120]  # the centre of the cavity, x = 6 mm mirrored
    assert image[100, SMALL.pixels_x - 65]  # the wall, x = 8.75 mm


def test_pixels_and_millimetres_round_trip():
    assert SMALL.to_mm(*SMALL.to_pixels(3.2, 7.1)) == pytest.approx((3.2, 7.1))
