import pytest

from vatpilot.holes import STICK_OUT, HoleError, draw_map, drill, read_holes


def test_drilled_hole_enters_through_the_underside(box_project, tmp_path):
    drilled = tmp_path / "drilled.3mf"

    report = drill(box_project, drilled, 4, [(2, 1)])

    # The box is 6 mm high, centred on the origin of the object frame: its underside is at z = -3.
    assert report == [{"x": 2, "y": 1, "surface_z": -3.0}]
    hole = read_holes(drilled)[0]
    assert hole["position"] == pytest.approx([2, 1, -3 - STICK_OUT])
    assert hole["direction"] == pytest.approx([0, 0, 1])
    assert hole["radius"] == pytest.approx(1.5)
    assert hole["length"] == pytest.approx(4 + STICK_OUT)


def test_several_holes_are_written_in_one_project(box_project, tmp_path):
    drilled = tmp_path / "drilled.3mf"

    drill(box_project, drilled, 4, [(-5, 0), (5, 0)])

    assert [hole["position"][0] for hole in read_holes(drilled)] == pytest.approx([-5, 5])


def test_a_drilled_project_is_not_drilled_again(box_project, tmp_path):
    drill(box_project, tmp_path / "once.3mf", 4, [(0, 0)])

    with pytest.raises(HoleError, match="already has holes"):
        drill(tmp_path / "once.3mf", tmp_path / "twice.3mf", 4, [(0, 0)])


def test_a_hole_outside_the_part_is_refused(box_project, tmp_path):
    with pytest.raises(HoleError, match="no surface"):
        drill(box_project, tmp_path / "drilled.3mf", 4, [(30, 0)])


def test_a_project_without_holes_has_none(box_project):
    assert read_holes(box_project) == []


def test_map_is_drawn(box_project, tmp_path):
    draw_map(box_project, tmp_path / "map.png")

    assert (tmp_path / "map.png").stat().st_size > 0
