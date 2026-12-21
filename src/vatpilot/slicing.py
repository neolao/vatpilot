"""The slicing chain: vatpilot-slicer, pictures, UVtools conversion and checks, JSON report."""

import json
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import trimesh

from vatpilot import consistency, holes, pictures, uvtools
from vatpilot.orientation import Zone, clear_up, object_frame
from vatpilot.tools import Profiles, run, slicer

FORMATS = {".goo": "goo", ".ctb": "CTBEncryptedFile"}
# Issues an agent must look at; resin traps of a few pixels are noise and are only counted.
REPORTED_KINDS = ("island", "suction_cup", "overhang")
FRAMES = {
    "print_frame": "mm, frame of <output>.stl and of the printer bed; z = 0 at the bottom of the part",
    "object_frame": "mm, frame of the part centred on its bounding box, as in `vatpilot holes map`",
}


@dataclass
class SliceRequest:
    source: Path
    output: Path
    profiles: Profiles = field(default_factory=Profiles)
    hollow: bool = False
    medium_tips: list[str] = field(default_factory=list)
    keep_clear: list[str] = field(default_factory=list)
    few_supports: list[str] = field(default_factory=list)
    orientation: str = "supports"


def outputs(output: Path) -> dict[str, Path]:
    stem = output.with_suffix("")
    return {
        "printer_file": output,
        "stl": stem.with_suffix(".stl"),
        "supports_sheet": Path(f"{stem}-supports.png"),
        "hole_sections": Path(f"{stem}-holes.png"),
        "report": Path(f"{stem}-report.json"),
    }


def resolve_orientation(
    source: Path, orientation: str, keep_clear: list[str], few_supports: list[str]
) -> tuple[str, dict]:
    """The --orient value of vatpilot-slicer, and what to report: for `clear`, the direction chosen."""
    if orientation != "clear" and few_supports:
        raise ValueError("--few-supports zones steer --orient clear only")
    if orientation != "clear":
        return orientation, {"requested": orientation}
    if source.suffix == ".3mf":
        raise ValueError("a .3mf keeps the orientation of its project: --orient clear applies to a .stl")
    choice = clear_up(
        object_frame(trimesh.load(source, force="mesh")),
        [Zone.parse(zone) for zone in keep_clear],
        [Zone.parse(zone) for zone in few_supports],
    )
    chosen = {
        "requested": "clear",
        "up_in_object_frame": [round(float(value), 4) for value in choice.up],
        "downward_in_keep_clear_zones_mm2": choice.downward_in_keep_clear_mm2,
        "downward_in_few_supports_zones_mm2": choice.downward_in_few_supports_mm2,
        "downward_mm2": choice.downward_mm2,
    }
    return choice.orientation(), chosen


def prepare(
    source: Path,
    project: Path,
    profiles: Profiles,
    hollow: bool,
    orientation: str,
    keep_clear: list[str],
    few_supports: list[str],
) -> dict:
    """Writes the project; returns the orientation to report."""
    slicer_orientation, chosen = resolve_orientation(source, orientation, keep_clear, few_supports)
    command = [slicer(), *profiles.arguments(), "--orient", slicer_orientation, "--project", str(project)]
    if hollow:
        command.append("--hollow")
    run([*command, str(source)])
    return chosen


def slice_part(request: SliceRequest) -> dict:
    if request.output.suffix not in FORMATS:
        raise ValueError(f"output must end with {' or '.join(FORMATS)}: {request.output}")
    files = outputs(request.output)
    hole_count = 0
    if request.source.suffix == ".3mf":
        hole_count = len(holes.read_holes(request.source))
    hollow = request.hollow or hole_count > 0
    slicer_orientation, chosen = resolve_orientation(
        request.source, request.orientation, request.keep_clear, request.few_supports
    )

    with tempfile.TemporaryDirectory(prefix=".vatpilot.", dir=request.output.parent) as directory:
        work = Path(directory)
        command = [slicer(), *request.profiles.arguments(), "--sl1", str(work / "part.sl1")]
        command += ["--stl", str(work / "part"), "--report", str(work / "slicer.json")]
        command += ["--orient", slicer_orientation]
        if hollow:
            command.append("--hollow")
        for zone in request.medium_tips:
            command += ["--medium-tips", zone]
        for zone in request.keep_clear:
            command += ["--keep-clear", zone]
        run([*command, str(request.source)])
        slicer_report = json.loads((work / "slicer.json").read_text())

        pictures.render(work / "part-part.stl", work / "part-supports.stl", work / "view")
        pictures.add_thumbnail(work / "part.sl1", work / "view-front.png")
        uvtools.convert(str(work / "part.sl1"), FORMATS[request.output.suffix], str(request.output))
        properties = uvtools.properties(str(request.output))
        display = uvtools.Display.from_properties(properties)
        agreement = consistency.check(work / "part.sl1", work / "part-part.stl", work / "part-supports.stl", display)
        shutil.copy(work / "part.stl", files["stl"])
        pictures.contact_sheet(work / "view", request.source.stem, files["supports_sheet"])

    if hole_count:
        holes.draw_sections(request.source, files["hole_sections"], request.profiles)
    else:
        files.pop("hole_sections")
        Path(f"{request.output.with_suffix('')}-holes.png").unlink(missing_ok=True)

    bottom_z = slicer_report["print_bounds"]["min"][2]
    found = uvtools.issues(str(request.output), display, bottom_z)

    report = {
        "frames": FRAMES,
        "files": {name: str(path) for name, path in files.items()},
        "print": {
            "layers": int(properties["LayerCount"]),
            "layer_height_mm": display.layer_height,
            "height_mm": float(properties["PrintHeight"]),
            "resin_ml": float(properties["MaterialMilliliters"]),
            "print_time": properties["PrintTimeString"],
            "bottom_layers": int(properties["BottomLayerCount"]),
            "exposure_s": float(properties["ExposureTime"]),
            "bottom_exposure_s": float(properties["BottomExposureTime"]),
        },
        "slicer": slicer_report,
        "orientation": chosen,
        "issues": [issue for issue in found if issue["kind"] in REPORTED_KINDS],
        "resin_traps": sum(1 for issue in found if issue["kind"] == "resin_trap"),
        "stl_versus_layers": agreement,
    }
    files["report"].write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return report


def summary(report: dict) -> str:
    """A few lines for a human; the report holds the details."""
    printed = report["print"]
    points = report["slicer"]["support_points"]
    lines = [
        f"{printed['layers']} layers, {printed['height_mm']:g} mm, {printed['resin_ml']:g} ml, {printed['print_time']}",
        f"support points: {points['final']} ({points['placed_by_prusaslicer']} placed, "
        f"{points['removed_from_cavities']} removed from cavities, {points['added_under_islands']} added under "
        f"islands, {points['removed_from_keep_clear_zones']} removed from keep-clear zones, "
        f"{points['medium_tips']} medium tips)",
    ]
    for point in points["kept_in_keep_clear_zones"]:
        lines.append(f"support point kept in a keep-clear zone at {point} (object frame): it holds an island")
    for point in report["slicer"]["abandoned_points"]:
        lines.append(f"abandoned support point at {point['print_frame']} (print frame)")
    for region in report["stl_versus_layers"]["missing_from_layers"]:
        lines.append(
            f"in the STL but not in the layers (slicer defect): layer {region['layer']}, z {region['z_mm']} mm, "
            f"at {region['centre_mm']}, {region['area_mm2']} mm²"
        )
    for issue in report["issues"]:
        lines.append(
            f"{issue['kind']}: layers {issue['layers'][0]}-{issue['layers'][1]}, z {issue['z_mm'][0]} mm, "
            f"at {issue['centre_mm']}, {issue['size_mm'][0]} x {issue['size_mm'][1]} mm"
        )
    lines.append(f"report: {report['files']['report']}")
    return "\n".join(lines)
