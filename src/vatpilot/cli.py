"""vatpilot: resin print preparation, made to be driven by an agent.

  vatpilot zones <part.stl|project.3mf> <picture.png> [--keep-clear x,y,z,radius ...] [--few-supports ...]
                 [--medium-tips ...]
  vatpilot prepare <part.stl> <project.3mf> [--hollow] [--orient ORIENTATION] [--keep-clear x,y,z,radius ...]
                   [--few-supports x,y,z,radius ...]
  vatpilot holes map <project.3mf> <map.png>
  vatpilot holes drill <project.3mf> <drilled.3mf> --length <mm> --at x,y [--at x,y ...]
  vatpilot slice <part.stl|project.3mf> <output.goo|output.ctb> [--hollow] [--orient ORIENTATION]
                 [--medium-tips x,y,z,radius ...] [--keep-clear x,y,z,radius ...] [--few-supports ...]

ORIENTATION: supports (fewest supports, default), quality, height, none, clear (keeps the --keep-clear zones free
of supports, then the --few-supports zones as free as it can) or up:x,y,z (this direction of the object frame
faces the film). Zones are in the object frame: the part centred on its bounding box, as `vatpilot zones` and
`vatpilot holes map` draw it.

Every command accepts --printer, --supports and --resin (a name in profiles/, or a .ini file).
`slice` writes next to its output the STL of the part with its supports, a contact sheet of the supports, the
sections of the drain holes and a JSON report (<output>-report.json) that lists what to check.
"""

import argparse
import json
import sys
from pathlib import Path

from vatpilot import holes, pictures, slicing
from vatpilot.tools import Profiles, ToolError


def _point(text: str) -> tuple[float, float]:
    values = text.split(",")
    if len(values) != 2:
        raise argparse.ArgumentTypeError(f"expected x,y: {text}")
    return float(values[0]), float(values[1])


def _zone(text: str) -> str:
    values = text.split(",")
    if len(values) != 4 or float(values[3]) <= 0:
        raise argparse.ArgumentTypeError(f"expected x,y,z,radius: {text}")
    return text


ORIENTATIONS = ("supports", "quality", "height", "none", "clear")


def _orientation(text: str) -> str:
    if text in ORIENTATIONS:
        return text
    values = text.removeprefix("up:").split(",")
    if not text.startswith("up:") or len(values) != 3:
        raise argparse.ArgumentTypeError(f"expected one of {', '.join(ORIENTATIONS)} or up:x,y,z: {text}")
    if all(float(value) == 0 for value in values):
        raise argparse.ArgumentTypeError(f"the up direction cannot be zero: {text}")
    return text


def _zones(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--keep-clear",
        type=_zone,
        action="append",
        default=[],
        help="x,y,z,radius in the object frame: no support there (a point holding an island is kept and reported)",
    )


def _few_supports(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--few-supports",
        type=_zone,
        action="append",
        default=[],
        help="x,y,z,radius in the object frame: --orient clear turns it to get as few supports as it can",
    )


def _medium_tips(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--medium-tips",
        type=_zone,
        action="append",
        default=[],
        help="x,y,z,radius in the object frame: Ø0.8 tips instead of the profile ones",
    )


def _parser() -> argparse.ArgumentParser:
    defaults = Profiles()
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--printer", default=defaults.printer, help="name in profiles/printer, or a .ini file")
    common.add_argument("--supports", default=defaults.supports, help="name in profiles/supports, or a .ini file")
    common.add_argument("--resin", default=defaults.resin, help="name in profiles/resin, or a .ini file")

    parser = argparse.ArgumentParser(
        prog="vatpilot",
        description=__doc__.split("\n")[0],
        epilog=__doc__.split("\n\n", 2)[2],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)

    prepare = commands.add_parser("prepare", parents=[common], help="simplify, orient, write a project")
    prepare.add_argument("part", type=Path)
    prepare.add_argument("project", type=Path)
    prepare.add_argument("--hollow", action="store_true", help="the part will be hollowed: add drain holes next")
    prepare.add_argument("--orient", default="supports", type=_orientation, help="see ORIENTATION above")
    _zones(prepare)
    _few_supports(prepare)

    zones = commands.add_parser("zones", help="draw the part with its zones, to check them before slicing")
    zones.add_argument("part", type=Path, help="a .stl, or a .3mf from prepare")
    zones.add_argument("picture", type=Path)
    _zones(zones)
    _few_supports(zones)
    _medium_tips(zones)

    hole = commands.add_parser("holes", help="drain holes of a hollowed part")
    hole_commands = hole.add_subparsers(dest="holes_command", required=True)
    hole_map = hole_commands.add_parser("map", help="draw the underside of the part, to choose where to drill")
    hole_map.add_argument("project", type=Path)
    hole_map.add_argument("map", type=Path)
    hole_drill = hole_commands.add_parser("drill", help="write vertical Ø3 holes entering from below")
    hole_drill.add_argument("project", type=Path)
    hole_drill.add_argument("drilled", type=Path)
    hole_drill.add_argument("--length", type=float, required=True, help="mm from the surface")
    hole_drill.add_argument(
        "--at",
        type=_point,
        action="append",
        required=True,
        help="x,y in the map frame; write --at=-4.5,2 when x is negative",
    )

    slice_ = commands.add_parser("slice", parents=[common], help="supports, slicing, pictures and checks")
    slice_.add_argument("source", type=Path, help="a .stl, or a .3mf from prepare")
    slice_.add_argument("output", type=Path, help=".goo or .ctb")
    slice_.add_argument("--hollow", action="store_true", help="hollow a part without drain holes")
    slice_.add_argument(
        "--orient",
        default="supports",
        type=_orientation,
        help="orientation of a .stl, see ORIENTATION above (a .3mf keeps the orientation of its project)",
    )
    _medium_tips(slice_)
    _zones(slice_)
    _few_supports(slice_)
    return parser


def _profiles(arguments: argparse.Namespace) -> Profiles:
    return Profiles(printer=arguments.printer, supports=arguments.supports, resin=arguments.resin)


def _run(arguments: argparse.Namespace) -> None:
    if arguments.command == "prepare":
        slicing.prepare(
            arguments.part.resolve(),
            arguments.project.resolve(),
            _profiles(arguments),
            arguments.hollow,
            arguments.orient,
            arguments.keep_clear,
            arguments.few_supports,
        )
        print(f"project: {arguments.project}")
        return
    if arguments.command == "zones":
        pictures.draw_zones(
            arguments.part, arguments.picture, arguments.keep_clear, arguments.few_supports, arguments.medium_tips
        )
        print(f"zones: {arguments.picture}")
        return
    if arguments.command == "holes" and arguments.holes_command == "map":
        holes.draw_map(arguments.project, arguments.map)
        print(f"map: {arguments.map}")
        return
    if arguments.command == "holes":
        drilled = holes.drill(arguments.project, arguments.drilled, arguments.length, arguments.at)
        print(json.dumps(drilled))
        return
    request = slicing.SliceRequest(
        source=arguments.source.resolve(),
        output=arguments.output.resolve(),
        profiles=_profiles(arguments),
        hollow=arguments.hollow,
        medium_tips=arguments.medium_tips,
        keep_clear=arguments.keep_clear,
        few_supports=arguments.few_supports,
        orientation=arguments.orient,
    )
    print(slicing.summary(slicing.slice_part(request)))


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        _run(arguments)
    except (ToolError, holes.HoleError, ValueError) as error:
        print(f"vatpilot: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
