# CLAUDE.md — vatpilot

Resin (MSLA) print preparation driven by an AI agent. Everything in this repository is written in English: code,
comments, messages, documentation, commits.

## Layout

```
slicer/                C++ vatpilot-slicer, linked to libslic3r (PrusaSlicer 2.9.8)
  main.cpp             orientation, simplification, support point corrections, STL export, JSON report
  build.sh             fetches PrusaSlicer, applies patches/, builds and installs ~/.local/bin/vatpilot-slicer
  patches/             patches to libslic3r, each explained in docs/prusaslicer-fixes.md
src/vatpilot/
  cli.py               vatpilot prepare | holes map | holes drill | slice
  slicing.py           the slicing chain and the JSON report
  consistency.py       STL versus layers: what the layers miss
  uvtools.py           UVtools properties and issues, pixels to mm
  holes.py             drain holes in a .3mf, map, sections along their axes
  pictures.py          Blender views, contact sheet, printer thumbnail
  blender/render.py    runs inside Blender
  tools.py             external programs and bundled profiles
profiles/              printer, supports and resin profiles (PrusaSlicer .ini)
.claude/skills/vatpilot/  how an agent drives vatpilot (skill)
docs/prusaslicer-fixes.md   every PrusaSlicer defect found, its cause, its fix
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
- After changing `slicer/`, rebuild with `slicer/build.sh`.
