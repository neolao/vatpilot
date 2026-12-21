import pytest
import trimesh

from vatpilot.cli import main


def test_drill_writes_holes_and_prints_them(box_project, tmp_path, capsys):
    code = main(["holes", "drill", str(box_project), str(tmp_path / "d.3mf"), "--length", "4", "--at", "0,0"])

    assert code == 0
    assert '"surface_z": -3.0' in capsys.readouterr().out


def test_a_refused_hole_exits_with_an_error(box_project, tmp_path, capsys):
    code = main(["holes", "drill", str(box_project), str(tmp_path / "d.3mf"), "--length", "4", "--at", "40,0"])

    assert code == 1
    assert "no surface" in capsys.readouterr().err


@pytest.mark.parametrize("zone", ["0,0,0", "0,0,0,-1"])
def test_a_malformed_zone_is_refused(zone, tmp_path):
    with pytest.raises(SystemExit):
        main(["slice", "part.stl", str(tmp_path / "out.goo"), "--medium-tips", zone])


def test_an_unknown_output_format_is_refused(tmp_path, capsys):
    code = main(["slice", "part.stl", str(tmp_path / "out.zip")])

    assert code == 1
    assert ".goo or .ctb" in capsys.readouterr().err


@pytest.mark.parametrize("orientation", ["sideways", "up:0,0,0", "up:1,0"])
def test_a_malformed_orientation_is_refused(orientation, tmp_path):
    with pytest.raises(SystemExit):
        main(["slice", "part.stl", str(tmp_path / "out.goo"), "--orient", orientation])


def test_a_project_cannot_be_oriented_again(box_project, tmp_path, capsys):
    code = main(["slice", str(box_project), str(tmp_path / "out.goo"), "--orient", "clear", "--keep-clear", "0,0,0,1"])

    assert code == 1
    assert "keeps the orientation of its project" in capsys.readouterr().err


def test_clear_orientation_without_a_zone_is_refused(tmp_path, capsys):
    part = tmp_path / "box.stl"
    trimesh.creation.box(extents=(4, 4, 4)).export(part)

    code = main(["prepare", str(part), str(tmp_path / "box.3mf"), "--orient", "clear"])

    assert code == 1
    assert "keep-clear" in capsys.readouterr().err


def test_few_supports_zones_without_clear_orientation_are_refused(tmp_path, capsys):
    code = main(["slice", "part.stl", str(tmp_path / "out.goo"), "--few-supports", "0,0,0,1"])

    assert code == 1
    assert "steer --orient clear only" in capsys.readouterr().err
