#!/usr/bin/env bash
# Builds vatpilot-slicer against the PrusaSlicer sources and installs it in ~/.local/bin.
# PrusaSlicer version: PRUSASLICER_VERSION (a git tag), by default the one in slicer/prusaslicer-version.
# Sources, dependencies and build in ~/.local/src/PrusaSlicer.
# Tools: cmake 3.x (CMake 4 refuses to configure Boost), ninja, a C++17 compiler, m4, autoconf, automake, libtool,
# texinfo, pkg-config, libpng, dbus and the OpenGL headers. Without administrator rights, put them in a
# micromamba environment and pass its prefix in TOOLS_PREFIX (default: ~/.local/opt/micromamba/racine/envs/outils).
set -euo pipefail

here=$(dirname "$(realpath "$0")")
version=${PRUSASLICER_VERSION:-$(cat "$here/prusaslicer-version")}
sources="$HOME/.local/src/PrusaSlicer"
tools=${TOOLS_PREFIX:-$HOME/.local/opt/micromamba/racine/envs/outils}
if [ -d "$tools/bin" ]; then export PATH="$tools/bin:$PATH"; fi
# Compiling libslic3r (CGAL, OpenVDB) takes up to 3 GB per job: beyond that, the system runs out of memory.
memory_gb=$(awk '/MemTotal/ {print int($2 / 1048576)}' /proc/meminfo)
jobs=$(( memory_gb / 3 ))
if [ "$jobs" -lt 1 ]; then jobs=1; fi
if [ "$jobs" -gt "$(nproc)" ]; then jobs=$(nproc); fi

if [ ! -d "$sources" ]; then
  git clone --depth 1 --branch "$version" https://github.com/prusa3d/PrusaSlicer.git "$sources"
fi
current=$(git -C "$sources" describe --tags --exact-match 2>/dev/null || echo unknown)
if [ "$current" != "$version" ]; then
  echo "build.sh: $sources is at $current, not $version: remove it or set PRUSASLICER_VERSION" >&2
  exit 1
fi

# Only the dependencies of libslic3r: no GUI (wxWidgets; GLEW is still required by the configuration), no STEP
# (OCCT), no network.
if [ ! -f "$sources/deps/build/built" ]; then
  cmake -S "$sources/deps" -B "$sources/deps/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DDEP_DEBUG=OFF \
    -DPrusaSlicer_deps_PACKAGE_EXCLUDES="wxWidgets|OCCT|CURL|OpenSSL|OpenCSG|Catch2"
  cmake --build "$sources/deps/build" -j "$jobs"
  touch "$sources/deps/build/built"
fi

# Patches to libslic3r (docs/prusaslicer-fixes.md), each applied once.
for patch in "$here"/patches/*.patch; do
  if ! git -C "$sources" apply --reverse --check "$patch" 2>/dev/null; then
    git -C "$sources" apply "$patch"
  fi
done

# The program enters the PrusaSlicer sources as a sandbox.
ln -sfn "$here" "$sources/sandboxes/vatpilot-slicer"
grep -q 'add_subdirectory(vatpilot-slicer)' "$sources/sandboxes/CMakeLists.txt" \
  || echo 'add_subdirectory(vatpilot-slicer)' >> "$sources/sandboxes/CMakeLists.txt"

cmake -S "$sources" -B "$sources/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DSLIC3R_GUI=OFF -DSLIC3R_STATIC=ON -DSLIC3R_ENABLE_FORMAT_STEP=OFF -DSLIC3R_BUILD_SANDBOXES=ON \
  -DSLIC3R_BUILD_TESTS=OFF -DSLIC3R_PCH=OFF \
  -DCMAKE_PREFIX_PATH="$sources/deps/build/destdir/usr/local;$tools"
cmake --build "$sources/build" --target vatpilot-slicer -j "$jobs"
install -D -m 755 "$sources/build/sandboxes/vatpilot-slicer/vatpilot-slicer" "$HOME/.local/bin/vatpilot-slicer"
echo "Installed: $HOME/.local/bin/vatpilot-slicer"
