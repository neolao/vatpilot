"""Renders the part (yellow) with its zones (translucent spheres) in the object frame, from six sides. Runs inside
Blender:

    blender -b --python zones.py -- <prefix> <part.stl> [<zones.stl> <r,g,b> ...]

Writes <prefix>-<view>.png.
"""

import sys

import bpy
from mathutils import Vector

VIEWS = {
    "front": (0, -1, 0.1),
    "right": (1, 0, 0.1),
    "back": (0, 1, 0.1),
    "left": (-1, 0, 0.1),
    "top": (0.05, -0.1, 1),
    "below": (0.05, -0.1, -1),
}

arguments = sys.argv[sys.argv.index("--") + 1 :]
prefix, part_stl, zone_arguments = arguments[0], arguments[1], arguments[2:]
bpy.ops.wm.read_factory_settings(use_empty=True)


def load(path, colour):
    bpy.ops.wm.stl_import(filepath=path)
    loaded = bpy.context.selected_objects[0]
    material = bpy.data.materials.new("material")
    material.diffuse_color = colour
    loaded.data.materials.append(material)
    return loaded


part = load(part_stl, (0.95, 0.78, 0.1, 1))
for path, colour in zip(zone_arguments[::2], zone_arguments[1::2], strict=True):
    load(path, (*[float(value) for value in colour.split(",")], 0.45))

corners = [part.matrix_world @ Vector(corner) for corner in part.bound_box]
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
scene.render.resolution_x = 700
scene.render.resolution_y = 700
camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
scene.collection.objects.link(camera)
scene.camera = camera
camera.data.type = "ORTHO"
camera.data.ortho_scale = size * 0.9
for name, direction in VIEWS.items():
    camera.location = centre + Vector(direction).normalized() * size * 2
    camera.rotation_euler = (centre - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = f"{prefix}-{name}.png"
    bpy.ops.render.render(write_still=True)
