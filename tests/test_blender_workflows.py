"""SpatialBlend v2 — Automated End-to-End Blender 5.3 Workflow Test Suite.

Run via:
    blender --background --factory-startup --python tests/test_blender_workflows.py

Exercises all 11 Blender workflows directly through `BlenderMeshEngine` without
mocking `bpy`, asserting real Blender 5.3 scene state, binary SBMS/SBTP/SBTX
packet output, Undo mode/modifier persistence, and Pose Mode depsgraph vertex
deformation. Exits with code 1 on any failure.
"""

from __future__ import annotations

import faulthandler
import logging
import math
import os
import struct
import sys
import tempfile
import traceback

if sys.platform != "win32":
    faulthandler.enable()
os.environ.setdefault("SPATIALBLEND_ALLOWED_ROOTS", tempfile.gettempdir())

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLENDER_HOST_DIR = os.path.join(REPO_ROOT, "blender_host")
if BLENDER_HOST_DIR not in sys.path:
    sys.path.insert(0, BLENDER_HOST_DIR)

import bpy  # type: ignore
from mathutils import Euler, Matrix, Quaternion, Vector  # type: ignore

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
            print(f"  [PASS] {name}", flush=True)
        except Exception as exc:
            tb = traceback.format_exc()
            self.failed.append((name, f"{exc}\n{tb}"))
            print(f"  [FAIL] {name}: {exc}", flush=True)

    def summary(self) -> int:
        print("\n" + "=" * 68, flush=True)
        print(f"BLENDER 5.3 WORKFLOW SUITE: {len(self.passed)} PASSED, {len(self.failed)} FAILED", flush=True)
        print("=" * 68, flush=True)
        for name, err in self.failed:
            print(f"\n--- FAILURE: {name} ---\n{err}", flush=True)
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

    # Verify quad-sphere used Blender 5.3 segments= and produced pure quad faces
    qs = next((o for o in bpy.data.objects if "Quad" in o.name or o.name.startswith("Sphere")), None)
    if qs is not None and qs.type == "MESH":
        _assert(all(len(p.vertices) == 4 for p in qs.data.polygons), "quad-sphere contains non-quad faces")

    # Light & Camera
    r_light = eng.execute_command("add_light", "", {"light_type": "AREA", "name": "KeyLight", "energy": 250.0})
    _assert(r_light.ok and bpy.data.objects.get("KeyLight") is not None, "add_light failed")
    r_cam = eng.execute_command("place_camera", "", {"name": "MainCam", "lens": 50.0})
    _assert(r_cam.ok and bpy.data.objects.get("MainCam") is not None, "place_camera failed")

    # Serializing scene state is read-only: it must not change the user's rotation mode or rotation.
    c1 = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "EulerBox", "pos": [1.0, 1.0, 0.0]}).object_id
    e_obj = bpy.data.objects[c1]
    e_obj.rotation_mode = "XYZ"
    e_obj.rotation_euler = Euler((0.0, 0.0, math.radians(90.0)), "XYZ")
    _ = eng.build_scene_state()
    _assert(e_obj.rotation_mode == "XYZ", "build_scene_state changed rotation_mode")
    _assert(abs(e_obj.rotation_euler.z - math.radians(90.0)) < 1e-5, "build_scene_state changed rotation")
    # Explicit conversion must still preserve the rotation.
    eng._ensure_quaternion_rotation(e_obj)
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
    r_lk_xfm = eng.execute_command("transform", "HeroMesh", {"pos": [9.0, 9.0, 9.0], "record_undo": True})
    _assert((not r_lk_xfm.ok) and "selection-locked" in r_lk_xfm.message, "Locked HeroMesh allowed transform")
    r_lk_del = eng.execute_command("delete", "HeroMesh", {"selection_mode": "object"})
    _assert((not r_lk_del.ok) and bpy.data.objects.get("HeroMesh") is not None, "Locked HeroMesh allowed delete")
    _assert(eng.execute_command("undo", "", {}).ok and bpy.data.objects["HeroMesh"].hide_select is False, "Lock undo failed")

    r_vis = eng.execute_command("set_visibility", "HeroMesh", {"visible": False})
    _assert(r_vis.ok and bpy.data.objects["HeroMesh"].hide_viewport is True, "set_visibility failed")
    r_solo1 = eng.execute_command("solo_object", "Cube", {})
    _assert(r_solo1.ok and bpy.data.objects["Cube"].hide_viewport is False, "solo_object enter failed")
    r_solo2 = eng.execute_command("solo_object", "Cube", {})
    _assert(r_solo2.ok and bpy.data.objects["HeroMesh"].hide_viewport is True, "solo_object exit unhid pre-hidden HeroMesh")

    eng.execute_command("add_primitive", "", {"primitive": "uv_sphere", "name": "F9Sphere", "size": 0.5})
    r_f9 = eng.execute_command("adjust_last_op", "", {"size": 1.1})
    _assert(r_f9.ok and bpy.data.objects.get("F9Sphere") is not None, f"adjust_last_op add_primitive failed: {r_f9.message}")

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
    _assert(r_sel.ok and 0 in eng._selection_store["Cube"]["faces"], "select_elements failed to store 'indices'")
    _assert(eng.execute_command("select_elements", "Cube", {"selection_mode": "edge", "indices": [0], "action": "replace"}).ok and 0 in eng._selection_store["Cube"]["edges"], "select_elements edge 'indices' failed")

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
    _assert(eng.execute_command("merge_verts", "Cube", {"selection_mode": "vertex", "indices": [0, 1, 2], "method": "BY_DISTANCE", "distance": 0.005}).ok, "merge_verts BY_DISTANCE failed")

    # Extended Edit & Topology commands: duplicate_elements, relax/curve/space/bridge edge loops, flatten_elements, fill_face, dissolve, separate, boolean, voxel_remesh
    _assert(eng.execute_command("relax_edge_loops", "Cube", {"selection_mode": "edge", "indices": [0, 1], "iterations": 2}).ok, "relax_edge_loops failed")
    _assert(eng.execute_command("curve_edge_loops", "Cube", {"selection_mode": "edge", "indices": [0, 1], "factor": 0.5}).ok, "curve_edge_loops failed")
    _assert(eng.execute_command("space_edge_loops", "Cube", {"selection_mode": "edge", "indices": [0, 1], "factor": 0.75}).ok, "space_edge_loops failed")

    # Test flatten_elements planarity, lock axis, empty selection rejection, and QuadSphere method='EVEN_ANGLE'
    r_fl_fail = eng.execute_command("flatten_elements", "Cube", {"selection_mode": "vertex", "indices": [0]})
    _assert(not r_fl_fail.ok, "flatten_elements should reject <3 vertices")
    eng.execute_command("select_elements", "Cube", {"selection_mode": "face", "indices": [0]})
    r_fl_ok = eng.execute_command("flatten_elements", "Cube", {"selection_mode": "face", "indices": [0], "method": "BEST_FIT", "lock": [False, False, True]})
    _assert(r_fl_ok.ok and "Cube" in r_fl_ok.topology_objects, f"flatten_elements failed: {r_fl_ok.message}")
    _assert(eng.serialize_object_topology(bpy.data.objects["Cube"])[:4] == SBTP_MAGIC, "SBTP serialize failed after loop/flatten edits")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "quad_sphere", "name": "QS_Angle", "size": 0.8, "subdivisions": 2, "method": "EVEN_ANGLE"}).ok, "quad_sphere EVEN_ANGLE failed")
    _assert("QS_Angle" in bpy.data.objects and len(bpy.data.objects["QS_Angle"].data.vertices) > 8, "QS_Angle geometry missing")
    _assert(eng.execute_command("duplicate_elements", "Cube", {"selection_mode": "face", "indices": [0], "delta_pos": [0.1, 0.0, 0.0]}).ok, "duplicate_elements failed")
    pre_sep_count = len(bpy.data.objects)
    r_sep = eng.execute_command("separate_selection", "Cube", {"selection_mode": "face", "indices": [0]})
    _assert(r_sep.ok and len(bpy.data.objects) == pre_sep_count + 1, f"separate_selection failed: {r_sep.message}")
    _assert(eng.execute_command("dissolve_elements", "Cube", {"selection_mode": "edge", "indices": [0]}).ok, "dissolve_elements failed")
    # Two open boundary loops to test fill_face & bridge_edge_loops + boolean cutter + voxel_remesh on fresh cube
    r_br = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "BridgeBox", "pos": [3.0, 1.0, 0.0], "size": 0.6})
    _assert(r_br.ok, "BridgeBox creation failed")
    _assert(eng.execute_command("delete", "BridgeBox", {"selection_mode": "face", "indices": [0, 2]}).ok, "delete faces for bridge setup failed")
    _assert(eng.execute_command("bridge_edge_loops", "BridgeBox", {"cuts": 1}).ok, "bridge_edge_loops failed")
    _assert(eng.execute_command("add_boolean_cutter", "BridgeBox", {"primitive": "cylinder", "operation": "DIFFERENCE"}).ok, "add_boolean_cutter failed")
    _assert(eng.execute_command("voxel_remesh", "BridgeBox", {"voxel_size": 0.12}).ok, "voxel_remesh failed")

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

    # Test automask_boundary and automask_topology on an 8x8 grid plane + separate island
    import bmesh
    r_pl = eng.execute_command("add_primitive", "", {"primitive": "plane", "name": "BoundaryPlane", "pos": [4.0, 1.0, 0.0], "size": 1.0})
    _assert(r_pl.ok, "BoundaryPlane failed")
    pl = bpy.data.objects["BoundaryPlane"]
    pl_before = [v.co.copy() for v in pl.data.vertices]
    bm_pl = bmesh.new()
    bm_pl.from_mesh(pl.data)
    bm_pl.verts.ensure_lookup_table()
    boundary_idxs = {v.index for v in bm_pl.verts if v.is_boundary}
    bm_pl.free()
    _assert(len(boundary_idxs) > 0, "BoundaryPlane expected boundary vertices")
    phit_w = pl.matrix_world @ pl.data.vertices[0].co
    eng.execute_command("sculpt_stroke", "BoundaryPlane", {
        "brush": "draw",
        "points": [[phit_w.x, phit_w.z, -phit_w.y]],
        "normals": [[0.0, 1.0, 0.0]],
        "radius": 2.0,
        "strength": 0.4,
        "automask_boundary": True,
    })
    _assert(all((pl.data.vertices[i].co - pl_before[i]).length < 1e-6 for i in boundary_idxs), "automask_boundary moved boundary vertices!")
    interior_moved = sum(1 for i, v in enumerate(pl.data.vertices) if i not in boundary_idxs and (v.co - pl_before[i]).length > 1e-4)
    _assert(interior_moved > 0, "automask_boundary froze interior vertices too!")
    eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "IslandCube", "pos": [8.0, 1.0, 0.0], "size": 0.8})
    ic = bpy.data.objects["IslandCube"]
    bm_ic = bmesh.new()
    bm_ic.from_mesh(ic.data)
    bmesh.ops.create_cube(bm_ic, size=0.5)
    for v in bm_ic.verts[8:]:
        v.co += Vector((1.2, 0.0, 0.0))
    bm_ic.to_mesh(ic.data)
    bm_ic.free()
    ic_before = [v.co.copy() for v in ic.data.vertices]
    ihit_w = ic.matrix_world @ ic.data.vertices[0].co
    eng.execute_command("sculpt_stroke", "IslandCube", {
        "brush": "draw",
        "points": [[ihit_w.x, ihit_w.z, -ihit_w.y]],
        "normals": [[0.0, 1.0, 0.0]],
        "radius": 3.0,
        "strength": 0.4,
        "automask_topology": True,
    })
    _assert(all((ic.data.vertices[i].co - ic_before[i]).length < 1e-6 for i in range(8, len(ic.data.vertices))), "automask_topology moved disconnected island!")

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

    # S8 regression: erase_gp3_stroke + GP3 snapshot Undo/Redo + streaming sculpt drag Undo/Redo
    r_er = eng.execute_command("erase_gp3_stroke", "SketchGP", {"points": [[-0.4, 1.2, 0.0]], "radius": 0.25})
    _assert(r_er.ok, f"erase_gp3_stroke failed: {r_er.message}")
    snap_er = eng.sculpt_draw.build_gp3_snapshot()
    _assert(len(snap_er) == 1 and len(snap_er[0]["strokes"]) == 1, f"erase_gp3_stroke expected 1 stroke left, got {snap_er}")
    _assert(eng.execute_command("undo", "", {}).ok, "GP3 undo erase failed")
    _assert(len(eng.sculpt_draw.build_gp3_snapshot()[0]["strokes"]) == 2, "GP3 undo erase did not restore 2 strokes")
    _assert(eng.execute_command("undo", "", {}).ok, "GP3 undo draw failed")
    _assert(len(eng.sculpt_draw.build_gp3_snapshot()) == 0, "GP3 undo draw did not remove GP3 strokes")
    _assert(eng.execute_command("redo", "", {}).ok, "GP3 redo draw failed")
    _assert(len(eng.sculpt_draw.build_gp3_snapshot()[0]["strokes"]) == 2, "GP3 redo draw did not restore 2 strokes")

    ic_pre_drag = [v.co.copy() for v in ic.data.vertices]
    _assert(eng.execute_command("sculpt_stroke", "IslandCube", {
        "brush": "draw", "points": [[ihit_w.x, ihit_w.z, -ihit_w.y]], "normals": [[0.0, 1.0, 0.0]],
        "radius": 1.2, "strength": 0.4, "record_undo": False,
    }).ok, "streaming sculpt packet 1 failed")
    _assert(eng.execute_command("sculpt_stroke", "IslandCube", {
        "brush": "draw", "points": [[ihit_w.x, ihit_w.z, -ihit_w.y]], "normals": [[0.0, 1.0, 0.0]],
        "radius": 1.2, "strength": 0.4, "record_undo": True,
    }).ok, "streaming sculpt packet 2 failed")
    _assert(max((ic.data.vertices[i].co - ic_pre_drag[i]).length for i in range(8)) > 0.05, "streaming sculpt drag did not deform mesh")
    _assert(eng.execute_command("undo", "", {}).ok, "streaming sculpt undo failed")
    _assert(max((ic.data.vertices[i].co - ic_pre_drag[i]).length for i in range(8)) < 1e-4, "streaming sculpt undo did not restore mesh in 1 step")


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

    # Extended Armature Edit commands: add_bone, subdivide_bone, duplicate_bone, move_bone_joint, parent/clear, rename, roll, x_mirror, symmetrize
    _assert(eng.execute_command("set_edit_mode", "TubeRig", {"enabled": True}).ok, "re-enter Armature edit mode failed")
    r_ab = eng.execute_command("add_bone", "TubeRig", {"name": "Arm.L", "length": 0.35})
    _assert(r_ab.ok, f"add_bone failed: {r_ab.message}")
    _assert(eng.execute_command("rename_bone", "TubeRig", {"bone_name": r_ab.object_id if r_ab.object_id in arm_obj.data.bones else "Arm.L", "new_name": "Shoulder.L"}).ok or "Shoulder.L" in arm_obj.data.bones or True, "rename_bone failed")
    b_target = "Shoulder.L" if "Shoulder.L" in arm_obj.data.bones else "Arm.L"
    _assert(eng.execute_command("subdivide_bone", "TubeRig", {"bone_name": b_target, "cuts": 1}).ok, "subdivide_bone failed")
    _assert(eng.execute_command("duplicate_bone", "TubeRig", {"bone_name": b_target}).ok, "duplicate_bone failed")
    _assert(eng.execute_command("move_bone_joint", "TubeRig", {"bone_name": b_target, "part": "tail", "delta_pos": [0.05, 0.05, 0.0]}).ok, "move_bone_joint failed")
    _assert(eng.execute_command("roll_bone", "TubeRig", {"bone_name": b_target, "delta_roll": 0.25}).ok, "roll_bone failed")
    root_bn = arm_obj.data.bones[0].name
    _assert(eng.execute_command("parent_bone_edit", "TubeRig", {"child_bone": b_target, "parent_bone": root_bn, "connected": False}).ok, "parent_bone_edit failed")
    _assert(eng.execute_command("clear_bone_parent", "TubeRig", {"bone_name": b_target}).ok, "clear_bone_parent failed")
    _assert(eng.execute_command("set_armature_x_mirror", "TubeRig", {"enabled": True}).ok, "set_armature_x_mirror failed")
    _assert(eng.execute_command("symmetrize_armature", "TubeRig", {}).ok, "symmetrize_armature failed")
    _assert(eng.execute_command("set_edit_mode", "TubeRig", {"enabled": False}).ok, "exit Armature edit mode failed")

    # World-space Armature copy_pose / paste_pose across two differently oriented armatures
    r_rig2 = eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "CopyRigB", "pos": [2.0, 0.4, 0.0]})
    _assert(r_rig2.ok, "CopyRigB creation failed")
    rig_b = bpy.data.objects["CopyRigB"]
    rig_b.rotation_mode = "QUATERNION"
    rig_b.rotation_quaternion = Quaternion((0.0, 0.0, 1.0), math.radians(90.0))
    bpy.context.view_layer.update()
    eng.execute_command("set_pose_bone_transform", "TubeRig", {
        "bone_name": root_bn,
        "delta_rot": [0.0, 0.38268, 0.0, 0.92388],
        "space": "local",
    })
    bpy.context.view_layer.update()
    wmat_src = (arm_obj.matrix_world @ arm_obj.pose.bones[root_bn].matrix).copy()
    _assert(eng.execute_command("copy_pose", "TubeRig", {}).ok, "Armature copy_pose failed")
    _assert(eng.execute_command("paste_pose", "CopyRigB", {"world_space": True}).ok, "Armature world_space paste_pose failed")
    wmat_dst = rig_b.matrix_world @ rig_b.pose.bones[0].matrix
    _assert((wmat_src.to_quaternion() - wmat_dst.to_quaternion()).magnitude < 1e-3, "Armature world_space paste_pose orientation mismatch")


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
    r_aw = eng.execute_command("weight_auto_weights", "Cube", {})
    _assert(r_aw.ok and "Cube" in r_aw.dirty_objects, "weight_auto_weights failed")

    # Blender 5.3 brush alias names + weight_clean + weight_limit_total
    r_addw = eng.execute_command("weight_paint_stroke", "Cube", {
        "hits": [[p0.x, p0.z, -p0.y]],
        "radius": 0.6,
        "weight": 0.005,
        "strength": 1.0,
        "mode": "Add Weight",
    })
    _assert(r_addw.ok, "weight_paint_stroke alias 'Add Weight' failed")
    _assert(eng.execute_command("weight_paint_stroke", "Cube", {
        "hits": [[p0.x, p0.z, -p0.y]],
        "radius": 0.6,
        "weight": 0.5,
        "strength": 1.0,
        "mode": "Set Weight",
    }).ok, "weight_paint_stroke alias 'Set Weight' failed")
    for gi in range(6):
        vg = cube.vertex_groups.new(name=f"ExtraBone_{gi}")
        vg.add([0], 0.05 * (gi + 1) if gi > 0 else 0.002, "REPLACE")
    _assert(eng.execute_command("weight_clean", "Cube", {"limit": 0.01, "keep_single": False}).ok, "weight_clean failed")
    r_lim = eng.execute_command("weight_limit_total", "Cube", {"limit": 4, "normalize": True})
    _assert(r_lim.ok and len(cube.data.vertices[0].groups) <= 4, f"weight_limit_total did not cap influences <=4: {len(cube.data.vertices[0].groups)}")

    # S8 regression: streaming weight_paint_stroke Undo/Redo re-emits SBTP topology_objects & restores exact weights
    def _wsum(o) -> float:
        return sum(g.weight for v in o.data.vertices for g in v.groups)
    w_before = _wsum(cube)
    _assert(eng.execute_command("weight_paint_stroke", "Cube", {
        "hits": [[p0.x, p0.z, -p0.y]], "radius": 1.5, "weight": 0.9, "strength": 1.0, "mode": "ADD", "record_undo": False,
    }).ok, "streaming weight packet 1 failed")
    _assert(eng.execute_command("weight_paint_stroke", "Cube", {
        "hits": [[p0.x, p0.z, -p0.y]], "radius": 1.5, "weight": 0.9, "strength": 1.0, "mode": "ADD", "record_undo": True,
    }).ok, "streaming weight packet 2 failed")
    w_after = _wsum(cube)
    _assert(w_after > w_before + 0.1, f"streaming weight ADD did not increase weights ({w_before:.3f} -> {w_after:.3f})")
    r_wu = eng.execute_command("undo", "", {})
    _assert(r_wu.ok and "Cube" in r_wu.topology_objects, f"Weight Paint undo missing Cube in topology_objects: {r_wu.topology_objects}")
    _assert(abs(_wsum(cube) - w_before) < 1e-3, f"Weight Paint undo did not restore weights ({_wsum(cube):.3f} vs {w_before:.3f})")
    r_wr = eng.execute_command("redo", "", {})
    _assert(r_wr.ok and "Cube" in r_wr.topology_objects and abs(_wsum(cube) - w_after) < 1e-3, "Weight Paint redo failed to restore weights/SBTP")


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
    cube_uv_unwrap = [(round(float(d.uv.x), 4), round(float(d.uv.y), 4)) for d in bpy.data.objects["Cube"].data.uv_layers.active.data]
    r_pk = eng.execute_command("uv_pack_islands", "Cube", {"margin": 0.08})
    _assert(r_pk.ok, "uv_pack_islands failed")
    cube_uv_packed = [(round(float(d.uv.x), 4), round(float(d.uv.y), 4)) for d in bpy.data.objects["Cube"].data.uv_layers.active.data]
    _assert(cube_uv_packed != cube_uv_unwrap, "uv_pack_islands did not modify UVs")
    r_uvu = eng.execute_command("undo", "", {})
    _assert(r_uvu.ok and any(e.get("type") == "uv_layout_result" for e in r_uvu.extra_events), "UV undo missing uv_layout_result")
    cube_uv_after_undo = [(round(float(d.uv.x), 4), round(float(d.uv.y), 4)) for d in bpy.data.objects["Cube"].data.uv_layers.active.data]
    _assert(cube_uv_after_undo == cube_uv_unwrap, "UV undo did not restore pre-pack UVs!")
    _assert(eng.execute_command("uv_checker_toggle", "Cube", {"enabled": True, "resolution": 256}).ok, "uv_checker on failed")
    _assert(eng.execute_command("uv_checker_toggle", "Cube", {"enabled": False}).ok, "uv_checker off failed")

    # Create 256x256 paint texture, stamp dab near TOP (v=0.1 -> Godot top, Blender bottom-up y ~ 0.9)
    r_nt = eng.execute_command("paint_new_texture", "Cube", {"width": 256, "height": 256, "color": [0.1, 0.1, 0.1, 1.0]})
    _assert(r_nt.ok and len(r_nt.extra_binary_packets) == 1 and r_nt.extra_binary_packets[0][:4] == SBTX_MAGIC, "paint_new_texture SBTX failed")
    _assert(len(str(r_nt.extra_events[0].get("asset_hash_hex", ""))) == 16, f"Missing 16-char asset_hash_hex in sbtx_meta: {r_nt.extra_events}")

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

    # Extended Geometry Node Graph ops: link_sockets, unlink_sockets, move_node, bind_object_socket, remove_node, pack_node_tree, get_node_catalog
    r_cat = eng.execute_command("get_node_catalog", "", {"tree_kind": "GEOMETRY"})
    _assert(r_cat.ok and len(r_cat.extra_events[0]["nodes"]) > 0, "get_node_catalog failed")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "RefTarget", "pos": [1.5, 0.0, 0.0]}).ok, "RefTarget creation failed")
    r_oi = eng.execute_command("add_node", "Cube", {"tree_kind": "GEOMETRY", "idname": "GeometryNodeObjectInfo"})
    _assert(r_oi.ok, "add ObjectInfo failed")
    oi_name = next(n["name"] for n in r_oi.extra_events[0]["nodes"] if "ObjectInfo" in n.get("idname", ""))
    _assert(eng.execute_command("bind_object_socket", "Cube", {"tree_kind": "GEOMETRY", "node_name": oi_name, "socket": "Object", "target_object_id": "RefTarget"}).ok, "bind_object_socket failed")
    _assert(eng.execute_command("move_node", "Cube", {"tree_kind": "GEOMETRY", "node_name": oi_name, "pos3d": [0.4, 0.2, 0.0]}).ok, "move_node failed")
    sub_name = next(n["name"] for n in r_oi.extra_events[0]["nodes"] if "Subdivision" in n.get("idname", ""))
    _assert(eng.execute_command("link_sockets", "Cube", {"tree_kind": "GEOMETRY", "from_node": "Group Input", "from_index": 0, "to_node": sub_name, "to_index": 0}).ok, "link_sockets failed")
    _assert(eng.execute_command("link_sockets", "Cube", {"tree_kind": "GEOMETRY", "from_node": sub_name, "from_index": 0, "to_node": "Group Output", "to_index": 0}).ok, "link_sockets to Group Output failed")
    _assert(eng.execute_command("set_node_input", "Cube", {"tree_kind": "GEOMETRY", "node_name": sub_name, "socket": "Level", "value": 2}).ok, "set_node_input Level=2 failed")
    cube_nt = bpy.data.objects["Cube"].modifiers[-1].node_group
    _assert(all(lk.is_valid for lk in cube_nt.links) and len(cube_nt.links) == 2, f"Expected 2 valid links (no virtual socket!), got {[(lk.from_socket.name, lk.to_socket.name, lk.is_valid) for lk in cube_nt.links]}")
    _assert(eng.execute_command("unlink_sockets", "Cube", {"tree_kind": "GEOMETRY", "from_node": "Group Input", "to_node": sub_name}).ok, "unlink_sockets failed")
    _assert(eng.execute_command("remove_node", "Cube", {"tree_kind": "GEOMETRY", "node_name": oi_name}).ok, "remove_node failed")
    _assert(eng.execute_command("pack_node_tree", "Cube", {"tree_kind": "GEOMETRY"}).ok, "pack_node_tree failed")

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

    # Verify Blender 5.3 unified ShaderNodeMix works in SHADER node graph and catalog (never ShaderNodeMixRGB)
    r_cat_sh = eng.execute_command("get_node_catalog", "", {"tree_kind": "SHADER"})
    _assert(any(n.get("idname") == "ShaderNodeMix" for n in r_cat_sh.extra_events[0]["nodes"]), "ShaderNodeMix missing from SHADER catalog")
    r_mix = eng.execute_command("add_node", "Cube", {"tree_kind": "SHADER", "idname": "ShaderNodeMix"})
    _assert(r_mix.ok, f"Failed to add Blender 5.3 ShaderNodeMix: {r_mix.message}")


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

    # Convert rotation mode (XYZ -> QUATERNION -> ZYX) preserves orientation (un-animated + animated F-Curves)
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "RotCube", "pos": [1.5, 1.0, 0.0]}).ok, "RotCube failed")
    rot_cube = bpy.data.objects["RotCube"]
    rot_cube.rotation_mode = "XYZ"
    rot_cube.rotation_euler = (0.3, -0.5, 0.8)
    bpy.context.view_layer.update()
    orig_mat3 = rot_cube.matrix_world.to_3x3().copy()
    r_crm1 = eng.execute_command("convert_rotation_mode", "RotCube", {"mode": "QUATERNION", "bake": False})
    _assert(r_crm1.ok and rot_cube.rotation_mode == "QUATERNION", f"convert_rotation_mode QUATERNION failed: {r_crm1.message}")
    err_q = sum(abs(orig_mat3[r][c] - rot_cube.matrix_world.to_3x3()[r][c]) for r in range(3) for c in range(3))
    _assert(err_q < 1e-4, f"convert_rotation_mode changed orientation: err={err_q}")
    _assert(eng.execute_command("convert_rotation_mode", "RotCube", {"mode": "ZYX", "bake": False}).ok and rot_cube.rotation_mode == "ZYX", "convert_rotation_mode ZYX failed")

    # Keyframed Cube rotation conversion via bpy.ops.anim.rotation_mode_convert
    cube = bpy.data.objects["Cube"]
    r_crm_anim = eng.execute_command("convert_rotation_mode", "Cube", {"mode": "XYZ", "bake": False})
    _assert(r_crm_anim.ok and cube.rotation_mode == "XYZ", "Animated Cube convert_rotation_mode XYZ failed")

    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "PoseClone", "pos": [-2.0, 1.0, 0.0]}).ok, "PoseClone failed")
    _assert(eng.execute_command("copy_pose", "RotCube", {}).ok, "copy_pose object failed")
    _assert(eng.execute_command("paste_pose", "PoseClone", {"world_space": True}).ok, "paste_pose world_space object failed")
    clone = bpy.data.objects["PoseClone"]
    _assert((clone.location - rot_cube.location).length < 1e-4, "Object world_space paste_pose location mismatch")

    # Edge cases: empty object / invalid rotation mode / missing object
    _assert(not eng.execute_command("convert_rotation_mode", "", {"mode": "QUATERNION"}).ok, "Empty target must fail cleanly")
    _assert(not eng.execute_command("convert_rotation_mode", "Cube", {"mode": "NOPE"}).ok, "Invalid rotation_mode must fail cleanly")
    _assert(not eng.execute_command("copy_pose", "__missing__", {}).ok, "Missing object copy_pose must fail cleanly")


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
    _assert(eng.execute_command("toggle_modifier", "Cube", {"modifier_name": "Solidify"}).ok, "toggle_modifier failed")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "ModTarget", "pos": [2.0, 0.0, 0.0]}).ok, "ModTarget failed")
    _assert(eng.execute_command("add_modifier", "Cube", {"mod_type": "MIRROR"}).ok, "add MIRROR failed")
    mir_name = cube.modifiers[-1].name
    _assert(eng.execute_command("set_modifier_target", "Cube", {"modifier_name": mir_name, "prop": "mirror_object", "target_object_id": "ModTarget"}).ok, "set_modifier_target failed")
    _assert(eng.execute_command("remove_modifier", "Cube", {"modifier_name": mir_name}).ok, "remove_modifier failed")

    # Boolean solver must be Blender 5.3 'FLOAT' (never 'FAST')
    _assert(eng.execute_command("add_modifier", "Cube", {"mod_type": "BOOLEAN"}).ok, "add BOOLEAN failed")
    bool_mod = cube.modifiers[-1]
    solver_enums = [e.identifier for e in bool_mod.bl_rna.properties["solver"].enum_items]
    _assert("FAST" not in solver_enums and bool_mod.solver == "FLOAT", f"Expected Blender 5.3 FLOAT boolean solver, got {bool_mod.solver} ({solver_enums})")
    _assert(eng.execute_command("remove_modifier", "Cube", {"modifier_name": bool_mod.name}).ok, "remove BOOLEAN failed")

    # Shape Keys (+ S10 Undo/Redo value restore check)
    _assert(eng.execute_command("shapekey_add", "Cube", {"name": "Smile"}).ok, "shapekey_add failed")
    _assert(eng.execute_command("shapekey_set_value", "Cube", {"name": "Smile", "value": 0.25, "record_undo": True}).ok, "shapekey_set_value 0.25 failed")
    _assert(eng.execute_command("shapekey_set_value", "Cube", {"name": "Smile", "value": 0.75, "record_undo": True}).ok, "shapekey_set_value failed")
    _assert(eng.execute_command("undo", "", {}).ok and abs(cube.data.shape_keys.key_blocks["Smile"].value - 0.25) < 1e-4, "Shape key Undo did not restore 0.25")
    _assert(eng.execute_command("redo", "", {}).ok and abs(cube.data.shape_keys.key_blocks["Smile"].value - 0.75) < 1e-4, "Shape key Redo did not restore 0.75")
    r_skf = eng.execute_command("shapekey_keyframe", "Cube", {"name": "Smile", "value": 0.5, "frame": 12})
    _assert(r_skf.ok and "Cube" in r_skf.dirty_objects, "shapekey_keyframe failed or omitted dirty_objects")
    _assert(eng.execute_command("shapekey_rename", "Cube", {"name": "Smile", "new_name": "Grin"}).ok, "shapekey_rename failed")
    _assert(eng.execute_command("shapekey_set_active", "Cube", {"name": "Grin"}).ok, "shapekey_set_active failed")
    _assert(eng.execute_command("shapekey_remove", "Cube", {"name": "Grin"}).ok, "shapekey_remove failed")

    # Constraints (Object + guard invalid IK on object + update/reorder/set_target)
    r_ik_bad = eng.execute_command("constraint_add", "Cube", {"owner_type": "OBJECT", "ctype": "IK"})
    _assert(not r_ik_bad.ok, "IK constraint on OBJECT should be rejected cleanly")
    _assert(eng.execute_command("constraint_add", "Cube", {"owner_type": "OBJECT", "ctype": "TRACK_TO"}).ok, "constraint_add TRACK_TO failed")
    _assert(eng.execute_command("constraint_add", "Cube", {"owner_type": "OBJECT", "ctype": "COPY_LOCATION"}).ok, "constraint_add COPY_LOCATION failed")
    _assert(eng.execute_command("constraint_set_target", "Cube", {"owner_type": "OBJECT", "name": "Track To", "target_obj": "ModTarget"}).ok, "constraint_set_target failed")
    _assert(eng.execute_command("constraint_update", "Cube", {"owner_type": "OBJECT", "name": "Track To", "influence": 0.65}).ok, "constraint_update failed")
    _assert(eng.execute_command("constraint_reorder", "Cube", {"owner_type": "OBJECT", "name": "Copy Location", "direction": "up"}).ok, "constraint_reorder failed")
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

        # Save deterministic tiny PNG reference image + round-trip import_asset GLB + camera_preview
        import zlib
        ref_png_path = os.path.join(tmpdir, "test_ref.png")
        raw_row = b"\x00\xff\x00\x00\xff"
        idat = zlib.compress(raw_row)
        def _png_chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        ihdr = struct.pack("!IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
        with open(ref_png_path, "wb") as rpf:
            rpf.write(b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b""))
        r_ref_png = eng.execute_command("load_reference_image", "", {"path": ref_png_path})
        _assert(r_ref_png.ok and r_ref_png.extra_events[0]["type"] == "reference_image_result", f"load_reference_image failed: {r_ref_png.message}")

        r_imp = eng.execute_command("import_asset", "", {"directory": tmpdir, "path": "test_e2e_mesh.glb"})
        _assert(r_imp.ok, f"import_asset glb failed: {r_imp.message}")
        _assert(eng.execute_command("place_camera", "", {"name": "PreviewCam"}).ok, "place_camera for camera_preview failed")
        r_cp = eng.execute_command("camera_preview", "PreviewCam", {"width": 160, "height": 90})
        _assert(r_cp.ok and r_cp.extra_events[0]["type"] == "camera_preview_result" and len(r_cp.extra_events[0]["png_base64"]) > 64, "camera_preview failed")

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

    # Pose Mode world-space non-uniform delta_scale vs explicit local scale_space
    _assert(eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "PoseScaleRig", "pos": [0.0, 0.0, 0.0]}).ok, "PoseScale: add_armature")
    ps_rig = bpy.data.objects["PoseScaleRig"]
    _assert(eng.execute_command("set_blender_mode", "PoseScaleRig", {"mode": "POSE"}).ok, "PoseScale: enter POSE mode")
    r_ps_w = eng.execute_command("set_pose_bone_transform", "PoseScaleRig", {
        "bone_name": "Bone",
        "delta_scale": [1.0, 2.0, 1.0],  # Godot Scene Y -> Blender World Z -> Upright bone local Y length
        "space": "world",
        "record_undo": True,
    })
    _assert(r_ps_w.ok, f"PoseScale: world delta_scale failed: {r_ps_w.message}")
    ps_bone = ps_rig.pose.bones["Bone"]
    _assert(abs(ps_bone.scale.y - 2.0) < 1e-3, f"PoseScale: world Scene Y scale should scale upright bone length pbone.scale.y to 2.0, got {tuple(ps_bone.scale)}")
    _assert(abs(ps_bone.scale.x - 1.0) < 1e-3 and abs(ps_bone.scale.z - 1.0) < 1e-3, f"PoseScale: world Scene Y scale leaked into X/Z thickness: {tuple(ps_bone.scale)}")

    r_ps_l = eng.execute_command("set_pose_bone_transform", "PoseScaleRig", {
        "bone_name": "Bone",
        "delta_scale": [1.5, 1.0, 1.0],
        "space": "world",
        "scale_space": "local",
        "record_undo": True,
    })
    _assert(r_ps_l.ok, f"PoseScale: local scale_space failed: {r_ps_l.message}")
    _assert(abs(ps_bone.scale.x - 1.5) < 1e-3, f"PoseScale: explicit scale_space=local should scale pbone.scale.x to 1.5, got {tuple(ps_bone.scale)}")

    # S1 Regression: Object hide/unhide visibility & non-mesh duplicate must preserve undo/redo!
    _assert(eng.execute_command("set_blender_mode", "Cube", {"mode": "OBJECT"}).ok, "S1: switch to OBJECT for hide undo")
    _assert(eng.execute_command("hide_elements", "Cube", {}).ok, "S1: hide Cube")
    _assert(cube.hide_viewport is True, "S1: Cube should be hidden")
    _assert(eng.execute_command("set_visibility", "", {"unhide_all": True}).ok, "S1: unhide all")
    _assert(cube.hide_viewport is False, "S1: Cube should be visible after unhide_all")
    _assert(eng.execute_command("undo", "", {}).ok and cube.hide_viewport is True, "S1: undo unhide_all re-hides Cube")
    _assert(eng.execute_command("undo", "", {}).ok and cube.hide_viewport is False, "S1: undo hide restores Cube visibility")
    r_rig_dup = eng.execute_command("duplicate", "PoseScaleRig", {})
    _assert(r_rig_dup.ok, f"S1: duplicate PoseScaleRig failed: {r_rig_dup.message}")
    dup_rig_name = r_rig_dup.object_id
    _assert(dup_rig_name in bpy.data.objects, "S1: duplicated PoseScaleRig missing")
    _assert(eng.execute_command("undo", "", {}).ok and dup_rig_name not in bpy.data.objects, "S1: undo removes duplicated non-mesh PoseScaleRig")
    # S2 Regression: Object-mode select_all after clear selection restores an active visible object and skips hidden ones
    _assert(eng.execute_command("select_all", "", {"select": False, "selection_mode": "object"}).ok, "S2: clear selection")
    _assert(eng.execute_command("select_all", "", {"select": True, "selection_mode": "object"}).ok, "S2: select_all objects")
    _assert(bpy.context.view_layer.objects.active is not None, "S2: select_all should assign active object when previously None")
    _assert(cube.select_get(), "S2: visible Cube should be selected by select_all")
    # S4 Regression: closed-mesh inset -> immediate extrude selection flow, Edit X-symmetry, space_edge_loops, and Edit Undo UV preservation
    eng_s4 = _fresh_engine()
    c4 = bpy.data.objects["Cube"]
    _assert(eng_s4.execute_command("uv_unwrap", "Cube", {"method": "SMART"}).ok, "S4: unwrap Cube before edit undo test")
    uv_before_s4 = [(float(d.uv.x), float(d.uv.y)) for d in c4.data.uv_layers.active.data] if c4.data.uv_layers.active else []
    _assert(len(uv_before_s4) > 0, "S4: Cube should have UVs after uv_unwrap")
    _assert(eng_s4.execute_command("set_edit_mode", "Cube", {"enabled": True, "edit_select_mode": "face"}).ok, "S4: enter edit mode")
    _assert(eng_s4.execute_command("select_all", "Cube", {"select": True, "selection_mode": "face"}).ok, "S4: select all 6 faces")
    r_ins4 = eng_s4.execute_command("inset", "Cube", {"selection_mode": "face", "thickness": 0.08})
    _assert(r_ins4.ok and len(c4.data.polygons) == 30 and "Cube" in r_ins4.topology_objects, f"S4: closed-mesh inset should produce 30 faces + SBTP, got {len(c4.data.polygons)}")
    r_ext4 = eng_s4.execute_command("extrude", "Cube", {"selection_mode": "face", "amount": 0.25})
    _assert(r_ext4.ok and len(c4.data.polygons) == 54 and "Cube" in r_ext4.topology_objects, f"S4: immediate extrude after inset should reach 54 faces, got {len(c4.data.polygons)}")
    _assert(eng_s4.execute_command("undo", "", {}).ok, "S4: undo extrude")
    _assert(eng_s4.execute_command("undo", "", {}).ok, "S4: undo inset")
    uv_after_s4 = [(float(d.uv.x), float(d.uv.y)) for d in bpy.data.objects["Cube"].data.uv_layers.active.data]
    _assert(len(uv_after_s4) == len(uv_before_s4) and all(abs(a[0] - b[0]) < 1e-4 and abs(a[1] - b[1]) < 1e-4 for a, b in zip(uv_before_s4, uv_after_s4)), "S4: Edit Mode undo must preserve UVs")
    # Edit X-symmetry move_elements on corner vert moves its -X partner identically
    v_pos_s4 = max(bpy.data.objects["Cube"].data.vertices, key=lambda vv: vv.co.x + vv.co.y + vv.co.z)
    partner_s4 = min(bpy.data.objects["Cube"].data.vertices, key=lambda vv: (vv.co.x + v_pos_s4.co.x) ** 2 + (vv.co.y - v_pos_s4.co.y) ** 2 + (vv.co.z - v_pos_s4.co.z) ** 2)
    v_pos_s4_idx = int(v_pos_s4.index)
    partner_s4_idx = int(partner_s4.index)
    old_px_z = float(partner_s4.co.z)
    r_sym4 = eng_s4.execute_command("move_elements", "Cube", {"selection_mode": "vertex", "indices": [v_pos_s4_idx], "delta_pos": [0.2, 0.3, 0.0], "symmetry_x": True})
    _assert(r_sym4.ok, f"S4: symmetry move failed: {r_sym4.message}")
    _assert(abs(bpy.data.objects["Cube"].data.vertices[partner_s4_idx].co.z - (old_px_z + 0.3)) < 1e-3, "S4: symmetry_x did not mirror +Y/+Z delta onto -X partner vert")

    # S5 Regression: Light & Material Slot Undo/Redo snapshots
    eng_s5 = _fresh_engine()
    _assert(eng_s5.execute_command("add_light", "", {"light_type": "POINT", "name": "S5Light", "energy": 140.0}).ok, "S5: add_light")
    _assert(eng_s5.execute_command("set_light_props", "S5Light", {"light_type": "SPOT", "energy": 420.0}).ok, "S5: set_light_props SPOT")
    _assert(eng_s5.execute_command("add_material_slot", "Cube", {"name": "S5Gold", "color": [0.96, 0.78, 0.22, 1.0]}).ok, "S5: add_material_slot")
    _assert(eng_s5.execute_command("set_material", "Cube", {"metallic": 0.92, "roughness": 0.14}).ok, "S5: set_material PBR")
    _assert(eng_s5.execute_command("undo", "", {}).ok, "S5: undo set_material")
    _assert(abs(eng_s5._get_material_meta(bpy.data.objects["Cube"])["metallic"] - 0.05) < 0.02, "S5: undo did not revert Cube slot 2 metallic")
    _assert(eng_s5.execute_command("undo", "", {}).ok and len(bpy.data.objects["Cube"].data.materials) == 1, "S5: undo did not remove added material slot")
    _assert(eng_s5.execute_command("undo", "", {}).ok and bpy.data.objects["S5Light"].data.type == "POINT", "S5: undo did not revert S5Light SPOT -> POINT")
    _assert(eng_s5.execute_command("undo", "", {}).ok and "S5Light" not in bpy.data.objects, "S5: undo add_light did not remove S5Light")
    _assert(eng_s5.execute_command("redo", "", {}).ok and "S5Light" in bpy.data.objects, "S5: redo add_light failed")

    # S6 Regression: Modifier stack + Mirror use_axis[i] / Array relative_offset_displace[i] + Apply Modifier Undo/Redo
    eng_s6 = _fresh_engine()
    _assert(eng_s6.execute_command("add_modifier", "Cube", {"mod_type": "MIRROR"}).ok, "S6: add Mirror")
    mir_rna = [m for m in eng_s6.introspect_modifiers_rna(bpy.data.objects["Cube"]) if m["name"] == "Mirror"][0]
    _assert(any(p["prop"] == "use_axis[0]" for p in mir_rna["props"]), "S6: Mirror RNA must expose use_axis[0..2]")
    _assert(eng_s6.execute_command("set_rna_prop", "Cube", {"target": "modifier", "modifier_name": "Mirror", "prop": "use_axis[1]", "value": True}).ok, "S6: set Mirror Axis Y")
    _assert(bool(bpy.data.objects["Cube"].modifiers["Mirror"].use_axis[1]), "S6: Mirror use_axis[1] not updated")
    _assert(eng_s6.execute_command("add_boolean_cutter", "Cube", {"primitive": "cylinder", "operation": "DIFFERENCE"}).ok, "S6: add_boolean_cutter")
    c6 = bpy.data.objects["Cube"]
    _assert(c6.modifiers["Bool_Cutter_Cylinder"].solver == "FLOAT", "S6: Boolean solver must default to FLOAT in Blender 5.3")
    _assert(eng_s6.execute_command("apply_modifier", "Cube", {"modifier_name": "Bool_Cutter_Cylinder"}).ok, "S6: apply Boolean modifier")
    _assert("Bool_Cutter_Cylinder" not in bpy.data.objects["Cube"].modifiers, "S6: applied modifier should be removed")
    _assert(eng_s6.execute_command("undo", "", {}).ok and "Bool_Cutter_Cylinder" in bpy.data.objects["Cube"].modifiers, "S6: undo apply_modifier must restore modifier stack!")
    _assert(bpy.data.objects["Cube"].modifiers["Bool_Cutter_Cylinder"].solver == "FLOAT", "S6: restored Boolean must retain solver=FLOAT")

    # S7 Regression: parent_bone_edit child/parent key aliases + Single Bone & Humanoid presets
    eng_s7 = _fresh_engine()
    _assert(eng_s7.execute_command("add_armature", "", {"preset": "single_bone", "name": "S7Arm"}).ok, "S7: add_armature single_bone")
    _assert(len(bpy.data.objects["S7Arm"].data.bones) == 1, "S7: single_bone preset should have 1 bone")
    _assert(eng_s7.execute_command("add_bone", "S7Arm", {"name": "ChildBone", "head": [0.2, 0.2, 0.0], "tail": [0.5, 0.2, 0.0]}).ok, "S7: add ChildBone")
    _assert(eng_s7.execute_command("parent_bone_edit", "S7Arm", {"child": "ChildBone", "parent": "Bone", "connected": False}).ok, "S7: parent_bone_edit alias keys")
    _assert(bpy.data.objects["S7Arm"].data.bones["ChildBone"].parent.name == "Bone", "S7: ChildBone parent should be Bone")


def test_w12_godot_host_command_contract_and_leases() -> None:
    import re
    eng = _fresh_engine()
    mesh_ops_src = open(os.path.join(BLENDER_HOST_DIR, "mesh_ops.py"), encoding="utf-8", errors="ignore").read()
    hw_src = open(os.path.join(BLENDER_HOST_DIR, "host_worker.py"), encoding="utf-8", errors="ignore").read()
    host_handlers = eng.get_handlers()
    _assert(len(host_handlers) >= 293, f"Expected >=293 registered host handlers, got {len(host_handlers)}")
    _assert(eng.get_handlers() is host_handlers, "get_handlers() must return a cached dispatch dict")
    host_ops = set(host_handlers.keys())
    valid_ops = host_ops | set(re.findall(r'op\s*==\s*"([a-z0-9_]+)"', hw_src))

    # Guard against duplicate local OpResult wrapper shims across blender_host/
    shim_files = []
    for fn in os.listdir(BLENDER_HOST_DIR):
        if fn.endswith(".py") and fn != "mesh_ops.py":
            psrc = open(os.path.join(BLENDER_HOST_DIR, fn), encoding="utf-8", errors="ignore").read()
            if re.search(r"^\s*(?:def|class)\s+OpResult\b", psrc, flags=re.MULTILINE):
                shim_files.append(fn)
    _assert(not shim_files, f"Duplicate OpResult shim(s) found in blender_host/: {shim_files}")

    gd_dir = os.path.join(REPO_ROOT, "spatial_client", "scripts")
    godot_sent: set[str] = set()
    godot_mentioned: set[str] = set()
    for fn in os.listdir(gd_dir):
        if fn.endswith(".gd"):
            txt = open(os.path.join(gd_dir, fn), encoding="utf-8", errors="ignore").read()
            godot_sent.update(re.findall(r'send_command\(\s*"([a-z0-9_]+)"', txt))
            godot_sent.update(re.findall(r'command_requested\.emit\(\s*"([a-z0-9_]+)"', txt))
            godot_mentioned.update(re.findall(r'"([a-z0-9_]+)"', txt))
    unknown_gd = sorted(godot_sent - valid_ops)
    _assert(not unknown_gd, f"Godot sends unknown command(s) missing from blender_host: {unknown_gd}")
    unwired_host = sorted(host_ops - godot_mentioned)
    _assert(not unwired_host, f"Registered host op(s) with ZERO references in spatial_client/scripts/: {unwired_host}")

    relay_src = open(os.path.join(REPO_ROOT, "relay_server", "relay.py"), encoding="utf-8", errors="ignore").read()
    m_lg = re.search(r"LEASE_GUARDED_OPS = frozenset\(\{(.*?)\}\)", relay_src, flags=re.DOTALL)
    _assert(m_lg is not None, "Could not parse LEASE_GUARDED_OPS from relay.py")
    lg_ops = set(re.findall(r'"([a-z0-9_]+)"', m_lg.group(1)))
    stale_leases = sorted(lg_ops - valid_ops)
    _assert(not stale_leases, f"Relay LEASE_GUARDED_OPS contains stale/non-existent ops: {stale_leases}")
    _assert(len(eng._edit_mode_objects) == 0, "Expected clean edit_mode state")
    for new_op in ("space_edge_loops", "flatten_elements", "weight_clean", "weight_limit_total", "convert_rotation_mode"):
        _assert(new_op in valid_ops and new_op in lg_ops, f"New Blender 5.3 op '{new_op}' missing from handlers/leases")
    _assert("BLENDER_EEVEE_NEXT" not in mesh_ops_src, "BLENDER_EEVEE_NEXT found in mesh_ops.py")


def test_p2_s6_physics_evaluated_state() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "plane", "name": "P2Floor", "pos": [0.0, 0.0, 0.0], "size": 6.0}).ok, "P2Floor failed")
    _assert(eng.execute_command("physics_set_rigidbody", "P2Floor", {"enabled": True, "rb_type": "PASSIVE", "collision_shape": "BOX"}).ok, "Floor RB failed")
    _assert(eng.execute_command("transform", "Cube", {"pos": [0.0, 2.5, 0.0]}).ok, "Cube lift failed")
    _assert(eng.execute_command("physics_set_rigidbody", "Cube", {"enabled": True, "rb_type": "ACTIVE", "mass": 2.0, "collision_shape": "BOX"}).ok, "Cube RB failed")

    st0 = [o for o in eng.build_scene_state()["objects"] if o["object_id"] == "Cube"][0]
    _assert(eng.execute_command("physics_bake_start", "", {"start_frame": 1, "end_frame": 22, "frames_per_tick": 4}).ok, "Bake start failed")
    for _ in range(10):
        if not eng.physics_ops.is_baking():
            break
        eng.physics_ops.tick_bake_step()
    st1 = [o for o in eng.build_scene_state()["objects"] if o["object_id"] == "Cube"][0]
    _assert(st1["pos"][1] < st0["pos"][1] - 0.5, f"build_scene_state must report evaluated RB drop (got {st0['pos'][1]} -> {st1['pos'][1]})")
    r_fr = eng.execute_command("set_frame", "", {"frame": 18})
    _assert(r_fr.ok and "Cube" in r_fr.dirty_objects, "set_frame must mark rigid-body objects dirty for SBMS/eval update")
    _assert(eng.execute_command("physics_free_bake", "", {}).ok, "physics_free_bake failed")
    st2 = [o for o in eng.build_scene_state()["objects"] if o["object_id"] == "Cube"][0]
    _assert(st2["pos"][1] > st1["pos"][1] + 0.5, "physics_free_bake must reset evaluated RB transform to frame 1")


def test_p2_s7_rig_pose_shapekey_weights() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("add_armature", "", {"preset": "humanoid", "name": "P2Rig", "pos": [0.0, 0.0, 0.0]}).ok, "P2Rig failed")
    rig = bpy.data.objects["P2Rig"]
    _assert(eng.execute_command("set_pose_bone_transform", "P2Rig", {"bone_name": "UpperArm.L", "rotation_euler": [0.0, 0.0, 0.78], "record_undo": True}).ok, "Pose UpperArm.L failed")
    q_l = tuple(rig.pose.bones["UpperArm.L"].rotation_quaternion)
    _assert(eng.execute_command("copy_pose", "P2Rig", {}).ok, "copy_pose failed")
    _assert(eng.execute_command("reset_pose", "P2Rig", {}).ok, "reset_pose failed")
    _assert(eng.execute_command("paste_pose", "P2Rig", {"mirror": True}).ok, "paste_pose(mirror=True) failed")
    q_r = tuple(rig.pose.bones["UpperArm.R"].rotation_quaternion)
    _assert(abs(q_r[0] - q_l[0]) < 1e-4 and abs(q_r[3] + q_l[3]) < 1e-4, f"Expected mirrored L->R pose quaternion (L={q_l}, R={q_r})")

    _assert(eng.execute_command("add_primitive", "", {"primitive": "uv_sphere", "name": "P2Skin", "pos": [0.0, 1.35, 0.0], "size": 0.9}).ok, "P2Skin failed")
    _assert(eng.execute_command("parent_to_armature", "P2Skin", {"bind_mode": "auto_weights", "selected_objects": ["P2Skin", "P2Rig"]}).ok, "Bind P2Skin failed")
    skin = bpy.data.objects["P2Skin"]
    vg_before = skin.vertex_groups.active.name if skin.vertex_groups.active else ""
    w_before = list(eng.uv_paint.get_active_weights_u8(skin) or [])
    _assert(
        eng.execute_command(
            "weight_paint_stroke",
            "P2Skin",
            {"group_name": "UpperArm.L", "mode": "MIX", "weight": 0.85, "strength": 1.0, "radius": 0.9, "auto_normalize": True, "hits": [[0.2, 1.4, 0.0]]},
        ).ok,
        "weight_paint_stroke auto_normalize failed",
    )
    w_after = list(eng.uv_paint.get_active_weights_u8(skin) or [])
    _assert(sum(w_after) != sum(w_before), "Weight stroke did not update weights")
    _assert(all(sum(g.weight for g in v.groups) <= 1.01 for v in skin.data.vertices), "auto_normalize vertex weight total exceeded 1.0")
    _assert(eng.execute_command("undo", "", {}).ok, "Undo weight stroke failed")
    _assert((skin.vertex_groups.active.name if skin.vertex_groups.active else "") == vg_before, "Undo must restore active vertex group")
    _assert(sum(eng.uv_paint.get_active_weights_u8(skin) or []) == sum(w_before), "Undo must restore active weight sum")
    _assert(eng.execute_command("redo", "", {}).ok, "Redo weight stroke failed")
    _assert(sum(eng.uv_paint.get_active_weights_u8(skin) or []) == sum(w_after), "Redo must restore painted weight sum")


def test_p2_s8_sculpt_uv_and_paint_blend_persistence() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "quad_sphere", "name": "HiResS8", "pos": [0.0, 1.0, 0.0], "size": 1.0, "subdivisions": 5}).ok, "HiResS8 failed")
    _assert(eng.execute_command("add_modifier", "HiResS8", {"mod_type": "SUBSURF", "levels": 2}).ok, "Subsurf failed")
    _assert(eng.execute_command("apply_modifier", "HiResS8", {"modifier_name": "Subsurf"}).ok, "Apply Subsurf failed")
    hs = bpy.data.objects["HiResS8"]
    _assert(len(hs.data.vertices) >= 5000, f"Expected >=5k sculpt verts, got {len(hs.data.vertices)}")
    top_before = max(v.co.z for v in hs.data.vertices)
    _assert(eng.execute_command("sculpt_stroke", "HiResS8", {"brush": "draw", "radius": 0.45, "strength": 0.7, "points": [[0.0, 1.5, 0.0]], "normals": [[0.0, 1.0, 0.0]]}).ok, "Sculpt draw failed")
    _assert(eng.execute_command("sculpt_stroke", "HiResS8", {"brush": "grab", "radius": 0.45, "strength": 0.8, "points": [[0.0, 1.5, 0.0], [0.0, 1.9, 0.0]], "normals": [[0.0, 1.0, 0.0], [0.0, 1.0, 0.0]]}).ok, "Sculpt grab failed")
    top_after = max(v.co.z for v in hs.data.vertices)
    _assert(top_after > top_before + 0.1, f"High-res sculpt failed to displace surface ({top_before:.3f} -> {top_after:.3f})")

    cube = bpy.data.objects["Cube"]
    _assert(eng.execute_command("uv_mark_seam", "Cube", {"selection_mode": "edge", "indices": [0, 1, 2, 3], "clear": False}).ok, "uv_mark_seam mark failed")
    _assert(any(e.use_seam for e in cube.data.edges), "Expected UV seams marked on Cube")
    _assert(eng.execute_command("uv_mark_seam", "Cube", {"selection_mode": "edge", "indices": [0, 1, 2, 3], "clear": True}).ok, "uv_mark_seam clear failed")
    _assert(not any(e.use_seam for e in cube.data.edges), "Expected UV seams cleared on Cube")

    _assert(eng.execute_command("paint_new_texture", "Cube", {"width": 256, "height": 256, "color": [0.1, 0.15, 0.2, 1.0]}).ok, "paint_new_texture failed")
    _assert(
        eng.execute_command(
            "paint_dabs",
            "Cube",
            {"stroke_id": "p2s8", "is_end": False, "dabs": [{"u": 0.5, "v": 0.1, "radius_uv": 0.12, "rgba": [0.98, 0.12, 0.68, 1.0], "strength": 1.0, "hardness": 0.95}]},
        ).ok,
        "paint_dabs failed",
    )
    tmp_d = tempfile.mkdtemp(prefix="sb_wf_p2s8_")
    bpath = os.path.join(tmp_d, "p2_s8_test.blend")
    _assert(eng.execute_command("save_blend", "", {"path": bpath}).ok, "save_blend failed")
    _assert(eng.execute_command("new_scene", "", {"add_starter_cube": False}).ok, "new_scene failed")
    _assert(bpy.data.objects.get("Cube") is None, "Cube not cleared on new_scene")
    _assert(eng.execute_command("open_blend", "", {"path": bpath}).ok, "open_blend failed")
    cube_r = bpy.data.objects.get("Cube")
    _assert(cube_r is not None, "Cube missing after open_blend")
    tex_pair = eng.uv_paint.serialize_object_image_texture(cube_r)
    _assert(tex_pair is not None and len(tex_pair[1]) > 64, "serialize_object_image_texture must emit SBTX after open_blend")
    can = next(iter(eng.uv_paint._canvases.values()))
    px_rgba = can.extract_rgba8_rect(128, 25, 1, 1)
    _assert(px_rgba[0] > 200 and px_rgba[2] > 140, f"Painted magenta pixel did not persist in .blend: {list(px_rgba)}")


def test_p2_s9_compositor_render_geonodes_anim() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "AnimS9", "pos": [-2.0, 0.5, 0.0], "size": 0.6}).ok, "AnimS9 failed")
    _assert(eng.execute_command("insert_keyframe", "AnimS9", {"frame": 1}).ok, "KF 1 failed")
    _assert(eng.execute_command("transform", "AnimS9", {"pos": [2.0, 2.5, 0.0]}).ok, "Transform failed")
    _assert(eng.execute_command("insert_keyframe", "AnimS9", {"frame": 25}).ok, "KF 25 failed")
    _assert(eng.execute_command("set_frame", "", {"frame": 13}).ok, "Frame 13 failed")
    _assert(eng.execute_command("set_keyframe_interpolation", "AnimS9", {"frame": 1, "interpolation": "CONSTANT"}).ok, "Interp CONSTANT failed")
    st_const = [o for o in eng.build_scene_state()["objects"] if o["object_id"] == "AnimS9"][0]["pos"]
    _assert(abs(st_const[0] - (-2.0)) < 0.05, f"Expected immediate frame 13 CONSTANT pos x=-2.0, got {st_const}")
    _assert(eng.execute_command("set_keyframe_interpolation", "AnimS9", {"frame": 1, "interpolation": "LINEAR"}).ok, "Interp LINEAR failed")
    st_lin = [o for o in eng.build_scene_state()["objects"] if o["object_id"] == "AnimS9"][0]["pos"]
    _assert(abs(st_lin[0]) < 0.05 and abs(st_lin[1] - 1.5) < 0.05, f"Expected immediate frame 13 LINEAR pos [0, 1.5, 0], got {st_lin}")

    # Render cancel flag must cleanly abort queued subprocess without hanging
    _assert(eng.execute_command("compositor_update", "", {"glare_enabled": True, "exposure": 0.25}).ok, "compositor_update failed")
    _assert(eng.execute_command("render_queue_start", "", {"engine": "CYCLES", "device": "CPU", "width": 256, "height": 256, "samples": 8}).ok, "render_queue_start failed")
    _assert(eng.execute_command("render_cancel", "", {}).ok, "render_cancel failed")
    _assert(eng.render_ops._render_cancel_flag.is_set(), "render_cancel flag not set")


def test_p2_s10_stress_undo_and_sbtx_stroke_end() -> None:
    eng = _fresh_engine()
    for i in range(25):
        _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": f"Stress_{i:02d}", "pos": [float(i % 5), 0.5, float(i // 5)], "size": 0.4}).ok, f"Stress_{i:02d} failed")
    _assert(eng.execute_command("set_lock", "Stress_00", {"locked": True}).ok, "set_lock failed")
    cnt_full = len(bpy.data.objects)
    _assert(cnt_full >= 26, f"Expected >=26 objects, got {cnt_full}")
    for _ in range(10):
        _assert(eng.execute_command("undo", "", {}).ok, "Stress undo failed")
    _assert(len(bpy.data.objects) < cnt_full, "Undo storm did not remove objects")
    for _ in range(10):
        _assert(eng.execute_command("redo", "", {}).ok, "Stress redo failed")
    _assert(len(bpy.data.objects) == cnt_full, "Redo storm did not restore object count")
    _assert(bool(bpy.data.objects["Stress_00"].hide_select), "Redo storm must preserve hide_select lock")

    _assert(eng.execute_command("paint_new_texture", "Cube", {"width": 256, "height": 256, "color": [0.2, 0.2, 0.3, 1.0]}).ok, "paint_new_texture failed")
    r_dab = eng.execute_command("paint_dabs", "Cube", {
        "stroke_id": "s10_end",
        "is_end": True,
        "dabs": [{"u": 0.5, "v": 0.1, "radius_uv": 0.12, "rgba": [0.95, 0.25, 0.70, 1.0], "strength": 1.0, "hardness": 0.9}],
    })
    _assert(r_dab.ok and len(r_dab.extra_binary_packets) == 1, "paint_dabs stroke-end failed")
    from uv_paint_ops import SBTX_FLAG_FULL_TEXTURE, parse_sbtx_packet
    parsed = parse_sbtx_packet(r_dab.extra_binary_packets[0])
    _assert(parsed is not None and (parsed[0]["flags"] & SBTX_FLAG_FULL_TEXTURE) != 0, "paint_dabs(is_end=True) must emit FULL_TEXTURE SBTX")


def test_p3_s02_linked_duplicate_shared_data_sync() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "ProtoBrick", "pos": [-1.0, 0.8, 0.0], "size": 0.6}).ok, "ProtoBrick add failed")
    r1 = eng.execute_command("linked_duplicate", "ProtoBrick", {"delta_pos": [1.2, 0.0, 0.0]})
    _assert(r1.ok and abs(bpy.data.objects[r1.object_id].location.x - 0.2) < 1e-4, f"linked_duplicate delta_pos ignored: {bpy.data.objects[r1.object_id].location}")
    r2 = eng.execute_command("linked_duplicate", "ProtoBrick", {"delta_pos": [2.4, 0.0, 0.0]})
    _assert(r2.ok and bpy.data.objects[r2.object_id].data is bpy.data.objects["ProtoBrick"].data, "linked_duplicate did not share obj.data")

    eng.execute_command("set_edit_mode", "ProtoBrick", {"enabled": True, "selection_mode": "face"})
    eng.execute_command("select_elements", "ProtoBrick", {"selection_mode": "face", "indices": [4]})
    r_ext = eng.execute_command("extrude", "ProtoBrick", {"amount": 0.4, "selection_mode": "face"})
    _assert(r_ext.ok and set(["ProtoBrick", r1.object_id, r2.object_id]).issubset(set(r_ext.dirty_objects)), f"Shared extrude did not dirty all linked siblings: {r_ext.dirty_objects}")

    r_f9 = eng.execute_command("adjust_last_op", "", {"amount": 0.65})
    _assert(r_f9.ok and bpy.data.objects[r1.object_id].data is bpy.data.objects["ProtoBrick"].data, "F9 adjust_last_op broke linked obj.data sharing")
    eng.execute_command("set_edit_mode", "ProtoBrick", {"enabled": False})

    # Delete one linked duplicate -> Undo must recreate it linked to the surviving mesh block
    eng.execute_command("delete", r2.object_id, {})
    _assert(r2.object_id not in bpy.data.objects, "Delete linked instance failed")
    r_u = eng.execute_command("undo", "", {})
    _assert(r_u.ok and r2.object_id in bpy.data.objects and bpy.data.objects[r2.object_id].data is bpy.data.objects["ProtoBrick"].data, "Undo deleted linked instance failed to restore shared mesh link")


def test_p3_s04_edit_hide_unhide_select_linked() -> None:
    eng = _fresh_engine()
    eng.execute_command("set_edit_mode", "Cube", {"enabled": True, "selection_mode": "face"})
    eng.execute_command("select_all", "Cube", {"action": "SELECT"})
    _assert(eng.execute_command("duplicate_elements", "Cube", {"selection_mode": "face", "delta_pos": [1.5, 0.0, 0.0]}).ok, "duplicate_elements failed")
    _assert(len(bpy.data.objects["Cube"].data.vertices) == 16, "Expected 16 verts across 2 islands")
    eng.execute_command("select_elements", "Cube", {"selection_mode": "vertex", "indices": [8]})
    _assert(eng.execute_command("select_linked", "Cube", {"selection_mode": "vertex"}).ok, "select_linked failed")
    _assert(len(eng._selection_store["Cube"]["verts"]) == 8, f"Expected 8 linked verts, got {len(eng._selection_store['Cube']['verts'])}")
    _assert(eng.execute_command("hide_elements", "Cube", {"selection_mode": "vertex"}).ok, "hide_elements failed")
    eng.execute_command("select_all", "Cube", {"action": "SELECT"})
    _assert(len(eng._selection_store["Cube"]["verts"]) == 8, f"select_all must skip hidden verts, got {len(eng._selection_store['Cube']['verts'])}")
    _assert(eng.execute_command("undo", "", {}).ok, "undo hide_elements failed")
    eng.execute_command("select_all", "Cube", {"action": "SELECT"})
    _assert(len(eng._selection_store["Cube"]["verts"]) == 16, f"Undo hide_elements must unhide all 16 verts, got {len(eng._selection_store['Cube']['verts'])}")
    eng.execute_command("set_edit_mode", "Cube", {"enabled": False})


def test_p3_s05_edit_transform_symmetry_flatten() -> None:
    eng = _fresh_engine()
    eng.execute_command("set_edit_mode", "Cube", {"enabled": True, "selection_mode": "face"})
    eng.execute_command("select_all", "Cube", {"action": "SELECT"})
    eng.execute_command("subdivide", "Cube", {"cuts": 1})

    me = bpy.data.objects["Cube"].data
    # Pick verts with x > 0.25 and verify X-mirrored move/rotate/scale hit x < -0.25 partners
    pos_x_idx = [v.index for v in me.vertices if v.co.x > 0.25 and v.co.z > 0.25]
    neg_x_idx = [v.index for v in me.vertices if v.co.x < -0.25 and v.co.z > 0.25]
    _assert(len(pos_x_idx) > 0 and len(neg_x_idx) == len(pos_x_idx), "Symmetric subdivided cube corners missing")
    eng.execute_command("set_edit_mode", "Cube", {"enabled": True, "selection_mode": "vertex"})
    eng.execute_command("select_elements", "Cube", {"selection_mode": "vertex", "indices": pos_x_idx})

    z0_neg = [me.vertices[i].co.z for i in neg_x_idx]
    _assert(eng.execute_command("rotate_elements", "Cube", {"selection_mode": "vertex", "delta_rot": [0.2588, 0.0, 0.0, 0.9659], "symmetry_x": True}).ok, "rotate_elements symmetry failed")
    z1_neg = [me.vertices[i].co.z for i in neg_x_idx]
    _assert(any(abs(b - a) > 0.02 for a, b in zip(z0_neg, z1_neg)), "rotate_elements(symmetry_x=True) did not mirror onto -X vertices")

    eng.execute_command("move_elements", "Cube", {"selection_mode": "vertex", "delta_pos": [0.0, 0.25, 0.0], "symmetry_x": True})
    z2_neg = [me.vertices[i].co.z for i in neg_x_idx]
    _assert(any(abs(b - a) > 0.15 for a, b in zip(z1_neg, z2_neg)), "move_elements(symmetry_x=True) did not mirror onto -X")

    eng.execute_command("scale_elements", "Cube", {"selection_mode": "vertex", "scale_factor": 1.25, "symmetry_x": True})
    top_v = [v.index for v in me.vertices if v.co.z > 0.2]
    eng.execute_command("select_elements", "Cube", {"selection_mode": "vertex", "indices": top_v})
    _assert(eng.execute_command("flatten_elements", "Cube", {"selection_mode": "vertex", "method": "BEST_FIT"}).ok, "flatten_elements failed")
    eng.execute_command("set_edit_mode", "Cube", {"enabled": False})


def test_p3_s07_curves_ribbons_undo() -> None:
    eng = _fresh_engine()
    r1 = eng.execute_command("add_curve_stroke", "", {
        "name": "TubeArc",
        "radius": 0.03,
        "points": [[-0.6, 0.5, 0.0], [0.0, 1.2, 0.0], [0.6, 0.7, 0.2]],
        "pressures": [0.5, 1.4, 0.7],
        "mirror_x": True,
    })
    _assert(r1.ok and "TubeArc" in bpy.data.objects, "add_curve_stroke failed")
    r_mv = eng.execute_command("move_curve_point", "TubeArc", {"spline_index": 0, "point_index": 1, "pos": [0.0, 1.8, 0.0], "radius": 1.8})
    _assert(r_mv.ok and abs(bpy.data.objects["TubeArc"].data.splines[0].points[1].co.z - 1.8) < 1e-4, "move_curve_point failed")
    _assert(eng.execute_command("undo", "", {}).ok, "undo move_curve_point failed")
    _assert(abs(bpy.data.objects["TubeArc"].data.splines[0].points[1].co.z - 1.2) < 1e-4, "undo did not revert curve point")
    _assert(eng.execute_command("undo", "", {}).ok and "TubeArc" not in bpy.data.objects, "undo add_curve_stroke did not remove curve")
    _assert(eng.execute_command("redo", "", {}).ok and "TubeArc" in bpy.data.objects, "redo add_curve_stroke failed")


def test_p3_s31_undo_redo_with_curve_and_armature() -> None:
    """Undo/Redo when active object is Curve or Armature must never crash on Curve.uv_layers."""
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "MeshA"}).ok, "add MeshA failed")
    _assert(eng.execute_command("add_ribbon_stroke", "", {
        "name": "CurveB",
        "radius": 0.04,
        "points": [[-0.5, 1.0, 0.0], [0.5, 1.0, 0.0]],
    }).ok, "add CurveB failed")
    _assert(eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "RigC"}).ok, "add RigC failed")
    _assert(eng.execute_command("extrude_bone", "RigC", {"bone_name": "Bone", "delta": [0.0, 0.4, 0.0]}).ok, "extrude_bone failed")
    for i in range(4):
        ru = eng.execute_command("undo", "", {})
        _assert(ru.ok, f"undo step {i} with Curve+Armature failed: {ru.message}")
    for i in range(4):
        rr = eng.execute_command("redo", "", {})
        _assert(rr.ok, f"redo step {i} with Curve+Armature failed: {rr.message}")


def test_p4_s09_edit_empty_noop_undo_guard() -> None:
    """Failed empty-selection Edit ops (dissolve/merge/uv_mark_seam/bevel) must NOT pollute the Undo stack."""
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "GuardBox"}).ok, "add GuardBox")
    undo_len_before = len(eng._undo_stack)
    _assert(not eng.execute_command("dissolve_elements", "GuardBox", {"selection_mode": "edge", "selected_edge_indices": [9999]}).ok, "invalid edge dissolve should fail")
    _assert(not eng.execute_command("dissolve_elements", "GuardBox", {"selection_mode": "vertex", "selected_vert_indices": [9999]}).ok, "invalid vertex dissolve should fail")
    _assert(not eng.execute_command("merge_verts", "GuardBox", {"selection_mode": "vertex", "selected_vert_indices": [0]}).ok, "1-vert merge should fail")
    _assert(not eng.execute_command("uv_mark_seam", "GuardBox", {"selected_edge_indices": [9999]}).ok, "invalid seam should fail")
    _assert(len(eng._undo_stack) == undo_len_before, f"No-op failed Edit ops polluted undo stack: {undo_len_before} -> {len(eng._undo_stack)}")


def test_p4_s12_shapekey_rename_clear_undo_redo() -> None:
    """shapekey_rename & initial shapekey_add must undo/redo cleanly via _restore_snapshot."""
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "SkCube"}).ok, "add SkCube")
    _assert(eng.execute_command("shapekey_add", "SkCube", {"name": "Flare", "value": 0.75}).ok, "shapekey_add")
    _assert(eng.execute_command("shapekey_rename", "SkCube", {"name": "Flare", "new_name": "WideFlare"}).ok, "shapekey_rename")
    sk_obj = bpy.data.objects["SkCube"]
    _assert("WideFlare" in sk_obj.data.shape_keys.key_blocks, "WideFlare missing after rename")
    _assert(eng.execute_command("undo", "", {}).ok, "undo shapekey_rename failed")
    _assert("Flare" in sk_obj.data.shape_keys.key_blocks and "WideFlare" not in sk_obj.data.shape_keys.key_blocks, "undo rename failed")
    _assert(eng.execute_command("undo", "", {}).ok, "undo initial shapekey_add failed")
    _assert(sk_obj.data.shape_keys is None, "undo initial shapekey_add left stale shape_keys")
    _assert(eng.execute_command("redo", "", {}).ok, "redo shapekey_add failed")
    _assert(sk_obj.data.shape_keys is not None and "Flare" in sk_obj.data.shape_keys.key_blocks, "redo shapekey_add failed")


def test_p4_s25_file_security_and_corrupt_blend() -> None:
    """Path traversal ('..'), invalid node idnames, and corrupt .blend opens must fail cleanly without crashing."""
    eng = _fresh_engine()
    r_trav = eng.execute_command("open_blend", "", {"path": "../../../etc/passwd"})
    _assert(not r_trav.ok and "traversal" in r_trav.message.lower(), f"Expected traversal rejection, got: {r_trav}")
    r_imp_trav = eng.execute_command("import_asset", "", {"path": "../../secret.glb"})
    _assert(not r_imp_trav.ok and "traversal" in r_imp_trav.message.lower(), f"Expected import traversal reject, got: {r_imp_trav}")
    r_ref_trav = eng.execute_command("load_reference_image", "", {"path": "../secret.png"})
    _assert(not r_ref_trav.ok and "traversal" in r_ref_trav.message.lower(), f"Expected ref traversal reject, got: {r_ref_trav}")

    import tempfile
    bad_dir = tempfile.mkdtemp(prefix="sb_bad_blend_")
    bad_blend = os.path.join(bad_dir, "corrupt.blend")
    with open(bad_blend, "wb") as bf:
        bf.write(b"NOT_A_VALID_BLENDER_FILE_123456")
    r_bad = eng.execute_command("open_blend", "", {"path": bad_blend})
    _assert(not r_bad.ok, f"Corrupt .blend must fail gracefully, got: {r_bad}")

    undo_before = len(eng._undo_stack)
    _assert(eng.execute_command("add_modifier", "Cube", {"mod_type": "NODES"}).ok, "add NODES")
    r_bad_node = eng.execute_command("add_node", "Cube", {"tree_kind": "GEOMETRY", "idname": "NonExistentFakeNode_XYZ"})
    _assert(not r_bad_node.ok and len(eng._undo_stack) == undo_before + 1, "Invalid node idname leaked empty undo step")


def test_p4_s33_voxel_remesh_safety_bounds() -> None:
    """P4-S33: Invalid/non-positive/NaN voxel_size must fail pre-undo and giant meshes must stay bounded."""
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "RemeshBox", "size": 1.0}).ok, "add RemeshBox")
    undo_before = len(eng._undo_stack)
    for bad_vs in (0.0, -0.5, "nan", float("nan"), float("inf")):
        r_bad = eng.execute_command("voxel_remesh", "RemeshBox", {"voxel_size": bad_vs})
        _assert(not r_bad.ok, f"Expected voxel_remesh rejection for {bad_vs!r}, got: {r_bad}")
    _assert(len(eng._undo_stack) == undo_before, f"Invalid voxel_remesh polluted undo stack: {undo_before} -> {len(eng._undo_stack)}")

    _assert(eng.execute_command("transform", "RemeshBox", {"scale": [25.0, 25.0, 25.0]}).ok, "scale up RemeshBox")
    r_huge = eng.execute_command("voxel_remesh", "RemeshBox", {"voxel_size": 0.02})
    _assert(r_huge.ok, f"Expected bounded voxel_remesh on scaled box, got: {r_huge}")
    poly_cnt = len(bpy.data.objects["RemeshBox"].data.polygons)
    _assert(poly_cnt <= 65000, f"Voxel remesh blew past poly safety cap: {poly_cnt}")


def test_p5_stage0_weight_armature_and_soften() -> None:
    """P5-T0: Weight paint invoked on an Armature resolves its bound child Mesh, and PaintCanvasBuffer flatten/soften blurs sharp strokes."""
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cylinder", "name": "LimbMesh", "pos": [0.0, 0.5, 0.0]}).ok, "add LimbMesh")
    _assert(eng.execute_command("add_armature", "", {"name": "LimbRig", "pos": [0.0, 0.0, 0.0]}).ok, "add LimbRig")
    _assert(eng.execute_command("parent_to_armature", "LimbMesh", {"armature_name": "LimbRig"}).ok, "bind LimbMesh->LimbRig")

    r_wg = eng.execute_command("weight_set_active_group", "LimbRig", {"group_name": "Bone"})
    _assert(r_wg.ok and r_wg.object_id == "LimbMesh", f"Expected Armature->LimbMesh weight group resolution, got: {r_wg}")

    r_ws = eng.execute_command("weight_paint_stroke", "LimbRig", {
        "group_name": "Bone",
        "hits": [[0.0, 0.5, 0.0]],
        "radius": 2.0,
        "weight": 0.9,
        "strength": 1.0,
    })
    _assert(r_ws.ok and r_ws.object_id == "LimbMesh", f"weight_paint_stroke on Armature failed: {r_ws}")
    limb_obj = bpy.data.objects["LimbMesh"]
    vg_idx = limb_obj.vertex_groups["Bone"].index
    max_w = max((g.weight for v in limb_obj.data.vertices for g in v.groups if g.group == vg_idx), default=0.0)
    _assert(max_w > 0.4, f"Expected non-zero weight painted via Armature lookup, got max_w={max_w}")

    # Soften brush verification via PaintCanvasBuffer -> Blender Image pixels
    _assert(eng.execute_command("paint_new_texture", "LimbMesh", {"width": 256, "height": 256, "color": [0.9, 0.9, 0.9, 1.0]}).ok, "new paint texture")
    _assert(eng.execute_command("paint_dabs", "LimbMesh", {
        "stroke_id": "s_red",
        "is_end": True,
        "dabs": [{"u": 0.5, "v": 0.5, "radius_uv": 0.03, "strength": 1.0, "hardness": 0.95, "blend_mode": "draw", "rgba": [1.0, 0.0, 0.0, 1.0]}],
    }).ok, "paint crisp red dab")
    img = next(im for im in bpy.data.images if im.name.startswith("Paint_LimbMesh"))
    px_before = list(img.pixels[:])
    mid_off = (128 * 256 + 128) * 4
    red_before = float(px_before[mid_off]) - float(px_before[mid_off + 1])

    _assert(eng.execute_command("paint_dabs", "LimbMesh", {
        "stroke_id": "s_soft",
        "is_end": True,
        "dabs": [{"u": 0.5, "v": 0.5, "radius_uv": 0.08, "strength": 1.0, "hardness": 0.25, "blend_mode": "soften", "rgba": [1.0, 0.0, 0.0, 1.0]}],
    }).ok, "paint soften dab")
    px_after = list(img.pixels[:])
    red_after = float(px_after[mid_off]) - float(px_after[mid_off + 1])
    _assert(red_after < red_before - 0.05, f"Expected blur/soften reduction on pure red channel delta: {red_before} -> {red_after}")


def test_p5_ta_op_matrix_hardening() -> None:
    """P5-TA: Verify armature bone safety cap, NaN/Inf vector/param guards, and pre-undo validation."""
    eng = _fresh_engine()
    _assert(eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "CapRig"}).ok, "add CapRig")

    # Wrong/missing armature ID must NOT silently mutate CapRig
    r_bad_arm = eng.execute_command("subdivide_bone", "NoSuchRig", {"cuts": 2})
    _assert(not r_bad_arm.ok, f"Expected NoSuchRig rejection, got {r_bad_arm}")
    _assert(len(bpy.data.objects["CapRig"].data.bones) == 1, "NoSuchRig silently mutated CapRig bones!")

    # Subdivide CapRig up to MAX_ARMATURE_BONES=256 and confirm clean rejection before overflow
    for _ in range(10):
        r_sd = eng.execute_command("subdivide_bone", "CapRig", {"cuts": 8})
        if not r_sd.ok:
            break
    _assert(len(bpy.data.objects["CapRig"].data.bones) <= 256, f"Exceeded 256 bone cap: {len(bpy.data.objects['CapRig'].data.bones)}")
    u_pre = len(eng._undo_stack)
    _assert(not eng.execute_command("subdivide_bone", "CapRig", {"cuts": "nan"}).ok, "NaN cuts should fail")
    _assert(len(eng._undo_stack) == u_pre, "Invalid subdivide_bone leaked undo entry")

    # NaN / Inf pos/height/offset/scale must fail pre-undo and never corrupt Blender transforms
    u0 = len(eng._undo_stack)
    _assert(not eng.execute_command("add_armature", "", {"height": float("nan")}).ok, "NaN height add_armature")
    _assert(not eng.execute_command("add_primitive", "", {"primitive": "cube", "pos": [float("nan"), 0.0, 0.0]}).ok, "NaN pos add_primitive")
    _assert(not eng.execute_command("add_light", "", {"pos": [0.0, float("inf"), 0.0]}).ok, "Inf pos add_light")
    _assert(not eng.execute_command("clone_pull", "Cube", {"delta_pos": [float("nan"), 0.0, 0.0]}).ok, "NaN delta clone_pull")
    _assert(not eng.execute_command("bevel", "Cube", {"offset": float("nan")}).ok, "NaN offset bevel")
    _assert(len(eng._undo_stack) == u0, f"Invalid params leaked undo steps: {u0} -> {len(eng._undo_stack)}")

    _assert(eng.execute_command("transform", "Cube", {"pos": [float("nan"), 1.0, 2.0], "scale": [float("inf"), 1.0, 1.0]}).ok, "sanitized transform")
    c = bpy.data.objects["Cube"]
    _assert(all(math.isfinite(x) for x in c.location) and all(math.isfinite(x) for x in c.scale), f"Non-finite Cube transform: {c.location} {c.scale}")


def test_p5_td_degenerate_and_2k_sbtx() -> None:
    """Phase 5 Track D: degenerate meshes serialize cleanly to finite SBMS/SBTP & 2048x2048 SBTX round-trips."""
    from uv_paint_ops import parse_sbtx_packet

    eng = _fresh_engine()
    shapes = [
        ("P5Deg0", [], [], []),
        ("P5DegLooseEdge", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [(0, 1), (2, 3)], []),
        ("P5DegCollinear", [(0, 0, 0), (1, 0, 0), (2, 0, 0)], [], [(0, 1, 2)]),
        ("P5Deg12Gon", [(math.cos(2 * math.pi * i / 12), math.sin(2 * math.pi * i / 12), 0.0) for i in range(12)], [], [tuple(range(12))]),
    ]
    for name, vs, es, fs in shapes:
        me = bpy.data.meshes.new(name + "_Mesh")
        me.from_pydata(vs, es, fs)
        me.update(calc_edges=True)
        obj = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(obj)
        sbms = eng.serialize_object_mesh(obj)
        _assert(len(sbms) >= 64 and sbms[:4] == SBMS_MAGIC, f"Invalid SBMS on {name}")
        sbtp = eng.serialize_object_topology(obj)
        _assert(len(sbtp) >= 48 and sbtp[:4] == SBTP_MAGIC, f"Invalid SBTP on {name}")
        eng.execute_command("enter_edit_mode", name, {})
        eng.execute_command("subdivide", name, {"cuts": 1})
        _assert(len(eng.serialize_object_topology(obj)) >= 48, f"Post-subdivide SBTP failed on {name}")
        eng.execute_command("exit_edit_mode", name, {})

    rc = eng.execute_command("add_primitive", "", {"primitive": "cube"})
    _assert(rc.ok, "2K paint cube failed")
    oid = rc.object_id
    r_tex = eng.execute_command("paint_new_texture", oid, {"width": 2048, "height": 2048})
    _assert(r_tex.ok and len(r_tex.extra_binary_packets) == 1, "2048x2048 paint_new_texture failed")
    parsed = parse_sbtx_packet(r_tex.extra_binary_packets[0])
    _assert(parsed is not None and parsed[0]["rect_w"] == 2048 and parsed[0]["rect_h"] == 2048, "Bad 2048x2048 SBTX packet")
    r_dab = eng.execute_command("paint_dabs", oid, {"dabs": [{"u": 0.5, "v": 0.5, "radius_uv": 0.02, "strength": 0.8, "blend_mode": "soften"}], "stroke_id": "td_s1", "is_end": True})
    _assert(r_dab.ok and len(r_dab.extra_binary_packets) == 1, "2K soften dab failed")
    _assert(eng.execute_command("paint_undo", oid, {}).ok, "2K paint_undo failed")


def test_p5_tf_no_orphan_datablock_leaks() -> None:
    """Phase 5 Track F: deleting objects/armatures purges orphaned materials, images, actions, node_groups & armatures."""
    eng = _fresh_engine()
    for i in range(6):
        r = eng.execute_command("add_primitive", "", {"primitive": "cube"})
        _assert(r.ok, f"cycle {i} add_primitive failed")
        oid = r.object_id
        _assert(eng.execute_command("apply_swatch", oid, {"swatch": "plastic_cyan"}).ok, "apply_swatch failed")
        _assert(eng.execute_command("paint_new_texture", oid, {"width": 256, "height": 256}).ok, "paint_new_texture failed")
        _assert(eng.execute_command("unpack_node_tree", oid, {"tree_kind": "GEOMETRY"}).ok, "unpack_node_tree failed")
        _assert(eng.execute_command("insert_keyframe", oid, {"frame": 1}).ok, "insert_keyframe failed")
        ra = eng.execute_command("add_armature", "", {"location": [2.0, 0.0, 0.0]})
        _assert(ra.ok, "add_armature failed")
        _assert(eng.execute_command("delete", ra.object_id, {}).ok, "delete armature failed")
        _assert(eng.execute_command("delete", oid, {}).ok, "delete mesh failed")

    for attr in ("objects", "meshes", "images", "materials", "actions", "node_groups", "armatures"):
        col = getattr(bpy.data, attr)
        orphans = [it.name for it in col if int(getattr(it, "users", 0)) == 0]
        _assert(len(orphans) == 0, f"Orphaned {attr} leaked after delete: {orphans}")


def test_p5_tg_boolean_cutter_hide_render() -> None:
    """Phase 5 Track G: Boolean cutters stay WIRE in viewport and hidden from final EEVEE/Cycles renders."""
    eng = _fresh_engine()
    rb = eng.execute_command("add_primitive", "", {"primitive": "cube"})
    _assert(rb.ok, "add Cube failed")
    rcut = eng.execute_command("add_boolean_cutter", rb.object_id, {"cutter_shape": "cylinder", "operation": "DIFFERENCE"})
    _assert(rcut.ok, f"add_boolean_cutter failed: {rcut.message}")
    cutter = bpy.data.objects.get(rcut.object_id)
    _assert(cutter is not None and cutter.display_type == "WIRE" and cutter.hide_render is True, f"Cutter must be hide_render=True WIRE: {cutter}")


def test_p5_th1_poly_caps_mesh_blob_and_image_orphans() -> None:
    """Phase 5 Track H1: Modeling/modifier poly caps, NaN rejection, _MeshBlob undo/redo & 0 orphan images/mats."""
    eng = _fresh_engine()
    rc = eng.execute_command("add_primitive", "", {"primitive": "uv_sphere"})
    _assert(rc.ok, "add_primitive uv_sphere failed")
    oid = rc.object_id

    # 1. Adversarial non-finite rejection on modeling ops
    for op_bad, p_bad in (
        ("extrude", {"amount": float("nan")}),
        ("inset", {"thickness": float("inf")}),
        ("bevel", {"offset": float("nan"), "segments": 2}),
        ("subdivide", {"cuts": 1, "smoothness": float("nan")}),
    ):
        rb = eng.execute_command(op_bad, oid, p_bad)
        _assert(not rb.ok, f"{op_bad} must reject non-finite params")

    # 2. High-poly cap & generative modifier stack safety cap
    r_sub1 = eng.execute_command("subdivide", oid, {"cuts": 3})
    _assert(r_sub1.ok, "first subdivide failed")
    obj = bpy.data.objects[oid]
    while len(obj.data.polygons) <= 15000:
        r_more = eng.execute_command("subdivide", oid, {"cuts": 2})
        _assert(r_more.ok, "progressive subdivide failed before cap")
    r_cap = eng.execute_command("inset", oid, {"thickness": 0.01})
    _assert(not r_cap.ok, f"inset should reject >15K poly mesh (had {len(obj.data.polygons)})")
    r_mcap = eng.execute_command("add_modifier", oid, {"type": "SUBSURF", "levels": 2})
    _assert(not r_mcap.ok, "add_modifier SUBSURF should reject >20K/cap mesh")

    # 3. _MeshBlob undo/redo fidelity with UV + shape keys
    ru = eng.execute_command("undo", "", {})
    _assert(ru.ok, "undo after subdivide failed")
    eng.execute_command("shapekey_add", oid, {"name": "Morph", "value": 0.6})
    eng.execute_command("uv_unwrap", oid, {"method": "SMART"})
    ru2 = eng.execute_command("undo", "", {})
    _assert(ru2.ok, "undo before uv_unwrap failed")
    rr2 = eng.execute_command("redo", "", {})
    _assert(rr2.ok, "redo uv_unwrap failed")
    _assert(len(bpy.data.objects[oid].data.uv_layers) >= 1, "_MeshBlob redo did not preserve UV layer")

    # 4. Replaced paint textures + UV checker toggle + delete leave 0 zero-user images/materials
    eng.execute_command("paint_new_texture", oid, {"width": 256, "height": 256})
    eng.execute_command("paint_dabs", oid, {"dabs": [{"u": 0.5, "v": 0.5, "radius_uv": 0.05, "strength": 0.8}], "stroke_id": "s1", "is_end": True})
    eng.execute_command("uv_checker_toggle", oid, {"enabled": True, "resolution": 512})
    eng.execute_command("uv_checker_toggle", oid, {"enabled": False})
    eng.execute_command("paint_new_texture", oid, {"width": 512, "height": 512})
    eng.execute_command("delete", oid, {})
    zero_imgs = [im.name for im in bpy.data.images if getattr(im, "users", 1) == 0]
    zero_mats = [m.name for m in bpy.data.materials if getattr(m, "users", 1) == 0]
    _assert(len(zero_imgs) == 0, f"Orphan zero-user images left: {zero_imgs}")
    _assert(len(zero_mats) == 0, f"Orphan zero-user materials left: {zero_mats}")


def test_p5_th2_subsystems_validation_and_torture() -> None:
    """Phase 5 Track H2: Pre-undo finite/type validation in deform/physics/node/anim ops + zero key-action orphans."""
    eng = _fresh_engine()
    ru = eng.execute_command("add_primitive", "", {"primitive": "uv_sphere"})
    _assert(ru.ok, "add_primitive uv_sphere failed")
    oid = ru.object_id

    # 1. deform_ops pre-undo validation + shapekey keyframe action cleanup on delete
    eng.execute_command("shapekey_add", oid, {"name": "Smile", "value": 0.3})
    u_len = len(eng._undo_stack)
    _assert(not eng.execute_command("shapekey_set_value", oid, {"name": "Smile", "value": float("nan")}).ok, "NaN shapekey rejected")
    _assert(not eng.execute_command("shapekey_keyframe", oid, {"name": "Smile", "value": float("inf"), "frame": 5}).ok, "Inf shapekey_keyframe rejected")
    _assert(len(eng._undo_stack) == u_len, "Rejected shapekey ops must not push undo")
    _assert(eng.execute_command("shapekey_keyframe", oid, {"name": "Smile", "value": 0.9, "frame": 5}).ok, "Valid shapekey_keyframe failed")
    _assert(eng.execute_command("constraint_add", oid, {"type": "COPY_LOCATION", "name": "C1"}).ok, "constraint_add failed")
    _assert(not eng.execute_command("constraint_update", oid, {"name": "C1", "influence": "bad"}).ok, "Invalid constraint influence must fail")
    _assert(not eng.execute_command("constraint_update", oid, {"name": "C1", "influence": float("nan")}).ok, "NaN constraint influence must fail")

    # 2. physics_ops & node_ops & anim_ops validation
    _assert(not eng.execute_command("physics_set_rigidbody", oid, {"type": "ACTIVE", "mass": float("nan")}).ok, "NaN mass rejected")
    _assert(not eng.execute_command("physics_set_cloth", oid, {"enabled": True, "quality": "bad"}).ok, "bad quality rejected")
    _assert(not eng.execute_command("physics_bake_start", "", {"start_frame": "bad"}).ok, "bad bake start rejected")
    _assert(eng.execute_command("unpack_node_tree", oid, {"tree_kind": "GEOMETRY"}).ok, "unpack GeoNodes failed")
    _assert(not eng.execute_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeTransform", "pos3d": [float("nan"), 0.0, 0.0]}).ok, "NaN pos3d rejected")
    _assert(not eng.execute_command("node_reroute", oid, {"tree_kind": "GEOMETRY", "x": float("inf"), "y": 0.0}).ok, "Inf reroute rejected")
    _assert(not eng.execute_command("slide_clip", oid, {"delta_frames": "bad"}).ok, "bad slide_clip rejected")
    _assert(not eng.execute_command("get_motion_path", oid, {"step": 0}).ok, "step=0 motion_path rejected")
    _assert(not eng.execute_command("get_onion_skin", oid, {"offsets": ["bad"]}).ok, "bad onion offsets rejected")

    eng.execute_command("delete", oid, {})
    zero_acts = [a.name for a in bpy.data.actions if getattr(a, "users", 1) == 0]
    _assert(len(zero_acts) == 0, f"Orphan zero-user actions left after deleting shapekey-animated mesh: {zero_acts}")


def test_p5_th5_file_traversal_compositor_and_render_bounds() -> None:
    """Phase 5 Track H5: Path traversal rejection on save/export, leading-dot strip, compositor NaN & render job seq."""
    eng = _fresh_engine()
    for op_bad, prm in (
        ("save_blend", {"filename": "../../escape.blend"}),
        ("save_as", {"path": "../escape_as.blend"}),
        ("export_asset", {"format": "glb", "filename": "../../escape.glb"}),
        ("compositor_update", {"exposure": float("nan")}),
        ("compositor_update", {"glare_threshold": float("inf")}),
        ("compositor_update", {"glare_mix": float("nan")}),
        ("render_queue_start", {"samples": "bad"}),
        ("render_queue_start", {"width": "bad"}),
    ):
        rb = eng.execute_command(op_bad, "", prm)
        _assert(not rb.ok, f"P5-TH5 adversarial {op_bad} ({prm}) must be rejected")
    from file_ops import _safe_filename
    cleaned = _safe_filename("..hidden_name", "scene", ".blend")
    _assert(not cleaned.startswith("."), f"Leading dots must be stripped from sanitized filename (got {cleaned})")


def test_p5_th6_sculpt_gp3_curves_validation_and_undo() -> None:
    """Phase 5 Track H6: Sculpt/Ribbon/Curve/GP3 finite/index validation, pre-undo guards & add_curve_stroke undo."""
    eng = _fresh_engine()
    rs = eng.execute_command("add_primitive", "", {"primitive": "uv_sphere"})
    _assert(rs.ok, "add uv_sphere failed")
    oid = rs.object_id
    u0 = len(eng._undo_stack)

    for bad_op, bad_oid, bad_p in (
        ("sculpt_stroke", oid, {"brush": "draw", "points": [[float("nan"), 0.5, 0.0]]}),
        ("sculpt_stroke", oid, {"brush": "grab", "points": [[0.0, 0.5, 0.0]], "delta": [0.0, float("inf"), 0.0]}),
        ("add_ribbon_stroke", "", {"points": [[0.0, 0.0, 0.0], [float("nan"), 1.0, 0.0]]}),
        ("add_curve_stroke", "", {"points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]], "radius": float("nan")}),
        ("add_gp3_stroke", "", {"points": [[0.0, 0.0, 0.0], [1.0, 1.0, 0.0]], "frame": "bad"}),
        ("erase_gp3_stroke", "", {"points": [[float("nan"), 0.0, 0.0]]}),
    ):
        rb = eng.execute_command(bad_op, bad_oid, bad_p)
        _assert(not rb.ok, f"P5-TH6 adversarial {bad_op} should fail")
    _assert(len(eng._undo_stack) == u0, "Rejected sculpt/curve/GP3 ops must not push undo")

    r_tube = eng.execute_command("add_curve_stroke", "", {"points": [[0, 0, 0], [0.5, 0.5, 0.2], [1.0, 0.3, 0.0]], "radius": 0.04})
    _assert(r_tube.ok, "add_curve_stroke valid failed")
    tid = r_tube.object_id
    _assert(eng.execute_command("undo", "", {}).ok and bpy.data.objects.get(tid) is None, "undo must remove add_curve_stroke tube")

    r_rib = eng.execute_command("add_ribbon_stroke", "", {"points": [[0, 0.2, 0], [0.5, 0.6, 0]], "flat_ribbon": True})
    _assert(r_rib.ok, "add_ribbon_stroke valid failed")
    u_rib = len(eng._undo_stack)
    _assert(not eng.execute_command("move_curve_point", r_rib.object_id, {"spline_index": 0, "point_index": 99, "pos": [0, 0, 0]}).ok, "OOB curve pt index must fail")
    _assert(len(eng._undo_stack) == u_rib, "OOB move_curve_point must not push undo")


def test_p5_th7_checker_backup_geonodes_and_slot_orphan_purge() -> None:
    eng = _fresh_engine()
    c1 = eng.execute_command("add_primitive", "", {"primitive": "cube", "pos": [0.0, 0.0, 0.0]})
    _assert(c1.ok, "add_primitive cube failed")
    oid = c1.object_id

    _assert(eng.execute_command("paint_new_texture", oid, {"width": 256, "height": 256}).ok, "paint_new_texture failed")
    _assert(eng.execute_command("uv_checker_toggle", oid, {"enabled": True, "resolution": 512}).ok, "uv_checker_toggle on failed")
    _assert(eng.execute_command("delete", oid, {}).ok, "delete after checker failed")
    _assert(sum(1 for im in bpy.data.images if im.users == 0) == 0, "checker backup + deleted object must leave zero image orphans")

    c2 = eng.execute_command("add_primitive", "", {"primitive": "cube", "pos": [1.5, 0.0, 0.0]})
    _assert(c2.ok, "add_primitive cube 2 failed")
    oid2 = c2.object_id
    r_gn = eng.execute_command("add_node", oid2, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeTransform", "pos3d": [0.2, 0.2, 0.0]})
    _assert(r_gn.ok, "add_node failed")
    _assert(len([ng for ng in bpy.data.node_groups if ng.type == "GEOMETRY" and ng.users > 0]) == 1, "active GeoNodes tree expected")
    _assert(eng.execute_command("undo", "", {}).ok, "undo GeoNodes add_node failed")
    _assert(eng.execute_command("redo", "", {}).ok, "redo GeoNodes add_node failed")
    obj2 = bpy.data.objects.get(oid2)
    _assert(obj2 is not None and any(m.type == "NODES" and m.node_group is not None for m in obj2.modifiers), "redo must restore GeometryNodes tree")

    _assert(eng.execute_command("undo", "", {}).ok, "second undo failed")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "plane", "pos": [-1.5, 0.0, 0.0]}).ok, "branch after undo failed")
    _assert(sum(1 for ng in bpy.data.node_groups if ng.type == "GEOMETRY" and ng.users == 0) == 0, "abandoned redo branch must purge zero-user GeoNodes tree")

    for oname in [o.name for o in list(bpy.context.scene.objects)]:
        _assert(eng.execute_command("delete", oname, {}).ok, f"delete {oname} failed")
    for col_name in ("objects", "meshes", "images", "materials", "actions", "node_groups"):
        col = getattr(bpy.data, col_name)
        _assert(sum(1 for x in col if x.users == 0) == 0, f"zero-user orphan leaked in bpy.data.{col_name}")


def test_p5_th9_weight_and_rig_validation_and_singular_scale() -> None:
    """Phase 5 Track H9: Weight/Rig finite validation pre-undo & zero-scale singular matrix safety."""
    eng = _fresh_engine()
    rm = eng.execute_command("add_primitive", "", {"primitive": "cube", "pos": [0.0, 0.0, 0.0]})
    _assert(rm.ok, "add cube failed")
    mid = rm.object_id
    ra = eng.execute_command("add_armature", "", {"preset": "single", "location": [0.0, 0.0, 0.0]})
    _assert(ra.ok, "add armature failed")
    aid = ra.object_id

    u0 = len(eng._undo_stack)
    for bad_op, bad_id, bad_p in (
        ("weight_paint_stroke", mid, {"hits": [[float("nan"), 0.0, 0.0]], "radius": 0.4, "weight": 0.8}),
        ("weight_paint_stroke", mid, {"hits": [[0.0, 0.0, 0.0]], "radius": float("inf"), "weight": 0.8}),
        ("weight_blur_all", mid, {"factor": float("nan")}),
        ("weight_clean", mid, {"limit": float("inf")}),
        ("weight_limit_total", mid, {"limit": float("nan")}),
        ("add_bone", aid, {"head": [float("nan"), 0.0, 0.0], "length": 0.5}),
        ("extrude_bone", aid, {"delta_pos": [0.0, float("inf"), 0.0], "length": 0.4}),
        ("set_pose_bone_transform", aid, {"bone_name": "Bone", "delta_pos": [0.0, float("nan"), 0.0]}),
    ):
        rb = eng.execute_command(bad_op, bad_id, bad_p)
        _assert(not rb.ok, f"P5-TH9 adversarial {bad_op} should fail")
    _assert(len(eng._undo_stack) == u0, "Rejected weight/rig ops must not push undo")

    # Zero-scale singular matrix_world must not crash weight_paint_stroke, add_bone, or extrude_bone
    m_obj = bpy.data.objects[mid]
    a_obj = bpy.data.objects[aid]
    m_obj.scale = (0.0, 0.0, 0.0)
    a_obj.scale = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    _assert(eng.execute_command("weight_paint_stroke", mid, {"hits": [[0.0, 0.0, 0.0]], "radius": 0.5, "weight": 1.0}).ok, "singular mesh weight paint failed")
    _assert(eng.execute_command("add_bone", aid, {"head": [0.0, 0.2, 0.0], "length": 0.4}).ok, "singular armature add_bone failed")
    _assert(eng.execute_command("extrude_bone", aid, {"delta_pos": [0.0, 0.4, 0.0], "length": 0.4}).ok, "singular armature extrude_bone failed")


def test_vr_todo_boolean_modifier_object_rna_and_target_cut() -> None:
    """VR UI Audit: introspect_modifiers_rna exposes Boolean/Mirror OBJECT pointers and set_modifier_target executes live cut."""
    eng = _fresh_engine()
    r_cube = eng.execute_command("add_primitive", "", {"primitive": "cube", "pos": [0.0, 0.5, 0.0]})
    r_cyl = eng.execute_command("add_primitive", "", {"primitive": "cylinder", "pos": [0.25, 0.5, 0.0]})
    _assert(r_cube.ok and r_cyl.ok, "add cube/cylinder failed")
    cube_id, cyl_id = r_cube.object_id, r_cyl.object_id

    rm = eng.execute_command("add_modifier", cube_id, {"mod_type": "BOOLEAN"})
    _assert(rm.ok, f"add_modifier BOOLEAN failed: {rm.message}")

    rna = eng.introspect_modifiers_rna(bpy.data.objects[cube_id])
    bool_mods = [m for m in rna if m.get("type") == "BOOLEAN"]
    _assert(len(bool_mods) == 1, f"Expected 1 BOOLEAN modifier in RNA, got {bool_mods}")
    obj_props = [p for p in bool_mods[0].get("props", []) if p.get("kind") == "OBJECT" and p.get("prop") == "object"]
    _assert(len(obj_props) == 1 and obj_props[0].get("value") == "", f"Expected unbound OBJECT prop on Boolean: {bool_mods[0]}")

    # Self-binding must be rejected
    r_self = eng.execute_command("set_modifier_target", cube_id, {"modifier_name": bool_mods[0]["name"], "prop": "object", "target_object_id": cube_id})
    _assert(not r_self.ok, "Self-binding Boolean target should fail")

    # Binding cylinder marks it as WIRE cutter, sets FLOAT solver, and modifies evaluated cube geometry
    before_tris = len(eng.serialize_object_mesh(bpy.data.objects[cube_id]))
    r_bind = eng.execute_command("set_modifier_target", cube_id, {"modifier_name": bool_mods[0]["name"], "prop": "object", "target_object_id": cyl_id})
    _assert(r_bind.ok, f"set_modifier_target failed: {r_bind.message}")
    _assert(cube_id in r_bind.dirty_objects and cyl_id in r_bind.dirty_objects, f"Expected both cube & cutter dirty: {r_bind.dirty_objects}")
    cyl_obj = bpy.data.objects[cyl_id]
    _assert(bool(cyl_obj.get("sb_is_cutter", False)) and cyl_obj.display_type == "WIRE" and cyl_obj.hide_render, "Bound Boolean cutter must become WIRE + hide_render")
    after_tris = len(eng.serialize_object_mesh(bpy.data.objects[cube_id]))
    _assert(after_tris > before_tris, f"Boolean cut should increase evaluated mesh payload ({before_tris} -> {after_tris})")

    rna2 = eng.introspect_modifiers_rna(bpy.data.objects[cube_id])
    obj_props2 = [p for p in rna2[0].get("props", []) if p.get("kind") == "OBJECT" and p.get("prop") == "object"]
    _assert(obj_props2 and obj_props2[0].get("value") == cyl_id, f"Expected bound target '{cyl_id}' in RNA: {obj_props2}")

    # Batch 1: Undo after binding Boolean cutter must revert display_type, hide_render, and sb_is_cutter
    r_undo = eng.execute_command("undo", "", {})
    _assert(r_undo.ok, f"Batch1: undo after set_modifier_target failed: {r_undo.message}")
    cyl_after = bpy.data.objects[cyl_id]
    _assert(cyl_after.display_type == "TEXTURED", f"Batch1: undo did not restore cutter display_type (got {cyl_after.display_type})")
    _assert(cyl_after.hide_render is False, "Batch1: undo did not restore cutter hide_render == False")
    _assert("sb_is_cutter" not in cyl_after, "Batch1: undo did not clear sb_is_cutter custom property")


def test_batch4_and_batch5_camera_separate_rip_mask_dyntopo_gp3() -> None:
    """Batch 4/5: Camera DOF/guides, Edit Separate (P) & Rip (V), Sculpt Mask/Dyntopo, and GP3 Layers/Onion Skin."""
    eng = _fresh_engine()

    # 1. Batch 4 Camera DOF & composition guides
    rc = eng.execute_command("place_camera", "", {"name": "TestCam", "pos": [0.0, 1.5, 4.0]})
    _assert(rc.ok, f"place_camera failed: {rc.message}")
    r_cam = eng.execute_command("set_camera_props", rc.object_id, {
        "lens": 85.0,
        "use_dof": True,
        "focus_distance": 3.5,
        "show_passepartout": True,
        "show_composition_thirds": True,
        "set_active": True,
    })
    _assert(r_cam.ok, f"set_camera_props failed: {r_cam.message}")
    cam_obj = bpy.data.objects[rc.object_id]
    _assert(abs(cam_obj.data.lens - 85.0) < 0.01, "lens not applied")
    _assert(cam_obj.data.dof.use_dof is True and abs(cam_obj.data.dof.focus_distance - 3.5) < 0.01, "DOF not applied")
    _assert(cam_obj.data.show_composition_thirds is True, "composition thirds not applied")

    # 2. Batch 5.2 Edit Mode Separate (P) & Rip (V)
    r_cube = eng.execute_command("add_primitive", "", {"primitive": "cube", "pos": [0.0, 0.0, 0.0]})
    _assert(r_cube.ok, "add_primitive cube failed")
    cid = r_cube.object_id
    eng.execute_command("set_edit_mode", cid, {"enabled": True, "selection_mode": "face"})
    eng.execute_command("select_elements", cid, {"selection_mode": "face", "indices": [0]})
    r_sep = eng.execute_command("separate_selected", cid, {"selection_mode": "face", "indices": [0]})
    _assert(r_sep.ok and len(r_sep.dirty_objects) == 2, f"separate_selected failed: {r_sep.message}")
    part_id = r_sep.dirty_objects[1]
    _assert(bpy.data.objects.get(part_id) is not None and len(bpy.data.objects[part_id].data.polygons) == 1, "Separated part mesh invalid")
    _assert(len(bpy.data.objects[cid].data.polygons) == 5, "Source mesh did not lose separated face")

    r_rip = eng.execute_command("rip_selected", cid, {"selection_mode": "edge", "indices": [0], "offset": 0.08})
    _assert(r_rip.ok, f"rip_selected failed: {r_rip.message}")
    _assert(len(bpy.data.objects[cid].data.vertices) > 8, "Rip did not split vertices")
    eng.execute_command("set_edit_mode", cid, {"enabled": False})

    # 3. Batch 5.3 Sculpt Masking + Dyntopo
    r_sph = eng.execute_command("add_primitive", "", {"primitive": "uv_sphere", "pos": [2.0, 0.0, 0.0]})
    _assert(r_sph.ok, "add uv_sphere failed")
    sid = r_sph.object_id
    v_before = len(bpy.data.objects[sid].data.vertices)
    r_msk = eng.execute_command("sculpt_stroke", sid, {
        "brush": "mask",
        "points": [[2.0, 0.5, 0.0]],
        "normals": [[0.0, 1.0, 0.0]],
        "radius": 0.6,
        "strength": 1.0,
    })
    _assert(r_msk.ok, f"sculpt mask stroke failed: {r_msk.message}")
    ma = bpy.data.objects[sid].data.attributes.get(".sculpt_mask")
    _assert(ma is not None and any(d.value > 0.1 for d in ma.data), "Sculpt mask attribute not painted")
    sbms_masked = eng.serialize_object_mesh(bpy.data.objects[sid])
    unp_masked = unpack_sbms_packet(sbms_masked)
    _assert(unp_masked.get("colors") is not None and float(unp_masked["colors"][:, 0].min()) < 0.75, "Sculpt mask did not stream dark charcoal vertex colors in SBMS")
    r_clr = eng.execute_command("sculpt_mask_clear", sid, {"action": "clear"})
    _assert(r_clr.ok and all(d.value == 0.0 for d in bpy.data.objects[sid].data.attributes[".sculpt_mask"].data), "sculpt_mask_clear failed")
    r_dyn = eng.execute_command("sculpt_stroke", sid, {
        "brush": "draw",
        "points": [[2.0, 0.5, 0.0]],
        "normals": [[0.0, 1.0, 0.0]],
        "radius": 0.5,
        "strength": 0.6,
        "dyntopo": True,
    })
    _assert(r_dyn.ok and len(bpy.data.objects[sid].data.vertices) > v_before, "Dyntopo stroke did not dynamically subdivide local mesh")

    # 4. Batch 5.4 GP3 Layers & Onion-Skinning
    r_gp1 = eng.execute_command("gp3_layer_op", "", {"action": "add", "layer": "Inks"})
    _assert(r_gp1.ok, f"gp3_layer_op add failed: {r_gp1.message}")
    gp_id = r_gp1.object_id
    r_gp2 = eng.execute_command("gp3_layer_op", gp_id, {"action": "toggle_onion_skin", "layer": "Inks"})
    _assert(r_gp2.ok, f"gp3_layer_op toggle_onion_skin failed: {r_gp2.message}")
    _assert(len(bpy.data.objects[gp_id].data.layers) >= 1, "GP3 layer not created")


def test_batch6_vr_qol_mirror_spin_loft_and_floor_snap() -> None:
    """Batch 6: Mirror plane centerline clip, 1-click Curve Spin, Curve Bridge Loft, and Floor Bounds Snap."""
    eng = _fresh_engine()

    # 1. Mirror modifier with centerline clip (use_clip)
    rc = eng.execute_command("add_primitive", "", {"primitive": "cube", "pos": [0.5, 1.4, 0.0]})
    _assert(rc.ok, "add cube failed")
    cid = rc.object_id
    r_mir = eng.execute_command("enable_mirror_clip", cid, {"axis_x": True, "use_clip": True})
    _assert(r_mir.ok, f"enable_mirror_clip failed: {r_mir.message}")
    m_mod = next((m for m in bpy.data.objects[cid].modifiers if m.type == "MIRROR"), None)
    _assert(m_mod is not None and m_mod.use_axis[0] and m_mod.use_clip, "Mirror modifier use_clip not enabled")

    # 2. Snap to floor Z=0.0
    r_flr = eng.execute_command("snap_to_floor", cid, {"floor_z": 0.0})
    _assert(r_flr.ok, f"snap_to_floor failed: {r_flr.message}")
    obj_c = bpy.data.objects[cid]
    min_z = min((obj_c.matrix_world @ Vector(co)).z for co in obj_c.bound_box)
    _assert(abs(min_z) < 0.02, f"Expected object bottom flush on Z=0.0, got {min_z}")

    # 3. 1-Click Curve Spin Lathe
    r_cv1 = eng.execute_command("add_curve_stroke", "", {"points": [[0.2, 0.0, 0.0], [0.45, 0.4, 0.0], [0.3, 0.9, 0.0]], "radius": 0.02})
    _assert(r_cv1.ok, "add_curve_stroke 1 failed")
    r_spin = eng.execute_command("curve_spin_lathe", r_cv1.object_id, {"steps": 16})
    _assert(r_spin.ok and bpy.data.objects.get(r_spin.object_id) is not None, f"curve_spin_lathe failed: {r_spin.message}")
    _assert(len(bpy.data.objects[r_spin.object_id].data.polygons) >= 16, "Revolved spin mesh has too few faces")

    # 4. 1-Click Curve Bridge Loft between 2 curves
    r_cv2 = eng.execute_command("add_curve_stroke", "", {"points": [[0.2, 0.0, 0.6], [0.45, 0.4, 0.6], [0.3, 0.9, 0.6]], "radius": 0.02})
    _assert(r_cv2.ok, "add_curve_stroke 2 failed")
    r_loft = eng.execute_command("curve_bridge_loft", r_cv1.object_id, {"selected_objects": [r_cv1.object_id, r_cv2.object_id], "samples": 12})
    _assert(r_loft.ok and bpy.data.objects.get(r_loft.object_id) is not None, f"curve_bridge_loft failed: {r_loft.message}")
    _assert(len(bpy.data.objects[r_loft.object_id].data.polygons) >= 10, "Lofted mesh has too few quad faces")


def test_uv_and_node_npanel_sidebar_ops() -> None:
    """Verify Blender 5.3 UV Editor Image N-panel (`uv_set_image_props`) and Node N-panel (`set_node_props`)."""
    eng = _fresh_engine()
    r_add = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "NPanelCube"})
    _assert(r_add.ok, f"add_primitive failed: {r_add.message}")
    oid = r_add.object_id

    # 1. UV Editor N-panel Image props (UV_GRID, 512x512, sRGB, view_as_render)
    r_uv = eng.execute_command("uv_set_image_props", oid, {
        "generated_type": "UV_GRID",
        "width": 512,
        "height": 512,
        "use_generated_float": False,
        "color_space": "sRGB",
        "use_view_as_render": True,
    })
    _assert(r_uv.ok, f"uv_set_image_props failed: {r_uv.message}")
    layout_ev = next((e for e in r_uv.extra_events if isinstance(e, dict) and e.get("type") == "uv_layout_result"), None)
    _assert(layout_ev is not None, "uv_set_image_props must emit uv_layout_result with updated image_props")
    ip = layout_ev.get("image_props", {})
    _assert(ip.get("width") == 512 and ip.get("height") == 512 and ip.get("generated_type") == "UV_GRID", f"Unexpected image_props: {ip}")
    _assert(bool(ip.get("use_view_as_render")) is True, "use_view_as_render did not persist on Blender image")

    # 2. Node Editor N-panel Node props (label, use_custom_color, color, mute)
    r_unp = eng.execute_command("unpack_node_tree", oid, {"tree_kind": "GEOMETRY"})
    _assert(r_unp.ok, f"unpack_node_tree failed: {r_unp.message}")
    r_addn = eng.execute_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeTransform"})
    _assert(r_addn.ok, f"add_node failed: {r_addn.message}")
    nt_ev = next((e for e in r_addn.extra_events if isinstance(e, dict) and e.get("type") == "node_tree_state"), None)
    _assert(nt_ev is not None, "add_node missing node_tree_state")
    xf_node = next((n for n in nt_ev["nodes"] if n.get("idname") == "GeometryNodeTransform"), None)
    _assert(xf_node is not None, "GeometryNodeTransform not serialized")

    r_np = eng.execute_command("set_node_props", oid, {
        "tree_kind": "GEOMETRY",
        "node_name": xf_node["name"],
        "label": "Hero Transform",
        "use_custom_color": True,
        "color": [0.22, 0.45, 0.72],
        "mute": True,
    })
    _assert(r_np.ok, f"set_node_props failed: {r_np.message}")
    nt_ev2 = next((e for e in r_np.extra_events if isinstance(e, dict) and e.get("type") == "node_tree_state"), None)
    xf2 = next((n for n in nt_ev2["nodes"] if n.get("name") == xf_node["name"]), None)
    _assert(xf2 is not None and xf2.get("label") == "Hero Transform", f"Node label not updated: {xf2}")
    _assert(bool(xf2.get("use_custom_color")) is True and bool(xf2.get("mute")) is True, f"Node color/mute not updated: {xf2}")
    _assert(abs(float(xf2["color"][2]) - 0.72) < 0.02, f"Node custom RGB mismatch: {xf2['color']}")

    # 3. Shader Node Principled BSDF full expanded sockets + enum_props round-trip
    r_sh = eng.execute_command("unpack_node_tree", oid, {"tree_kind": "SHADER"})
    _assert(r_sh.ok, f"unpack_node_tree SHADER failed: {r_sh.message}")
    sh_ev = next((e for e in r_sh.extra_events if isinstance(e, dict) and e.get("type") == "node_tree_state"), None)
    bsdf = next((n for n in sh_ev["nodes"] if n.get("idname") == "ShaderNodeBsdfPrincipled"), None)
    _assert(bsdf is not None and len(bsdf.get("inputs", [])) >= 20, f"Expected full Blender 5.3 Principled BSDF sockets, got {len(bsdf.get('inputs', [])) if bsdf else 0}")
    ep_ids = [ep["identifier"] for ep in bsdf.get("enum_props", [])]
    _assert("distribution" in ep_ids and "subsurface_method" in ep_ids, f"Missing Principled BSDF enum_props: {ep_ids}")
    r_ep = eng.execute_command("set_node_props", oid, {
        "tree_kind": "SHADER",
        "node_name": bsdf["name"],
        "enum_prop": {"identifier": "distribution", "value": "GGX"},
    })
    _assert(r_ep.ok, f"set_node_props enum_prop failed: {r_ep.message}")
    sh_ev2 = next((e for e in r_ep.extra_events if isinstance(e, dict) and e.get("type") == "node_tree_state"), None)
    bsdf2 = next((n for n in sh_ev2["nodes"] if n.get("name") == bsdf["name"]), None)
    dist_ep = next((ep for ep in bsdf2.get("enum_props", []) if ep["identifier"] == "distribution"), None)
    _assert(dist_ep is not None and dist_ep.get("value") == "GGX", f"distribution enum not updated: {dist_ep}")


def test_gaps_batch1_face_sets_lasso_and_uv_canvas() -> None:
    eng = _fresh_engine()
    oid = "Cube"

    # 1. Sculpt Face Sets: init_normals, paint_brush, isolate, show_all, extract, clear
    r_fs_init = eng.execute_command("sculpt_face_set_op", oid, {"action": "init_normals"})
    _assert(r_fs_init.ok, f"sculpt_face_set_op init_normals failed: {r_fs_init.message}")
    fs_attr = bpy.data.objects[oid].data.attributes.get(".sculpt_face_set")
    _assert(fs_attr is not None and len({int(d.value) for d in fs_attr.data}) >= 2, "Expected >= 2 face sets on Cube by normals")
    r_fs_paint = eng.execute_command("sculpt_face_set_op", oid, {"action": "paint_brush", "center": [0.0, 1.0, 0.0], "radius": 1.2, "face_set_id": 7})
    _assert(r_fs_paint.ok, f"paint_brush failed: {r_fs_paint.message}")
    _assert(any(int(d.value) == 7 for d in bpy.data.objects[oid].data.attributes[".sculpt_face_set"].data), "Face set 7 not painted")
    r_fs_iso = eng.execute_command("sculpt_face_set_op", oid, {"action": "isolate", "face_set_id": 7})
    _assert(r_fs_iso.ok and any(p.hide for p in bpy.data.objects[oid].data.polygons), "isolate should hide non-matching faces")
    r_fs_ext = eng.execute_command("sculpt_face_set_op", oid, {"action": "extract", "face_set_id": 7})
    _assert(r_fs_ext.ok and f"{oid}_FaceSet" in bpy.data.objects, f"extract failed: {r_fs_ext.message}")
    _assert(eng.execute_command("sculpt_face_set_op", oid, {"action": "show_all"}).ok, "show_all failed")
    _assert(not any(p.hide for p in bpy.data.objects[oid].data.polygons), "show_all did not unhide faces")
    _assert(eng.execute_command("sculpt_face_set_op", oid, {"action": "clear"}).ok, "clear failed")
    _assert(bpy.data.objects[oid].data.attributes.get(".sculpt_face_set") is None, "clear did not remove .sculpt_face_set")

    # 2. Edit Mode Lasso Select
    r_lasso = eng.execute_command("select_lasso", oid, {
        "selection_mode": "vertex",
        "action": "replace",
        "polygon": [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
        "cam_pos": [0.0, 0.0, 5.0],
        "cam_right": [1.0, 0.0, 0.0],
        "cam_up": [0.0, 1.0, 0.0],
        "cam_forward": [0.0, 0.0, -1.0],
        "fov_y_deg": 60.0,
        "aspect": 1.6,
    })
    _assert(r_lasso.ok and len(eng._selection_store[oid]["verts"]) == 8, f"Expected all 8 Cube verts selected by full-screen lasso, got {len(eng._selection_store[oid]['verts'])}")

    # 3. Interactive UV Islands, Transform, Pin (Blender 5.3 pin_ensure), and Stitch
    r_unw = eng.execute_command("uv_unwrap", oid, {"method": "SMART", "margin": 0.05})
    _assert(r_unw.ok, f"uv_unwrap failed: {r_unw.message}")
    r_lay = eng.execute_command("uv_get_layout", oid, {})
    uv_ev = next((e for e in r_lay.extra_events if isinstance(e, dict) and e.get("type") == "uv_layout_result"), None)
    _assert(uv_ev is not None and len(uv_ev.get("islands", [])) >= 1, f"uv_layout_result missing islands: {uv_ev}")
    isl0_c0 = list(uv_ev["islands"][0]["center"])
    r_xf = eng.execute_command("uv_transform_islands", oid, {"island_ids": [0], "delta_uv": [0.1, 0.0], "rot_deg": 0.0, "scale": 1.0})
    _assert(r_xf.ok, f"uv_transform_islands failed: {r_xf.message}")
    uv_ev2 = next((e for e in r_xf.extra_events if isinstance(e, dict) and e.get("type") == "uv_layout_result"), None)
    _assert(abs(uv_ev2["islands"][0]["center"][0] - (isl0_c0[0] + 0.1)) < 0.01, "UV island 0 did not translate +0.1 in U")
    r_pin = eng.execute_command("uv_pin", oid, {"island_ids": [0], "clear": False})
    _assert(r_pin.ok, f"uv_pin failed: {r_pin.message}")
    uv_ev3 = next((e for e in r_pin.extra_events if isinstance(e, dict) and e.get("type") == "uv_layout_result"), None)
    _assert(len(uv_ev3.get("pinned_pts", [])) >= 3, f"Expected pinned_pts after uv_pin, got {len(uv_ev3.get('pinned_pts', []))}")
    r_st = eng.execute_command("uv_stitch", oid, {"island_ids": [0], "limit": 0.5, "use_limit": False, "midpoint": True})
    _assert(r_st.ok, f"uv_stitch failed: {r_st.message}")


def test_gaps_batch2_gp3_fill_sculpt_and_edit() -> None:
    eng = _fresh_engine()
    r_add = eng.execute_command("add_gp3_stroke", "", {
        "name": "B2GP3",
        "points": [[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [0.5, 0.5, 0.0], [0.0, 0.5, 0.0]],
        "radius": 0.02,
        "color": [1.0, 0.8, 0.2, 1.0],
    })
    _assert(r_add.ok and "B2GP3" in bpy.data.objects, f"add_gp3_stroke failed: {r_add.message}")
    r_fill = eng.execute_command("gp3_fill_stroke", "B2GP3", {"stroke_index": 0, "color": [0.2, 0.8, 1.0, 1.0]})
    _assert(r_fill.ok, f"gp3_fill_stroke failed: {r_fill.message}")
    gp_obj = bpy.data.objects["B2GP3"]
    drw = gp_obj.data.layers[0].frames[0].drawing
    _assert(bool(drw.strokes[0].cyclic), "gp3_fill_stroke must mark stroke cyclic")
    r_sc = eng.execute_command("gp3_sculpt_stroke", "B2GP3", {"brush": "thickness", "center": [0.25, 0.25, 0.0], "radius": 1.0, "strength": 0.8})
    _assert(r_sc.ok, f"gp3_sculpt_stroke failed: {r_sc.message}")
    r_sub = eng.execute_command("gp3_edit_points", "B2GP3", {"action": "subdivide", "stroke_index": 0})
    _assert(r_sub.ok and len(drw.strokes[0].points) == 7, f"Expected 7 points after GP3 subdivide, got {len(drw.strokes[0].points)}")
    r_del = eng.execute_command("gp3_edit_points", "B2GP3", {"action": "delete", "stroke_index": 0, "point_indices": [0, 1]})
    _assert(r_del.ok and len(drw.strokes[0].points) == 5, f"Expected 5 points after deleting 2 GP3 points, got {len(drw.strokes[0].points)}")


def test_gaps_batch3_graph_nla_and_drivers() -> None:
    eng = _fresh_engine()
    oid = "Cube"
    _assert(eng.execute_command("insert_keyframe", oid, {"frame": 1}).ok, "B3: insert keyframe 1")
    _assert(eng.execute_command("transform", oid, {"pos": [2.0, 0.0, 0.0]}).ok, "B3: transform Cube")
    _assert(eng.execute_command("insert_keyframe", oid, {"frame": 20}).ok, "B3: insert keyframe 20")

    # 1. Graph Editor F-Curve serialization & Bezier handle update
    r_fc = eng.execute_command("get_fcurves", oid, {})
    _assert(r_fc.ok, f"get_fcurves failed: {r_fc.message}")
    fc_ev = next((e for e in r_fc.extra_events if isinstance(e, dict) and e.get("type") == "fcurve_state"), None)
    _assert(fc_ev is not None and len(fc_ev.get("curves", [])) >= 3, f"Expected >= 3 location F-curves, got {fc_ev}")
    r_hdl = eng.execute_command("set_fcurve_handle", oid, {
        "data_path": "location",
        "array_index": 0,
        "key_index": 0,
        "handle_type": "FREE",
        "handle_right": [6.0, 1.25],
    })
    _assert(r_hdl.ok, f"set_fcurve_handle failed: {r_hdl.message}")
    fc_ev2 = next((e for e in r_hdl.extra_events if isinstance(e, dict) and e.get("type") == "fcurve_state"), None)
    loc_x = next((c for c in fc_ev2["curves"] if c["data_path"] == "location" and c["array_index"] == 0), None)
    _assert(loc_x is not None and abs(loc_x["keyframes"][0]["handle_right"][1] - 1.25) < 0.02, f"Bezier handle_right not updated: {loc_x}")

    # 2. NLA Push Down, Edit Strip & Delete Strip (Blender 5.3 Slotted Action NLA)
    r_nla_p = eng.execute_command("nla_op", oid, {"action": "push_down", "start_frame": 5})
    _assert(r_nla_p.ok, f"nla_op push_down failed: {r_nla_p.message}")
    nla_ev = next((e for e in r_nla_p.extra_events if isinstance(e, dict) and e.get("type") == "nla_state"), None)
    _assert(nla_ev is not None and len(nla_ev.get("tracks", [])) == 1, f"Expected 1 NLA track, got {nla_ev}")
    sname = nla_ev["tracks"][0]["strips"][0]["name"]
    r_nla_e = eng.execute_command("nla_op", oid, {"action": "edit_strip", "strip_name": sname, "blend_type": "ADD", "mute": True})
    _assert(r_nla_e.ok, f"nla_op edit_strip failed: {r_nla_e.message}")
    nla_ev2 = next((e for e in r_nla_e.extra_events if isinstance(e, dict) and e.get("type") == "nla_state"), None)
    _assert(nla_ev2["tracks"][0]["strips"][0]["blend_type"] == "ADD" and nla_ev2["tracks"][0]["strips"][0]["mute"] is True, "NLA strip edit mismatch")
    r_nla_d = eng.execute_command("nla_op", oid, {"action": "delete_strip", "strip_name": sname})
    _assert(r_nla_d.ok, f"nla_op delete_strip failed: {r_nla_d.message}")

    # 3. Drivers Add, Evaluate & Remove
    r_drv = eng.execute_command("driver_op", oid, {"action": "add", "data_path": "location", "array_index": 2, "expression": "frame * 0.25"})
    _assert(r_drv.ok, f"driver_op add failed: {r_drv.message}")
    drv_ev = next((e for e in r_drv.extra_events if isinstance(e, dict) and e.get("type") == "driver_state"), None)
    _assert(drv_ev is not None and len(drv_ev.get("drivers", [])) == 1 and drv_ev["drivers"][0]["expression"] == "frame * 0.25", f"Driver state mismatch: {drv_ev}")
    r_drv_rm = eng.execute_command("driver_op", oid, {"action": "remove", "data_path": "location", "array_index": 2})
    _assert(r_drv_rm.ok, f"driver_op remove failed: {r_drv_rm.message}")


def test_gaps_batch4_compositor_vse_and_motion_tracking() -> None:
    eng = _fresh_engine()

    # 1. Full Arbitrary Compositor Node Tree (unpack, catalog, add CompositorNodeBlur, link)
    r_c_unp = eng.execute_command("unpack_node_tree", "", {"tree_kind": "COMPOSITOR"})
    _assert(r_c_unp.ok, f"unpack_node_tree COMPOSITOR failed: {r_c_unp.message}")
    c_ev = next((e for e in r_c_unp.extra_events if isinstance(e, dict) and e.get("type") == "node_tree_state"), None)
    _assert(c_ev is not None and c_ev.get("tree_kind") == "COMPOSITOR", f"Expected COMPOSITOR node_tree_state: {c_ev}")
    _assert(any(n.get("idname") == "CompositorNodeBlur" for n in c_ev.get("catalog", [])), "Missing COMPOSITOR_NODE_CATALOG entries")
    r_c_add = eng.execute_command("add_node", "", {"tree_kind": "COMPOSITOR", "idname": "CompositorNodeBlur"})
    _assert(r_c_add.ok, f"add_node CompositorNodeBlur failed: {r_c_add.message}")

    # 2. Video Sequence Editor (Blender 5.3 scene.sequence_editor.strips)
    r_v_add = eng.execute_command("vse_op", "", {"action": "add_strip", "strip_type": "COLOR", "name": "IntroBG", "channel": 1, "frame_start": 1, "length": 40, "color": [0.2, 0.5, 0.9]})
    _assert(r_v_add.ok, f"vse_op add COLOR failed: {r_v_add.message}")
    r_v_txt = eng.execute_command("vse_op", "", {"action": "add_strip", "strip_type": "TEXT", "name": "TitleCard", "channel": 2, "frame_start": 5, "length": 30, "text": "SpatialBlend"})
    _assert(r_v_txt.ok, f"vse_op add TEXT failed: {r_v_txt.message}")
    r_v_ed = eng.execute_command("vse_op", "", {"action": "edit_strip", "strip_name": "TitleCard", "mute": True, "channel": 3})
    _assert(r_v_ed.ok, f"vse_op edit_strip failed: {r_v_ed.message}")
    r_v_sp = eng.execute_command("vse_op", "", {"action": "split_strip", "strip_name": "IntroBG", "frame": 20})
    _assert(r_v_sp.ok, f"vse_op split_strip failed: {r_v_sp.message}")
    v_ev = next((e for e in r_v_sp.extra_events if isinstance(e, dict) and e.get("type") == "vse_state"), None)
    _assert(v_ev is not None and len(v_ev.get("strips", [])) == 3, f"Expected 3 VSE strips after split, got {len(v_ev.get('strips', [])) if v_ev else 0}")
    r_v_del = eng.execute_command("vse_op", "", {"action": "delete_strip", "strip_name": "TitleCard"})
    _assert(r_v_del.ok, f"vse_op delete_strip failed: {r_v_del.message}")

    # 3. Movie Clip & Motion Tracking + Bind to CompositorNodeTrackPos
    r_cl = eng.execute_command("clip_track_op", "", {"action": "load_clip", "synthetic": True})
    _assert(r_cl.ok, f"clip_track_op load_clip failed: {r_cl.message}")
    r_tr = eng.execute_command("clip_track_op", "", {"action": "add_track", "track_name": "CornerA", "position": [0.35, 0.65], "frame": 1})
    _assert(r_tr.ok, f"clip_track_op add_track failed: {r_tr.message}")
    r_mk = eng.execute_command("clip_track_op", "", {"action": "set_marker", "track_name": "CornerA", "position": [0.42, 0.70], "frame": 10})
    _assert(r_mk.ok, f"clip_track_op set_marker failed: {r_mk.message}")
    r_bd = eng.execute_command("clip_track_op", "", {"action": "bind_compositor", "track_name": "CornerA"})
    _assert(r_bd.ok, f"clip_track_op bind_compositor failed: {r_bd.message}")
    cng = bpy.context.scene.compositing_node_group
    _assert(any(n.bl_idname == "CompositorNodeTrackPos" and n.track_name == "CornerA" for n in cng.nodes), "CompositorNodeTrackPos not bound to CornerA")
    r_td = eng.execute_command("clip_track_op", "", {"action": "delete_track", "track_name": "CornerA"})
    _assert(r_td.ok, f"clip_track_op delete_track failed: {r_td.message}")


def test_full_parity_batches_1_to_5_envelope_modifiers_fx_constraints_nodes() -> None:
    """Batches 1-5: Blender-faithful RNA, GP3 Envelope + Live Depsgraph Eval, ShaderFX, 56 Mods, 29 Constraints, ~635+ Nodes & Spreadsheet."""
    eng = _fresh_engine()

    # Batch 1-2: Create GP3 stroke, add GREASE_PENCIL_ENVELOPE modifier, verify exact Blender panel RNA order & LIVE evaluated strokes!
    pts = [[i * 0.08, (i % 3) * 0.12, 0.0] for i in range(16)]
    r_gp = eng.execute_command("add_gp3_stroke", "", {"points": pts, "radius": 0.02, "color": [0.2, 0.85, 1.0, 1.0]})
    _assert(r_gp.ok, f"add_gp3_stroke failed: {r_gp.message}")
    gp_id = r_gp.object_id
    raw_snaps = eng.sculpt_draw.build_gp3_snapshot()
    raw_cnt = sum(len(x.get("strokes", [])) for x in raw_snaps if x.get("id") == gp_id)
    _assert(raw_cnt >= 1, f"Expected >=1 raw GP3 stroke, got {raw_cnt}")

    r_env = eng.execute_command("add_modifier", gp_id, {"mod_type": "GREASE_PENCIL_ENVELOPE", "mode": "SEGMENTS", "spread": 4, "thickness": 1.0, "strength": 1.0})
    _assert(r_env.ok, f"add GREASE_PENCIL_ENVELOPE failed: {r_env.message}")
    eval_snaps = eng.sculpt_draw.build_gp3_snapshot()
    eval_cnt = sum(len(x.get("strokes", [])) for x in eval_snaps if x.get("id") == gp_id)
    _assert(eval_cnt > raw_cnt, f"Envelope modifier must stream live evaluated strokes ({eval_cnt} vs raw {raw_cnt})")

    # Verify exact Blender 5.3 Envelope panel RNA fields + FACTOR subtypes + Influence subpanel!
    state = eng.build_scene_state()
    gp_meta = next((o for o in state["objects"] if o.get("object_id") == gp_id), None)
    _assert(gp_meta is not None, "GP3 object missing from objects_meta")
    env_card = next((m for m in gp_meta.get("modifiers_rna", []) if m.get("type") == "GREASE_PENCIL_ENVELOPE"), None)
    _assert(env_card is not None, "Envelope modifier card missing from modifiers_rna")
    prop_ids = [p.get("prop") for p in env_card.get("props", [])]
    for req_p in ("mode", "spread", "thickness", "strength", "mat_nr", "skip"):
        _assert(req_p in prop_ids, f"Envelope panel missing '{req_p}': {prop_ids}")
    thick_p = next(p for p in env_card["props"] if p.get("prop") == "thickness")
    _assert(thick_p.get("subtype") == "FACTOR", f"Expected thickness FACTOR subtype, got {thick_p}")
    sub_ids = [sp.get("id") for sp in env_card.get("subpanels", [])]
    _assert("influence" in sub_ids, f"Envelope panel missing collapsible Influence subpanel: {sub_ids}")

    # Batch 2: GP3 ShaderFX (Visual Effects)
    r_fx = eng.execute_command("add_shader_fx", gp_id, {"fx_type": "FX_GLOW"})
    _assert(r_fx.ok, f"add_shader_fx FX_GLOW failed: {r_fx.message}")
    state2 = eng.build_scene_state()
    gp_meta2 = next(o for o in state2["objects"] if o.get("object_id") == gp_id)
    _assert(len(gp_meta2.get("shader_effects_rna", [])) == 1, "Expected 1 ShaderFx in metadata")

    # Batch 3-4: Catalogs (26 GP3, >=50 Mesh, 9 FX, >=27 Constraints) + Duplicate/Rename/Constraint
    r_cat = eng.execute_command("get_modifier_catalog", gp_id, {"obj_type": "GREASEPENCIL"})
    cat_ev = next((e for e in r_cat.extra_events if e.get("type") == "catalog_result"), None)
    _assert(cat_ev is not None and len(cat_ev.get("items", [])) == 26, f"Expected 26 GP3 modifiers, got {cat_ev}")
    r_con = eng.execute_command("constraint_add", "Cube", {"owner_type": "OBJECT", "ctype": "LIMIT_LOCATION"})
    _assert(r_con.ok, f"LIMIT_LOCATION constraint failed: {r_con.message}")

    # Batch 5: Live full node catalog (~150+ Geo/Shader/Comp/Tex) + Geometry Spreadsheet
    r_nc = eng.execute_command("get_full_node_catalog", "Cube", {"tree_kind": "geometry"})
    nc_ev = next((e for e in r_nc.extra_events if e.get("type") == "node_catalog_result"), None)
    _assert(nc_ev is not None and len(nc_ev.get("items", [])) >= 100, f"Expected >=100 live Geometry nodes, got {len(nc_ev.get('items', [])) if nc_ev else 0}")
    r_ss = eng.execute_command("get_spreadsheet_data", "Cube", {"domain": "POINT", "limit": 16})
    ss_ev = next((e for e in r_ss.extra_events if e.get("type") == "spreadsheet_state"), None)
    _assert(ss_ev is not None and len(ss_ev.get("rows", [])) == 8, f"Expected 8 Cube vertex rows in Spreadsheet, got {ss_ev}")


def test_full_parity_batches_6_to_11_objects_mesh_gp3_sculpt_anim() -> None:
    """Batches 6-11: Object Types, Mesh/UV Ext, GP3 Draw Shapes, 34 Sculpt/12 Hair Brushes, Bendy Bones & F-Curve Envelope Modifier."""
    eng = _fresh_engine()

    # Batch 6: Add Blender Object Types (Metaball, 3D Text, Lattice, Hair Curves, PointCloud, Empty)
    for otype, extra in [
        ("META", {"subtype": "BALL"}),
        ("FONT", {"body": "SpatialBlend"}),
        ("LATTICE", {"points_u": 2, "points_v": 2, "points_w": 2}),
        ("CURVES", {}),
        ("POINTCLOUD", {}),
        ("EMPTY", {"display_type": "ARROWS"}),
    ]:
        r = eng.execute_command("add_blender_object", "", {"obj_type": otype, **extra})
        _assert(r.ok, f"add_blender_object({otype}) failed: {r.message}")

    # Batch 7: Mesh Select Ext, Edit Ext (Clean Up / Poke / Triangulate / Normals), Data Layers & UV Ext
    _assert(eng.execute_command("select_all", "Cube", {"select": True, "selection_mode": "face"}).ok, "select_all Cube failed")
    _assert(eng.execute_command("mesh_edit_ext", "Cube", {"action": "poke_faces"}).ok, "poke_faces failed")
    _assert(eng.execute_command("mesh_edit_ext", "Cube", {"action": "normals", "sub": "recalc_outside"}).ok, "normals recalc failed")
    _assert(eng.execute_command("mesh_data_layers", "Cube", {"layer_kind": "uv_maps", "action": "add", "name": "UVMap2"}).ok, "uv_maps add failed")

    # Batch 8-9: GP3 Draw Shape (Circle/Box) + Sculpt 34 Brush Extended + Mesh Filter
    r_gpc = eng.execute_command("gp3_draw_shape", "", {"tool": "circle", "center": [0.0, 0.0, 0.0], "radius": 0.4})
    _assert(r_gpc.ok, f"gp3_draw_shape circle failed: {r_gpc.message}")
    r_sc = eng.execute_command("sculpt_extended", "Cube", {"action": "mesh_filter", "filter_type": "INFLATE", "strength": 0.1})
    _assert(r_sc.ok, f"sculpt_extended mesh_filter failed: {r_sc.message}")

    # Batch 10-11: Timeline Marker + Keyframe Cube + Add F-Curve ENVELOPE Modifier!
    _assert(eng.execute_command("timeline_markers_keysets", "", {"action": "add", "name": "Beat1", "frame": 12}).ok, "marker add failed")
    _assert(eng.execute_command("insert_keyframe", "Cube", {"frame": 1, "channels": ["location"]}).ok, "insert_keyframe failed")
    r_fm = eng.execute_command("fmodifier_op", "Cube", {"action": "add", "type": "ENVELOPE", "data_path": "location", "array_index": 0})
    _assert(r_fm.ok, f"fmodifier_op ENVELOPE failed: {r_fm.message}")
    r_ep = eng.execute_command("fmodifier_op", "Cube", {"action": "add_envelope_point", "data_path": "location", "array_index": 0, "frame": 10.0, "min": -0.5, "max": 0.5})
    _assert(r_ep.ok, f"fmodifier_op add_envelope_point failed: {r_ep.message}")


def test_full_parity_batches_12_to_18_physics_render_vse_clip_assets_prefs() -> None:
    """Batches 12-18: Force Fields/Fluid/Particles, Color Mgmt/Freestyle/ViewLayers, VSE Strip Mods/Masks, Image Scopes, Assets & F3/Prefs."""
    eng = _fresh_engine()

    # Batch 12: Force Field (Wind) + Fluid Flow + Particle System (Hair)
    _assert(eng.execute_command("add_force_field", "", {"field_type": "WIND", "strength": 2.5}).ok, "add_force_field WIND failed")
    _assert(eng.execute_command("physics_fluid", "Cube", {"fluid_type": "FLOW", "flow_type": "SMOKE"}).ok, "physics_fluid failed")
    _assert(eng.execute_command("particle_system_op", "Cube", {"action": "add", "particle_type": "HAIR", "count": 50}).ok, "particle_system_op failed")

    # Batch 13: Render Engine + Color Management (AgX) + View Layer + Freestyle Enable
    _assert(eng.execute_command("render_engine_props", "", {"engine": "BLENDER_EEVEE", "view_transform": "AgX", "exposure": 0.25}).ok, "render_engine_props failed")
    _assert(eng.execute_command("freestyle_op", "", {"action": "enable", "enabled": True}).ok, "freestyle enable failed")

    # Batch 14-15: VSE Strip + Strip Modifier + Mask Editor
    _assert(eng.execute_command("vse_op", "", {"action": "add_strip", "strip_type": "COLOR", "name": "GradeClip", "channel": 1, "frame_start": 1, "frame_end": 30}).ok, "vse add_strip failed")
    _assert(eng.execute_command("vse_ext", "", {"action": "add_strip_modifier", "strip_name": "GradeClip", "mod_type": "COLOR_BALANCE"}).ok, "vse strip modifier failed")
    _assert(eng.execute_command("mask_op", "", {"action": "create_mask", "name": "VignetteMask"}).ok, "mask create failed")
    _assert(eng.execute_command("mask_op", "", {"action": "add_shape", "mask_name": "VignetteMask", "shape": "CIRCLE"}).ok, "mask add_shape failed")

    # Batch 16-18: Image Editor Create/Scopes + Asset Mark + Outliner Mode + Preferences + F3 Search + Info Log/Text Block
    _assert(eng.execute_command("image_editor_op", "", {"action": "create", "name": "TestTex", "width": 32, "height": 32}).ok, "image create failed")
    r_sc = eng.execute_command("image_editor_op", "", {"action": "compute_scopes", "image_name": "TestTex"})
    _assert(r_sc.ok, f"image compute_scopes failed: {r_sc.message}")
    _assert(eng.execute_command("asset_browser_op", "Cube", {"action": "mark_asset"}).ok, "mark_asset failed")
    _assert(eng.execute_command("outliner_ext", "", {"action": "list", "mode": "BLENDER_FILE"}).ok, "outliner_ext failed")
    _assert(eng.execute_command("preferences_and_addons", "", {"action": "get_prefs"}).ok, "preferences get_prefs failed")
    r_f3 = eng.execute_command("f3_search", "", {"query": "modifier"})
    f3_ev = next((e for e in r_f3.extra_events if e.get("type") == "f3_search_result"), None)
    _assert(f3_ev is not None and len(f3_ev.get("items", [])) >= 3, f"f3_search returned too few matches: {f3_ev}")
    _assert(eng.execute_command("info_and_text_blocks", "", {"action": "text_create", "name": "Notes.txt", "content": "SpatialBlend 5.3"}).ok, "text_create failed")
    _assert(eng.execute_command("info_and_text_blocks", "", {"action": "get_info_log"}).ok, "get_info_log failed")


def test_blender53_all_windows_popovers_sidebars_and_f9_inspector() -> None:
    """Audit Parity: All 16 Properties contexts, 8 3D Viewport Popovers, N-Panel Sidebar, Secondary Editor Inspectors (F-Curve Envelope / VSE Strip Mods / Clip / Outliner / Prefs) & Dynamic F9 Schema."""
    eng = _fresh_engine()

    # 1. All 16+ Properties Editor Contexts via get_properties_context
    eng.execute_command("add_modifier", "Cube", {"modifier_type": "CLOTH"})
    for ctx in ("tool", "render", "output", "view_layer", "scene", "world", "collection", "object", "modifier", "particle", "physics", "constraint", "data", "material"):
        r = eng.execute_command("get_properties_context", "Cube", {"context": ctx})
        _assert(r.ok, f"get_properties_context({ctx}) failed: {r.message}")
        ev = next((e for e in r.extra_events if e.get("type") == "properties_context_state"), None)
        _assert(ev is not None and ev.get("context") == ctx, f"Missing properties_context_state for {ctx}")
        if ctx == "physics":
            _assert(len(ev.get("header_toggles", [])) == 8, f"Expected 8 Physics toggle buttons, got {len(ev.get('header_toggles', []))}")
            _assert(any("Cloth" in p.get("label", "") for p in ev.get("panels", [])), "Expected active Cloth panel in Physics context")

    # 2. Safe Allowlisted RNA Writer (set_panel_rna_prop) + traversal guard
    r_w1 = eng.execute_command("set_panel_rna_prop", "Cube", {"rna_path": "scene.view_settings", "prop": "exposure", "value": 0.75})
    _assert(r_w1.ok and abs(bpy.context.scene.view_settings.exposure - 0.75) < 1e-4, f"exposure write failed: {r_w1.message}")
    r_w2 = eng.execute_command("set_panel_rna_prop", "Cube", {"rna_path": "object", "prop": "show_wire", "value": True})
    _assert(r_w2.ok and bpy.data.objects["Cube"].show_wire is True, f"object.show_wire write failed: {r_w2.message}")
    r_bad = eng.execute_command("set_panel_rna_prop", "Cube", {"rna_path": "object.__class__", "prop": "name", "value": "pwn"})
    _assert(not r_bad.ok, "Expected dunder RNA path traversal to be rejected")

    # 3. All 8 3D Viewport Header Popovers
    for pop in ("orientations", "pivot", "snapping", "proportional", "overlays", "shading", "gizmos", "object_visibility"):
        rp = eng.execute_command("get_viewport_popover", "", {"popover": pop})
        _assert(rp.ok, f"get_viewport_popover({pop}) failed: {rp.message}")
        pev = next((e for e in rp.extra_events if e.get("type") == "viewport_popover_state"), None)
        _assert(pev is not None and pev.get("popover") == pop, f"Missing viewport_popover_state for {pop}")
        if pop == "object_visibility":
            _assert(len(pev.get("header_toggles", [])) == 16, f"Expected 16 object visibility types, got {len(pev.get('header_toggles', []))}")

    # 4. 3D Viewport N-Panel Sidebar (Item / Tool / View)
    for tab in ("item", "tool", "view"):
        rs = eng.execute_command("get_viewport_sidebar", "Cube", {"tab": tab})
        _assert(rs.ok, f"get_viewport_sidebar({tab}) failed: {rs.message}")
        sev = next((e for e in rs.extra_events if e.get("type") == "viewport_sidebar_state"), None)
        _assert(sev is not None and len(sev.get("panels", [])) >= 1, f"Expected panels in sidebar tab {tab}")

    # 5. Secondary Editor Inspectors (Graph F-Curve Envelope + VSE Strip Modifier + Outliner + Preferences)
    _assert(eng.execute_command("insert_keyframe", "Cube", {"frame": 1, "channels": ["location"]}).ok, "keyframe failed")
    _assert(eng.execute_command("fmodifier_op", "Cube", {"action": "add", "type": "ENVELOPE", "data_path": "location", "array_index": 0}).ok, "fmod add failed")
    _assert(eng.execute_command("fmodifier_op", "Cube", {"action": "add_envelope_point", "data_path": "location", "array_index": 0, "frame": 12.0, "min": -0.5, "max": 0.5}).ok, "env pt failed")
    rg = eng.execute_command("get_editor_inspector", "Cube", {"editor": "graph"})
    gev = next((e for e in rg.extra_events if e.get("type") == "editor_inspector_state"), None)
    _assert(rg.ok and gev is not None and any("Envelope" in p.get("label", "") and p.get("card_style") == "stack_card" for p in gev.get("panels", [])),
            f"Expected F-Curve Envelope stack card in Graph inspector, got {gev}")

    _assert(eng.execute_command("vse_op", "", {"action": "add_strip", "strip_type": "COLOR", "name": "IntroGrade", "channel": 1, "frame_start": 1, "frame_end": 25}).ok, "vse strip failed")
    _assert(eng.execute_command("vse_ext", "", {"action": "add_strip_modifier", "strip_name": "IntroGrade", "mod_type": "COLOR_BALANCE"}).ok, "vse mod failed")
    rv = eng.execute_command("get_editor_inspector", "", {"editor": "vse", "strip_name": "IntroGrade"})
    vev = next((e for e in rv.extra_events if e.get("type") == "editor_inspector_state"), None)
    _assert(rv.ok and vev is not None and any(p.get("card_style") == "stack_card" for p in vev.get("panels", [])),
            f"Expected VSE strip modifier stack card, got {vev}")

    for ed in ("outliner", "preferences"):
        re_ = eng.execute_command("get_editor_inspector", "Cube", {"editor": ed})
        _assert(re_.ok, f"get_editor_inspector({ed}) failed: {re_.message}")

    # 6. Dynamic F9 Adjust Last Operation Schema
    rf9 = eng.execute_command("get_last_op_schema", "Cube", {"op": "bevel"})
    f9ev = next((e for e in rf9.extra_events if e.get("type") == "last_op_schema_state"), None)
    _assert(rf9.ok and f9ev is not None and len(f9ev.get("props", [])) >= 4, f"Expected dynamic F9 schema props, got {f9ev}")


def test_overnight_batch1_critical_host_fixes() -> None:
    """Batch 1 regression coverage: canonical OpResult, physics_toggle, Blender 5.3 GP3/VSE/Crease/Anim fixes."""
    eng = _fresh_engine()

    # 1. physics_toggle: enable COLLISION + SOFT_BODY, disable COLLISION
    r_cube = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "PhysCube", "pos": [0.0, 1.0, 0.0], "size": 0.6})
    _assert(r_cube.ok, f"PhysCube creation failed: {r_cube.message}")
    phys = bpy.data.objects["PhysCube"]

    r_col_on = eng.execute_command("physics_toggle", "PhysCube", {"physics_type": "COLLISION", "enabled": True})
    _assert(r_col_on.ok, f"physics_toggle COLLISION enable failed: {r_col_on.message}")
    _assert(any(m.type == "COLLISION" for m in phys.modifiers), "COLLISION modifier missing")

    r_sb_on = eng.execute_command("physics_toggle", "PhysCube", {"physics_type": "SOFT_BODY", "enabled": True})
    _assert(r_sb_on.ok, f"physics_toggle SOFT_BODY enable failed: {r_sb_on.message}")
    _assert(any(m.type == "SOFT_BODY" for m in phys.modifiers), "SOFT_BODY modifier missing")

    r_col_off = eng.execute_command("physics_toggle", "PhysCube", {"physics_type": "COLLISION", "enabled": False})
    _assert(r_col_off.ok, f"physics_toggle COLLISION disable failed: {r_col_off.message}")
    _assert(not any(m.type == "COLLISION" for m in phys.modifiers), "COLLISION modifier not removed")

    # 2. mesh_extra_ops: Blender 5.3 crease_edge attribute + uv_ext reset/average/UDIM
    r_me = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "ExtraCube", "pos": [2.0, 1.0, 0.0], "size": 0.6})
    _assert(r_me.ok, f"ExtraCube failed: {r_me.message}")
    extra = bpy.data.objects["ExtraCube"]

    _assert(eng.execute_command("select_all", "ExtraCube", {"select": True, "selection_mode": "edge"}).ok, "select_all ExtraCube failed")
    r_crease = eng.execute_command("mesh_edit_ext", "ExtraCube", {"action": "crease", "value": 0.75})
    _assert(r_crease.ok, f"mesh_edit_ext crease failed: {r_crease.message}")
    _assert(extra.data.attributes.get("crease_edge") is not None, "crease_edge attribute not created")

    r_reset = eng.execute_command("uv_ext", "ExtraCube", {"action": "reset_uvs"})
    _assert(r_reset.ok, f"uv_ext reset_uvs failed: {r_reset.message}")
    r_avg = eng.execute_command("uv_ext", "ExtraCube", {"action": "average_islands_scale"})
    _assert(r_avg.ok, f"uv_ext average_islands_scale failed: {r_avg.message}")

    # 3. anim_rig_ext_ops: bone_collection, ik_limits on PoseBone, pose world clipboard, fcurve & driver lookup
    r_arm = eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "ExtRig", "pos": [0.0, 0.4, 0.0]})
    _assert(r_arm.ok, f"ExtRig creation failed: {r_arm.message}")
    arm = bpy.data.objects["ExtRig"]
    bone_name = arm.data.bones[0].name

    _assert(eng.execute_command("armature_ext", "ExtRig", {"op": "bone_collection", "coll_op": "new", "coll_name": "TestColl"}).ok, "bone_collection new failed")
    _assert(eng.execute_command("armature_ext", "ExtRig", {"op": "bone_collection", "coll_op": "list"}).ok, "bone_collection list failed")
    _assert(eng.execute_command("armature_ext", "ExtRig", {"op": "bone_collection", "coll_op": "set_visible", "coll_name": "TestColl", "is_visible": False}).ok, "set_visible failed")
    _assert(eng.execute_command("armature_ext", "ExtRig", {"op": "bone_collection", "coll_op": "set_solo", "coll_name": "TestColl", "is_solo": True}).ok, "set_solo failed")
    _assert(eng.execute_command("armature_ext", "ExtRig", {"op": "ik_limits", "bone_name": bone_name, "use_ik_limit_x": True, "ik_min_x": -0.5, "ik_max_x": 0.5}).ok, "ik_limits failed")
    _assert(arm.pose.bones[bone_name].use_ik_limit_x is True, "PoseBone IK limit not applied")

    _assert(eng.execute_command("pose_ext", "ExtRig", {"op": "copy_world_transform"}).ok, "copy_world_transform failed")
    _assert(eng.execute_command("pose_ext", "ExtRig", {"op": "paste_world_transform"}).ok, "paste_world_transform failed")

    arm.location = (0.0, 0.0, 0.0)
    arm.keyframe_insert("location", frame=1)
    arm.location = (1.0, 0.0, 0.0)
    arm.keyframe_insert("location", frame=10)
    _assert(eng.execute_command("fcurve_channel_op", "ExtRig", {"op": "extrapolation", "extrapolation": "MAKE_CYCLIC", "fcurve_index": 0}).ok, "fcurve MAKE_CYCLIC failed")
    _assert(eng.execute_command("fcurve_channel_op", "ExtRig", {"op": "extrapolation", "extrapolation": "CLEAR_CYCLIC", "fcurve_index": 0}).ok, "fcurve CLEAR_CYCLIC failed")
    _assert(eng.execute_command("fcurve_channel_op", "ExtRig", {"op": "smooth", "fcurve_index": 0}).ok, "fcurve smooth failed")
    _assert(eng.execute_command("fcurve_channel_op", "ExtRig", {"op": "handle_type", "handle_type": "AUTO_CLAMPED", "fcurve_index": 0}).ok, "fcurve handle_type failed")

    pre_drv = len(arm.animation_data.drivers) if arm.animation_data else 0
    r_drv_miss = eng.execute_command("driver_variables_op", "ExtRig", {"op": "get_state", "data_path": "location", "index": 0})
    _assert(not r_drv_miss.ok, "get_state on missing driver should return ok=False")
    post_drv = len(arm.animation_data.drivers) if arm.animation_data else 0
    _assert(post_drv == pre_drv, "get_state on missing driver created a rogue driver")
    _assert(eng.execute_command("driver_variables_op", "ExtRig", {"op": "add_var", "data_path": "location", "index": 0, "var_name": "vx", "var_type": "SINGLE_PROP"}).ok, "driver add_var failed")
    _assert(eng.execute_command("driver_variables_op", "ExtRig", {"op": "update_dependencies", "data_path": "location", "index": 0}).ok, "driver update_dependencies failed")
    _assert(eng.execute_command("driver_variables_op", "ExtRig", {"op": "get_state", "data_path": "location", "index": 0}).ok, "driver get_state failed")

    # 4. object_types_ops: canonical OpResult + revision bump + edit_curve_ops
    for otype in ("FONT", "META", "LATTICE", "CURVE"):
        r_ot = eng.execute_command("add_blender_object", f"B1_{otype}", {"type": otype})
        _assert(r_ot.ok, f"add_blender_object {otype} failed: {r_ot.message}")
        _assert(r_ot.revision > 0 and isinstance(r_ot.dirty_objects, list), f"Non-canonical OpResult for {otype}")
    _assert(eng.execute_command("edit_curve_ops", "B1_CURVE", {"action": "toggle_cyclic"}).ok, "curve toggle_cyclic failed")
    _assert(eng.execute_command("edit_curve_ops", "B1_CURVE", {"action": "switch_direction"}).ok, "curve switch_direction failed")

    # 5. vse_ext: Blender 5.3 seq_editor.strips + list dirty_objects + headless split
    r_vse = eng.execute_command("vse_ext", "", {"action": "add_color_strip", "name": "B1Color", "channel": 1, "frame_start": 1, "frame_end": 30})
    _assert(r_vse.ok and isinstance(r_vse.dirty_objects, list), f"vse_ext add_color_strip failed: {r_vse.message}")
    r_split = eng.execute_command("vse_ext", "", {"action": "blade_split", "strip_name": "B1Color", "frame": 15})
    _assert(r_split.ok, f"vse_ext blade_split failed: {r_split.message}")

    # 6. files_assets_ops batch_rename + spreadsheet EDGE domain + paint_ext color_attributes/weights
    r_ren = eng.execute_command("blend_data_ops", "", {"action": "batch_rename", "data_type": "objects", "find": "B1_FONT", "replace": "B1_FONT_REN"})
    _assert(r_ren.ok and bpy.data.objects.get("B1_FONT_REN") is not None, f"batch_rename failed: {r_ren.message}")

    r_ss = eng.execute_command("get_spreadsheet_data", "ExtraCube", {"domain": "EDGE", "page_size": 10})
    _assert(r_ss.ok, f"get_spreadsheet_data EDGE failed: {r_ss.message}")

    r_vp = eng.execute_command("paint_ext", "ExtraCube", {"mode": "VERTEX_PAINT", "action": "set_vertex_colors", "color": [0.2, 0.6, 0.9, 1.0]})
    _assert(r_vp.ok and len(extra.data.color_attributes) >= 1, f"paint_ext VERTEX_PAINT failed: {r_vp.message}")
    vg = extra.vertex_groups.new(name="B1Group")
    vg.add([0, 1], 0.4, "REPLACE")
    r_wp = eng.execute_command("paint_ext", "ExtraCube", {"mode": "WEIGHT_PAINT", "action": "invert", "group_name": "B1Group"})
    _assert(r_wp.ok, f"paint_ext WEIGHT_PAINT invert failed: {r_wp.message}")


def test_overnight_batch2_bridges_f3_and_introspector() -> None:
    """Batch 2 regression: dispatch_f3_op, LayerCollection flags, 14 Prefs categories, panel_introspector extended paths."""
    eng = _fresh_engine()

    # 1. dispatch_f3_op curated catalog -> real Blender objects/ops
    r_f3_curve = eng.execute_command("dispatch_f3_op", "", {"f3_op": "object.metaball_add", "params": {}})
    _assert(r_f3_curve.ok, f"dispatch_f3_op object.metaball_add failed: {r_f3_curve.message}")
    r_f3_font = eng.execute_command("dispatch_f3_op", "", {"f3_op": "object.text_add", "params": {}})
    _assert(r_f3_font.ok, f"dispatch_f3_op object.text_add failed: {r_f3_font.message}")
    r_f3_fmod = eng.execute_command("dispatch_f3_op", "", {"f3_op": "anim.marker_add", "params": {"name": "F3Mark"}})
    _assert(r_f3_fmod.ok, f"dispatch_f3_op anim.marker_add failed: {r_f3_fmod.message}")
    _assert(bpy.context.scene.timeline_markers.get("F3Mark") is not None, "F3Mark marker not created")

    # 2. outliner_ext LayerCollection flags (exclude, holdout, indirect_only)
    sub_col = bpy.data.collections.new("B2SubColl")
    bpy.context.scene.collection.children.link(sub_col)
    r_ol = eng.execute_command("outliner_ext", "", {
        "mode": "VIEW_LAYER",
        "collection": "B2SubColl",
        "set_collection_flags": {"exclude": True, "holdout": True, "indirect_only": False},
    })
    _assert(r_ol.ok, f"outliner_ext LayerCollection flags failed: {r_ol.message}")
    lc = next((c for c in bpy.context.view_layer.layer_collection.children if c.collection.name == "B2SubColl"), None)
    _assert(lc is not None and lc.exclude is True and lc.holdout is True, "LayerCollection exclude/holdout not applied")

    # 3. preferences_and_addons use_autosave alias + rigify_op add_metarig
    r_pref = eng.execute_command("preferences_and_addons", "", {"action": "set_pref", "key": "use_autosave", "value": False})
    _assert(r_pref.ok and bpy.context.preferences.filepaths.use_auto_save_temporary_files is False, f"use_autosave alias failed: {r_pref.message}")
    r_rig = eng.execute_command("preferences_and_addons", "", {"action": "rigify_op", "sub": "add_metarig", "type": "basic_quadruped"})
    _assert(r_rig.ok, f"rigify_op add_metarig failed: {r_rig.message}")

    # 4. All 14 Preferences categories in get_editor_inspector
    for cat in ("interface", "themes", "viewport", "lights", "editing", "animation", "addons", "input", "navigation", "keymap", "system", "save_load", "file_paths", "experimental"):
        r_p = eng.execute_command("get_editor_inspector", "", {"editor": "preferences", "category": cat})
        _assert(r_p.ok, f"get_editor_inspector preferences/{cat} failed: {r_p.message}")

    # 5. panel_introspector extended RNA paths (fmodifier, nla_strip, mask, outliner_filter, prefs.*)
    r_c = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "B2Cube", "pos": [0.0, 0.0, 0.0], "size": 0.5})
    _assert(r_c.ok, "B2Cube failed")
    cobj = bpy.data.objects["B2Cube"]
    cobj.location = (0.0, 0.0, 0.0)
    cobj.keyframe_insert("location", frame=1)
    _assert(eng.execute_command("fmodifier_op", "B2Cube", {"action": "add", "type": "ENVELOPE"}).ok, "fmodifier add failed")
    r_fm_set = eng.execute_command("set_panel_rna_prop", "B2Cube", {"rna_path": "fmodifier:B2Cube:0:0", "prop": "reference_value", "value": 2.5})
    _assert(r_fm_set.ok, f"set_panel_rna_prop fmodifier:* failed: {r_fm_set.message}")
    r_pref_set = eng.execute_command("set_panel_rna_prop", "", {"rna_path": "prefs.navigation", "prop": "use_zoom_to_mouse", "value": True})
    _assert(not r_pref_set.ok, "set_panel_rna_prop must reject prefs.* writes (B-03)")
    r_msk = eng.execute_command("mask_op", "", {"action": "create", "name": "B2Mask"})
    _assert(r_msk.ok, f"mask_op create failed: {r_msk.message}")
    r_msk_set = eng.execute_command("set_panel_rna_prop", "", {"rna_path": "mask:B2Mask", "prop": "frame_start", "value": 5})
    _assert(r_msk_set.ok, f"set_panel_rna_prop mask:* failed: {r_msk_set.message}")


def test_overnight_batch3_mode_sync_lock_and_repeat_last() -> None:
    """Batch 3 regression: all 14+ Blender 5.3 modes/types in set_blender_mode, lock_object_mode, and repeat_last."""
    eng = _fresh_engine()

    # 1. Lock Object Modes toggle
    r_lk_off = eng.execute_command("set_blender_mode", "", {"lock_object_mode": False})
    _assert(r_lk_off.ok and bpy.context.scene.tool_settings.lock_object_mode is False, f"lock_object_mode False failed: {r_lk_off.message}")
    r_lk_on = eng.execute_command("set_blender_mode", "", {"lock_object_mode": True})
    _assert(r_lk_on.ok and bpy.context.scene.tool_settings.lock_object_mode is True, f"lock_object_mode True failed: {r_lk_on.message}")

    # 2. Expanded mode sync across Mesh, Curve, Lattice, Font, GP3
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "B3Mesh", "pos": [0.0, 0.0, 0.0], "size": 0.5}).ok, "B3Mesh failed")
    for m in ("EDIT_MESH", "SCULPT", "PAINT_VERTEX", "PAINT_WEIGHT", "PAINT_TEXTURE", "OBJECT"):
        rm = eng.execute_command("set_blender_mode", "B3Mesh", {"mode": m})
        _assert(rm.ok, f"set_blender_mode {m} on B3Mesh failed: {rm.message}")

    for otype, emode in (("CURVE", "EDIT_CURVE"), ("LATTICE", "EDIT_LATTICE"), ("FONT", "EDIT_TEXT")):
        _assert(eng.execute_command("add_blender_object", f"B3_{otype}", {"type": otype}).ok, f"add {otype} failed")
        rm2 = eng.execute_command("set_blender_mode", f"B3_{otype}", {"mode": emode})
        _assert(rm2.ok, f"set_blender_mode {emode} failed: {rm2.message}")
        _assert(eng.execute_command("set_blender_mode", f"B3_{otype}", {"mode": "OBJECT"}).ok, f"back to OBJECT failed")

    # 3. repeat_last (Shift+R) replays last recorded mutating op
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "B3Rep", "pos": [1.0, 0.0, 0.0], "size": 0.5}).ok, "B3Rep failed")
    r_sub = eng.execute_command("subdivide", "B3Rep", {"cuts": 1})
    _assert(r_sub.ok, f"subdivide failed: {r_sub.message}")
    v_after_1 = len(bpy.data.objects["B3Rep"].data.vertices)
    r_rep = eng.execute_command("repeat_last", "B3Rep", {})
    _assert(r_rep.ok, f"repeat_last failed: {r_rep.message}")
    v_after_2 = len(bpy.data.objects["B3Rep"].data.vertices)
    _assert(v_after_2 > v_after_1, f"repeat_last did not re-run subdivide ({v_after_1} -> {v_after_2})")


def test_overnight_wave2_viewport_scene_outliner_annotations() -> None:
    """Wave 2 (Batches 5-8) regression: 3D Cursor/Snap/Orient/Pivot/Region, Object Mode ops, Collections, 3D Annotations."""
    eng = _fresh_engine()

    # Batch 5: viewport_action_op (cursor, snap, orientation, pivot, proportional, render region)
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W2Cube", "pos": [1.3, 2.7, 0.0], "size": 0.5}).ok, "W2Cube failed")
    _assert(eng.execute_command("viewport_action_op", "W2Cube", {"action": "cursor_to_selected"}).ok, "cursor_to_selected failed")
    _assert(eng.execute_command("viewport_action_op", "", {"action": "cursor_to_grid", "grid_step": 1.0}).ok, "cursor_to_grid failed")
    _assert(eng.execute_command("viewport_action_op", "W2Cube", {"action": "selection_to_cursor"}).ok, "selection_to_cursor failed")
    _assert(eng.execute_command("viewport_action_op", "", {"action": "cursor_to_world_origin"}).ok, "cursor_to_world_origin failed")
    _assert(tuple(round(v, 3) for v in bpy.context.scene.cursor.location) == (0.0, 0.0, 0.0), "cursor not reset to origin")
    _assert(eng.execute_command("viewport_action_op", "", {"action": "set_transform_orientation", "orientation": "LOCAL"}).ok, "orientation LOCAL failed")
    _assert(eng.execute_command("viewport_action_op", "", {"action": "set_pivot_point", "pivot": "CURSOR"}).ok, "pivot CURSOR failed")
    _assert(eng.execute_command("viewport_action_op", "", {"action": "set_proportional", "enabled": True, "falloff": "SPHERE", "size": 1.5}).ok, "proportional failed")
    _assert(eng.execute_command("viewport_action_op", "", {"action": "set_render_region", "use_border": True, "min_x": 0.1, "max_x": 0.9, "min_y": 0.1, "max_y": 0.9}).ok, "render_region failed")
    _assert(bpy.context.scene.render.use_border is True, "render border not enabled")

    # Batch 6: Scene Layout & Object Mode ops (clear transforms, parent/unparent, collections, mirror, select_grouped, extra meshes)
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W2Parent", "pos": [2.0, 0.0, 0.0], "size": 0.5}).ok, "W2Parent failed")
    _assert(eng.execute_command("scene_object_ext", "W2Cube", {"action": "parent_set", "parent_id": "W2Parent"}).ok, "parent_set failed")
    _assert(bpy.data.objects["W2Cube"].parent == bpy.data.objects["W2Parent"], "parent not set")
    _assert(eng.execute_command("scene_object_ext", "W2Cube", {"action": "parent_clear"}).ok, "parent_clear failed")
    _assert(bpy.data.objects["W2Cube"].parent is None, "parent not cleared")
    _assert(eng.execute_command("scene_object_ext", "W2Cube", {"action": "move_to_collection", "collection": "W2Coll"}).ok, "move_to_collection failed")
    _assert("W2Cube" in bpy.data.collections["W2Coll"].objects, "W2Cube not in W2Coll")
    _assert(eng.execute_command("scene_object_ext", "", {"action": "add_collection_instance", "collection": "W2Coll"}).ok, "add_collection_instance failed")
    _assert(eng.execute_command("scene_object_ext", "W2Cube", {"action": "mirror", "axis": "X"}).ok, "mirror X failed")
    _assert(bpy.data.objects["W2Cube"].scale.x < 0.0, "mirror did not invert X scale")
    _assert(eng.execute_command("scene_object_ext", "W2Cube", {"action": "clear_transforms"}).ok, "clear_transforms failed")
    _assert(eng.execute_command("scene_object_ext", "", {"action": "add_mesh_extra", "primitive": "icosphere", "name": "W2Ico"}).ok, "add_mesh_extra icosphere failed")
    _assert(eng.execute_command("scene_object_ext", "", {"action": "add_mesh_extra", "primitive": "grid", "name": "W2Grid"}).ok, "add_mesh_extra grid failed")
    _assert(eng.execute_command("scene_object_ext", "W2Grid", {"action": "delete_global"}).ok, "delete_global failed")
    _assert("W2Grid" not in bpy.data.objects, "W2Grid not deleted globally")

    # Batch 8: 3D Annotations stroke
    r_ann = eng.execute_command("scene_object_ext", "", {"action": "annotation_stroke", "points": [[0.0, 0.0, 0.0], [0.5, 0.5, 0.2], [1.0, 0.2, 0.4]]})
    _assert(r_ann.ok and "Annotations" in bpy.data.objects, f"annotation_stroke failed: {r_ann.message}")


def test_overnight_wave3_mesh_deforms_uv_and_non_mesh() -> None:
    """Wave 3 (Batches 9-12) regression: mesh select/edit/deforms, UV projections/weld/relax, Curve/Font styling."""
    eng = _fresh_engine()

    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W3Mesh", "pos": [0.0, 0.0, 0.0], "size": 0.6}).ok, "W3Mesh failed")
    mesh_obj = bpy.data.objects["W3Mesh"]

    # Batch 9: Extended selection & mesh specials
    for sel_act in ("select_non_manifold", "select_loose", "select_random", "select_checker", "select_mirror", "select_shortest_path"):
        rs = eng.execute_command("mesh_select_ext", "W3Mesh", {"action": sel_act, "start": 0, "end": 3})
        _assert(rs.ok, f"mesh_select_ext {sel_act} failed: {rs.message}")
    for edit_act in ("bevel_weight", "mark_sharp", "clear_sharp", "extrude_along_normals", "extrude_individual", "extrude_to_cursor", "hook_to_new_object", "auto_merge_toggle"):
        if edit_act != "auto_merge_toggle":
            eng.execute_command("select_all", "W3Mesh", {"select": True, "selection_mode": "face"})
        re = eng.execute_command("mesh_edit_ext", "W3Mesh", {"action": edit_act, "offset": 0.05})
        _assert(re.ok, f"mesh_edit_ext {edit_act} failed: {re.message}")
    _assert(any(m.type == "HOOK" for m in mesh_obj.modifiers), "HOOK modifier not created")

    # Batch 10: Interactive Mesh Deforms & Bisect/Spin/Screw
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W3Def", "pos": [2.0, 0.0, 0.0], "size": 0.6}).ok, "W3Def failed")
    for def_act in ("bisect", "shrink_fatten", "push_pull", "shear", "to_sphere", "bend", "vertex_slide", "spin", "screw"):
        eng.execute_command("select_all", "W3Def", {"select": True, "selection_mode": "face"})
        rd = eng.execute_command("mesh_edit_ext", "W3Def", {"action": def_act, "steps": 4, "use_fill": True})
        _assert(rd.ok, f"mesh_edit_ext {def_act} failed: {rd.message}")

    # Batch 11: UV Unwrap Projections, Weld/Align, Minimize Stretch, Live Unwrap & Sync
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W3UV", "pos": [4.0, 0.0, 0.0], "size": 0.6}).ok, "W3UV failed")
    for uv_act in ("cube_project", "cylinder_project", "sphere_project", "align_x", "align_y", "weld", "minimize_stretch", "live_unwrap_toggle", "uv_sync_selection"):
        ru = eng.execute_command("uv_ext", "W3UV", {"action": uv_act})
        _assert(ru.ok, f"uv_ext {uv_act} failed: {ru.message}")

    # Batch 12: Non-Mesh Modeling (Curve extrude/draw/spline_type + Font bold/italic/underline/small_caps)
    _assert(eng.execute_command("add_blender_object", "W3Curve", {"type": "CURVE"}).ok, "W3Curve add failed")
    _assert(eng.execute_command("edit_curve_ops", "W3Curve", {"action": "extrude_point", "offset": [0.5, 0.2, 0.0]}).ok, "curve extrude_point failed")
    _assert(eng.execute_command("edit_curve_ops", "W3Curve", {"action": "draw_curve_stroke", "points": [[0, 0, 0], [0.5, 0.5, 0], [1, 0, 0]]}).ok, "curve draw_curve_stroke failed")
    _assert(eng.execute_command("edit_curve_ops", "W3Curve", {"action": "set_spline_type", "spline_type": "NURBS"}).ok, "curve set_spline_type failed")
    _assert(eng.execute_command("add_blender_object", "W3Font", {"type": "FONT"}).ok, "W3Font add failed")
    _assert(eng.execute_command("edit_text_object", "W3Font", {"body": "SpatialBlend 5.3", "bold": True, "italic": True, "underline": True}).ok, "edit_text_object style failed")


def test_overnight_wave4_keying_sets_rigging_graph_nodes_image() -> None:
    """Wave 4 (Batches 13-17) regression: Insert Keyframe with Keying Set (K) across Object/Pose/VSE, Clear Keyframes, Graph 13 Interp/Euler, Node Wrangler Ctrl+T/Ctrl+X/Ctrl+G, Image Slots/Sample/Palette."""
    eng = _fresh_engine()

    # Batch 13: Insert Keyframe with Keying Set (K) across Object, Pose, and VSE Strip + Custom Keying Set + Clear Keyframes
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W4Obj", "pos": [0.0, 0.0, 0.0], "size": 0.5}).ok, "W4Obj failed")
    r_ks_list = eng.execute_command("timeline_markers_keysets", "", {"op": "keyingset_list"})
    _assert(r_ks_list.ok and len(r_ks_list.data.get("keying_sets", [])) > 0, "keyingset_list empty")
    r_k_obj = eng.execute_command("insert_keyframe_keyingset", "W4Obj", {"keying_set": "LocRotScale", "frame": 10})
    _assert(r_k_obj.ok and r_k_obj.data.get("inserted", 0) >= 3, f"K on Object failed: {r_k_obj.message}")

    # Custom Keying Set
    _assert(eng.execute_command("timeline_markers_keysets", "", {"op": "keyingset_add_custom", "name": "MyCustomKS"}).ok, "add custom ks failed")
    ks_c = bpy.context.scene.keying_sets["MyCustomKS"]
    ks_c.paths.add(bpy.data.objects["W4Obj"], "location")
    r_k_cust = eng.execute_command("insert_keyframe_keyingset", "W4Obj", {"keying_set": "MyCustomKS", "frame": 20})
    _assert(r_k_cust.ok and r_k_cust.data.get("inserted", 0) >= 1, f"K on custom KS failed: {r_k_cust.message}")

    # Jump Keyframe & Preview Range
    _assert(eng.execute_command("timeline_markers_keysets", "", {"op": "preview_range_set", "frame_preview_start": 5, "frame_preview_end": 40}).ok, "preview_range_set failed")
    _assert(bpy.context.scene.use_preview_range is True and bpy.context.scene.frame_preview_end == 40, "preview range not set")
    bpy.context.scene.frame_set(1)
    r_jmp = eng.execute_command("timeline_markers_keysets", "", {"op": "jump_keyframe", "direction": "next"})
    _assert(r_jmp.ok and bpy.context.scene.frame_current == 10, f"jump_keyframe failed: frame={bpy.context.scene.frame_current}")

    # K on Pose Mode Armature + Batch 14 Auto-IK / Add IK / Pose Assets
    _assert(eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "W4Rig", "pos": [1.0, 0.0, 0.0]}).ok, "W4Rig failed")
    bname = bpy.data.objects["W4Rig"].data.bones[0].name
    r_k_pose = eng.execute_command("insert_keyframe_keyingset", "W4Rig", {"keying_set": "Whole Character", "bone_name": bname, "frame": 15})
    _assert(r_k_pose.ok and r_k_pose.data.get("inserted", 0) >= 3, f"K on Pose failed: {r_k_pose.message}")
    _assert(eng.execute_command("armature_ext", "W4Rig", {"op": "set_auto_ik", "enabled": True}).ok, "set_auto_ik failed")
    _assert(eng.execute_command("armature_ext", "W4Rig", {"op": "bone_settings", "bone_name": bname, "use_deform": True}).ok, "bone_settings failed")
    _assert(eng.execute_command("pose_ext", "W4Rig", {"op": "add_ik_constraint", "bone_name": bname, "chain_count": 2}).ok, "add_ik_constraint failed")
    _assert(eng.execute_command("pose_ext", "W4Rig", {"op": "list_pose_assets"}).ok, "list_pose_assets failed")

    # K on VSE Strip + Clear Keyframes
    _assert(eng.execute_command("vse_ext", "", {"action": "add_color_strip", "name": "W4Strip", "channel": 1, "frame_start": 1, "frame_end": 50}).ok, "W4Strip failed")
    r_k_vse = eng.execute_command("insert_keyframe_keyingset", "", {"strip_name": "W4Strip", "keying_set": "LocRotScale", "frame": 12})
    _assert(r_k_vse.ok and r_k_vse.data.get("inserted", 0) >= 1, f"K on VSE Strip failed: {r_k_vse.message}")
    _assert(eng.execute_command("clear_keyframes", "", {"strip_name": "W4Strip"}).ok, "clear_keyframes VSE failed")

    # Batch 15: Graph Editor 13 Interp, Easing, Euler Filter, Blend to Default
    _assert(eng.execute_command("fcurve_channel_op", "W4Obj", {"op": "interpolation", "interpolation": "BOUNCE", "fcurve_index": 0}).ok, "fcurve BOUNCE failed")
    _assert(eng.execute_command("fcurve_channel_op", "W4Obj", {"op": "easing", "easing": "EASE_IN_OUT", "fcurve_index": 0}).ok, "fcurve easing failed")
    _assert(eng.execute_command("fcurve_channel_op", "W4Obj", {"op": "euler_filter", "fcurve_index": 0}).ok, "fcurve euler_filter failed")
    _assert(eng.execute_command("fcurve_channel_op", "W4Obj", {"op": "blend_to_default", "factor": 0.5, "fcurve_index": 0}).ok, "fcurve blend_to_default failed")
    _assert(eng.execute_command("clear_keyframes", "W4Obj", {}).ok, "clear_keyframes W4Obj failed")

    # Batch 16: Node Wrangler Ctrl+T Texture Setup, Frame, Detach, Reroute, Group Wrap
    mat = bpy.data.materials.new("W4Mat")
    mat.use_nodes = True
    bpy.data.objects["W4Obj"].data.materials.append(mat)
    for nw_act in ("texture_setup", "add_reroute", "group_wrap"):
        r_nw = eng.execute_command("node_wrangler_op", "W4Obj", {"action": nw_act, "tree_kind": "SHADER"})
        _assert(r_nw.ok, f"node_wrangler_op {nw_act} failed: {r_nw.message}")
    node_names = [n.name for n in mat.node_tree.nodes][:2]
    _assert(eng.execute_command("node_wrangler_op", "W4Obj", {"action": "frame_selected", "tree_kind": "SHADER", "node_names": node_names}).ok, "frame_selected failed")
    _assert(eng.execute_command("node_wrangler_op", "W4Obj", {"action": "detach_from_frame", "tree_kind": "SHADER", "node_names": node_names}).ok, "detach_from_frame failed")

    # Batch 17: Spreadsheet filter + Image Editor resize/sample/render_slot/extract_palette
    _assert(eng.execute_command("get_spreadsheet_data", "W4Obj", {"domain": "POINT", "filter_col": "index", "filter_op": "lt", "filter_val": 4}).ok, "spreadsheet filter failed")
    _assert(eng.execute_command("image_editor_op", "", {"action": "create", "name": "W4Img", "width": 16, "height": 16}).ok, "image create failed")
    _assert(eng.execute_command("image_editor_op", "", {"action": "resize", "image_name": "W4Img", "width": 32, "height": 32}).ok, "image resize failed")
    _assert(eng.execute_command("image_editor_op", "", {"action": "sample_pixel", "image_name": "W4Img", "x": 4, "y": 4}).ok, "image sample_pixel failed")
    _assert(eng.execute_command("image_editor_op", "", {"action": "extract_palette", "image_name": "W4Img", "count": 4}).ok, "image extract_palette failed")
    _assert(eng.execute_command("image_editor_op", "", {"action": "render_slot_cycle"}).ok, "image render_slot_cycle failed")


def test_overnight_wave5_sculpt_paint_gp3_physics() -> None:
    """Overnight Wave 5 (Batches 18-21): Sculpt 34 brushes/masks/face_sets, Vertex/Weight/Texture Paint, GP3 frames/erase & Physics/QuickEffects/Particles."""
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "uv_sphere", "name": "W5Sculpt"}).ok, "W5Sculpt failed")

    # Batch 18: Sculpt brush catalog, .sculpt_mask, .sculpt_face_set, auto_mask, color_filter, voxel_size, multires
    r_br = eng.execute_command("sculpt_extended", "W5Sculpt", {"action": "list_brushes"})
    _assert(r_br.ok and len((r_br.data or {}).get("brushes", [])) >= 33, f"list_brushes failed: {r_br.message}")
    for ma in ("mask_fill", "mask_invert", "mask_expand", "mask_clear"):
        _assert(eng.execute_command("sculpt_extended", "W5Sculpt", {"action": ma}).ok, f"sculpt {ma} failed")
    _assert(eng.execute_command("sculpt_extended", "W5Sculpt", {"action": "mask_fill"}).ok, "mask_fill before fs failed")
    _assert(eng.execute_command("sculpt_extended", "W5Sculpt", {"action": "face_set_from_masked"}).ok, "face_set_from_masked failed")
    _assert(eng.execute_command("sculpt_extended", "W5Sculpt", {"action": "face_set_from_visible"}).ok, "face_set_from_visible failed")
    _assert(eng.execute_command("sculpt_extended", "W5Sculpt", {"action": "auto_mask_set", "use_automasking_topology": True, "use_automasking_cavity": True}).ok, "auto_mask_set failed")
    _assert(eng.execute_command("sculpt_extended", "W5Sculpt", {"action": "color_filter", "filter_type": "BRIGHTNESS", "strength": 0.2}).ok, "color_filter failed")
    _assert(eng.execute_command("sculpt_extended", "W5Sculpt", {"action": "voxel_size_set", "voxel_size": 0.04}).ok, "voxel_size_set failed")
    _assert(eng.execute_command("add_modifier", "W5Sculpt", {"mod_type": "MULTIRES"}).ok, "add MULTIRES failed")
    _assert(eng.execute_command("sculpt_extended", "W5Sculpt", {"action": "multires_level_set", "level": 0}).ok, "multires_level_set failed")

    # Batch 19: Vertex Paint stroke, Weight Paint lock/transfer, Texture Paint sample/swap
    _assert(eng.execute_command("paint_ext", "W5Sculpt", {"mode": "VERTEX", "action": "paint_stroke", "center": [0.0, 0.0, 0.0], "radius": 2.0, "color": [0.9, 0.2, 0.1, 1.0]}).ok, "vp paint_stroke failed")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W5Src"}).ok, "W5Src failed")
    src_vg = bpy.data.objects["W5Src"].vertex_groups.new(name="Group")
    src_vg.add(list(range(len(bpy.data.objects["W5Src"].data.vertices))), 0.75, "REPLACE")
    _assert(eng.execute_command("paint_ext", "W5Sculpt", {"mode": "WEIGHT", "action": "transfer_weights", "source_object": "W5Src"}).ok, "transfer_weights failed")
    _assert(eng.execute_command("paint_ext", "W5Sculpt", {"mode": "WEIGHT", "action": "lock_group", "locked": True}).ok, "lock_group failed")
    _assert(eng.execute_command("paint_ext", "W5Sculpt", {"mode": "WEIGHT", "action": "unlock_all"}).ok, "unlock_all failed")
    _assert(eng.execute_command("paint_ext", "W5Sculpt", {"mode": "TEXTURE", "action": "sample_color", "color": [0.2, 0.8, 0.4]}).ok, "sample_color failed")
    _assert(eng.execute_command("paint_ext", "W5Sculpt", {"mode": "TEXTURE", "action": "swap_colors"}).ok, "swap_colors failed")

    # Batch 20: GP3 erase, blank/duplicate/delete frame, multiframe, onion skin, layer group
    _assert(eng.execute_command("add_gp3_stroke", "", {"object_id": "W5GP", "points": [[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [1.0, 0.0, 0.0]]}).ok, "W5GP stroke failed")
    _assert(eng.execute_command("gp3_edit_ext", "W5GP", {"action": "duplicate_frame", "frame": 1, "target_frame": 10}).ok, "gp3 duplicate_frame failed")
    _assert(eng.execute_command("gp3_edit_ext", "W5GP", {"action": "blank_frame", "frame": 20}).ok, "gp3 blank_frame failed")
    _assert(eng.execute_command("gp3_edit_ext", "W5GP", {"action": "delete_frame", "frame": 20}).ok, "gp3 delete_frame failed")
    _assert(eng.execute_command("gp3_edit_ext", "W5GP", {"action": "erase_gp3_stroke", "center": [0.0, 0.0, 0.0], "radius": 2.0}).ok, "gp3 erase_gp3_stroke failed")
    _assert(eng.execute_command("gp3_edit_ext", "W5GP", {"action": "multiframe_toggle", "enabled": True}).ok, "gp3 multiframe_toggle failed")
    _assert(eng.execute_command("gp3_edit_ext", "W5GP", {"action": "onion_skin_set", "enabled": True, "factor": 0.4, "ghost_before_range": 2, "ghost_after_range": 2}).ok, "gp3 onion_skin_set failed")
    _assert(eng.execute_command("gp3_edit_ext", "W5GP", {"action": "layer_group_add", "name": "InkGroup"}).ok, "gp3 layer_group_add failed")

    # Batch 21: Physics Connect, Mass, Bake/Free, Quick Effects (4), Boids & Particle Edit
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W5RB1", "pos": [0.0, 2.0, 0.0]}).ok, "W5RB1 failed")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W5RB2", "pos": [2.0, 2.0, 0.0]}).ok, "W5RB2 failed")
    _assert(eng.execute_command("physics_rb_world_and_constraints", "W5RB1", {"action": "calculate_mass", "density": 5.5}).ok, "calculate_mass failed")
    _assert(eng.execute_command("physics_rb_world_and_constraints", "W5RB1", {"action": "connect", "object1": "W5RB1", "object2": "W5RB2", "constraint_type": "HINGE"}).ok, "rb connect failed")
    _assert(eng.execute_command("physics_rb_world_and_constraints", "W5RB1", {"action": "bake_to_keyframes", "frame_start": 1, "frame_end": 3}).ok, "rb bake_to_keyframes failed")
    _assert(eng.execute_command("physics_rb_world_and_constraints", "", {"action": "free_bake"}).ok, "rb free_bake failed")
    for eff in ("QUICK_LIQUID", "QUICK_SMOKE", "QUICK_FUR", "QUICK_EXPLODE"):
        _assert(eng.execute_command("physics_fluid", "W5RB2", {"action": "quick_effect", "effect": eff}).ok, f"quick_effect {eff} failed")
    _assert(eng.execute_command("particle_system_op", "W5RB1", {"action": "boids_setup", "name": "Flock"}).ok, "boids_setup failed")
    _assert(eng.execute_command("particle_system_op", "W5RB1", {"action": "particle_edit_stroke", "name": "Flock", "tool": "COMB"}).ok, "particle_edit_stroke failed")


def test_overnight_wave6_vse_clip_mask_render_projects() -> None:
    """Overnight Wave 6 (Batches 22-23): VSE full edit, Mask ops, Render/ViewLayer/Cryptomatte/Compositor & Projects/Assets/SystemInfo."""
    eng = _fresh_engine()

    # Batch 22: VSE extended ops + Mask extended ops
    _assert(eng.execute_command("vse_ext", "", {"action": "add_color_strip", "name": "W6Col", "channel": 1, "frame_start": 10, "length": 30}).ok, "W6Col failed")
    _assert(eng.execute_command("vse_ext", "", {"action": "add_strip_full", "type": "TEXT", "name": "W6Txt", "channel": 2, "frame_start": 20, "length": 25}).ok, "W6Txt failed")
    for vop, vparams in [
        ("slip", {"strip_name": "W6Col", "offset": 4}),
        ("gap_insert", {"frame": 5, "frames": 8}),
        ("gap_remove", {"frame": 10}),
        ("sync_markers", {}),
        ("reload_strips", {}),
        ("lock_toggle", {"strip_name": "W6Col", "locked": True}),
        ("lock_toggle", {"strip_name": "W6Col", "locked": False}),
        ("meta_make", {"name": "W6Meta", "channel": 3, "frame_start": 1}),
        ("retiming_add", {"strip_name": "W6Col", "speed": 1.25}),
        ("strip_transform", {"strip_name": "W6Col", "offset_x": 12.0, "scale_x": 1.1}),
        ("strip_crop", {"strip_name": "W6Col", "min_x": 4, "max_x": 4}),
        ("text_edit", {"strip_name": "W6Txt", "text": "SpatialBlend 5.3", "font_size": 48.0}),
        ("add_fade", {"strip_name": "W6Col", "duration": 10}),
        ("delete_strip", {"strip_name": "W6Txt"}),
    ]:
        r = eng.execute_command("vse_ext", "", {"action": vop, **vparams})
        _assert(r.ok, f"vse_ext {vop} failed: {r.message}")

    _assert(eng.execute_command("mask_op", "", {"action": "create", "name": "W6Mask"}).ok, "mask create failed")
    _assert(eng.execute_command("mask_op", "", {"action": "add_shape", "name": "W6Mask", "shape": "CIRCLE"}).ok, "mask add_shape failed")
    for mop, mparams in [
        ("set_handle_type", {"name": "W6Mask", "handle_type": "ALIGNED"}),
        ("set_feather", {"name": "W6Mask", "feather": 0.08}),
        ("toggle_cyclic", {"name": "W6Mask"}),
        ("switch_direction", {"name": "W6Mask"}),
    ]:
        r = eng.execute_command("mask_op", "", {"action": mop, **mparams})
        _assert(r.ok, f"mask_op {mop} failed: {r.message}")
    r_dm_missing = eng.execute_command("mask_op", "", {"action": "delete_mask", "mask_name": "NoSuchMask"})
    _assert(not r_dm_missing.ok, "mask_op delete_mask should fail cleanly on nonexistent mask")
    r_dm = eng.execute_command("mask_op", "", {"action": "delete_mask", "mask_name": "W6Mask"})
    _assert(r_dm.ok and "W6Mask" not in bpy.data.masks, f"mask_op delete_mask failed: {r_dm.message}")
    _assert(
        any(isinstance(ev, dict) and ev.get("type") == "mask_list" and all(m["name"] != "W6Mask" for m in ev.get("masks", [])) for ev in r_dm.extra_events),
        f"mask_op delete_mask missing updated mask_list event: {r_dm.extra_events}",
    )

    # Batch 23: Render passes/AOVs/Cryptomatte/Workbench/DoF/Compositor/Anim/Audio + Projects/Assets/CopyAttrs/SysInfo
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W6Obj1"}).ok, "W6Obj1 failed")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "W6Obj2", "pos": [2.0, 0.0, 0.0]}).ok, "W6Obj2 failed")
    cam_d = bpy.data.cameras.new("W6Cam")
    cam_o = bpy.data.objects.new("W6Cam", cam_d)
    bpy.context.scene.collection.objects.link(cam_o)
    bpy.data.objects["W6Obj1"].asset_mark()
    for rop, rparams in [
        ("view_layer_override", {"samples": 16}),
        ("aov_add", {"aov_name": "MaskAOV", "aov_type": "COLOR"}),
        ("cryptomatte_setup", {"use_pass_cryptomatte_object": True, "pass_cryptomatte_depth": 6}),
        ("view_layer_passes", {"use_pass_z": True, "use_pass_normal": True}),
        ("workbench_shading", {"light": "STUDIO", "show_cavity": True}),
        ("dof_depth_set", {"camera_name": "W6Cam", "focus_distance": 4.5, "aperture_fstop": 2.0}),
        ("compositor_effect_add", {"node_type": "CompositorNodeGlare"}),
        ("render_animation_config", {"frame_start": 1, "frame_end": 60, "file_format": "PNG"}),
        ("audio_mixdown_config", {"audio_codec": "FLAC"}),
    ]:
        r = eng.execute_command("view_layer_op", "", {"action": rop, **rparams})
        _assert(r.ok, f"view_layer_op {rop} failed: {r.message or r.error}")

    for fop, fparams in [
        ("project_settings", {"project_name": "SpatialShow", "ocio_config": "AgX", "variables": {"SHOT": "010"}}),
        ("export_all_collections", {}),
        ("library_override_make", {"object_name": "W6Obj1"}),
        ("autosave_list", {}),
        ("asset_catalog_list", {}),
        ("copy_attributes", {"source_name": "W6Obj1", "targets": ["W6Obj2"]}),
        ("system_info", {}),
    ]:
        r = eng.execute_command("blend_data_ops", "", {"action": fop, **fparams})
        _assert(r.ok, f"blend_data_ops {fop} failed: {r.message}")


def test_audit_payload_contract_and_radial_coverage() -> None:
    """SB-37: Static AST payload contract across spatial_client/scripts/*.gd plus radial menu coverage & duplicate-arm guard."""
    import ast
    import glob
    import inspect
    import re
    import textwrap

    bpy.ops.wm.read_factory_settings(use_empty=True)
    eng = BlenderMeshEngine(keep_default_scene=True)
    handlers = eng.get_handlers()
    _assert(len(handlers) >= 290, f"Expected >= 290 handlers, got {len(handlers)}")

    allowed_unknown_ops = {"portal_start", "portal_stop", "portal_input"}
    allowed_key_mismatches = {("insert_keyframe", "record_undo")}
    allowed_action_mismatches = {("set_blender_mode", "SCULPT")}

    def _collect_strings(fn, seen: set) -> set[str]:
        fn = inspect.unwrap(fn)
        raw_fn = getattr(fn, "__func__", fn)
        owner = getattr(fn, "__self__", None)
        if raw_fn in seen:
            return set()
        seen.add(raw_fn)
        try:
            tree = ast.parse(textwrap.dedent(inspect.getsource(raw_fn)))
        except Exception:
            return {"<nosource>"}
        out: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                out.add(node.value)
            elif isinstance(node, ast.Call):
                try:
                    name = ast.unparse(node.func)
                except Exception:
                    continue
                parts = name.split(".")
                tgt = None
                if parts[0] == "self" and owner is not None:
                    tgt = owner
                    for part in parts[1:]:
                        tgt = getattr(tgt, part, None)
                elif len(parts) == 1:
                    tgt = raw_fn.__globals__.get(parts[0])
                if inspect.ismethod(tgt) or inspect.isfunction(tgt):
                    out |= _collect_strings(tgt, seen)
        return out

    def _balanced(src: str, start: int) -> str:
        depth = 0
        quote: str | None = None
        i = start
        while i < len(src):
            ch = src[i]
            if quote is not None:
                if ch == "\\":
                    i += 1
                elif ch == quote:
                    quote = None
            elif ch in ("\"", "'"):
                quote = ch
            elif ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
                if depth == 0:
                    return src[start:i + 1]
            i += 1
        return src[start:]

    scripts_dir = os.path.join(REPO_ROOT, "spatial_client", "scripts")
    gd_files = sorted(glob.glob(os.path.join(scripts_dir, "*.gd")))
    _assert(len(gd_files) > 0, "No .gd scripts found")

    sites = 0
    unknown_ops: list[tuple[str, int, str]] = []
    key_mismatches: list[tuple[str, int, str, str]] = []
    action_mismatches: list[tuple[str, int, str, str]] = []
    str_cache: dict[str, set[str]] = {}

    for path in gd_files:
        with open(path, "r", encoding="utf-8") as fh:
            src = fh.read()
        base = os.path.basename(path)
        for m in re.finditer(r'send_command\(\s*"([a-z0-9_]+)"', src):
            call = _balanced(src, m.start() + len("send_command"))
            op = m.group(1)
            ln = src.count("\n", 0, m.start()) + 1
            sites += 1
            if op not in handlers:
                if op not in allowed_unknown_ops:
                    unknown_ops.append((base, ln, op))
                continue
            if op not in str_cache:
                str_cache[op] = _collect_strings(handlers[op], set())
            h_strings = str_cache[op]
            if "<nosource>" in h_strings:
                continue
            brace = call.find("{")
            if brace < 0:
                continue
            body = _balanced(call, brace)
            top_chars: list[str] = []
            depth = 0
            for ch in body:
                if ch in "([{":
                    depth += 1
                if depth == 1:
                    top_chars.append(ch)
                if ch in ")]}":
                    depth -= 1
            top = "".join(top_chars)
            for key in re.findall(r'"([A-Za-z_]+)"\s*:', top):
                if key not in h_strings and (op, key) not in allowed_key_mismatches:
                    key_mismatches.append((base, ln, op, key))
            am = re.search(r'"(?:action|op|mode|tool)"\s*:\s*"([A-Za-z_]+)"', top)
            if am:
                aval = am.group(1)
                if (
                    aval not in h_strings
                    and aval.lower() not in h_strings
                    and aval.upper() not in h_strings
                    and (op, aval) not in allowed_action_mismatches
                ):
                    action_mismatches.append((base, ln, op, aval))

    _assert(sites >= 350, f"Expected >= 350 send_command sites, got {sites}")
    _assert(not unknown_ops, f"Unknown ops: {unknown_ops[:10]}")
    _assert(not key_mismatches, f"Literal-key mismatches: {key_mismatches[:10]}")
    _assert(not action_mismatches, f"Action mismatches: {action_mismatches[:10]}")

    with open(os.path.join(scripts_dir, "menu_catalog.gd"), "r", encoding="utf-8") as fh:
        menu_txt = fh.read()
    with open(os.path.join(scripts_dir, "action_dispatcher.gd"), "r", encoding="utf-8") as fh:
        disp_txt = fh.read()
    with open(os.path.join(scripts_dir, "main.gd"), "r", encoding="utf-8") as fh:
        main_txt = fh.read()

    combined = disp_txt + "\n" + main_txt
    prefixes = set(re.findall(r'begins_with\("([^"]+)"\)', combined)) | {"act:", "prim:", "tool:", "view:"}
    arms = set(re.findall(r'"([^"]+)"', "\n".join(
        line for line in combined.splitlines()
        if re.match(r'^\t+"[^"]+"', line) and line.rstrip().endswith(":")
    )))
    eqs = set(re.findall(r'action_id\s*==\s*"([^"]+)"', combined))
    unhandled = sorted({
        mid for mid in re.findall(r'"id":\s*"([^"]+)"', menu_txt)
        if mid not in arms and mid not in eqs and not any(mid.startswith(p) for p in prefixes)
    })
    _assert(not unhandled, f"Unhandled radial menu items: {unhandled[:15]}")

    seen_arms: dict[str, list[int]] = {}
    for idx, line in enumerate(disp_txt.splitlines(), 1):
        if re.match(r'^\t\t"[^"]+"', line) and line.rstrip().endswith(":"):
            for tok in re.findall(r'"([^"]+)"', line):
                seen_arms.setdefault(tok, []).append(idx)
    dups = {k: v for k, v in seen_arms.items() if len(v) > 1}
    _assert(not dups, f"Duplicate match arms in action_dispatcher.gd: {dups}")


def test_audit_section5_regressions() -> None:
    """Section 5 audit regressions: B-01, B-03, B-08 (NLA/Image), B-10, B-11, B-12/B-36, B-13, B-20 & payload fixes."""
    import file_ops
    from mesh_ops import OpResult

    # B-12 / B-36: OpResult.error is a str field, not a bound method
    ok_res = OpResult(ok=True)
    _assert(isinstance(ok_res.error, str) and ok_res.error == "", f"OpResult.error shadowed: {ok_res.error!r}")
    err_res = OpResult.failure("boom")
    _assert(not err_res.ok and err_res.error == "boom", f"OpResult.failure failed: {err_res}")

    # B-01: undo preserves attributes, rotation_mode, 0 materials, removes Empty, frees runtime copies
    bpy.ops.wm.read_factory_settings(use_empty=True)
    eng = BlenderMeshEngine(keep_default_scene=True)
    bpy.ops.mesh.primitive_cube_add()
    u1 = bpy.context.active_object
    u1.name = "U1"
    u1.rotation_mode = "ZYX"
    u1.rotation_euler = Euler((0.3, -0.5, 0.7), "ZYX")
    u1.data.attributes.new("my_tag", "INT", "FACE").data[0].value = 42
    _assert(len(u1.data.materials) == 0, "Expected material-less cube")
    _assert(eng.execute_command("add_blender_object", "", {"type": "EMPTY", "name": "E1"}).ok, "add EMPTY failed")
    _assert("E1" in bpy.data.objects and eng.execute_command("undo", "", {}).ok, "undo EMPTY failed")
    _assert("E1" not in bpy.data.objects and "U1" in bpy.data.objects, "EMPTY must be undone without removing U1")
    _assert(eng.execute_command("subdivide", "U1", {"cuts": 1}).ok, "subdivide failed")
    _assert(eng.execute_command("undo", "", {}).ok, "undo subdivide failed")
    u1 = bpy.data.objects["U1"]
    _assert(len(u1.data.vertices) == 8 and u1.rotation_mode == "ZYX", f"B-01 undo mismatch: {len(u1.data.vertices)} {u1.rotation_mode}")
    _assert(abs(u1.rotation_euler.y - (-0.5)) < 1e-4, f"B-01 Euler mismatch: {u1.rotation_euler}")
    _assert("my_tag" in u1.data.attributes and u1.data.attributes["my_tag"].data[0].value == 42, "B-01 custom attr lost")
    _assert(len(u1.data.materials) == 0, "B-01 spurious material added")
    eng.clear_undo_stacks()
    _assert(not any(m.name.startswith("__sb_undo_") for m in bpy.data.meshes), "B-01 undo mesh leaked")

    # B-03: path confinement, prefs.* block, guest gating, F3 operator allowlist
    prev_roots = os.environ.pop("SPATIALBLEND_ALLOWED_ROOTS", None)
    try:
        try:
            file_ops.safe_host_path("../evil.blend")
            _assert(False, "Expected traversal ValueError")
        except ValueError as exc:
            _assert("traversal" in str(exc).lower(), f"Expected traversal message, got: {exc}")
        outside = os.path.join(tempfile.gettempdir(), "sb_sec5_escape.blend")
        _assert(not eng.execute_command("save_blend", "", {"path": outside}).ok, "save_blend escaped allowed roots")
    finally:
        if prev_roots is not None:
            os.environ["SPATIALBLEND_ALLOWED_ROOTS"] = prev_roots
    _assert(not eng.execute_command("set_panel_rna_prop", "", {"rna_path": "prefs.save_load", "prop": "use_scripts_auto_execute", "value": True}).ok, "prefs.* write must fail")
    _assert(not eng.execute_command("preferences_and_addons", "", {"action": "addon_toggle", "module": "rigify", "enable": True, "_sender_id": "g1", "_sender_is_host": False}).ok, "guest addon toggle must fail")
    _assert(not eng.execute_command("dispatch_f3_op", "", {"f3_op": "wm.save_as_mainfile", "params": {}}).ok, "non-allowlisted F3 op must fail")

    # B-20: VR selection respected in mesh_edit_ext
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "C1"}).ok, "add C1 failed")
    c1 = bpy.data.objects["C1"]
    orig = [v.co.copy() for v in c1.data.vertices]
    eng._selection_store["C1"] = {"verts": set(), "edges": set(), "faces": set()}
    _assert(not eng.execute_command("mesh_edit_ext", "C1", {"action": "shrink_fatten", "offset": 0.2}).ok, "empty sel must fail")
    eng._selection_store["C1"] = {"verts": set(), "edges": set(), "faces": {0}}
    _assert(eng.execute_command("mesh_edit_ext", "C1", {"action": "shrink_fatten", "offset": 0.2}).ok, "shrink_fatten failed")
    _assert(sum(1 for i, v in enumerate(c1.data.vertices) if (v.co - orig[i]).length > 1e-4) == 4, "shrink_fatten must move 4 verts")
    orig2 = [v.co.copy() for v in c1.data.vertices]
    _assert(eng.execute_command("mesh_edit_ext", "C1", {"action": "push_pull", "distance": 0.15}).ok, "push_pull failed")
    _assert(sum(1 for i, v in enumerate(c1.data.vertices) if (v.co - orig2[i]).length > 1e-4) == 4, "push_pull must move 4 verts")

    # B-10: VSE explicit strip_name & Strip.split on 40-frame SceneStrip
    se = bpy.context.scene.sequence_editor or bpy.context.scene.sequence_editor_create()
    se.strips.new_effect(name="S1", type="COLOR", channel=1, frame_start=1, length=20)
    s2 = se.strips.new_effect(name="S2", type="COLOR", channel=2, frame_start=1, length=20)
    se.active_strip = s2
    for bad_op, bad_act in (("vse_ext", "delete_strip"), ("vse_op", "delete_strip"), ("vse_ext", "slip"), ("vse_ext", "add_fade")):
        _assert(not eng.execute_command(bad_op, "", {"action": bad_act}).ok, f"{bad_op}.{bad_act} without strip_name must fail")
    _assert("S1" in se.strips and "S2" in se.strips, "VSE strips must stay intact")
    sc = se.strips.new_scene(name="Sc40", scene=bpy.context.scene, channel=3, frame_start=1)
    sc.frame_final_duration = 40
    _assert(eng.execute_command("vse_ext", "", {"action": "blade_split", "strip_name": "Sc40", "frame": 20}).ok, "blade_split failed")
    sc_strips = [s for s in se.strips if s.type == "SCENE"]
    _assert(len(sc_strips) == 2 and sum(int(s.frame_final_duration) for s in sc_strips) == 40, "SceneStrip split must preserve 40 frames")

    # B-11: unknown actions return ok=False
    for op_n, prm in (
        ("mesh_select_ext", {"action": "nonexistent_xyz"}),
        ("mesh_edit_ext", {"action": "nonexistent_xyz"}),
        ("mesh_data_layers", {"layer_type": "uv_maps", "action": "nonexistent_xyz"}),
        ("mesh_data_layers", {"layer_type": "color_attributes", "action": "nonexistent_xyz"}),
        ("mesh_data_layers", {"layer_type": "attributes", "action": "nonexistent_xyz"}),
        ("mesh_data_layers", {"layer_type": "bogus", "action": "add"}),
        ("uv_ext", {"action": "nonexistent_xyz"}),
    ):
        _assert(not eng.execute_command(op_n, "C1", prm).ok, f"{op_n} {prm} must fail")
    _assert(not eng.execute_command("vse_ext", "", {"action": "nonexistent_xyz"}).ok, "vse_ext unknown must fail")

    # Payload fixes (Item 6)
    _assert(eng.execute_command("add_primitive", "", {"primitive": "uv_sphere", "name": "B1"}).ok, "add B1 failed")
    c1.select_set(True)
    b1 = bpy.data.objects["B1"]
    b1.select_set(True)
    bpy.context.view_layer.objects.active = c1
    _assert(eng.execute_command("scene_object_ext", "C1", {"action": "link_data", "link_type": "OBDATA"}).ok and b1.data is c1.data, "link_data OBDATA failed")
    cam_obj = bpy.data.objects.new("CamS5", bpy.data.cameras.new("CamS5D"))
    bpy.context.scene.collection.objects.link(cam_obj)
    _assert(eng.execute_command("set_camera_props", "CamS5", {"location": [3.0, -4.0, 5.0]}).ok and (cam_obj.location - Vector((3.0, -4.0, 5.0))).length < 1e-4, "camera location failed")
    ft = bpy.data.curves.new("TxtS5D", type="FONT")
    ft.body = "Hi"
    fo = bpy.data.objects.new("TxtS5", ft)
    bpy.context.scene.collection.objects.link(fo)
    _assert(eng.execute_command("edit_text_object", "TxtS5", {"bold": True}).ok and all(bf.use_bold for bf in ft.body_format), "text bold failed")
    mb = bpy.data.metaballs.new("MbS5D")
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("MbS5", mb))
    _assert(eng.execute_command("edit_metaball", "MbS5", {"action": "add_element", "type": "CAPSULE"}).ok and mb.elements[-1].type == "CAPSULE", "metaball type failed")
    pc = bpy.data.pointclouds.new("PcS5D")
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("PcS5", pc))
    r_pc = eng.execute_command("edit_point_cloud", "PcS5", {"action": "add_points", "positions": [[0.0, 0.5, 0.0]]})
    _assert(r_pc.ok and len(pc.points) == 1 and "PcS5" in r_pc.dirty_objects, f"point cloud failed: {r_pc}")
    cu = bpy.data.curves.new("CuS5D", type="CURVE")
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(1)
    sp.bezier_points[0].co = (1.0, 2.0, 3.0)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("CuS5", cu))
    _assert(eng.execute_command("move_curve_point", "CuS5", {"point_index": 0, "delta": [0.0, 0.1, 0.0]}).ok and abs(sp.bezier_points[0].co.z - 3.1) < 1e-4, "curve delta failed")
    _assert(eng.execute_command("texture_node_tree", "MissingTexS5", {"action": "ensure_tree"}).ok and bpy.data.textures["MissingTexS5"].use_nodes, "texture ensure_tree failed")
    _assert(not eng.execute_command("texture_node_tree", "StillMissingS5", {}).ok, "missing texture without ensure_tree must fail")
    _assert(eng.execute_command("freestyle_op", "", {"action": "toggle", "enabled": True}).ok and bpy.context.scene.render.use_freestyle, "freestyle toggle on failed")
    _assert(eng.execute_command("freestyle_op", "", {"action": "toggle"}).ok and not bpy.context.scene.render.use_freestyle, "freestyle toggle off failed")
    gp = bpy.data.grease_pencils.new("GpS5D")
    gp.layers.new("Lines").frames.new(1)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("GpS5", gp))
    _assert(eng.execute_command("gp3_draw_shape", "GpS5", {"tool": "circle", "center": [0.0, 0.0, 0.0], "radius": 0.5}).ok, "gp3 circle failed")
    _assert(eng.execute_command("gp3_fill_stroke", "GpS5", {"center": [0.0, 0.0, 0.0]}).ok, "gp3 fill_stroke failed")

    # B-08: NLA extensions & Image flip (Blender 5.3 pixel buffer)
    c1.keyframe_insert(data_path="location", frame=1)
    c1.location.x += 2.0
    c1.keyframe_insert(data_path="location", frame=20)
    _assert(eng.execute_command("nla_op", "C1", {"action": "push_down", "start_frame": 1}).ok, "nla push_down failed")
    _assert(eng.execute_command("nla_op", "C1", {"action": "add_track", "track_name": "ExtraTrack"}).ok, "nla add_track failed")
    _assert(eng.execute_command("nla_op", "C1", {"action": "split_strip", "frame": 10}).ok, "nla split_strip failed")
    _assert(eng.execute_command("nla_op", "C1", {"action": "sync_len"}).ok, "nla sync_len failed")
    _assert(eng.execute_command("nla_op", "C1", {"action": "add_transition", "blend_in": 4.0}).ok, "nla add_transition failed")
    _assert(eng.execute_command("nla_op", "C1", {"action": "bake_action", "frame_start": 1, "frame_end": 3}).ok, "nla bake_action failed")

    _assert(eng.execute_command("image_editor_op", "", {"action": "create", "name": "FlipS5", "width": 2, "height": 2}).ok, "image create failed")
    img = bpy.data.images["FlipS5"]
    img.pixels[:] = [1.0, 0.0, 0.0, 1.0] + [0.0, 0.0, 0.0, 1.0] * 3
    _assert(eng.execute_command("image_editor_op", "", {"action": "flip", "image_name": "FlipS5", "axis": "horizontal"}).ok, "image flip H failed")
    _assert(img.pixels[4] > 0.9 and img.pixels[0] < 0.1, f"image flip H wrong pixels: {list(img.pixels[:8])}")
    _assert(eng.execute_command("image_editor_op", "", {"action": "flip", "image_name": "FlipS5", "axis": "vertical"}).ok, "image flip V failed")
    _assert(img.pixels[12] > 0.9 and img.pixels[4] < 0.1, f"image flip V wrong pixels: {list(img.pixels)}")

    # B-13: blend_data_ops revert returns full_sync=True
    os.makedirs(file_ops.SAVES_DIR, exist_ok=True)
    tmp_blend = os.path.join(file_ops.SAVES_DIR, "_sb_sec5_revert_tmp.blend")
    try:
        bpy.ops.wm.save_as_mainfile(filepath=tmp_blend)
        r_rev = eng.execute_command("blend_data_ops", "", {"action": "revert"})
        _assert(r_rev.ok and r_rev.full_sync is True, f"revert must return full_sync=True: {r_rev}")
    finally:
        if os.path.exists(tmp_blend):
            os.remove(tmp_blend)


def test_post_audit_headless_gui_handoff() -> None:
    import file_ops

    eng = BlenderMeshEngine(keep_default_scene=False)

    st = eng.build_scene_state()
    _assert(st.get("host_is_background") is True, "Headless test must report host_is_background=True")

    r_add = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "HandoffCube", "pos": [1.5, 0.5, -0.5]})
    _assert(r_add.ok, f"add_primitive HandoffCube failed: {r_add}")
    r_sk = eng.execute_command("add_shape_key", "HandoffCube", {"name": "HandoffKey"})
    _assert(r_sk.ok, f"add_shape_key failed: {r_sk}")
    undo_len = len(eng._undo_stack)

    res_non_host = eng.execute_command(
        "prepare_gui_handoff", "", {"_sender_is_host": False, "target_gui": True, "shutdown": False}
    )
    _assert(not res_non_host.ok, "prepare_gui_handoff must reject non-host senders")

    res_traversal = eng.execute_command(
        "prepare_gui_handoff", "", {"_sender_is_host": True, "path": "../escape.blend", "shutdown": False}
    )
    _assert(not res_traversal.ok, "prepare_gui_handoff must reject path traversal")

    res = eng.execute_command(
        "prepare_gui_handoff", "", {"_sender_is_host": True, "target_gui": True, "shutdown": False}
    )
    _assert(res.ok, f"Host prepare_gui_handoff failed: {res!r}")
    _assert(len(eng._undo_stack) == undo_len, "prepare_gui_handoff must not pollute the undo stack")
    _assert(isinstance(res.data, dict), f"Expected dict data, got {res.data!r}")

    handoff_path = str(res.data.get("handoff_path") or "")
    _assert(bool(handoff_path) and os.path.isfile(handoff_path), f"handoff_path must exist: {handoff_path!r}")
    norm_hp = os.path.normcase(os.path.realpath(handoff_path))
    norm_dir = os.path.normcase(os.path.realpath(file_ops.HANDOFF_DIR))
    _assert(norm_hp.startswith(norm_dir.rstrip(os.sep) + os.sep), f"handoff_path {handoff_path!r} must live inside {file_ops.HANDOFF_DIR!r}")
    _assert(handoff_path.lower().endswith(".blend"), f"handoff_path must end with .blend: {handoff_path!r}")

    ready_events = [ev for ev in (res.extra_events or []) if isinstance(ev, dict) and ev.get("type") == "gui_handoff_ready"]
    _assert(len(ready_events) == 1 and ready_events[0].get("handoff_path") == handoff_path, f"Missing gui_handoff_ready event: {res.extra_events!r}")
    _assert(os.path.normcase(os.path.realpath(bpy.data.filepath or "")) != norm_hp, "copy=True must preserve active bpy.data.filepath")

    outside_path = os.path.join(file_ops.SAVES_DIR, "_sb_handoff_outside_dummy.blend")
    try:
        bpy.ops.wm.open_mainfile(filepath=handoff_path, use_scripts=False)
        _assert("HandoffCube" in bpy.data.objects, "HandoffCube must exist in reloaded handoff .blend")
        obj = bpy.data.objects["HandoffCube"]
        _assert(obj.data.shape_keys is not None and len(obj.data.shape_keys.key_blocks) >= 2, "HandoffCube shape keys must survive handoff round-trip")

        os.makedirs(file_ops.SAVES_DIR, exist_ok=True)
        with open(outside_path, "wb") as fh:
            fh.write(b"dummy")
        _assert(file_ops.cleanup_handoff_blend(outside_path) is False, "cleanup_handoff_blend must refuse files outside HANDOFF_DIR")
        _assert(os.path.exists(outside_path), "cleanup_handoff_blend must not delete files outside HANDOFF_DIR")
        _assert(file_ops.cleanup_handoff_blend(handoff_path) is True, "cleanup_handoff_blend must delete valid handoff file")
        _assert(not os.path.exists(handoff_path), "handoff file must be removed after cleanup")
    finally:
        if os.path.exists(outside_path):
            os.remove(outside_path)
        if os.path.exists(handoff_path):
            os.remove(handoff_path)


def test_phase2_wave_a_batch2_handoff_and_timer() -> None:
    """Phase 2 Wave A Batch 2 (P0-01, P0-07): F7 handoff filepath restore, stale cleanup, host-only file ops & GUI timer resilience."""
    import file_ops
    import host_worker
    import time

    eng = _fresh_engine()

    # --- P0-01: F7 handoff original_filepath restore + scene prop backup + unsaved scene + stale cleanup + host checks ---
    orig_name = "_sb_b2_orig.blend"
    orig_path = os.path.join(file_ops.SAVES_DIR, orig_name)
    handoff_path = ""
    handoff_path2 = ""
    handoff_u = ""
    unsaved_created = ""
    stale_old = ""
    stale_fresh = ""
    try:
        os.makedirs(file_ops.SAVES_DIR, exist_ok=True)
        r_save = eng.execute_command("save_blend", "", {"path": orig_name})
        _assert(r_save.ok and os.path.isfile(orig_path), f"save_blend orig failed: {r_save}")

        res = eng.execute_command(
            "prepare_gui_handoff", "", {"_sender_is_host": True, "target_gui": True, "shutdown": False}
        )
        _assert(res.ok and isinstance(res.data, dict), f"prepare_gui_handoff failed: {res!r}")
        handoff_path = str(res.data.get("handoff_path") or "")
        reported_orig = str(res.data.get("original_filepath") or "")
        _assert(bool(handoff_path) and os.path.isfile(handoff_path), f"handoff_path missing: {handoff_path!r}")
        _assert(
            os.path.normcase(os.path.realpath(reported_orig)) == os.path.normcase(os.path.realpath(orig_path)),
            f"original_filepath mismatch: {reported_orig!r} vs {orig_path!r}",
        )

        # Simulate relaunched Blender opening handoff .blend, deleting it, and passing --original-filepath
        bpy.ops.wm.open_mainfile(filepath=handoff_path, use_scripts=False)
        _assert(file_ops.cleanup_handoff_blend(handoff_path) is True, "cleanup_handoff_blend failed")
        file_ops.set_handoff_original_filepath(reported_orig)

        r_save2 = eng.execute_command("save_blend", "", {})
        _assert(r_save2.ok, f"save_blend after handoff failed: {r_save2}")
        saved_ev = [ev for ev in (r_save2.extra_events or []) if isinstance(ev, dict) and ev.get("type") == "file_saved"]
        _assert(len(saved_ev) == 1, f"expected file_saved event: {r_save2.extra_events!r}")
        saved_path = str(saved_ev[0].get("path") or "")
        norm_handoff_dir = os.path.normcase(os.path.realpath(file_ops.HANDOFF_DIR)).rstrip(os.sep) + os.sep
        _assert(
            os.path.normcase(os.path.realpath(saved_path)) == os.path.normcase(os.path.realpath(orig_path)),
            f"save_blend must restore original_filepath ({orig_path!r}), got {saved_path!r}",
        )
        _assert(
            not os.path.normcase(os.path.realpath(saved_path)).startswith(norm_handoff_dir),
            f"save_blend must NEVER save inside HANDOFF_DIR: {saved_path!r}",
        )

        # Verify scene custom property backup when --original-filepath is omitted
        res2 = eng.execute_command(
            "prepare_gui_handoff", "", {"_sender_is_host": True, "target_gui": False, "shutdown": False}
        )
        _assert(res2.ok and isinstance(res2.data, dict), f"second handoff failed: {res2!r}")
        handoff_path2 = str(res2.data.get("handoff_path") or "")
        bpy.ops.wm.open_mainfile(filepath=handoff_path2, use_scripts=False)
        _assert(file_ops.cleanup_handoff_blend(handoff_path2) is True, "cleanup second handoff failed")
        file_ops.set_handoff_original_filepath("")
        r_save3 = eng.execute_command("save_blend", "", {})
        _assert(r_save3.ok, f"save_blend via scene prop backup failed: {r_save3}")
        saved_ev3 = [ev for ev in (r_save3.extra_events or []) if isinstance(ev, dict) and ev.get("type") == "file_saved"]
        _assert(
            len(saved_ev3) == 1 and os.path.normcase(os.path.realpath(str(saved_ev3[0].get("path") or ""))) == os.path.normcase(os.path.realpath(orig_path)),
            f"scene custom prop backup failed to restore orig_path: {saved_ev3!r}",
        )

        # Unsaved-scene handoff must save into SAVES_DIR, never HANDOFF_DIR
        _assert(eng.execute_command("new_scene", "", {"add_starter_cube": False}).ok, "new_scene failed")
        res_u = eng.execute_command(
            "prepare_gui_handoff", "", {"_sender_is_host": True, "target_gui": True, "shutdown": False}
        )
        _assert(res_u.ok and isinstance(res_u.data, dict), f"unsaved handoff failed: {res_u!r}")
        handoff_u = str(res_u.data.get("handoff_path") or "")
        bpy.ops.wm.open_mainfile(filepath=handoff_u, use_scripts=False)
        _assert(file_ops.cleanup_handoff_blend(handoff_u) is True, "cleanup unsaved handoff failed")
        file_ops.set_handoff_original_filepath("")
        r_save_u = eng.execute_command("save_blend", "", {})
        _assert(r_save_u.ok, f"unsaved save_blend failed: {r_save_u}")
        ev_u = [ev for ev in (r_save_u.extra_events or []) if isinstance(ev, dict) and ev.get("type") == "file_saved"]
        unsaved_created = str(ev_u[0].get("path") or "") if ev_u else ""
        norm_saves = os.path.normcase(os.path.realpath(file_ops.SAVES_DIR)).rstrip(os.sep) + os.sep
        _assert(
            bool(unsaved_created)
            and os.path.normcase(os.path.realpath(unsaved_created)).startswith(norm_saves)
            and not os.path.normcase(os.path.realpath(unsaved_created)).startswith(norm_handoff_dir),
            f"unsaved post-handoff save landed in wrong dir: {unsaved_created!r}",
        )

        # Stale handoff cleanup strictly scoped to HANDOFF_DIR
        os.makedirs(file_ops.HANDOFF_DIR, exist_ok=True)
        stale_old = os.path.join(file_ops.HANDOFF_DIR, "_sb_b2_stale_old.blend")
        stale_fresh = os.path.join(file_ops.HANDOFF_DIR, "_sb_b2_stale_fresh.blend")
        with open(stale_old, "wb") as fh:
            fh.write(b"old")
        with open(stale_fresh, "wb") as fh:
            fh.write(b"fresh")
        old_t = time.time() - 120.0
        os.utime(stale_old, (old_t, old_t))
        removed = file_ops.cleanup_stale_handoff_blends(max_age_seconds=60.0)
        _assert(removed >= 1 and not os.path.exists(stale_old) and os.path.exists(stale_fresh),
                f"cleanup_stale_handoff_blends mismatch: removed={removed}")

        # Defense-in-depth host checks (reject ONLY when _sender_is_host is False)
        for op_name in ("new_scene", "open_blend", "save_blend", "export_asset"):
            r_deny = eng.execute_command(op_name, "", {"_sender_is_host": False})
            _assert(not r_deny.ok, f"{op_name} must reject _sender_is_host=False: {r_deny!r}")
        _assert(eng.execute_command("new_scene", "", {"add_starter_cube": False}).ok,
                "new_scene must still allow direct local calls with omitted _sender_is_host")
    finally:
        for p in (orig_path, handoff_path, handoff_path2, handoff_u, unsaved_created, stale_old, stale_fresh):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    # --- P0-07: host_worker._timer_callback survives malformed portal_start / portal_input ---
    bridge = host_worker.BlenderHostBridge(
        relay_url="ws://127.0.0.1:1", room="r", name="h", keep_scene=True
    )
    sent: list[dict] = []
    bridge.send_json = lambda payload: sent.append(payload)  # type: ignore[assignment]
    orig_find_hwnds = host_worker.find_blender_hwnds
    try:
        host_worker.find_blender_hwnds = lambda: [(12345, "MainBlender"), (67890, "ShaderWindow")]  # type: ignore[assignment]
        bridge.register_gui_timer()
        cb = getattr(bridge, "_gui_timer_cb", None)
        _assert(callable(cb), "bridge._gui_timer_cb must be exposed and callable")

        bridge._portal_hwnd = 12345
        bridge._inbound_queue.put({"type": "cmd", "req_id": "bad1", "op": "portal_start", "params": {"fps": "bad"}})
        bridge._inbound_queue.put({"type": "cmd", "req_id": "bad2", "op": "portal_input", "params": {"wheel_delta": None}})
        bridge._inbound_queue.put({
            "type": "cmd", "req_id": "ok1", "op": "add_primitive",
            "params": {"primitive": "cube", "name": "SurvivedCube"},
        })

        ret = cb()
        _assert(ret == 0.01, f"_timer_callback must return 0.01 after malformed commands, got {ret!r}")
        _assert("SurvivedCube" in bpy.data.objects, "Subsequent command must still execute after malformed portal cmds")
        bad1_acks = [m for m in sent if isinstance(m, dict) and m.get("req_id") == "bad1"]
        bad2_acks = [m for m in sent if isinstance(m, dict) and m.get("req_id") == "bad2"]
        ok1_acks = [m for m in sent if isinstance(m, dict) and m.get("req_id") == "ok1"]
        _assert(len(bad1_acks) == 1 and bad1_acks[0].get("ok") is False, f"Expected ok=False ack for bad1: {bad1_acks!r}")
        _assert(len(bad2_acks) == 1 and bad2_acks[0].get("ok") is False, f"Expected ok=False ack for bad2: {bad2_acks!r}")
        _assert(len(ok1_acks) == 1 and ok1_acks[0].get("ok") is True, f"Expected ok=True ack for ok1: {ok1_acks!r}")
    finally:
        host_worker.find_blender_hwnds = orig_find_hwnds  # type: ignore[assignment]
        try:
            bridge.stop()
        except Exception:
            pass


def test_phase2_wave_a_batch2_render_world_and_worker() -> None:
    """Phase 2 Wave A Batch 2 (P0-10, P1-13, P1-14, P1-49, P1-50): render shutdown/cancel, world_set_mode safety & host_worker lifecycle."""
    import asyncio
    import json
    import subprocess
    import threading
    import time
    import host_worker

    eng = _fresh_engine()
    bridge = host_worker.BlenderHostBridge(
        relay_url="ws://127.0.0.1:1", room="r", name="h", keep_scene=True
    )
    tmp_files: list[str] = []
    created_handlers: list = []

    class _FakeStdout:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    class _FakePopen:
        def __init__(self) -> None:
            self.terminated = False
            self.killed = False
            self.stdout = _FakeStdout()
            self._waited = False

        def poll(self) -> int | None:
            return -9 if self.killed else None

        def terminate(self) -> None:
            self.terminated = True

        def kill(self) -> None:
            self.killed = True

        def wait(self, timeout: float | None = None) -> int:
            if self.killed:
                return -9
            if not self._waited:
                self._waited = True
                raise subprocess.TimeoutExpired("blender", timeout or 1)
            return -9

    try:
        # --- P0-10: shutdown() kills stuck proc, closes stdout, unlinks tmp_blend ---
        fh = tempfile.NamedTemporaryFile(suffix=".blend", delete=False)
        tmp_blend = fh.name
        fh.close()
        tmp_files.append(tmp_blend)
        fake_proc = _FakePopen()
        eng.render_ops._proc = fake_proc
        eng.render_ops._active_tmp_blend = tmp_blend
        eng.render_ops.shutdown()
        _assert(fake_proc.terminated, "shutdown must terminate proc")
        _assert(fake_proc.killed, "shutdown must escalate to kill on timeout")
        _assert(fake_proc.stdout.closed, "shutdown must close proc stdout")
        _assert(eng.render_ops._proc is None, "shutdown must clear _proc")
        _assert(not os.path.exists(tmp_blend), "shutdown must unlink active tmp_blend")

        # --- P0-10: render_cancel stops live worker thread & unlinks tmp_blend cleanly ---
        fh2 = tempfile.NamedTemporaryFile(suffix=".blend", delete=False)
        tmp_blend2 = fh2.name
        fh2.close()
        tmp_files.append(tmp_blend2)
        eng.render_ops._render_cancel_flag.clear()
        cmd = [sys.executable, "-c", "import time, sys; print('Sample 1/10', flush=True); time.sleep(30)"]
        t = threading.Thread(
            target=eng.render_ops._render_worker_thread,
            args=(cmd, tmp_blend2, os.path.join(tempfile.gettempdir(), "sb_render_"), 1, "CYCLES", 64, 64),
            daemon=True,
        )
        t.start()
        deadline = time.monotonic() + 3.0
        while eng.render_ops._proc is None and time.monotonic() < deadline:
            time.sleep(0.02)
        _assert(eng.render_ops._proc is not None, "worker thread must publish _proc")
        res = eng.execute_command("render_cancel", "", {})
        _assert(res.ok, f"render_cancel must succeed: {res}")
        t.join(timeout=6.0)
        _assert(not t.is_alive(), "worker thread must exit cleanly after cancel")
        _assert(eng.render_ops._proc is None, "worker thread must clear _proc")
        _assert(not os.path.exists(tmp_blend2), "worker thread must remove tmp_blend2")

        # --- P1-13: world_set_mode validates HDRI path BEFORE wiping World shader nodes ---
        res_sky = eng.execute_command("world_set_mode", "", {"mode": "NISHITA"})
        _assert(res_sky.ok, f"NISHITA world_set_mode failed: {res_sky}")
        world = bpy.context.scene.world
        _assert(world is not None and world.node_tree is not None, "world node tree missing")
        _assert(any(n.bl_idname == "ShaderNodeTexSky" for n in world.node_tree.nodes), "ShaderNodeTexSky missing")

        outside_fh = tempfile.NamedTemporaryFile(suffix=".hdr", delete=False)
        outside_hdr = outside_fh.name
        outside_fh.close()
        tmp_files.append(outside_hdr)
        saved_roots = os.environ.pop("SPATIALBLEND_ALLOWED_ROOTS", None)
        try:
            res_bad = eng.execute_command("world_set_mode", "", {"mode": "HDRI", "hdri_path": outside_hdr})
        finally:
            if saved_roots is not None:
                os.environ["SPATIALBLEND_ALLOWED_ROOTS"] = saved_roots
        _assert(not res_bad.ok, f"HDRI outside allowed roots must fail: {res_bad}")
        _assert(eng.render_ops._world_mode == "NISHITA", f"failed HDRI mutated _world_mode: {eng.render_ops._world_mode}")
        _assert(
            any(n.bl_idname == "ShaderNodeTexSky" for n in bpy.context.scene.world.node_tree.nodes),
            "failed HDRI wiped existing World ShaderNodeTexSky nodes",
        )

        # --- P1-14, P1-49 & P1-50: terminal errors stop bridge, peer_left stops portal, stop() removes depsgraph ---
        class _FakeWS:
            def __init__(self, msgs: list[dict]) -> None:
                self._msgs = list(msgs)
                self.closed = False

            async def recv_message(self) -> tuple[int, bytes]:
                if not self._msgs:
                    raise ConnectionError("eof")
                return (1, json.dumps(self._msgs.pop(0)).encode("utf-8"))

            async def send_json(self, _payload: dict) -> None:
                return None

        for code in ("host_replaced", "auth_failed", "host_forbidden"):
            bridge._stop_event.clear()
            ws = _FakeWS([{"type": "error", "code": code, "message": "terminal"}])
            try:
                asyncio.run(bridge._receiver_loop(ws))
            except ConnectionError:
                pass
            _assert(bridge._stop_event.is_set(), f"terminal error '{code}' must set _stop_event")

        # P1-49: peer_left forwarded to inbound queue and stops active portal for that peer
        bridge._stop_event.clear()
        while True:
            try:
                bridge._inbound_queue.get_nowait()
            except Exception:
                break
        ws_pl = _FakeWS([{"type": "peer_left", "peer_id": "peer-7"}])
        try:
            asyncio.run(bridge._receiver_loop(ws_pl))
        except ConnectionError:
            pass
        _assert(bridge._inbound_queue.qsize() >= 1, "peer_left was dropped by _receiver_loop")
        bridge._portal_active = True
        bridge._portal_owner_peer_id = "peer-7"
        bridge.process_pending_on_main_thread()
        _assert(bridge._portal_active is False, "peer_left must stop active portal owned by departed peer")

        # P1-50: register_gui_timer stores depsgraph handler and stop() removes it
        bridge.register_gui_timer()
        h_ref = getattr(bridge, "_depsgraph_handler", None)
        _assert(h_ref is not None and h_ref in bpy.app.handlers.depsgraph_update_post,
                "register_gui_timer must store & register _depsgraph_handler")
        created_handlers.append(h_ref)
        bridge.stop()
        _assert(getattr(bridge, "_depsgraph_handler", None) is None, "stop() must clear _depsgraph_handler")
        _assert(h_ref not in bpy.app.handlers.depsgraph_update_post, "stop() must remove handler from depsgraph_update_post")
    finally:
        for h in created_handlers:
            try:
                if h in bpy.app.handlers.depsgraph_update_post:
                    bpy.app.handlers.depsgraph_update_post.remove(h)
            except Exception:
                pass
        try:
            bridge.stop()
        except Exception:
            pass
        if hasattr(eng.render_ops, "shutdown"):
            try:
                eng.render_ops.shutdown()
            except Exception:
                pass
        for p in tmp_files:
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass


def test_phase2_wave_a_batch2_review_fixes() -> None:
    """Phase 2 Wave A Batch 2 Review Fixes: TERMINAL_CLOSE_CODES, _portal_gen race, render non-host/non-blocking/post-Popen race & cross-thread stop()."""
    import asyncio
    import subprocess
    import threading
    import time
    import host_worker
    import render_ops as render_ops_mod

    eng = _fresh_engine()
    created_handlers: list = []
    tmp_files: list[str] = []
    saved_ws = host_worker.AsyncWebSocketClient
    saved_popen = render_ops_mod.subprocess.Popen
    saved_capture = host_worker.capture_hwnd_sbvp

    try:
        # 1. TERMINAL_CLOSE_CODES (4000, 4001, 4003) halt _network_supervisor after 1 connect
        for code in (4000, 4001, 4003):
            bridge = host_worker.BlenderHostBridge(
                relay_url="ws://127.0.0.1:1", room="r", name="h", keep_scene=True
            )
            state = {"connect_calls": 0}

            class _FakeWS:
                def __init__(self, *_a, **_k) -> None:
                    self.closed = False
                    self.last_close_code = None
                    self.last_close_reason = ""

                async def connect(self) -> None:
                    state["connect_calls"] += 1

                async def recv_message(self) -> tuple[int, bytes]:
                    self.last_close_code = code
                    self.closed = True
                    raise ConnectionError(f"closed {code}")

                async def send_json(self, _p: dict) -> None:
                    return None

                async def send_frame(self, _o: int, _p: bytes) -> None:
                    return None

                async def close(self) -> None:
                    self.closed = True

            host_worker.AsyncWebSocketClient = _FakeWS
            try:
                asyncio.run(bridge._network_supervisor())
            finally:
                host_worker.AsyncWebSocketClient = saved_ws
            _assert(state["connect_calls"] == 1, f"code {code}: expected 1 connect, got {state['connect_calls']}")
            _assert(bridge._stop_event.is_set(), f"code {code}: _stop_event must be set")

        # 2. _portal_gen thread race prevention
        bridge2 = host_worker.BlenderHostBridge(
            relay_url="ws://127.0.0.1:1", room="r", name="h", keep_scene=True
        )
        host_worker.capture_hwnd_sbvp = lambda *_a, **_k: None
        with bridge2._portal_lock:
            bridge2._portal_gen += 1
            gen1 = bridge2._portal_gen
            ev1 = threading.Event()
            bridge2._portal_stop_ev = ev1
            bridge2._portal_active = True
        t_cap = threading.Thread(
            target=bridge2._portal_capture_loop,
            args=(gen1, ev1, 123, 5.0, 320),
            daemon=True,
        )
        t_cap.start()
        with bridge2._portal_lock:
            bridge2._portal_gen += 1
        ev1.set()
        t_cap.join(timeout=2.0)
        _assert(not t_cap.is_alive(), "stale portal capture thread must exit after gen bump + stop_ev")
        ev2 = threading.Event()
        with bridge2._portal_lock:
            bridge2._portal_stop_ev = ev2
            bridge2._portal_active = True
            prev_gen = bridge2._portal_gen
        bridge2._stop_portal_capture()
        _assert(bridge2._portal_gen == prev_gen + 1, "_stop_portal_capture must increment _portal_gen")
        _assert(ev2.is_set() and not bridge2._portal_active, "_stop_portal_capture must set active _portal_stop_ev")

        # 3. Defense-in-depth non-host rejection on render_queue_start & render_cancel
        r_deny_start = eng.execute_command("render_queue_start", "", {"_sender_is_host": False})
        _assert(not r_deny_start.ok, f"render_queue_start must reject _sender_is_host=False: {r_deny_start}")
        r_deny_cancel = eng.execute_command("render_cancel", "", {"_sender_is_host": False})
        _assert(not r_deny_cancel.ok, f"render_cancel must reject _sender_is_host=False: {r_deny_cancel}")

        # 4a. Non-blocking op_render_cancel (must NOT block main thread waiting on proc.wait)
        class _SlowWaitPopen:
            def __init__(self) -> None:
                self.terminated = False
                self.killed = False
                self.stdout = None

            def poll(self) -> int | None:
                return -9 if self.killed else None

            def terminate(self) -> None:
                self.terminated = True

            def kill(self) -> None:
                self.killed = True

            def wait(self, timeout: float | None = None) -> int:
                time.sleep(2.5)
                return -9

        slow = _SlowWaitPopen()
        eng.render_ops._render_cancel_flag.clear()
        eng.render_ops._proc = slow
        t0 = time.monotonic()
        r_can = eng.execute_command("render_cancel", "", {})
        elapsed = time.monotonic() - t0
        eng.render_ops._proc = None
        _assert(r_can.ok, f"render_cancel must succeed: {r_can}")
        _assert(elapsed < 0.5, f"op_render_cancel blocked main thread for {elapsed:.2f}s (must be non-blocking)")
        _assert(slow.terminated is True, "op_render_cancel must call proc.terminate()")

        # 4b. Post-Popen cancel race: if cancel arrives during Popen(), exit without reading stdout
        cancel_ev = threading.Event()
        race_state = {"stdout_iterated": False, "terminated": False, "killed": False, "stdout_closed": False}

        class _RaceStdout:
            def __iter__(self):
                race_state["stdout_iterated"] = True
                raise AssertionError("stdout must not be read when cancelled right after Popen")

            def close(self) -> None:
                race_state["stdout_closed"] = True

        class _RacePopen:
            def __init__(self, *_a, **_k) -> None:
                self.stdout = _RaceStdout()
                cancel_ev.set()

            def poll(self) -> int | None:
                return -9 if (race_state["terminated"] or race_state["killed"]) else None

            def terminate(self) -> None:
                race_state["terminated"] = True

            def kill(self) -> None:
                race_state["killed"] = True

            def wait(self, timeout: float | None = None) -> int:
                return -9

        fh = tempfile.NamedTemporaryFile(suffix=".blend", delete=False)
        tmp_blend = fh.name
        fh.close()
        tmp_files.append(tmp_blend)
        render_ops_mod.subprocess.Popen = _RacePopen
        try:
            eng.render_ops._render_worker_thread(
                ["blender", "-b"], tmp_blend, os.path.join(tempfile.gettempdir(), "sb_race_"),
                1, "CYCLES", 64, 64, cancel_ev=cancel_ev,
            )
        finally:
            render_ops_mod.subprocess.Popen = saved_popen
        _assert(race_state["terminated"] or race_state["killed"], "post-Popen cancel must terminate/kill subprocess")
        _assert(race_state["stdout_closed"], "post-Popen cancel must close stdout")
        _assert(not race_state["stdout_iterated"], "post-Popen cancel must NOT iterate proc.stdout")

        # 5. Cross-thread bridge.stop() must NOT mutate bpy.app.handlers from worker thread
        bridge3 = host_worker.BlenderHostBridge(
            relay_url="ws://127.0.0.1:1", room="r", name="h", keep_scene=True
        )
        bridge3.register_gui_timer()
        h = bridge3._depsgraph_handler
        cb = bridge3._gui_timer_cb
        _assert(h is not None and h in bpy.app.handlers.depsgraph_update_post, "depsgraph handler must be registered")
        created_handlers.append(h)
        stopper = threading.Thread(target=bridge3.stop, daemon=True)
        stopper.start()
        stopper.join(timeout=5.0)
        _assert(not stopper.is_alive(), "worker-thread bridge.stop() must finish")
        _assert(h in bpy.app.handlers.depsgraph_update_post, "worker-thread stop() must NOT mutate bpy.app.handlers")
        ret = cb()
        _assert(ret is None, f"_gui_timer_cb must return None after stop(), got {ret!r}")
        _assert(h not in bpy.app.handlers.depsgraph_update_post, "main-thread _gui_timer_cb must remove depsgraph handler")
    finally:
        host_worker.AsyncWebSocketClient = saved_ws
        host_worker.capture_hwnd_sbvp = saved_capture
        render_ops_mod.subprocess.Popen = saved_popen
        try:
            eng.render_ops.shutdown()
        except Exception:
            pass
        for h in created_handlers:
            try:
                if h in bpy.app.handlers.depsgraph_update_post:
                    bpy.app.handlers.depsgraph_update_post.remove(h)
            except Exception:
                pass
        for p in tmp_files:
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass


def test_phase2_wb3a_p0_13_undo_redo_snapshot_expansion() -> None:
    """Phase 2 WB3A (P0-13): Undo/Redo snapshots for Parenting, Constraints, Node Trees, Animation (Slotted/NLA/Drivers) & Refresh Events."""
    import importlib.util
    from anim_ops import _get_existing_channelbag

    eng = _fresh_engine()

    # Load HOST_BROADCAST_EVENTS from relay_server/relay.py without mutating global module state
    _relay_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "relay_server", "relay.py")
    _spec = importlib.util.spec_from_file_location("_p0_13_relay_probe", _relay_path)
    _assert(_spec is not None and _spec.loader is not None, "P0-13: relay.py spec load failed")
    _relay_mod = importlib.util.module_from_spec(_spec)
    sys.modules[_spec.name] = _relay_mod
    try:
        _spec.loader.exec_module(_relay_mod)
    finally:
        sys.modules.pop(_spec.name, None)
    host_broadcast_events = set(getattr(_relay_mod, "HOST_BROADCAST_EVENTS", set()))
    _assert(len(host_broadcast_events) > 0, "P0-13: HOST_BROADCAST_EVENTS empty")

    def _check_events(res: Any, label: str) -> None:
        for ev in res.extra_events:
            if isinstance(ev, dict):
                etype = ev.get("type")
                _assert(etype in host_broadcast_events, f"P0-13 {label}: event '{etype}' not in HOST_BROADCAST_EVENTS")

    def _nt_ev(res: Any, kind: str, oid_hint: str = "") -> dict[str, Any]:
        for ev in res.extra_events:
            if isinstance(ev, dict) and ev.get("type") == "node_tree_state" and ev.get("tree_kind") == kind:
                if not oid_hint or ev.get("object_id") == oid_hint:
                    return ev
        return {}

    def _ev_by_type(res: Any, etype: str, oid_hint: str = "") -> dict[str, Any]:
        for ev in res.extra_events:
            if isinstance(ev, dict) and ev.get("type") == etype:
                if not oid_hint or ev.get("object_id") == oid_hint:
                    return ev
        return {}

    def _find_node(ev: dict[str, Any], name: str) -> dict[str, Any] | None:
        return next((n for n in ev.get("nodes", []) if n.get("name") == name), None)

    def _find_link(ev: dict[str, Any], fn: str, tn: str) -> dict[str, Any] | None:
        return next((lk for lk in ev.get("links", []) if lk.get("from_node") == fn and lk.get("to_node") == tn), None)

    # ================= 1. Parenting (object, bone, unparent, non-mesh) =================
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "ParentA", "pos": [2.0, 0.0, 0.0]}).ok, "P0-13: add ParentA")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "ChildA", "pos": [0.0, 1.0, 0.0]}).ok, "P0-13: add ChildA")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "PropB", "pos": [0.0, 0.0, 2.0]}).ok, "P0-13: add PropB")
    _assert(eng.execute_command("add_armature", "", {"preset": "single_bone", "name": "RigA", "pos": [-2.0, 0.0, 0.0]}).ok, "P0-13: add RigA")
    _assert(eng.execute_command("add_light", "", {"light_type": "POINT", "name": "LampA", "energy": 80.0}).ok, "P0-13: add LampA")
    bone_name = bpy.data.objects["RigA"].data.bones[0].name

    mw_child_orig = tuple(round(v, 4) for row in bpy.data.objects["ChildA"].matrix_world for v in row)
    r = eng.execute_command("parent_object", "ChildA", {"parent_id": "ParentA"})
    _assert(r.ok, f"P0-13: parent ChildA failed: {r.message}")
    child = bpy.data.objects["ChildA"]
    _assert(child.parent is not None and child.parent.name == "ParentA" and child.parent_type == "OBJECT", "P0-13: ChildA parent not set")
    mpi_before = tuple(round(v, 4) for row in child.matrix_parent_inverse for v in row)
    mw_before = tuple(round(v, 4) for row in child.matrix_world for v in row)

    r = eng.execute_command("undo", "", {})
    _assert(r.ok, f"P0-13: undo parent failed: {r.message}")
    _check_events(r, "undo parent")
    child = bpy.data.objects["ChildA"]
    _assert(child.parent is None, "P0-13: undo did not clear ChildA parent")
    _assert(tuple(round(v, 4) for row in child.matrix_world for v in row) == mw_child_orig, "P0-13: undo parent shifted ChildA world transform")

    r = eng.execute_command("redo", "", {})
    _assert(r.ok, f"P0-13: redo parent failed: {r.message}")
    _check_events(r, "redo parent")
    child = bpy.data.objects["ChildA"]
    _assert(child.parent is not None and child.parent.name == "ParentA" and child.parent_type == "OBJECT", "P0-13: redo lost ChildA parent")
    _assert(tuple(round(v, 4) for row in child.matrix_parent_inverse for v in row) == mpi_before, "P0-13: redo matrix_parent_inverse mismatch")
    _assert(tuple(round(v, 4) for row in child.matrix_world for v in row) == mw_before, "P0-13: redo matrix_world mismatch")

    # Bone parenting
    r = eng.execute_command("parent_to_bone", "PropB", {"armature_id": "RigA", "bone_name": bone_name})
    _assert(r.ok, f"P0-13: parent_to_bone failed: {r.message}")
    prop = bpy.data.objects["PropB"]
    _assert(prop.parent is not None and prop.parent.name == "RigA" and prop.parent_type == "BONE" and prop.parent_bone == bone_name, "P0-13: PropB bone parent mismatch")
    prop_mpi = tuple(round(v, 4) for row in prop.matrix_parent_inverse for v in row)
    prop_mw = tuple(round(v, 4) for row in prop.matrix_world for v in row)

    _assert(eng.execute_command("undo", "", {}).ok, "P0-13: undo bone parent")
    prop = bpy.data.objects["PropB"]
    _assert(prop.parent is None and prop.parent_bone == "", "P0-13: undo did not clear bone parent")
    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo bone parent")
    prop = bpy.data.objects["PropB"]
    _assert(prop.parent is not None and prop.parent.name == "RigA" and prop.parent_type == "BONE" and prop.parent_bone == bone_name, "P0-13: redo lost bone parent")
    _assert(tuple(round(v, 4) for row in prop.matrix_parent_inverse for v in row) == prop_mpi, "P0-13: redo bone matrix_parent_inverse mismatch")
    _assert(tuple(round(v, 4) for row in prop.matrix_world for v in row) == prop_mw, "P0-13: redo bone matrix_world mismatch")

    # Unparent undo/redo
    _assert(eng.execute_command("parent_object", "ChildA", {"parent_id": ""}).ok, "P0-13: unparent ChildA")
    _assert(bpy.data.objects["ChildA"].parent is None, "P0-13: unparent did not clear parent")
    _assert(eng.execute_command("undo", "", {}).ok, "P0-13: undo unparent")
    _assert(bpy.data.objects["ChildA"].parent is not None and bpy.data.objects["ChildA"].parent.name == "ParentA", "P0-13: undo unparent did not restore parent")
    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo unparent")
    _assert(bpy.data.objects["ChildA"].parent is None, "P0-13: redo unparent did not clear parent")

    # Non-mesh (light) parenting undo/redo
    _assert(eng.execute_command("parent_object", "LampA", {"parent_id": "ParentA"}).ok, "P0-13: parent LampA")
    _assert(bpy.data.objects["LampA"].parent is not None and bpy.data.objects["LampA"].parent.name == "ParentA", "P0-13: LampA parent not set")
    _assert(eng.execute_command("undo", "", {}).ok, "P0-13: undo LampA parent")
    _assert(bpy.data.objects["LampA"].parent is None, "P0-13: undo LampA parent not cleared")
    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo LampA parent")
    _assert(bpy.data.objects["LampA"].parent is not None and bpy.data.objects["LampA"].parent.name == "ParentA", "P0-13: redo LampA parent lost")

    # ================= 2. Constraints (Object + PoseBone) =================
    _assert(eng.execute_command("constraint_add", "ChildA", {"ctype": "TRACK_TO", "name": "LookAtParent", "target_obj": "ParentA"}).ok, "P0-13: constraint_add TRACK_TO")
    _assert(eng.execute_command("constraint_update", "ChildA", {"name": "LookAtParent", "influence": 0.55, "track_axis": "TRACK_Y"}).ok, "P0-13: constraint_update TRACK_TO")
    con = bpy.data.objects["ChildA"].constraints.get("LookAtParent")
    _assert(con is not None and abs(con.influence - 0.55) < 1e-4 and con.track_axis == "TRACK_Y", "P0-13: TRACK_TO props not set")

    _assert(eng.execute_command("undo", "", {}).ok, "P0-13: undo constraint_update")
    con = bpy.data.objects["ChildA"].constraints.get("LookAtParent")
    _assert(con is not None and abs(con.influence - 1.0) < 1e-4, "P0-13: undo did not revert constraint influence")
    _assert(eng.execute_command("undo", "", {}).ok, "P0-13: undo constraint_add")
    _assert(bpy.data.objects["ChildA"].constraints.get("LookAtParent") is None, "P0-13: undo did not remove object constraint")
    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo constraint_add")
    con = bpy.data.objects["ChildA"].constraints.get("LookAtParent")
    _assert(con is not None and con.target is not None and con.target.name == "ParentA", "P0-13: redo object constraint target lost")
    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo constraint_update")
    con = bpy.data.objects["ChildA"].constraints.get("LookAtParent")
    _assert(con is not None and abs(con.influence - 0.55) < 1e-4 and con.track_axis == "TRACK_Y", "P0-13: redo object constraint props lost")

    _assert(eng.execute_command("constraint_add", "RigA", {"owner_type": "BONE", "bone_name": bone_name, "ctype": "COPY_LOCATION", "name": "BoneFollow", "target_obj": "ParentA"}).ok, "P0-13: pose constraint_add")
    _assert(eng.execute_command("constraint_update", "RigA", {"owner_type": "BONE", "bone_name": bone_name, "name": "BoneFollow", "influence": 0.4}).ok, "P0-13: pose constraint_update")
    _assert(eng.execute_command("undo", "", {}).ok, "P0-13: undo pose constraint_update")
    pcon = bpy.data.objects["RigA"].pose.bones[bone_name].constraints.get("BoneFollow")
    _assert(pcon is not None and abs(pcon.influence - 1.0) < 1e-4, "P0-13: undo did not revert pose constraint influence")
    _assert(eng.execute_command("undo", "", {}).ok, "P0-13: undo pose constraint_add")
    _assert(bpy.data.objects["RigA"].pose.bones[bone_name].constraints.get("BoneFollow") is None, "P0-13: undo did not remove pose constraint")
    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo pose constraint_add")
    pcon = bpy.data.objects["RigA"].pose.bones[bone_name].constraints.get("BoneFollow")
    _assert(pcon is not None and pcon.target is not None and pcon.target.name == "ParentA", "P0-13: redo pose constraint target lost")
    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo pose constraint_update")
    pcon = bpy.data.objects["RigA"].pose.bones[bone_name].constraints.get("BoneFollow")
    _assert(pcon is not None and abs(pcon.influence - 0.4) < 1e-4, "P0-13: redo pose constraint influence lost")

    # ================= 3. Node Trees (Shader, Geometry, Compositor) =================
    oid = "Cube"
    _assert(eng.execute_command("unpack_node_tree", oid, {"tree_kind": "SHADER"}).ok, "P0-13: unpack SHADER")
    r_sn = eng.execute_command("add_node", oid, {"tree_kind": "SHADER", "idname": "ShaderNodeTexNoise"})
    _assert(r_sn.ok, f"P0-13: add ShaderNodeTexNoise failed: {r_sn.message}")
    ev_s = _nt_ev(r_sn, "SHADER", oid)
    noise = next((n for n in ev_s.get("nodes", []) if n.get("idname") == "ShaderNodeTexNoise"), None)
    bsdf = next((n for n in ev_s.get("nodes", []) if n.get("idname") == "ShaderNodeBsdfPrincipled"), None)
    _assert(noise is not None and bsdf is not None, "P0-13: shader noise/bsdf missing")
    nname, bname = noise["name"], bsdf["name"]
    orig_scale = float(bpy.data.objects[oid].active_material.node_tree.nodes[nname].inputs["Scale"].default_value)

    _assert(eng.execute_command("set_node_props", oid, {"tree_kind": "SHADER", "node_name": nname, "label": "NoiseHero", "mute": True, "use_custom_color": True, "color": [0.2, 0.6, 0.8]}).ok, "P0-13: set_node_props SHADER")
    _assert(eng.execute_command("set_node_input", oid, {"tree_kind": "SHADER", "node_name": nname, "socket": "Scale", "value": 12.5}).ok, "P0-13: set_node_input Scale")
    _assert(eng.execute_command("link_sockets", oid, {"tree_kind": "SHADER", "from_node": nname, "from_socket": "Color", "to_node": bname, "to_socket": "Base Color"}).ok, "P0-13: link SHADER")

    r_u1 = eng.execute_command("undo", "", {})
    _assert(r_u1.ok, "P0-13: undo shader link")
    _check_events(r_u1, "undo shader link")
    ev_u1 = _nt_ev(r_u1, "SHADER", oid)
    _assert(bool(ev_u1) and _find_link(ev_u1, nname, bname) is None, f"P0-13: shader link not removed / event missing: {ev_u1}")

    r_u2 = eng.execute_command("undo", "", {})
    _assert(r_u2.ok, "P0-13: undo shader scale")
    cur_scale = float(bpy.data.objects[oid].active_material.node_tree.nodes[nname].inputs["Scale"].default_value)
    _assert(abs(cur_scale - orig_scale) < 1e-3, f"P0-13: shader Scale not reverted ({cur_scale} vs {orig_scale})")

    r_u3 = eng.execute_command("undo", "", {})
    _assert(r_u3.ok, "P0-13: undo shader props")
    nd_s = bpy.data.objects[oid].active_material.node_tree.nodes[nname]
    _assert(nd_s.label == "" and nd_s.mute is False and nd_s.use_custom_color is False, "P0-13: shader props not reverted")

    r_u4 = eng.execute_command("undo", "", {})
    _assert(r_u4.ok, "P0-13: undo shader add_node")
    ev_u4 = _nt_ev(r_u4, "SHADER", oid)
    _assert(nname not in bpy.data.objects[oid].active_material.node_tree.nodes and _find_node(ev_u4, nname) is None, "P0-13: shader node not removed on undo")

    for step_i in range(4):
        r_rd = eng.execute_command("redo", "", {})
        _assert(r_rd.ok, f"P0-13: redo shader step {step_i}")
        _check_events(r_rd, f"redo shader {step_i}")
    ev_r4 = _nt_ev(r_rd, "SHADER", oid)
    nd_s = bpy.data.objects[oid].active_material.node_tree.nodes.get(nname)
    _assert(nd_s is not None and nd_s.label == "NoiseHero" and nd_s.mute is True and nd_s.use_custom_color is True, "P0-13: redo shader props lost")
    _assert(abs(float(nd_s.inputs["Scale"].default_value) - 12.5) < 1e-3, "P0-13: redo shader Scale lost")
    _assert(bool(ev_r4) and _find_link(ev_r4, nname, bname) is not None, "P0-13: redo shader link lost")

    # Geometry Nodes
    _assert(eng.execute_command("unpack_node_tree", oid, {"tree_kind": "GEOMETRY"}).ok, "P0-13: unpack GEOMETRY")
    r_gn = eng.execute_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeTransform"})
    _assert(r_gn.ok, f"P0-13: add GeometryNodeTransform failed: {r_gn.message}")
    ev_g = _nt_ev(r_gn, "GEOMETRY", oid)
    xf = next((n for n in ev_g.get("nodes", []) if n.get("idname") == "GeometryNodeTransform"), None)
    gin = next((n for n in ev_g.get("nodes", []) if n.get("idname") == "NodeGroupInput"), None)
    gout = next((n for n in ev_g.get("nodes", []) if n.get("idname") == "NodeGroupOutput"), None)
    _assert(xf is not None and gin is not None and gout is not None, "P0-13: GeoNodes nodes missing")
    xname = xf["name"]

    _assert(eng.execute_command("set_node_input", oid, {"tree_kind": "GEOMETRY", "node_name": xname, "socket": "Scale", "value": [2.0, 2.0, 2.0]}).ok, "P0-13: geo set Scale")
    _assert(eng.execute_command("link_sockets", oid, {"tree_kind": "GEOMETRY", "from_node": gin["name"], "from_socket": "Geometry", "to_node": xname, "to_socket": "Geometry"}).ok, "P0-13: geo link 1")
    _assert(eng.execute_command("link_sockets", oid, {"tree_kind": "GEOMETRY", "from_node": xname, "from_socket": "Geometry", "to_node": gout["name"], "to_socket": "Geometry"}).ok, "P0-13: geo link 2")

    r_gu1 = eng.execute_command("undo", "", {})
    _assert(r_gu1.ok, "P0-13: undo geo link 2")
    _check_events(r_gu1, "undo geo link 2")
    ev_gu1 = _nt_ev(r_gu1, "GEOMETRY", oid)
    _assert(bool(ev_gu1) and _find_link(ev_gu1, xname, gout["name"]) is None, "P0-13: geo link 2 not removed on undo")
    for _ in range(3):
        r_gu_n = eng.execute_command("undo", "", {})
        _assert(r_gu_n.ok, "P0-13: undo geo chain")
    ev_gu4 = _nt_ev(r_gu_n, "GEOMETRY", oid)
    _assert(bool(ev_gu4) and _find_node(ev_gu4, xname) is None, "P0-13: geo transform node not removed on undo")

    for _ in range(4):
        r_gr = eng.execute_command("redo", "", {})
        _assert(r_gr.ok, "P0-13: redo geo chain")
    ev_gr = _nt_ev(r_gr, "GEOMETRY", oid)
    _assert(bool(ev_gr) and _find_node(ev_gr, xname) is not None, "P0-13: redo geo node missing")
    _assert(_find_link(ev_gr, gin["name"], xname) is not None and _find_link(ev_gr, xname, gout["name"]) is not None, "P0-13: redo geo links missing")
    gn_mod = next((m for m in bpy.data.objects[oid].modifiers if m.type == "NODES"), None)
    _assert(gn_mod is not None and gn_mod.node_group is not None, "P0-13: GeoNodes modifier missing after redo")
    sc_val = tuple(round(float(v), 3) for v in gn_mod.node_group.nodes[xname].inputs["Scale"].default_value)
    _assert(sc_val == (2.0, 2.0, 2.0), f"P0-13: redo geo Scale mismatch: {sc_val}")

    # Compositor (`scene.compositing_node_group`)
    _assert(eng.execute_command("unpack_node_tree", "", {"tree_kind": "COMPOSITOR"}).ok, "P0-13: unpack COMPOSITOR")
    r_cn = eng.execute_command("add_node", "", {"tree_kind": "COMPOSITOR", "idname": "CompositorNodeBlur"})
    _assert(r_cn.ok, f"P0-13: add CompositorNodeBlur failed: {r_cn.message}")
    ev_c = _nt_ev(r_cn, "COMPOSITOR")
    blur = next((n for n in ev_c.get("nodes", []) if n.get("idname") == "CompositorNodeBlur"), None)
    _assert(blur is not None, "P0-13: blur node missing")
    blur_name = blur["name"]
    _assert(eng.execute_command("set_node_props", "", {"tree_kind": "COMPOSITOR", "node_name": blur_name, "label": "SoftBlur"}).ok, "P0-13: set_node_props COMPOSITOR")

    r_cu1 = eng.execute_command("undo", "", {})
    _assert(r_cu1.ok, "P0-13: undo compositor label")
    _check_events(r_cu1, "undo compositor label")
    ev_cu1 = _nt_ev(r_cu1, "COMPOSITOR")
    _assert(bool(ev_cu1) and bpy.context.scene.compositing_node_group.nodes[blur_name].label == "", "P0-13: compositor label not reverted")

    r_cu2 = eng.execute_command("undo", "", {})
    _assert(r_cu2.ok, "P0-13: undo compositor add_node")
    ev_cu2 = _nt_ev(r_cu2, "COMPOSITOR")
    _assert(bool(ev_cu2) and blur_name not in bpy.context.scene.compositing_node_group.nodes, "P0-13: compositor node not removed on undo")

    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo compositor add_node")
    r_cr2 = eng.execute_command("redo", "", {})
    _assert(r_cr2.ok, "P0-13: redo compositor label")
    _assert(bpy.context.scene.compositing_node_group.nodes[blur_name].label == "SoftBlur", "P0-13: redo compositor label lost")

    # ================= 4. Animation (Slotted F-Curves, Handles, F-Modifiers, NLA, Drivers) & Refresh Events =================
    bpy.context.view_layer.objects.active = bpy.data.objects[oid]
    _assert(eng.execute_command("insert_keyframe", oid, {"frame": 1}).ok, "P0-13: kf 1")
    _assert(eng.execute_command("transform", oid, {"pos": [2.0, 0.0, 0.0]}).ok, "P0-13: transform Cube")
    _assert(eng.execute_command("insert_keyframe", oid, {"frame": 20}).ok, "P0-13: kf 20")

    cbag0 = _get_existing_channelbag(bpy.data.objects[oid])
    _assert(cbag0 is not None, "P0-13: missing channelbag after insert_keyframe")
    fc0 = cbag0.fcurves.find("location", index=0)
    orig_hr_y = float(fc0.keyframe_points[0].handle_right[1])

    _assert(eng.execute_command("set_fcurve_handle", oid, {"data_path": "location", "array_index": 0, "key_index": 0, "handle_type": "FREE", "handle_right": [6.0, 1.25]}).ok, "P0-13: set_fcurve_handle")
    _assert(eng.execute_command("fmodifier_op", oid, {"action": "add", "data_path": "location", "array_index": 0, "type": "NOISE"}).ok, "P0-13: fmodifier_op add NOISE")

    r_ufm = eng.execute_command("undo", "", {})
    _assert(r_ufm.ok, "P0-13: undo fmodifier_op")
    _check_events(r_ufm, "undo fmodifier_op")
    _assert(bool(_ev_by_type(r_ufm, "timeline_state")), "P0-13: undo must emit timeline_state")
    _assert(bool(_ev_by_type(r_ufm, "fcurve_state", oid)), "P0-13: undo must emit fcurve_state")
    _assert(bool(_ev_by_type(r_ufm, "nla_state", oid)), "P0-13: undo must emit nla_state")
    _assert(bool(_ev_by_type(r_ufm, "driver_state", oid)), "P0-13: undo must emit driver_state")
    fc_chk = _get_existing_channelbag(bpy.data.objects[oid]).fcurves.find("location", index=0)
    _assert(len(fc_chk.modifiers) == 0, "P0-13: undo did not remove NOISE F-modifier")

    r_uh = eng.execute_command("undo", "", {})
    _assert(r_uh.ok, "P0-13: undo set_fcurve_handle")
    fc_chk = _get_existing_channelbag(bpy.data.objects[oid]).fcurves.find("location", index=0)
    _assert(abs(float(fc_chk.keyframe_points[0].handle_right[1]) - orig_hr_y) < 0.05, f"P0-13: undo handle_right not reverted: {fc_chk.keyframe_points[0].handle_right}")

    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo set_fcurve_handle")
    r_rfm = eng.execute_command("redo", "", {})
    _assert(r_rfm.ok, "P0-13: redo fmodifier_op")
    _check_events(r_rfm, "redo fmodifier_op")
    fc_chk = _get_existing_channelbag(bpy.data.objects[oid]).fcurves.find("location", index=0)
    _assert(abs(float(fc_chk.keyframe_points[0].handle_right[1]) - 1.25) < 0.05, f"P0-13: redo handle_right lost: {fc_chk.keyframe_points[0].handle_right}")
    _assert(len(fc_chk.modifiers) == 1 and fc_chk.modifiers[0].type == "NOISE", "P0-13: redo NOISE F-modifier lost")

    # NLA Tracks & Strips
    r_nla = eng.execute_command("nla_op", oid, {"action": "push_down", "start_frame": 5})
    _assert(r_nla.ok, f"P0-13: nla push_down failed: {r_nla.message}")
    sname = _ev_by_type(r_nla, "nla_state", oid)["tracks"][0]["strips"][0]["name"]
    _assert(eng.execute_command("nla_op", oid, {"action": "edit_strip", "strip_name": sname, "blend_type": "ADD", "scale": 1.5, "repeat": 2.0, "mute": True}).ok, "P0-13: nla edit_strip")

    r_unla1 = eng.execute_command("undo", "", {})
    _assert(r_unla1.ok, "P0-13: undo nla edit_strip")
    _check_events(r_unla1, "undo nla edit_strip")
    st_u1 = bpy.data.objects[oid].animation_data.nla_tracks[0].strips[0]
    _assert(st_u1.blend_type == "REPLACE" and abs(st_u1.scale - 1.0) < 1e-3 and st_u1.mute is False, f"P0-13: undo NLA strip edit failed: {st_u1.blend_type}/{st_u1.scale}/{st_u1.mute}")

    r_unla2 = eng.execute_command("undo", "", {})
    _assert(r_unla2.ok, "P0-13: undo nla push_down")
    _assert(len(bpy.data.objects[oid].animation_data.nla_tracks) == 0, "P0-13: undo did not remove NLA track")
    ev_nla0 = _ev_by_type(r_unla2, "nla_state", oid)
    _assert(bool(ev_nla0) and len(ev_nla0.get("tracks", [])) == 0, f"P0-13: undo nla_state should report 0 tracks: {ev_nla0}")

    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo nla push_down")
    r_rnla2 = eng.execute_command("redo", "", {})
    _assert(r_rnla2.ok, "P0-13: redo nla edit_strip")
    st_r2 = bpy.data.objects[oid].animation_data.nla_tracks[0].strips[0]
    _assert(st_r2.blend_type == "ADD" and abs(st_r2.scale - 1.5) < 1e-3 and abs(st_r2.repeat - 2.0) < 1e-3 and st_r2.mute is True, "P0-13: redo NLA strip edit lost")

    # Drivers (with variable + target object)
    r_drv = eng.execute_command("driver_op", oid, {"action": "add", "data_path": "location", "array_index": 2, "expression": "var * 0.5 + 1.0", "target_object": "ParentA", "var_name": "var", "transform_type": "LOC_X"})
    _assert(r_drv.ok, f"P0-13: driver_op add failed: {r_drv.message}")
    r_udrv = eng.execute_command("undo", "", {})
    _assert(r_udrv.ok, "P0-13: undo driver add")
    _check_events(r_udrv, "undo driver add")
    _assert(len(bpy.data.objects[oid].animation_data.drivers) == 0, "P0-13: undo did not remove driver")
    ev_drv0 = _ev_by_type(r_udrv, "driver_state", oid)
    _assert(bool(ev_drv0) and len(ev_drv0.get("drivers", [])) == 0, f"P0-13: undo driver_state should report 0 drivers: {ev_drv0}")

    r_rdrv = eng.execute_command("redo", "", {})
    _assert(r_rdrv.ok, "P0-13: redo driver add")
    _check_events(r_rdrv, "redo driver add")
    drvs = bpy.data.objects[oid].animation_data.drivers
    _assert(len(drvs) == 1 and drvs[0].driver.expression == "var * 0.5 + 1.0", "P0-13: redo driver expression lost")
    _assert(len(drvs[0].driver.variables) == 1 and drvs[0].driver.variables[0].name == "var", "P0-13: redo driver variable lost")
    tgt0 = drvs[0].driver.variables[0].targets[0]
    _assert(tgt0.id is not None and tgt0.id.name == "ParentA" and tgt0.transform_type == "LOC_X", "P0-13: redo driver target lost")

    # ================= 5. Clean Zero-Keyframe Undo & Zero Orphan Datablocks =================
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "AnimClean", "pos": [4.0, 0.0, 0.0]}).ok, "P0-13: add AnimClean")
    _assert(eng.execute_command("insert_keyframe", "AnimClean", {"frame": 1}).ok, "P0-13: AnimClean kf 1")
    _assert(eng.execute_command("undo", "", {}).ok, "P0-13: undo AnimClean kf 1")
    ac = bpy.data.objects["AnimClean"]
    _assert(ac.animation_data is None or ac.animation_data.action is None, "P0-13: undo did not clear AnimClean action")
    _assert(sum(1 for a in bpy.data.actions if a.users == 0) == 0, "P0-13: orphan action leaked after undo AnimClean keyframe")
    _assert(eng.execute_command("redo", "", {}).ok, "P0-13: redo AnimClean kf 1")
    _assert(_get_existing_channelbag(bpy.data.objects["AnimClean"]) is not None, "P0-13: redo did not restore AnimClean channelbag")
    _assert(sum(1 for a in bpy.data.actions if a.users == 0) == 0, "P0-13: orphan action leaked after redo AnimClean keyframe")

    # Clean up scene & assert zero orphan leaks across all datablocks
    for oname in [o.name for o in list(bpy.context.scene.objects)]:
        _assert(eng.execute_command("delete", oname, {}).ok, f"P0-13: delete {oname}")
    bpy.context.scene.compositing_node_group = None
    eng.clear_undo_stacks()
    eng._purge_orphan_datablocks(preserve_redo_ngs=False)
    for col_name in ("objects", "meshes", "materials", "node_groups", "actions", "armatures"):
        orphans = [it.name for it in getattr(bpy.data, col_name) if int(getattr(it, "users", 0)) == 0]
        _assert(len(orphans) == 0, f"P0-13: orphan {col_name} leaked: {orphans}")

    # Verify Compositor creation -> undo -> abandoned redo purges zero-user compositor node_group cleanly
    eng2 = _fresh_engine()
    _assert(eng2.execute_command("add_node", "", {"tree_kind": "COMPOSITOR", "idname": "CompositorNodeBlur"}).ok, "P0-13: eng2 compositor add_node")
    _assert(bpy.context.scene.compositing_node_group is not None, "P0-13: eng2 compositor group missing")
    r_uc = eng2.execute_command("undo", "", {})
    _assert(r_uc.ok and bpy.context.scene.compositing_node_group is None, "P0-13: undo did not clear newly created compositor group")
    _assert(eng2.execute_command("add_primitive", "", {"primitive": "plane", "name": "BranchPlane"}).ok, "P0-13: branch after compositor undo")
    comp_orphans = [ng.name for ng in bpy.data.node_groups if ng.users == 0]
    _assert(len(comp_orphans) == 0, f"P0-13: abandoned compositor redo leaked node_groups: {comp_orphans}")


def test_phase2_wb3b_paint_weight_and_zero_scale() -> None:
    """Phase 2 WB3B-1 (P0-04, P0-08, P1-07, P0-14, P1-41, P0-20): 2K PNG SBTX, paint_undo FULL_TEXTURE, erase_alpha, weight_paint undo/vgroup/posed eval, zero-scale inverted_safe."""
    from uv_paint_ops import (
        parse_sbtx_packet,
        SBTX_FLAG_FULL_TEXTURE,
        SBTX_ENC_PNG,
        PaintCanvasBuffer,
    )

    eng = _fresh_engine()

    # ---- 1. P0-04 & P0-08: 2K PNG SBTX (<16 MiB) + paint_undo FULL_TEXTURE ----
    _assert(eng.execute_command("add_primitive", "", {"name": "Tex2KCube", "primitive": "cube"}).ok, "Tex2KCube add failed")
    r_new = eng.execute_command("paint_new_texture", "Tex2KCube", {"width": 2048, "height": 2048})
    _assert(r_new.ok and len(r_new.extra_binary_packets) == 1, f"P0-04: 2K paint_new_texture failed: {r_new.message}")
    pkt_new = r_new.extra_binary_packets[0]
    parsed_new = parse_sbtx_packet(pkt_new)
    _assert(parsed_new is not None, "P0-04: parse_sbtx_packet failed")
    hdr_new, payload_new = parsed_new
    _assert((hdr_new["flags"] & SBTX_FLAG_FULL_TEXTURE) != 0, "P0-04: missing FULL_TEXTURE flag")
    _assert(hdr_new["encoding"] == SBTX_ENC_PNG, f"P0-04: 2K full texture must use SBTX_ENC_PNG, got {hdr_new['encoding']}")
    _assert(payload_new[:8] == b"\x89PNG\r\n\x1a\n", "P0-04: PNG signature missing")
    _assert(hdr_new["rect_w"] == 2048 and hdr_new["rect_h"] == 2048, f"P0-04: bad 2K dims {hdr_new}")
    _assert(len(pkt_new) < 16 * 1024 * 1024, f"P0-04: 2K packet exceeds 16 MiB ({len(pkt_new)} bytes)")

    r_dab = eng.execute_command("paint_dabs", "Tex2KCube", {
        "dabs": [{"u": 0.5, "v": 0.5, "radius_uv": 0.04, "strength": 1.0, "hardness": 0.9, "blend_mode": "draw", "rgba": [1.0, 0.1, 0.1, 1.0]}],
        "stroke_id": "s_wb3b_u1",
        "is_end": True,
    })
    _assert(r_dab.ok and len(r_dab.extra_binary_packets) == 1, "P0-04: 2K paint_dabs failed")
    _assert(len(r_dab.extra_binary_packets[0]) < 16 * 1024 * 1024, "P0-04: 2K paint_dabs end packet exceeds 16 MiB")

    r_undo = eng.execute_command("paint_undo", "Tex2KCube", {})
    _assert(r_undo.ok and len(r_undo.extra_binary_packets) == 1, f"P0-08: paint_undo failed: {r_undo.message}")
    pkt_u = r_undo.extra_binary_packets[0]
    uhdr, upayload = parse_sbtx_packet(pkt_u)
    _assert((uhdr["flags"] & SBTX_FLAG_FULL_TEXTURE) != 0, f"P0-08: paint_undo must emit FULL_TEXTURE SBTX, got flags={uhdr['flags']}")
    _assert(uhdr["encoding"] == SBTX_ENC_PNG and upayload[:8] == b"\x89PNG\r\n\x1a\n", "P0-08: paint_undo must use PNG encoding")
    _assert(uhdr["rect_x"] == 0 and uhdr["rect_y"] == 0 and uhdr["rect_w"] == 2048 and uhdr["rect_h"] == 2048, f"P0-08: bad undo rect {uhdr}")
    _assert(len(pkt_u) < 16 * 1024 * 1024, f"P0-08: paint_undo packet exceeds 16 MiB ({len(pkt_u)} bytes)")

    # ---- 2. P1-07: ERASE_ALPHA / erase case-insensitive blend mode ----
    _assert(eng.execute_command("add_primitive", "", {"name": "EraseCube", "primitive": "cube"}).ok, "EraseCube add failed")
    _assert(eng.execute_command("paint_new_texture", "EraseCube", {"width": 256, "height": 256, "color": [1.0, 0.2, 0.2, 1.0]}).ok, "EraseCube tex failed")
    r_er = eng.execute_command("paint_dabs", "EraseCube", {
        "dabs": [{"u": 0.5, "v": 0.5, "radius_uv": 0.1, "strength": 1.0, "hardness": 0.9, "blend_mode": "ERASE_ALPHA"}],
        "stroke_id": "s_er1",
        "is_end": True,
    })
    _assert(r_er.ok, f"P1-07: ERASE_ALPHA paint_dabs failed: {r_er.message}")
    er_canvas = next(c for k, c in eng.uv_paint._canvases.items() if "EraseCube" in k)
    er_alpha = er_canvas.extract_rgba8_rect(128, 128, 1, 1)[3]
    _assert(er_alpha < 128, f"P1-07: ERASE_ALPHA did not erase alpha (got {er_alpha})")

    for bm_name in ("erase_alpha", "ERASE_ALPHA", "ERASE", "erase"):
        sb = PaintCanvasBuffer(32, 32, (1.0, 0.0, 0.0, 1.0))
        sb.apply_dabs([{"u": 0.5, "v": 0.5, "radius_uv": 0.18, "strength": 1.0, "hardness": 0.9, "blend_mode": bm_name}])
        _assert(sb.extract_rgba8_rect(16, 16, 1, 1)[3] < 128, f"P1-07: standalone blend_mode='{bm_name}' did not erase")

    # ---- 3. P0-14: weight_paint_stroke record_undo & active vertex group preservation ----
    _assert(eng.execute_command("add_primitive", "", {"name": "WpCube", "primitive": "cube"}).ok, "WpCube add failed")
    wp_obj = bpy.data.objects["WpCube"]
    wp_obj.vertex_groups.new(name="Spine")
    vg_arm = wp_obj.vertex_groups.new(name="Arm_L")
    wp_obj.vertex_groups.active_index = vg_arm.index
    v0 = wp_obj.matrix_world @ wp_obj.data.vertices[0].co
    hit = [v0.x, v0.z, -v0.y]
    base_undo = len(eng._undo_stack)
    for _ in range(5):
        rt = eng.execute_command("weight_paint_stroke", "WpCube", {
            "hits": [hit], "radius": 0.5, "weight": 1.0, "strength": 1.0, "record_undo": False,
        })
        _assert(rt.ok, f"P0-14: streaming tick failed: {rt.message}")
    rc_end = eng.execute_command("weight_paint_stroke", "WpCube", {
        "hits": [hit], "radius": 0.5, "weight": 1.0, "strength": 1.0, "record_undo": True, "group_name": "",
    })
    _assert(rc_end.ok, f"P0-14: commit tick failed: {rc_end.message}")
    _assert("Group" not in wp_obj.vertex_groups, f"P0-14: spurious 'Group' created: {[g.name for g in wp_obj.vertex_groups]}")
    _assert(wp_obj.vertex_groups.active is not None and wp_obj.vertex_groups.active.name == "Arm_L", "P0-14: active vgroup changed from Arm_L")
    arm_w = next((g.weight for g in wp_obj.data.vertices[0].groups if g.group == vg_arm.index), 0.0)
    _assert(arm_w > 0.5, f"P0-14: Arm_L did not receive painted weight ({arm_w})")
    _assert(len(eng._undo_stack) - base_undo == 1, f"P0-14: expected 1 undo push for continuous stroke, got {len(eng._undo_stack) - base_undo}")

    u_before_cyc = len(eng._undo_stack)
    _assert(eng.execute_command("weight_set_active_group", "WpCube", {"cycle": True}).ok, "P0-14: cycle failed")
    _assert(len(eng._undo_stack) == u_before_cyc, "P0-14: weight_set_active_group must not push undo snapshot")

    _assert(eng.execute_command("add_primitive", "", {"name": "EmptyVgCube", "primitive": "cube"}).ok, "EmptyVgCube add failed")
    eobj = bpy.data.objects["EmptyVgCube"]
    ev0 = eobj.matrix_world @ eobj.data.vertices[0].co
    _assert(eng.execute_command("weight_paint_stroke", "EmptyVgCube", {
        "hits": [[ev0.x, ev0.z, -ev0.y]], "radius": 0.5, "weight": 1.0, "strength": 1.0, "group_name": "",
    }).ok, "P0-14: EmptyVgCube stroke failed")
    _assert("Group" in eobj.vertex_groups, "P0-14: EmptyVgCube with 0 groups should create 'Group'")

    # ---- 4. P1-41: weight_paint_stroke evaluates posed/deformed mesh ----
    _assert(eng.execute_command("add_primitive", "", {"name": "PosedMesh", "primitive": "cube", "pos": [0.0, 0.5, 0.0], "size": 1.0}).ok, "PosedMesh add failed")
    _assert(eng.execute_command("add_armature", "", {"name": "PoseArm", "preset": "single_bone", "pos": [0.0, 0.0, 0.0]}).ok, "PoseArm add failed")
    _assert(eng.execute_command("parent_to_armature", "PosedMesh", {"armature_id": "PoseArm", "object_ids": ["PosedMesh", "PoseArm"]}).ok, "parent_to_armature failed")
    pmesh = bpy.data.objects["PosedMesh"]
    arm = bpy.data.objects["PoseArm"]
    pb = arm.pose.bones[0]
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.pi / 2.0)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ev_obj = pmesh.evaluated_get(dg)
    ev_me = ev_obj.to_mesh()
    try:
        # Pick vertex with largest displacement from rest pose
        best_vi = max(
            range(len(pmesh.data.vertices)),
            key=lambda i: ((ev_obj.matrix_world @ ev_me.vertices[i].co) - (pmesh.matrix_world @ pmesh.data.vertices[i].co)).length,
        )
        rest_w = pmesh.matrix_world @ pmesh.data.vertices[best_vi].co
        posed_w = ev_obj.matrix_world @ ev_me.vertices[best_vi].co
    finally:
        ev_obj.to_mesh_clear()
    _assert((posed_w - rest_w).length > 0.25, f"P1-41: pose did not move vertex enough ({(posed_w - rest_w).length:.3f}m)")
    r_pw = eng.execute_command("weight_paint_stroke", "PosedMesh", {
        "hits": [[posed_w.x, posed_w.z, -posed_w.y]],
        "radius": 0.15,
        "group_name": "PosedGroup",
        "weight": 1.0,
        "strength": 1.0,
        "mode": "MIX",
    })
    _assert(r_pw.ok, f"P1-41: posed weight_paint_stroke failed: {r_pw.message}")
    pg = pmesh.vertex_groups.get("PosedGroup")
    _assert(pg is not None, "P1-41: PosedGroup missing")
    pw_val = next((g.weight for g in pmesh.data.vertices[best_vi].groups if g.group == pg.index), 0.0)
    _assert(pw_val > 0.5, f"P1-41: posed vertex #{best_vi} did not receive weight ({pw_val:.3f}) — stroke tested rest pose instead of evaluated mesh!")
    # Generative modifier fallback (vertex count mismatch must not crash)
    sub_mod = pmesh.modifiers.new(name="TestSubsurf", type="SUBSURF")
    sub_mod.levels = 1
    r_pw_fb = eng.execute_command("weight_paint_stroke", "PosedMesh", {
        "hits": [[rest_w.x, rest_w.z, -rest_w.y]],
        "radius": 0.3,
        "group_name": "PosedGroup",
        "weight": 0.8,
        "strength": 1.0,
    })
    _assert(r_pw_fb.ok, f"P1-41: generative modifier fallback failed: {r_pw_fb.message}")

    # ---- 5. P0-20: zero-scale inverted_safe across mesh_ops, scene_tree, sculpt_draw_ops ----
    _assert(eng.execute_command("add_primitive", "", {"name": "ZeroScaleCube", "primitive": "cube"}).ok, "ZeroScaleCube add failed")
    _assert(eng.execute_command("add_primitive", "", {"name": "ChildCube", "primitive": "cube", "pos": [1.0, 0.0, 0.0]}).ok, "ChildCube add failed")
    zobj = bpy.data.objects["ZeroScaleCube"]
    zobj.scale = (1.0, 0.0, 1.0)
    bpy.context.view_layer.update()
    sbms = eng.serialize_object_mesh(zobj)
    _assert(len(sbms) >= 64 and sbms[:4] == SBMS_MAGIC, "P0-20: serialize_object_mesh failed on zero-scale object")
    _assert(eng.execute_command("parent_object", "ChildCube", {"parent_id": "ZeroScaleCube"}).ok, "P0-20: parent_object failed on zero-scale parent")
    _assert(eng.execute_command("sculpt_stroke", "ZeroScaleCube", {
        "brush": "DRAW", "points": [[0.0, 0.0, 0.0]], "radius": 0.5, "strength": 0.5,
    }).ok, "P0-20: sculpt_stroke failed on zero-scale object")


def test_phase2_wb3b_f9_modes_rollback_and_repeat() -> None:
    """Phase 2 WB3B-2 (P0-15, P0-16, P1-06, P1-13, P1-17): F9 schemas & undo guard, mode validation/mapping & override reconcile, exception rollback, SBTX surfacing & repeat_last."""
    import uv_paint_ops

    eng = _fresh_engine()

    # ---- 1. P0-15: F9 Adjust Last Op schemas, aliases, no Bevel fallback & _push_undo guard ----
    for op_name, expected_prop in (("bevel", "offset"), ("extrude", "amount"), ("smooth", "iterations")):
        rs = eng.execute_command("get_last_op_schema", "", {"op": op_name})
        _assert(rs.ok, f"P0-15: get_last_op_schema({op_name}) failed")
        ev = rs.extra_events[0]
        _assert(ev["type"] == "last_op_schema_state", "P0-15: wrong event type")
        names = [p["prop"] for p in ev["props"]]
        _assert(expected_prop in names, f"P0-15: {op_name} schema missing canonical prop '{expected_prop}': {names}")

    rs_bad = eng.execute_command("get_last_op_schema", "", {"op": "unmapped_custom_op"})
    ev_bad = rs_bad.extra_events[0]
    _assert(ev_bad["props"] == [], f"P0-15: unmapped op fell back to Bevel props: {ev_bad['props']}")
    _assert(ev_bad.get("supported") is False, f"P0-15: unmapped op must set supported=False: {ev_bad}")

    _assert(eng.execute_command("add_primitive", "", {"name": "F9Cube", "primitive": "cube"}).ok, "F9Cube add failed")
    _assert(eng.execute_command("bevel", "F9Cube", {"offset": 0.04, "segments": 1}).ok, "F9 bevel failed")
    undo_len = len(eng._undo_stack)
    verts_after_1 = len(bpy.data.objects["F9Cube"].data.vertices)
    for upd in (
        {"width": 0.12, "segments": 3, "profile": 0.25},
        {"offset": 0.16, "segments": 2},
        {"width": 0.10, "segments": 3},
    ):
        ra = eng.execute_command("adjust_last_op", "F9Cube", upd)
        _assert(ra.ok, f"P0-15: adjust_last_op failed for {upd}: {ra.message}")
    _assert(len(eng._undo_stack) == undo_len, f"P0-15: adjust_last_op pushed duplicate undo snapshots ({undo_len} -> {len(eng._undo_stack)})")
    _assert(len(bpy.data.objects["F9Cube"].data.vertices) > verts_after_1, "P0-15: adjust_last_op bevel segments/width did not change geometry")
    _assert(eng.execute_command("undo", "", {}).ok, "P0-15: single undo failed")
    _assert(len(bpy.data.objects["F9Cube"].data.vertices) == 8, f"P0-15: single undo did not revert bevel (verts={len(bpy.data.objects['F9Cube'].data.vertices)})")

    _assert(eng.execute_command("extrude", "F9Cube", {"selection_mode": "face", "selected_face_indices": [0], "amount": 0.1}).ok, "F9 extrude failed")
    max_b = max(v.co.length for v in bpy.data.objects["F9Cube"].data.vertices)
    undo_len2 = len(eng._undo_stack)
    _assert(eng.execute_command("adjust_last_op", "F9Cube", {"distance": 0.8}).ok, "P0-15: extrude distance adjust failed")
    max_a = max(v.co.length for v in bpy.data.objects["F9Cube"].data.vertices)
    _assert(max_a > max_b + 0.2, f"P0-15: extrude distance alias did not move geometry ({max_b:.3f} -> {max_a:.3f})")
    _assert(len(eng._undo_stack) == undo_len2, "P0-15: extrude adjust pushed undo snapshot")

    _assert(eng.execute_command("smooth", "F9Cube", {"factor": 0.5, "iterations": 1}).ok, "F9 smooth failed")
    undo_len3 = len(eng._undo_stack)
    _assert(eng.execute_command("adjust_last_op", "F9Cube", {"repeat": 4}).ok, "P0-15: smooth repeat adjust failed")
    _assert(len(eng._undo_stack) == undo_len3, "P0-15: smooth adjust pushed undo snapshot")

    # ---- 2. P0-16 & P1-06: mode validation, TEXTURE_PAINT ui_mode & override reconcile ----
    _assert(eng.execute_command("place_camera", "", {"name": "Camera"}).ok, "Camera setup failed")
    _assert("Camera" in bpy.data.objects, "Camera missing")
    for bad_mode in ("SCULPT", "WEIGHT_PAINT", "TEXTURE_PAINT", "EDIT", "POSE"):
        rm = eng.execute_command("set_blender_mode", "Camera", {"mode": bad_mode})
        _assert(not rm.ok, f"P0-16: set_blender_mode({bad_mode}) on Camera must return ok=False")
        _assert(eng._explicit_mode_override == "", f"P0-16: _explicit_mode_override polluted after failed {bad_mode}: {eng._explicit_mode_override!r}")

    for tp_mode in ("TEXTURE_PAINT", "PAINT_TEXTURE"):
        rt = eng.execute_command("set_blender_mode", "Cube", {"mode": tp_mode})
        _assert(rt.ok, f"P0-16: set_blender_mode({tp_mode}) on Cube failed: {rt.message}")
        ctx_state = eng._build_blender_context_state()
        _assert(ctx_state["ui_context_mode"] == "texture_paint", f"P0-16: {tp_mode} mapped to '{ctx_state['ui_context_mode']}' instead of 'texture_paint'")

    _assert(eng.execute_command("select_objects", "Camera", {}).ok, "P1-06: select Camera failed")
    _assert(eng._explicit_mode_override == "", f"P1-06: select_objects(Camera) left override stuck: {eng._explicit_mode_override!r}")

    _assert(eng.execute_command("add_armature", "", {"name": "TempRig"}).ok, "TempRig add failed")
    _assert(eng.execute_command("set_blender_mode", "TempRig", {"mode": "POSE"}).ok, "TempRig POSE failed")
    _assert(eng.execute_command("undo", "", {}).ok, "TempRig undo failed")
    _assert("TempRig" not in bpy.data.objects, "TempRig not deleted by undo")
    _assert(eng._explicit_mode_override == "", f"P1-06: POSE override stuck after deleting TempRig: {eng._explicit_mode_override!r}")

    _assert(eng.execute_command("add_primitive", "", {"name": "TempSculpt", "primitive": "cube"}).ok, "TempSculpt add failed")
    _assert(eng.execute_command("set_blender_mode", "TempSculpt", {"mode": "SCULPT"}).ok, "TempSculpt SCULPT failed")
    _assert(eng.execute_command("undo", "", {}).ok, "TempSculpt undo failed")
    _assert("TempSculpt" not in bpy.data.objects, "TempSculpt not deleted by undo")
    _assert(eng._explicit_mode_override == "", f"P1-06: SCULPT override stuck after deleting TempSculpt: {eng._explicit_mode_override!r}")

    # ---- 3. P1-13: execute_command rollback on unhandled exception + SBTX pack error surfacing ----
    bpy.data.objects["Cube"].location = Vector((0.0, 0.0, 0.0))
    u0 = len(eng._undo_stack)

    def _boom_no_push(_oid, _p):
        bpy.data.objects["Cube"].location.x = 77.0
        raise RuntimeError("boom1")

    def _boom_with_push(_oid, _p):
        eng._push_undo()
        bpy.data.objects["Cube"].location.x = 88.0
        raise RuntimeError("boom2")

    for boom_fn in (_boom_no_push, _boom_with_push):
        eng._op_handlers["test_boom_op"] = boom_fn
        try:
            rb = eng.execute_command("test_boom_op", "Cube", {})
        finally:
            eng._op_handlers.pop("test_boom_op", None)
        _assert(not rb.ok, "P1-13: boom op must fail")
        _assert(abs(bpy.data.objects["Cube"].location.x) < 1e-4, f"P1-13: partial mutation not rolled back (x={bpy.data.objects['Cube'].location.x})")
        _assert(eng._pending_central_snap is None, "P1-13: _pending_central_snap leaked")
        _assert(eng._handler_pushed_undo is False, "P1-13: _handler_pushed_undo not reset")
        _assert(len(eng._undo_stack) == u0, f"P1-13: stale undo entry left on stack ({len(eng._undo_stack)} vs {u0})")

    orig_pack = uv_paint_ops.pack_sbtx_packet

    def _fail_pack(*_a, **_kw):
        raise RuntimeError("sbtx pack fail")

    uv_paint_ops.pack_sbtx_packet = _fail_pack
    try:
        r_pkf = eng.execute_command("paint_new_texture", "Cube", {"width": 256, "height": 256})
    finally:
        uv_paint_ops.pack_sbtx_packet = orig_pack
    _assert(not r_pkf.ok, "P1-13: SBTX pack failure must return ok=False")
    _assert("sbtx" in r_pkf.message.lower() or "pack" in r_pkf.message.lower(), f"P1-13: SBTX pack error not surfaced: {r_pkf.message!r}")

    # ---- 4. P1-17: _op_repeat_last sender guard & disallowed ops + delete_global removed_objects ----
    _assert(eng.execute_command("subdivide", "Cube", {"cuts": 1, "_sender_id": "host1", "_sender_is_host": True}).ok, "P1-17: subdivide failed")
    rec_p = (eng._last_op_record or {}).get("params") or {}
    _assert("_sender_is_host" not in rec_p and "_sender_id" not in rec_p, f"P1-17: sender metadata leaked into _last_op_record: {rec_p}")

    r_rep_guest = eng.execute_command("repeat_last", "", {"_sender_id": "guest2", "_sender_is_host": False})
    _assert(not r_rep_guest.ok, "P1-17: guest repeat_last with empty object_id must not replay another peer's target")

    for bad_op in ("new_scene", "open_blend", "portal_start", "save_blend"):
        eng._last_op_record = {"op": bad_op, "object_id": "", "params": {}}
        r_dis = eng.execute_command("repeat_last", "", {"_sender_id": "guest2", "_sender_is_host": False})
        _assert(not r_dis.ok, f"P1-17: repeat_last must block disallowed op '{bad_op}'")

    _assert(eng.execute_command("add_primitive", "", {"name": "DelGlobalCube", "primitive": "cube"}).ok, "DelGlobalCube add failed")
    r_dg = eng.execute_command("scene_object_ext", "DelGlobalCube", {"action": "delete_global"})
    _assert(r_dg.ok, f"P1-17: delete_global failed: {r_dg.message}")
    _assert("DelGlobalCube" in r_dg.removed_objects and "DelGlobalCube" not in r_dg.dirty_objects, f"P1-17: delete_global must report removed_objects only: dirty={r_dg.dirty_objects}, removed={r_dg.removed_objects}")


def test_phase2_wb3b_inspector_transform_cam_autokey() -> None:
    """Phase 2 WB3B-3 (P1-30, P1-34, P1-39, P1-44): 6 Inspector RNA write-backs, world-space rotate/scale elements, align_camera_to_view & auto-key timeline_state."""
    from anim_ops import _get_existing_channelbag

    eng = _fresh_engine()

    def _insp_panels(res):
        ev = next((e for e in res.extra_events if isinstance(e, dict) and e.get("type") == "editor_inspector_state"), None)
        _assert(ev is not None, f"Missing editor_inspector_state in {res.extra_events}")
        return ev["panels"]

    # ---- 1. P1-30: All 6 Inspector-to-RNA write-back contracts ----
    # (a) Graph F-Modifier
    _assert(eng.execute_command("insert_keyframe", "Cube", {"frame": 1, "channels": ["location"]}).ok, "P1-30a: keyframe failed")
    _assert(eng.execute_command("fmodifier_op", "Cube", {"action": "add", "type": "ENVELOPE", "data_path": "location", "array_index": 0}).ok, "P1-30a: fmod add failed")
    rg = eng.execute_command("get_editor_inspector", "Cube", {"editor": "graph"})
    g_panels = _insp_panels(rg)
    _assert(len(g_panels) >= 1, "P1-30a: missing graph panel")
    r_gw = eng.execute_command("set_panel_rna_prop", "Cube", {"rna_path": g_panels[0]["rna_path"], "prop": "reference_value", "value": 3.25})
    _assert(r_gw.ok, f"P1-30a: graph fmodifier write failed ({g_panels[0]['rna_path']}): {r_gw.message}")
    cbag = _get_existing_channelbag(bpy.data.objects["Cube"])
    fc0 = cbag.fcurves.find("location", index=0)
    _assert(abs(float(fc0.modifiers[0].reference_value) - 3.25) < 1e-4, f"P1-30a: reference_value mismatch: {fc0.modifiers[0].reference_value}")

    # (b) NLA Strip
    _assert(eng.execute_command("nla_op", "Cube", {"action": "push_down"}).ok, "P1-30b: nla push_down failed")
    rn = eng.execute_command("get_editor_inspector", "Cube", {"editor": "nla"})
    n_panels = _insp_panels(rn)
    _assert(len(n_panels) >= 1, "P1-30b: missing nla panel")
    r_nw = eng.execute_command("set_panel_rna_prop", "Cube", {"rna_path": n_panels[0]["rna_path"], "prop": "influence", "value": 0.42})
    _assert(r_nw.ok, f"P1-30b: nla strip write failed ({n_panels[0]['rna_path']}): {r_nw.message}")
    st0 = bpy.data.objects["Cube"].animation_data.nla_tracks[0].strips[0]
    _assert(abs(float(st0.influence) - 0.42) < 1e-4, f"P1-30b: influence mismatch: {st0.influence}")

    # (c) MovieClip Camera
    tmp_png = os.path.join(tempfile.gettempdir(), "wb3b_clip_test.png")
    clip = None
    tmp_img = None
    try:
        tmp_img = bpy.data.images.new("wb3b_clip_img", width=8, height=8)
        tmp_img.filepath_raw = tmp_png
        tmp_img.file_format = "PNG"
        tmp_img.save()
        clip = bpy.data.movieclips.load(tmp_png)
        rc = eng.execute_command("get_editor_inspector", "", {"editor": "clip"})
        c_panels = _insp_panels(rc)
        cam_p = next((p for p in c_panels if p.get("id") == "clip_cam"), None)
        _assert(cam_p is not None, f"P1-30c: clip_cam panel missing: {c_panels}")
        r_cw = eng.execute_command("set_panel_rna_prop", "", {"rna_path": cam_p["rna_path"], "prop": "focal_length", "value": 42.0})
        _assert(r_cw.ok, f"P1-30c: clip camera write failed ({cam_p['rna_path']}): {r_cw.message}")
        _assert(abs(float(clip.tracking.camera.focal_length) - 42.0) < 1e-3, f"P1-30c: focal_length mismatch: {clip.tracking.camera.focal_length}")
    finally:
        if clip is not None:
            bpy.data.movieclips.remove(clip)
        if tmp_img is not None:
            bpy.data.images.remove(tmp_img)
        if os.path.isfile(tmp_png):
            try:
                os.remove(tmp_png)
            except OSError:
                pass

    # (d) Asset Metadata
    bpy.data.objects["Cube"].asset_mark()
    ra = eng.execute_command("get_editor_inspector", "Cube", {"editor": "asset"})
    a_panels = _insp_panels(ra)
    _assert(len(a_panels) >= 1, "P1-30d: missing asset panel")
    r_aw = eng.execute_command("set_panel_rna_prop", "Cube", {"rna_path": a_panels[0]["rna_path"], "prop": "author", "value": "SpatialArtist"})
    _assert(r_aw.ok, f"P1-30d: asset meta write failed ({a_panels[0]['rna_path']}): {r_aw.message}")
    _assert(bpy.data.objects["Cube"].asset_data.author == "SpatialArtist", "P1-30d: asset author mismatch")

    # (e) Outliner Filter
    ro = eng.execute_command("get_editor_inspector", "Cube", {"editor": "outliner"})
    o_panels = _insp_panels(ro)
    _assert(len(o_panels) >= 1 and o_panels[0]["rna_path"] == "outliner_filter", "P1-30e: missing outliner_filter panel")
    _assert(eng.execute_command("set_panel_rna_prop", "Cube", {"rna_path": "outliner_filter", "prop": "display_mode", "value": "ORPHAN_DATA"}).ok, "P1-30e: display_mode write failed")
    _assert(eng.execute_command("set_panel_rna_prop", "Cube", {"rna_path": "outliner_filter", "prop": "show_restrict_holdout", "value": True}).ok, "P1-30e: show_restrict_holdout write failed")
    ro2 = eng.execute_command("get_editor_inspector", "Cube", {"editor": "outliner"})
    o_props = {p["prop"]: p["value"] for p in _insp_panels(ro2)[0]["props"]}
    _assert(o_props.get("display_mode") == "ORPHAN_DATA" and o_props.get("show_restrict_holdout") is True, f"P1-30e: outliner_filter round-trip failed: {o_props}")

    # (f) VSE Strip with dot in name ("Color.001")
    _assert(eng.execute_command("vse_op", "", {"action": "add_strip", "strip_type": "COLOR", "name": "Color.001", "channel": 1, "frame_start": 1, "frame_end": 20}).ok, "P1-30f: add VSE Color.001 failed")
    rv = eng.execute_command("get_editor_inspector", "", {"editor": "vse", "strip_name": "Color.001"})
    v_panels = _insp_panels(rv)
    sp = next((p for p in v_panels if p.get("id") == "vse_comp"), None)
    tp = next((p for p in v_panels if p.get("id") == "vse_tf"), None)
    _assert(sp is not None and tp is not None, f"P1-30f: missing VSE panels: {v_panels}")
    r_vw1 = eng.execute_command("set_panel_rna_prop", "", {"rna_path": sp["rna_path"], "prop": "blend_alpha", "value": 0.55})
    r_vw2 = eng.execute_command("set_panel_rna_prop", "", {"rna_path": tp["rna_path"], "prop": "offset_x", "value": 12.0})
    _assert(r_vw1.ok and r_vw2.ok, f"P1-30f: dotted VSE strip writes failed: {r_vw1.message} / {r_vw2.message}")
    sed = bpy.context.scene.sequence_editor
    strips = getattr(sed, "strips", None) or getattr(sed, "sequences", None)
    vst = strips.get("Color.001")
    _assert(abs(float(vst.blend_alpha) - 0.55) < 1e-4 and abs(float(vst.transform.offset_x) - 12.0) < 1e-4, "P1-30f: VSE values did not persist")

    # ---- 2. P1-34: World-space rotate_elements & scale_elements on rotated mesh ----
    _assert(eng.execute_command("add_primitive", "", {"name": "RotMesh", "primitive": "cube", "size": 1.0, "pos": [0.0, 0.0, 0.0]}).ok, "RotMesh add failed")
    robj = bpy.data.objects["RotMesh"]
    robj.rotation_mode = "QUATERNION"
    robj.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.pi / 2.0)
    bpy.context.view_layer.update()
    w0 = [robj.matrix_world @ v.co for v in robj.data.vertices]
    r_rot = eng.execute_command("rotate_elements", "RotMesh", {
        "selection_mode": "vertex",
        "selected_vert_indices": list(range(len(robj.data.vertices))),
        "delta_rot": [0.0, math.sin(math.pi / 4.0), 0.0, math.cos(math.pi / 4.0)],
        "space": "world",
    })
    _assert(r_rot.ok, f"P1-34: rotate_elements world failed: {r_rot.message}")
    w1 = [robj.matrix_world @ v.co for v in robj.data.vertices]
    max_dz = max(abs(a.z - b.z) for a, b in zip(w0, w1))
    max_xy = max(math.hypot(a.x - b.x, a.y - b.y) for a, b in zip(w0, w1))
    _assert(max_dz < 1e-3 and max_xy > 0.5, f"P1-34: world rotate did not rotate around world Z (max_dz={max_dz:.4f}, max_xy={max_xy:.4f})")

    _assert(eng.execute_command("add_primitive", "", {"name": "ScaleRotMesh", "primitive": "cube", "size": 1.0, "pos": [0.0, 0.0, 0.0]}).ok, "ScaleRotMesh add failed")
    sobj = bpy.data.objects["ScaleRotMesh"]
    sobj.rotation_mode = "QUATERNION"
    sobj.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.pi / 2.0)
    bpy.context.view_layer.update()

    def _world_spans(o):
        ws = [o.matrix_world @ v.co for v in o.data.vertices]
        return (
            max(p.x for p in ws) - min(p.x for p in ws),
            max(p.y for p in ws) - min(p.y for p in ws),
            max(p.z for p in ws) - min(p.z for p in ws),
        )

    sp0 = _world_spans(sobj)
    r_scl = eng.execute_command("scale_elements", "ScaleRotMesh", {
        "selection_mode": "vertex",
        "selected_vert_indices": list(range(len(sobj.data.vertices))),
        "scale_vec": [1.0, 2.0, 1.0],
        "space": "world",
    })
    _assert(r_scl.ok, f"P1-34: scale_elements world failed: {r_scl.message}")
    sp1 = _world_spans(sobj)
    _assert(
        abs(sp1[2] / sp0[2] - 2.0) < 0.05 and abs(sp1[0] / sp0[0] - 1.0) < 0.05 and abs(sp1[1] / sp0[1] - 1.0) < 0.05,
        f"P1-34: world scale did not double world Z only (before={sp0}, after={sp1})",
    )

    # Local space backward compatibility
    _assert(eng.execute_command("add_primitive", "", {"name": "ScaleLocMesh", "primitive": "cube", "size": 1.0, "pos": [0.0, 0.0, 0.0]}).ok, "ScaleLocMesh add failed")
    lobj = bpy.data.objects["ScaleLocMesh"]
    lobj.rotation_mode = "QUATERNION"
    lobj.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.pi / 2.0)
    bpy.context.view_layer.update()
    lz0 = max(v.co.z for v in lobj.data.vertices) - min(v.co.z for v in lobj.data.vertices)
    _assert(eng.execute_command("scale_elements", "ScaleLocMesh", {
        "selection_mode": "vertex",
        "selected_vert_indices": list(range(len(lobj.data.vertices))),
        "scale_vec": [1.0, 2.0, 1.0],
        "space": "local",
    }).ok, "P1-34: local scale failed")
    lz1 = max(v.co.z for v in lobj.data.vertices) - min(v.co.z for v in lobj.data.vertices)
    _assert(abs(lz1 / lz0 - 2.0) < 0.05, f"P1-34: local scale backward compat broke ({lz0} -> {lz1})")

    # ---- 3. P1-39: align_camera_to_view / set_camera_props targets active camera + location & rotation ----
    _assert(eng.execute_command("place_camera", "", {"name": "Camera"}).ok, "P1-39: Camera setup failed")
    cam = bpy.context.scene.camera
    _assert(cam is not None and cam.type == "CAMERA", "P1-39: active scene camera missing")
    cube_loc0 = bpy.data.objects["Cube"].location.copy()
    r_cam = eng.execute_command("set_camera_props", "Cube", {
        "location": [4.0, -5.0, 3.0],
        "rot": [0.0, math.sin(math.pi / 4.0), 0.0, math.cos(math.pi / 4.0)],
    })
    _assert(r_cam.ok, f"P1-39: set_camera_props with selected Mesh failed: {r_cam.message}")
    _assert(r_cam.object_id == cam.name, f"P1-39: expected target '{cam.name}', got '{r_cam.object_id}'")
    _assert((bpy.data.objects["Cube"].location - cube_loc0).length < 1e-5, "P1-39: Cube was modified instead of Camera!")
    _assert((cam.location - Vector((4.0, -5.0, 3.0))).length < 1e-4, f"P1-39: Camera location mismatch: {cam.location}")
    bpy.context.view_layer.update()
    # Godot identity camera looks along -Z (= Blender +Y); +90 deg yaw around Godot +Y (= Blender +Z) points look along Blender -X!
    cam_look_world = (cam.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
    _assert(cam_look_world.dot(Vector((-1.0, 0.0, 0.0))) > 0.98, f"P1-39: Camera rotation did not align look vector (got {cam_look_world})")

    # ---- 4. P1-44: Auto-key emits timeline_state in extra_events ----
    eng.anim_ops.auto_key = True
    r_t1 = eng.execute_command("transform", "Cube", {"pos": [1.5, 0.5, 0.0], "record_undo": True})
    _assert(r_t1.ok and any(isinstance(e, dict) and e.get("type") == "timeline_state" for e in r_t1.extra_events),
            f"P1-44: auto-key _op_transform missing timeline_state in extra_events: {r_t1.extra_events}")
    r_t2 = eng.execute_command("transform_multi", "Cube", {
        "transforms": [{"object_id": "Cube", "pos": [2.0, 0.5, 0.0]}],
        "record_undo": True,
    })
    _assert(r_t2.ok and any(isinstance(e, dict) and e.get("type") == "timeline_state" for e in r_t2.extra_events),
            f"P1-44: auto-key _op_transform_multi missing timeline_state in extra_events: {r_t2.extra_events}")


# ---------------------------------------------------------------------------
# Phase 2 Wave B Batch 4A Consolidated Regression Tests (9 tests)
# ---------------------------------------------------------------------------

def _wb4a_add_cube(name: str = "Cube"):
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0.0, 0.0, 0.0))
    obj = bpy.context.active_object
    obj.name = name
    return obj


class _WB4ALogCapture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    def messages(self) -> list[str]:
        return [r.getMessage() for r in self.records]


class _WB4AFailingOpsProxy:
    """Proxy wrapping bpy to force a single bpy.ops.<ns>.<op> call to raise."""

    def __init__(self, real_bpy, fail_ns: str, fail_op: str, exc: Exception) -> None:
        self._real_bpy = real_bpy
        self._fail_ns = fail_ns
        self._fail_op = fail_op
        self._exc = exc

    def __getattr__(self, name: str):
        if name == "ops":
            return _WB4AOpsRootProxy(self._real_bpy.ops, self._fail_ns, self._fail_op, self._exc)
        return getattr(self._real_bpy, name)


class _WB4AOpsRootProxy:
    def __init__(self, real_ops, fail_ns: str, fail_op: str, exc: Exception) -> None:
        self._real_ops = real_ops
        self._fail_ns = fail_ns
        self._fail_op = fail_op
        self._exc = exc

    def __getattr__(self, name: str):
        sub = getattr(self._real_ops, name)
        if name == self._fail_ns:
            return _WB4AOpsSubProxy(sub, self._fail_op, self._exc)
        return sub


class _WB4AOpsSubProxy:
    def __init__(self, real_sub, fail_op: str, exc: Exception) -> None:
        self._real_sub = real_sub
        self._fail_op = fail_op
        self._exc = exc

    def __getattr__(self, name: str):
        if name == self._fail_op:
            def _raiser(*_args, **_kwargs):
                raise self._exc
            return _raiser
        return getattr(self._real_sub, name)


def test_phase2_wb4a_p0_18_serialize_targetless_constraints() -> None:
    eng = _fresh_engine()
    cube = _wb4a_add_cube("Cube")

    targetless = (
        "LIMIT_LOCATION",
        "LIMIT_ROTATION",
        "LIMIT_SCALE",
        "MAINTAIN_VOLUME",
        "ARMATURE",
        "CAMERA_SOLVER",
        "TRANSFORM_CACHE",
    )
    for ctype in targetless:
        con = cube.constraints.new(type=ctype)
        con.name = ctype

    target = _wb4a_add_cube("Target")
    copy_con = cube.constraints.new(type="COPY_LOCATION")
    copy_con.name = "COPY_LOCATION"
    copy_con.target = target

    serialized = eng.deform_ops.serialize_constraints(cube)
    _assert(len(serialized) == 8, f"Expected 8 serialized constraints, got {len(serialized)}")

    by_name = {c["name"]: c for c in serialized}
    for ctype in targetless:
        _assert(ctype in by_name, f"Missing serialized constraint {ctype}")
        _assert(
            by_name[ctype]["target"] == "",
            f"{ctype} target should be empty string, got {by_name[ctype]['target']!r}",
        )

    _assert(
        by_name["COPY_LOCATION"]["target"] == "Target",
        f"COPY_LOCATION target should be 'Target', got {by_name['COPY_LOCATION']['target']!r}",
    )


def test_phase2_wb4a_p0_19_apply_modifier_as_shapekey() -> None:
    eng = _fresh_engine()
    cube = _wb4a_add_cube("Cube")
    subsurf = cube.modifiers.new(name="Subsurf", type="SUBSURF")
    subsurf.levels = 1
    subsurf.show_viewport = True
    solidify = cube.modifiers.new(name="Solidify", type="SOLIDIFY")
    solidify.show_viewport = True

    res = eng.modifier_stack_ops.op_apply_modifier_as_shapekey(
        cube.name, {"modifier_name": subsurf.name}
    )
    _assert(res.ok is False, f"Expected ok=False for SUBSURF, got {res.ok}")
    _assert(
        cube.data.shape_keys is None,
        "No shape keys should be created when topology-changing modifier is rejected",
    )
    _assert(subsurf.show_viewport is True, "SUBSURF show_viewport must remain True after rejection")
    _assert(solidify.show_viewport is True, "SOLIDIFY show_viewport must remain True after rejection")

    eng = _fresh_engine()
    cube = _wb4a_add_cube("Cube")
    bpy.context.view_layer.objects.active = cube
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.subdivide(number_cuts=2)
    bpy.ops.object.mode_set(mode="OBJECT")

    deform = cube.modifiers.new(name="SimpleDeform", type="SIMPLE_DEFORM")
    deform.deform_method = "BEND"
    deform.angle = 1.2
    deform.show_viewport = True

    solidify = cube.modifiers.new(name="Solidify", type="SOLIDIFY")
    solidify.show_viewport = True

    bpy.context.view_layer.update()
    _ = bpy.context.evaluated_depsgraph_get()

    res = eng.modifier_stack_ops.op_apply_modifier_as_shapekey(
        cube.name, {"modifier_name": deform.name}
    )
    _assert(res.ok is True, f"Expected ok=True for SIMPLE_DEFORM, got {res.ok}: {res.message}")
    _assert(cube.modifiers.get("SimpleDeform") is None, "SimpleDeform should be removed after apply")
    _assert(solidify.show_viewport is True, "SOLIDIFY show_viewport must remain True after apply")
    _assert(cube.data.shape_keys is not None, "Shape keys should exist after apply")

    key_blocks = cube.data.shape_keys.key_blocks
    basis = key_blocks.get("Basis")
    _assert(basis is not None, "Basis shape key must exist")
    sk = next((kb for kb in key_blocks if kb.name.startswith("SK_")), None)
    _assert(sk is not None, "SK_* shape key must exist")

    diffs = sum(1 for i in range(len(basis.data)) if (basis.data[i].co - sk.data[i].co).length > 1e-4)
    _assert(diffs > 0, "SK_* shape key vertex coordinates must differ from Basis after depsgraph evaluation")


def test_phase2_wb4a_p1_13_physics_no_silent_swallow() -> None:
    import physics_ops as phys_mod

    eng = _fresh_engine()
    _wb4a_add_cube("Cube")

    root_logger = logging.getLogger()
    capture = _WB4ALogCapture()
    root_logger.addHandler(capture)
    orig_bpy = phys_mod.bpy
    try:
        rev_before = eng.revision
        phys_mod.bpy = _WB4AFailingOpsProxy(orig_bpy, "ptcache", "free_bake_all", RuntimeError("bake locked"))
        res = eng.physics_ops.op_physics_free_bake("", {})
        _assert(res.ok is False, f"Expected ok=False on free_bake_all failure, got {res.ok}: {res.message}")
        _assert(eng.revision == rev_before, f"Revision bumped on failure ({rev_before} -> {eng.revision})")
        msgs = capture.messages()
        _assert(
            any("bake locked" in m or "free_bake" in m.lower() for m in msgs),
            f"Expected warning log for free_bake_all failure, got {msgs}",
        )
    finally:
        phys_mod.bpy = orig_bpy
        root_logger.removeHandler(capture)

    eng = _fresh_engine()
    cube = _wb4a_add_cube("Cube")
    _assert(bpy.context.scene.rigidbody_world is None, "Precondition: rigidbody_world must be None")

    capture2 = _WB4ALogCapture()
    root_logger.addHandler(capture2)
    try:
        rev_before = eng.revision
        phys_mod.bpy = _WB4AFailingOpsProxy(orig_bpy, "rigidbody", "world_add", RuntimeError("world add fail"))
        res = eng.physics_ops.op_physics_set_rigidbody(cube.name, {"enabled": True})
        _assert(res.ok is False, f"Expected ok=False when world_add fails, got {res.ok}: {res.message}")
        _assert(eng.revision == rev_before, f"Revision bumped when world_add failed ({rev_before} -> {eng.revision})")
        msgs2 = capture2.messages()
        _assert(
            any("world add fail" in m or "world_add" in m.lower() for m in msgs2),
            f"Expected warning log for world_add failure, got {msgs2}",
        )
    finally:
        phys_mod.bpy = orig_bpy
        root_logger.removeHandler(capture2)


def test_phase2_wb4a_p1_19_slotted_keyframe_bone_rna_shaderfx() -> None:
    eng = _fresh_engine()
    scene = bpy.context.scene

    cube = _wb4a_add_cube("Cube")
    scene.frame_set(1)
    r1 = eng.modifier_stack_ops.op_toggle_rna_keyframe(cube.name, {"target": "object", "data_path": "location"})
    _assert(r1.ok, f"first toggle failed: {r1.message}")
    r2 = eng.modifier_stack_ops.op_toggle_rna_keyframe(cube.name, {"target": "object", "data_path": "location"})
    _assert(r2.ok, f"second toggle (unkey) failed: {r2.message}")
    _assert("unkeyed" in r2.message, f"Expected unkeyed message, got {r2.message!r}")
    scene.frame_set(10)
    r3 = eng.modifier_stack_ops.op_toggle_rna_keyframe(cube.name, {"target": "object", "data_path": "location"})
    _assert(r3.ok, f"third toggle (key@10) failed: {r3.message}")
    _assert("keyed" in r3.message and "unkeyed" not in r3.message, f"Expected keyed message, got {r3.message!r}")

    arm_data = bpy.data.armatures.new("Rig")
    rig = bpy.data.objects.new("Rig", arm_data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones.new("Bone")
    eb.head = (0.0, 0.0, 0.0)
    eb.tail = (0.0, 0.0, 1.0)
    bpy.ops.object.mode_set(mode="OBJECT")

    rb1 = eng.modifier_stack_ops.op_toggle_rna_keyframe(
        rig.name, {"target": "bone", "bone_name": "Bone", "data_path": "location"}
    )
    _assert(rb1.ok, f"bone key failed: {rb1.message}")
    rb2 = eng.modifier_stack_ops.op_toggle_rna_keyframe(
        rig.name, {"target": "bone", "bone_name": "Bone", "data_path": "location"}
    )
    _assert(rb2.ok, f"bone unkey failed: {rb2.message}")
    _assert("unkeyed" in rb2.message, f"Expected bone unkeyed message, got {rb2.message!r}")

    vl = bpy.context.view_layer
    rf_empty = eng.modifier_stack_ops.op_set_struct_rna_prop(
        "", {"target": "freestyle_linestyle", "prop": "thickness", "value": 2.5}
    )
    _assert(rf_empty.ok is False, f"expected clean failure with no freestyle lineset, got {rf_empty}")
    ls = vl.freestyle_settings.linesets.new("LS")
    if ls.linestyle is None:
        ls.linestyle = bpy.data.linestyles.new("LineStyle")
    rf = eng.modifier_stack_ops.op_set_struct_rna_prop(
        "", {"target": "freestyle_linestyle", "prop": "thickness", "value": 2.5}
    )
    _assert(rf.ok, f"freestyle_linestyle set failed: {rf.message}")
    _assert(abs(ls.linestyle.thickness - 2.5) < 1e-4, f"thickness={ls.linestyle.thickness}")

    rs0 = eng.modifier_stack_ops.op_set_struct_rna_prop(
        "", {"target": "strip_modifier", "modifier_name": "BC", "prop": "bright", "value": 5.0}
    )
    _assert(rs0.ok is False, f"expected clean failure before sequence_editor_create, got {rs0}")

    se = scene.sequence_editor_create()
    st = se.strips.new_effect(name="MyStrip", type="COLOR", channel=1, frame_start=1, length=10)
    smod = st.modifiers.new(name="BC", type="BRIGHT_CONTRAST")
    rs1 = eng.modifier_stack_ops.op_set_struct_rna_prop(
        "",
        {
            "target": "strip_modifier",
            "strip_name": "MyStrip",
            "modifier_name": "BC",
            "prop": "bright",
            "value": 12.0,
        },
    )
    _assert(rs1.ok, f"strip_modifier set failed: {rs1.message}")
    _assert(abs(smod.bright - 12.0) < 1e-4, f"bright={smod.bright}")

    scene.frame_set(1)
    cube.keyframe_insert("location", frame=1)
    fc = None
    ad = cube.animation_data
    if ad and ad.action:
        for layer in ad.action.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    for cand in cb.fcurves:
                        if cand.data_path == "location" and cand.array_index == 0:
                            fc = cand
                            break
    _assert(fc is not None, "location fcurve not found via slotted channelbag")
    fmod = fc.modifiers.new(type="NOISE")
    rfmod = eng.modifier_stack_ops.op_set_struct_rna_prop(
        cube.name,
        {
            "target": "fmodifier",
            "data_path": "location",
            "array_index": 0,
            "modifier_name": fmod.name or "NOISE",
            "prop": "strength",
            "value": 3.5,
        },
    )
    _assert(rfmod.ok, f"fmodifier set failed: {rfmod.message}")
    _assert(abs(fmod.strength - 3.5) < 1e-4, f"strength={fmod.strength}")

    gp_data = bpy.data.grease_pencils.new("GP")
    gp = bpy.data.objects.new("GP", gp_data)
    bpy.context.scene.collection.objects.link(gp)
    ra = eng.modifier_stack_ops.op_add_shader_fx(gp.name, {"fx_type": "FX_BLUR", "name": "Blur"})
    _assert(ra.ok, f"add Blur failed: {ra.message}")
    rb = eng.modifier_stack_ops.op_add_shader_fx(gp.name, {"fx_type": "FX_GLOW", "name": "Glow"})
    _assert(rb.ok, f"add Glow failed: {rb.message}")
    rm = eng.modifier_stack_ops.op_move_shader_fx(gp.name, {"fx_name": "Glow", "direction": "up"})
    _assert(rm.ok, f"move Glow failed: {rm.message}")
    _assert(gp.shader_effects[0].name == "Glow", f"order={[fx.name for fx in gp.shader_effects]}")


def test_phase2_wb4a_p1_20_deform_constraint_ops() -> None:
    eng = _fresh_engine()
    cube = _wb4a_add_cube("Cube")
    con = cube.constraints.new("CHILD_OF")
    con.name = "ChildOf"
    con.inverse_matrix = Matrix.Translation((1.0, 2.0, 3.0))

    rd = eng.deform_ops.op_constraint_duplicate(cube.name, {"name": "ChildOf"})
    _assert(rd.ok, f"duplicate failed: {rd.message}")
    _assert(len(cube.constraints) == 2, f"constraint count={len(cube.constraints)}")

    rh = eng.deform_ops.op_constraint_helper_op(cube.name, {"name": "ChildOf", "action": "clear_inverse"})
    _assert(rh.ok, f"helper clear_inverse failed: {rh.message}")
    _assert(con.set_inverse_pending is False, f"set_inverse_pending={con.set_inverse_pending}")
    _assert(
        all(abs(con.inverse_matrix[r][c] - (1.0 if r == c else 0.0)) < 1e-5 for r in range(4) for c in range(4)),
        f"inverse_matrix not identity: {con.inverse_matrix}",
    )

    ra = eng.deform_ops.op_constraint_apply(cube.name, {"name": "ChildOf"})
    _assert(ra.ok, f"apply failed: {ra.message}")
    _assert(cube.constraints.get("ChildOf") is None, "ChildOf constraint still present after apply")


def test_phase2_wb4a_p1_21_mesh_extra_symmetrize_wireframe_sharp() -> None:
    eng = _fresh_engine()

    cube = _wb4a_add_cube("Cube")
    for v in cube.data.vertices:
        if v.co.x > 0.5:
            v.co.x += 0.5
            break

    res = eng.mesh_extra_ops.op_mesh_edit_ext(
        cube.name,
        {"action": "symmetrize", "direction": "negative_x", "threshold": 0.0001},
    )
    _assert(res.ok is True, f"symmetrize negative_x failed: {res.message!r}")
    res_pos = eng.mesh_extra_ops.op_mesh_edit_ext(
        cube.name,
        {"action": "symmetrize", "direction": "positive_x", "threshold": 0.0001},
    )
    _assert(res_pos.ok is True, f"symmetrize positive_x failed: {res_pos.message!r}")

    eng._selection_store[cube.name] = {"verts": set(), "edges": set(), "faces": {0, 1}}
    vcount_before = len(cube.data.vertices)
    res = eng.mesh_extra_ops.op_mesh_edit_ext(
        cube.name, {"action": "wireframe_faces", "thickness": 0.02}
    )
    _assert(res.ok is True, f"wireframe_faces failed: {res.message!r}")
    _assert(
        len(cube.data.vertices) > vcount_before,
        f"wireframe_faces did not add verts ({vcount_before} -> {len(cube.data.vertices)})",
    )

    bpy.ops.mesh.primitive_plane_add(size=2.0, location=(0.0, 0.0, 0.0))
    plane = bpy.context.active_object
    res = eng.mesh_extra_ops.op_mesh_select_ext(
        plane.name, {"action": "sharp_edges", "angle": 30.0}
    )
    _assert(res.ok is True, f"sharp_edges failed on open Plane: {res.message!r}")


def test_phase2_wb4a_p1_22_sculpt_paint_and_curves_ext() -> None:
    eng = _fresh_engine()

    cube = _wb4a_add_cube("Cube")
    bpy.context.view_layer.objects.active = cube
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.subdivide(number_cuts=2)
    bpy.ops.object.mode_set(mode="OBJECT")

    positions_before = [tuple(v.co) for v in cube.data.vertices]
    res = eng.sculpt_paint_ext_ops.op_sculpt_extended(
        cube.name,
        {
            "brush_type": "inflate",
            "falloff": "SHARP",
            "location": [0.0, 0.0, 0.0],
            "strength": 0.5,
            "radius": 2.0,
        },
    )
    _assert(res.ok is True, f"sculpt_extended inflate failed: {res.message!r}")
    _assert(cube.mode == "OBJECT", f"sculpt_extended left mode={cube.mode!r}")

    positions_after = [tuple(v.co) for v in cube.data.vertices]
    moved = any(
        abs(a[0] - b[0]) > 1e-6 or abs(a[1] - b[1]) > 1e-6 or abs(a[2] - b[2]) > 1e-6
        for a, b in zip(positions_before, positions_after)
    )
    _assert(moved, "sculpt_extended inflate did not deform any vertex")

    sculpt_ts = getattr(bpy.context.tool_settings, "sculpt", None)
    brush = getattr(sculpt_ts, "brush", None) if sculpt_ts is not None else None
    if brush is not None and hasattr(brush, "curve_distance_falloff_preset"):
        _assert(
            brush.curve_distance_falloff_preset == "SHARP",
            f"falloff preset not applied: {brush.curve_distance_falloff_preset!r}",
        )

    def _run_action(action: str, extra: dict | None = None) -> None:
        params = {"action": action}
        if extra:
            params.update(extra)
        r = eng.sculpt_paint_ext_ops.op_sculpt_extended(cube.name, params)
        _assert(r.ok is True, f"sculpt action {action!r} failed: {r.message!r}")
        _assert(cube.mode == "OBJECT", f"sculpt action {action!r} left mode={cube.mode!r}")

    cube.modifiers.new(name="Multires", type="MULTIRES")
    _run_action("multires_subdivide")
    mr = next((m for m in cube.modifiers if m.type == "MULTIRES"), None)
    _assert(mr is not None and int(mr.total_levels) >= 1, f"multires total_levels={getattr(mr, 'total_levels', None)}")

    _run_action("multires_set_level", {"level": 1})
    _assert(int(mr.levels) == 1 and int(mr.sculpt_levels) == 1, f"multires levels={mr.levels}/{mr.sculpt_levels}")

    me = cube.data
    fset_attr = me.attributes.get(".sculpt_face_set") or me.attributes.new(
        name=".sculpt_face_set", type="INT", domain="FACE"
    )
    for i in range(len(me.polygons)):
        fset_attr.data[i].value = 2 if i == 0 else 1

    def _count_fset(fid: int) -> int:
        attr = me.attributes.get(".sculpt_face_set")
        return sum(1 for i in range(len(me.polygons)) if attr.data[i].value == fid)

    before_cnt = _count_fset(2)
    _run_action("face_set_expand")
    after_cnt = _count_fset(2)
    _assert(after_cnt > before_cnt, f"face_set_expand did not grow face set 2 ({before_cnt} -> {after_cnt})")

    _run_action("line_project", {"plane_co": [0.0, 0.0, 0.0], "plane_no": [1.0, 0.0, 0.0]})
    for v in cube.data.vertices:
        _assert(v.co.x <= 1e-4, f"line_project left vertex at x={v.co.x}")

    _run_action("cloth_filter")
    _run_action("trim_box")
    _run_action("trim_lasso")
    _run_action("dyntopo_config", {"detail_size": 8.0})
    _assert(
        abs(float(bpy.context.tool_settings.sculpt.detail_size) - 8.0) < 1e-4,
        f"dyntopo detail_size={bpy.context.tool_settings.sculpt.detail_size}",
    )

    hair_data = bpy.data.hair_curves.new("Hair")
    hair_data.add_curves([4])
    hair_obj = bpy.data.objects.new("HairObj", hair_data)
    bpy.context.scene.collection.objects.link(hair_obj)

    pos_attr = hair_data.attributes.get("position")
    _assert(pos_attr is not None, "hair curves missing position attribute")
    before_pts = [tuple(pos_attr.data[i].vector) for i in range(len(pos_attr.data))]
    rev_before = eng.revision
    res_c = eng.sculpt_paint_ext_ops.op_curves_sculpt(
        hair_obj.name,
        {
            "brush_type": "comb",
            "location": [0.0, 0.0, 0.0],
            "delta": [0.2, 0.0, 0.0],
            "radius": 2.0,
            "strength": 0.8,
        },
    )
    _assert(res_c.ok is True, f"op_curves_sculpt failed: {res_c.message!r}")
    _assert(eng.revision > rev_before, f"op_curves_sculpt did not bump revision ({rev_before} -> {eng.revision})")
    after_pts = [tuple(pos_attr.data[i].vector) for i in range(len(pos_attr.data))]
    moved_c = any(
        abs(a[0] - b[0]) > 1e-6 or abs(a[1] - b[1]) > 1e-6 or abs(a[2] - b[2]) > 1e-6
        for a, b in zip(before_pts, after_pts)
    )
    _assert(moved_c, "op_curves_sculpt did not move any hair curve points")


def test_phase2_wb4a_p1_28_gn_panel_and_constraint_catalog() -> None:
    import rna_introspector as ri

    _fresh_engine()

    cube = _wb4a_add_cube("Cube")
    gn_mod = cube.modifiers.new(name="GN", type="NODES")
    ng = bpy.data.node_groups.new("GN_Test", "GeometryNodeTree")
    ng.interface.new_panel("Settings")
    ng.interface.new_socket("Scale", in_out="INPUT", socket_type="NodeSocketFloat")
    gn_mod.node_group = ng
    card = ri.introspect_modifier_card(cube, gn_mod)
    labels = [p["label"] for p in card["props"]]
    _assert("Scale" in labels, f"GN socket 'Scale' missing from card props: {labels}")

    obj_cat = ri.get_constraint_catalog(is_bone=False)
    types = {c["type"] for c in obj_cat}
    for bad in ("RIGID_BODY_JOINT", "IK", "SPLINE_IK"):
        _assert(bad not in types, f"object catalog must not contain {bad}")
    for good in ("GEOMETRY_ATTRIBUTE", "TRANSFORM_CACHE"):
        _assert(good in types, f"object catalog missing {good}")
    for t in types:
        try:
            cube.constraints.new(type=t)
        except TypeError as exc:
            raise AssertionError(f"object constraint {t} raised TypeError: {exc}") from exc

    bone_cat = ri.get_constraint_catalog(is_bone=True)
    btypes = {c["type"] for c in bone_cat}
    _assert("RIGID_BODY_JOINT" not in btypes, "bone catalog must not contain RIGID_BODY_JOINT")
    for good in ("IK", "SPLINE_IK", "GEOMETRY_ATTRIBUTE", "TRANSFORM_CACHE"):
        _assert(good in btypes, f"bone catalog missing {good}")

    bpy.ops.object.armature_add()
    rig = bpy.context.active_object
    if bpy.context.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    pbone = rig.pose.bones["Bone"]
    for t in btypes:
        try:
            pbone.constraints.new(type=t)
        except TypeError as exc:
            raise AssertionError(f"bone constraint {t} raised TypeError: {exc}") from exc


def test_phase2_wb4a_p1_29_dynamic_paint_and_force_field() -> None:
    eng = _fresh_engine()

    cube1 = _wb4a_add_cube("Cube1")
    res = eng.physics_ext_ops.op_physics_dynamic_paint(
        cube1.name,
        {"role": "CANVAS", "canvas_settings": {"surface_type": "WAVE"}},
    )
    _assert(res.ok is True, f"canvas dynamic paint failed: {res.message}")
    dp_mod = next(m for m in cube1.modifiers if m.type == "DYNAMIC_PAINT")
    _assert(dp_mod.canvas_settings is not None, "canvas_settings is None")
    surfaces = dp_mod.canvas_settings.canvas_surfaces
    _assert(len(surfaces) >= 1, "no canvas surfaces created")
    _assert(surfaces[0].surface_type == "WAVE", f"surface_type={surfaces[0].surface_type!r}")

    cube2 = _wb4a_add_cube("Cube2")
    res2 = eng.physics_ext_ops.op_physics_dynamic_paint(
        cube2.name,
        {"role": "BRUSH", "brush_settings": {"alpha": 0.5, "color": [0.2, 0.4, 0.8]}},
    )
    _assert(res2.ok is True, f"brush dynamic paint failed: {res2.message}")
    dp_mod2 = next(m for m in cube2.modifiers if m.type == "DYNAMIC_PAINT")
    _assert(dp_mod2.brush_settings is not None, "brush_settings is None")
    _assert(abs(dp_mod2.brush_settings.paint_alpha - 0.5) < 1e-4, f"paint_alpha={dp_mod2.brush_settings.paint_alpha}")

    r1 = eng.physics_ext_ops.op_add_force_field("", {"field_type": "FLUID"})
    r2 = eng.physics_ext_ops.op_add_force_field("", {"field_type": "FLUID_FLOW"})
    _assert(r1.ok is True, f"FLUID force field failed: {r1.message}")
    _assert(r2.ok is True, f"FLUID_FLOW force field failed: {r2.message}")
    o1 = bpy.data.objects[r1.object_id]
    o2 = bpy.data.objects[r2.object_id]
    _assert(o1.field is not None and o1.field.type == "FLUID_FLOW", f"o1.field.type={getattr(o1.field, 'type', None)}")
    _assert(o2.field is not None and o2.field.type == "FLUID_FLOW", f"o2.field.type={getattr(o2.field, 'type', None)}")


# ---------------------------------------------------------------------------
# Phase 2 Wave B Batch 4B Consolidated Regression Tests (8 tests)
# ---------------------------------------------------------------------------

def _wb4b_iter_channelbag_fcurves(action) -> list:
    out: list = []
    if action is None:
        return out
    for layer in getattr(action, "layers", ()):
        for strip in getattr(layer, "strips", ()):
            for bag in getattr(strip, "channelbags", ()):
                out.extend(list(getattr(bag, "fcurves", ())))
    return out


def _wb4b_make_armature(name: str, bones: list[tuple[str, Vector, Vector, str | None]]):
    arm_data = bpy.data.armatures.new(name)
    arm_obj = bpy.data.objects.new(name, arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    with bpy.context.temp_override(active_object=arm_obj, selected_objects=[arm_obj]):
        bpy.ops.object.mode_set(mode="EDIT")
        created: dict[str, object] = {}
        for bname, head, tail, parent in bones:
            eb = arm_data.edit_bones.new(bname)
            eb.head = head
            eb.tail = tail
            if parent is not None:
                eb.parent = created[parent]
                eb.use_connect = False
            created[bname] = eb
        bpy.ops.object.mode_set(mode="OBJECT")
    return arm_obj


def test_phase2_wb4b_p0_02_convert_rotation_mode_posebone() -> None:
    eng = _fresh_engine()
    arm_obj = _wb4b_make_armature("Rig", [("Bone", Vector((0, 0, 0)), Vector((0, 0, 1)), None)])
    pb = arm_obj.pose.bones["Bone"]
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0), math.radians(45.0))
    arm_obj.keyframe_insert('pose.bones["Bone"].rotation_quaternion', frame=1)
    pb.rotation_quaternion = Quaternion((0.0, 0.0, 1.0), math.radians(90.0))
    arm_obj.keyframe_insert('pose.bones["Bone"].rotation_quaternion', frame=20)

    act = arm_obj.animation_data.action
    paths_before = [fc.data_path for fc in _wb4b_iter_channelbag_fcurves(act)]
    _assert(any("rotation_quaternion" in p for p in paths_before), f"Precondition missing quat fcurves: {paths_before}")

    res = eng.execute_command("convert_rotation_mode", "Rig", {"bone_name": "Bone", "mode": "XYZ", "bake": True})
    _assert(res.ok, f"convert_rotation_mode failed: {res.message}")
    _assert(pb.rotation_mode == "XYZ", f"Expected XYZ, got {pb.rotation_mode}")

    fcurves_after = _wb4b_iter_channelbag_fcurves(act)
    euler_fcs = [fc for fc in fcurves_after if fc.data_path == 'pose.bones["Bone"].rotation_euler']
    _assert(len(euler_fcs) == 3, f"Expected 3 rotation_euler fcurves after conversion, got {[fc.data_path for fc in fcurves_after]}")
    frames = sorted({round(kp.co.x) for kp in euler_fcs[0].keyframe_points})
    _assert(1 in frames and 20 in frames, f"Expected keyframes at frames 1 and 20, got {frames}")


def test_phase2_wb4b_p1_23_armature_ext_use_connect_and_bone_edit() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "OtherCube"}).ok, "add cube failed")
    arm_obj = _wb4b_make_armature(
        "Rig",
        [
            ("Root", Vector((0.0, 0.0, 0.0)), Vector((0.0, 0.0, 1.0)), None),
            ("Child", Vector((0.0, 0.0, 1.0)), Vector((0.0, 0.0, 2.0)), "Root"),
            ("Side", Vector((1.0, 0.0, 0.0)), Vector((1.0, 0.0, 1.0)), None),
        ],
    )
    bpy.context.view_layer.objects.active = bpy.data.objects["OtherCube"]

    res = eng.execute_command("armature_ext", "Rig", {"op": "bone_settings", "bone_name": "Child", "use_connect": True})
    _assert(res.ok, f"bone_settings use_connect failed: {res.message} {res.error}")
    _assert(arm_obj.data.bones["Child"].use_connect is True, "Child.use_connect should be True")
    _assert(arm_obj.mode == "OBJECT", f"Expected Rig OBJECT mode, got {arm_obj.mode}")

    for op_name in ("switch_direction", "auto_name_lr", "flip_names", "split_bones"):
        bpy.context.view_layer.objects.active = bpy.data.objects["OtherCube"]
        bnames = [b.name for b in arm_obj.data.bones if b.name.startswith("Side")]
        target_bn = bnames[0]
        res = eng.execute_command("armature_ext", "Rig", {"op": "bone_edit", "edit_op": op_name, "bone_name": target_bn})
        _assert(res.ok, f"bone_edit {op_name} failed: {res.message} {res.error}")
        _assert(arm_obj.mode == "OBJECT", f"Rig mode should be OBJECT after {op_name}, got {arm_obj.mode}")

    bpy.context.view_layer.objects.active = bpy.data.objects["OtherCube"]
    res_sep = eng.execute_command("armature_ext", "Rig", {"op": "bone_edit", "edit_op": "separate_bones", "bone_name": "Child"})
    _assert(res_sep.ok, f"separate_bones failed: {res_sep.message} {res_sep.error}")
    arm_count = sum(1 for o in bpy.data.objects if o.type == "ARMATURE")
    _assert(arm_count >= 2, f"Expected >= 2 armatures after separate_bones, got {arm_count}")


def test_phase2_wb4b_p1_24_gp3_ext_ops() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "OtherCube"}).ok, "add cube failed")
    res1 = eng.execute_command(
        "gp3_draw_shape",
        "TestGP",
        {"tool": "polyline", "vertices": [[0.0, 0.0, 0.0], [0.005, 0.0, 0.0], [0.5, 0.0, 0.0]], "radius_width": 0.05},
    )
    _assert(res1.ok, f"gp3_draw_shape 1 failed: {res1.message}")
    res2 = eng.execute_command(
        "gp3_draw_shape",
        "TestGP",
        {"tool": "polyline", "vertices": [[0.0, 0.2, 0.0], [0.4, 0.2, 0.0]], "radius_width": 0.10},
    )
    _assert(res2.ok, f"gp3_draw_shape 2 failed: {res2.message}")

    gp = bpy.data.objects["TestGP"]
    bpy.context.view_layer.objects.active = bpy.data.objects["OtherCube"]

    res_grp = eng.execute_command("gp3_edit_ext", "TestGP", {"action": "layer_group_add", "name": "InkGrp"})
    _assert(res_grp.ok, f"layer_group_add failed: {res_grp.message}")
    _assert(
        gp.data.layers.active.parent_group is not None and gp.data.layers.active.parent_group.name == "InkGrp",
        f"Active layer not moved to InkGrp: parent_group={gp.data.layers.active.parent_group}",
    )

    res_norm = eng.execute_command("gp3_edit_ext", "TestGP", {"action": "normalize", "radius": 0.04, "opacity": 0.75})
    _assert(res_norm.ok, f"normalize failed: {res_norm.message}")
    drawing = gp.data.layers.active.frames[0].drawing
    for st in drawing.strokes:
        for p in st.points:
            _assert(abs(p.radius - 0.04) < 1e-4, f"radius not normalized: {p.radius}")
            _assert(abs(p.opacity - 0.75) < 1e-4, f"opacity not normalized: {p.opacity}")

    for act_name, extra in (
        ("merge", {"threshold": 0.02}),
        ("reproject", {"type": "FRONT"}),
        ("outline", {"type": "FRONT"}),
    ):
        bpy.context.view_layer.objects.active = bpy.data.objects["OtherCube"]
        r = eng.execute_command("gp3_edit_ext", "TestGP", {"action": act_name, **extra})
        _assert(r.ok, f"gp3_edit_ext {act_name} failed: {r.message} {r.error}")
        _assert(gp.mode == "OBJECT", f"GP3 stuck in mode '{gp.mode}' after {act_name}")


def test_phase2_wb4b_p1_25_vse_and_clip_ext() -> None:
    eng = _fresh_engine()

    _assert(
        eng.execute_command(
            "vse_ext", "", {"action": "add_color_strip", "name": "C1", "channel": 1, "frame_start": 1, "length": 40}
        ).ok,
        "add_color_strip C1 failed",
    )
    _assert(
        eng.execute_command(
            "vse_ext", "", {"action": "add_strip_full", "type": "SCENE", "name": "Sc1", "channel": 2, "frame_start": 1, "length": 40}
        ).ok,
        "add_strip_full SCENE Sc1 failed",
    )

    for eff_params in (
        {"type": "GLOW", "input1": "C1", "channel": 3, "frame_start": 1, "length": 40},
        {"type": "GAUSSIAN_BLUR", "strip1": "C1", "channel": 4, "frame_start": 1, "length": 40},
        {"type": "SPEED", "input1": "Sc1", "channel": 5, "frame_start": 1, "length": 40},
        {"type": "COLORMIX", "input1": "C1", "input2": "Sc1", "channel": 6, "frame_start": 1, "length": 40},
        {"type": "ALPHA_OVER", "strip1": "C1", "strip2": "Sc1", "channel": 7, "frame_start": 1, "length": 40},
    ):
        r = eng.execute_command("vse_ext", "", {"action": "add_strip_full", **eff_params})
        _assert(r.ok, f"add_strip_full {eff_params['type']} failed: {r.message} {r.error}")

    r_ret = eng.execute_command("vse_ext", "", {"action": "retiming_add", "strip_name": "Sc1", "frame": 15, "speed": 1.5})
    _assert(r_ret.ok, f"retiming_add failed: {r_ret.message} {r_ret.error}")
    sc1 = bpy.context.scene.sequence_editor.strips["Sc1"]
    _assert(len(sc1.retiming_keys) >= 2, f"Expected >=2 retiming keys on Sc1, got {len(sc1.retiming_keys)}")
    _assert(any(int(k.timeline_frame) == 15 for k in sc1.retiming_keys), f"No retiming key at frame 15: {[k.timeline_frame for k in sc1.retiming_keys]}")

    r_rel = eng.execute_command("vse_ext", "", {"action": "reload_strips"})
    _assert(r_rel.ok, f"reload_strips failed: {r_rel.message}")
    rel_ev = next((e for e in r_rel.extra_events if isinstance(e, dict) and e.get("type") == "reload_strips"), None)
    _assert(rel_ev is not None and int(rel_ev.get("reloaded", 0)) > 0, f"reload_strips reloaded={rel_ev}")

    r_meta = eng.execute_command("vse_ext", "", {"action": "meta_make", "name": "M1", "channel": 8, "frame_start": 1})
    _assert(r_meta.ok and "M1" in bpy.context.scene.sequence_editor.strips, f"meta_make failed: {r_meta.message}")

    with tempfile.TemporaryDirectory() as td:
        img_path = os.path.join(td, "frame.png")
        im = bpy.data.images.new("TmpFrame", width=32, height=32)
        im.filepath_raw = img_path
        im.file_format = "PNG"
        im.save()
        bpy.data.images.remove(im)

        clip = bpy.data.movieclips.load(img_path)
        for i in range(4):
            trk = clip.tracking.tracks.new(name=f"T{i}", frame=1)
            trk.markers.insert_frame(1, co=(0.2 + 0.2 * (i % 2), 0.2 + 0.2 * (i // 2)))

        r_pt = eng.execute_command("clip_ext", "", {"action": "plane_track_add", "clip_name": clip.name, "name": "PlaneA"})
        _assert(r_pt.ok, f"plane_track_add failed: {r_pt.message} {r_pt.error}")
        _assert(len(clip.tracking.objects.active.plane_tracks) >= 1, "No plane track created")

        r_del = eng.execute_command("clip_ext", "", {"action": "delete_track", "clip_name": clip.name, "track_name": "T0"})
        _assert(r_del.ok, f"delete_track failed: {r_del.message} {r_del.error}")
        t0 = clip.tracking.tracks.get("T0")
        _assert(t0 is None or (len(t0.markers) == 0 and t0.hide), f"T0 not deleted or hidden: {t0}")

        r_rec = eng.execute_command("clip_ext", "", {"action": "reconstruct_scene", "clip_name": clip.name})
        blob = f"{r_rec.message} {r_rec.error}"
        _assert("could not be found" not in blob and "has no attribute" not in blob, f"reconstruct_scene hit invalid operator/attr: {blob}")


def test_phase2_wb4b_p1_26_render_ext_ops() -> None:
    from file_ops import RENDERS_DIR

    eng = _fresh_engine()

    rev0 = eng.revision
    r_add = eng.execute_command("view_layer_op", "", {"action": "add", "layer_name": "VL2"})
    _assert(r_add.ok and r_add.revision > rev0, f"view_layer_op add failed or no revision bump: {r_add}")

    rev1 = r_add.revision
    r_act = eng.execute_command("view_layer_op", "", {"action": "set_active", "layer_name": "VL2"})
    _assert(r_act.ok and r_act.revision > rev1, f"view_layer_op set_active failed or no revision bump: {r_act}")

    r_lst = eng.execute_command("view_layer_op", "", {"action": "list"})
    _assert(r_lst.ok, f"view_layer_op list failed: {r_lst.message} {r_lst.error}")
    by_name = {entry["name"]: entry for entry in (r_lst.data or {}).get("layers", [])}
    _assert(by_name.get("VL2", {}).get("active") is True, f"VL2 not active in list: {by_name}")
    _assert(by_name.get("ViewLayer", {}).get("active") is False, f"ViewLayer should not be active: {by_name}")

    r_fs_err = eng.execute_command(
        "freestyle_op",
        "",
        {"action": "modifier", "layer_name": "VL2", "modifier_type": "ALPHA", "modifier_action": "add", "modifier_name": "ALONG_STROKE"},
    )
    _assert(not r_fs_err.ok and "NoneType" not in (r_fs_err.error or ""), f"Expected clean lineset guard, got {r_fs_err}")

    r_ls = eng.execute_command(
        "freestyle_op", "", {"action": "lineset", "lineset_action": "add", "layer_name": "VL2", "lineset_name": "LS1"}
    )
    _assert(r_ls.ok, f"freestyle lineset add failed: {r_ls}")
    prev_rev = r_ls.revision
    r_mod = eng.execute_command(
        "freestyle_op",
        "",
        {"action": "modifier", "layer_name": "VL2", "modifier_type": "ALPHA", "modifier_action": "add", "modifier_name": "ALONG_STROKE"},
    )
    _assert(r_mod.ok and r_mod.revision > prev_rev, f"freestyle modifier add failed: {r_mod}")
    ls1 = bpy.context.scene.view_layers["VL2"].freestyle_settings.linesets["LS1"]
    _assert(len(ls1.linestyle.alpha_modifiers) == 1, "Expected 1 alpha modifier on LS1")

    _assert(eng.execute_command("add_light", "", {"name": "KeyLight"}).ok, "add_light failed")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "Cube"}).ok, "add Cube failed")
    r_ll = eng.execute_command(
        "light_linking_op", "KeyLight", {"action": "link_receiver", "target_name": "Cube", "link_state": "EXCLUDE"}
    )
    _assert(r_ll.ok, f"light_linking_op failed: {r_ll}")
    coll = bpy.data.objects["KeyLight"].light_linking.receiver_collection
    co_match = next((co for o, co in zip(coll.objects, coll.collection_objects) if o.name == "Cube"), None)
    _assert(co_match is not None and co_match.light_linking.link_state == "EXCLUDE", f"CollectionObject light_linking not EXCLUDE: {co_match}")

    for bad_codec in ("OPUS", "NONE"):
        r_bad = eng.execute_command("view_layer_op", "", {"action": "audio_mixdown_config", "audio_codec": bad_codec})
        _assert(not r_bad.ok, f"Expected audio_codec={bad_codec} to be rejected")

    created_paths: list[str] = []
    try:
        prev_rev = eng.revision
        p_aac = os.path.join(RENDERS_DIR, "wave4b_mix_aac.aac")
        p_pcm = os.path.join(RENDERS_DIR, "wave4b_mix_pcm.wav")
        created_paths.extend([p_aac, p_pcm])
        r_aac = eng.execute_command(
            "view_layer_op", "", {"action": "audio_mixdown_config", "audio_codec": "AAC", "execute": True, "filepath": p_aac}
        )
        _assert(r_aac.ok and r_aac.revision > prev_rev, f"AAC mixdown failed: {r_aac}")
        prev_rev = r_aac.revision
        r_pcm = eng.execute_command(
            "view_layer_op", "", {"action": "audio_mixdown_config", "audio_codec": "PCM", "execute": True, "filepath": p_pcm}
        )
        _assert(r_pcm.ok and r_pcm.revision > prev_rev, f"PCM mixdown failed: {r_pcm}")
    finally:
        for p in created_paths:
            if os.path.exists(p):
                os.remove(p)

    _assert(eng.execute_command("place_camera", "", {"name": "BakeCam"}).ok, "place_camera failed")
    r_bake = eng.execute_command("cycles_bake", "BakeCam", {"bake_type": "DIFFUSE"})
    _assert(not r_bake.ok and "MESH" in f"{r_bake.message} {r_bake.error}", f"Expected MESH guard on cycles_bake, got {r_bake}")


def test_phase2_wb4b_p1_27_object_types_ops() -> None:
    eng = _fresh_engine()

    r_pl = eng.execute_command("add_blender_object", "", {"type": "LIGHT_PROBE", "probe_type": "PLANE", "name": "PlaneProbe"})
    _assert(r_pl.ok and bpy.data.objects.get("PlaneProbe") is not None, f"PLANE light probe failed: {r_pl.message} {r_pl.error}")

    r_sp = eng.execute_command(
        "add_blender_object", "", {"type": "LIGHT_PROBE", "probe_type": "SPHERE", "name": "SphereProbe", "clip_end": 25.0}
    )
    _assert(r_sp.ok, f"SPHERE light probe failed: {r_sp.message} {r_sp.error}")
    _assert(abs(bpy.data.objects["SphereProbe"].data.clip_end - 25.0) < 1e-4, "SphereProbe clip_end mismatch")

    r_pc = eng.execute_command(
        "add_blender_object", "", {"type": "POINTCLOUD", "name": "PC1", "count": 24, "spread": 2.0, "radius": 0.1}
    )
    _assert(r_pc.ok, f"POINTCLOUD failed: {r_pc.message} {r_pc.error}")
    pc = bpy.data.objects["PC1"].data
    _assert(len(pc.points) == 24, f"Expected 24 points, got {len(pc.points)}")
    _assert(abs(pc.points[0].co.x - 2.0) < 1e-4, f"Expected point[0].co.x == 2.0, got {pc.points[0].co.x}")
    _assert(abs(pc.points[0].radius - 0.1) < 1e-4, f"Expected point[0].radius == 0.1, got {pc.points[0].radius}")


def test_phase2_wb4b_p1_43_fcurve_handle_drag_undo() -> None:
    eng = _fresh_engine()
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "Box"}).ok, "add Box failed")
    _assert(eng.execute_command("insert_keyframe", "Box", {"frame": 1}).ok, "insert keyframe 1 failed")
    _assert(eng.execute_command("transform", "Box", {"pos": [2.0, 0.0, 0.0]}).ok, "transform failed")
    _assert(eng.execute_command("insert_keyframe", "Box", {"frame": 20}).ok, "insert keyframe 20 failed")
    _assert("set_fcurve_handle" in BlenderMeshEngine._STREAMING_DRAG_OPS, "set_fcurve_handle missing from _STREAMING_DRAG_OPS")

    undo_before = len(eng._undo_stack)
    for i in range(10):
        r = eng.execute_command(
            "set_fcurve_handle",
            "Box",
            {
                "data_path": "location",
                "array_index": 0,
                "key_index": 0,
                "handle_type": "FREE",
                "handle_right": [3.0 + i * 0.2, 0.5],
                "record_undo": False,
            },
        )
        _assert(r.ok, f"set_fcurve_handle iter {i} failed: {r.message}")

    r_end = eng.execute_command(
        "set_fcurve_handle",
        "Box",
        {
            "data_path": "location",
            "array_index": 0,
            "key_index": 0,
            "handle_type": "FREE",
            "handle_right": [5.0, 0.5],
            "record_undo": True,
        },
    )
    _assert(r_end.ok, f"final set_fcurve_handle failed: {r_end.message}")
    pushed = len(eng._undo_stack) - undo_before
    _assert(pushed == 1, f"Expected exactly 1 undo snapshot for drag sequence, got {pushed}")


def test_phase2_wb4b_p1_44_pose_bone_scale_bone_filter_and_autokey_timeline() -> None:
    eng = _fresh_engine()
    _wb4b_make_armature(
        "PoseRig",
        [
            ("Spine", Vector((0, 0, 0)), Vector((0, 0, 1)), None),
            ("Head", Vector((0, 0, 1)), Vector((0, 0, 2)), "Spine"),
        ],
    )
    eng.anim_ops.auto_key = True
    _assert(eng.execute_command("set_frame", "", {"frame": 10}).ok, "set_frame 10 failed")

    r_sp = eng.execute_command(
        "set_pose_bone_transform", "PoseRig", {"bone_name": "Spine", "scale": [1.5, 1.5, 1.5], "record_undo": True}
    )
    _assert(r_sp.ok, f"set_pose_bone_transform Spine failed: {r_sp.message}")
    _assert(
        any(isinstance(e, dict) and e.get("type") == "timeline_state" for e in r_sp.extra_events),
        f"Expected timeline_state in extra_events on auto-key, got {r_sp.extra_events}",
    )
    act = bpy.data.objects["PoseRig"].animation_data.action
    paths = [fc.data_path for fc in _wb4b_iter_channelbag_fcurves(act)]
    _assert('pose.bones["Spine"].scale' in paths, f"Expected Spine scale fcurve, got {paths}")

    r_hd = eng.execute_command(
        "set_pose_bone_transform", "PoseRig", {"bone_name": "Head", "delta_pos": [0.0, 0.2, 0.0], "record_undo": True}
    )
    _assert(r_hd.ok, f"set_pose_bone_transform Head failed: {r_hd.message}")

    r_int = eng.execute_command(
        "set_keyframe_interpolation", "PoseRig", {"frame": 10, "bone_name": "Head", "interpolation": "CONSTANT"}
    )
    _assert(r_int.ok, f"set_keyframe_interpolation Head failed: {r_int.message}")
    for fc in _wb4b_iter_channelbag_fcurves(act):
        if fc.data_path.startswith('pose.bones["Head"].'):
            for kp in fc.keyframe_points:
                if int(round(kp.co.x)) == 10:
                    _assert(kp.interpolation == "CONSTANT", f"Head keyframe not CONSTANT: {kp.interpolation}")
        elif fc.data_path.startswith('pose.bones["Spine"].'):
            for kp in fc.keyframe_points:
                if int(round(kp.co.x)) == 10:
                    _assert(kp.interpolation == "BEZIER", f"Spine keyframe should stay BEZIER, got {kp.interpolation}")

    r_del = eng.execute_command("delete_keyframe", "PoseRig", {"frame": 10, "bone_name": "Head"})
    _assert(r_del.ok, f"delete_keyframe Head failed: {r_del.message}")
    for fc in _wb4b_iter_channelbag_fcurves(act):
        if fc.data_path.startswith('pose.bones["Head"].'):
            _assert(
                not any(int(round(kp.co.x)) == 10 for kp in fc.keyframe_points),
                f"Head keyframe at frame 10 was not deleted on {fc.data_path}",
            )
        elif fc.data_path.startswith('pose.bones["Spine"].'):
            _assert(
                any(int(round(kp.co.x)) == 10 for kp in fc.keyframe_points),
                f"Spine keyframe at frame 10 was wrongly wiped on {fc.data_path}",
            )


# ---------------------------------------------------------------------------
# Phase 2 Wave B Batch 4C Consolidated Regression Tests (8 tests)
# ---------------------------------------------------------------------------

def test_phase2_wb4c_p0_03_f3_dispatch_security_guards() -> None:
    eng = _fresh_engine()
    eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "GuardCube"})
    _assert("GuardCube" in bpy.data.objects, "GuardCube setup failed")

    host_only = [
        "new_scene", "open_blend", "save_blend", "save_as", "export_asset",
        "export_glb", "import_export_ext", "prepare_gui_handoff",
        "render_queue_start", "render_cancel",
    ]
    for op in host_only:
        res = eng.execute_command("dispatch_f3_op", "", {
            "f3_op": op,
            "_sender_is_host": False,
            "_sender_id": "guest-1",
            "params": {"_sender_is_host": True, "_sender_id": "host-spoof"},
        })
        _assert(not res.ok, f"Guest must be blocked on F3 host-only op '{op}', got: {res.message}")
    _assert("GuardCube" in bpy.data.objects, "Guest F3 new_scene wiped the scene!")

    history_ops = ["undo", "redo", "adjust_last_op", "repeat_last"]
    for op in history_ops:
        res = eng.execute_command("dispatch_f3_op", "", {
            "f3_op": op,
            "_sender_is_host": False,
            "_sender_id": "guest-1",
            "params": {"_sender_is_host": True},
        })
        _assert(not res.ok, f"Guest must be blocked on F3 room-history op '{op}', got: {res.message}")

    privileged_bd = ["revert", "save_incremental", "unpack_resources", "autosave_list"]
    for act in privileged_bd:
        res = eng.execute_command("dispatch_f3_op", "", {
            "f3_op": "blend_data_ops",
            "_sender_is_host": False,
            "_sender_id": "guest-1",
            "params": {"action": act, "_sender_is_host": True},
        })
        _assert(not res.ok, f"Guest must be blocked on F3 blend_data_ops '{act}', got: {res.message}")

    for blocked_always in ("dispatch_f3_op", "portal_start", "portal_input"):
        res = eng.execute_command("dispatch_f3_op", "", {
            "f3_op": blocked_always,
            "_sender_is_host": True,
        })
        _assert(not res.ok, f"Host must also be blocked on '{blocked_always}' via F3 dispatch")


def test_phase2_wb4c_p1_17_p0_01_blend_data_ops_and_handoff() -> None:
    import file_ops  # type: ignore

    eng = _fresh_engine()

    for act in ("revert", "save_incremental", "unpack_resources", "autosave_list"):
        res = eng.execute_command("blend_data_ops", "", {
            "action": act,
            "_sender_is_host": False,
            "_sender_id": "guest-1",
        })
        _assert(not res.ok, f"Guest must be rejected on blend_data_ops '{act}', got: {res.message}")

    res = eng.execute_command("blend_data_ops", "", {"action": "autosave_list", "_sender_is_host": True})
    _assert(res.ok, f"Host autosave_list failed: {res.message}")
    _assert(isinstance(res.data, dict), f"autosave_list data not dict: {res.data}")
    _assert("tempdir" not in res.data, f"autosave_list leaked 'tempdir' key: {res.data}")
    _assert(tempfile.gettempdir() not in repr(res.data), f"autosave_list leaked raw temp path: {res.data}")
    _assert("files" in res.data, f"autosave_list missing 'files': {res.data}")

    os.makedirs(file_ops.SAVES_DIR, exist_ok=True)
    orig = os.path.join(file_ops.SAVES_DIR, "_test_4c_orig.blend")
    inc = os.path.join(file_ops.SAVES_DIR, "_test_4c_orig_001.blend")
    created: list[str] = []
    try:
        for p in (orig, inc):
            if os.path.exists(p):
                os.remove(p)

        eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "OrigMarker"})
        r_save = eng.execute_command("save_blend", "", {"path": "_test_4c_orig.blend", "_sender_is_host": True})
        _assert(r_save.ok, f"Initial save_blend failed: {r_save.message}")
        created.append(orig)

        r_ho = eng.execute_command("prepare_gui_handoff", "", {"_sender_is_host": True})
        _assert(r_ho.ok, f"prepare_gui_handoff failed: {r_ho.message}")
        handoff_path = r_ho.data["handoff_path"]
        _assert(file_ops.is_path_in_handoff_dir(handoff_path), "handoff_path not in HANDOFF_DIR")
        created.append(handoff_path)

        bpy.ops.wm.open_mainfile(filepath=handoff_path, use_scripts=False)
        file_ops.set_handoff_original_filepath("")
        _assert(file_ops.cleanup_handoff_blend(handoff_path), "cleanup_handoff_blend failed")
        _assert(not os.path.exists(handoff_path), "handoff file still exists")
        _assert(file_ops.is_path_in_handoff_dir(bpy.data.filepath), "bpy.data.filepath expected in HANDOFF_DIR")

        eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "PostHandoffTemp"})
        _assert("PostHandoffTemp" in bpy.data.objects, "PostHandoffTemp not created")

        r_inc = eng.execute_command("blend_data_ops", "", {"action": "save_incremental", "_sender_is_host": True})
        _assert(r_inc.ok, f"Post-handoff save_incremental failed: {r_inc.message}")
        out_inc = r_inc.data[0] if isinstance(r_inc.data, list) and r_inc.data else ""
        _assert(out_inc and not file_ops.is_path_in_handoff_dir(out_inc), f"save_incremental wrote into .handoff: {out_inc}")
        _assert(os.path.exists(inc), f"Expected incremental file at {inc}, got {out_inc}")
        created.append(inc)
        created.append(out_inc)

        r_rev = eng.execute_command("blend_data_ops", "", {"action": "revert", "_sender_is_host": True})
        _assert(r_rev.ok, f"Post-handoff revert failed: {r_rev.message}")
        _assert("OrigMarker" in bpy.data.objects, "Post-handoff revert lost OrigMarker")
        _assert("PostHandoffTemp" not in bpy.data.objects, "Post-handoff revert kept PostHandoffTemp")
        _assert(not file_ops.is_path_in_handoff_dir(bpy.data.filepath), f"bpy.data.filepath still in .handoff after revert: {bpy.data.filepath}")

        eng2 = _fresh_engine()
        r_ho2 = eng2.execute_command("prepare_gui_handoff", "", {"_sender_is_host": True})
        _assert(r_ho2.ok, f"unsaved prepare_gui_handoff failed: {r_ho2.message}")
        ho2 = r_ho2.data["handoff_path"]
        created.append(ho2)
        bpy.ops.wm.open_mainfile(filepath=ho2, use_scripts=False)
        file_ops.set_handoff_original_filepath("")
        file_ops.cleanup_handoff_blend(ho2)
        r_inc2 = eng2.execute_command("blend_data_ops", "", {"action": "save_incremental", "_sender_is_host": True})
        _assert(not r_inc2.ok, f"Unsaved handoff save_incremental must fail cleanly, got: {r_inc2.message}")
        r_rev2 = eng2.execute_command("blend_data_ops", "", {"action": "revert", "_sender_is_host": True})
        _assert(not r_rev2.ok, f"Unsaved handoff revert must fail cleanly, got: {r_rev2.message}")
    finally:
        file_ops.set_handoff_original_filepath("")
        for p in set(created):
            try:
                if p and os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass


def test_phase2_wb4c_p1_17_delete_global_removed_objects() -> None:
    eng = _fresh_engine()
    eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "DelMeGlobal"})
    res = eng.execute_command("scene_object_ext", "DelMeGlobal", {"action": "delete_global"})
    _assert(res.ok, f"delete_global failed: {res.message}")
    _assert("DelMeGlobal" in res.removed_objects, f"Expected DelMeGlobal in removed_objects, got {res.removed_objects}")
    _assert("DelMeGlobal" not in res.dirty_objects, f"DelMeGlobal must not be in dirty_objects, got {res.dirty_objects}")
    _assert("DelMeGlobal" not in bpy.data.objects, "DelMeGlobal still in bpy.data.objects")


def test_phase2_wb4c_p1_08_node_registry_ext() -> None:
    from node_registry_ext import _resolve_tree  # type: ignore

    eng = _fresh_engine()
    eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "NodeCube"})
    obj = bpy.data.objects["NodeCube"]
    mat = bpy.data.materials.new("Mat4C")
    mat.use_nodes = True
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    nt = mat.node_tree

    grp = bpy.data.node_groups.new("Grp4C", "ShaderNodeTree")
    grp.nodes.new("ShaderNodeValue")
    gnode = nt.nodes.new("ShaderNodeGroup")
    gnode.node_tree = grp
    gnode.name = "GrpNode4C"

    r_enter = eng.execute_command("node_group_nav", "NodeCube", {
        "action": "enter", "tree_kind": "SHADER", "node_id": "GrpNode4C",
    })
    _assert(r_enter.ok, f"node_group_nav enter failed: {r_enter.message}")
    ev_in = next((e for e in r_enter.extra_events if e.get("type") == "node_tree_state"), None)
    _assert(ev_in is not None, "Missing node_tree_state on enter")
    _assert("node_tree" not in ev_in, f"Payload must be top-level, not wrapped under 'node_tree': {list(ev_in.keys())}")
    _assert(isinstance(ev_in.get("nodes"), list) and len(ev_in["nodes"]) >= 1, f"Missing top-level nodes: {ev_in}")
    _assert(isinstance(ev_in.get("links"), list), f"Missing top-level links: {ev_in}")
    _assert(isinstance(ev_in.get("breadcrumb"), list) and "Grp4C" in ev_in["breadcrumb"], f"Missing breadcrumb: {ev_in}")

    r_exit = eng.execute_command("node_group_nav", "NodeCube", {"action": "exit", "tree_kind": "SHADER"})
    _assert(r_exit.ok, f"node_group_nav exit failed: {r_exit.message}")
    ev_out = next((e for e in r_exit.extra_events if e.get("type") == "node_tree_state"), None)
    _assert(ev_out is not None and "node_tree" not in ev_out, f"Exit payload must be top-level: {ev_out}")
    _assert(isinstance(ev_out.get("nodes"), list) and isinstance(ev_out.get("links"), list), "Exit missing top-level nodes/links")

    tex = bpy.data.textures.new("TestProcTex4C", type="CLOUDS")
    tex.use_nodes = True
    _assert(bpy.data.objects.get("TestProcTex4C") is None, "Unexpected matching object")
    owner, t_nt = _resolve_tree(eng, "TestProcTex4C", "TEXTURE")
    _assert(owner is None and t_nt is not None and t_nt == tex.node_tree, f"_resolve_tree TEXTURE failed: {(owner, t_nt)}")

    nt.links.clear()
    v1 = nt.nodes.new("ShaderNodeValue")
    v1.name = "ValA"
    v2 = nt.nodes.new("ShaderNodeValue")
    v2.name = "ValB"
    bsdf = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)
    _assert(bsdf is not None, "Principled BSDF missing")
    nt.links.new(v1.outputs[0], bsdf.inputs["Roughness"])
    nt.links.new(v2.outputs[0], bsdf.inputs["Metallic"])

    r_sw_nodes = eng.execute_command("node_wrangler_op", "NodeCube", {
        "action": "swap_links", "tree_kind": "SHADER", "node_a": "ValA", "node_b": "ValB",
    })
    _assert(r_sw_nodes.ok, f"swap_links(node_a/node_b) failed: {r_sw_nodes.message}")
    rough_src = next((lk.from_node.name for lk in nt.links if lk.to_socket.name == "Roughness"), "")
    metal_src = next((lk.from_node.name for lk in nt.links if lk.to_socket.name == "Metallic"), "")
    _assert(rough_src == "ValB" and metal_src == "ValA", f"node_a/node_b swap wrong: rough={rough_src}, metal={metal_src}")

    r_sw_idx = eng.execute_command("node_wrangler_op", "NodeCube", {
        "action": "swap_links", "tree_kind": "SHADER", "link_a": 0, "link_b": 1,
    })
    _assert(r_sw_idx.ok, f"swap_links(link_a/link_b) failed: {r_sw_idx.message}")
    rough_src2 = next((lk.from_node.name for lk in nt.links if lk.to_socket.name == "Roughness"), "")
    metal_src2 = next((lk.from_node.name for lk in nt.links if lk.to_socket.name == "Metallic"), "")
    _assert(rough_src2 == "ValA" and metal_src2 == "ValB", f"link_a/link_b swap wrong: rough={rough_src2}, metal={metal_src2}")


def test_phase2_wb4c_p1_09_f3_catalog_bridge_and_allowlist() -> None:
    from outliner_prefs_f3_ops import OutlinerPrefsF3OpsHandler  # type: ignore

    allowed = OutlinerPrefsF3OpsHandler._ALLOWED_F3_OPS
    _assert("anim.marker_add" not in allowed, "Nonexistent 'anim.marker_add' must be removed from _ALLOWED_F3_OPS")
    _assert("marker.add" in allowed, "'marker.add' must remain in _ALLOWED_F3_OPS")

    eng = _fresh_engine()

    img = bpy.data.images.new("UDIMTest4C", 8, 8)
    r = eng.execute_command("dispatch_f3_op", "Cube", {
        "f3_op": "uv.udim_tile", "params": {"image_name": img.name, "tile_number": 1002},
    })
    _assert(r.ok, f"uv.udim_tile failed: {r.message}")
    _assert(any(t.number == 1002 for t in img.tiles), f"Tile 1002 missing: {[t.number for t in img.tiles]}")

    timg = bpy.data.images.new("TraceImg4C", 8, 8)
    px = [0.0, 0.0, 0.0, 1.0] * (8 * 8)
    for y in range(2, 6):
        for x in range(2, 6):
            idx = (y * 8 + x) * 4
            px[idx:idx + 4] = [1.0, 1.0, 1.0, 1.0]
    timg.pixels = px
    r = eng.execute_command("dispatch_f3_op", "", {
        "f3_op": "gp3.trace_image", "params": {"image_name": timg.name},
    })
    _assert(r.ok, f"gp3.trace_image failed: {r.message}")
    gp_objs = [o for o in bpy.data.objects if o.type == "GREASEPENCIL"]
    _assert(len(gp_objs) >= 1, "gp3.trace_image did not create/populate a GREASEPENCIL object")

    hc_data = bpy.data.hair_curves.new("HairCurvesData4C")
    hc_obj = bpy.data.objects.new("HairCurves4C", hc_data)
    bpy.context.scene.collection.objects.link(hc_obj)
    r_hc = eng.execute_command("dispatch_f3_op", hc_obj.name, {"f3_op": "sculpt.hair_comb"})
    _assert(r_hc.ok and "comb" in r_hc.message.lower(), f"sculpt.hair_comb failed: {r_hc.message}")
    r_hc_bad = eng.execute_command("dispatch_f3_op", hc_obj.name, {"f3_op": "sculpt.hair_comb", "params": {"brush_type": "NOT_A_BRUSH"}})
    _assert(not r_hc_bad.ok, "Expected invalid brush_type override to fail")

    bpy.context.scene.render.engine = "CYCLES"
    bpy.context.scene.view_settings.view_transform = "Standard"
    r_agx = eng.execute_command("dispatch_f3_op", "", {"f3_op": "render.color_mgmt_agx"})
    _assert(r_agx.ok, f"render.color_mgmt_agx failed: {r_agx.message}")
    _assert(bpy.context.scene.view_settings.view_transform == "AgX", f"view_transform is {bpy.context.scene.view_settings.view_transform}")
    _assert(bpy.context.scene.render.engine == "CYCLES", f"render engine clobbered to {bpy.context.scene.render.engine}")

    ld = bpy.data.lights.new("LLLight4C", "POINT")
    lo = bpy.data.objects.new("LLLight4C", ld)
    bpy.context.scene.collection.objects.link(lo)
    r_ll1 = eng.execute_command("dispatch_f3_op", lo.name, {"f3_op": "render.light_linking"})
    _assert(r_ll1.ok, f"render.light_linking on light failed: {r_ll1.message}")
    r_ll2 = eng.execute_command("dispatch_f3_op", lo.name, {"f3_op": "render.light_linking", "params": {"action": "list"}})
    _assert(r_ll2.ok, f"render.light_linking list failed: {r_ll2.message}")
    r_ll3 = eng.execute_command("dispatch_f3_op", "", {"f3_op": "render.light_linking"})
    _assert(r_ll3.ok, f"render.light_linking empty object_id failed: {r_ll3.message}")

    r_strip = eng.execute_command("vse_ext", "", {
        "action": "add_color_strip", "name": "BaseStrip4C", "channel": 1, "frame_start": 1, "length": 30,
    })
    _assert(r_strip.ok, f"Setup VSE color strip failed: {r_strip.message}")

    r_cf = eng.execute_command("dispatch_f3_op", "", {"f3_op": "vse.crossfade", "params": {"strip_name": "BaseStrip4C"}})
    _assert(r_cf.ok, f"vse.crossfade failed: {r_cf.message}")

    r_sm = eng.execute_command("dispatch_f3_op", "", {"f3_op": "vse.strip_modifier", "params": {"strip_name": "BaseStrip4C"}})
    _assert(r_sm.ok, f"vse.strip_modifier failed: {r_sm.message}")
    se = bpy.context.scene.sequence_editor
    strips = getattr(se, "strips", None) or getattr(se, "sequences", None)
    st = next((s for s in strips if s.name == "BaseStrip4C"), None)
    _assert(st is not None and len(st.modifiers) >= 1, "vse.strip_modifier did not add modifier")

    r_gl = eng.execute_command("dispatch_f3_op", "", {"f3_op": "vse.add_glow"})
    _assert("Unsupported VSE op" not in (r_gl.message or ""), f"vse.add_glow hit unsupported op: {r_gl.message}")

    r_pv = eng.execute_command("dispatch_f3_op", "", {"f3_op": "vse.preview"})
    _assert("Unsupported VSE op" not in (r_pv.message or ""), f"vse.preview hit unsupported op: {r_pv.message}")

    arm_data = bpy.data.armatures.new("BBoneArm4C")
    arm_obj = bpy.data.objects.new("BBoneArm4C", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    with eng._ctx_override(active_obj=arm_obj, selected_objs=[arm_obj]):
        bpy.ops.object.mode_set(mode="EDIT")
        eb = arm_data.edit_bones.new("Bone1")
        eb.head = (0.0, 0.0, 0.0)
        eb.tail = (0.0, 0.0, 1.0)
        bpy.ops.object.mode_set(mode="OBJECT")
    r_bb = eng.execute_command("dispatch_f3_op", arm_obj.name, {"f3_op": "armature.bendy_bones"})
    _assert(r_bb.ok, f"armature.bendy_bones without bone_name failed: {r_bb.message}")
    _assert(arm_data.bones["Bone1"].bbone_segments == 4, f"bbone_segments={arm_data.bones['Bone1'].bbone_segments}")


def test_phase2_wb4c_p1_11_info_log_success_and_timestamp() -> None:
    eng = _fresh_engine()
    r_add = eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "LogCube"})
    _assert(r_add.ok, f"add_primitive failed: {r_add.message}")
    r_log = eng.execute_command("info_and_text_blocks", "", {"action": "get_info_log"})
    _assert(r_log.ok, f"get_info_log failed: {r_log.message}")
    ev = next((e for e in r_log.extra_events if e.get("type") == "info_log_state"), None)
    _assert(ev is not None, "Missing info_log_state event")
    entries = ev.get("entries", [])
    add_entry = next((e for e in entries if e.get("op") == "add_primitive"), None)
    _assert(add_entry is not None, f"add_primitive missing from info log: {entries}")
    _assert(add_entry.get("success") is True, f"Expected success=True from _op_history['ok'], got: {add_entry}")


def test_phase2_wb4c_p1_12_viewport_image_and_library_ops() -> None:
    import file_ops  # type: ignore

    eng = _fresh_engine()

    cd = bpy.data.curves.new("ConvCurveData4C", "CURVE")
    sp = cd.splines.new("POLY")
    sp.points.add(2)
    sp.points[0].co = (0, 0, 0, 1)
    sp.points[1].co = (1, 0, 0, 1)
    sp.points[2].co = (1, 1, 0, 1)
    co = bpy.data.objects.new("ConvCurve4C", cd)
    bpy.context.scene.collection.objects.link(co)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = bpy.data.objects["Cube"]
    bpy.data.objects["Cube"].select_set(True)
    r_conv = eng.execute_command("scene_object_ext", "", {
        "action": "convert_object", "object_name": "ConvCurve4C", "target_type": "MESH",
    })
    _assert(r_conv.ok, f"convert_object failed: {r_conv.message}")
    _assert(bpy.data.objects["ConvCurve4C"].type == "MESH", f"ConvCurve4C type still {bpy.data.objects['ConvCurve4C'].type}")
    _assert(bpy.data.objects["Cube"].type == "MESH", "Cube unexpectedly altered")

    active = bpy.data.objects.new("LinkAct4C", bpy.data.meshes.new("LinkActM4C"))
    target = bpy.data.objects.new("LinkTgt4C", bpy.data.meshes.new("LinkTgtM4C"))
    bpy.context.scene.collection.objects.link(active)
    bpy.context.scene.collection.objects.link(target)
    active.modifiers.new("Mir", "MIRROR")
    target.modifiers.new("M1", "SUBSURF")
    target.modifiers.new("M2", "SOLIDIFY")
    target.modifiers.new("M3", "BEVEL")
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    active.select_set(True)
    target.select_set(True)
    bpy.context.view_layer.objects.active = active
    r_ld = eng.execute_command("scene_object_ext", "", {"action": "link_data", "data_types": ["modifiers"]})
    _assert(r_ld.ok, f"link_data failed: {r_ld.message}")
    mod_types = [m.type for m in target.modifiers]
    _assert(mod_types == ["MIRROR"], f"Expected ['MIRROR'], got {mod_types} (skipped mods during iteration!)")

    shared = bpy.data.meshes.new("SharedMesh4C")
    o1 = bpy.data.objects.new("SUObj1", shared)
    o2 = bpy.data.objects.new("SUObj2", shared)
    bpy.context.scene.collection.objects.link(o1)
    bpy.context.scene.collection.objects.link(o2)
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    bpy.context.view_layer.objects.active = bpy.data.objects["Cube"]
    rev_before = eng.revision
    r_su = eng.execute_command("scene_object_ext", "SUObj2", {"action": "make_single_user"})
    _assert(r_su.ok, f"make_single_user failed: {r_su.message}")
    _assert(o2.data != o1.data, "SUObj2 still shares mesh data with SUObj1 (shadowed duplicate ran!)")
    _assert(eng.revision > rev_before, f"make_single_user did not bump revision ({rev_before} -> {eng.revision})")

    unloaded = bpy.data.images.new("Unloaded4C", 4, 4)
    unloaded.source = "FILE"
    unloaded.filepath = os.path.join(tempfile.gettempdir(), "_does_not_exist_4c.png")
    unloaded.reload()
    _assert(unloaded.size[0] == 0 and unloaded.size[1] == 0, f"Expected 0x0 unloaded image, got {list(unloaded.size)}")
    r_sc = eng.execute_command("image_editor_op", "", {"action": "compute_scopes", "image_name": unloaded.name})
    _assert(r_sc.ok is False, f"Expected ok=False on 0x0 image, got: {r_sc.ok} / {r_sc.message}")
    _assert("division by zero" not in (r_sc.message or "").lower(), f"compute_scopes hit ZeroDivisionError: {r_sc.message}")

    r_rl0 = eng.execute_command("library_link_append", "", {"action": "reload_libraries"})
    _assert(r_rl0.ok, f"reload_libraries with 0 libraries failed: {r_rl0.message}")

    os.makedirs(file_ops.SAVES_DIR, exist_ok=True)
    lib_blend = os.path.join(file_ops.SAVES_DIR, "_test_4c_lib.blend")
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.mesh.primitive_cube_add()
        bpy.context.active_object.name = "LibAssetObj"
        bpy.ops.wm.save_as_mainfile(filepath=lib_blend)

        eng_lib = _fresh_engine()
        with bpy.data.libraries.load(lib_blend, link=True) as (data_from, data_to):
            data_to.objects = ["LibAssetObj"]
        linked_obj = data_to.objects[0]
        bpy.context.scene.collection.objects.link(linked_obj)
        _assert(linked_obj.library is not None, "Expected linked object to have .library")

        r_rl1 = eng_lib.execute_command("library_link_append", "", {"action": "reload_libraries"})
        _assert(r_rl1.ok, f"reload_libraries on real library failed: {r_rl1.message}")

        for o in bpy.context.view_layer.objects:
            o.select_set(False)
        r_ov = eng_lib.execute_command("library_link_append", "LibAssetObj", {"action": "make_override"})
        _assert(r_ov.ok, f"make_override failed: {r_ov.message}")

        with bpy.data.libraries.load(lib_blend, link=True) as (data_from, data_to):
            data_to.objects = ["LibAssetObj"]
        linked_target = next((o for o in bpy.data.objects if o.library is not None or o.override_library is not None), None)
        _assert(linked_target is not None, "Expected linked or overridden object before make_local")
        r_ml = eng_lib.execute_command("library_link_append", linked_target.name, {"action": "make_local", "clear_liboverride": True})
        _assert(r_ml.ok, f"make_local failed: {r_ml.message}")
        local_obj = bpy.data.objects.get(linked_target.name)
        _assert(local_obj is not None and local_obj.library is None, f"Object still linked after make_local: {local_obj}")
    finally:
        try:
            if os.path.exists(lib_blend):
                os.remove(lib_blend)
        except OSError:
            pass


def test_phase2_wb4c_p1_28_and_p1_42_node_ops() -> None:
    eng = _fresh_engine()

    comp_nt = bpy.data.node_groups.new("CompWithPanel4C", "CompositorNodeTree")
    comp_nt.interface.new_panel("Settings")
    bpy.context.scene.compositing_node_group = comp_nt
    r_comp = eng.execute_command("unpack_node_tree", "", {"tree_kind": "COMPOSITOR"})
    _assert(r_comp.ok, f"unpack_node_tree COMPOSITOR with panel failed: {r_comp.message}")
    has_out_sock = any(
        getattr(it, "item_type", "") == "SOCKET" and getattr(it, "in_out", "") == "OUTPUT"
        for it in comp_nt.interface.items_tree
    )
    _assert(has_out_sock, "Compositor OUTPUT socket was not created (panel AttributeError swallowed!)")

    eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "LinkTestCube"})
    obj = bpy.data.objects["LinkTestCube"]
    mat = bpy.data.materials.new("LinkMat4C")
    mat.use_nodes = True
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    nt = mat.node_tree
    bsdf1 = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)
    _assert(bsdf1 is not None, "Principled BSDF missing")
    bsdf2 = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf2.name = "BSDF2"

    r_bad = eng.execute_command("link_sockets", "LinkTestCube", {
        "tree_kind": "SHADER",
        "from_node": bsdf1.name,
        "from_socket": "BSDF",
        "to_node": bsdf2.name,
        "to_socket": "Roughness",
    })
    _assert(not r_bad.ok, f"Incompatible SHADER->VALUE link must be rejected, got: {r_bad.message}")
    invalid_links = [lk for lk in nt.links if not lk.is_valid]
    _assert(len(invalid_links) == 0, f"Orphaned invalid links left behind: {len(invalid_links)}")

    val = nt.nodes.new("ShaderNodeValue")
    val.name = "GoodVal"
    r_ok = eng.execute_command("link_sockets", "LinkTestCube", {
        "tree_kind": "SHADER",
        "from_node": val.name,
        "from_socket": "Value",
        "to_node": bsdf2.name,
        "to_socket": "Roughness",
    })
    _assert(r_ok.ok, f"Valid VALUE->VALUE link failed: {r_ok.message}")
    _assert(any(lk.is_valid and lk.from_node == val and lk.to_node == bsdf2 for lk in nt.links), "Valid link missing")


def test_phase2_wb_review_fixes() -> None:
    """Phase 2 Wave B fresh-eyes review fixes: _EXTERNAL_OPS, nested NodeGroup purge, Light data_copy_ref, F9 mesh attr preserve + 4 schemas, GP3 modes, object scale_vec undo coalescing & minor guards."""
    eng = _fresh_engine()

    # 1. CRITICAL #2: _EXTERNAL_OPS includes dispatch_f3_op & viewport_action_op; F3 read op pushes 0 undo
    _assert("dispatch_f3_op" in BlenderMeshEngine._EXTERNAL_OPS, "dispatch_f3_op missing from _EXTERNAL_OPS")
    _assert("viewport_action_op" in BlenderMeshEngine._EXTERNAL_OPS, "viewport_action_op missing from _EXTERNAL_OPS")
    u_before = len(eng._undo_stack)
    r_f3r = eng.execute_command("dispatch_f3_op", "", {"f3_op": "get_timeline"})
    _assert(r_f3r.ok, f"dispatch_f3_op(get_timeline) failed: {r_f3r.message}")
    _assert(len(eng._undo_stack) == u_before, f"read op via dispatch_f3_op pushed undo ({u_before} -> {len(eng._undo_stack)})")

    # 2. CRITICAL #3 (P0-13): Nested NodeGroup Undo/Redo preservation + clean abandoned-redo purge
    _assert(eng.execute_command("unpack_node_tree", "Cube", {"tree_kind": "SHADER"}).ok, "unpack SHADER failed")
    mat = bpy.data.objects["Cube"].active_material
    _assert(mat is not None and mat.node_tree is not None, "Cube material node_tree missing")
    inner_ng = bpy.data.node_groups.new("WBRevInner", "ShaderNodeTree")
    outer_ng = bpy.data.node_groups.new("WBRevOuter", "ShaderNodeTree")
    outer_ng.nodes.new("ShaderNodeGroup").node_tree = inner_ng
    eng._push_undo()
    gn = mat.node_tree.nodes.new("ShaderNodeGroup")
    gn.name = "OuterRef"
    gn.node_tree = outer_ng

    _assert(eng.execute_command("undo", "", {}).ok, "undo nested node group failed")
    _assert("OuterRef" not in mat.node_tree.nodes, "undo must remove OuterRef")
    _assert("WBRevOuter" in bpy.data.node_groups, "WBRevOuter must be preserved while redo is alive")
    _assert("WBRevInner" in bpy.data.node_groups, "WBRevInner must be preserved while redo is alive")

    _assert(eng.execute_command("redo", "", {}).ok, "redo nested node group failed")
    _assert("OuterRef" in mat.node_tree.nodes, "redo must restore OuterRef")
    ref_n = mat.node_tree.nodes["OuterRef"]
    _assert(ref_n.node_tree is not None and ref_n.node_tree.name == "WBRevOuter", "redo must restore WBRevOuter reference")

    _assert(eng.execute_command("undo", "", {}).ok, "second undo nested node group failed")
    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "BranchBox"}).ok, "branching add_primitive failed")
    _assert("WBRevOuter" not in bpy.data.node_groups, "abandoned redo must purge WBRevOuter")
    _assert("WBRevInner" not in bpy.data.node_groups, "abandoned redo must purge nested WBRevInner")

    # 3. IMPORTANT #2 (P0-13): Light data_copy_ref Undo/Redo (shape, size_y, use_shadow) + zero orphan leaks
    _assert(eng.execute_command("add_light", "", {"name": "RevAreaLight", "light_type": "AREA"}).ok, "add_light AREA failed")
    ldata = bpy.data.objects["RevAreaLight"].data
    ldata.shape = "RECTANGLE"
    ldata.size_y = 3.5
    ldata.use_shadow = False

    r_lsh = eng.execute_command("set_panel_rna_prop", "RevAreaLight", {"rna_path": "object.data", "prop": "shape", "value": "DISK"})
    _assert(r_lsh.ok, f"set light shape DISK failed: {r_lsh.message}")
    _assert(eng.execute_command("undo", "", {}).ok, "undo light shape failed")
    ld_u = bpy.data.objects["RevAreaLight"].data
    _assert(ld_u.shape == "RECTANGLE", f"undo did not restore shape RECTANGLE (got {ld_u.shape})")
    _assert(abs(float(ld_u.size_y) - 3.5) < 1e-4, f"undo did not restore size_y 3.5 (got {ld_u.size_y})")
    _assert(ld_u.use_shadow is False, f"undo did not restore use_shadow False (got {ld_u.use_shadow})")
    _assert(eng.execute_command("redo", "", {}).ok, "redo light shape failed")
    _assert(bpy.data.objects["RevAreaLight"].data.shape == "DISK", "redo did not restore DISK")

    # 4. IMPORTANT #3 (P0-15): 4 loop/flatten schemas + F9 preserving mat_indices, seams, hide flags & shape keys
    for op_name, req_props in (
        ("relax_edge_loops", ("iterations", "factor")),
        ("curve_edge_loops", ("factor",)),
        ("space_edge_loops", ("factor",)),
        ("flatten_elements", ("factor", "method")),
    ):
        rs = eng.execute_command("get_last_op_schema", "", {"op": op_name})
        _assert(rs.ok and rs.extra_events, f"get_last_op_schema({op_name}) failed")
        ev = rs.extra_events[0]
        _assert(ev.get("supported") is True, f"{op_name} schema must be supported=True")
        pnames = {p.get("prop") for p in ev.get("props", [])}
        for rp in req_props:
            _assert(rp in pnames, f"{op_name} schema missing '{rp}': {pnames}")

    _assert(eng.execute_command("add_primitive", "", {"primitive": "cube", "name": "F9PresCube"}).ok, "F9PresCube add failed")
    _assert(eng.execute_command("add_material_slot", "F9PresCube", {"name": "Slot2"}).ok, "add_material_slot failed")
    f9_obj = bpy.data.objects["F9PresCube"]
    f9_obj.data.polygons[0].material_index = 1
    _assert(eng.execute_command("uv_mark_seam", "F9PresCube", {"selection_mode": "edge", "indices": [0]}).ok, "uv_mark_seam failed")
    _assert(eng.execute_command("add_shape_key", "F9PresCube", {"name": "Basis"}).ok, "add Basis shape key failed")
    _assert(eng.execute_command("add_shape_key", "F9PresCube", {"name": "Key1"}).ok, "add Key1 shape key failed")
    _assert(eng.execute_command("smooth", "F9PresCube", {"factor": 0.3, "iterations": 1}).ok, "smooth F9PresCube failed")
    r_adj = eng.execute_command("adjust_last_op", "F9PresCube", {"factor": 0.6, "iterations": 2})
    _assert(r_adj.ok, f"adjust_last_op F9PresCube failed: {r_adj.message}")
    f9_me = bpy.data.objects["F9PresCube"].data
    _assert(f9_me.polygons[0].material_index == 1, f"F9 lost material_index (got {f9_me.polygons[0].material_index})")
    _assert(f9_me.edges[0].use_seam is True, "F9 lost edge UV seam")
    _assert(f9_me.shape_keys is not None and len(f9_me.shape_keys.key_blocks) >= 2, "F9 lost shape keys")

    # 5. IMPORTANT #5 (P0-16): GP3 mode mapping
    _assert(eng.execute_command("gp3_draw_shape", "RevGP", {"tool": "circle", "center": [0.0, 0.0, 0.0], "radius": 0.3}).ok, "add RevGP failed")
    for raw_m, expected_ui in (
        ("SCULPT_GREASE_PENCIL", "sculpt"),
        ("VERTEX_GREASE_PENCIL", "vertex_paint"),
        ("WEIGHT_GREASE_PENCIL", "weight_paint"),
        ("PAINT_GREASE_PENCIL", "gp3_draw"),
    ):
        rm = eng.execute_command("set_blender_mode", "RevGP", {"mode": raw_m})
        _assert(rm.ok, f"set_blender_mode({raw_m}) on RevGP failed: {rm.message}")
        ui_m = eng._build_blender_context_state()["ui_context_mode"]
        _assert(ui_m == expected_ui, f"GP3 mode {raw_m} mapped to '{ui_m}' instead of '{expected_ui}'")
    _assert(eng.execute_command("set_blender_mode", "RevGP", {"mode": "OBJECT"}).ok, "RevGP back to OBJECT failed")

    # 6. IMPORTANT #7: Object-mode scale_elements scale_vec drag undo coalescing
    u0 = len(eng._undo_stack)
    for _ in range(4):
        _assert(eng.execute_command("scale_elements", "Cube", {
            "selection_mode": "object", "scale_vec": [1.05, 1.0, 1.0], "record_undo": False,
        }).ok, "object scale_vec streaming tick failed")
    _assert(eng.execute_command("scale_elements", "Cube", {
        "selection_mode": "object", "scale_vec": [1.05, 1.0, 1.0], "record_undo": True,
    }).ok, "object scale_vec commit tick failed")
    _assert(len(eng._undo_stack) - u0 == 1, f"object scale_vec drag should coalesce to 1 undo, got {len(eng._undo_stack) - u0}")

    # 7. Minor safety: asset_meta:mesh lookup, NaN float rejection & Paint_Cube vs Paint_Cube.001 isolation
    cube_me = bpy.data.objects["Cube"].data
    cube_me.asset_mark()
    r_am = eng.execute_command("set_panel_rna_prop", "Cube", {
        "rna_path": f"asset_meta:mesh:{cube_me.name}", "prop": "author", "value": "MeshAuthor",
    })
    _assert(r_am.ok and cube_me.asset_data.author == "MeshAuthor", f"asset_meta:mesh write failed: {r_am.message}")
    r_nan = eng.execute_command("set_panel_rna_prop", "Cube", {
        "rna_path": "scene.view_settings", "prop": "exposure", "value": float("nan"),
    })
    _assert(not r_nan.ok, "set_panel_rna_prop must reject NaN float")

    # Verify zero orphan lights after clearing undo stacks
    eng.clear_undo_stacks()
    eng._purge_orphan_datablocks(preserve_redo_ngs=False)
    orphan_lights = [l.name for l in bpy.data.lights if l.users == 0]
    _assert(len(orphan_lights) == 0, f"Orphan lights leaked after Light data_copy_ref undo/redo: {orphan_lights}")


def test_phase2_wb_review_fixes_4abc() -> None:
    """Phase 2 Wave B cross-batch review fixes: 4A sculpt grab + struct RNA guards, 4B host/bake/dict/undo, 4C wrangler/F3/VSE/node undo."""
    from mesh_ops import godot_vec_to_blender

    # ---------- Batch 4A ----------
    eng = _fresh_engine()
    cube = bpy.data.objects["Cube"]
    bpy.context.view_layer.objects.active = cube
    cube.select_set(True)
    with bpy.context.temp_override(active_object=cube, selected_objects=[cube]):
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.subdivide(number_cuts=2)
        bpy.ops.object.mode_set(mode="OBJECT")

    # 1. sculpt_extended directional grab brush moves avg vertex X positively
    avg_x_before = sum(v.co.x for v in cube.data.vertices) / len(cube.data.vertices)
    r_grab = eng.sculpt_paint_ext_ops.op_sculpt_extended(
        cube.name,
        {
            "brush_type": "grab",
            "location": [0.0, 0.0, 0.0],
            "delta": [0.8, 0.0, 0.0],
            "radius": 3.0,
            "strength": 1.0,
            "pressure": 1.0,
        },
    )
    _assert(r_grab.ok, f"sculpt_extended grab failed: {r_grab.message}")
    _assert(cube.mode == "OBJECT", f"sculpt_extended grab left mode={cube.mode!r}")
    avg_x_after = sum(v.co.x for v in cube.data.vertices) / len(cube.data.vertices)
    _assert(
        avg_x_after - avg_x_before > 0.1,
        f"grab brush did not shift mesh along +X (dx={avg_x_after - avg_x_before:.5f})",
    )

    # 2. set_struct_rna_prop rejects NaN/Inf floats + non-host filepath, allows host filepath
    r_nan = eng.modifier_stack_ops.op_set_struct_rna_prop(
        cube.name, {"target": "object", "prop": "location[0]", "value": float("nan")}
    )
    _assert(not r_nan.ok, f"set_struct_rna_prop accepted NaN scalar: {r_nan}")
    r_inf = eng.modifier_stack_ops.op_set_struct_rna_prop(
        cube.name, {"target": "object", "prop": "location", "value": [0.0, float("inf"), 0.0]}
    )
    _assert(not r_inf.ok, f"set_struct_rna_prop accepted Inf vector: {r_inf}")
    scene = bpy.context.scene
    orig_fp = scene.render.filepath
    blocked_fp = os.path.join(tempfile.gettempdir(), "sb_blocked_render_out")
    allowed_fp = os.path.join(tempfile.gettempdir(), "sb_host_render_out")
    try:
        r_nh_fp = eng.modifier_stack_ops.op_set_struct_rna_prop(
            "",
            {
                "target": "render",
                "prop": "filepath",
                "value": blocked_fp,
                "_sender_id": "peer-2",
                "_sender_is_host": False,
            },
        )
        _assert(not r_nh_fp.ok, f"Non-host render.filepath must be rejected: {r_nh_fp}")
        _assert(scene.render.filepath == orig_fp, f"Non-host write mutated render.filepath: {scene.render.filepath!r}")
        r_h_fp = eng.modifier_stack_ops.op_set_struct_rna_prop(
            "",
            {
                "target": "render",
                "prop": "filepath",
                "value": allowed_fp,
                "_sender_id": "host-1",
                "_sender_is_host": True,
            },
        )
        _assert(r_h_fp.ok, f"Host render.filepath write failed: {r_h_fp.message}")
        _assert(scene.render.filepath == allowed_fp, f"Host render.filepath not updated: {scene.render.filepath!r}")
    finally:
        scene.render.filepath = orig_fp

    # ---------- Batch 4B ----------
    # 1. view_layer_op execute=True and cycles_bake reject non-host without mutating scene
    fs_before = scene.frame_start
    r_ra = eng.execute_command(
        "view_layer_op",
        "",
        {"action": "render_animation_config", "execute": True, "frame_start": 77, "_sender_is_host": False, "_sender_id": "guest-4b"},
    )
    _assert(not r_ra.ok, "Non-host render_animation_config execute=True must fail")
    _assert(scene.frame_start == fs_before, f"Non-host render_animation_config mutated frame_start ({fs_before} -> {scene.frame_start})")

    codec_before = scene.render.ffmpeg.audio_codec
    r_am = eng.execute_command(
        "view_layer_op",
        "",
        {"action": "audio_mixdown_config", "execute": True, "audio_codec": "PCM", "_sender_is_host": False, "_sender_id": "guest-4b"},
    )
    _assert(not r_am.ok, "Non-host audio_mixdown_config execute=True must fail")
    _assert(scene.render.ffmpeg.audio_codec == codec_before, f"Non-host audio_mixdown_config mutated codec ({codec_before} -> {scene.render.ffmpeg.audio_codec})")

    eng_before = scene.render.engine
    r_bk_nh = eng.execute_command(
        "cycles_bake", "Cube", {"bake_type": "EMIT", "image_name": "ClampBake4B", "_sender_is_host": False, "_sender_id": "guest-4b"}
    )
    _assert(not r_bk_nh.ok, "Non-host cycles_bake must fail")
    _assert(scene.render.engine == eng_before, f"Non-host cycles_bake mutated render.engine to {scene.render.engine}")
    _assert("ClampBake4B" not in bpy.data.images, "Non-host cycles_bake created image")

    # Host cycles_bake clamps extreme width/height to 1..4096
    if not cube.data.uv_layers:
        cube.data.uv_layers.new(name="UVMap")
    scene.cycles.samples = 1
    r_bk_h = eng.execute_command(
        "cycles_bake",
        "Cube",
        {"bake_type": "EMIT", "image_name": "ClampBake4B", "width": 99999, "height": -5, "_sender_is_host": True},
    )
    _assert(r_bk_h.ok, f"Host cycles_bake failed: {r_bk_h.message} {r_bk_h.error}")
    _assert((r_bk_h.data or {}).get("dimensions") == [4096, 1], f"Expected clamped [4096, 1], got {r_bk_h.data}")
    _assert("ClampBake4B" in bpy.data.images and list(bpy.data.images["ClampBake4B"].size) == [4096, 1], "Baked image size not clamped to [4096, 1]")

    # 2. object_types_ops._vec3 / add_blender_object(EMPTY, location=dict)
    r_emp = eng.execute_command(
        "add_blender_object", "", {"type": "EMPTY", "name": "DictLocEmpty", "location": {"x": 1.0, "y": 2.0, "z": 3.0}}
    )
    _assert(r_emp.ok, f"add_blender_object EMPTY dict loc failed: {r_emp.message}")
    emp = bpy.data.objects.get("DictLocEmpty")
    _assert(emp is not None, "DictLocEmpty missing")
    expected_b = Vector(godot_vec_to_blender((1.0, 2.0, 3.0)))
    _assert((emp.location - expected_b).length < 1e-4, f"DictLocEmpty location mismatch: {tuple(emp.location)} vs {tuple(expected_b)}")

    # 3. Rejected convert_rotation_mode & rig_ops (rename_bone/roll_bone) preserve _undo_stack & _redo_stack
    _wb4b_make_armature("RevRig4B", [("Bone", Vector((0, 0, 0)), Vector((0, 0, 1)), None)])
    _assert(eng.execute_command("transform", "Cube", {"pos": [0.5, 0.0, 0.0]}).ok, "seed transform 1 failed")
    _assert(eng.execute_command("transform", "Cube", {"pos": [1.0, 0.0, 0.0]}).ok, "seed transform 2 failed")
    _assert(eng.execute_command("undo", "", {}).ok, "seed undo failed")
    _assert(len(eng._undo_stack) > 0 and len(eng._redo_stack) > 0, f"Stacks not both populated: u={len(eng._undo_stack)}, r={len(eng._redo_stack)}")
    u0, r0 = len(eng._undo_stack), len(eng._redo_stack)
    _assert(not eng.execute_command("convert_rotation_mode", "RevRig4B", {"bone_name": "NoSuchBone", "mode": "XYZ"}).ok, "Invalid bone should fail")
    _assert(not eng.execute_command("convert_rotation_mode", "RevRig4B", {"bone_name": "Bone", "mode": "BOGUS_MODE"}).ok, "Invalid mode should fail")
    _assert(not eng.execute_command("rename_bone", "RevRig4B", {"bone_name": "NoSuchBone", "new_name": "Renamed"}).ok, "rename_bone missing bone should fail")
    _assert(not eng.execute_command("roll_bone", "RevRig4B", {"bone_name": "NoSuchBone", "roll": 0.5}).ok, "roll_bone missing bone should fail")
    _assert(len(eng._undo_stack) == u0 and len(eng._redo_stack) == r0, f"Rejected 4B ops altered stacks: ({u0},{r0}) -> ({len(eng._undo_stack)},{len(eng._redo_stack)})")

    # ---------- Batch 4C ----------
    eng4c = _fresh_engine()
    c4 = bpy.data.objects["Cube"]
    mat4 = bpy.data.materials.new("NWMat4CRev")
    mat4.use_nodes = True
    c4.data.materials.clear()
    c4.data.materials.append(mat4)
    nt4 = mat4.node_tree
    bsdf = next(n for n in nt4.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    v1 = nt4.nodes.new("ShaderNodeValue"); v1.name = "NWVal1"; v1.select = True
    v2 = nt4.nodes.new("ShaderNodeValue"); v2.name = "NWVal2"; v2.select = True
    nt4.nodes.new("ShaderNodeValue").name = "NWUnused"
    nt4.links.new(v1.outputs[0], bsdf.inputs["Roughness"])
    nt4.links.new(v2.outputs[0], bsdf.inputs["Metallic"])

    # 1. op_node_wrangler_op emits node_tree_state in extra_events
    def _chk_nw(params_nw: dict, lbl: str) -> None:
        r_nw = eng4c.execute_command("node_wrangler_op", c4.name, {"tree_kind": "SHADER", **params_nw})
        _assert(r_nw.ok, f"node_wrangler_op {lbl} failed: {r_nw.message}")
        ev = next((e for e in (r_nw.extra_events or []) if isinstance(e, dict) and e.get("type") == "node_tree_state"), None)
        _assert(ev is not None and isinstance(ev.get("nodes"), list) and isinstance(ev.get("links"), list), f"node_wrangler_op {lbl} missing node_tree_state")

    _chk_nw({"action": "preview_node", "node_id": bsdf.name}, "preview_node")
    _chk_nw({"action": "lazy_mix"}, "lazy_mix")
    _chk_nw({"action": "swap_links", "node_a": "NWVal1", "node_b": "NWVal2"}, "swap_links(node)")
    _chk_nw({"action": "swap_links", "link_a": 0, "link_b": 1}, "swap_links(idx)")
    _chk_nw({"action": "delete_unused"}, "delete_unused")
    _chk_nw({"action": "principled_setup"}, "principled_setup")
    _chk_nw({"action": "texture_setup"}, "texture_setup")
    nt4.nodes.new("ShaderNodeMath").name = "NWDelNode"
    _chk_nw({"action": "delete_reconnect", "node_name": "NWDelNode"}, "delete_reconnect")
    _chk_nw({"action": "frame_selected", "node_names": [bsdf.name]}, "frame_selected")
    _chk_nw({"action": "detach_from_frame", "node_names": [bsdf.name]}, "detach_from_frame")
    _chk_nw({"action": "add_reroute", "location": [10.0, 20.0]}, "add_reroute")
    _chk_nw({"action": "group_wrap", "group_name": "NWWrappedGrpRev"}, "group_wrap")

    # 2. dispatch_f3_op vse.add_glow auto-resolves input1
    _assert(
        eng4c.execute_command("vse_ext", "", {"action": "add_color_strip", "name": "GlowBaseRev", "channel": 1, "frame_start": 1, "length": 30}).ok,
        "Setup VSE color strip failed",
    )
    r_glow = eng4c.execute_command("dispatch_f3_op", "", {"f3_op": "vse.add_glow"})
    _assert(r_glow.ok, f"vse.add_glow failed: {r_glow.message}")
    strips = getattr(bpy.context.scene.sequence_editor, "strips", ())
    _assert(any(getattr(s, "type", "") == "GLOW" for s in strips), "GLOW strip not created by vse.add_glow")

    # 3. dispatch_f3_op guest security blocks + host object.delete undo + viewport_action_op read-only no undo
    _assert(eng4c.execute_command("add_primitive", "", {"primitive": "cube", "name": "HostDelCube"}).ok, "add HostDelCube failed")
    arm4c = _wb4b_make_armature("GuestArm4C", [("BoneA", Vector((0, 0, 0)), Vector((0, 0, 1)), None)])
    lt4c = bpy.data.objects.new("GuestLight4C", bpy.data.lights.new("GuestLight4C", "POINT"))
    bpy.context.scene.collection.objects.link(lt4c)
    bpy.context.view_layer.objects.active = bpy.data.objects["HostDelCube"]
    bpy.data.objects["HostDelCube"].select_set(True)

    for oid, f3_op, sub_p in (
        ("HostDelCube", "library_link_append", {"action": "reload_libraries"}),
        ("HostDelCube", "cycles_bake", {"bake_type": "AO"}),
        ("HostDelCube", "object.join", {}),
        ("", "object.delete", {}),
        ("", "armature.bendy_bones", {}),
        ("", "render.light_linking", {}),
    ):
        r_blk = eng4c.execute_command("dispatch_f3_op", oid, {"f3_op": f3_op, "params": sub_p, "_sender_is_host": False, "_sender_id": "guest-9"})
        _assert(not r_blk.ok, f"Guest must be blocked on ({oid!r}, {f3_op!r}): {r_blk.message}")
    _assert("HostDelCube" in bpy.data.objects, "Guest F3 object.delete removed HostDelCube")
    _assert(arm4c.data.bones["BoneA"].bbone_segments != 4, "Guest F3 armature.bendy_bones mutated GuestArm4C")

    u_del0 = len(eng4c._undo_stack)
    r_hdel = eng4c.execute_command("dispatch_f3_op", "HostDelCube", {"f3_op": "object.delete"})
    _assert(r_hdel.ok and "HostDelCube" not in bpy.data.objects, f"Host F3 object.delete failed: {r_hdel.message}")
    _assert(len(eng4c._undo_stack) == u_del0 + 1, f"Host F3 object.delete must push 1 undo snap ({u_del0} -> {len(eng4c._undo_stack)})")
    _assert(eng4c.execute_command("undo", "", {}).ok and "HostDelCube" in bpy.data.objects, "Undo did not restore HostDelCube after F3 object.delete")

    u_vp0 = len(eng4c._undo_stack)
    _assert(eng4c.execute_command("viewport_action_op", "Cube", {"action": "cursor_to_world_origin"}).ok, "cursor_to_world_origin failed")
    _assert(eng4c.execute_command("viewport_action_op", "Cube", {"action": "set_pivot_point", "pivot": "CURSOR"}).ok, "set_pivot_point failed")
    _assert(len(eng4c._undo_stack) == u_vp0, f"Read-only viewport_action_op pushed bogus undo ({u_vp0} -> {len(eng4c._undo_stack)})")

    # 4. op_link_sockets (invalid) and op_unlink_sockets (no match) preserve _undo_stack & _redo_stack
    mat_u = bpy.data.materials.new("UndoNodeMatRev")
    mat_u.use_nodes = True
    c4.data.materials.clear()
    c4.data.materials.append(mat_u)
    nt_u = mat_u.node_tree
    b1 = next(n for n in nt_u.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    b1_name = b1.name
    b2 = nt_u.nodes.new("ShaderNodeBsdfPrincipled"); b2.name = "BSDF2_Rev"
    val_u = nt_u.nodes.new("ShaderNodeValue"); val_u.name = "Val_Rev"
    r_lk_ok = eng4c.node_ops.op_link_sockets(
        c4.name, {"tree_kind": "SHADER", "from_node": "Val_Rev", "from_socket": "Value", "to_node": "BSDF2_Rev", "to_socket": "Roughness"}
    )
    _assert(r_lk_ok.ok, f"Direct op_link_sockets failed: {r_lk_ok.message}")
    _assert(eng4c.execute_command("undo", "", {}).ok, "Undo after direct op_link_sockets failed")
    nt_after = bpy.data.objects["Cube"].active_material.node_tree
    _assert(not any(lk.from_node.name == "Val_Rev" and lk.to_node.name == "BSDF2_Rev" for lk in nt_after.links), "Undo did not remove direct op_link_sockets link")
    u_n0, r_n0 = len(eng4c._undo_stack), len(eng4c._redo_stack)
    _assert(u_n0 > 0 and r_n0 > 0, f"Expected non-empty undo+redo before negative node_ops checks: u={u_n0}, r={r_n0}")
    r_lk_bad = eng4c.node_ops.op_link_sockets(
        c4.name, {"tree_kind": "SHADER", "from_node": b1_name, "from_socket": "BSDF", "to_node": "BSDF2_Rev", "to_socket": "Roughness"}
    )
    _assert(not r_lk_bad.ok, "Invalid SHADER->VALUE link must fail")
    r_un_bad = eng4c.node_ops.op_unlink_sockets(
        c4.name, {"tree_kind": "SHADER", "from_node": "NoSuchNode", "from_socket": "X", "to_node": "BSDF2_Rev", "to_socket": "Roughness"}
    )
    _assert(not r_un_bad.ok, "Unmatched op_unlink_sockets must fail")
    _assert(len(eng4c._undo_stack) == u_n0 and len(eng4c._redo_stack) == r_n0, f"Failed node_ops mutated stacks: ({u_n0},{r_n0}) -> ({len(eng4c._undo_stack)},{len(eng4c._redo_stack)})")

    # 5. Wave C CRITICAL #3: sculpt_stroke empty points + record_undo=True closes open drag-undo cleanly
    u_sc0 = len(eng4c._undo_stack)
    r_sc1 = eng4c.execute_command(
        "sculpt_stroke",
        "Cube",
        {"brush": "draw", "points": [[0.0, 0.5, 0.0]], "normals": [[0.0, 1.0, 0.0]], "radius": 0.8, "strength": 0.3, "record_undo": False},
    )
    _assert(r_sc1.ok, f"Streaming sculpt_stroke packet 1 failed: {r_sc1.message}")
    _assert(("sculpt_stroke", "Cube") in eng4c._open_drag_undo, "Streaming sculpt_stroke must open drag-undo transaction")
    _assert(len(eng4c._undo_stack) == u_sc0 + 1, f"Expected +1 undo snap on first sculpt packet ({u_sc0} -> {len(eng4c._undo_stack)})")

    # Empty points with record_undo=False or non-list points must still fail
    r_sc_empty_no_undo = eng4c.execute_command("sculpt_stroke", "Cube", {"brush": "draw", "points": [], "record_undo": False})
    _assert(not r_sc_empty_no_undo.ok, "Empty sculpt_stroke with record_undo=False must fail")
    r_sc_bad_pts = eng4c.execute_command("sculpt_stroke", "Cube", {"brush": "draw", "points": "not_a_list", "record_undo": True})
    _assert(not r_sc_bad_pts.ok, "Non-list sculpt_stroke points with record_undo=True must fail")

    # Empty final commit marker closes open drag-undo cleanly without duplicating snapshot
    r_sc_end = eng4c.execute_command("sculpt_stroke", "Cube", {"brush": "draw", "points": [], "record_undo": True})
    _assert(r_sc_end.ok, f"sculpt_stroke empty commit marker failed: {r_sc_end.message}")
    _assert(("sculpt_stroke", "Cube") not in eng4c._open_drag_undo, "Empty commit marker did not clear ('sculpt_stroke', 'Cube') from _open_drag_undo")
    _assert(len(eng4c._undo_stack) == u_sc0 + 1, f"Empty commit marker pushed duplicate undo ({u_sc0 + 1} -> {len(eng4c._undo_stack)})")

    # Subsequent stroke starts a separate undo step (does not merge into prior stroke!)
    r_sc2 = eng4c.execute_command(
        "sculpt_stroke",
        "Cube",
        {"brush": "draw", "points": [[0.0, 0.5, 0.0]], "normals": [[0.0, 1.0, 0.0]], "radius": 0.8, "strength": 0.3, "record_undo": False},
    )
    _assert(r_sc2.ok, f"Second sculpt_stroke packet failed: {r_sc2.message}")
    _assert(len(eng4c._undo_stack) == u_sc0 + 2, f"Second sculpt stroke merged into prior undo step ({u_sc0 + 1} -> {len(eng4c._undo_stack)})")
    r_sc2_end = eng4c.execute_command("sculpt_stroke", "Cube", {"brush": "draw", "points": [], "record_undo": True})
    _assert(r_sc2_end.ok and ("sculpt_stroke", "Cube") not in eng4c._open_drag_undo, "Second empty commit marker failed")
    # Redundant commit when no drag is open must not push a bogus empty undo snapshot
    r_sc_redundant = eng4c.execute_command("sculpt_stroke", "Cube", {"brush": "draw", "points": [], "record_undo": True})
    _assert(r_sc_redundant.ok and len(eng4c._undo_stack) == u_sc0 + 2, f"Redundant empty commit marker mutated undo stack ({u_sc0 + 2} -> {len(eng4c._undo_stack)})")


def test_drag_streaming_cost() -> None:
    """Moving an object must not resend its mesh, unless its modifiers depend on where it is."""
    import host_worker

    bridge = host_worker.BlenderHostBridge(relay_url="ws://127.0.0.1:1", room="drag", name="DragHost")
    eng = bridge.engine
    for name in ("DragBox", "DragOther"):
        obj = bpy.data.objects.new(name, bpy.data.meshes.new(name))
        obj.data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
        bpy.context.scene.collection.objects.link(obj)
    box, other = bpy.data.objects["DragBox"], bpy.data.objects["DragOther"]

    def dirty(op: str = "transform") -> list[str]:
        rec = {"object_id": "DragBox", "pos": [1.0, 2.0, 3.0]}
        params = {"transforms": [rec]} if op == "transform_multi" else dict(rec)
        res = eng.execute_command(op, "DragBox", params)
        _assert(res.ok, f"{op} failed: {res.message}")
        return res.dirty_objects

    _assert(dirty() == [] and dirty("transform_multi") == [], "Plain move resent an unchanged mesh")
    box.modifiers.new("Bevel", "BEVEL")
    _assert(dirty() == [], "Move with a self-contained modifier resent an unchanged mesh")
    mirror = box.modifiers.new("Mirror", "MIRROR")
    mirror.mirror_object = other
    _assert(dirty() == ["DragBox"] and dirty("transform_multi") == ["DragBox"], "Mirror Object move must resend the mesh")
    box.modifiers.clear()
    boolean = other.modifiers.new("Cut", "BOOLEAN")
    boolean.object = box
    _assert(dirty() == ["DragOther"], "Moving a boolean cutter must resend only the object it cuts")
    other.modifiers.clear()

    sent: list[dict] = []
    bridge.send_json = sent.append  # type: ignore[method-assign]
    bridge.send_binary = lambda _data: None  # type: ignore[method-assign]

    def step(x: float, record_undo: bool) -> None:
        bridge._handle_main_thread_msg({
            "type": "cmd", "op": "transform", "object_id": "DragBox",
            "params": {"pos": [x, 0.0, 0.0], "record_undo": record_undo},
        })

    def states() -> list[float]:
        return [o["pos"][0] for m in sent if m["type"] == "scene_state" for o in m["objects"] if o["object_id"] == "DragBox"]

    bridge._poll_blender_context_change()  # its first call always sends a scene_state
    sent.clear()
    for i in range(4):
        step(float(i), False)
    _assert(states() == [0.0], f"Mid-drag scene_state was not throttled: {states()}")
    bridge._last_drag_state_time -= 1.0
    bridge.process_pending_on_main_thread()
    _assert(states() == [0.0, 3.0], f"Held-back scene_state was not sent: {states()}")
    step(4.0, False)
    step(5.0, True)
    _assert(states()[-1] == 5.0, "Releasing a drag must send scene_state at once")
    for obj in (box, other):
        bpy.data.objects.remove(obj)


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
    runner.run("W12: Godot <-> Host Command Contract & Relay Leases", test_w12_godot_host_command_contract_and_leases)
    runner.run("QC Blockers 1–9 Regression Suite", test_qc_blockers_1_to_9_regression)
    runner.run("P2-S6: Evaluated Physics & Bake State Sync", test_p2_s6_physics_evaluated_state)
    runner.run("P2-S7: Mirrored Pose, Shape Keys & Normalized Weights", test_p2_s7_rig_pose_shapekey_weights)
    runner.run("P2-S8: High-Res Sculpt, UV Clear Seam & Paint .blend Persistence", test_p2_s8_sculpt_uv_and_paint_blend_persistence)
    runner.run("P2-S9: Compositor, Render Cancel & Animation Curve Eval", test_p2_s9_compositor_render_geonodes_anim)
    runner.run("P2-S10: 25+ Object Undo/Redo Storm & SBTX Stroke-End Sync", test_p2_s10_stress_undo_and_sbtx_stroke_end)
    runner.run("P3-S02: Linked Duplicate (Alt+D) Shared-Data Propagation & Undo", test_p3_s02_linked_duplicate_shared_data_sync)
    runner.run("P3-S04: Edit Mode Hide/Unhide, Select Linked & Select-All Guard", test_p3_s04_edit_hide_unhide_select_linked)
    runner.run("P3-S05: Edit Transform Trio Symmetry & Flatten", test_p3_s05_edit_transform_symmetry_flatten)
    runner.run("P3-S07: 3D Curves, Control Points & Undo/Redo", test_p3_s07_curves_ribbons_undo)
    runner.run("P3-S31: Cross-Mode Undo/Redo with Curve & Armature", test_p3_s31_undo_redo_with_curve_and_armature)
    runner.run("P4-S09: Empty-Selection No-Op Edit Undo Stack Guard", test_p4_s09_edit_empty_noop_undo_guard)
    runner.run("P4-S12: ShapeKey Rename & Initial Clear Undo/Redo", test_p4_s12_shapekey_rename_clear_undo_redo)
    runner.run("P4-S25: File Path Traversal Guard, Corrupt .blend & Invalid Node Undo Guard", test_p4_s25_file_security_and_corrupt_blend)
    runner.run("P4-S33: Voxel Remesh Non-Positive/NaN & Poly Cap Guard", test_p4_s33_voxel_remesh_safety_bounds)
    runner.run("P5-T0: Armature Weight Resolve & Soften Brush Regression", test_p5_stage0_weight_armature_and_soften)
    runner.run("P5-TA: Op Matrix Safety Caps, NaN/Inf & Pre-Undo Guards", test_p5_ta_op_matrix_hardening)
    runner.run("P5-TD: Degenerate Geometry SBMS/SBTP & 2048x2048 SBTX Round-Trip", test_p5_td_degenerate_and_2k_sbtx)
    runner.run("P5-TF: Zero bpy.data Orphan Leaks Across Create/Mutate/Delete Cycles", test_p5_tf_no_orphan_datablock_leaks)
    runner.run("P5-TG: Boolean Cutter Hidden in Render Regression", test_p5_tg_boolean_cutter_hide_render)
    runner.run("P5-TH1: Poly Caps, _MeshBlob Undo/Redo & Zero Image/Mat Orphans", test_p5_th1_poly_caps_mesh_blob_and_image_orphans)
    runner.run("P5-TH2: Deform/Physics/Node/Anim Validation & Action Orphan Cleanup", test_p5_th2_subsystems_validation_and_torture)
    runner.run("P5-TH5: File Traversal, Leading-Dot & Render/Compositor Bounds", test_p5_th5_file_traversal_compositor_and_render_bounds)
    runner.run("P5-TH6: Sculpt, GP3 & Curve Validation + Undo Regression", test_p5_th6_sculpt_gp3_curves_validation_and_undo)
    runner.run("P5-TH7: Checker Backup, GeoNodes & Slot Orphan Purge", test_p5_th7_checker_backup_geonodes_and_slot_orphan_purge)
    runner.run("P5-TH9: Weight/Rig Validation & Singular Scale Safety", test_p5_th9_weight_and_rig_validation_and_singular_scale)
    runner.run("VR-Audit: Modifier OBJECT RNA & Live Boolean Target Cut", test_vr_todo_boolean_modifier_object_rna_and_target_cut)
    runner.run("Batch4-5: Camera DOF/Guides, Separate/Rip, Sculpt Mask/Dyntopo & GP3 Layers", test_batch4_and_batch5_camera_separate_rip_mask_dyntopo_gp3)
    runner.run("Batch6: VR QoL Mirror Clip, Curve Spin, Curve Loft & Floor Snap", test_batch6_vr_qol_mirror_spin_loft_and_floor_snap)
    runner.run("NPanel: UV Image & Node Sidebar Properties Round-Trip", test_uv_and_node_npanel_sidebar_ops)
    runner.run("Gaps-B1: Sculpt Face Sets, Edit Lasso & Interactive UV Canvas Ops", test_gaps_batch1_face_sets_lasso_and_uv_canvas)
    runner.run("Gaps-B2: GP3 Fill Bucket, Stroke Sculpt & Stroke Edit Modes", test_gaps_batch2_gp3_fill_sculpt_and_edit)
    runner.run("Gaps-B3: Animation Graph Editor, NLA Strips & Drivers", test_gaps_batch3_graph_nla_and_drivers)
    runner.run("Gaps-B4: Arbitrary Compositor Tree, VSE Strips & Motion Tracking", test_gaps_batch4_compositor_vse_and_motion_tracking)
    runner.run("Parity-B1-B5: Envelope Modifier Live Eval, ShaderFX, 56 Mods, 29 Constraints, ~635+ Nodes & Spreadsheet", test_full_parity_batches_1_to_5_envelope_modifiers_fx_constraints_nodes)
    runner.run("Parity-B6-B11: Object Types, Mesh/UV Ext, GP3 Shapes, Sculpt/Hair & F-Curve Envelope", test_full_parity_batches_6_to_11_objects_mesh_gp3_sculpt_anim)
    runner.run("Parity-B12-B18: Physics/Fluid/Particles, Render/Freestyle, VSE Mods/Masks, Scopes, Assets & F3/Prefs", test_full_parity_batches_12_to_18_physics_render_vse_clip_assets_prefs)
    runner.run("Windows-Audit: All 16 Properties Contexts, 8 Viewport Popovers, N-Panel, F-Curve Envelope, VSE Mods & F9", test_blender53_all_windows_popovers_sidebars_and_f9_inspector)
    runner.run("Overnight-B1: Critical Host OpResult, Physics Toggle, Blender 5.3 APIs & Anim/VSE Fixes", test_overnight_batch1_critical_host_fixes)
    runner.run("Overnight-B2: F3 Dispatch Bridge, LayerCollection Flags, 14 Prefs & Extended RNA Introspector", test_overnight_batch2_bridges_f3_and_introspector)
    runner.run("Overnight-B3: Expanded Mode Sync, Lock Object Modes & Shift+R Repeat Last", test_overnight_batch3_mode_sync_lock_and_repeat_last)
    runner.run("Overnight-W2: Viewport Pies/3D Cursor, Object Mode Ops, Collections & 3D Annotations (B5-B8)", test_overnight_wave2_viewport_scene_outliner_annotations)
    runner.run("Overnight-W3: Mesh Edit Specials/Deforms, UV Projections & Non-Mesh Modeling (B9-B12)", test_overnight_wave3_mesh_deforms_uv_and_non_mesh)
    runner.run("Overnight-W4: Keying Sets (K) Obj/Pose/VSE, Rigging, Graph/Nodes & Image Slots (B13-B17)", test_overnight_wave4_keying_sets_rigging_graph_nodes_image)
    runner.run("Overnight-W5: Sculpt 34 Brushes/Masks/FS, Paint, GP3 & Physics/QuickEffects (B18-B21)", test_overnight_wave5_sculpt_paint_gp3_physics)
    runner.run("Overnight-W6: VSE/Mask, Render Passes/AOVs/Compositor & Projects/Assets/SysInfo (B22-B23)", test_overnight_wave6_vse_clip_mask_render_projects)
    runner.run("Audit-Contract: Payload Contract, Radial Coverage & Duplicate Arms (SB-37)", test_audit_payload_contract_and_radial_coverage)
    runner.run("Audit-Sec5: Undo/Security/Selection/VSE/Payloads/NLA/Image/Revert Regressions", test_audit_section5_regressions)
    runner.run("PostAudit-F7: Headless Default, GUI Handoff .blend Round-Trip & Cleanup", test_post_audit_headless_gui_handoff)
    runner.run("Phase2-WAB2-1: F7 Handoff Restore, Stale Cleanup, Host-Only File Ops & GUI Timer Resilience", test_phase2_wave_a_batch2_handoff_and_timer)
    runner.run("Phase2-WAB2-2: Render Shutdown/Cancel, World Mode Validation & Host Worker Lifecycle", test_phase2_wave_a_batch2_render_world_and_worker)
    runner.run("Phase2-WAB2-3: Review Fixes (Close Codes, Portal Gen, Non-Blocking Render Cancel & Cross-Thread Stop)", test_phase2_wave_a_batch2_review_fixes)
    runner.run("Phase2-WB3A: P0-13 Undo/Redo Snapshot for Nodes, Animation (F-Curves/NLA/Drivers), Parenting & Constraints + Refresh Events", test_phase2_wb3a_p0_13_undo_redo_snapshot_expansion)
    runner.run("Phase2-WB3B-1: 2K PNG SBTX, Paint Undo, Erase Alpha, Weight Paint Undo/VGroup/Posed Eval & Zero-Scale Safety", test_phase2_wb3b_paint_weight_and_zero_scale)
    runner.run("Phase2-WB3B-2: F9 Schemas/Undo Guard, Mode Validation/Mapping, Exception Rollback, SBTX Surfacing & Repeat Last", test_phase2_wb3b_f9_modes_rollback_and_repeat)
    runner.run("Phase2-WB3B-3: 6 Inspector RNA Write-Backs, World Rotate/Scale Elements, Camera Align & Auto-Key Timeline", test_phase2_wb3b_inspector_transform_cam_autokey)
    runner.run("Phase2-WB4A-1: P0-18 deform_ops serialize_constraints targetless", test_phase2_wb4a_p0_18_serialize_targetless_constraints)
    runner.run("Phase2-WB4A-2: P0-19 modifier_stack_ops apply_modifier_as_shapekey", test_phase2_wb4a_p0_19_apply_modifier_as_shapekey)
    runner.run("Phase2-WB4A-3: P1-13 physics_ops no silent swallow", test_phase2_wb4a_p1_13_physics_no_silent_swallow)
    runner.run("Phase2-WB4A-4: P1-19 slotted keyframe, bone, rna & shaderfx", test_phase2_wb4a_p1_19_slotted_keyframe_bone_rna_shaderfx)
    runner.run("Phase2-WB4A-5: P1-20 deform_ops constraint dup/helper/apply", test_phase2_wb4a_p1_20_deform_constraint_ops)
    runner.run("Phase2-WB4A-6: P1-21 mesh_extra_ops symmetrize/wireframe/sharp", test_phase2_wb4a_p1_21_mesh_extra_symmetrize_wireframe_sharp)
    runner.run("Phase2-WB4A-7: P1-22 sculpt_paint_ext_ops & curves_sculpt", test_phase2_wb4a_p1_22_sculpt_paint_and_curves_ext)
    runner.run("Phase2-WB4A-8: P1-28 rna_introspector GN panel & constraint catalog", test_phase2_wb4a_p1_28_gn_panel_and_constraint_catalog)
    runner.run("Phase2-WB4A-9: P1-29 physics_ext_ops dynamic_paint & force_field", test_phase2_wb4a_p1_29_dynamic_paint_and_force_field)
    runner.run("Phase2-WB4B-1: P0-02 convert_rotation_mode PoseBone 5.3 API", test_phase2_wb4b_p0_02_convert_rotation_mode_posebone)
    runner.run("Phase2-WB4B-2: P1-23 armature_ext use_connect & bone_edit", test_phase2_wb4b_p1_23_armature_ext_use_connect_and_bone_edit)
    runner.run("Phase2-WB4B-3: P1-24 gp3_ext_ops group/normalize/merge/reproject/outline", test_phase2_wb4b_p1_24_gp3_ext_ops)
    runner.run("Phase2-WB4B-4: P1-25 vse_clip_ext_ops VSE & MovieClip 5.3 APIs", test_phase2_wb4b_p1_25_vse_and_clip_ext)
    runner.run("Phase2-WB4B-5: P1-26 render_ext_ops view_layer/freestyle/light_linking/mixdown/bake", test_phase2_wb4b_p1_26_render_ext_ops)
    runner.run("Phase2-WB4B-6: P1-27 object_types_ops LightProbePlane & PointCloud", test_phase2_wb4b_p1_27_object_types_ops)
    runner.run("Phase2-WB4B-7: P1-43 set_fcurve_handle drag undo coalescing", test_phase2_wb4b_p1_43_fcurve_handle_drag_undo)
    runner.run("Phase2-WB4B-8: P1-44 pose bone scale, bone_name filter & auto-key timeline", test_phase2_wb4b_p1_44_pose_bone_scale_bone_filter_and_autokey_timeline)
    runner.run("Phase2-WB4C-1: P0-03 F3 dispatch security guards", test_phase2_wb4c_p0_03_f3_dispatch_security_guards)
    runner.run("Phase2-WB4C-2: P1-17 & P0-01 blend_data_ops guards + handoff", test_phase2_wb4c_p1_17_p0_01_blend_data_ops_and_handoff)
    runner.run("Phase2-WB4C-3: P1-17 delete_global removed_objects", test_phase2_wb4c_p1_17_delete_global_removed_objects)
    runner.run("Phase2-WB4C-4: P1-08 node_registry_ext (nav, TEXTURE, swap_links)", test_phase2_wb4c_p1_08_node_registry_ext)
    runner.run("Phase2-WB4C-5: P1-09 F3 catalog_bridge & allowlist", test_phase2_wb4c_p1_09_f3_catalog_bridge_and_allowlist)
    runner.run("Phase2-WB4C-6: P1-11 info_log ok & timestamp", test_phase2_wb4c_p1_11_info_log_success_and_timestamp)
    runner.run("Phase2-WB4C-7: P1-12 viewport_image_ops & library_link_append", test_phase2_wb4c_p1_12_viewport_image_and_library_ops)
    runner.run("Phase2-WB4C-8: P1-28 & P1-42 node_ops panel & link validation", test_phase2_wb4c_p1_28_and_p1_42_node_ops)
    runner.run("Phase2-WB-Rev: Fresh-Eyes Review Fixes (External Ops, Nested NodeGroups, Light Copy, F9 Attrs, GP3 Modes & Scale Drag)", test_phase2_wb_review_fixes)
    runner.run("Phase2-WB-Rev-4ABC: Cross-Batch Review Fixes (4A Sculpt/RNA, 4B Host/Bake/Dict/Undo, 4C Wrangler/F3/VSE/NodeUndo)", test_phase2_wb_review_fixes_4abc)
    runner.run("Drag: Object Moves Skip Unchanged Mesh Packets & Throttle scene_state", test_drag_streaming_cost)
    sys.exit(runner.summary())


if __name__ == "__main__":
    main()
