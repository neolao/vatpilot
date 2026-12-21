# CLAUDE.md — vatpilot

Resin (MSLA) print preparation driven by an AI agent. Everything in this repository is written in English: code,
comments, messages, documentation, commits.

## Layout

```
slicer/                C++ vatpilot-slicer, linked to libslic3r (PrusaSlicer)
  main.cpp             orientation, simplification, support point corrections, STL export, JSON report
  build.sh             fetches PrusaSlicer, applies patches/, builds and installs ~/.local/bin/vatpilot-slicer
  patches/             patches to libslic3r, each explained in docs/prusaslicer-fixes.md
  prusaslicer-version  the PrusaSlicer tag vatpilot is built on
  check-upstream.sh    checks the patches against a PrusaSlicer tag, without building
src/vatpilot/
  cli.py               vatpilot zones | prepare | holes map | holes drill | slice
  slicing.py           the slicing chain and the JSON report
  consistency.py       STL versus layers: what the layers miss
  uvtools.py           UVtools properties and issues, pixels to mm
  holes.py             drain holes in a .3mf, map, sections along their axes
  orientation.py       --orient clear: the up direction that keeps the keep-clear zones free of supports, then the
                       few-supports zones as free as it can
  pictures.py          Blender views, contact sheets (supports, zones), printer thumbnail
  blender/render.py    runs inside Blender: the part and its supports
  blender/zones.py     runs inside Blender: the part and its zones (vatpilot zones)
  tools.py             external programs and bundled profiles
profiles/              printer, supports and resin profiles (PrusaSlicer .ini)
.claude/skills/vatpilot/  how an agent drives vatpilot (skill)
docs/prusaslicer-fixes.md   every PrusaSlicer defect found, its cause, its fix, how to move to a new version
.github/workflows/     prusaslicer-upstream: weekly patch check, issue for a new PrusaSlicer version
tests/                 pytest; `slow` marks the tests that run the whole chain
```

## Rules

- A PrusaSlicer defect found while slicing goes into `docs/prusaslicer-fixes.md` (symptom, cause in the sources,
  fix, check), with its patch in `slicer/patches/` or its workaround in `main.cpp`.
- Everything an agent needs to judge a slice goes into the JSON report, with its place in mm and its frame; the
  console only summarises it.
- A check that claims a defect is fixed must say how it was verified. A test piece that cannot reproduce a defect
  every time is not presented as its regression test.
- Tests: `uv run pytest -m "not slow"` while working, `uv run pytest` before a commit that touches the chain.
  Lint: `uv run ruff check . && uv run ruff format --check .`
- After changing `slicer/`, rebuild with `slicer/build.sh`. A patch is made with `git diff` in the PrusaSlicer
  sources, never written by hand, and `slicer/check-upstream.sh $(cat slicer/prusaslicer-version)` must pass.
- An issue "PrusaSlicer <tag> is out" is handled with "Moving to another PrusaSlicer version" in
  `docs/prusaslicer-fixes.md`.
