# Built as a PrusaSlicer sandbox program: build.sh links this folder into the PrusaSlicer sources.
add_executable(vatpilot-slicer main.cpp)
target_link_libraries(vatpilot-slicer libslic3r)
