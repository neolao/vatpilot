"""The whole chain on our own pieces: vatpilot-slicer, Blender and UVtools must be installed."""

import json
import re
from pathlib import Path

import pytest
import trimesh

from vatpilot import tools
from vatpilot.cli import main

FIXTURES = Path(__file__).parent / "fixtures"
pytestmark = pytest.mark.slow


@pytest.fixture(autouse=True)
def installed_tools():
    try:
        tools.slicer()
        tools.uvtools()
        tools.blender()
    except tools.ToolError as error:
        pytest.skip(str(error))


def test_supports_landing_on_the_part_are_printed(tmp_path):
    # Printed on the pad, the mushroom cap is supported from its slab: anchors (docs/prusaslicer-fixes.md). The layers
    # must hold them as the STL does. A build that drops every anchor fails here (checked on 2026-12-20 with such a
    # build: 58 regions missing, 6 islands). The original defect drops them only when no junction exists yet, which
    # depends on thread timing, so an unpatched build may pass.
    light = (tools.PROFILES / "supports" / "light.ini").read_text()
    on_the_pad = re.sub(r"(?m)^support_object_elevation = .*$", "support_object_elevation = 0", light)
    on_the_pad = re.sub(r"(?m)^pad_around_object = .*$", "pad_around_object = 1", on_the_pad)
    (tmp_path / "on-the-pad.ini").write_text(on_the_pad)
    output = tmp_path / "mushroom.goo"

    code = main(
        ["slice", str(FIXTURES / "mushroom.stl"), str(output), "--orient", "none"]
        + ["--supports", str(tmp_path / "on-the-pad.ini")]
    )

    assert code == 0
    report = json.loads((tmp_path / "mushroom-report.json").read_text())
    assert report["stl_versus_layers"]["checked_layers"] > 0
    assert report["stl_versus_layers"]["missing_from_layers"] == []
    assert [issue for issue in report["issues"] if issue["kind"] == "island"] == []
    assert report["slicer"]["abandoned_points"] == []
    assert report["print"]["bottom_layers"] == 4
    for name in ("printer_file", "stl", "supports_sheet"):
        assert Path(report["files"][name]).stat().st_size > 0
    assert "hole_sections" not in report["files"]


def test_a_hollowed_part_is_drilled_and_its_holes_drawn(tmp_path):
    block = trimesh.creation.box(extents=(20, 20, 14))
    block.apply_transform(trimesh.transformations.euler_matrix(0.3, 0.2, 0))
    block.export(tmp_path / "block.stl")
    project = tmp_path / "block.3mf"
    drilled = tmp_path / "block-drilled.3mf"

    assert main(["prepare", str(tmp_path / "block.stl"), str(project), "--hollow", "--orient", "none"]) == 0
    assert main(["holes", "drill", str(project), str(drilled), "--length", "6", "--at", "0,0"]) == 0
    assert main(["slice", str(drilled), str(tmp_path / "block.goo")]) == 0

    report = json.loads((tmp_path / "block-report.json").read_text())
    assert report["slicer"]["hollowed"] is True
    assert report["slicer"]["drain_holes"] == 1
    assert report["slicer"]["warnings"] == []
    assert Path(report["files"]["hole_sections"]).stat().st_size > 0


def test_keep_clear_zones_lose_their_support_points_but_islands_keep_theirs(tmp_path):
    # The whole mushroom in the zone: the points under the cap go; those under the slab hold the first layer, an
    # island, and stay (checked on 2026-12-21: 10 removed, 29 kept).
    report = tmp_path / "slicer.json"

    tools.run(
        [tools.slicer(), *tools.Profiles().arguments(), "--orient", "none", "--keep-clear", "0,0,0,30"]
        + ["--sl1", str(tmp_path / "m.sl1"), "--stl", str(tmp_path / "m"), "--report", str(report)]
        + [str(FIXTURES / "mushroom.stl")],
        quiet=True,
    )

    points = json.loads(report.read_text())["support_points"]
    assert points["removed_from_keep_clear_zones"] > 0
    kept = points["kept_in_keep_clear_zones"]
    assert kept
    slab_bottom = min(point[2] for point in kept)
    assert all(point[2] == pytest.approx(slab_bottom, abs=0.05) for point in kept)
