"""Blender (4.2 LTS) script: binary FBX -> GLB for the LAM web renderer, with a report of what was imported.

Same export settings as LAM's tools/convertFBX2GLB.py (skins on; texcoords, normals, colours off), but works on
Blender 4.2 where `export_colors` was renamed.
Usage: blender --background --python blender_fbx2glb.py -- in.fbx out.glb
"""
import json
import sys

import bpy

inp, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=inp)

report = {"meshes": [], "armatures": []}
for ob in bpy.context.scene.objects:
    if ob.type == "MESH":
        keys = ob.data.shape_keys.key_blocks if ob.data.shape_keys else []
        report["meshes"].append({"name": ob.name, "verts": len(ob.data.vertices), "faces": len(ob.data.polygons),
                                 "shape_keys": len(keys), "first_keys": [k.name for k in list(keys)[:6]],
                                 "vertex_groups": len(ob.vertex_groups)})
    elif ob.type == "ARMATURE":
        report["armatures"].append({"name": ob.name, "bones": len(ob.data.bones)})
print("IMPORT_REPORT " + json.dumps(report))

kw = dict(filepath=out, export_format="GLB", export_skins=True, export_texcoords=False, export_normals=False)
props = bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
if "export_vertex_color" in props:
    kw["export_vertex_color"] = "NONE"
elif "export_colors" in props:
    kw["export_colors"] = False
bpy.ops.export_scene.gltf(**kw)
print("EXPORTED " + out)
