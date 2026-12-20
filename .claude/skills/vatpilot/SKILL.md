---
name: vatpilot
description: Prepares a part for a resin (MSLA) printer with vatpilot — orientation, hollowing, drain holes, supports, slicing to .goo or .ctb — and checks the result from its JSON report and pictures before handing it over. Load it when asked to slice, support, hollow or drill a part for a resin printer, or to read a vatpilot report.
---

# Preparing a resin part with vatpilot

Work in the vatpilot repository (`uv run vatpilot ...`), or wherever `vatpilot` is installed. Write outputs to a
scratch folder, then copy what the user asked for where they want it.

## Solid part

```
vatpilot slice <part.stl> <out>/<name>.goo
```

## Hollowed part

Less resin and less suction on the film, but the cavity needs drain holes.

1. `vatpilot prepare <part.stl> <out>/<name>.3mf --hollow`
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
facing the film that peel at every layer: the back of a head, a seat. Show the zones on a picture to the user before
slicing.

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
- **Orientation**: the default criterion (`supports`, the fewest supports) can put supports on a visible face. If the
  user objects, try `--orient quality`.
- **Unexplained island**: compare the STL and the layers at that place before blaming the support placement; the
  report does it every tenth layer (`stl_versus_layers`).
