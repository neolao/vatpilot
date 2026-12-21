import numpy as np
import pytest
import trimesh

from vatpilot.orientation import Zone, clear_up, downward_areas, object_frame, spread_directions

UP = np.array([[0.0, 0.0, 1.0]])


def box():
    return trimesh.creation.box(extents=(20, 10, 6))


def test_directions_are_unit_vectors_spread_over_the_sphere():
    directions = spread_directions(500)

    assert np.allclose(np.linalg.norm(directions, axis=1), 1)
    assert abs(directions.mean(axis=0)).max() < 0.01


def test_the_bottom_face_looks_down_when_up_is_z():
    bottom = Zone(np.array([0.0, 0.0, -3.0]), 2.0)

    in_zone, total = downward_areas(box(), [bottom], UP)

    assert total[0] == pytest.approx(200)
    assert in_zone[0] == pytest.approx(np.pi * 2**2, rel=0.3)


def test_clear_orientation_keeps_the_zone_from_looking_down():
    bottom = Zone(np.array([0.0, 0.0, -3.0]), 2.0)

    choice = clear_up(box(), [bottom])

    assert choice.downward_in_zones_mm2 == 0
    assert choice.up @ [0, 0, -1] > -0.5


def test_clear_orientation_leaves_the_least_area_looking_down():
    choice = clear_up(box(), [Zone(np.array([0.0, 0.0, 3.0]), 2.0)])

    assert choice.downward_mm2 == pytest.approx(60, abs=1)


def test_clear_orientation_needs_a_zone():
    with pytest.raises(ValueError, match="keep-clear"):
        clear_up(box(), [])


def test_the_slicer_orientation_names_the_direction():
    choice = clear_up(box(), [Zone(np.array([0.0, 0.0, -3.0]), 2.0)])

    assert choice.orientation().startswith("up:")
    assert len(choice.orientation().removeprefix("up:").split(",")) == 3


@pytest.mark.parametrize("text", ["0,0,0", "0,0,0,0", "a,0,0,1"])
def test_a_malformed_zone_is_refused(text):
    with pytest.raises(ValueError):
        Zone.parse(text)


def test_the_object_frame_is_centred_on_the_bounding_box():
    moved = box()
    moved.apply_translation((50, 30, 3))

    assert np.allclose(object_frame(moved).bounds.mean(axis=0), 0)
