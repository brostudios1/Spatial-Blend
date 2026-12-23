#!/usr/bin/env python3
"""
SpatialBlend v2 — Blender-Workflow Armature Rigging, Bone Editing & Pose Mode (Blender 5.3).

Features:
  - Full Armature serialization (world transform, mode, active/selected bones, connected state, head/tail, roll, pose)
  - Blender-parity Armature Edit Mode operations:
      * Add Bone (Shift+A), Extrude Bone (E), Subdivide Bone, Move Head/Tail/Body Joint (G)
      * Delete Bone (X), Duplicate Bone (Shift+D), Parent/Unparent Bone (Ctrl+P / Alt+P)
      * Symmetrize (.L <-> .R), X-Mirror toggle, Rename Bone, Roll Bone (Ctrl+R)
  - Pose Mode 6-DoF bone posing (rotation & translation), Reset Pose, & Slotted Action keyframing
  - Drop-to-Snap Prop-to-Bone Parenting (Ctrl+P -> Bone, Keep Transform) & Mesh Auto-Weight Skinning
"""

from __future__ import annotations

from contextlib import contextmanager
import math
from typing import Any, Iterator

try:
    import bpy
    from mathutils import Quaternion, Vector

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    Quaternion = Vector = None  # type: ignore[assignment]
    HAS_BPY = False


def _finite_vec(raw: Any, n: int) -> list[float] | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != n:
        return None
    out: list[float] = []
    for item in raw:
        try:
            v = float(item)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(v):
            return None
        out.append(v)
    return out


def _mirror_bone_name(name: str) -> str:
    """Return Blender symmetric counterpart name (.L <-> .R, _L <-> _R), or '' if non-sided."""
    for a, b in ((".L", ".R"), (".R", ".L"), (".l", ".r"), (".r", ".l"), ("_L", "_R"), ("_R", "_L")):
        if name.endswith(a):
            return name[: -len(a)] + b
    return ""


class RigOpsHandler:
    """Handles Armature creation, Edit-Armature bone modeling, Pose Mode, and Skinning."""

    MAX_ARMATURE_BONES = 256

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        # arm_name -> {"active": str, "selected": list[str], "part": "body"|"head"|"tail", "x_mirror": bool}
        self._bone_sel: dict[str, dict[str, Any]] = {}

    def _get_sel_state(self, arm_obj: Any) -> dict[str, Any]:
        st = self._bone_sel.setdefault(
            arm_obj.name,
            {"active": "", "selected": [], "part": "body", "x_mirror": False, "cleared": False},
        )
        valid_names = {b.name for b in arm_obj.data.bones}
        st["selected"] = [bn for bn in st["selected"] if bn in valid_names]
        if bool(st.get("cleared", False)):
            st["active"] = ""
            st["selected"] = []
            return st
        if st["active"] not in valid_names:
            st["active"] = st["selected"][0] if st["selected"] else (arm_obj.data.bones[0].name if len(arm_obj.data.bones) > 0 else "")
        if st["active"] and not st["selected"]:
            st["selected"] = [st["active"]]
        return st

    @contextmanager
    def _edit_armature(self, arm_obj: Any) -> Iterator[Any]:
        """Safely enter EDIT mode on arm_obj, commit cleanly, and restore its previous mode (e.g. POSE/OBJECT)."""
        vl = self.engine._view_layer()
        prev_active = vl.objects.active
        prev_arm_mode = str(getattr(arm_obj, "mode", "OBJECT")).upper()
        try:
            if prev_active is not None and getattr(prev_active, "mode", "OBJECT") != "OBJECT":
                with self.engine._ctx_override(active_obj=prev_active, selected_objs=[prev_active]):
                    bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
        vl.objects.active = arm_obj
        arm_obj.select_set(True)
        with self.engine._ctx_override(active_obj=arm_obj, selected_objs=[arm_obj]):
            bpy.ops.object.mode_set(mode="EDIT")
        try:
            yield arm_obj.data.edit_bones
        finally:
            try:
                with self.engine._ctx_override(active_obj=arm_obj, selected_objs=[arm_obj]):
                    bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass
            try:
                vl.objects.active = arm_obj
                arm_obj.select_set(True)
                if prev_arm_mode == "POSE":
                    with self.engine._ctx_override(active_obj=arm_obj, selected_objs=[arm_obj]):
                        bpy.ops.object.mode_set(mode="POSE")
                vl.update()
            except Exception:
                pass

    def serialize_armatures(self) -> list[dict[str, Any]]:
        from mesh_ops import blender_quat_to_godot, blender_scale_to_godot, blender_vec_to_godot

        scene = self.engine._scene()
        armatures_out: list[dict[str, Any]] = []
        for obj in scene.objects:
            if obj.type != "ARMATURE" or obj.hide_viewport:
                continue
            mw = obj.matrix_world
            sel_st = self._get_sel_state(obj)
            sel_set = set(sel_st["selected"])
            active_bn = str(sel_st["active"])

            in_edit = obj.name in self.engine._edit_mode_objects
            in_pose = (not in_edit) and (self.engine._explicit_mode_override == "POSE")
            arm_mode = "EDIT" if in_edit else ("POSE" if in_pose else "OBJECT")

            bones_out: list[dict[str, Any]] = []
            for pbone in obj.pose.bones:
                dbone = obj.data.bones.get(pbone.name)
                if in_edit and dbone is not None:
                    h_local = dbone.head_local
                    t_local = dbone.tail_local
                    head_w = mw @ h_local
                    tail_w = mw @ t_local
                else:
                    h_local = pbone.head
                    t_local = pbone.tail
                    head_w = mw @ pbone.head
                    tail_w = mw @ pbone.tail
                q = self.engine._read_rotation_quaternion(pbone)
                pl = pbone.location
                bones_out.append({
                    "name": pbone.name,
                    "parent": pbone.parent.name if pbone.parent else "",
                    "connected": bool(dbone.use_connect) if dbone is not None else False,
                    "head": blender_vec_to_godot((head_w.x, head_w.y, head_w.z)),
                    "tail": blender_vec_to_godot((tail_w.x, tail_w.y, tail_w.z)),
                    "head_local": blender_vec_to_godot((h_local.x, h_local.y, h_local.z)),
                    "tail_local": blender_vec_to_godot((t_local.x, t_local.y, t_local.z)),
                    "roll": float(getattr(dbone, "roll", 0.0)) if dbone is not None else 0.0,
                    "pose_rot": blender_quat_to_godot((q.w, q.x, q.y, q.z)),
                    "pose_loc": blender_vec_to_godot((pl.x, pl.y, pl.z)),
                    "selected": pbone.name in sel_set,
                    "active": pbone.name == active_bn,
                })

            oq = obj.rotation_quaternion
            armatures_out.append({
                "id": obj.name,
                "name": obj.name,
                "pos": blender_vec_to_godot((obj.location.x, obj.location.y, obj.location.z)),
                "rot": blender_quat_to_godot((oq.w, oq.x, oq.y, oq.z)),
                "scale": blender_scale_to_godot((obj.scale.x, obj.scale.y, obj.scale.z)),
                "mode": arm_mode,
                "active_bone": active_bn,
                "selected_bones": list(sel_st["selected"]),
                "selected_part": str(sel_st["part"]),
                "x_mirror": bool(sel_st["x_mirror"]),
                "bones": bones_out,
                "constraints": self.engine.deform_ops.serialize_constraints(obj),
            })
        return armatures_out

    def _find_skinned_children(self, arm_obj: Any) -> list[str]:
        scene = self.engine._scene()
        dirty: list[str] = []
        for o in scene.objects:
            if o.type != "MESH":
                continue
            if o.parent == arm_obj or any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers):
                dirty.append(o.name)
        return dirty

    def _resolve_armature(self, armature_id: str) -> Any | None:
        scene_objs = self.engine._scene().objects
        if armature_id:
            obj = bpy.data.objects.get(armature_id)
            if obj is None or obj.name not in scene_objs:
                return None
            if obj.type == "ARMATURE":
                return obj
            if obj.type == "MESH":
                if obj.parent is not None and obj.parent.type == "ARMATURE":
                    return obj.parent
                for m in obj.modifiers:
                    if m.type == "ARMATURE" and getattr(m, "object", None) is not None and m.object.type == "ARMATURE":
                        return m.object
            return None
        vl = self.engine._view_layer()
        if vl.objects.active is not None and vl.objects.active.type == "ARMATURE":
            return vl.objects.active
        for o in scene_objs:
            if o.type == "ARMATURE":
                return o
        return None

    # ------------------------------------------------------------------
    # Blender Edit-Armature Bone Creation & Editing Ops
    # ------------------------------------------------------------------

    def op_select_bone(self, armature_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "select_bone", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        in_pose_now = (self.engine._explicit_mode_override == "POSE") or (getattr(arm, "mode", "") == "POSE")
        if bool(params.get("clear", False)):
            st["active"] = ""
            st["selected"] = []
            st["part"] = "body"
            st["cleared"] = True
            if in_pose_now:
                try:
                    for pb in arm.pose.bones:
                        if hasattr(pb, "select"):
                            pb.select = False
                    arm.data.bones.active = None
                except Exception:
                    pass
            else:
                try:
                    with self._edit_armature(arm) as ebs:
                        for eb in ebs:
                            eb.select = False
                            eb.select_head = False
                            eb.select_tail = False
                except Exception:
                    pass
            self.engine.revision += 1
            return OpResult(True, "select_bone", arm.name, f"Cleared bone selection on '{arm.name}'", self.engine.revision, [], [])

        bone_name = str(params.get("bone_name", ""))
        part = str(params.get("part", "body")).lower().strip()
        if part not in ("body", "head", "tail"):
            part = "body"
        additive = bool(params.get("additive", False))

        if bone_name and bone_name in arm.data.bones:
            st["cleared"] = False
            if additive:
                if bone_name not in st["selected"]:
                    st["selected"].append(bone_name)
            else:
                st["selected"] = [bone_name]
            st["active"] = bone_name
            st["part"] = part
            try:
                arm.data.bones.active = arm.data.bones[bone_name]
            except Exception:
                pass
        elif part in ("body", "head", "tail"):
            st["part"] = part

        self.engine.revision += 1
        return OpResult(
            True,
            "select_bone",
            arm.name,
            f"Selected bone '{st['active']}' ({st['part']}) on '{arm.name}'",
            self.engine.revision,
            [],
            [],
        )

    def op_select_all_bones(self, armature_id: str, select_flag: bool) -> Any:
        """Blender A / Alt+A in Armature Edit Mode: select all or deselect all bones."""
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "select_all", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])
        st = self._get_sel_state(arm)
        in_pose_now = (self.engine._explicit_mode_override == "POSE") or (getattr(arm, "mode", "") == "POSE")
        if select_flag:
            all_names = [b.name for b in arm.data.bones]
            st["selected"] = all_names
            st["active"] = all_names[0] if all_names else ""
            st["cleared"] = False
            if in_pose_now:
                try:
                    for pb in arm.pose.bones:
                        if hasattr(pb, "select"):
                            pb.select = True
                except Exception:
                    pass
            else:
                try:
                    with self._edit_armature(arm) as ebs:
                        for eb in ebs:
                            eb.select = True
                            eb.select_head = True
                            eb.select_tail = True
                except Exception:
                    pass
        else:
            st["selected"] = []
            st["active"] = ""
            st["part"] = "body"
            st["cleared"] = True
            if in_pose_now:
                try:
                    for pb in arm.pose.bones:
                        if hasattr(pb, "select"):
                            pb.select = False
                    arm.data.bones.active = None
                except Exception:
                    pass
            else:
                try:
                    with self._edit_armature(arm) as ebs:
                        for eb in ebs:
                            eb.select = False
                            eb.select_head = False
                            eb.select_tail = False
                except Exception:
                    pass
        self.engine.revision += 1
        return OpResult(
            True,
            "select_all",
            arm.name,
            f"{'Selected all bones' if select_flag else 'Cleared bone selection'} on '{arm.name}'",
            self.engine.revision,
            [],
            [],
        )

    def op_select_bones_in_sphere(self, armature_id: str, params: dict[str, Any]) -> Any:
        """Orb Brush support for Armature bones: select or deselect bone joints inside sphere_radius."""
        from mesh_ops import OpResult, godot_vec_to_blender

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "select_elements", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        sc = params.get("sphere_center")
        if not (isinstance(sc, list) and len(sc) == 3):
            return self.op_select_bone(arm.name, params)
        sc_clean = _finite_vec(sc, 3)
        if sc_clean is None:
            return OpResult(False, "select_elements", armature_id, "Sphere center must be finite", self.engine.revision, [], [])
        try:
            rad_raw = float(params.get("sphere_radius", 0.15))
        except (TypeError, ValueError):
            return OpResult(False, "select_elements", armature_id, "Invalid sphere radius", self.engine.revision, [], [])
        if not math.isfinite(rad_raw):
            return OpResult(False, "select_elements", armature_id, "Sphere radius must be finite", self.engine.revision, [], [])

        sc_world = Vector(godot_vec_to_blender(sc_clean))
        rad = max(0.02, min(10.0, rad_raw))
        action = str(params.get("action", "add")).lower()
        mw = arm.matrix_world
        st = self._get_sel_state(arm)

        hits: list[tuple[float, str, str]] = []
        for db in arm.data.bones:
            hw = mw @ db.head_local
            tw = mw @ db.tail_local
            mid = (hw + tw) * 0.5
            dh = (hw - sc_world).length
            dt = (tw - sc_world).length
            dm = (mid - sc_world).length
            best_d = min(dh, dt, dm)
            if best_d <= rad:
                part = "head" if dh <= dt and dh <= dm else ("tail" if dt <= dm else "body")
                hits.append((best_d, db.name, part))
        hits.sort(key=lambda x: x[0])

        if action == "remove":
            rem_set = {bn for _, bn, _ in hits}
            st["selected"] = [bn for bn in st["selected"] if bn not in rem_set]
            if st["active"] in rem_set:
                st["active"] = st["selected"][0] if st["selected"] else ""
            st["cleared"] = len(st["selected"]) == 0
        elif hits:
            st["cleared"] = False
            if action == "replace":
                st["selected"] = [bn for _, bn, _ in hits]
            else:
                for _, bn, _ in hits:
                    if bn not in st["selected"]:
                        st["selected"].append(bn)
            st["active"] = hits[0][1]
            st["part"] = hits[0][2]

        self.engine.revision += 1
        return OpResult(
            True,
            "select_elements",
            arm.name,
            f"{'Deselected' if action == 'remove' else 'Selected'} {len(hits)} bone joint(s) on '{arm.name}'",
            self.engine.revision,
            [],
            [],
        )

    def op_add_bone(self, armature_id: str, params: dict[str, Any]) -> Any:
        """Blender Shift+A in Armature Edit Mode: add a new standalone bone inside arm_obj."""
        from mesh_ops import OpResult, godot_vec_to_blender

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "add_bone", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])
        if len(arm.data.bones) >= self.MAX_ARMATURE_BONES:
            return OpResult(False, "add_bone", arm.name, f"Armature bone limit ({self.MAX_ARMATURE_BONES}) reached", self.engine.revision, [], [])
        try:
            length_raw = float(params.get("length", 0.45))
        except (TypeError, ValueError):
            return OpResult(False, "add_bone", arm.name, "Invalid bone length", self.engine.revision, [], [])
        if not math.isfinite(length_raw):
            return OpResult(False, "add_bone", arm.name, "Bone length must be finite", self.engine.revision, [], [])
        length = max(0.05, min(3.0, length_raw))

        head_clean = None
        tail_clean = None
        if "head" in params:
            head_clean = _finite_vec(params["head"], 3)
            if head_clean is None:
                return OpResult(False, "add_bone", arm.name, "Bone head coordinates must be finite", self.engine.revision, [], [])
            if "tail" in params:
                tail_clean = _finite_vec(params["tail"], 3)
                if tail_clean is None:
                    return OpResult(False, "add_bone", arm.name, "Bone tail coordinates must be finite", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        self.engine._push_undo()
        req_name = str(params.get("name", "Bone"))

        with self._edit_armature(arm) as edit_bones:
            head_b = Vector((0.0, 0.0, 0.0))
            tail_b = Vector((0.0, 0.0, length))
            if head_clean is not None:
                inv_arm = arm.matrix_world.inverted_safe()
                hw = Vector(godot_vec_to_blender(head_clean))
                head_b = inv_arm @ hw
                if tail_clean is not None:
                    tw = Vector(godot_vec_to_blender(tail_clean))
                    tail_b = inv_arm @ tw
                else:
                    tail_b = head_b + Vector((0.0, 0.0, length))
            elif st["active"] and st["active"] in edit_bones:
                ref = edit_bones[st["active"]]
                head_b = ref.head + Vector((0.30, 0.0, 0.0))
                tail_b = head_b + Vector((0.0, 0.0, length))

            eb = edit_bones.new(req_name)
            eb.head = head_b
            eb.tail = tail_b
            new_name = eb.name

        st["active"] = new_name
        st["selected"] = [new_name]
        st["part"] = "tail"
        st["cleared"] = False
        self.engine.revision += 1
        return OpResult(
            True,
            "add_bone",
            arm.name,
            f"Added bone '{new_name}' to '{arm.name}'",
            self.engine.revision,
            self._find_skinned_children(arm),
            [],
        )

    def op_extrude_bone(self, armature_id: str, params: dict[str, Any]) -> Any:
        """Blender E in Armature Edit Mode: extrude a connected child bone from the active bone."""
        from mesh_ops import OpResult, godot_vec_to_blender

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "extrude_bone", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])
        if len(arm.data.bones) >= self.MAX_ARMATURE_BONES:
            return OpResult(False, "extrude_bone", arm.name, f"Armature bone limit ({self.MAX_ARMATURE_BONES}) reached", self.engine.revision, [], [])
        if len(arm.data.bones) == 0:
            return OpResult(False, "extrude_bone", arm.name, "Armature has no bones to extrude", self.engine.revision, [], [])
        try:
            length_raw = float(params.get("length", 0.35))
        except (TypeError, ValueError):
            return OpResult(False, "extrude_bone", arm.name, "Invalid bone length", self.engine.revision, [], [])
        if not math.isfinite(length_raw):
            return OpResult(False, "extrude_bone", arm.name, "Bone length must be finite", self.engine.revision, [], [])
        length = max(0.05, min(3.0, length_raw))

        delta_g = params.get("delta_pos", None)
        delta_clean = None
        if delta_g is not None:
            delta_clean = _finite_vec(delta_g, 3)
            if delta_clean is None:
                return OpResult(False, "extrude_bone", arm.name, "Bone extrude delta must be finite", self.engine.revision, [], [])

        if len(arm.data.bones) == 0:
            return OpResult(False, "extrude_bone", arm.name, "Armature has no bones to extrude", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        self.engine._push_undo()
        src_name = str(params.get("bone_name", "") or st["active"])
        part = str(params.get("part", "") or st["part"]).lower()

        new_name = ""
        with self._edit_armature(arm) as edit_bones:
            if not src_name or src_name not in edit_bones:
                if len(edit_bones) == 0:
                    return OpResult(False, "extrude_bone", arm.name, "Armature has no bones to extrude", self.engine.revision, [], [])
                src_name = edit_bones[0].name
            src = edit_bones[src_name]
            start_pt = src.head.copy() if part == "head" else src.tail.copy()

            if delta_clean is not None:
                d_world = Vector(godot_vec_to_blender(delta_clean))
                d_local = arm.matrix_world.inverted_safe().to_3x3() @ d_world
                if d_local.length < 0.02:
                    d_local = Vector((0.0, 0.0, length))
            else:
                src_dir = (src.tail - src.head)
                d_local = src_dir.normalized() * length if src_dir.length > 0.001 else Vector((0.0, 0.0, length))

            eb = edit_bones.new(f"{src.name}.001")
            eb.head = start_pt
            eb.tail = start_pt + d_local
            eb.parent = src
            eb.use_connect = (part != "head")
            new_name = eb.name

            # X-Mirror extrude if enabled and source is a .L/.R bone
            if bool(st.get("x_mirror", False)):
                m_src_name = _mirror_bone_name(src_name)
                if m_src_name and m_src_name in edit_bones:
                    msrc = edit_bones[m_src_name]
                    m_start = msrc.head.copy() if part == "head" else msrc.tail.copy()
                    m_delta = Vector((-d_local.x, d_local.y, d_local.z))
                    meb = edit_bones.new(_mirror_bone_name(new_name) or f"{m_src_name}.001")
                    meb.head = m_start
                    meb.tail = m_start + m_delta
                    meb.parent = msrc
                    meb.use_connect = (part != "head")

        st["active"] = new_name
        st["selected"] = [new_name]
        st["part"] = "tail"
        st["cleared"] = False
        self.engine.revision += 1
        return OpResult(
            True,
            "extrude_bone",
            arm.name,
            f"Extruded bone '{new_name}' from '{src_name}'",
            self.engine.revision,
            self._find_skinned_children(arm),
            [],
        )

    def op_subdivide_bone(self, armature_id: str, params: dict[str, Any]) -> Any:
        """Blender Subdivide in Armature Edit Mode: split selected bone(s) into connected segments."""
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "subdivide_bone", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        try:
            cuts = max(1, min(8, int(params.get("cuts", 1))))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "subdivide_bone", arm.name, "Invalid bone cuts parameter", self.engine.revision, [], [])
        req_bone = str(params.get("bone_name", ""))
        targets = [req_bone] if req_bone else (list(st["selected"]) if st["selected"] else ([st["active"]] if st["active"] else []))
        if not targets:
            return OpResult(False, "subdivide_bone", arm.name, "Select a bone to subdivide", self.engine.revision, [], [])
        if len(arm.data.bones) + len(targets) * cuts > self.MAX_ARMATURE_BONES:
            return OpResult(False, "subdivide_bone", arm.name, f"Armature bone limit ({self.MAX_ARMATURE_BONES}) reached", self.engine.revision, [], [])
        self.engine._push_undo()

        created_names: list[str] = []
        with self._edit_armature(arm) as edit_bones:
            for tname in targets:
                if tname not in edit_bones:
                    continue
                orig = edit_bones[tname]
                h0 = orig.head.copy()
                t0 = orig.tail.copy()
                roll0 = orig.roll
                orig_child_info = [(b.name, bool(b.use_connect)) for b in edit_bones if b.parent == orig]
                seg_count = cuts + 1

                # Shorten original bone to first segment
                orig.tail = h0.lerp(t0, 1.0 / seg_count)
                prev_name = orig.name
                created_names.append(prev_name)

                for i in range(1, seg_count):
                    nb = edit_bones.new(f"{tname}.{i:03d}")
                    nb.head = h0.lerp(t0, float(i) / seg_count)
                    nb.tail = h0.lerp(t0, float(i + 1) / seg_count)
                    nb.roll = roll0
                    nb.parent = edit_bones[prev_name]
                    nb.use_connect = True
                    prev_name = nb.name
                    created_names.append(prev_name)

                # Re-attach original bone's children to the final segment (by name to avoid invalidated EditBone refs)
                final_seg = edit_bones[prev_name]
                for cname, was_conn in orig_child_info:
                    if cname in edit_bones:
                        ch = edit_bones[cname]
                        ch.parent = final_seg
                        ch.use_connect = was_conn

        if created_names:
            st["active"] = created_names[-1]
            st["selected"] = created_names
            st["part"] = "body"
            st["cleared"] = False

        self.engine.revision += 1
        return OpResult(
            True,
            "subdivide_bone",
            arm.name,
            f"Subdivided bone(s) into {len(created_names)} segment(s)",
            self.engine.revision,
            self._find_skinned_children(arm),
            [],
        )

    def op_move_bone_joint(self, armature_id: str, params: dict[str, Any]) -> Any:
        """Blender G in Armature Edit Mode: move Head, Tail, or whole Bone Body (keeping connected chains intact)."""
        from mesh_ops import OpResult, godot_vec_to_blender

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "move_bone_joint", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        delta_g = params.get("delta_pos", [0.0, 0.0, 0.0])
        if not (isinstance(delta_g, list) and len(delta_g) == 3):
            return OpResult(False, "move_bone_joint", arm.name, "Missing delta_pos", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        bone_name = str(params.get("bone_name", "") or st["active"])
        part = str(params.get("part", "") or st["part"]).lower()
        if part not in ("body", "head", "tail"):
            part = "body"

        d_world = Vector(godot_vec_to_blender(delta_g))
        inv3 = arm.matrix_world.inverted().to_3x3()
        d_local = inv3 @ d_world

        targets = [bone_name] if bone_name else list(st["selected"])
        targets = [tn for tn in targets if tn in arm.data.bones]
        if not targets:
            return OpResult(False, "move_bone_joint", arm.name, "No active bone selected", self.engine.revision, [], [])
        self.engine._record_drag_undo("move_bone_joint", arm.name, bool(params.get("record_undo", True)))

        def _apply_joint_delta(ebones: Any, bn: str, dl: Any) -> None:
            if bn not in ebones:
                return
            eb = ebones[bn]
            if part == "head":
                eb.head += dl
                if eb.use_connect and eb.parent is not None:
                    eb.parent.tail = eb.head.copy()
            elif part == "tail":
                eb.tail += dl
                for ch in ebones:
                    if ch.parent == eb and ch.use_connect:
                        ch.head = eb.tail.copy()
            else:
                if eb.use_connect and eb.parent is not None:
                    eb.parent.tail += dl
                eb.head += dl
                eb.tail += dl
                for ch in ebones:
                    if ch.parent == eb and ch.use_connect:
                        ch.head = eb.tail.copy()

        with self._edit_armature(arm) as edit_bones:
            for tn in targets:
                _apply_joint_delta(edit_bones, tn, d_local)
                if bool(st.get("x_mirror", False)):
                    mn = _mirror_bone_name(tn)
                    if mn and mn not in targets:
                        _apply_joint_delta(edit_bones, mn, Vector((-d_local.x, d_local.y, d_local.z)))

        self.engine.revision += 1
        return OpResult(
            True,
            "move_bone_joint",
            arm.name,
            f"Moved {part} of '{targets[0]}'",
            self.engine.revision,
            self._find_skinned_children(arm),
            [],
        )

    def op_delete_bone(self, armature_id: str, params: dict[str, Any]) -> Any:
        """Blender X in Armature Edit Mode: delete selected bone(s) cleanly."""
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "delete_bone", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        req_bone = str(params.get("bone_name", ""))
        targets = [req_bone] if req_bone else (list(st["selected"]) if st["selected"] else ([st["active"]] if st["active"] else []))
        if not targets:
            return OpResult(False, "delete_bone", arm.name, "No bone selected to delete", self.engine.revision, [], [])
        self.engine._push_undo()

        deleted = 0
        with self._edit_armature(arm) as edit_bones:
            for tn in targets:
                if tn not in edit_bones:
                    continue
                eb = edit_bones[tn]
                parent_b = eb.parent
                for ch in list(edit_bones):
                    if ch.parent == eb:
                        ch.use_connect = False
                        ch.parent = parent_b
                edit_bones.remove(eb)
                deleted += 1

        st["selected"] = []
        st["active"] = arm.data.bones[0].name if len(arm.data.bones) > 0 else ""
        if st["active"]:
            st["selected"] = [st["active"]]

        self.engine.revision += 1
        return OpResult(
            True,
            "delete_bone",
            arm.name,
            f"Deleted {deleted} bone(s) from '{arm.name}'",
            self.engine.revision,
            self._find_skinned_children(arm),
            [],
        )

    def op_duplicate_bone(self, armature_id: str, params: dict[str, Any]) -> Any:
        """Blender Shift+D in Armature Edit Mode: duplicate selected bone(s)."""
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "duplicate_bone", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        req_bone = str(params.get("bone_name", ""))
        targets = [req_bone] if req_bone else (list(st["selected"]) if st["selected"] else ([st["active"]] if st["active"] else []))
        if not targets:
            return OpResult(False, "duplicate_bone", arm.name, "No bone selected to duplicate", self.engine.revision, [], [])
        self.engine._push_undo()

        new_names: list[str] = []
        with self._edit_armature(arm) as edit_bones:
            for tn in targets:
                if tn not in edit_bones:
                    continue
                src = edit_bones[tn]
                nb = edit_bones.new(f"{src.name}_dup")
                nb.head = src.head + Vector((0.22, 0.0, 0.0))
                nb.tail = src.tail + Vector((0.22, 0.0, 0.0))
                nb.roll = src.roll
                nb.parent = src.parent
                nb.use_connect = False
                new_names.append(nb.name)

        if new_names:
            st["active"] = new_names[-1]
            st["selected"] = new_names
            st["cleared"] = False
        self.engine.revision += 1
        return OpResult(
            True,
            "duplicate_bone",
            arm.name,
            f"Duplicated {len(new_names)} bone(s) on '{arm.name}'",
            self.engine.revision,
            self._find_skinned_children(arm),
            [],
        )

    def op_parent_bone_edit(self, armature_id: str, params: dict[str, Any]) -> Any:
        """Blender Ctrl+P in Armature Edit Mode: parent child_bone to parent_bone (Connected or Keep Offset)."""
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "parent_bone_edit", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        child_name = str(params.get("child_bone") or params.get("child") or "")
        parent_name = str(params.get("parent_bone") or params.get("parent") or "")
        connected = bool(params.get("connected", False))

        # Blender multi-select convention: all selected bones except active become children of active bone!
        if not parent_name and st["active"]:
            parent_name = st["active"]
        children = [child_name] if child_name else [bn for bn in st["selected"] if bn != parent_name]
        if not parent_name or not children:
            return OpResult(False, "parent_bone_edit", arm.name, "Select child bone(s) + active parent bone to parent", self.engine.revision, [], [])
        if parent_name not in arm.data.bones:
            return OpResult(False, "parent_bone_edit", arm.name, f"Parent bone '{parent_name}' not found", self.engine.revision, [], [])
        children = [cn for cn in children if cn in arm.data.bones and cn != parent_name]
        if not children:
            return OpResult(False, "parent_bone_edit", arm.name, "No valid child bone(s) found to parent", self.engine.revision, [], [])
        self.engine._push_undo()

        with self._edit_armature(arm) as edit_bones:
            if parent_name not in edit_bones:
                return OpResult(False, "parent_bone_edit", arm.name, f"Parent bone '{parent_name}' not found", self.engine.revision, [], [])
            pbone = edit_bones[parent_name]
            for cn in children:
                if cn in edit_bones and cn != parent_name:
                    cb = edit_bones[cn]
                    cb.parent = pbone
                    if connected:
                        offset = pbone.tail - cb.head
                        cb.head = pbone.tail.copy()
                        cb.tail += offset
                        cb.use_connect = True
                    else:
                        cb.use_connect = False

        self.engine.revision += 1
        return OpResult(
            True,
            "parent_bone_edit",
            arm.name,
            f"Parented {len(children)} bone(s) -> '{parent_name}'" + (" (Connected)" if connected else " (Keep Offset)"),
            self.engine.revision,
            [],
            [],
        )

    def op_clear_bone_parent(self, armature_id: str, params: dict[str, Any]) -> Any:
        """Blender Alt+P in Armature Edit Mode: clear parent on selected bone(s)."""
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "clear_bone_parent", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        req_bone = str(params.get("bone_name", ""))
        targets = [req_bone] if req_bone else (list(st["selected"]) if st["selected"] else ([st["active"]] if st["active"] else []))
        targets = [tn for tn in targets if tn in arm.data.bones]
        if not targets:
            return OpResult(False, "clear_bone_parent", arm.name, "No valid bone selected to clear parent", self.engine.revision, [], [])
        self.engine._push_undo()
        with self._edit_armature(arm) as edit_bones:
            for tn in targets:
                if tn in edit_bones:
                    edit_bones[tn].use_connect = False
                    edit_bones[tn].parent = None

        self.engine.revision += 1
        return OpResult(True, "clear_bone_parent", arm.name, f"Cleared parent on {len(targets)} bone(s)", self.engine.revision, [], [])

    def op_symmetrize_armature(self, armature_id: str, _params: dict[str, Any]) -> Any:
        """Blender Armature -> Symmetrize: mirror .L <-> .R bones across local X=0."""
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "symmetrize_armature", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        created = 0
        self.engine._push_undo()
        with self._edit_armature(arm) as edit_bones:
            snapshot_names = [b.name for b in edit_bones]
            created_pairs: list[tuple[str, str, bool]] = []
            for sname in snapshot_names:
                if sname not in edit_bones:
                    continue
                mname = _mirror_bone_name(sname)
                if not mname or mname in edit_bones:
                    continue
                src = edit_bones[sname]
                h = src.head.copy()
                t = src.tail.copy()
                r = float(src.roll)
                p_name = src.parent.name if src.parent is not None else ""
                was_conn = bool(src.use_connect)
                nb = edit_bones.new(mname)
                nb.head = Vector((-h.x, h.y, h.z))
                nb.tail = Vector((-t.x, t.y, t.z))
                nb.roll = -r
                created_pairs.append((nb.name, p_name, was_conn))
                created += 1
            for nb_name, p_name, was_conn in created_pairs:
                if p_name and nb_name in edit_bones:
                    nb = edit_bones[nb_name]
                    mp = _mirror_bone_name(p_name)
                    if mp and mp in edit_bones:
                        nb.parent = edit_bones[mp]
                        nb.use_connect = was_conn
                    elif p_name in edit_bones:
                        nb.parent = edit_bones[p_name]
                        nb.use_connect = False

        self.engine.revision += 1
        return OpResult(
            True,
            "symmetrize_armature",
            arm.name,
            f"Symmetrized '{arm.name}' (+{created} mirrored bone(s))",
            self.engine.revision,
            self._find_skinned_children(arm),
            [],
        )

    def op_rename_bone(self, armature_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "rename_bone", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        old_name = str(params.get("bone_name", "") or st["active"])
        new_name = str(params.get("new_name", "")).strip()
        if not old_name or not new_name:
            return OpResult(False, "rename_bone", arm.name, "Missing bone_name or new_name", self.engine.revision, [], [])
        if old_name not in arm.data.bones:
            return OpResult(False, "rename_bone", arm.name, f"Bone '{old_name}' not found", self.engine.revision, [], [])

        actual_new = ""
        self.engine._push_undo()
        with self._edit_armature(arm) as edit_bones:
            if old_name not in edit_bones:
                return OpResult(False, "rename_bone", arm.name, f"Bone '{old_name}' not found", self.engine.revision, [], [])
            edit_bones[old_name].name = new_name
            actual_new = edit_bones[new_name].name if new_name in edit_bones else new_name

        if st["active"] == old_name:
            st["active"] = actual_new
        st["selected"] = [actual_new if bn == old_name else bn for bn in st["selected"]]
        self.engine.revision += 1
        return OpResult(True, "rename_bone", arm.name, f"Renamed bone '{old_name}' -> '{actual_new}'", self.engine.revision, [], [])

    def op_roll_bone(self, armature_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "roll_bone", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        bone_name = str(params.get("bone_name", "") or st["active"])
        if not bone_name or bone_name not in arm.data.bones:
            return OpResult(False, "roll_bone", arm.name, f"Bone '{bone_name}' not found", self.engine.revision, [], [])
        try:
            delta_roll = float(params.get("delta_roll", 0.0))
            abs_roll = float(params["roll"]) if params.get("roll", None) is not None else None
        except (TypeError, ValueError):
            return OpResult(False, "roll_bone", arm.name, "Invalid roll angle", self.engine.revision, [], [])
        self.engine._push_undo()
        with self._edit_armature(arm) as edit_bones:
            if bone_name not in edit_bones:
                return OpResult(False, "roll_bone", arm.name, f"Bone '{bone_name}' not found", self.engine.revision, [], [])
            if abs_roll is not None:
                edit_bones[bone_name].roll = abs_roll
            else:
                edit_bones[bone_name].roll += delta_roll

        self.engine.revision += 1
        return OpResult(True, "roll_bone", arm.name, f"Updated roll on '{bone_name}'", self.engine.revision, [], [])

    def op_set_armature_x_mirror(self, armature_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "set_armature_x_mirror", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])
        st = self._get_sel_state(arm)
        enabled = bool(params.get("enabled", not st["x_mirror"]))
        st["x_mirror"] = enabled
        try:
            arm.data.use_mirror_x = enabled
        except Exception:
            pass
        self.engine.revision += 1
        return OpResult(True, "set_armature_x_mirror", arm.name, f"Armature X-Mirror: {'ON' if enabled else 'OFF'}", self.engine.revision, [], [])

    # ------------------------------------------------------------------
    # Pose Mode & Prop-to-Bone Parenting
    # ------------------------------------------------------------------

    def op_set_pose_bone_transform(self, armature_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult, godot_quat_to_blender, godot_scale_to_blender, godot_vec_to_blender

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "set_pose_bone_transform", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        st = self._get_sel_state(arm)
        bone_name = str(params.get("bone_name", "") or st["active"])
        pbone = arm.pose.bones.get(bone_name)
        if pbone is None:
            return OpResult(False, "set_pose_bone_transform", armature_id, f"Bone '{bone_name}' not found on '{arm.name}'", self.engine.revision, [], [])

        for vec_key, expected_n in (("delta_rot", 4), ("rot", 4), ("rotation_euler", 3), ("delta_pos", 3), ("pos", 3), ("location", 3), ("delta_scale", 3), ("scale", 3)):
            if vec_key in params and _finite_vec(params[vec_key], expected_n) is None:
                return OpResult(False, "set_pose_bone_transform", arm.name, f"Parameter '{vec_key}' must be {expected_n} finite floats", self.engine.revision, [], [])

        rec_undo = bool(params.get("record_undo", False))
        self.engine._record_drag_undo("pose_bone", f"{arm.name}:{bone_name}", rec_undo)

        # Keep Pose Mode explicitly active when posing bones!
        self.engine._edit_mode_objects.discard(arm.name)
        self.engine._explicit_mode_override = "POSE"
        st["active"] = bone_name
        if bone_name not in st["selected"]:
            st["selected"] = [bone_name]
        st["cleared"] = False

        space = str(params.get("space", "local")).lower().strip()
        cur_pbone_q = self.engine._read_rotation_quaternion(pbone)

        # Compute bone world-to-local rotation matrix for world-space VR gizmo/grip deltas
        bone_world_rot3 = (arm.matrix_world @ pbone.bone.matrix_local).to_3x3().normalized()
        bone_world_q = bone_world_rot3.to_quaternion().normalized()
        if pbone.parent is not None:
            parent_pose_q = (arm.matrix_world @ pbone.parent.matrix).to_3x3().normalized().to_quaternion().normalized()
            rest_rel_q = (pbone.parent.bone.matrix_local.to_3x3().normalized().inverted() @ pbone.bone.matrix_local.to_3x3().normalized()).to_quaternion().normalized()
            bone_frame_q = (parent_pose_q @ rest_rel_q).normalized()
        else:
            bone_frame_q = bone_world_q

        if "delta_rot" in params and isinstance(params["delta_rot"], list) and len(params["delta_rot"]) == 4:
            dq_b = Quaternion(godot_quat_to_blender(params["delta_rot"])).normalized()
            if space == "world":
                dq_local = (bone_frame_q.inverted() @ dq_b @ bone_frame_q).normalized()
                new_q = (dq_local @ cur_pbone_q).normalized()
            else:
                new_q = (dq_b @ cur_pbone_q).normalized()
            self.engine._write_rotation_quaternion_preserving_mode(pbone, new_q)
        elif "rot" in params and isinstance(params["rot"], list) and len(params["rot"]) == 4:
            self.engine._write_rotation_quaternion_preserving_mode(pbone, Quaternion(godot_quat_to_blender(params["rot"])).normalized())
        elif "rotation_euler" in params and isinstance(params["rotation_euler"], list) and len(params["rotation_euler"]) == 3:
            from mathutils import Euler
            re = params["rotation_euler"]
            self.engine._write_rotation_quaternion_preserving_mode(
                pbone, Euler((float(re[0]), float(re[1]), float(re[2])), "XYZ").to_quaternion().normalized()
            )

        if "delta_pos" in params and isinstance(params["delta_pos"], list) and len(params["delta_pos"]) == 3:
            dp_b = Vector(godot_vec_to_blender(params["delta_pos"]))
            if dp_b.length_squared > 1e-10:
                if space == "world":
                    arm_scl = arm.matrix_world.to_scale()
                    avg_arm_scl = max(0.01, (abs(arm_scl.x) + abs(arm_scl.y) + abs(arm_scl.z)) / 3.0)
                    dp_local = (bone_frame_q.inverted() @ dp_b) / avg_arm_scl
                    pbone.location += dp_local
                else:
                    pbone.location += dp_b
        elif "pos" in params and isinstance(params["pos"], list) and len(params["pos"]) == 3:
            pbone.location = Vector(godot_vec_to_blender(params["pos"]))
        elif "location" in params and isinstance(params["location"], list) and len(params["location"]) == 3:
            loc = params["location"]
            pbone.location = Vector((float(loc[0]), float(loc[1]), float(loc[2])))

        if "delta_scale" in params and isinstance(params["delta_scale"], list) and len(params["delta_scale"]) == 3:
            ds_b = godot_scale_to_blender(params["delta_scale"])
            scale_space = str(params.get("scale_space", space)).lower().strip()
            is_nonuniform = (abs(ds_b[0] - ds_b[1]) > 1e-4) or (abs(ds_b[1] - ds_b[2]) > 1e-4)
            if scale_space == "world" and is_nonuniform:
                r_b = (bone_frame_q @ self.engine._read_rotation_quaternion(pbone)).to_matrix()
                ds_local = (
                    r_b[0][0] * r_b[0][0] * ds_b[0] + r_b[1][0] * r_b[1][0] * ds_b[1] + r_b[2][0] * r_b[2][0] * ds_b[2],
                    r_b[0][1] * r_b[0][1] * ds_b[0] + r_b[1][1] * r_b[1][1] * ds_b[1] + r_b[2][1] * r_b[2][1] * ds_b[2],
                    r_b[0][2] * r_b[0][2] * ds_b[0] + r_b[1][2] * r_b[1][2] * ds_b[1] + r_b[2][2] * r_b[2][2] * ds_b[2],
                )
            else:
                ds_local = ds_b
            pbone.scale = Vector((
                max(0.05, min(10.0, pbone.scale.x * ds_local[0])),
                max(0.05, min(10.0, pbone.scale.y * ds_local[1])),
                max(0.05, min(10.0, pbone.scale.z * ds_local[2])),
            ))
        elif "scale" in params and isinstance(params["scale"], list) and len(params["scale"]) == 3:
            sc_b = godot_scale_to_blender(params["scale"])
            pbone.scale = Vector((max(0.05, sc_b[0]), max(0.05, sc_b[1]), max(0.05, sc_b[2])))

        extra_events: list[dict[str, Any]] = []
        if bool(params.get("insert_keyframe", False)) or (self.engine.anim_ops.auto_key and rec_undo):
            fr = int(params.get("frame", self.engine._scene().frame_current))
            self.engine.anim_ops.insert_bone_pose_keys(arm, bone_name, fr)
            extra_events.append(self.engine.anim_ops.build_timeline_state())

        # Force Blender depsgraph re-evaluation so serialize_object_mesh() and SBTP stream exact deformed vertices!
        self.engine._view_layer().update()
        try:
            bpy.context.evaluated_depsgraph_get().update()
        except Exception:
            pass
        dirty = self._find_skinned_children(arm)
        self.engine.revision += 1
        return OpResult(
            True,
            "set_pose_bone_transform",
            arm.name,
            f"Posed bone '{bone_name}' on '{arm.name}'",
            self.engine.revision,
            dirty,
            [],
            extra_events=extra_events,
            topology_objects=dirty,
        )

    def op_pose_bone(self, armature_id: str, params: dict[str, Any]) -> Any:
        res = self.op_set_pose_bone_transform(armature_id, params)
        res.op = "pose_bone"
        return res

    def op_reset_pose(self, armature_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        arm = self._resolve_armature(armature_id)
        if arm is None:
            return OpResult(False, "reset_pose", armature_id, f"Armature '{armature_id}' not found", self.engine.revision, [], [])

        self.engine._push_undo()
        bone_name = str(params.get("bone_name", ""))
        targets = [arm.pose.bones[bone_name]] if bone_name and bone_name in arm.pose.bones else list(arm.pose.bones)
        for pb in targets:
            pb.location = (0.0, 0.0, 0.0)
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)

        self.engine._view_layer().update()
        try:
            bpy.context.evaluated_depsgraph_get().update()
        except Exception:
            pass
        dirty = self._find_skinned_children(arm)
        self.engine.revision += 1
        return OpResult(
            True,
            "reset_pose",
            arm.name,
            f"Reset pose on '{arm.name}'" + (f" ({bone_name})" if bone_name else " (all bones)"),
            self.engine.revision,
            dirty,
            [],
            topology_objects=dirty,
        )

    def op_parent_to_bone(self, object_id: str, params: dict[str, Any]) -> Any:
        """Drop-to-Snap Prop-to-Bone Parenting (Ctrl+P -> Bone, Keep Transform)."""
        from mesh_ops import OpResult

        prop = bpy.data.objects.get(object_id)
        if prop is None:
            return OpResult(False, "parent_to_bone", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])

        arm_id = str(params.get("armature_id", ""))
        bone_name = str(params.get("bone_name", ""))
        arm = self._resolve_armature(arm_id)
        if arm is None:
            return OpResult(False, "parent_to_bone", object_id, "No Armature found in scene", self.engine.revision, [], [])

        pbone = arm.pose.bones.get(bone_name)
        if pbone is None:
            return OpResult(False, "parent_to_bone", object_id, f"Bone '{bone_name}' not found on '{arm.name}'", self.engine.revision, [], [])

        self.engine._push_undo()
        mw_before = prop.matrix_world.copy()
        prop.parent = arm
        prop.parent_type = "BONE"
        prop.parent_bone = bone_name

        # Compute Blender's exact Bone-Parent matrix_parent_inverse so world transform is preserved!
        self.engine._view_layer().update()
        bone_tail_mat = (arm.matrix_world @ pbone.matrix).copy()
        bone_tail_mat.translation = arm.matrix_world @ pbone.tail
        prop.matrix_parent_inverse = bone_tail_mat.inverted_safe()
        prop.matrix_world = mw_before
        self.engine._view_layer().update()

        self.engine.revision += 1
        return OpResult(
            True,
            "parent_to_bone",
            prop.name,
            f"Snapped & Bone-Parented '{prop.name}' -> {arm.name}:{bone_name}",
            self.engine.revision,
            [prop.name] if prop.type in ("MESH", "CURVE") else [],
            [],
        )
