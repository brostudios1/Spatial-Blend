#!/usr/bin/env python3
"""
SpatialBlend v2 — Phase 5 Shape Keys (Blendshapes) & Object/Bone Constraints (Blender 5.3).

Features:
  - Complete Shape Key pipeline: `shapekey_add` (`from_mix`), `shapekey_remove`, `shapekey_rename`,
    `shapekey_set_active`, `shapekey_set_value`, `shapekey_keyframe` (Blender 5.3 Slotted Action compatible!)
  - Object & Armature PoseBone Constraints: ALL 29 Blender 5.3 constraint types
  - Physical Drag-to-Slot target binding (`constraint_set_target`) binding BOTH Object `target` AND Bone `subtarget`
  - Enhanced constraint operations: duplicate, apply, copy to selected, helper ops
  - Shape Key enhancements: set properties, transfer between meshes
"""

from __future__ import annotations

import math
from typing import Any

try:
    import bpy
    from mathutils import Matrix

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    Matrix = None  # type: ignore[assignment]
    HAS_BPY = False


SUPPORTED_CONSTRAINTS = frozenset({
    # Motion Tracking
    "CAMERA_SOLVER",
    "FOLLOW_TRACK",
    "OBJECT_SOLVER",
    # Transform
    "COPY_LOCATION",
    "COPY_ROTATION",
    "COPY_SCALE",
    "COPY_TRANSFORMS",
    "LIMIT_DISTANCE",
    "LIMIT_LOCATION",
    "LIMIT_ROTATION",
    "LIMIT_SCALE",
    "MAINTAIN_VOLUME",
    "TRANSFORM_CACHE",
    "TRANSFORM",
    # Tracking
    "CLAMP_TO",
    "DAMPED_TRACK",
    "IK",
    "LOCKED_TRACK",
    "SPLINE_IK",
    "STRETCH_TO",
    "TRACK_TO",
    # Relationship
    "ACTION",
    "ARMATURE",
    "CHILD_OF",
    "FLOOR",
    "FOLLOW_PATH",
    "GEOMETRY_ATTRIBUTE",
    "PIVOT",
    "SHRINKWRAP",
})


class DeformOpsHandler:
    """Manages Shape Keys (Blendshapes) and Object/PoseBone Constraints in Blender 5.3."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine

    # ------------------------------------------------------------------
    # Section 5.3A: Shape Keys Pipeline
    # ------------------------------------------------------------------

    def op_shapekey_add(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "shapekey_add", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        from_mix = bool(params.get("from_mix", False))
        name = str(params.get("name", "")).strip()

        self.engine._push_undo()
        if obj.data.shape_keys is None:
            obj.shape_key_add(name="Basis", from_mix=False)
        if not name:
            name = f"Key_{len(obj.data.shape_keys.key_blocks)}"
        kb = obj.shape_key_add(name=name, from_mix=from_mix)
        kb.value = float(params.get("value", 0.0))
        obj.active_shape_key_index = len(obj.data.shape_keys.key_blocks) - 1

        self.engine.revision += 1
        return OpResult(
            True,
            "shapekey_add",
            obj.name,
            f"Added shape key '{kb.name}' (from_mix={from_mix})",
            self.engine.revision,
            [obj.name],
            [],
        )

    def op_shapekey_remove(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
            return OpResult(False, "shapekey_remove", object_id, "No shape keys on object", self.engine.revision, [], [])
        kname = str(params.get("name", ""))
        kb = obj.data.shape_keys.key_blocks.get(kname)
        if kb is None:
            return OpResult(False, "shapekey_remove", object_id, f"Shape key '{kname}' not found", self.engine.revision, [], [])
        self.engine._push_undo()
        obj.shape_key_remove(kb)
        self.engine.revision += 1
        return OpResult(True, "shapekey_remove", obj.name, f"Removed shape key '{kname}'", self.engine.revision, [obj.name], [])

    def op_shapekey_rename(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
            return OpResult(False, "shapekey_rename", object_id, "No shape keys on object", self.engine.revision, [], [])
        old_name = str(params.get("name", ""))
        new_name = str(params.get("new_name", "")).strip()
        kb = obj.data.shape_keys.key_blocks.get(old_name)
        if kb is None or not new_name:
            return OpResult(False, "shapekey_rename", object_id, "Invalid shape key rename parameters", self.engine.revision, [], [])
        self.engine._push_undo()
        kb.name = new_name
        self.engine.revision += 1
        return OpResult(True, "shapekey_rename", obj.name, f"Renamed shape key '{old_name}' -> '{kb.name}'", self.engine.revision, [obj.name], [])

    def op_shapekey_set_active(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
            return OpResult(False, "shapekey_set_active", object_id, "No shape keys on object", self.engine.revision, [], [])
        kname = str(params.get("name", ""))
        blocks = obj.data.shape_keys.key_blocks
        idx = blocks.find(kname)
        if idx < 0:
            return OpResult(False, "shapekey_set_active", object_id, f"Shape key '{kname}' not found", self.engine.revision, [], [])
        obj.active_shape_key_index = idx
        self.engine.revision += 1
        return OpResult(True, "shapekey_set_active", obj.name, f"Active shape key -> '{kname}'", self.engine.revision, [obj.name], [])

    def op_shapekey_set_value(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
            return OpResult(False, "shapekey_set_value", object_id, "No shape keys on object", self.engine.revision, [], [])
        kname = str(params.get("name", ""))
        kb = obj.data.shape_keys.key_blocks.get(kname)
        if kb is None:
            return OpResult(False, "shapekey_set_value", object_id, f"Shape key '{kname}' not found", self.engine.revision, [], [])
        try:
            raw_val = float(params.get("value", 0.0))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "shapekey_set_value", obj.name, "Invalid shape key value", self.engine.revision, [], [])
        if not math.isfinite(raw_val):
            return OpResult(False, "shapekey_set_value", obj.name, "Shape key value must be finite", self.engine.revision, [], [])
        self.engine._record_drag_undo("shapekey", f"{obj.name}:{kb.name}", bool(params.get("record_undo", True)))
        kb.value = max(0.0, min(1.0, raw_val))
        if self.engine.anim_ops.auto_key:
            kb.keyframe_insert(data_path="value", frame=int(self.engine._scene().frame_current))
        obj.data.update()
        try:
            self.engine._view_layer().update()
            bpy.context.evaluated_depsgraph_get().update()
        except Exception:
            pass
        self.engine.revision += 1
        return OpResult(True, "shapekey_set_value", obj.name, f"Shape key '{kb.name}' = {kb.value:.2f}", self.engine.revision, [obj.name], [])

    def op_shapekey_keyframe(self, object_id: str, params: dict[str, Any]) -> Any:
        """Insert a Blender 5.3 Slotted-Action compatible keyframe on a Shape Key's value."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
            return OpResult(False, "shapekey_keyframe", object_id, "No shape keys on object", self.engine.revision, [], [])
        kname = str(params.get("name", ""))
        kb = obj.data.shape_keys.key_blocks.get(kname)
        if kb is None:
            return OpResult(False, "shapekey_keyframe", object_id, f"Shape key '{kname}' not found", self.engine.revision, [], [])
        raw_val: float | None = None
        if "value" in params:
            try:
                raw_val = float(params["value"])
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "shapekey_keyframe", obj.name, "Invalid shape key value", self.engine.revision, [], [])
            if not math.isfinite(raw_val):
                return OpResult(False, "shapekey_keyframe", obj.name, "Shape key value must be finite", self.engine.revision, [], [])
        try:
            frame = int(params.get("frame", self.engine._scene().frame_current))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "shapekey_keyframe", obj.name, "Invalid frame number", self.engine.revision, [], [])
        dirty = []
        if raw_val is not None:
            self.engine._record_drag_undo("shapekey", f"{obj.name}:{kb.name}", True)
            kb.value = max(0.0, min(1.0, raw_val))
            obj.data.update()
            try:
                self.engine._view_layer().update()
                bpy.context.evaluated_depsgraph_get().update()
            except Exception:
                pass
            dirty = [obj.name]
        frame = int(params.get("frame", self.engine._scene().frame_current))
        kb.keyframe_insert(data_path="value", frame=frame)
        self.engine.revision += 1
        return OpResult(
            True,
            "shapekey_keyframe",
            obj.name,
            f"Keyframed '{kb.name}' = {kb.value:.2f} @ frame {frame}",
            self.engine.revision,
            dirty,
            [],
            extra_events=[self.engine.anim_ops.build_timeline_state()],
        )

    # ------------------------------------------------------------------
    # Section 5.3B: Object & Armature PoseBone Constraints
    # ------------------------------------------------------------------

    def _resolve_constraint_owner(self, object_id: str, params: dict[str, Any]) -> tuple[Any, Any, str]:
        """Return (obj, constraints_collection, owner_label)."""
        obj = bpy.data.objects.get(object_id)
        if obj is None:
            return None, None, ""
        owner_type = str(params.get("owner_type", "OBJECT")).upper()
        bone_name = str(params.get("bone_name", "")).strip()
        if owner_type == "BONE" and obj.type == "ARMATURE" and bone_name:
            pb = obj.pose.bones.get(bone_name)
            if pb is not None:
                return obj, pb.constraints, f"{obj.name}:{bone_name}"
        return obj, obj.constraints, obj.name

    def op_constraint_add(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        if obj is None or ccoll is None:
            return OpResult(False, "constraint_add", object_id, f"Target '{object_id}' not found", self.engine.revision, [], [])
        ctype = str(params.get("ctype", "TRACK_TO")).upper()
        if ctype not in SUPPORTED_CONSTRAINTS:
            return OpResult(False, "constraint_add", object_id, f"Unsupported constraint type '{ctype}'", self.engine.revision, [], [])
        if ctype == "IK" and ccoll == obj.constraints:
            return OpResult(False, "constraint_add", object_id, "IK constraint requires a valid PoseBone owner", self.engine.revision, [], [])

        con = ccoll.new(type=ctype)
        if params.get("name"):
            con.name = str(params["name"])
        if ctype == "IK" and hasattr(con, "chain_count"):
            con.chain_count = max(1, min(12, int(params.get("chain_count", 2))))
        if params.get("target_obj"):
            con.target = bpy.data.objects.get(str(params["target_obj"]))
        if params.get("subtarget_bone") and hasattr(con, "subtarget"):
            con.subtarget = str(params["subtarget_bone"])

        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_add", obj.name, f"Added {ctype} constraint '{con.name}' on {label}", self.engine.revision, dirty, [])

    def op_constraint_update(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        con = ccoll.get(cname) if ccoll is not None else None
        if obj is None or con is None:
            return OpResult(False, "constraint_update", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])

        updates = params.get("params") if isinstance(params.get("params"), dict) else params
        for k, v in updates.items():
            if k in ("name", "owner_type", "bone_name", "params"):
                continue
            if not hasattr(con, k):
                continue
            try:
                if k in ("target", "pole_target"):
                    setattr(con, k, bpy.data.objects.get(str(v)) if v else None)
                elif isinstance(getattr(con, k), bool):
                    setattr(con, k, bool(v))
                elif isinstance(getattr(con, k), int):
                    try:
                        iv = float(v)
                    except (TypeError, ValueError, OverflowError):
                        return OpResult(False, "constraint_update", obj.name, f"Invalid int value for '{k}'", self.engine.revision, [], [])
                    if not math.isfinite(iv):
                        return OpResult(False, "constraint_update", obj.name, f"Non-finite value for '{k}'", self.engine.revision, [], [])
                    setattr(con, k, int(round(iv)))
                elif isinstance(getattr(con, k), float):
                    try:
                        fv = float(v)
                    except (TypeError, ValueError, OverflowError):
                        return OpResult(False, "constraint_update", obj.name, f"Invalid float value for '{k}'", self.engine.revision, [], [])
                    if not math.isfinite(fv):
                        return OpResult(False, "constraint_update", obj.name, f"Non-finite value for '{k}'", self.engine.revision, [], [])
                    setattr(con, k, fv)
                else:
                    setattr(con, k, str(v))
            except Exception as exc:
                return OpResult(False, "constraint_update", obj.name, f"Constraint property '{k}' rejected value: {exc}", self.engine.revision, [], [])

        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_update", obj.name, f"Updated constraint '{con.name}' on {label}", self.engine.revision, dirty, [])

    def op_constraint_remove(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        con = ccoll.get(cname) if ccoll is not None else None
        if obj is None or con is None:
            return OpResult(False, "constraint_remove", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])
        self.engine._push_undo()
        ccoll.remove(con)
        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_remove", obj.name, f"Removed constraint '{cname}' from {label}", self.engine.revision, dirty, [])

    def op_constraint_reorder(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        direction = str(params.get("direction", "up")).lower()
        con = ccoll.get(cname) if ccoll is not None else None
        if obj is None or con is None:
            return OpResult(False, "constraint_reorder", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])
        idx = list(ccoll).index(con)
        if direction == "up" and idx > 0:
            ccoll.move(idx, idx - 1)
        elif direction == "down" and idx < len(ccoll) - 1:
            ccoll.move(idx, idx + 1)
        elif direction == "first" and idx > 0:
            ccoll.move(idx, 0)
        elif direction == "last" and idx < len(ccoll) - 1:
            ccoll.move(idx, len(ccoll) - 1)
        else:
            return OpResult(False, "constraint_reorder", obj.name, f"Invalid reorder direction '{direction}'", self.engine.revision, [], [])
        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_reorder", obj.name, f"Moved constraint '{con.name}' {direction} on {label}", self.engine.revision, dirty, [])

    def op_constraint_set_target(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        con = ccoll.get(cname) if ccoll is not None else None
        if obj is None or con is None:
            return OpResult(False, "constraint_set_target", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])
        self.engine._push_undo()
        target_obj = bpy.data.objects.get(str(params.get("target", "")))
        subtarget = str(params.get("subtarget", ""))
        pole_target_obj = bpy.data.objects.get(str(params.get("pole_target", "")))
        pole_subtarget = str(params.get("pole_subtarget", ""))
        if hasattr(con, "target"):
            con.target = target_obj
        if hasattr(con, "subtarget") and subtarget:
            con.subtarget = subtarget
        if hasattr(con, "pole_target"):
            con.pole_target = pole_target_obj
        if hasattr(con, "pole_subtarget") and pole_subtarget:
            con.pole_subtarget = pole_subtarget
        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_set_target", obj.name, f"Set target on constraint '{con.name}'", self.engine.revision, dirty, [])

    def op_constraint_duplicate(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        con = ccoll.get(cname) if ccoll is not None else None
        if obj is None or con is None:
            return OpResult(False, "constraint_duplicate", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])
        self.engine._push_undo()
        new_con = ccoll.copy(con)
        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_duplicate", obj.name, f"Duplicated constraint '{con.name}' as '{new_con.name}' on {label}", self.engine.revision, dirty, [])

    def op_constraint_apply(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        con = ccoll.get(cname) if ccoll is not None else None
        if obj is None or con is None:
            return OpResult(False, "constraint_apply", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])
        self.engine._push_undo()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        if ccoll == obj.constraints:
            eval_obj = obj.evaluated_get(depsgraph)
            obj.matrix_world = eval_obj.matrix_world
        else:
            bone_name = str(params.get("bone_name", ""))
            if obj.type == "ARMATURE" and bone_name:
                pb = obj.pose.bones.get(bone_name)
                if pb:
                    eval_pb = pb.id_data.evaluated_get(depsgraph).pose.bones[bone_name]
                    pb.matrix = eval_pb.matrix
        applied_name = con.name
        ccoll.remove(con)
        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_apply", obj.name, f"Applied constraint '{applied_name}' on {label}", self.engine.revision, dirty, [])

    def op_constraint_copy_to_selected(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        con = ccoll.get(cname) if ccoll is not None else None
        if obj is None or con is None:
            return OpResult(False, "constraint_copy_to_selected", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])
        self.engine._push_undo()
        selected = [ob for ob in bpy.context.selected_objects if ob != obj]
        dirty = []
        for target_obj in selected:
            if ccoll == obj.constraints:
                target_ccoll = target_obj.constraints
            else:
                bone_name = str(params.get("bone_name", ""))
                if target_obj.type == "ARMATURE" and bone_name:
                    target_pb = target_obj.pose.bones.get(bone_name)
                    if target_pb:
                        target_ccoll = target_pb.constraints
                    else:
                        continue
                else:
                    continue
            target_ccoll.copy(con)
            dirty.append(target_obj.name)
        self.engine._view_layer().update()
        self.engine.revision += 1
        return OpResult(True, "constraint_copy_to_selected", obj.name, f"Copied constraint '{con.name}' to {len(dirty)} selected", self.engine.revision, dirty, [])

    def op_constraint_helper_op(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        op_type = str(params.get("op_type") or params.get("action") or "")
        con = ccoll.get(cname) if ccoll is not None else None
        if obj is None or con is None:
            return OpResult(False, "constraint_helper_op", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])
        self.engine._push_undo()
        if con.type == "CHILD_OF":
            if op_type == "set_inverse":
                con.set_inverse_pending = True
            elif op_type == "clear_inverse":
                con.inverse_matrix = Matrix.Identity(4)
                con.set_inverse_pending = False
        elif con.type == "OBJECT_SOLVER":
            if op_type == "set_inverse" and hasattr(con, "set_inverse_pending"):
                con.set_inverse_pending = True
            elif op_type == "clear_inverse" and hasattr(con, "clear_inverse_pending"):
                con.clear_inverse_pending = True
        elif con.type == "STRETCH_TO" and op_type == "reset_length":
            if hasattr(con, "rest_length"):
                con.rest_length = 0.0
        elif con.type == "FOLLOW_PATH" and op_type == "animate_path":
            if hasattr(con, "offset_factor"):
                con.keyframe_insert(data_path="offset_factor", frame=bpy.context.scene.frame_current)
        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_helper_op", obj.name, f"Helper op '{op_type}' on constraint '{con.name}'", self.engine.revision, dirty, [])

    def op_shapekey_set_props(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data.shape_keys is None:
            return OpResult(False, "shapekey_set_props", object_id, "No shape keys on object", self.engine.revision, [], [])
        kname = str(params.get("name", ""))
        kb = obj.data.shape_keys.key_blocks.get(kname)
        if kb is None:
            return OpResult(False, "shapekey_set_props", object_id, f"Shape key '{kname}' not found", self.engine.revision, [], [])
        new_value: float | None = None
        if "value" in params:
            try:
                new_value = float(params["value"])
            except (TypeError, ValueError, OverflowError):
                new_value = math.nan
            if not math.isfinite(new_value):
                return OpResult(False, "shapekey_set_props", obj.name, "Invalid shape key value", self.engine.revision, [], [])
        self.engine._push_undo()
        sk_block = obj.data.shape_keys
        if "use_relative" in params:
            sk_block.use_relative = bool(params["use_relative"])
        if "eval_time" in params:
            try:
                sk_block.eval_time = float(params["eval_time"])
            except (TypeError, ValueError):
                pass
        if "vertex_group" in params:
            kb.vertex_group = str(params["vertex_group"])
        if "mute" in params:
            kb.mute = bool(params["mute"])
        if "slider_min" in params:
            try:
                kb.slider_min = float(params["slider_min"])
            except (TypeError, ValueError):
                pass
        if "slider_max" in params:
            try:
                kb.slider_max = float(params["slider_max"])
            except (TypeError, ValueError):
                pass
        if new_value is not None:
            kb.value = max(kb.slider_min, min(kb.slider_max, new_value))
        if bool(params.get("reset_timing", False)):
            for i_kb, block in enumerate(sk_block.key_blocks):
                block.frame = float(i_kb * 10)
        move = str(params.get("move", "")).lower()
        if move in ("up", "down"):
            idx = list(sk_block.key_blocks).index(kb)
            if move == "up" and idx > 1:
                obj.active_shape_key_index = idx
                try:
                    with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                        bpy.ops.object.shape_key_move(type='UP')
                except Exception:
                    pass
            elif move == "down" and idx < len(sk_block.key_blocks) - 1:
                obj.active_shape_key_index = idx
                try:
                    with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                        bpy.ops.object.shape_key_move(type='DOWN')
                except Exception:
                    pass
        self.engine.revision += 1
        return OpResult(True, "shapekey_set_props", obj.name, f"Updated properties for '{kb.name}'", self.engine.revision, [obj.name], [])

    def op_shapekey_transfer(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "shapekey_transfer", object_id, "Target mesh not found", self.engine.revision, [], [])
        source_name = str(params.get("source_object", ""))
        source_obj = bpy.data.objects.get(source_name)
        if source_obj is None or source_obj.type != "MESH" or source_obj.data.shape_keys is None:
            return OpResult(False, "shapekey_transfer", object_id, "Source mesh with shape keys not found", self.engine.revision, [], [])
        kname = str(params.get("name", ""))
        source_kb = source_obj.data.shape_keys.key_blocks.get(kname)
        if source_kb is None:
            return OpResult(False, "shapekey_transfer", object_id, f"Source shape key '{kname}' not found", self.engine.revision, [], [])
        if len(obj.data.vertices) != len(source_obj.data.vertices):
            return OpResult(False, "shapekey_transfer", object_id, "Vertex count mismatch", self.engine.revision, [], [])
        self.engine._push_undo()
        if obj.data.shape_keys is None:
            obj.shape_key_add(name="Basis", from_mix=False)
        new_kb = obj.shape_key_add(name=kname, from_mix=False)
        coords = [0.0] * (len(source_kb.data) * 3)
        source_kb.data.foreach_get("co", coords)
        new_kb.data.foreach_set("co", coords)
        self.engine.revision += 1
        return OpResult(True, "shapekey_transfer", obj.name, f"Transferred shape key '{kname}' from {source_name}", self.engine.revision, [obj.name], [])

    def serialize_constraints(self, owner: Any) -> list[dict[str, Any]]:
        import rna_introspector
        constraints = []
        if hasattr(owner, "constraints"):
            for con in owner.constraints:
                card = rna_introspector.introspect_constraint_card(owner, con, is_bone=False)
                target_obj = getattr(con, "target", None)
                serialized = {
                    "name": con.name,
                    "type": con.type,
                    "enabled": con.enabled,
                    "influence": con.influence,
                    "target": target_obj.name if target_obj else "",
                    "subtarget": con.subtarget if hasattr(con, "subtarget") else "",
                    "owner_space": con.owner_space if hasattr(con, "owner_space") else "",
                    "target_space": con.target_space if hasattr(con, "target_space") else "",
                    "chain_count": con.chain_count if hasattr(con, "chain_count") else 0,
                    "pole_target": con.pole_target.name if hasattr(con, "pole_target") and con.pole_target else "",
                    "pole_subtarget": con.pole_subtarget if hasattr(con, "pole_subtarget") else "",
                    "pole_angle": con.pole_angle if hasattr(con, "pole_angle") else 0.0,
                    "track_axis": con.track_axis if hasattr(con, "track_axis") else "",
                    "up_axis": con.up_axis if hasattr(con, "up_axis") else "",
                }
                serialized.update(card)
                constraints.append(serialized)
        return constraints
