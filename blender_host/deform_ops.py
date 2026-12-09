#!/usr/bin/env python3
"""
SpatialBlend v2 — Phase 5 Shape Keys (Blendshapes) & Object/Bone Constraints (Blender 5.3).

Features:
  - Complete Shape Key pipeline: `shapekey_add` (`from_mix`), `shapekey_remove`, `shapekey_rename`,
    `shapekey_set_active`, `shapekey_set_value`, `shapekey_keyframe` (Blender 5.3 Slotted Action compatible!)
  - Object & Armature PoseBone Constraints: `TRACK_TO`, `DAMPED_TRACK`, `COPY_LOCATION`,
    `COPY_ROTATION`, `COPY_TRANSFORMS`, `CHILD_OF`, `IK` (`chain_count` + `pole_target`), `SHRINKWRAP`, `FLOOR`
  - Physical Drag-to-Slot target binding (`constraint_set_target`) binding BOTH Object `target` AND Bone `subtarget`
"""

from __future__ import annotations

import math
from typing import Any

try:
    import bpy

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    HAS_BPY = False


SUPPORTED_CONSTRAINTS = frozenset({
    "TRACK_TO",
    "DAMPED_TRACK",
    "COPY_LOCATION",
    "COPY_ROTATION",
    "COPY_TRANSFORMS",
    "CHILD_OF",
    "IK",
    "SHRINKWRAP",
    "FLOOR",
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
        ccoll.remove(con)
        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_remove", obj.name, f"Removed constraint '{cname}' from {label}", self.engine.revision, dirty, [])

    def op_constraint_reorder(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj, ccoll, _ = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        if obj is None or ccoll is None:
            return OpResult(False, "constraint_reorder", object_id, "Constraint owner not found", self.engine.revision, [], [])
        names = [c.name for c in ccoll]
        if cname not in names:
            return OpResult(False, "constraint_reorder", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])
        idx = names.index(cname)
        direction = str(params.get("direction", "up")).lower()
        new_idx = max(0, idx - 1) if direction == "up" else min(len(names) - 1, idx + 1)
        if new_idx != idx and hasattr(ccoll, "move"):
            ccoll.move(idx, new_idx)
        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        return OpResult(True, "constraint_reorder", obj.name, f"Moved constraint '{cname}' {direction}", self.engine.revision, dirty, [])

    def op_constraint_set_target(self, object_id: str, params: dict[str, Any]) -> Any:
        """Physical Drag-to-Slot: binds BOTH target Object AND optional Armature subtarget Bone!"""
        from mesh_ops import OpResult

        obj, ccoll, label = self._resolve_constraint_owner(object_id, params)
        cname = str(params.get("name", ""))
        con = ccoll.get(cname) if ccoll is not None else None
        if obj is None or con is None:
            return OpResult(False, "constraint_set_target", object_id, f"Constraint '{cname}' not found", self.engine.revision, [], [])

        slot_kind = str(params.get("slot", "target")).lower()  # "target" | "pole_target"
        target_name = str(params.get("target_obj", "")).strip()
        subtarget = str(params.get("subtarget_bone", "")).strip()
        target_obj = bpy.data.objects.get(target_name) if target_name else None

        if slot_kind == "pole_target" and hasattr(con, "pole_target"):
            con.pole_target = target_obj
            if hasattr(con, "pole_subtarget"):
                con.pole_subtarget = subtarget
        else:
            if hasattr(con, "target"):
                con.target = target_obj
            if hasattr(con, "subtarget"):
                con.subtarget = subtarget

        self.engine._view_layer().update()
        self.engine.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else (self.engine.rig_ops._find_skinned_children(obj) if obj.type == "ARMATURE" else [])
        desc = f"{target_obj.name}{':' + subtarget if subtarget else ''}" if target_obj else "None"
        return OpResult(True, "constraint_set_target", obj.name, f"Bound {label}.{con.name}.{slot_kind} -> {desc}", self.engine.revision, dirty, [])

    @staticmethod
    def serialize_constraints(obj: Any) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for c in obj.constraints:
            out.append({
                "owner_type": "OBJECT",
                "bone_name": "",
                "name": c.name,
                "type": c.type,
                "influence": round(float(c.influence), 3),
                "mute": bool(c.mute),
                "target": c.target.name if getattr(c, "target", None) else "",
                "subtarget": str(getattr(c, "subtarget", "")),
                "pole_target": c.pole_target.name if getattr(c, "pole_target", None) else "",
                "pole_subtarget": str(getattr(c, "pole_subtarget", "")),
                "chain_count": int(getattr(c, "chain_count", 0)),
            })
        if obj.type == "ARMATURE" and getattr(obj, "pose", None):
            for pb in obj.pose.bones:
                for c in pb.constraints:
                    out.append({
                        "owner_type": "BONE",
                        "bone_name": pb.name,
                        "name": c.name,
                        "type": c.type,
                        "influence": round(float(c.influence), 3),
                        "mute": bool(c.mute),
                        "target": c.target.name if getattr(c, "target", None) else "",
                        "subtarget": str(getattr(c, "subtarget", "")),
                        "pole_target": c.pole_target.name if getattr(c, "pole_target", None) else "",
                        "pole_subtarget": str(getattr(c, "pole_subtarget", "")),
                        "chain_count": int(getattr(c, "chain_count", 0)),
                    })
        return out
