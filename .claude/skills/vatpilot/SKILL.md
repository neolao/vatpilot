---
name: vatpilot
description: Prepares a part for a resin (MSLA) printer with vatpilot — orientation, hollowing, drain holes, supports, slicing to .goo or .ctb — and checks the result from its JSON report and pictures before handing it over. Load it when asked to slice, support, hollow or drill a part for a resin printer, or to read a vatpilot report.
---

# Preparing a resin part with vatpilot

Work in the vatpilot repository (`uv run vatpilot ...`), or wherever `vatpilot` is installed. Write outputs to a
scratch folder, then copy what the user asked for where they want it.

## Zones first: ask the user, show them, then slice

Before any support is generated, ask the user two things, and settle them on a picture:
- **faces to keep clear of supports**: a support leaves a mark where it touches, so faces people look at (a face,
  the eyes) get none. These become `--keep-clear x,y,z,radius` zones;
- **details that should get as few supports as possible**: thin parts that a support would mark or break (leaves
  on a head). These become `--few-supports x,y,z,radius` zones;
- **where to put medium tips** (see "Stronger tips" below): `--medium-tips x,y,z,radius` zones.

Zones are spheres in the object frame (the part centred on its bounding box). Find their place from the geometry
(a sphere fitted to a head, the bumps of the eyes), then draw them:

```
vatpilot zones <part.stl|project.3mf> <out>/zones.png --keep-clear x,y,z,r ... --few-supports x,y,z,r ... \
  --medium-tips x,y,z,r ...
```

Red spheres are kept clear, green ones get as few supports as possible, blue ones get medium tips, from six sides. Send the picture and wait for the user to
confirm before slicing. To follow a curved face, centre the sphere inside the part (on a head: a few mm behind the
face, radius a little larger than the head's) rather than on the surface, so it does not reach the arms or objects
in front of it.

With keep-clear zones, orient with `--orient clear`: the up direction that leaves the least downward area in the
zones, then in all (`orientation` in the report). Pass the same `--keep-clear` zones to `slice`: a support point
PrusaSlicer still puts there is removed, unless it holds an island (`kept_in_keep_clear_zones` in the report).
With few-supports zones, `--orient clear` then takes, among the directions that keep the keep-clear zones clear,
the one that leaves the least downward area in the few-supports zones (`downward_in_few_supports_zones_mm2`). These
zones only steer the orientation: no point is removed there, since a thin detail hanging down needs its tips.
Before slicing, compare the downward area in these zones with the orientation they would get without them, and
tell the user what it costs elsewhere (total downward area, the medium-tip zones now looking down).
`--orient up:x,y,z` sets the up direction by hand.

A hollowed part has its drain holes underneath. If the zone to keep clear looks the same way as the underside (a
face looking down at the feet), turning it up puts the holes towards the film and the cavity becomes a large
suction cup: prefer a solid part, and say so to the user.

## Solid part

```
vatpilot slice <part.stl> <out>/<name>.goo [--orient clear --keep-clear ... --few-supports ...] [--medium-tips ...]
```

## Hollowed part

Less resin and less suction on the film, but the cavity needs drain holes.

1. `vatpilot prepare <part.stl> <out>/<name>.3mf --hollow [--orient clear --keep-clear ...]`
2. `vatpilot holes map <out>/<name>.3mf <out>/underside.png` and look at the picture: the underside of the part seen
   from above, coloured by height. Choose where to drill **with the user**: holes show on the finished part, so
   they go where nobody looks (under the feet of a figurine, under a base). Never add a hole the user did not accept,
   even to remove a suction cup.
3. `vatpilot holes drill <out>/<name>.3mf <out>/<name>-drilled.3mf --length 9 --at=x,y ...` (write `--at=` when x
   is negative). Holes are vertical, Ø3, entering from the lowest surface under each point.
4. `vatpilot slice <out>/<name>-drilled.3mf <out>/<name>.goo`
5. Look at `<name>-holes.png`: each hole must open the wall up to the cavity. A hole that stops under a closed line
   is blind: drill again from the project without holes, with a greater `--length` (under a thick part, 6 mm was
   blind and 9 mm opened). Never conclude from the number of bodies of the mesh.

## Stronger tips where suction pulls hardest

Light tips everywhere, medium tips (`--medium-tips x,y,z,radius`, repeatable, object frame) on the large surfaces
facing the film that peel at every layer: the back of a head, a seat, the bottom of an object held by thin parts.
Draw them with `vatpilot zones` and have the user confirm before slicing.

## Checking the report

`<name>-report.json`, before handing anything over:
- `stl_versus_layers.missing_from_layers` must be empty. Otherwise the printer will not print what the pictures show:
  a slicer defect. Do not deliver; report it with its place, and follow "Finding a defect" in
  `docs/prusaslicer-fixes.md`.
- `slicer.abandoned_points`: each is a part that starts in mid-air. Tell the user where (object frame), and whether
  it matches an island of `issues`.
- `issues` of kind `island`: material that starts in mid-air. Follow it layer by layer
  (`UVtoolsCmd extract <name>.goo <folder> -c Layers --range a:b`): a speck joined to the next layer is harmless, a
  pillar alone over several millimetres is not.
- `issues` of kind `suction_cup`: a cavity closed on the bed side and open on the film side, which pulls at every lift.
  Tiny ones are harmless; a large one deserves a word to the user (medium tips around it, another orientation).
- `slicer.warnings`: drilling failed, mesh repaired.
- `print`: `bottom_layers`, `exposure_s` and `bottom_exposure_s` must match the resin profile.

Then look at `<name>-supports.png`: supports on visible faces? If so, try `--orient quality`.

## Handing over

Give the user: the printer file, the resin (ml) and print time from `print`, the contact sheet, the hole sections,
and every point of the report that needs their eyes. Do not describe defects the report does not show.

## Pitfalls

- **Frame of the holes**: holes and `--medium-tips` are in the object frame (the vertices of the .3mf recentred on
  the centre of their bounding box), not in the print frame. Coordinates read on the sliced STL are in another frame
  and the hole lands beside its target: always read them on `holes map`.
- **Memory**: without simplification, a figurine of 1.5 million triangles, hollowed, runs out of memory. Keep the
  default simplification (10 µm, under the pixel) unless the part is already light.
- **Orientation**: the default criterion (`supports`, the fewest supports) can put supports on a visible face. Do
  not answer with `--orient quality`: on a figurine (2026-12-21) it laid the head down and covered the face with
  supports. Keep the face clear with zones (`--orient clear`) instead.
- **Unexplained island**: compare the STL and the layers at that place before blaming the support placement; the
  report does it every tenth layer (`stl_versus_layers`).
