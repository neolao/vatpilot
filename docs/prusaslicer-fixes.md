# What vatpilot fixes in PrusaSlicer

`vatpilot-slicer` is linked to libslic3r from PrusaSlicer 2.9.8 (sources in `~/.local/src/PrusaSlicer`, built by
`slicer/build.sh`). This file lists every PrusaSlicer defect found while preparing real parts: the symptom, the
cause in the sources, the fix and how to check it still holds. A new defect is added here.

There are two kinds of fixes:
- a **patch** changes the libslic3r sources (`slicer/patches/*.patch`, applied by `build.sh`);
- a **workaround** lives in `slicer/main.cpp`, without touching libslic3r.

| Defect | Effect on the print | Fix |
|---|---|---|
| Anchors missing from the layers | a support starts in mid-air | patch `anchors.patch` |
| Support point dropped silently | part of the piece starts in mid-air | workaround: reported |
| Points placed inside the cavity of a hollowed part | a pillar hangs in the cavity | workaround: points removed |
| Islands of the part left without a support point | part of the piece starts in mid-air | workaround: point added |
| Resin overrides enabled by default | 10 bottom layers instead of 4 | workaround: overrides disabled |
| Features only the GUI offers | (nothing breaks, features are missing) | redone in `main.cpp` |

## Anchors missing from the layers (patch)

**Symptom.** UVtools reports a round island of Ø1 mm above a part of the piece, while the STL and the contact sheet
show a complete support there. Seen on 2026-12-20 on a figurine: two islands at 47 mm on its hollowed version, one
at 17 mm on both versions; the one at 17 mm was on a real print.

**Cause.** When a support cannot go down to the pad, PrusaSlicer lands it on the part. The foot of the support is
then an **anchor**, a reversed tip. `SupportTreeBuilder::add_anchor` (`src/libslic3r/SLA/SupportTreeBuilder.hpp`,
around line 175) numbers it `m_junctions.size() - 1`, a line copied from `add_junction`. Anchors are created by
`DefaultSupportTree::routing_to_model`, which runs before the pillars are interconnected: if no junction exists yet at
that point (no head was bridged to a neighbouring pillar by `routing_to_ground`), the number is −1. The supports
are not sliced from their mesh: `slice_support_tree_at_height` (`SLA/SupportTreeSlicer.cpp`) recomputes every shape
and skips any head whose `is_valid()` is false, that is with a negative number. The mesh export
(`SupportTreeBuilder::merged_mesh`) does not make this test. So the STL shows the anchor and the layers miss it.

**Fix.** `slicer/patches/anchors.patch` numbers the anchor after the number of anchors (`m_anchors.size() - 1`).
`build.sh` applies it once: it skips it when `git apply --reverse --check` shows it is already in place.

**Check.** After the patch, UVtools no longer finds these islands on the figurine. The defect depends on the order in
which the parallel routing runs (an anchor is invalid only if no junction exists yet), so no test piece reproduces
it every time. Every slice is therefore checked for it: `stl_versus_layers` in the report compares sections of the
STL with the layers and lists every region the layers miss (`src/vatpilot/consistency.py`). The check was validated
on 2026-12-20 with a build that drops every anchor: on `tests/fixtures/mushroom.stl` printed on the pad, it listed 58
missing regions where UVtools found 6 islands; with the patch, none of either. `tests/test_slicing.py` slices this
piece and requires no missing region.

## Support point dropped silently (workaround)

**Symptom.** Part of the piece starts in mid-air (a UVtools island) where PrusaSlicer had placed a support point.

**Cause.** For a point that cannot see the bed, `DefaultSupportTree::routing_to_model` (`SLA/DefaultSupportTree.cpp`)
tries a neighbouring pillar, then the bed, then the part. When all three fail, it invalidates the head and only
writes it to the Boost log, which neither the command line nor the GUI shows.

**Fix.** After the supports are built, every point farther than 0.5 mm from the support mesh is listed in the report
(`slicer.abandoned_points`, in the object and print frames). It cannot be repaired: under the handle of a figurine,
tips of 1 or 2 mm changed nothing.

## Points placed inside the cavity of a hollowed part (workaround)

**Symptom.** Pillars hang inside the cavity and touch nothing below: a pillar alone over 16 mm in the head of a
figurine.

**Cause.** The point placement sees the ceiling of the cavity as an overhang to support.

**Fix.** `correct_points` removes every point farther than 1 mm (`CAVITY_DEPTH`) from the outer surface of the part
before hollowing (`raw_mesh`).

## Islands of the part left without a support point (workaround)

**Symptom.** A low point of the part starts in mid-air.

**Cause.** The automatic point placement does not guarantee a point under every island of the part.

**Fix.** `correct_points` slices the part into layers. A region that does not touch the layer below is an island. If
no point lies within 1 mm (`ISLAND_REACH`), in plan and in height, an `island` point is added at the closest point of
the surface.

## Resin overrides enabled by default (workaround)

**Symptom.** The sliced file has 10 bottom layers instead of the 4 of the profile.

**Cause.** The `material_ow_*` settings of the resin profile override those of the print profile. The defaults of
`SLAFullPrintConfig` enable them, while the GUI leaves them empty until a profile writes them.

**Fix.** `load_profiles` sets to `nil` every override no profile writes.

## Features only the GUI offers (redone in `main.cpp`)

The PrusaSlicer command line does not do the following; `vatpilot-slicer` redoes it with the same libslic3r functions:
- **mesh simplification** (the "Simplify" tool): `its_quadric_edge_collapse`, within 10 µm;
- **automatic orientation** (the "Optimize orientation" button, `RotoptimizeJob`): `sla::find_least_supports_rotation`
  and its two variants, then the turn around Z that reduces the footprint;
- **export of the part with its supports** as STL (`Plater::export_stl_obj`);
- **tip size per point**: a profile has a single tip diameter, but `SupportPoint::head_front_radius` can be set point
  by point. Hence `--medium-tips`.

## Finding a defect

The way the anchors defect was found:
1. The report lists an island nothing explains.
2. **Compare the STL and the layers at the same place.** Extract the layers around the island
   (`UVtoolsCmd extract <part>.goo <folder> -c Layers --range a:b`), cut the STL at the same height and overlay
   both. The report gives the island in the print frame, the frame of the STL. A shape present in the STL but missing
   from the layers points at the slicing, not at the support placement.
3. Isolate the shape in the STL (`trimesh`: `split`, then the bounding boxes) and recognise the support element:
   head, pillar, junction or anchor.
4. Read in the sources how this element is sliced (`SLA/SupportTreeSlicer.cpp`) and exported
   (`SLA/SupportTreeBuilder.cpp`). Look for what differs between the two.
5. Fix, rebuild (below), slice again, and check with UVtools that the island is gone without creating another one.
   Comparing the layers of two builds pixel by pixel isolates the effect of a patch.

Rebuild after changing the sources, then keep the change as a patch:

```
slicer/build.sh
git -C ~/.local/src/PrusaSlicer diff <file> > slicer/patches/<name>.patch
```

## Moving to another PrusaSlicer version

The version vatpilot is built on is in `slicer/prusaslicer-version`. Every Monday, the GitHub workflow
`prusaslicer-upstream` checks that the patches apply to it, and opens an issue "PrusaSlicer <tag> is out" when a newer
stable version exists. The issue says, for each patch, whether it still applies, is already in PrusaSlicer (fixed
upstream) or no longer applies. The same check runs locally without building anything:
`slicer/check-upstream.sh <tag>`.

To move to the new version, on this machine:
1. read the patches that no longer apply against the new code, and fix them or the workarounds of `main.cpp`; remove
   the patches fixed upstream, and their section here;
2. write the new tag in `slicer/prusaslicer-version`;
3. move the old sources aside (`mv ~/.local/src/PrusaSlicer ~/.local/src/PrusaSlicer-old`), then run
   `slicer/build.sh`: a fresh clone, about 3 hours with the dependencies;
4. run the whole test suite, slow tests included (`uv run pytest`), and slice a real part to compare its report with
   the previous one;
5. commit, and close the issue.

None of these defects has been reported to Prusa Research by this project; whether others did was not checked.
