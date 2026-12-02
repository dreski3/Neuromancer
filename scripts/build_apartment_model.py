"""Build the editable Blender apartment and its browser-ready GLB."""

from pathlib import Path
import random

import bpy
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
bpy.context.preferences.filepaths.save_version = 0


def collection(name):
    result = bpy.data.collections.new(name)
    scene.collection.children.link(result)
    return result


def linear(channel):
    channel /= 255
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def material(name, hex_color, roughness=0.65, metal=0):
    color = tuple(linear(int(hex_color[index:index + 2], 16)) for index in (0, 2, 4))
    result = bpy.data.materials.new(name)
    result.diffuse_color = (*color, 1)
    result.use_nodes = True
    shader = result.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metal
    return result


def location(point):
    x, height, z = point
    return x, -z, height


def place(obj, name, surface, group, bevel=0):
    obj.name = name
    for previous in list(obj.users_collection):
        previous.objects.unlink(obj)
    group.objects.link(obj)
    obj.data.materials.append(surface)
    if bevel:
        rounding = obj.modifiers.new("Soft edges", "BEVEL")
        rounding.width = bevel
        rounding.segments = 3
        obj.modifiers.new("Weighted normals", "WEIGHTED_NORMAL")
    return obj


def box(name, point, size, surface, group, bevel=0.02):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location(point))
    obj = bpy.context.object
    obj.dimensions = (size[0], size[2], size[1])
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return place(obj, name, surface, group, bevel)


def cylinder(name, point, radius, depth, surface, group, bevel=0.02):
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=radius, depth=depth, location=location(point))
    obj = bpy.context.object
    for polygon in obj.data.polygons:
        polygon.use_smooth = len(polygon.vertices) == 4
    return place(obj, name, surface, group, bevel)


def leaf(point, size, tilt, surface):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, location=location(point))
    obj = bpy.context.object
    obj.scale = (size[0], size[2], size[1])
    obj.rotation_euler.y = tilt
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    place(obj, "Fig leaf", surface, living)


def marker(name, point):
    obj = bpy.data.objects.new(f"anchor_{name}", None)
    devices.objects.link(obj)
    obj.location = location(point)
    obj.empty_display_size = 0.12


shell = collection("01 · Apartment shell")
living = collection("02 · Living room")
entry = collection("03 · Entry")
context = collection("04 · Kitchen and bedroom context")
devices = collection("05 · Lab devices")
presentation = collection("06 · Blender preview")

plaster = material("Warm plaster", "E6DECE")
trim = material("Painted oak trim", "F2ECE0")
slab = material("Cutaway foundation", "685F55")
wood = material("Oiled walnut", "835C40", 0.48)
light_wood = material("Light oak", "BE986F", 0.55)
flooring = [material(f"Oak plank {i + 1}", value) for i, value in enumerate(
    ("CDB089", "D4B58E", "C4A682", "DABB96", "CCAE88"))]
rug = material("Oat wool", "D9CBB5", 0.93)
rug_edge = material("Rug edging", "B09B82", 0.87)
linen = material("Moss linen", "70816D", 0.87)
linen_dark = material("Moss upholstery", "52614F", 0.89)
ivory = material("Natural cotton", "E8E2CF", 0.92)
clay = material("Burnt orange cotton", "C07954", 0.86)
stone = material("Terrazzo", "D5D0C2", 0.55)
black = material("Charcoal hardware", "303938", 0.41)
felt = material("Device aluminum", "697875", 0.42, 0.45)
screen = material("Screen glass", "223C42", 0.22, 0.18)
metal = material("Brushed brass", "B8975F", 0.36, 0.62)
glass = material("Window reflection", "B7D1D1", 0.28)
plant = [material("Fig leaf dark", "4A6750"), material("Fig leaf light", "667E58")]
status_light = material("Pi activity light", "61C69C", 0.32)

# The floor plan uses the same 9.2 m by 7.2 m footprint as the walkthrough.
box("Foundation", (4.6, -0.17, 3.6), (9.4, 0.3, 7.4), slab, shell, 0.08)
box("Floor underlay", (4.6, -0.022, 3.6), (9.2, 0.05, 7.2), light_wood, shell)
rng = random.Random(12)
for row in range(24):
    start = -(row % 3) * 0.68
    while start < 9.2:
        left, right = max(0, start), min(9.2, start + 2.3)
        if right > left:
            box("Oak plank", ((left + right) / 2, 0.008, (row + 0.5) * 0.3),
                (right - left - 0.009, 0.024, 0.291), rng.choice(flooring), shell, 0.004)
        start += 2.3

for name, point, size in (
    ("Living back wall", (4.6, 0.52, 0), (9.2, 1.04, 0.13)),
    ("Living side wall", (0, 0.5, 2.28), (0.13, 1, 4.55)),
    ("Exterior cut line", (9.2, 0.20, 3.6), (0.13, 0.4, 7.2)),
    ("Bedroom wall", (1.1, 0.51, 4.55), (2.2, 1.02, 0.12)),
    ("Bedroom partition", (4.7, 0.51, 4.55), (3, 1.02, 0.12)),
    ("Entry partition", (6.2, 0.39, 5.86), (0.12, 0.78, 2.68)),
):
    box(name, point, size, plaster, shell)
    top = (point[0], point[1] + size[1] / 2, point[2])
    box(f"{name} cap", top, (size[0] + 0.03, 0.055, size[2] + 0.03), trim, shell)

# Living room. Furniture sits below the device overlays.
box("Window frame", (1.65, 1.30, 0.04), (2.55, 1.13, 0.16), trim, living, 0.045)
box("Window inset", (1.65, 1.30, 0.135), (2.31, 0.91, 0.035), glass, living, 0.025)
box("Window mullion", (1.65, 1.30, 0.157), (0.074, 0.96, 0.045), trim, living)
box("Window sill", (1.65, 0.78, 0.21), (2.60, 0.055, 0.30), trim, living)
box("Rug binding", (3.4, 0.033, 2.70), (3.65, 0.033, 2.55), rug_edge, living, 0.08)
box("Wool rug", (3.4, 0.052, 2.70), (3.54, 0.035, 2.45), rug, living, 0.08)
for x in (1.77, 1.87, 4.93, 5.03):
    box("Woven rug stripe", (x, 0.073, 2.7), (0.035, 0.008, 2.34), rug_edge, living, 0.004)

box("Sofa plinth", (3.3, 0.26, 3.83), (2.65, 0.40, 0.95), linen_dark, living, 0.12)
box("Upholstered back", (3.3, 0.67, 4.18), (2.61, 0.66, 0.25), linen_dark, living, 0.12)
for x in (2.10, 4.50):
    box("Rounded sofa arm", (x, 0.55, 3.83), (0.29, 0.45, 0.94), linen_dark, living, 0.13)
for x in (2.59, 3.30, 4.01):
    box("Seat cushion", (x, 0.48, 3.68), (0.69, 0.20, 0.74), linen, living, 0.095)
    box("Back cushion", (x, 0.72, 4.02), (0.69, 0.53, 0.23), linen, living, 0.095)
for x, surface, tilt in ((2.42, ivory, -0.24), (4.15, clay, 0.23)):
    cushion = box("Throw cushion", (x, 0.67, 3.81), (0.39, 0.40, 0.17), surface, living, 0.08)
    cushion.rotation_euler.y = tilt

cylinder("Coffee table", (3.25, 0.45, 2.41), 0.58, 0.10, wood, living, 0.045)
cylinder("Coffee table pedestal", (3.25, 0.23, 2.41), 0.22, 0.38, wood, living)
cylinder("Stone bowl", (3.44, 0.53, 2.27), 0.13, 0.055, stone, living)
box("Book", (3.03, 0.522, 2.50), (0.21, 0.034, 0.28), clay, living)
box("Media console", (5.16, 0.38, 0.48), (2.43, 0.50, 0.46), wood, living, 0.065)
for x in (4.35, 5.14, 5.93):
    box("Console drawer", (x, 0.39, 0.730), (0.75, 0.34, 0.05), light_wood, living, 0.026)
    box("Drawer pull", (x, 0.42, 0.766), (0.14, 0.014, 0.026), metal, living, 0.006)
box("TV frame", (5.25, 1.39, 0.29), (1.42, 0.79, 0.085), black, living, 0.035)
box("TV glass", (5.25, 1.39, 0.341), (1.34, 0.72, 0.026), screen, living, 0.02)
box("TV foot", (5.25, 0.69, 0.43), (0.53, 0.07, 0.24), black, living)
box("TV stand", (5.25, 0.90, 0.36), (0.12, 0.39, 0.075), black, living)
cylinder("Floor lamp base", (0.67, 0.07, 2.45), 0.20, 0.08, metal, living)
cylinder("Floor lamp stem", (0.67, 0.88, 2.45), 0.025, 1.58, metal, living, 0.008)
cylinder("Linen lamp shade", (0.67, 1.68, 2.45), 0.26, 0.34, ivory, living, 0.04)
cylinder("Fig pot", (1.16, 0.18, 0.69), 0.22, 0.33, clay, living)
cylinder("Fig stem", (1.16, 0.57, 0.69), 0.022, 0.53, wood, living, 0.006)
for i, (dx, height, dz) in enumerate((
    (0.0, 0.93, 0.0), (-0.12, 0.80, 0.06), (0.17, 0.85, 0.05),
    (0.08, 0.65, -0.12), (-0.17, 0.67, -0.04), (0.14, 0.73, 0.14),
)):
    leaf((1.16 + dx, height, 0.69 + dz), (0.18, 0.09, 0.13), dx * 3, plant[i % 2])

# Entry and lightweight context for the adjacent rooms.
for x in (6.98, 8.08):
    box("Door jamb", (x, 1.10, 6.99), (0.10, 2.2, 0.17), trim, entry, 0.023)
box("Door header", (7.53, 2.15, 6.99), (1.2, 0.12, 0.17), trim, entry, 0.023)
box("Walnut door", (7.53, 1.04, 6.99), (1.01, 2.06, 0.11), wood, entry, 0.035)
for height in (0.48, 1.52):
    for z in (6.93, 7.05):
        box("Raised door panel", (7.53, height, z), (0.70, 0.74, 0.024), light_wood, entry)
box("Entry runner", (7.73, 0.055, 5.83), (0.92, 0.05, 1.72), rug_edge, entry, 0.075)
box("Entry console", (8.69, 0.43, 5.43), (0.81, 0.79, 0.45), wood, entry, 0.06)
box("Entry console top", (8.69, 0.865, 5.43), (0.91, 0.085, 0.51), stone, entry, 0.05)
cylinder("Key tray", (8.94, 0.93, 5.43), 0.12, 0.05, metal, entry)

box("Kitchen cabinet", (8.66, 0.46, 1.80), (0.85, 0.87, 2.15), linen_dark, context, 0.04)
box("Stone counter", (8.66, 0.937, 1.80), (0.96, 0.12, 2.23), stone, context, 0.05)
box("Kitchen sink", (8.66, 1.007, 1.27), (0.45, 0.032, 0.49), felt, context, 0.06)
box("Bedroom platform", (2.29, 0.27, 6.08), (1.60, 0.48, 1.75), wood, context, 0.08)
box("Mattress", (2.29, 0.55, 6.08), (1.55, 0.23, 1.70), ivory, context, 0.11)
box("Bedspread", (2.29, 0.66, 6.30), (1.58, 0.13, 1.19), linen, context, 0.065)
for x in (1.92, 2.65):
    box("Pillow", (x, 0.69, 5.48), (0.57, 0.17, 0.33), ivory, context, 0.08)

# Named anchors link separate device meshes to the browser’s lab roles.
box("Media box", (4.47, 0.693, 0.53), (0.34, 0.11, 0.25), black, devices, 0.044)
box("Media indicator", (4.47, 0.695, 0.659), (0.035, 0.015, 0.012), status_light, devices, 0.006)
marker("streamer", (4.47, 0.77, 0.53))
box("Controller phone", (3.02, 0.518, 2.18), (0.119, 0.036, 0.205), black, devices, 0.023)
box("Phone display", (3.02, 0.539, 2.18), (0.10, 0.012, 0.178), glass, devices, 0.014)
marker("phone", (3.02, 0.57, 2.18))
box("Pi case", (8.55, 0.977, 5.45), (0.35, 0.13, 0.26), felt, devices, 0.039)
for x in (8.46, 8.53, 8.60):
    box("Pi cooling slot", (x, 1.045, 5.45), (0.018, 0.008, 0.13), black, devices, 0.004)
for x in (8.48, 8.56):
    box("Pi network port", (x, 0.98, 5.582), (0.055, 0.048, 0.013), black, devices, 0.004)
box("Pi activity indicator", (8.63, 1.05, 5.54), (0.03, 0.012, 0.035), status_light, devices, 0.004)
marker("gateway", (8.55, 1.11, 5.45))
box("Smart lock keypad", (7.11, 1.10, 7.071), (0.115, 0.22, 0.083), black, devices, 0.028)
box("Lock handle", (7.21, 1.02, 7.116), (0.25, 0.04, 0.06), metal, devices, 0.015)
marker("lock", (7.12, 1.23, 7.14))
box("Streaming endpoint", (8.65, 1.10, 2.51), (0.27, 0.20, 0.28), screen, devices, 0.051)
box("Streaming endpoint indicator", (8.65, 1.15, 2.657), (0.065, 0.015, 0.013), status_light, devices, 0.004)
marker("labService", (8.65, 1.25, 2.51))

# An orthographic preview camera and area lights for opening the Blender file.
def preview_object(name, data, point, target):
    obj = bpy.data.objects.new(name, data)
    presentation.objects.link(obj)
    obj.location = location(point)
    direction = Vector(location(target)) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    return obj


camera = bpy.data.cameras.new("Cutaway")
camera.type = "ORTHO"
camera.ortho_scale = 13.7
scene.camera = preview_object("Cutaway camera", camera, (13, 12, 14), (4.6, 0, 3.6))
for name, point, energy, size in (
    ("Window light", (0.0, 8, 0.5), 1700, 7),
    ("Fill light", (11, 6, 8), 800, 8),
):
    light = bpy.data.lights.new(name, "AREA")
    light.energy, light.size = energy, size
    preview_object(name, light, point, (4.6, 0, 3.6))
scene.render.resolution_x, scene.render.resolution_y = 1400, 1100
scene.render.resolution_percentage = 100
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type == "VIEW_3D":
            area.spaces.active.region_3d.view_perspective = "CAMERA"
            area.spaces.active.shading.color_type = "MATERIAL"

bpy.ops.wm.save_as_mainfile(filepath=str(ASSETS / "apartment.blend"))
bpy.ops.export_scene.gltf(
    filepath=str(ASSETS / "apartment.glb"),
    export_format="GLB",
    export_apply=True,
    export_cameras=False,
    export_lights=False,
)
