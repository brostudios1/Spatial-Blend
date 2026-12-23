#!/usr/bin/env python3
"""
SpatialBlend v2 — Spatial Timeline & Blender 5.3 Slotted Actions Engine.

Strictly Blender 5.3 compliant:
  - Uses Blender 5.x Slotted Actions via `action.layers` and
    `bpy_extras.anim_utils.action_ensure_channelbag_for_slot(action, slot)`
  - NEVER accesses removed legacy `action.fcurves`

Features:
  - Clip Bars (trim / slide all keyframes in a track)
  - Diamond Keyframes (insert, drag retime, duplicate, delete, tap cycle CONSTANT/LINEAR/BEZIER)
  - Draggable Playhead & In/Out Loop Brackets (`frame_start` / `frame_end`)
  - Live VR Puppeteer Auto-Key support
  - Translucent Onion Skinning snapshots (`frame - 1` & `frame + 1`)
"""

from __future__ import annotations

import logging
import math
from typing import Any

logger = logging.getLogger(__name__)

try:
    import bpy
    import bpy_extras.anim_utils as anim_utils
    from mathutils import Euler, Matrix, Quaternion, Vector

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    anim_utils = None  # type: ignore[assignment]
    Euler = None  # type: ignore[assignment]
    Matrix = None  # type: ignore[assignment]
    Quaternion = None  # type: ignore[assignment]
    Vector = None  # type: ignore[assignment]
    HAS_BPY = False


INTERP_MODES = ("CONSTANT", "LINEAR", "BEZIER")
ROTATION_MODES = ("QUATERNION", "XYZ", "XZY", "YXZ", "YZX", "ZXY", "ZYX", "AXIS_ANGLE")


def _ensure_slotted_channelbag(obj: Any) -> tuple[Any, Any, Any]:
    """Ensure obj has an Action, an ActionSlot, and a Blender 5.3 Channelbag."""
    if obj.animation_data is None:
        obj.animation_data_create()
    ad = obj.animation_data
    action = ad.action
    if action is None:
        action = bpy.data.actions.new(name=f"Action_{obj.name}")
        ad.action = action

    slot = getattr(ad, "action_slot", None)
    if slot is None:
        # Reuse existing compatible slot or create a new OBJECT slot
        for existing in action.slots:
            if existing.target_id_type == "OBJECT" and (existing.name_display == obj.name or len(action.slots) == 1):
                slot = existing
                break
        if slot is None:
            slot = action.slots.new(id_type="OBJECT", name=obj.name)
        ad.action_slot = slot

    cbag = anim_utils.action_ensure_channelbag_for_slot(action, slot)
    return action, slot, cbag


def _get_existing_channelbag(id_block: Any) -> Any | None:
    """Return existing Blender 5.3 channelbag for an ID datablock (Object or Key) without creating empty actions."""
    if id_block is None:
        return None
    ad = getattr(id_block, "animation_data", None)
    if ad is None or ad.action is None:
        return None
    action = ad.action
    slot = getattr(ad, "action_slot", None)
    if slot is None and len(action.slots) > 0:
        slot = action.slots[0]
    if slot is None:
        return None
    for layer in action.layers:
        for strip in layer.strips:
            if hasattr(strip, "channelbag"):
                cbag = strip.channelbag(slot)
                if cbag is not None:
                    return cbag
    return None


def _get_all_channelbags(obj: Any) -> list[Any]:
    """Return all Blender 5.3 channelbags associated with obj (Object action + Shape Keys action)."""
    bags: list[Any] = []
    obj_bag = _get_existing_channelbag(obj)
    if obj_bag is not None:
        bags.append(obj_bag)
    if obj is not None and getattr(obj, "type", "") == "MESH" and getattr(obj, "data", None) is not None:
        sk = getattr(obj.data, "shape_keys", None)
        sk_bag = _get_existing_channelbag(sk)
        if sk_bag is not None:
            bags.append(sk_bag)
    return bags


def _ensure_fcurve(cbag: Any, data_path: str, array_index: int) -> Any:
    fc = cbag.fcurves.find(data_path, index=array_index)
    if fc is None:
        fc = cbag.fcurves.new(data_path=data_path, index=array_index)
    return fc


class AnimOpsHandler:
    """Implements Spatial Timeline backed by Blender 5.3 Slotted Actions."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self.is_playing: bool = False
        self.auto_key: bool = False
        self._pose_clipboard: dict[str, Any] = {}

    def insert_object_transform_keys(
        self,
        obj: Any,
        frame: int,
        channels: list[str] | None = None,
        interpolation: str = "BEZIER",
    ) -> int:
        """Write location / rotation (preserving rotation_mode) / scale keys into Blender 5.3 Slotted Action."""
        interp = interpolation.upper() if interpolation.upper() in INTERP_MODES else "BEZIER"
        wanted = set(channels or ["location", "rotation", "scale"])
        _, _, cbag = _ensure_slotted_channelbag(obj)

        inserted = 0
        if "location" in wanted:
            for idx in range(3):
                fc = _ensure_fcurve(cbag, "location", idx)
                kp = fc.keyframe_points.insert(float(frame), float(obj.location[idx]))
                if kp is not None:
                    kp.interpolation = interp
                fc.update()
                inserted += 1
        if "rotation" in wanted:
            dp_rot = self.engine._rotation_keyframe_data_path(obj)
            _, rvals = self.engine._read_native_rotation(obj)
            for idx, rval in enumerate(rvals):
                fc = _ensure_fcurve(cbag, dp_rot, idx)
                kp = fc.keyframe_points.insert(float(frame), float(rval))
                if kp is not None:
                    kp.interpolation = interp
                fc.update()
                inserted += 1
        if "scale" in wanted:
            for idx in range(3):
                fc = _ensure_fcurve(cbag, "scale", idx)
                kp = fc.keyframe_points.insert(float(frame), float(obj.scale[idx]))
                if kp is not None:
                    kp.interpolation = interp
                fc.update()
                inserted += 1
        return inserted

    def insert_bone_pose_keys(
        self,
        arm_obj: Any,
        bone_name: str,
        frame: int,
        interpolation: str = "BEZIER",
    ) -> int:
        """Write PoseBone rotation (preserving rotation_mode), location, and scale keys into Blender 5.3 Slotted Action."""
        pbone = arm_obj.pose.bones.get(bone_name)
        if pbone is None:
            return 0
        interp = interpolation.upper() if interpolation.upper() in INTERP_MODES else "BEZIER"
        _, _, cbag = _ensure_slotted_channelbag(arm_obj)
        rot_attr = self.engine._rotation_keyframe_data_path(pbone)
        _, rvals = self.engine._read_native_rotation(pbone)
        dp_rot = f'pose.bones["{bone_name}"].{rot_attr}'
        dp_loc = f'pose.bones["{bone_name}"].location'
        dp_scl = f'pose.bones["{bone_name}"].scale'

        inserted = 0
        for idx, rval in enumerate(rvals):
            fc = _ensure_fcurve(cbag, dp_rot, idx)
            kp = fc.keyframe_points.insert(float(frame), float(rval))
            if kp is not None:
                kp.interpolation = interp
            fc.update()
            inserted += 1
        for idx in range(3):
            fc = _ensure_fcurve(cbag, dp_loc, idx)
            kp = fc.keyframe_points.insert(float(frame), float(pbone.location[idx]))
            if kp is not None:
                kp.interpolation = interp
            fc.update()
            inserted += 1
        for idx in range(3):
            fc = _ensure_fcurve(cbag, dp_scl, idx)
            kp = fc.keyframe_points.insert(float(frame), float(pbone.scale[idx]))
            if kp is not None:
                kp.interpolation = interp
            fc.update()
            inserted += 1
        return inserted

    def build_timeline_state(self) -> dict[str, Any]:
        scene = self.engine._scene()
        tracks: list[dict[str, Any]] = []

        for obj in scene.objects:
            cbags = _get_all_channelbags(obj)
            frame_map: dict[int, dict[str, Any]] = {}
            for cbag in cbags:
                for fc in cbag.fcurves:
                    for kp in fc.keyframe_points:
                        fr = int(round(kp.co.x))
                        entry = frame_map.setdefault(fr, {"frame": fr, "interpolation": str(kp.interpolation), "channels": []})
                        if fc.data_path not in entry["channels"]:
                            entry["channels"].append(fc.data_path)
                        # Prefer non-default interpolation if mixed
                        entry["interpolation"] = str(kp.interpolation)

            keyframes = sorted(frame_map.values(), key=lambda k: k["frame"])
            if keyframes or obj.type in ("MESH", "ARMATURE", "CAMERA"):
                clip_start = int(obj.get("sb_clip_start", keyframes[0]["frame"] if keyframes else scene.frame_start))
                clip_end = int(obj.get("sb_clip_end", keyframes[-1]["frame"] if keyframes else scene.frame_end))
                if clip_end < clip_start:
                    clip_end = clip_start
                tracks.append({
                    "object_id": obj.name,
                    "type": obj.type,
                    "action_name": obj.animation_data.action.name if (obj.animation_data and obj.animation_data.action) else "",
                    "clip_start": clip_start,
                    "clip_end": clip_end,
                    "keyframes": keyframes,
                })

        return {
            "type": "timeline_state",
            "frame_current": int(scene.frame_current),
            "frame_start": int(scene.frame_start),
            "frame_end": int(scene.frame_end),
            "fps": int(scene.render.fps),
            "is_playing": self.is_playing,
            "auto_key": self.auto_key,
            "tracks": tracks,
        }

    # ------------------------------------------------------------------
    # Command Handlers
    # ------------------------------------------------------------------

    def op_get_timeline(self, _object_id: str, _params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        return OpResult(
            True,
            "get_timeline",
            "",
            "Synchronized spatial timeline",
            self.engine.revision,
            [],
            [],
            extra_events=[self.build_timeline_state()],
        )

    def op_set_frame(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        scene = self.engine._scene()
        fr = max(0, min(100000, int(params.get("frame", scene.frame_current))))
        scene.frame_set(fr)
        self.engine._view_layer().update()
        try:
            bpy.context.evaluated_depsgraph_get().update()
        except Exception:
            pass
        self.engine.revision += 1
        # Any armature-deformed, shape-keyed, constrained, or physics-simulated meshes need fresh SBMS streaming on frame change
        dirty = [
            o.name
            for o in self.engine._get_mesh_objects()
            if (
                any(m.type in ("ARMATURE", "CLOTH", "SOFT_BODY") for m in o.modifiers)
                or getattr(o, "rigid_body", None) is not None
                or len(getattr(o, "constraints", [])) > 0
                or (o.type == "MESH" and getattr(o.data, "shape_keys", None) is not None)
            )
        ]
        return OpResult(
            True,
            "set_frame",
            "",
            f"Frame {fr}",
            self.engine.revision,
            dirty,
            [],
            extra_events=[self.build_timeline_state()],
        )

    def op_set_frame_range(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        scene = self.engine._scene()
        if "frame_start" in params:
            scene.frame_start = max(0, int(params["frame_start"]))
        if "frame_end" in params:
            scene.frame_end = max(scene.frame_start + 1, int(params["frame_end"]))
        if "fps" in params:
            scene.render.fps = max(1, min(120, int(params["fps"])))
        if "is_playing" in params:
            self.is_playing = bool(params["is_playing"])
        if "auto_key" in params:
            self.auto_key = bool(params["auto_key"])
        return OpResult(
            True,
            "set_frame_range",
            "",
            f"Loop [{scene.frame_start}..{scene.frame_end}] @ {scene.render.fps}fps",
            self.engine.revision,
            [],
            [],
            extra_events=[self.build_timeline_state()],
        )

    def op_insert_keyframe(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = bpy.data.objects.get(object_id)
        if obj is None:
            return OpResult(False, "insert_keyframe", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        scene = self.engine._scene()
        fr = int(params.get("frame", scene.frame_current))
        interp = str(params.get("interpolation", "BEZIER")).upper()
        channels = params.get("channels")

        bone_name = str(params.get("bone_name", "")).strip()
        in_pose = (self.engine._explicit_mode_override == "POSE") or (getattr(obj, "mode", "") == "POSE")
        if obj.type == "ARMATURE" and bone_name:
            cnt = self.insert_bone_pose_keys(obj, bone_name, fr, interp)
        elif obj.type == "ARMATURE" and in_pose and obj.pose is not None:
            st = self.engine.rig_ops._get_sel_state(obj)
            sel_bones = [bn for bn in (st.get("selected") or []) if bn in obj.pose.bones]
            if not sel_bones and st.get("active") in obj.pose.bones:
                sel_bones = [str(st["active"])]
            if not sel_bones:
                sel_bones = [pb.name for pb in obj.pose.bones]
            cnt = 0
            for bn in sel_bones:
                cnt += self.insert_bone_pose_keys(obj, bn, fr, interp)
        else:
            cnt = self.insert_object_transform_keys(obj, fr, channels, interp)

        try:
            self.engine._view_layer().update()
            bpy.context.evaluated_depsgraph_get().update()
        except Exception:
            pass
        self.engine.revision += 1
        return OpResult(
            True,
            "insert_keyframe",
            obj.name,
            f"Inserted keyframe on '{obj.name}' @ frame {fr} ({cnt} channels, {interp})",
            self.engine.revision,
            [],
            [],
            extra_events=[self.build_timeline_state()],
        )

    def op_move_keyframe(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = bpy.data.objects.get(object_id)
        cbags = _get_all_channelbags(obj) if obj is not None else []
        if obj is None or not cbags:
            return OpResult(False, "move_keyframe", object_id, f"No animation track on '{object_id}'", self.engine.revision, [], [])

        from_fr = int(params.get("from_frame", 1))
        to_fr = int(params.get("to_frame", from_fr))
        delta = float(to_fr - from_fr)
        moved = 0

        for cbag in cbags:
            for fc in cbag.fcurves:
                for kp in fc.keyframe_points:
                    if int(round(kp.co.x)) == from_fr:
                        kp.co.x = float(to_fr)
                        kp.handle_left.x += delta
                        kp.handle_right.x += delta
                        moved += 1
                fc.update()

        if moved == 0:
            return OpResult(False, "move_keyframe", object_id, f"No keyframe at frame {from_fr}", self.engine.revision, [], [])

        self.engine.revision += 1
        return OpResult(
            True,
            "move_keyframe",
            obj.name,
            f"Retimed keyframe {from_fr} -> {to_fr} on '{obj.name}'",
            self.engine.revision,
            [],
            [],
            extra_events=[self.build_timeline_state()],
        )

    def op_duplicate_keyframe(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = bpy.data.objects.get(object_id)
        cbags = _get_all_channelbags(obj) if obj is not None else []
        if obj is None or not cbags:
            return OpResult(False, "duplicate_keyframe", object_id, f"No animation track on '{object_id}'", self.engine.revision, [], [])

        from_fr = int(params.get("from_frame", 1))
        to_fr = int(params.get("to_frame", from_fr + 5))
        copied = 0

        for cbag in cbags:
            for fc in cbag.fcurves:
                src = next((kp for kp in fc.keyframe_points if int(round(kp.co.x)) == from_fr), None)
                if src is not None:
                    val = float(src.co.y)
                    interp = str(src.interpolation)
                    kp_new = fc.keyframe_points.insert(float(to_fr), val)
                    if kp_new is not None:
                        kp_new.interpolation = interp
                    fc.update()
                    copied += 1

        if copied == 0:
            return OpResult(False, "duplicate_keyframe", object_id, f"No keyframe at frame {from_fr} to duplicate", self.engine.revision, [], [])

        self.engine.revision += 1
        return OpResult(
            True,
            "duplicate_keyframe",
            obj.name,
            f"Duplicated keyframe {from_fr} -> {to_fr} on '{obj.name}'",
            self.engine.revision,
            [],
            [],
            extra_events=[self.build_timeline_state()],
        )

    def op_delete_keyframe(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = bpy.data.objects.get(object_id)
        cbags = _get_all_channelbags(obj) if obj is not None else []
        if obj is None or not cbags:
            return OpResult(False, "delete_keyframe", object_id, f"No animation track on '{object_id}'", self.engine.revision, [], [])

        fr = int(params.get("frame", self.engine._scene().frame_current))
        bone_name = str(params.get("bone_name", "")).strip()
        bone_prefix = f'pose.bones["{bone_name}"].' if bone_name else ""
        removed = 0
        for cbag in cbags:
            for fc in cbag.fcurves:
                if bone_prefix and not fc.data_path.startswith(bone_prefix):
                    continue
                to_del = [kp for kp in fc.keyframe_points if int(round(kp.co.x)) == fr]
                for kp in reversed(to_del):
                    fc.keyframe_points.remove(kp)
                    removed += 1
                fc.update()

        self.engine.revision += 1
        return OpResult(
            True,
            "delete_keyframe",
            obj.name,
            f"Deleted {removed} keyframe point(s) at frame {fr}",
            self.engine.revision,
            [],
            [],
            extra_events=[self.build_timeline_state()],
        )

    def op_set_keyframe_interpolation(self, object_id: str, params: dict[str, Any]) -> Any:
        """Tap Diamond Keyframe to cycle Stepped (CONSTANT) -> Linear (LINEAR) -> Smooth (BEZIER)."""
        from mesh_ops import OpResult

        obj = bpy.data.objects.get(object_id)
        cbags = _get_all_channelbags(obj) if obj is not None else []
        if obj is None or not cbags:
            return OpResult(False, "set_keyframe_interpolation", object_id, f"No animation track on '{object_id}'", self.engine.revision, [], [])

        fr = int(params.get("frame", self.engine._scene().frame_current))
        bone_name = str(params.get("bone_name", "")).strip()
        bone_prefix = f'pose.bones["{bone_name}"].' if bone_name else ""
        req = str(params.get("interpolation", "")).upper()
        chosen = req if req in INTERP_MODES else ""

        updated = 0
        for cbag in cbags:
            for fc in cbag.fcurves:
                if bone_prefix and not fc.data_path.startswith(bone_prefix):
                    continue
                for kp in fc.keyframe_points:
                    if int(round(kp.co.x)) == fr:
                        if not chosen:
                            cur = str(kp.interpolation).upper()
                            idx = INTERP_MODES.index(cur) if cur in INTERP_MODES else 0
                            chosen = INTERP_MODES[(idx + 1) % len(INTERP_MODES)]
                        kp.interpolation = chosen
                        updated += 1
                fc.update()

        if updated == 0:
            return OpResult(False, "set_keyframe_interpolation", object_id, f"No keyframe at frame {fr}", self.engine.revision, [], [])

        scene = self.engine._scene()
        scene.frame_set(scene.frame_current)
        self.engine._view_layer().update()
        self.engine.revision += 1
        return OpResult(
            True,
            "set_keyframe_interpolation",
            obj.name,
            f"Frame {fr} interpolation -> {chosen}",
            self.engine.revision,
            [],
            [],
            extra_events=[self.build_timeline_state()],
        )

    def op_slide_clip(self, object_id: str, params: dict[str, Any]) -> Any:
        """Slide an entire track's Clip Bar & keyframes left/right by delta_frames."""
        from mesh_ops import OpResult

        obj = bpy.data.objects.get(object_id)
        cbags = _get_all_channelbags(obj) if obj is not None else []
        if obj is None:
            return OpResult(False, "slide_clip", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])

        try:
            delta = int(params.get("delta_frames", 0))
            c_start = int(params["clip_start"]) if "clip_start" in params else None
            c_end = int(params["clip_end"]) if "clip_end" in params else None
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "slide_clip", obj.name, "Invalid frame value in slide_clip", self.engine.revision, [], [])
        delta = max(-100000, min(100000, delta))
        if delta != 0:
            for cbag in cbags:
                for fc in cbag.fcurves:
                    for kp in fc.keyframe_points:
                        kp.co.x += float(delta)
                        kp.handle_left.x += float(delta)
                        kp.handle_right.x += float(delta)
                    fc.update()

        if c_start is not None:
            obj["sb_clip_start"] = c_start
        elif "sb_clip_start" in obj:
            obj["sb_clip_start"] = int(obj["sb_clip_start"]) + delta

        if c_end is not None:
            obj["sb_clip_end"] = c_end
        elif "sb_clip_end" in obj:
            obj["sb_clip_end"] = int(obj["sb_clip_end"]) + delta

        self.engine.revision += 1
        return OpResult(
            True,
            "slide_clip",
            obj.name,
            f"Updated clip bar on '{obj.name}' (delta={delta})",
            self.engine.revision,
            [],
            [],
            extra_events=[self.build_timeline_state()],
        )

    def op_get_onion_skin(self, object_id: str, params: dict[str, Any]) -> Any:
        """Sample ghost poses at frame-1 and frame+1 for Onion Skinning."""
        from mesh_ops import OpResult, blender_quat_to_godot, blender_scale_to_godot, blender_vec_to_godot

        scene = self.engine._scene()
        orig_frame = int(scene.frame_current)
        raw_offsets = params.get("offsets")
        if raw_offsets is None:
            offsets = [-1, 1]
        elif not isinstance(raw_offsets, (list, tuple)):
            return OpResult(False, "get_onion_skin", object_id, "offsets must be a list of frame offsets", self.engine.revision, [], [])
        else:
            try:
                offsets = [max(-120, min(120, int(x))) for x in raw_offsets[:16]]
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "get_onion_skin", object_id, "Invalid offset integer in get_onion_skin", self.engine.revision, [], [])
        targets = [bpy.data.objects[object_id]] if object_id and object_id in bpy.data.objects else [o for o in scene.objects if o.type in ("MESH", "ARMATURE")]

        ghosts: list[dict[str, Any]] = []
        try:
            for off in offsets:
                fr = max(scene.frame_start, min(scene.frame_end, orig_frame + off))
                scene.frame_set(fr)
                for obj in targets:
                    loc, rot, scl = obj.matrix_world.decompose()
                    ghosts.append({
                        "object_id": obj.name,
                        "frame": fr,
                        "offset": int(off),
                        "pos": blender_vec_to_godot((loc.x, loc.y, loc.z)),
                        "rot": blender_quat_to_godot((rot.w, rot.x, rot.y, rot.z)),
                        "scale": blender_scale_to_godot((scl.x, scl.y, scl.z)),
                    })
        finally:
            scene.frame_set(orig_frame)

        return OpResult(
            True,
            "get_onion_skin",
            object_id,
            f"Sampled {len(ghosts)} onion skin ghost(s)",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "onion_skin_state",
                "center_frame": orig_frame,
                "ghosts": ghosts,
            }],
        )

    @staticmethod
    def _set_target_rotation_preserving_orientation(target: Any, target_mode: str) -> None:
        """Convert rotation_mode on an Object or PoseBone without losing current orientation."""
        cur_mode = str(getattr(target, "rotation_mode", "QUATERNION"))
        if cur_mode == target_mode:
            return
        if cur_mode == "QUATERNION":
            q = Quaternion(target.rotation_quaternion)
        elif cur_mode == "AXIS_ANGLE":
            aa = target.rotation_axis_angle
            q = Quaternion(Vector((aa[1], aa[2], aa[3])), aa[0])
        else:
            q = target.rotation_euler.to_quaternion()

        target.rotation_mode = target_mode
        if target_mode == "QUATERNION":
            target.rotation_quaternion = q
        elif target_mode == "AXIS_ANGLE":
            axis, ang = q.to_axis_angle()
            target.rotation_axis_angle = (ang, axis.x, axis.y, axis.z)
        else:
            target.rotation_euler = q.to_euler(target_mode)

    def op_convert_rotation_mode(self, object_id: str, params: dict[str, Any]) -> Any:
        """Convert rotation_mode (and existing keyframes) using Blender 5.3 PoseBone.convert_rotation_mode / anim.rotation_mode_convert."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "convert_rotation_mode", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        raw_mode = params["mode"] if "mode" in params else params.get("rotation_mode", "QUATERNION")
        target_mode = str(raw_mode).upper()
        if target_mode not in ROTATION_MODES:
            return OpResult(False, "convert_rotation_mode", obj.name, f"Invalid rotation_mode '{target_mode}'", self.engine.revision, [], [])
        bake = bool(params.get("bake", False))
        bone_name = str(params.get("bone_name", "")).strip()

        pb = None
        if obj.type == "ARMATURE" and bone_name:
            pb = obj.pose.bones.get(bone_name) if obj.pose is not None else None
            if pb is None:
                return OpResult(False, "convert_rotation_mode", obj.name, f"PoseBone '{bone_name}' not found", self.engine.revision, [], [])

        self.engine._push_undo()
        scene = self.engine._scene()
        vl = self.engine._view_layer()

        if pb is not None:
            if hasattr(pb, "convert_rotation_mode") and callable(pb.convert_rotation_mode):
                try:
                    pb.convert_rotation_mode(target_mode, bake=bake)
                except Exception as exc:
                    logger.warning("PoseBone.convert_rotation_mode failed on '%s:%s': %s", obj.name, pb.name, exc)
            else:
                prev_mode = getattr(obj, "mode", "OBJECT")
                try:
                    for o in scene.objects:
                        o.select_set(o == obj)
                    vl.objects.active = obj
                    with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                        if prev_mode != "POSE":
                            bpy.ops.object.mode_set(mode="POSE")
                        if hasattr(obj.pose, "bones"):
                            for p in obj.pose.bones:
                                if hasattr(p, "select"):
                                    p.select = (p.name == pb.name)
                        obj.data.bones.active = obj.data.bones.get(pb.name)
                        bpy.ops.anim.rotation_mode_convert(mode=target_mode, bake=bake)
                except Exception as exc:
                    logger.warning("anim.rotation_mode_convert fallback failed on '%s:%s': %s", obj.name, pb.name, exc)
                finally:
                    if prev_mode in ("OBJECT", "POSE") and obj.mode != prev_mode:
                        try:
                            with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                                bpy.ops.object.mode_set(mode=prev_mode)
                        except Exception as exc:
                            logger.warning("Failed to restore mode '%s' on '%s': %s", prev_mode, obj.name, exc)
            if pb.rotation_mode != target_mode:
                self._set_target_rotation_preserving_orientation(pb, target_mode)
            vl.update()
            self.engine.revision += 1
            return OpResult(True, "convert_rotation_mode", obj.name, f"Converted '{obj.name}:{pb.name}' rotation_mode -> {target_mode}", self.engine.revision, [], [])

        has_source_rot_fcurves = False
        cbag = _get_existing_channelbag(obj)
        if cbag is not None:
            src_mode = str(obj.rotation_mode)
            src_dp = (
                "rotation_quaternion"
                if src_mode == "QUATERNION"
                else ("rotation_axis_angle" if src_mode == "AXIS_ANGLE" else "rotation_euler")
            )
            has_source_rot_fcurves = any(fc.data_path == src_dp for fc in cbag.fcurves)

        if has_source_rot_fcurves:
            try:
                for o in scene.objects:
                    o.select_set(o == obj)
                vl.objects.active = obj
                with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                    if bpy.ops.anim.rotation_mode_convert.poll():
                        bpy.ops.anim.rotation_mode_convert(mode=target_mode, bake=bake)
            except Exception as exc:
                logger.warning("anim.rotation_mode_convert failed on '%s': %s", obj.name, exc)
        if obj.rotation_mode != target_mode:
            self._set_target_rotation_preserving_orientation(obj, target_mode)
        vl.update()
        self.engine.revision += 1
        return OpResult(True, "convert_rotation_mode", obj.name, f"Converted '{obj.name}' rotation_mode -> {target_mode}", self.engine.revision, [], [])

    def op_copy_pose(self, object_id: str, _params: dict[str, Any]) -> Any:
        """Copy active Armature pose (or active Object transform) into clipboard (local + world space)."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "copy_pose", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        if obj.type == "ARMATURE" and obj.pose is not None:
            self.engine._view_layer().update()
            bones_data: dict[str, Any] = {}
            bones_world: dict[str, list[list[float]]] = {}

            def _depth(pb_item: Any) -> int:
                d = 0
                cur = pb_item.parent
                while cur is not None:
                    d += 1
                    cur = cur.parent
                return d

            ordered_pbs = sorted(obj.pose.bones, key=_depth)
            bone_order: list[str] = []
            for pb in ordered_pbs:
                pb_q = self.engine._read_rotation_quaternion(pb)
                bones_data[pb.name] = {
                    "loc": list(pb.location),
                    "rot": [float(pb_q.w), float(pb_q.x), float(pb_q.y), float(pb_q.z)],
                    "scl": list(pb.scale),
                }
                wmat = obj.matrix_world @ pb.matrix
                bones_world[pb.name] = [list(row) for row in wmat]
                bone_order.append(pb.name)
            self._pose_clipboard = {
                "kind": "armature",
                "bones": bones_data,
                "bones_world": bones_world,
                "bone_order": bone_order,
            }
            return OpResult(True, "copy_pose", obj.name, f"Copied pose ({len(bones_data)} bones) from '{obj.name}'", self.engine.revision, [], [])
        self.engine._view_layer().update()
        obj_q = self.engine._read_rotation_quaternion(obj)
        self._pose_clipboard = {
            "kind": "object",
            "loc": list(obj.location),
            "rot": [float(obj_q.w), float(obj_q.x), float(obj_q.y), float(obj_q.z)],
            "scl": list(obj.scale),
            "matrix_world": [list(row) for row in obj.matrix_world],
        }
        return OpResult(True, "copy_pose", obj.name, f"Copied transform pose from '{obj.name}'", self.engine.revision, [], [])

    def op_paste_pose(self, object_id: str, params: dict[str, Any] | None = None) -> Any:
        """Paste stored pose onto active Armature or Object (supports local or world_space=True)."""
        from mesh_ops import OpResult

        if not self._pose_clipboard:
            return OpResult(False, "paste_pose", object_id, "Pose clipboard is empty (Copy Pose first)", self.engine.revision, [], [])
        obj = self.engine._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "paste_pose", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        world_space = bool((params or {}).get("world_space", False))
        mirror = bool((params or {}).get("mirror", (params or {}).get("flipped", False)))
        self.engine._push_undo()
        if self._pose_clipboard.get("kind") == "armature" and obj.type == "ARMATURE" and obj.pose is not None:
            from rig_ops import _mirror_bone_name

            applied = 0
            bones_map = self._pose_clipboard.get("bones", {})
            bones_world = self._pose_clipboard.get("bones_world", {})
            bone_order = self._pose_clipboard.get("bone_order") or list(bones_map.keys())
            if world_space and bones_world and not mirror:
                inv_mw = obj.matrix_world.inverted()
                for bname in bone_order:
                    pb = obj.pose.bones.get(bname)
                    w_rows = bones_world.get(bname)
                    if pb is not None and w_rows is not None:
                        pb.matrix = inv_mw @ Matrix(w_rows)
                        self.engine._view_layer().update()
                        applied += 1
            else:
                from mathutils import Quaternion
                for bname in bone_order:
                    bval = bones_map.get(bname)
                    if bval is None:
                        continue
                    target_name = (_mirror_bone_name(bname) or bname) if mirror else bname
                    pb = obj.pose.bones.get(target_name)
                    if pb is not None:
                        loc = bval["loc"]
                        rot = bval["rot"]
                        if mirror:
                            pb.location = (-float(loc[0]), float(loc[1]), float(loc[2]))
                            self.engine._write_rotation_quaternion_preserving_mode(
                                pb, Quaternion((float(rot[0]), float(rot[1]), -float(rot[2]), -float(rot[3])))
                            )
                        else:
                            pb.location = tuple(loc)
                            self.engine._write_rotation_quaternion_preserving_mode(pb, Quaternion(tuple(rot)))
                        pb.scale = tuple(bval["scl"])
                        applied += 1
            self.engine._view_layer().update()
            try:
                bpy.context.evaluated_depsgraph_get().update()
            except Exception:
                pass
            dirty = self.engine.rig_ops._find_skinned_children(obj)
            self.engine.revision += 1
            mode_lbl = "world-space" if (world_space and bones_world) else "local"
            return OpResult(True, "paste_pose", obj.name, f"Pasted {mode_lbl} pose onto {applied} bone(s) of '{obj.name}'", self.engine.revision, dirty, [])
        if self._pose_clipboard.get("kind") == "object":
            if world_space and "matrix_world" in self._pose_clipboard:
                obj.matrix_world = Matrix(self._pose_clipboard["matrix_world"])
            else:
                from mathutils import Quaternion
                obj.location = tuple(self._pose_clipboard["loc"])
                self.engine._write_rotation_quaternion_preserving_mode(obj, Quaternion(tuple(self._pose_clipboard["rot"])))
                obj.scale = tuple(self._pose_clipboard["scl"])
            self.engine._view_layer().update()
            dirty = [obj.name] if obj.type in ("MESH", "CURVE") else []
            self.engine.revision += 1
            mode_lbl = "world-space" if world_space else "local"
            return OpResult(True, "paste_pose", obj.name, f"Pasted {mode_lbl} transform pose onto '{obj.name}'", self.engine.revision, dirty, [])
        return OpResult(False, "paste_pose", obj.name, "Copied pose type does not match target object", self.engine.revision, [], [])

    def op_get_motion_path(self, object_id: str, params: dict[str, Any]) -> Any:
        """Evaluate Blender 5.3 Slotted Action trajectory into 3D world-space arc + keyframe nodes."""
        from mesh_ops import OpResult, blender_vec_to_godot

        obj = self.engine._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "get_motion_path", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        scene = self.engine._scene()
        orig_frame = int(scene.frame_current)
        cbag = _get_existing_channelbag(obj)
        kf_frames: set[int] = set()
        if cbag is not None:
            for fc in cbag.fcurves:
                for kp in fc.keyframe_points:
                    kf_frames.add(int(round(kp.co.x)))
        f_start = min(kf_frames) if kf_frames else int(scene.frame_start)
        f_end = max(kf_frames) if kf_frames else int(scene.frame_end)
        f_start = max(int(scene.frame_start), f_start)
        f_end = max(f_start + 1, min(int(scene.frame_end), f_end))
        try:
            raw_step = int(params.get("step", max(1, (f_end - f_start) // 32)))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "get_motion_path", obj.name, "Invalid motion path step", self.engine.revision, [], [])
        if raw_step < 1:
            return OpResult(False, "get_motion_path", obj.name, "Motion path step must be >= 1", self.engine.revision, [], [])
        step = min(1000, raw_step)

        arc_pts: list[list[float]] = []
        kf_nodes: list[dict[str, Any]] = []
        try:
            for fr in range(f_start, f_end + 1, step):
                scene.frame_set(fr)
                loc = obj.matrix_world.translation
                arc_pts.append(blender_vec_to_godot((loc.x, loc.y, loc.z)))
            for fr in sorted(kf_frames):
                scene.frame_set(fr)
                loc = obj.matrix_world.translation
                kf_nodes.append({"frame": fr, "pos": blender_vec_to_godot((loc.x, loc.y, loc.z))})
        finally:
            scene.frame_set(orig_frame)

        return OpResult(
            True,
            "get_motion_path",
            obj.name,
            f"Motion path sampled ({len(arc_pts)} pts, {len(kf_nodes)} keys)",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "motion_path_state",
                "object_id": obj.name,
                "points": arc_pts,
                "keyframes": kf_nodes,
            }],
        )

    # ------------------------------------------------------------------
    # Graph Editor (F-Curves), NLA Strips & Drivers (Blender 5.3 Slotted)
    # ------------------------------------------------------------------

    @staticmethod
    def _serialize_fcurve(fc: Any) -> dict[str, Any]:
        kfs: list[dict[str, Any]] = []
        for i, kp in enumerate(fc.keyframe_points):
            kfs.append({
                "index": int(i),
                "co": [round(float(kp.co[0]), 4), round(float(kp.co[1]), 4)],
                "handle_left": [round(float(kp.handle_left[0]), 4), round(float(kp.handle_left[1]), 4)],
                "handle_right": [round(float(kp.handle_right[0]), 4), round(float(kp.handle_right[1]), 4)],
                "handle_left_type": str(kp.handle_left_type),
                "handle_right_type": str(kp.handle_right_type),
                "interpolation": str(kp.interpolation),
            })
        return {"data_path": str(fc.data_path), "array_index": int(fc.array_index), "keyframes": kfs}

    def _build_fcurve_state(self, obj: Any) -> dict[str, Any]:
        cbag = _get_existing_channelbag(obj)
        curves = [self._serialize_fcurve(fc) for fc in cbag.fcurves] if cbag is not None else []
        return {"type": "fcurve_state", "object_id": obj.name, "curves": curves}

    def op_get_fcurves(self, object_id: str, _params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "get_fcurves", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        st = self._build_fcurve_state(obj)
        return OpResult(True, "get_fcurves", obj.name, f"Streamed {len(st['curves'])} F-curve(s) on '{obj.name}'", self.engine.revision, [], [], extra_events=[st])

    def op_set_fcurve_handle(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "set_fcurve_handle", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        cbag = _get_existing_channelbag(obj)
        if cbag is None:
            return OpResult(False, "set_fcurve_handle", obj.name, f"No animation channelbag on '{obj.name}'", self.engine.revision, [], [])
        data_path = str(params.get("data_path", ""))
        array_index = int(params.get("array_index", 0))
        key_index = int(params.get("key_index", 0))
        fc = cbag.fcurves.find(data_path, index=array_index) if data_path else (cbag.fcurves[0] if len(cbag.fcurves) > 0 else None)
        if fc is None or key_index < 0 or key_index >= len(fc.keyframe_points):
            return OpResult(False, "set_fcurve_handle", obj.name, f"Keyframe {key_index} not found on '{data_path}[{array_index}]'", self.engine.revision, [], [])

        handle_type = str(params.get("handle_type", "")).upper()
        if handle_type and handle_type not in ("FREE", "ALIGNED", "VECTOR", "AUTO", "AUTO_CLAMPED"):
            return OpResult(False, "set_fcurve_handle", obj.name, f"Invalid handle_type '{handle_type}'", self.engine.revision, [], [])
        interp = str(params.get("interpolation", "")).upper()
        if interp and interp not in INTERP_MODES:
            return OpResult(False, "set_fcurve_handle", obj.name, f"Invalid interpolation '{interp}'", self.engine.revision, [], [])

        self.engine._record_drag_undo(
            "fcurve_handle",
            f"{obj.name}:{data_path}:{array_index}",
            bool(params.get("record_undo", True)),
        )
        self.engine._handler_pushed_undo = True
        kp = fc.keyframe_points[key_index]
        if handle_type:
            kp.handle_left_type = handle_type
            kp.handle_right_type = handle_type
        if isinstance(params.get("co"), (list, tuple)) and len(params["co"]) >= 2:
            kp.co = (float(params["co"][0]), float(params["co"][1]))
        if isinstance(params.get("handle_left"), (list, tuple)) and len(params["handle_left"]) >= 2:
            kp.handle_left_type = "FREE"
            kp.handle_left = (float(params["handle_left"][0]), float(params["handle_left"][1]))
        if isinstance(params.get("handle_right"), (list, tuple)) and len(params["handle_right"]) >= 2:
            kp.handle_right_type = "FREE"
            kp.handle_right = (float(params["handle_right"][0]), float(params["handle_right"][1]))
        if interp:
            kp.interpolation = interp
        fc.update()
        bpy.context.view_layer.update()
        self.engine.revision += 1
        return OpResult(True, "set_fcurve_handle", obj.name, f"Updated F-curve handle on '{obj.name}'", self.engine.revision, [obj.name], [], extra_events=[self._build_fcurve_state(obj)])

    def _build_nla_state(self, obj: Any) -> dict[str, Any]:
        tracks: list[dict[str, Any]] = []
        ad = getattr(obj, "animation_data", None)
        if ad is not None:
            for track in ad.nla_tracks:
                strips = [{
                    "name": str(s.name),
                    "action_name": str(s.action.name) if s.action is not None else "",
                    "frame_start": round(float(s.frame_start), 2),
                    "frame_end": round(float(s.frame_end), 2),
                    "scale": round(float(s.scale), 3),
                    "repeat": round(float(s.repeat), 3),
                    "blend_type": str(s.blend_type),
                    "mute": bool(s.mute),
                } for s in track.strips]
                tracks.append({"name": str(track.name), "mute": bool(track.mute), "strips": strips})
        return {"type": "nla_state", "object_id": obj.name, "tracks": tracks}

    def op_nla_op(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "nla_op", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        action = str(params.get("action", "list")).lower()
        if action not in (
            "list", "push_down", "edit_strip", "delete_strip",
            "add_track", "toggle_tweak", "bake_action",
            "sync_len", "split_strip", "add_transition",
        ):
            return OpResult(False, "nla_op", obj.name, f"Invalid NLA action '{action}'", self.engine.revision, [], [])
        if obj.animation_data is None:
            if action == "list":
                return OpResult(True, "nla_op", obj.name, "No NLA tracks", self.engine.revision, [], [], extra_events=[self._build_nla_state(obj)])
            obj.animation_data_create()
        ad = obj.animation_data

        if action == "list":
            return OpResult(True, "nla_op", obj.name, f"{len(ad.nla_tracks)} NLA track(s)", self.engine.revision, [], [], extra_events=[self._build_nla_state(obj)])

        if action == "push_down":
            act = ad.action
            if act is None:
                return OpResult(False, "nla_op", obj.name, "No active action to push down", self.engine.revision, [], [])
            slot = getattr(ad, "action_slot", None)
            start_frame = int(params.get("start_frame", self.engine._scene().frame_current))
            self.engine._push_undo()
            nla_track = ad.nla_tracks.new()
            strip = nla_track.strips.new(act.name, start_frame, act)
            if hasattr(strip, "action_slot") and slot is not None:
                try:
                    strip.action_slot = slot
                except Exception:
                    pass
            if bool(params.get("clear_active", False)):
                ad.action = None
            bpy.context.view_layer.update()
            self.engine.revision += 1
            return OpResult(True, "nla_op", obj.name, f"Pushed down '{act.name}' to NLA", self.engine.revision, [], [], extra_events=[self._build_nla_state(obj)])

        if action == "add_track":
            self.engine._push_undo()
            tr = ad.nla_tracks.new()
            track_name = str(params.get("track_name", "")).strip()
            if track_name:
                tr.name = track_name
            bpy.context.view_layer.update()
            self.engine.revision += 1
            return OpResult(True, "nla_op", obj.name, f"Added NLA track '{tr.name}'", self.engine.revision, [], [], extra_events=[self._build_nla_state(obj)])

        if action == "toggle_tweak":
            try:
                ad.use_tweak_mode = bool(params["enabled"]) if "enabled" in params else (not bool(ad.use_tweak_mode))
            except Exception as exc:
                return OpResult(False, "nla_op", obj.name, f"Tweak mode toggle failed: {exc}", self.engine.revision, [], [])
            bpy.context.view_layer.update()
            self.engine.revision += 1
            return OpResult(True, "nla_op", obj.name, f"NLA tweak mode: {ad.use_tweak_mode}", self.engine.revision, [], [], extra_events=[self._build_nla_state(obj)])

        if action == "bake_action":
            from mesh_ops import BlenderMeshEngine
            scene = self.engine._scene()
            frame_start = int(params.get("frame_start", int(scene.frame_start)))
            frame_end = int(params.get("frame_end", min(int(scene.frame_end), frame_start + 250)))
            step = max(1, int(params.get("step", 1)))
            rot_path = BlenderMeshEngine._rotation_keyframe_data_path(obj)
            orig = int(scene.frame_current)
            self.engine._push_undo()
            try:
                for f in range(frame_start, frame_end + 1, step):
                    scene.frame_set(f)
                    for path in ("location", rot_path, "scale"):
                        obj.keyframe_insert(data_path=path, frame=f)
            finally:
                scene.frame_set(orig)
            self.engine.revision += 1
            return OpResult(True, "nla_op", obj.name, f"Baked frames {frame_start}..{frame_end}", self.engine.revision, [], [], extra_events=[self._build_nla_state(obj)])

        strip_name = str(params.get("strip_name", "")).strip()
        target_track = None
        target_strip = None
        for tr in ad.nla_tracks:
            for st in tr.strips:
                if (strip_name and st.name == strip_name) or (not strip_name and getattr(st, "active", False)):
                    target_track, target_strip = tr, st
                    break
            if target_strip is not None:
                break
        if target_strip is None and not strip_name:
            for tr in ad.nla_tracks:
                if len(tr.strips) > 0:
                    target_track, target_strip = tr, tr.strips[0]
                    break
        if target_strip is None:
            return OpResult(False, "nla_op", obj.name, f"NLA strip '{strip_name}' not found", self.engine.revision, [], [])

        if action == "sync_len":
            if target_strip.action is None:
                return OpResult(False, "nla_op", obj.name, "NLA strip has no action", self.engine.revision, [], [])
            self.engine._push_undo()
            target_strip.use_sync_length = True
            fr0, fr1 = target_strip.action.frame_range
            target_strip.action_frame_start = float(fr0)
            target_strip.action_frame_end = max(float(fr0) + 1.0, float(fr1))
            msg = f"Synced length on '{target_strip.name}'"
        elif action == "split_strip":
            if target_strip.type != "CLIP" or target_strip.action is None:
                return OpResult(False, "nla_op", obj.name, "Split requires a CLIP strip with an action", self.engine.revision, [], [])
            split_f = float(params.get("frame", self.engine._scene().frame_current))
            if not (target_strip.frame_start < split_f < target_strip.frame_end):
                return OpResult(False, "nla_op", obj.name, f"Split frame {split_f} outside strip range", self.engine.revision, [], [])
            self.engine._push_undo()
            orig_end = float(target_strip.frame_end)
            orig_act_start = float(target_strip.action_frame_start)
            orig_act_end = float(target_strip.action_frame_end)
            scale = max(1e-4, float(target_strip.scale))
            mid_act = orig_act_start + (split_f - float(target_strip.frame_start)) / scale
            act_ref = target_strip.action
            slot_ref = getattr(target_strip, "action_slot", None)
            target_strip.action_frame_end = mid_act
            target_strip.frame_end = split_f
            right = target_track.strips.new(f"{target_strip.name}.R", int(round(split_f)), act_ref)
            right.action_frame_start = mid_act
            right.action_frame_end = orig_act_end
            right.scale = scale
            right.frame_end = orig_end
            if hasattr(right, "action_slot") and slot_ref is not None:
                try:
                    right.action_slot = slot_ref
                except Exception:
                    pass
            msg = f"Split NLA strip '{target_strip.name}' at {split_f:.1f}"
        elif action == "add_transition":
            self.engine._push_undo()
            target_strip.use_auto_blend = True
            if "blend_in" in params:
                target_strip.blend_in = max(0.0, float(params["blend_in"]))
            if "blend_out" in params:
                target_strip.blend_out = max(0.0, float(params["blend_out"]))
            for st in target_track.strips:
                st.use_auto_blend = True
            msg = f"Enabled NLA transition blend on '{target_strip.name}'"
        elif action == "edit_strip":
            self.engine._push_undo()
            if "frame_start" in params:
                target_strip.frame_start = float(params["frame_start"])
            if "scale" in params:
                target_strip.scale = max(0.05, float(params["scale"]))
            if "repeat" in params:
                target_strip.repeat = max(0.1, float(params["repeat"]))
            if "blend_type" in params:
                bt = str(params["blend_type"]).upper()
                if bt in ("REPLACE", "COMBINE", "ADD", "SUBTRACT", "MULTIPLY"):
                    target_strip.blend_type = bt
            if "mute" in params:
                target_strip.mute = bool(params["mute"])
            msg = f"Updated NLA strip '{target_strip.name}'"
        else:
            self.engine._push_undo()
            sname = target_strip.name
            target_track.strips.remove(target_strip)
            if len(target_track.strips) == 0:
                ad.nla_tracks.remove(target_track)
            msg = f"Deleted NLA strip '{sname}'"

        bpy.context.view_layer.update()
        self.engine.revision += 1
        return OpResult(True, "nla_op", obj.name, msg, self.engine.revision, [], [], extra_events=[self._build_nla_state(obj)])

    def _build_driver_state(self, obj: Any) -> dict[str, Any]:
        drivers_out: list[dict[str, Any]] = []
        ad = getattr(obj, "animation_data", None)
        if ad is not None:
            for fc in ad.drivers:
                drv = fc.driver
                vars_out = [{
                    "name": str(v.name),
                    "type": str(v.type),
                    "target_object": str(v.targets[0].id.name) if len(v.targets) > 0 and v.targets[0].id is not None else "",
                    "transform_type": str(v.targets[0].transform_type) if len(v.targets) > 0 else "",
                } for v in drv.variables]
                drivers_out.append({
                    "data_path": str(fc.data_path),
                    "array_index": int(fc.array_index),
                    "type": str(drv.type),
                    "expression": str(drv.expression),
                    "is_valid": bool(drv.is_valid),
                    "variables": vars_out,
                })
        return {"type": "driver_state", "object_id": obj.name, "drivers": drivers_out}

    def op_driver_op(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "driver_op", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        action = str(params.get("action", "list")).lower()
        if action not in ("list", "add", "update", "remove"):
            return OpResult(False, "driver_op", obj.name, f"Invalid driver action '{action}'", self.engine.revision, [], [])
        if action == "list":
            st = self._build_driver_state(obj)
            return OpResult(True, "driver_op", obj.name, f"{len(st['drivers'])} driver(s)", self.engine.revision, [], [], extra_events=[st])

        data_path = str(params.get("data_path", "location")).strip() or "location"
        array_index = int(params.get("array_index", 0))
        if action == "remove":
            self.engine._push_undo()
            try:
                obj.driver_remove(data_path, array_index)
            except Exception as exc:
                return OpResult(False, "driver_op", obj.name, f"Driver remove failed: {exc}", self.engine.revision, [], [])
            bpy.context.view_layer.update()
            self.engine.revision += 1
            return OpResult(True, "driver_op", obj.name, f"Removed driver on {data_path}[{array_index}]", self.engine.revision, [obj.name], [], extra_events=[self._build_driver_state(obj)])

        expr = str(params.get("expression", "sin(frame * 0.1)")).strip() or "0.0"
        self.engine._push_undo()
        fc = None
        if obj.animation_data is not None:
            fc = obj.animation_data.drivers.find(data_path, index=array_index)
        if fc is None:
            try:
                fc = obj.driver_add(data_path, array_index)
            except Exception as exc:
                return OpResult(False, "driver_op", obj.name, f"driver_add failed: {exc}", self.engine.revision, [], [])
        drv = fc.driver
        drv.type = "SCRIPTED"
        drv.expression = expr
        target_obj_name = str(params.get("target_object", "")).strip()
        if target_obj_name:
            t_obj = bpy.data.objects.get(target_obj_name)
            if t_obj is not None:
                vname = str(params.get("var_name", "var")).strip() or "var"
                var = drv.variables.get(vname) or drv.variables.new()
                var.name = vname
                var.type = "TRANSFORMS"
                var.targets[0].id = t_obj
                tt = str(params.get("transform_type", "LOC_X")).upper()
                if tt in ("LOC_X", "LOC_Y", "LOC_Z", "ROT_X", "ROT_Y", "ROT_Z", "SCALE_X", "SCALE_Y", "SCALE_Z"):
                    var.targets[0].transform_type = tt
        bpy.context.view_layer.update()
        self.engine.revision += 1
        return OpResult(True, "driver_op", obj.name, f"Updated driver on {data_path}[{array_index}] = '{expr}'", self.engine.revision, [obj.name], [], extra_events=[self._build_driver_state(obj)])
