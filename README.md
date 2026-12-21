# vatpilot

Resin (MSLA) print preparation made to be driven by an AI agent: orientation, hollowing, drain holes, supports and
slicing, with pictures to look at and a JSON report that lists what to check. No GUI.

vatpilot stands on two existing tools:
- **libslic3r**, the core of [PrusaSlicer](https://github.com/prusa3d/PrusaSlicer), linked into `vatpilot-slicer`
  with patches and workarounds for the defects found so far ([docs/prusaslicer-fixes.md](docs/prusaslicer-fixes.md));
- **[UVtools](https://github.com/sn4k3/UVtools)**, which converts the slices to the printer format and finds islands
  and suction cups layer by layer.

## How it works

```
  part.stl ──► vatpilot prepare ──► project.3mf ──► vatpilot holes drill ──► drilled.3mf
   (solid part: straight to slice)   (oriented,       (map, then holes        │
                                      simplified)      under the part)        │
                                                                              ▼
  vatpilot slice ─► vatpilot-slicer (libslic3r + patches): hollowing, holes, support points corrected,
                │                     supports, .sl1 layers, STL of the part and its supports
                ├─► Blender: four views ─► contact sheet + printer thumbnail
                ├─► UVtools: .sl1 ─► .goo / .ctb, properties, islands and suction cups
                ├─► STL versus layers: what the STL shows but the layers miss
                └─► <output>-report.json
```

## Use

```
vatpilot zones part.stl out/zones.png --keep-clear 0,-3,2,11 --medium-tips 0,14,5,9   # check the zones first
vatpilot slice part.stl out/part.goo --orient clear --keep-clear 0,-3,2,11 --medium-tips 0,14,5,9

vatpilot slice part.stl out/part.goo                      # solid part, one pass, default orientation

vatpilot prepare part.stl out/part.3mf --hollow           # hollowed part: orient and simplify first
vatpilot holes map out/part.3mf out/underside.png         # look at the underside, choose x,y
vatpilot holes drill out/part.3mf out/drilled.3mf --length 9 --at=-4.5,4.9 --at=4.7,5
vatpilot slice out/drilled.3mf out/part.goo               # hollows, drills, supports, slices
```

Zones are spheres `x,y,z,radius` of the object frame (the part centred on its bounding box, the frame of
`holes map`), repeatable:
- `--keep-clear`: faces that must bear no support mark (a face, the eyes). `--orient clear` turns up the direction
  that leaves the least downward area in these zones, then in all; `slice` removes any support point left there,
  unless it holds an island;
- `--few-supports`: thin details that should get as few supports as possible (leaves, a feather). They steer
  `--orient clear` only, after the keep-clear zones: among the directions that keep those clear, it takes the one
  that leaves the least downward area here. No support point is removed from them;
- `--medium-tips`: Ø0.8 mm tips instead of the profile ones, where suction pulls hardest.

`vatpilot zones` draws the part with its zones from six sides (red: keep clear, green: few supports, blue: medium
tips), to check them
before slicing. Other `slice` options: `--orient supports|quality|height|none|up:x,y,z` for a `.stl` (`up:x,y,z`: this
direction of the object frame faces the film); `--hollow` for a part without drain holes. Every command takes `--printer`, `--supports`, `--resin`: a profile name from
`profiles/`, or the path of a `.ini` file.

Next to `out/part.goo`, `slice` writes:
- `part.stl`: the part, its supports and the pad, in the print frame;
- `part-supports.png`: the part in yellow and its supports in blue, from four angles;
- `part-holes.png`, for a drilled project: a section along each drain hole axis, to see it opens into the cavity;
- `part-report.json`: the report below.

## The report

| Key | Content |
|---|---|
| `print` | layers, height, resin (ml), print time, bottom layers, exposures |
| `orientation` | the orientation requested; for `clear`, the up direction chosen and the downward areas (mm²): in the keep-clear zones, in the few-supports zones, in all |
| `slicer.support_points` | points placed by PrusaSlicer, removed from cavities and from keep-clear zones, added under islands, medium tips; points kept in a keep-clear zone because they hold an island |
| `slicer.abandoned_points` | support points PrusaSlicer could not connect: the part starts in mid-air there |
| `slicer.warnings` | PrusaSlicer warnings (drilling failed...) |
| `issues` | UVtools islands, suction cups and overhangs, located in mm (layers, z, centre, size) |
| `resin_traps` | number of resin traps (a few pixels each: noise) |
| `stl_versus_layers` | regions the STL shows but the layers miss: a slicer defect, the print will differ from the pictures |

Frames: `print_frame` is the frame of the STL and of the bed, z = 0 at the bottom of the part; `object_frame` is the
part centred on its bounding box, the frame of `holes map`, `holes drill` and `--medium-tips`.

## Install

- Python 3.12 and [uv](https://docs.astral.sh/uv/): `uv sync`, then `uv run vatpilot ...`.
- `vatpilot-slicer`: `slicer/build.sh` (PrusaSlicer sources, at the tag of `slicer/prusaslicer-version`, and dependencies in `~/.local/src`, about 3 hours
  the first time, a quarter of an hour afterwards; tools listed at the top of the script).
- UVtools: `UVtoolsCmd` in the `PATH`, in `~/.local/opt/uvtools`, or set `VATPILOT_UVTOOLS`.
- Blender, for the pictures: `blender` in the `PATH`, or set `VATPILOT_BLENDER`.

## Profiles

| File | Content | Origin |
|---|---|---|
| `printer/elegoo-mars-4-ultra.ini` | 8520 × 4320 px screen, 153.36 × 77.76 mm, 165 mm high; lift, retract and waits in `printer_notes` (`START_CUSTOM_VALUES`), which UVtools writes in the printer file | UVtools "Elegoo Mars 4 Ultra" profile, moves from a Lychee resin profile |
| `supports/light.ini` | Ø0.5 mm tips entering 0.3 mm, Ø1 mm pillars, 5 mm elevation; 1 mm pad with a 45° bevelled edge and 2 mm margin, for the scraper; hollowing with 3 mm walls; 0.035 mm layers | UVtools "Universal 0.05 - Light Supports", layer height changed; its pad was 0.15 mm thick with a straight edge, hard to remove |
| `resin/elegoo-water-washable-2-yellow.ini` | 2.5 s exposure; 4 bottom layers at 25 s | a Lychee profile of the resin |

## Tests

```
uv run pytest -m "not slow"   # a few seconds
uv run pytest                 # with the whole chain on test pieces: vatpilot-slicer, Blender and UVtools needed
```

## Licence

AGPL-3.0, like PrusaSlicer, to which `vatpilot-slicer` is linked.
