"""SpatialBlend v2 — Automated End-to-End Blender 5.3 Workflow Test Suite.

Run via:
    blender --background --factory-startup --python tests/test_blender_workflows.py

Exercises all 11 Blender workflows directly through `BlenderMeshEngine` without
mocking `bpy`, asserting real Blender 5.3 scene state, binary SBMS/SBTP/SBTX
packet output, Undo mode/modifier persistence, and Pose Mode depsgraph vertex
deformation. Exits with code 1 on any failure.
"""

from __future__ import annotations

import math
import os
import struct
import sys
import tempfile
import traceback

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLENDER_HOST_DIR = os.path.join(REPO_ROOT, "blender_host")
if BLENDER_HOST_DIR not in sys.path:
    sys.path.insert(0, BLENDER_HOST_DIR)

import bpy  # type: ignore
from mathutils import Euler, Quaternion, Vector  # type: ignore

from mesh_ops import (
    BlenderMeshEngine,
    SBMS_MAGIC,
    SBTP_MAGIC,
    unpack_sbms_packet,
)
from uv_paint_ops import SBTX_MAGIC


class TestRunner:
    def __init__(self) -> None:
        self.passed: list[str] = []
        self.failed: list[tuple[str, str]] = []

    def run(self, name: str, fn) -> None:
        try:
            fn()
            self.passed.append(name)
            print(f"  [PASS] {name}")
        except Exception as exc:
            tb = traceback.format_exc()
            self.failed.append((name, f"{exc}\n{tb}"))
            print(f"  [FAIL] {name}: {exc}")

    def summary(self) -> int:
        print("\n" + "=" * 68)
        print(f"BLENDER 5.3 WORKFLOW SUITE: {len(self.passed)} PASSED, {len(self.failed)} FAILED")
        print("=" * 68)
        for name, err in self.failed:
            print(f"\n--- FAILURE: {name} ---\n{err}")
        return 0 if not self.failed else 1


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def _fresh_engine() -> BlenderMeshEngine:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return BlenderMeshEngine(keep_default_scene=False)


# ---------------------------------------------------------------------------
# Workflow 1: Object & Scene Management
# ---------------------------------------------------------------------------

def test_w1_object_and_scene_management() -> None:
    eng = _fresh_engine()

    # Add primitives including aliases suzanne, uv_sphere, quad-sphere
    for prim in ("cube", "quad-sphere", "uv_sphere", "cylinder", "cone", "torus", "plane", "suzanne"):
        res = eng.execute_command("add_primitive", "", {"primitive": prim, "pos": [0.0, 1.0, 0.0], "size": 0.5})
        _assert(res.ok, f"add_primitive {prim} failed: {res.message}")
        obj = bpy.data.objects.get(res.object_id)
        _assert(obj is not None and obj.type == "MESH", f"Created object missing for {prim}")
        _assert(len(obj.data.vertices) >= 4, f"Primitive {prim} has too few verts")
        _assert(bpy.context.view_layer.objects.active == obj, f"add_primitive {prim} did not set active")

    # Verify suzanne actually created monkey (~507 verts), not an 8-vert cube
    suz = bpy.data.objects.get("Monkey")
    _assert(suz is not None and len(suz.data.vertices) > 200, "suzanne alias fell through to cube")

    # Light & Camera
    r_light = eng.execute_command("add_light", "", {"light_type": "AREA", "name": "KeyLight", "energy": 250.0})
    _assert(r_light.ok and bpy.data.objects.get("KeyLight") is not None, "add_light failed")
    r_cam = eng.execute_command("place_camera", "", {"name": "MainCam", "lens": 50.0})
    _assert(r_cam.ok and bpy.data.objects.get("MainCam") is not None, "place_camera failed")

    # Euler -> Quaternion conversion must preserve rotation (not wipe to identity!)
    c1 = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "EulerBox", "pos": [1.0, 1.0, 0.0]}).object_id
    e_obj = bpy.data.objects[c1]
    e_obj.rotation_mode = "XYZ"
    e_obj.rotation_euler = Euler((0.0, 0.0, math.radians(90.0)), "XYZ")
    _ = eng.build_scene_state()
    _assert(e_obj.rotation_mode == "QUATERNION", "Expected QUATERNION mode")
    ang = e_obj.rotation_quaternion.angle
    _assert(abs(ang - math.radians(90.0)) < 0.02, f"Euler rotation wiped during QUATERNION switch: angle={ang}")

    # Multi-object transform + Join with explicit source_ids
    c2 = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "JoinB", "pos": [2.0, 1.0, 0.0]}).object_id
    r_tm = eng.execute_command("transform_multi", "", {
        "transforms": [
            {"object_id": c1, "delta_pos": [0.2, 0.0, 0.0]},
            {"object_id": c2, "delta_pos": [0.2, 0.0, 0.0]},
        ],
        "record_undo": True,
    })
    _assert(r_tm.ok, f"transform_multi failed: {r_tm.message}")

    r_join = eng.execute_command("join_objects", c1, {"source_ids": [c1, c2]})
    _assert(r_join.ok, f"join_objects failed: {r_join.message}")
    _assert(bpy.data.objects.get(c2) is None, "Joined source object still exists")
    _assert(len(bpy.data.objects[c1].data.vertices) == 16, "Joined cube should have 16 verts")

    # Parent + Origin to Geometry (parented!) + Rename cache migration + Visibility/Lock
    r_par = eng.execute_command("parent_object", c1, {"parent_id": "Cube"})
    _assert(r_par.ok and bpy.data.objects[c1].parent == bpy.data.objects["Cube"], "parent_object failed")
    r_org = eng.execute_command("origin_to_geometry", c1, {})
    _assert(r_org.ok, f"origin_to_geometry failed: {r_org.message}")

    eng.execute_command("set_edit_mode", c1, {"enabled": True})
    r_ren = eng.execute_command("rename_object", c1, {"new_name": "HeroMesh"})
    _assert(r_ren.ok and "HeroMesh" in eng._edit_mode_objects and c1 not in eng._edit_mode_objects, "rename_object cache migration failed")
    eng.execute_command("set_edit_mode", "HeroMesh", {"enabled": False})

    r_lock = eng.execute_command("set_lock", "HeroMesh", {"locked": True})
    _assert(r_lock.ok and bpy.data.objects["HeroMesh"].hide_select is True, "set_lock failed")
    r_vis = eng.execute_command("set_visibility", "HeroMesh", {"visible": False})
    _assert(r_vis.ok and bpy.data.objects["HeroMesh"].hide_viewport is True, "set_visibility failed")

    # Binary SBMS check
    pkt = eng.serialize_object_mesh(bpy.data.objects["Cube"])
    _assert(pkt[:4] == SBMS_MAGIC, "Invalid SBMS magic")
    unpacked = unpack_sbms_packet(pkt)
    _assert(unpacked["object_id"] == "Cube" and len(unpacked["positions"]) >= 24, "SBMS unpack mismatch")


# ---------------------------------------------------------------------------
# Workflow 2: Edit Mesh & Topology (SBTP) + Undo Mode & Modifier Persistence
# ---------------------------------------------------------------------------

def test_w2_edit_mesh_topology_and_undo() -> None:
    eng = _fresh_engine()
    cube = bpy.data.objects["Cube"]

    # Add a modifier to ensure Undo preserves it via in-place mesh restoration
    r_mod = eng.execute_command("add_modifier", "Cube", {"modifier_type": "BEVEL"})
    _assert(r_mod.ok and len(cube.modifiers) == 1, "Failed to add modifier for Undo persistence test")

    # Enter Edit Mode -> verify SBTP packet
    r_ed = eng.execute_command("set_edit_mode", "Cube", {"enabled": True, "edit_select_mode": "face"})
    _assert(r_ed.ok and "Cube" in eng._edit_mode_objects, "Failed to enter Edit Mode")
    tpkt = eng.serialize_object_topology(cube)
    _assert(tpkt[:4] == SBTP_MAGIC, "Invalid SBTP magic")

    # Select face 0, Extrude, Inset, Bevel, Loop Cut, Subdivide, Knife Bisect
    r_sel = eng.execute_command("select_elements", "Cube", {"selection_mode": "face", "indices": [0]})
    _assert(r_sel.ok, "select_elements failed")

    v0 = len(cube.data.vertices)
    r_ext = eng.execute_command("extrude", "Cube", {"selection_mode": "face", "indices": [0], "amount": 0.4})
    _assert(r_ext.ok and len(cube.data.vertices) > v0, f"extrude failed: {r_ext.message}")

    # Undo must restore vertex count, PRESERVE Edit Mode, AND preserve modifiers!
    r_undo = eng.execute_command("undo", "", {})
    _assert(r_undo.ok, f"undo failed: {r_undo.message}")
    _assert(len(bpy.data.objects["Cube"].data.vertices) == v0, "Undo did not restore pre-extrude verts")
    _assert("Cube" in eng._edit_mode_objects, "Undo dropped Edit Mode -> Object Mode!")
    _assert(len(bpy.data.objects["Cube"].modifiers) == 1, "Undo destroyed modifiers!")

    # Redo restores extrude
    r_redo = eng.execute_command("redo", "", {})
    _assert(r_redo.ok and len(bpy.data.objects["Cube"].data.vertices) > v0, "Redo failed")

    # Inset, Bevel, Loop Cut, Subdivide, Edge Loop Select, Merge, Knife Bisect
    _assert(eng.execute_command("inset", "Cube", {"selection_mode": "face", "indices": [0], "thickness": 0.05}).ok, "inset failed")
    _assert(eng.execute_command("bevel", "Cube", {"selection_mode": "edge", "indices": [0], "offset": 0.03, "segments": 2}).ok, "bevel failed")
    _assert(eng.execute_command("select_edge_loop", "Cube", {"selection_mode": "edge", "indices": [0]}).ok, "select_edge_loop failed")
    _assert(len(eng._selection_store["Cube"]["edges"]) > 0, "select_edge_loop did not populate _selection_store")
    _assert(eng.execute_command("loop_cut", "Cube", {"cuts": 1}).ok, "loop_cut failed")
    _assert(eng.execute_command("subdivide", "Cube", {"cuts": 1}).ok, "subdivide failed")
    _assert(eng.execute_command("knife_bisect", "Cube", {"plane_no": [1.0, 0.0, 0.0]}).ok, "knife_bisect failed")
    _assert(eng.execute_command("merge_verts", "Cube", {"selection_mode": "vertex", "indices": [0, 1]}).ok, "merge_verts failed")

    # Exit Edit Mode clears _explicit_mode_override
    eng.execute_command("set_blender_mode", "Cube", {"mode": "EDIT"})
    eng.execute_command("set_edit_mode", "Cube", {"enabled": False})
    _assert(eng._explicit_mode_override != "EDIT", "_explicit_mode_override stuck at EDIT")


# ---------------------------------------------------------------------------
# Workflow 3: Sculpt & Grease Pencil (GP3)
# ---------------------------------------------------------------------------

def test_w3_sculpt_and_gp3() -> None:
    eng = _fresh_engine()
    r_sp = eng.execute_command("add_primitive", "", {"primitive": "quad_sphere", "name": "SculptBall", "size": 1.0, "subdivisions": 2})
    _assert(r_sp.ok, "Failed to create SculptBall")
    obj = bpy.data.objects["SculptBall"]
    obj.scale = Vector((2.0, 2.0, 2.0))
    bpy.context.view_layer.update()

    before_cos = [v.co.copy() for v in obj.data.vertices]
    hit_w = obj.matrix_world @ obj.data.vertices[0].co
    # Convert Blender -> Godot for stroke param
    hit_g = [hit_w.x, hit_w.z, -hit_w.y]
    r_sc = eng.execute_command("sculpt_stroke", "SculptBall", {
        "brush": "draw",
        "points": [hit_g],
        "normals": [[0.0, 1.0, 0.0]],
        "radius": 0.45,
        "strength": 0.35,
        "symmetry_x": True,
        "pressure": 0.85,
    })
    _assert(r_sc.ok, f"sculpt_stroke failed: {r_sc.message}")
    moved = sum(1 for i, v in enumerate(obj.data.vertices) if (v.co - before_cos[i]).length > 1e-4)
    _assert(moved > 0, "sculpt_stroke did not displace vertices")

    # GP3 stroke with symmetry_x and pure black ink
    r_gp = eng.execute_command("add_gp3_stroke", "", {
        "name": "SketchGP",
        "points": [[0.2, 1.0, 0.0], [0.4, 1.2, 0.0], [0.6, 1.1, 0.0]],
        "pressures": [0.5, 1.0, 0.7],
        "radius": 0.02,
        "color": [0.0, 0.0, 0.0, 1.0],
        "symmetry_x": True,
    })
    _assert(r_gp.ok, f"add_gp3_stroke failed: {r_gp.message}")
    snap = eng.sculpt_draw.build_gp3_snapshot()
    _assert(len(snap) == 1 and len(snap[0]["strokes"]) == 2, f"Expected 2 symmetric GP3 strokes, got {snap}")
    col0 = snap[0]["strokes"][0]["color"]
    _assert(col0[0] < 0.05 and col0[1] < 0.05 and col0[2] < 0.05, f"Pure black GP3 ink was dropped: {col0}")


# ---------------------------------------------------------------------------
# Workflow 4: Rigging, Auto-Weights & Pose Mode + Depsgraph Deformation
# ---------------------------------------------------------------------------

def test_w4_rigging_autoweights_and_pose_deformation() -> None:
    eng = _fresh_engine()
    # Create a subdivided cylinder tube aligned vertically
    r_cyl = eng.execute_command("add_primitive", "", {"primitive": "cylinder", "name": "Tube", "pos": [0.0, 1.0, 0.0], "size": 1.2})
    _assert(r_cyl.ok, "Cylinder creation failed")
    eng.execute_command("subdivide", "Tube", {"cuts": 2})

    # Add single-bone Armature, enter Edit Mode, extrude 2nd bone, verify Edit-mode Delete doesn't delete Armature
    r_arm = eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "TubeRig", "pos": [0.0, 0.4, 0.0]})
    _assert(r_arm.ok, f"add_armature failed: {r_arm.message}")
    _assert(eng.execute_command("set_edit_mode", "TubeRig", {"enabled": True}).ok, "Armature edit mode failed")
    r_eb = eng.execute_command("extrude_bone", "TubeRig", {"delta_pos": [0.0, 0.6, 0.0]})
    _assert(r_eb.ok, f"extrude_bone failed: {r_eb.message}")
    r_eb2 = eng.execute_command("extrude_bone", "TubeRig", {"delta_pos": [0.0, 0.4, 0.0]})
    _assert(r_eb2.ok, "extrude_bone 2 failed")
    arm_obj = bpy.data.objects["TubeRig"]
    _assert(len(arm_obj.data.bones) == 3, f"Expected 3 bones, got {len(arm_obj.data.bones)}")

    # Deleting selected bone in Armature Edit Mode deletes ONLY the bone, NOT the Armature!
    r_delb = eng.execute_command("delete", "TubeRig", {})
    _assert(r_delb.ok and bpy.data.objects.get("TubeRig") is not None, "Edit Armature delete wiped whole Armature!")
    _assert(len(arm_obj.data.bones) == 2, f"Expected 2 bones after delete_bone, got {len(arm_obj.data.bones)}")

    # Exit Edit Mode & Bind Auto Weights (reverse selection order test)
    eng.execute_command("set_edit_mode", "TubeRig", {"enabled": False})
    r_bind = eng.execute_command("parent_to_armature", "Tube", {
        "armature_id": "TubeRig",
        "object_ids": ["Tube", "TubeRig"],
        "bind_mode": "auto_weights",
    })
    _assert(r_bind.ok, f"parent_to_armature failed: {r_bind.message}")
    tube = bpy.data.objects["Tube"]
    _assert(any(m.type == "ARMATURE" and m.object == arm_obj for m in tube.modifiers), "Missing ARMATURE modifier")
    _assert(len(tube.vertex_groups) >= 2, "Expected >=2 vertex groups after Bind Auto Weights")

    # Enter POSE Mode, test Blender 5.3 PoseBone.select compatibility
    r_pose = eng.execute_command("set_blender_mode", "TubeRig", {"mode": "POSE"})
    _assert(r_pose.ok, f"POSE mode failed: {r_pose.message}")
    _assert(eng.execute_command("select_all", "TubeRig", {"select": True}).ok, "Pose select_all(True) failed on Blender 5.3")
    _assert(eng.execute_command("select_all", "TubeRig", {"select": False}).ok, "Pose select_all(False) failed on Blender 5.3")

    # Capture rest evaluated mesh vertices via depsgraph
    def _eval_verts_world(o):
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()
        eo = o.evaluated_get(dg)
        me = eo.to_mesh()
        try:
            return [eo.matrix_world @ v.co.copy() for v in me.vertices]
        finally:
            eo.to_mesh_clear()

    rest_verts = _eval_verts_world(tube)

    # Rotate 2nd bone by 45 degrees and verify live evaluated_depsgraph_get() deformation!
    top_bone = arm_obj.data.bones[1].name
    q45 = Quaternion((1.0, 0.0, 0.0), math.radians(45.0))
    r_rot = eng.execute_command("set_pose_bone_transform", "TubeRig", {
        "bone_name": top_bone,
        "delta_rot": [q45.x, q45.z, -q45.y, q45.w],
        "space": "local",
    })
    _assert(r_rot.ok, f"set_pose_bone_transform failed: {r_rot.message}")
    _assert("Tube" in r_rot.dirty_objects, f"Skinned mesh not in dirty_objects: {r_rot.dirty_objects}")

    posed_verts = _eval_verts_world(tube)
    max_disp = max((p - r).length for p, r in zip(posed_verts, rest_verts))
    _assert(max_disp > 0.05, f"Depsgraph mesh did not deform after 45 deg Pose rotation (max_disp={max_disp:.5f})")

    # Keyframe in Pose Mode without explicit bone_name must key PoseBone!
    r_kf = eng.execute_command("insert_keyframe", "TubeRig", {"frame": 10})
    _assert(r_kf.ok, f"Pose insert_keyframe failed: {r_kf.message}")

    # Reset Pose restores vertices back to rest!
    r_rst = eng.execute_command("reset_pose", "TubeRig", {})
    _assert(r_rst.ok and "Tube" in r_rst.dirty_objects, "reset_pose failed")
    reset_verts = _eval_verts_world(tube)
    max_err = max((p - r).length for p, r in zip(reset_verts, rest_verts))
    _assert(max_err < 1e-4, f"Reset Pose did not restore rest vertices (max_err={max_err:.5f})")


# ---------------------------------------------------------------------------
# Workflow 5: Weight Painting
# ---------------------------------------------------------------------------

def test_w5_weight_painting() -> None:
    eng = _fresh_engine()
    eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "WgtRig", "pos": [0.0, 0.6, 0.0]})
    eng.execute_command("parent_to_armature", "Cube", {"armature_id": "WgtRig", "object_ids": ["Cube", "WgtRig"]})
    eng.execute_command("set_blender_mode", "Cube", {"mode": "WEIGHT_PAINT"})

    # Cycle group + paint stroke + normalize + mirror + blur + gradient (must return dirty_objects for rigged mesh!)
    r_cyc = eng.execute_command("weight_set_active_group", "Cube", {"cycle": True})
    _assert(r_cyc.ok, f"weight_set_active_group cycle failed: {r_cyc.message}")

    cube = bpy.data.objects["Cube"]
    p0 = cube.matrix_world @ cube.data.vertices[0].co
    r_wp = eng.execute_command("weight_paint_stroke", "Cube", {
        "hits": [[p0.x, p0.z, -p0.y]],
        "radius": 0.6,
        "weight": 1.0,
        "strength": 1.0,
        "mode": "MIX",
    })
    _assert(r_wp.ok and "Cube" in r_wp.dirty_objects, f"weight_paint_stroke dirty_objects missing: {r_wp.dirty_objects}")
    _assert(eng.execute_command("weight_normalize_all", "Cube", {}).ok, "weight_normalize_all failed")
    _assert(eng.execute_command("weight_mirror", "Cube", {}).ok, "weight_mirror failed")
    _assert(eng.execute_command("weight_blur_all", "Cube", {"factor": 0.5}).ok, "weight_blur_all failed")
    r_gr = eng.execute_command("weight_gradient", "Cube", {"axis": "Z"})
    _assert(r_gr.ok and "Cube" in r_gr.dirty_objects, "weight_gradient failed")


# ---------------------------------------------------------------------------
# Workflow 6: Materials, Shading & Material Slots
# ---------------------------------------------------------------------------

def test_w6_materials_and_slots() -> None:
    eng = _fresh_engine()
    # Procedural noise & voronoi must NOT crash on Blender 5.3 ShaderNodeMix RGBA sockets!
    for tex in ("checker", "brick", "noise", "voronoi", "solid"):
        r = eng.execute_command("set_material", "Cube", {
            "color": [0.2, 0.7, 0.9, 1.0],
            "metallic": 0.4,
            "roughness": 0.25,
            "emission": 1.5,
            "texture_type": tex,
            "texture_scale": 6.0,
        })
        _assert(r.ok, f"set_material texture_type={tex} failed: {r.message}")

    # Glass swatch sets transmission > 0.5
    r_gl = eng.execute_command("apply_swatch", "Cube", {"swatch": "glass"})
    _assert(r_gl.ok, f"apply_swatch glass failed: {r_gl.message}")
    meta = eng._get_material_meta(bpy.data.objects["Cube"])
    _assert(meta["transmission"] > 0.8, f"Glass swatch missing transmission: {meta}")

    # Material slots add / set_active / assign / remove
    r_add = eng.execute_command("add_material_slot", "Cube", {"name": "AccentSlot", "color": [0.9, 0.2, 0.2, 1.0]})
    _assert(r_add.ok and len(bpy.data.objects["Cube"].data.materials) == 2, "add_material_slot failed")
    r_asg = eng.execute_command("assign_material_slot", "Cube", {"slot_index": 1})
    _assert(r_asg.ok and bpy.data.objects["Cube"].data.polygons[0].material_index == 1, "assign_material_slot failed")
    st = eng.build_scene_state()
    cube_st = next(o for o in st["objects"] if o["object_id"] == "Cube")
    _assert(len(cube_st.get("material_slots", [])) == 2, "material_slots missing from scene_state")
    _assert(eng.execute_command("remove_material_slot", "Cube", {"slot_index": 1}).ok, "remove_material_slot failed")


# ---------------------------------------------------------------------------
# Workflow 7: UV Editing & 3D Texture Painting (with Y-Flip Verification!)
# ---------------------------------------------------------------------------

def test_w7_uv_and_texture_painting() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("uv_mark_seam", "Cube", {"selection_mode": "edge", "indices": [0, 1]}).ok, "uv_mark_seam failed")
    _assert(eng.execute_command("uv_unwrap", "Cube", {"method": "SMART"}).ok, "uv_unwrap failed")
    _assert(eng.execute_command("uv_pack_islands", "Cube", {"margin": 0.02}).ok, "uv_pack_islands failed")
    _assert(eng.execute_command("uv_checker_toggle", "Cube", {"enabled": True, "resolution": 256}).ok, "uv_checker on failed")
    _assert(eng.execute_command("uv_checker_toggle", "Cube", {"enabled": False}).ok, "uv_checker off failed")

    # Create 256x256 paint texture, stamp dab near TOP (v=0.1 -> Godot top, Blender bottom-up y ~ 0.9)
    r_nt = eng.execute_command("paint_new_texture", "Cube", {"width": 256, "height": 256, "color": [0.1, 0.1, 0.1, 1.0]})
    _assert(r_nt.ok and len(r_nt.extra_binary_packets) == 1 and r_nt.extra_binary_packets[0][:4] == SBTX_MAGIC, "paint_new_texture SBTX failed")

    r_dab = eng.execute_command("paint_dabs", "Cube", {
        "stroke_id": "s1",
        "is_end": True,
        "dabs": [{"u": 0.5, "v": 0.1, "radius_uv": 0.05, "strength": 1.0, "hardness": 0.9, "rgba": [1.0, 0.0, 0.0, 1.0]}],
    })
    _assert(r_dab.ok and len(r_dab.extra_binary_packets) == 1, "paint_dabs failed")

    # Verify Y-flip: Godot top (v=0.1 -> row ~25) must map to Blender bottom-up row ~230!
    img = next(im for im in bpy.data.images if im.name.startswith("Paint_Cube"))
    px = list(img.pixels[:])
    top_b_row = 230  # near top of image in Blender bottom-up coordinates
    bot_b_row = 25   # near bottom of image in Blender bottom-up coordinates
    r_top = px[(top_b_row * 256 + 128) * 4]
    r_bot = px[(bot_b_row * 256 + 128) * 4]
    _assert(r_top > 0.7 and r_bot < 0.3, f"UV vertical Y-flip mismatch! r_top={r_top:.2f}, r_bot={r_bot:.2f}")

    # Tweaking metallic/roughness via set_material MUST NOT wipe painted ShaderNodeTexImage link!
    eng.execute_command("set_material", "Cube", {"metallic": 0.8, "roughness": 0.2})
    mat = bpy.data.objects["Cube"].data.materials[0]
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    _assert(bsdf.inputs["Base Color"].is_linked, "set_material wiped painted Texture Image link!")

    _assert(eng.execute_command("paint_undo", "Cube", {}).ok, "paint_undo failed")
    _assert(eng.execute_command("paint_redo", "Cube", {}).ok, "paint_redo failed")
    _assert(eng.execute_command("paint_flood_fill", "Cube", {"color": [0.2, 0.8, 0.3, 1.0]}).ok, "paint_flood_fill failed")


# ---------------------------------------------------------------------------
# Workflow 8: Shader & Geometry Nodes
# ---------------------------------------------------------------------------

def test_w8_shader_and_geometry_nodes() -> None:
    eng = _fresh_engine()
    r_ug = eng.execute_command("unpack_node_tree", "Cube", {"tree_kind": "GEOMETRY"})
    _assert(r_ug.ok, f"unpack GEOMETRY failed: {r_ug.message}")
    r_add = eng.execute_command("add_node", "Cube", {"tree_kind": "GEOMETRY", "idname": "GeometryNodeSubdivisionSurface"})
    _assert(r_add.ok, f"add_node failed: {r_add.message}")
    _assert(eng.execute_command("node_mute", "Cube", {"tree_kind": "GEOMETRY"}).ok, "node_mute failed")
    nodes_evt = r_add.extra_events[0]
    _assert(all("mute" in n for n in nodes_evt["nodes"]), "serialize_node_tree missing mute field")
    _assert(eng.execute_command("node_reroute", "Cube", {"tree_kind": "GEOMETRY"}).ok, "node_reroute failed")
    _assert(eng.execute_command("node_frame", "Cube", {"tree_kind": "GEOMETRY"}).ok, "node_frame failed")
    _assert(eng.execute_command("node_group", "Cube", {"tree_kind": "GEOMETRY"}).ok, "node_group failed")

    # Shader nodes + set_node_input Base Color sync
    _assert(eng.execute_command("unpack_node_tree", "Cube", {"tree_kind": "SHADER"}).ok, "unpack SHADER failed")
    r_si = eng.execute_command("set_node_input", "Cube", {
        "tree_kind": "SHADER",
        "node_name": "Principled BSDF",
        "socket": "Base Color",
        "value": [0.95, 0.15, 0.25, 1.0],
    })
    _assert(r_si.ok, f"set_node_input failed: {r_si.message}")
    meta = eng._get_material_meta(bpy.data.objects["Cube"])
    _assert(meta["color"][0] > 0.9, f"Base Color did not sync from node edit: {meta}")


# ---------------------------------------------------------------------------
# Workflow 9: Animation & Timeline
# ---------------------------------------------------------------------------

def test_w9_animation_and_timeline() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("set_frame_range", "", {"frame_start": 1, "frame_end": 60, "fps": 24, "auto_key": True}).ok, "set_frame_range failed")
    _assert(eng.execute_command("set_frame", "", {"frame": 1}).ok, "set_frame 1 failed")
    _assert(eng.execute_command("insert_keyframe", "Cube", {"frame": 1}).ok, "insert_keyframe 1 failed")

    # Auto-Key on transform at frame 20!
    eng.execute_command("set_frame", "", {"frame": 20})
    eng.execute_command("transform", "Cube", {"pos": [1.5, 1.0, 0.0], "record_undo": True})

    # Scrub back to frame 10 -> Cube should interpolate between 0.0 and 1.5!
    eng.execute_command("set_frame", "", {"frame": 10})
    mid_x = bpy.data.objects["Cube"].location.x
    _assert(0.1 < mid_x < 1.4, f"Auto-key animation did not interpolate at frame 10 (x={mid_x:.3f})")

    _assert(eng.execute_command("set_keyframe_interpolation", "Cube", {"frame": 1, "interpolation": "LINEAR"}).ok, "set_keyframe_interpolation failed")
    _assert(eng.execute_command("move_keyframe", "Cube", {"from_frame": 20, "to_frame": 25}).ok, "move_keyframe failed")
    _assert(eng.execute_command("duplicate_keyframe", "Cube", {"from_frame": 25, "to_frame": 35}).ok, "duplicate_keyframe failed")
    _assert(eng.execute_command("delete_keyframe", "Cube", {"frame": 35}).ok, "delete_keyframe failed")
    _assert(eng.execute_command("get_motion_path", "Cube", {}).ok, "get_motion_path failed")
    _assert(eng.execute_command("get_onion_skin", "Cube", {}).ok, "get_onion_skin failed")
    _assert(eng.execute_command("copy_pose", "Cube", {}).ok, "copy_pose failed")
    _assert(eng.execute_command("paste_pose", "Cube", {}).ok, "paste_pose failed")


# ---------------------------------------------------------------------------
# Workflow 10: Modifiers, Constraints, Shape Keys & Physics
# ---------------------------------------------------------------------------

def test_w10_modifiers_constraints_shapekeys_physics() -> None:
    eng = _fresh_engine()
    cube = bpy.data.objects["Cube"]

    # Modifiers: add, set_rna_prop, move, toggle, apply (with depsgraph update!)
    _assert(eng.execute_command("add_modifier", "Cube", {"mod_type": "SUBSURF"}).ok, "add SUBSURF failed")
    _assert(eng.execute_command("add_modifier", "Cube", {"mod_type": "SOLIDIFY"}).ok, "add SOLIDIFY failed")
    _assert(eng.execute_command("move_modifier", "Cube", {"modifier_name": "Solidify", "direction": "up"}).ok, "move_modifier failed")
    _assert(eng.execute_command("set_rna_prop", "Cube", {"target": "modifier", "modifier_name": "Subsurf", "prop": "levels", "value": 2}).ok, "set_rna_prop failed")
    r_app = eng.execute_command("apply_modifier", "Cube", {"modifier_name": "Subsurf"})
    _assert(r_app.ok and len(cube.data.vertices) > 24, f"apply_modifier did not bake Subsurf: verts={len(cube.data.vertices)}")

    # Shape Keys
    _assert(eng.execute_command("shapekey_add", "Cube", {"name": "Smile"}).ok, "shapekey_add failed")
    _assert(eng.execute_command("shapekey_set_value", "Cube", {"name": "Smile", "value": 0.75}).ok, "shapekey_set_value failed")
    r_skf = eng.execute_command("shapekey_keyframe", "Cube", {"name": "Smile", "value": 0.5, "frame": 12})
    _assert(r_skf.ok and "Cube" in r_skf.dirty_objects, "shapekey_keyframe failed or omitted dirty_objects")

    # Constraints (Object + guard invalid IK on object)
    r_ik_bad = eng.execute_command("constraint_add", "Cube", {"owner_type": "OBJECT", "ctype": "IK"})
    _assert(not r_ik_bad.ok, "IK constraint on OBJECT should be rejected cleanly")
    _assert(eng.execute_command("constraint_add", "Cube", {"owner_type": "OBJECT", "ctype": "TRACK_TO"}).ok, "constraint_add TRACK_TO failed")
    _assert(eng.execute_command("constraint_remove", "Cube", {"owner_type": "OBJECT", "name": "Track To"}).ok, "constraint_remove failed")

    # Physics: Rigid Body ON/OFF, Cloth ON/OFF, SoftBody ON/OFF, Collision ON/OFF
    _assert(eng.execute_command("physics_set_rigidbody", "Cube", {"enabled": True, "rb_type": "ACTIVE"}).ok, "RB on failed")
    _assert(cube.rigid_body is not None, "obj.rigid_body not created")
    _assert(eng.execute_command("physics_set_rigidbody", "Cube", {"enabled": False}).ok, "RB off failed")
    _assert(cube.rigid_body is None, "physics_set_rigidbody(False) did not remove obj.rigid_body!")

    _assert(eng.execute_command("physics_set_cloth", "Cube", {"enabled": True, "preset": "cotton"}).ok, "Cloth on failed")
    r_cl_off = eng.execute_command("physics_set_cloth", "Cube", {"enabled": False})
    _assert(r_cl_off.ok and "Cube" in r_cl_off.dirty_objects, "Cloth off omitted dirty_objects")
    _assert(eng.execute_command("physics_set_softbody", "Cube", {"enabled": True}).ok, "SoftBody on failed")
    _assert(eng.execute_command("physics_set_softbody", "Cube", {"enabled": False}).ok, "SoftBody off failed")
    _assert(eng.execute_command("physics_set_collision", "Cube", {"enabled": True}).ok, "Collision on failed")
    _assert(eng.execute_command("physics_set_collision", "Cube", {"enabled": False}).ok, "Collision off failed")


# ---------------------------------------------------------------------------
# Workflow 11: LookDev, Quick Render (SBTX), Compositor & File I/O
# ---------------------------------------------------------------------------

def test_w11_lookdev_render_and_file_io() -> None:
    eng = _fresh_engine()

    # World: NISHITA, SOLID, and invalid HDRI must NOT wipe world nodes!
    _assert(eng.execute_command("world_set_mode", "", {"mode": "NISHITA", "strength": 1.2}).ok, "world NISHITA failed")
    r_bad_hdri = eng.execute_command("world_set_mode", "", {"mode": "HDRI", "hdri_path": os.path.join(tempfile.gettempdir(), "spatialblend_nonexistent_12345.hdr")})
    _assert(not r_bad_hdri.ok, "Invalid HDRI path should fail cleanly")
    _assert(len(bpy.context.scene.world.node_tree.nodes) >= 2, "Failed HDRI wiped existing World node tree!")

    # Compositor: verify ColorBalance receives Image socket (NOT Fac!)
    r_comp = eng.execute_command("compositor_update", "", {"glare_enabled": True, "denoise_enabled": True, "exposure": 0.25})
    _assert(r_comp.ok, f"compositor_update failed: {r_comp.message}")
    cng = bpy.context.scene.compositing_node_group
    cb = cng.nodes.get("SB_ColorBalance")
    _assert(cb is not None, "SB_ColorBalance node missing")
    cb_img_in = cb.inputs.get("Image")
    _assert(cb_img_in is not None and cb_img_in.is_linked, "Compositor did not link Image into ColorBalance.inputs['Image']!")

    # Quick Render still -> must emit valid SBTX binary packet without TypeError!
    r_ren = eng.execute_command("render_still", "", {"engine": "EEVEE", "width": 256, "height": 144})
    _assert(r_ren.ok, f"render_still failed: {r_ren.message}")
    _assert(len(r_ren.extra_binary_packets) == 1 and r_ren.extra_binary_packets[0][:4] == SBTX_MAGIC, "render_still failed to pack SBTX packet!")
    # Clean up generated render PNG
    ren_path = r_ren.extra_events[0].get("path", "")
    if ren_path and os.path.isfile(ren_path):
        try:
            os.remove(ren_path)
        except OSError:
            pass

    # File I/O: save_blend, export glb, list_files(directory), open_blend (cache reset!), new_scene
    with tempfile.TemporaryDirectory() as tmpdir:
        r_sv = eng.execute_command("save_blend", "", {"directory": tmpdir, "filename": "test_e2e_scene.blend"})
        _assert(r_sv.ok and os.path.isfile(os.path.join(tmpdir, "test_e2e_scene.blend")), f"save_blend failed: {r_sv.message}")

        r_ex = eng.execute_command("export_asset", "", {"directory": tmpdir, "filename": "test_e2e_mesh.glb", "format": "glb"})
        _assert(r_ex.ok and os.path.isfile(os.path.join(tmpdir, "test_e2e_mesh.glb")), f"export_asset glb failed: {r_ex.message}")

        r_ls = eng.execute_command("list_files", "", {"category": "saves", "directory": tmpdir})
        _assert(r_ls.ok and len(r_ls.extra_events[0]["files"]["saves"]) >= 1, "list_files ignored custom directory!")

        eng._edit_mode_objects.add("StaleGhost")
        r_op = eng.execute_command("open_blend", "", {"directory": tmpdir, "path": "test_e2e_scene.blend"})
        _assert(r_op.ok, f"open_blend failed: {r_op.message}")
        _assert("StaleGhost" not in eng._edit_mode_objects, "open_blend did not reset engine caches!")

    r_new = eng.execute_command("new_scene", "", {"add_starter_cube": True})
    _assert(r_new.ok and bpy.data.objects.get("Cube") is not None, "new_scene failed")


# ---------------------------------------------------------------------------
# QC Blocker Regression Suite (Blockers 1–9 + Host Minors)
# ---------------------------------------------------------------------------

def test_qc_blockers_1_to_9_regression() -> None:
    import struct
    from mathutils import Vector

    eng = _fresh_engine()
    cube = bpy.data.objects["Cube"]

    # --- Blocker 3: Lossless Mesh Undo (UV layers, material_index, seams, shape keys) ---
    # Setup: add 2nd material slot & assign to face 0, mark seam on edge 0, UV unwrap, add shape key!
    _assert(eng.execute_command("add_material_slot", "Cube", {"name": "AccentMat"}).ok, "B3: add_material_slot failed")
    cube.data.polygons[0].material_index = 1
    cube.data.edges[0].use_seam = True
    _assert(eng.execute_command("uv_unwrap", "Cube", {"method": "smart_project"}).ok, "B3: uv_unwrap failed")
    _assert(eng.execute_command("shapekey_add", "Cube", {"name": "Blink"}).ok, "B3: shapekey_add failed")
    kb = cube.data.shape_keys.key_blocks["Blink"]
    kb.data[0].co.z += 0.35
    kb.value = 0.6
    uv_before = [tuple(round(c, 5) for c in d.uv) for d in cube.data.uv_layers.active.data]
    orig_v0 = cube.data.vertices[0].co.copy()

    # Same-topology move + Undo -> must preserve UV, material_index, seam, and shape key!
    cube.active_shape_key_index = 0
    _assert(eng.execute_command("set_edit_mode", "Cube", {"enabled": True, "edit_select_mode": "vertex"}).ok, "B3: edit mode failed")
    _assert(eng.execute_command("select_elements", "Cube", {"selection_mode": "vertex", "indices": [0], "action": "replace"}).ok, "B3: sel v0")
    r_mv0 = eng.execute_command("move_elements", "Cube", {"selection_mode": "vertex", "indices": [0], "delta_pos": [0.4, 0.0, 0.0], "record_undo": True})
    _assert(r_mv0.ok, f"B3: move v0 failed: {r_mv0.message}")
    _assert(eng.execute_command("undo", "Cube", {}).ok, "B3: undo same-topo failed")
    _assert((cube.data.vertices[0].co - orig_v0).length < 1e-4, "B3: undo did not restore vertex 0 pos")
    _assert(cube.data.polygons[0].material_index == 1, "B3: same-topo undo wiped material_index!")
    _assert(cube.data.edges[0].use_seam is True, "B3: same-topo undo wiped edge seam!")
    _assert(cube.data.uv_layers.active is not None, "B3: same-topo undo wiped UV layer!")
    uv_after = [tuple(round(c, 5) for c in d.uv) for d in cube.data.uv_layers.active.data]
    _assert(uv_after == uv_before, "B3: same-topo undo altered UV coordinates!")
    _assert(cube.data.shape_keys is not None and "Blink" in cube.data.shape_keys.key_blocks, "B3: same-topo undo wiped shape keys!")
    _assert(abs(cube.data.shape_keys.key_blocks["Blink"].value - 0.6) < 1e-4, "B3: same-topo undo wiped shape key value!")

    # Topology-changing extrude + Undo -> must STILL preserve UV, material_index, seam, shape keys!
    _assert(eng.execute_command("select_elements", "Cube", {"selection_mode": "face", "indices": [0], "action": "replace"}).ok, "B3: sel f0")
    _assert(eng.execute_command("extrude", "Cube", {"selection_mode": "face", "amount": 0.25}).ok, "B3: extrude f0")
    _assert(len(cube.data.vertices) > 8, "B3: extrude did not add verts")
    _assert(eng.execute_command("undo", "Cube", {}).ok, "B3: undo topo-change failed")
    _assert(len(cube.data.vertices) == 8, "B3: undo did not restore vertex count")
    _assert(cube.data.polygons[0].material_index == 1, "B3: topo-change undo wiped material_index!")
    _assert(cube.data.edges[0].use_seam is True, "B3: topo-change undo wiped edge seam!")
    _assert(cube.data.uv_layers.active is not None and len(cube.data.uv_layers.active.data) == len(uv_before), "B3: topo-change undo wiped UV layer!")
    _assert(cube.data.shape_keys is not None and "Blink" in cube.data.shape_keys.key_blocks, "B3: topo-change undo wiped shape keys!")
    _assert(eng.execute_command("set_edit_mode", "Cube", {"enabled": False}).ok, "B3: exit edit mode")

    # --- Blocker 4: Drag Undo Sequence (first record_undo=False pushes pre-drag state!) ---
    cube_start_x = float(cube.location.x)
    # Simulate 3 streaming packets + 1 closing commit packet
    for step_x in (0.3, 0.6, 0.9):
        eng.execute_command("transform", "Cube", {"pos": [step_x, 0.0, 0.0], "record_undo": False})
    eng.execute_command("transform", "Cube", {"pos": [1.0, 0.0, 0.0], "record_undo": True})
    _assert(abs(cube.location.x - 1.0) < 1e-4, f"B4: drag end pos wrong: {cube.location.x}")
    _assert(eng.execute_command("undo", "Cube", {}).ok, "B4: drag undo failed")
    _assert(abs(cube.location.x - cube_start_x) < 1e-4, f"B4: drag undo returned to {cube.location.x:.3f} instead of pre-drag {cube_start_x:.3f}!")

    # --- Blocker 7, 1, 2, 5, 6, 8, 9: Armature Bind -> Auto-POSE, Mode Flip, Constraints, SBTP Deform, Parented Transform ---
    _assert(eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "TestRig", "pos": [0.0, 0.0, 0.0]}).ok, "B7: add_armature")
    rig = bpy.data.objects["TestRig"]
    _assert(eng.execute_command("set_edit_mode", "TestRig", {"enabled": True}).ok, "B6: edit armature")
    _assert(eng.execute_command("extrude_bone", "TestRig", {"bone_name": "Bone", "part": "tail", "length": 0.45}).ok, "B6: extrude bone")

    # Blocker 6: snap_to_grid, hide_elements, unhide_elements on ARMATURE in Edit Mode must NOT throw TypeError!
    r_snap = eng.execute_command("snap_to_grid", "TestRig", {"step": 0.25})
    _assert(r_snap.ok, f"B6: snap_to_grid on ARMATURE failed: {r_snap.message}")
    r_hide = eng.execute_command("hide_elements", "TestRig", {})
    _assert(r_hide.ok, f"B6: hide_elements on ARMATURE failed: {r_hide.message}")
    r_unhide = eng.execute_command("unhide_elements", "TestRig", {})
    _assert(r_unhide.ok, f"B6: unhide_elements on ARMATURE failed: {r_unhide.message}")
    # Also verify Apply Transforms, Origin->Geo, Linked Duplicate work on ARMATURE (host minor)
    _assert(eng.execute_command("set_edit_mode", "TestRig", {"enabled": False}).ok, "B6: exit edit")
    _assert(eng.execute_command("apply_transforms", "TestRig", {"rotation": True, "scale": True}).ok, "Minor: apply_transforms on ARMATURE failed")
    _assert(eng.execute_command("origin_to_geometry", "TestRig", {}).ok, "Minor: origin_to_geometry on ARMATURE failed")

    # Mark Bone.001 as non-deform helper bone + add IK constraint to verify Blocker 2 preserves both across Undo!
    with eng.rig_ops._edit_armature(rig) as ebs:
        ebs["Bone.001"].use_deform = False
    _assert(eng.execute_command("constraint_add", "TestRig", {"owner_type": "BONE", "bone_name": "Bone", "ctype": "IK"}).ok, "B2: add IK constraint")
    _assert(len(rig.pose.bones["Bone"].constraints) == 1, "B2: IK constraint missing")

    # Blocker 7: parent_to_armature MUST make rig active and transition directly to POSE mode!
    r_bind = eng.execute_command("parent_to_armature", "Cube", {"bind_mode": "auto_weights", "selected_objects": ["Cube", "TestRig"]})
    _assert(r_bind.ok, f"B7: parent_to_armature failed: {r_bind.message}")
    _assert(r_bind.object_id == "TestRig", f"B7: parent_to_armature object_id should be TestRig, got {r_bind.object_id}")
    _assert(bpy.context.view_layer.objects.active == rig, f"B7: active object not TestRig after bind: {bpy.context.view_layer.objects.active}")
    _assert(rig.mode == "POSE", f"B7: real Blender mode is {rig.mode}, expected POSE!")
    ctx_pose = eng._build_blender_context_state()
    _assert(ctx_pose["active_mode"] == "POSE" and ctx_pose["ui_context_mode"] == "pose", f"B7: context not POSE: {ctx_pose}")

    # Blocker 5 (Host): select_objects while Armature is in POSE must preserve POSE!
    _assert(eng.execute_command("select_objects", "TestRig", {"selected_objects": ["TestRig"]}).ok, "B5: select_objects")
    _assert(rig.mode == "POSE", f"B5: select_objects dropped POSE to {rig.mode}!")

    # Blocker 8: SBTP serialize_object_topology must return DEFORMED vertices in Pose Mode!
    sbtp_rest = eng.serialize_object_topology(cube)
    _assert(sbtp_rest is not None, "B8: rest SBTP None")
    # Unpack vertex positions from SBTP header: 4B magic, H id_len, id, I rev, I nv, I ne, I nf, I sv, I se, I sf, B flags
    def _unpack_sbtp_verts(pkt: bytes) -> list[tuple[float, float, float]]:
        _magic, _ver, name_len, _rev, nv = struct.unpack_from("<4sHHII", pkt, 0)
        v_off = 48 + ((name_len + 3) & ~3)
        return [struct.unpack_from("<fff", pkt, v_off + i * 12) for i in range(nv)]

    rest_v = _unpack_sbtp_verts(sbtp_rest)
    r_p45 = eng.execute_command("set_pose_bone_transform", "TestRig", {
        "bone_name": "Bone",
        "delta_rot": [0.0, 0.0, 0.3826834, 0.9238795],  # 45 deg
        "space": "world",
        "record_undo": True,
    })
    _assert(r_p45.ok, f"B8: pose 45 failed: {r_p45.message}")
    _assert("Cube" in r_p45.topology_objects, f"B8: set_pose_bone_transform omitted Cube from topology_objects: {r_p45.topology_objects}")
    sbtp_def = eng.serialize_object_topology(cube)
    def_v = _unpack_sbtp_verts(sbtp_def)
    max_sbtp_delta = max(
        ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2) ** 0.5
        for a, b in zip(rest_v, def_v)
    )
    _assert(max_sbtp_delta > 0.02, f"B8: SBTP did not stream deformed vertices in Pose Mode! max_delta={max_sbtp_delta:.5f}")

    # Blocker 2: Undo while in POSE must preserve IK constraint, use_deform=False, AND real POSE mode!
    _assert(eng.execute_command("undo", "TestRig", {}).ok, "B2: pose undo failed")
    _assert(len(rig.pose.bones["Bone"].constraints) == 1, "B2: Undo wiped PoseBone IK constraint!")
    _assert(rig.data.bones["Bone.001"].use_deform is False, "B2: Undo reset use_deform=False helper bone to True!")
    _assert(rig.mode == "POSE", f"B2: Undo dropped real Blender mode from POSE to {rig.mode}!")

    # Blocker 1: POSE -> set_edit_mode(enabled=True) must leave POSE and report active_mode == EDIT!
    r_p2e = eng.execute_command("set_edit_mode", "TestRig", {"enabled": True})
    _assert(r_p2e.ok, f"B1: POSE -> Edit Bones failed: {r_p2e.message}")
    ctx_edit = eng._build_blender_context_state()
    _assert(ctx_edit["active_mode"] == "EDIT" and ctx_edit["ui_context_mode"] == "edit", f"B1: POSE->Edit stayed stuck in {ctx_edit}!")
    _assert(rig.mode != "POSE", f"B1: real Blender rig.mode remained POSE!")
    _assert(eng.execute_command("set_edit_mode", "TestRig", {"enabled": False}).ok, "B1: exit edit")

    # Blocker 9: Parented object transform & parent+child transform_multi must NOT double-transform!
    # Cube is parented to TestRig (from Bind Auto Weights). Move TestRig + Cube together by +1.0 on Godot X (= Blender X).
    rig_w0 = rig.matrix_world.translation.copy()
    cube_w0 = cube.matrix_world.translation.copy()
    # Transform parent + child together using target world positions (Godot [x, y, z] -> Blender [x, -z, y])
    r_tm = eng.execute_command("transform_multi", "TestRig", {
        "transforms": [
            {"object_id": "TestRig", "pos": [rig_w0.x + 1.0, rig_w0.z, -rig_w0.y]},
            {"object_id": "Cube", "pos": [cube_w0.x + 1.0, cube_w0.z, -cube_w0.y]},
        ],
        "record_undo": True,
    })
    _assert(r_tm.ok, f"B9: transform_multi failed: {r_tm.message}")
    bpy.context.view_layer.update()
    rig_dx = rig.matrix_world.translation.x - rig_w0.x
    cube_dx = cube.matrix_world.translation.x - cube_w0.x
    _assert(abs(rig_dx - 1.0) < 1e-3, f"B9: parent rig_dx={rig_dx:.4f}, expected 1.0")
    _assert(abs(cube_dx - 1.0) < 1e-3, f"B9: child cube_dx={cube_dx:.4f} (double-transformed!), expected 1.0")

    # Also test single-object transform on a parented child directly!
    r_child_t = eng.execute_command("transform", "Cube", {
        "pos": [cube_w0.x + 2.0, cube_w0.z, -cube_w0.y],
        "record_undo": True,
    })
    _assert(r_child_t.ok, f"B9: child world transform failed: {r_child_t.message}")
    bpy.context.view_layer.update()
    _assert(abs((cube.matrix_world.translation.x - cube_w0.x) - 2.0) < 1e-3, f"B9: parented child single transform drifted! dx={cube.matrix_world.translation.x - cube_w0.x:.4f}")

    # Playtest Fix #2: Multi-object scaling of ARMATURE + bound MESH together in OBJECT mode!
    # Must scale both uniformly by 2.0x without double-scaling or freezing, and emit SBMS + SBTP!
    _assert(eng.execute_command("set_blender_mode", "TestRig", {"mode": "OBJECT"}).ok, "Fix2: switch to OBJECT mode")
    rig_s0 = rig.matrix_world.to_scale().copy()
    cube_s0 = cube.matrix_world.to_scale().copy()
    rig_p0 = rig.matrix_world.translation.copy()
    cube_p0 = cube.matrix_world.translation.copy()
    r_ms = eng.execute_command("transform_multi", "TestRig", {
        "transforms": [
            {
                "object_id": "TestRig",
                "pos": [rig_p0.x, rig_p0.z, -rig_p0.y],
                "rot": [0.0, 0.0, 0.0, 1.0],
                "scale": [rig_s0.x * 2.0, rig_s0.z * 2.0, rig_s0.y * 2.0],
            },
            {
                "object_id": "Cube",
                "pos": [cube_p0.x, cube_p0.z, -cube_p0.y],
                "rot": [0.0, 0.0, 0.0, 1.0],
                "scale": [cube_s0.x * 2.0, cube_s0.z * 2.0, cube_s0.y * 2.0],
            },
        ],
        "record_undo": True,
    })
    _assert(r_ms.ok, f"Fix2: Armature+Mesh transform_multi scale failed: {r_ms.message}")
    _assert("Cube" in r_ms.dirty_objects, f"Fix2: bound Cube missing from dirty_objects: {r_ms.dirty_objects}")
    _assert("Cube" in r_ms.topology_objects, f"Fix2: bound Cube missing from topology_objects (SBTP): {r_ms.topology_objects}")
    bpy.context.view_layer.update()
    rig_s1 = rig.matrix_world.to_scale()
    cube_s1 = cube.matrix_world.to_scale()
    _assert(abs(rig_s1.x - rig_s0.x * 2.0) < 1e-3, f"Fix2: TestRig scale.x={rig_s1.x:.4f}, expected {rig_s0.x * 2.0:.4f}")
    _assert(abs(cube_s1.x - cube_s0.x * 2.0) < 1e-3, f"Fix2: bound Cube double-scaled or froze! scale.x={cube_s1.x:.4f}, expected {cube_s0.x * 2.0:.4f}")
    sbtp_pkt = eng.serialize_object_topology(cube)
    _assert(sbtp_pkt[:4] == b"SBTP" and len(sbtp_pkt) > 32, f"Fix2: SBTP packet invalid ({len(sbtp_pkt)} bytes)")

    # Also verify relative scale_vec in transform_multi does NOT double-scale parented bound mesh!
    r_sv = eng.execute_command("transform_multi", "TestRig", {
        "transforms": [
            {"object_id": "TestRig", "scale_vec": [1.5, 1.5, 1.5]},
            {"object_id": "Cube", "scale_vec": [1.5, 1.5, 1.5]},
        ],
        "record_undo": True,
    })
    _assert(r_sv.ok, f"Fix2: relative scale_vec transform_multi failed: {r_sv.message}")
    bpy.context.view_layer.update()
    _assert(abs(rig.matrix_world.to_scale().x - rig_s1.x * 1.5) < 1e-3, "Fix2: relative scale_vec did not scale parent Armature")
    _assert(abs(cube.matrix_world.to_scale().x - cube_s1.x * 1.5) < 1e-3, f"Fix2: relative scale_vec double-scaled bound Cube ({cube.matrix_world.to_scale().x:.4f} vs {cube_s1.x * 1.5:.4f})")


def main() -> None:
    runner = TestRunner()
    runner.run("W1: Object & Scene Management", test_w1_object_and_scene_management)
    runner.run("W2: Edit Mesh, Topology (SBTP) & Undo Persistence", test_w2_edit_mesh_topology_and_undo)
    runner.run("W3: Sculpt & Grease Pencil 3 (GP3)", test_w3_sculpt_and_gp3)
    runner.run("W4: Rigging, Auto-Weights & Pose Depsgraph Deformation", test_w4_rigging_autoweights_and_pose_deformation)
    runner.run("W5: Weight Painting & Dirty Deformed Mesh Streaming", test_w5_weight_painting)
    runner.run("W6: Materials, Shading & Material Slots", test_w6_materials_and_slots)
    runner.run("W7: UV Editing & 3D Texture Painting (Y-Flip)", test_w7_uv_and_texture_painting)
    runner.run("W8: Shader & Geometry Nodes", test_w8_shader_and_geometry_nodes)
    runner.run("W9: Animation, Auto-Key & Slotted Actions Timeline", test_w9_animation_and_timeline)
    runner.run("W10: Modifiers, Constraints, Shape Keys & Physics", test_w10_modifiers_constraints_shapekeys_physics)
    runner.run("W11: LookDev, Compositor, Quick Render (SBTX) & File I/O", test_w11_lookdev_render_and_file_io)
    runner.run("QC Blockers 1–9 Regression Suite", test_qc_blockers_1_to_9_regression)
    sys.exit(runner.summary())


if __name__ == "__main__":
    main()
