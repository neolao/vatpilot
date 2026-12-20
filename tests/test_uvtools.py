import pytest

from vatpilot.uvtools import Display, parse_issues, parse_properties

MARS_4_ULTRA = Display(
    width_mm=153.36, height_mm=77.76, pixels_x=8520, pixels_y=4320, mirror_x=True, mirror_y=False, layer_height=0.035
)


def test_island_is_located_where_the_slicer_reports_its_abandoned_point():
    # Real case: UVtools island under the watering can handle of a figurine; vatpilot-slicer reported the support
    # point it could not connect at (68.254, 36.881, 22.586) in the print frame, pad underside at z = -6.
    issues = parse_issues("Island, 817, 647px², {X=4715,Y=2255,Width=26,Height=33}", MARS_4_ULTRA, bottom_z=-6.0)

    assert len(issues) == 1
    island = issues[0]
    assert island["kind"] == "island"
    assert island["layers"] == [817, 817]
    assert island["centre_mm"] == pytest.approx([68.254, 36.881], abs=0.05)
    assert island["z_mm"][0] == pytest.approx(22.586, abs=0.035)
    assert island["area_mm2"] == pytest.approx(647 * 0.018 * 0.018, abs=1e-3)


def test_suction_cup_spans_its_layer_range_and_has_a_volume():
    line = "SuctionCup, 267-415  (149), 36498722px³, {X=4236,Y=1697,Width=590,Height=667}"

    cup = parse_issues(line, MARS_4_ULTRA, bottom_z=-6.0)[0]

    assert cup["kind"] == "suction_cup"
    assert cup["layers"] == [267, 415]
    assert cup["z_mm"] == pytest.approx([-6.0 + 267 * 0.035, -6.0 + 416 * 0.035])
    assert cup["size_mm"] == pytest.approx([590 * 0.018, 667 * 0.018], abs=0.01)
    assert cup["volume_mm3"] == pytest.approx(36498722 * 0.018 * 0.018 * 0.035, rel=1e-3)


def test_lines_that_are_not_issues_are_ignored():
    text = "Opening file a.goo: Done in 3s\nIssues: 0\nDetecting issues: Done in 1s"

    assert parse_issues(text, MARS_4_ULTRA, bottom_z=0) == []


@pytest.mark.parametrize(
    ("mirror_x", "mirror_y", "expected"),
    [(False, False, (1.8, 77.76 - 3.6)), (True, False, (153.36 - 1.8, 77.76 - 3.6)), (True, True, (153.36 - 1.8, 3.6))],
)
def test_pixels_follow_the_display_mirror(mirror_x, mirror_y, expected):
    display = Display(153.36, 77.76, 8520, 4320, mirror_x, mirror_y, 0.035)

    assert display.to_mm(100, 200) == pytest.approx(expected)


def test_properties_read_the_display_and_skip_other_lines():
    text = "Opening file: Done\nResolutionX: 8520\nResolutionY: 4320\nDisplayWidth: 153.36\nDisplayHeight: 77.76\n"
    text += "DisplayMirror: Horizontally\nLayerHeight: 0.035\nPrintTimeString: 05h43m"

    properties = parse_properties(text)

    assert properties["PrintTimeString"] == "05h43m"
    assert Display.from_properties(properties) == MARS_4_ULTRA
