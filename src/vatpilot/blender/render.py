"""Renders the part (yellow) and its supports (blue) from four angles. Runs inside Blender:

    blender -b --python render.py -- <part.stl> <supports.stl> <prefix>

Writes <prefix>-<view>.png.
"""

import sys

import bpy
from mathutils import Vector

VIEWS = {
    "front": (0, -1, 0.15),
    "side": (1, 0, 0.15),
    "back": (0, 1, 0.15),
    "below": (0.6, -0.6, -0.9),
}

part_stl, supports_stl, prefix = sys.argv[sys.argv.index("--") + 1 :]
bpy.ops.wm.read_factory_settings(use_empty=True)


def load(path, name, colour):
    bpy.ops.wm.stl_import(filepath=path)
    loaded = bpy.context.selected_objects[0]
    material = bpy.data.materials.new(name)
    material.diffuse_color = colour
    loaded.data.materials.append(material)
    return loaded


objects = [
    load(part_stl, "part", (0.95, 0.78, 0.1, 1)),
    load(supports_stl, "supports", (0.25, 0.45, 0.85, 1)),
]
corners = [item.matrix_world @ Vector(corner) for item in objects for corner in item.bound_box]
lowest = Vector([min(corner[i] for corner in corners) for i in range(3)])
highest = Vector([max(corner[i] for corner in corners) for i in range(3)])
centre = (lowest + highest) / 2
size = (highest - lowest).length

scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
shading = scene.display.shading
shading.light = "STUDIO"
shading.color_type = "MATERIAL"
shading.show_cavity = True
scene.render.resolution_x = 900
scene.render.resolution_y = 900
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
scene.collection.objects.link(camera)
scene.camera = camera
camera.data.type = "ORTHO"
camera.data.ortho_scale = size * 0.95
for name, direction in VIEWS.items():
    camera.location = centre + Vector(direction).normalized() * size * 2
    camera.rotation_euler = (centre - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = f"{prefix}-{name}.png"
    bpy.ops.render.render(write_still=True)
