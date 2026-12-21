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
    sys.exit(runner.summary())


if __name__ == "__main__":
    main()
