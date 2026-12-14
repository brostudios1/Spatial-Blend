#!/usr/bin/env python3
"""
SpatialBlend v2 — Blender 5.3 Video Sequence Editor (VSE) & Movie Clip Motion Tracking Backend.

Strictly Blender 5.3 compliant:
  - Uses `scene.sequence_editor.strips` (NEVER removed legacy `.sequences`)
  - Uses `strips.new_effect(..., length=...)`, `new_scene`, `new_image`, `new_movie`, `new_sound`, `remove`
  - Uses `bpy.data.movieclips` + `clip.tracking.tracks.new(...)` + `track.markers.insert_frame(frame, co=(x, y))`
  - Binds tracking directly to Blender 5.3 `scene.compositing_node_group` via `CompositorNodeTrackPos`
"""

from __future__ import annotations

import os
import struct
import tempfile
import zlib
from typing import Any

try:
    import bpy

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    HAS_BPY = False


_STRIP_TYPES = ("COLOR", "TEXT", "SCENE", "IMAGE", "MOVIE", "SOUND")
_VSE_ACTIONS = ("list", "add_strip", "edit_strip", "split_strip", "delete_strip")
_CLIP_ACTIONS = ("list", "load_clip", "add_track", "set_marker", "delete_track", "bind_compositor")


def _safe_media_path(filepath: str) -> str:
    if not isinstance(filepath, str) or not filepath.strip():
        raise ValueError("filepath must be a non-empty string")
    raw = filepath.strip()
    if "\x00" in raw or ".." in raw.replace("\\", "/").split("/"):
        raise ValueError("Invalid media filepath")
    norm = os.path.normpath(os.path.abspath(raw))
    allowed = []
    for candidate in (os.getcwd(), os.path.expanduser("~"), tempfile.gettempdir()):
        try:
            allowed.append(os.path.realpath(candidate))
        except OSError:
            pass
    real = os.path.realpath(norm)
    if not any(real == r or real.startswith(r + os.sep) for r in allowed):
        raise ValueError("Media filepath outside allowed directories")
    return norm


def _write_synthetic_png() -> str:
    width, height = 32, 32
    row = b"\x00" + bytes((96, 118, 148, 255)) * width
    raw = row * height

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b"")
    path = os.path.join(tempfile.gettempdir(), "sb_synthetic_clip_32x32.png")
    with open(path, "wb") as fh:
        fh.write(png)
    return path


class VSEClipOpsHandler:
    """Headless-safe Blender 5.3 Video Sequence Editor & Movie Clip Motion Tracking handler."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine

    @staticmethod
    def _strip_to_dict(strip: Any) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": str(strip.name),
            "type": str(strip.type),
            "channel": int(strip.channel),
            "frame_start": int(strip.frame_start),
            "frame_final_start": int(strip.frame_final_start),
            "frame_final_end": int(strip.frame_final_end),
            "frame_final_duration": int(strip.frame_final_duration),
            "mute": bool(strip.mute),
            "blend_alpha": round(float(getattr(strip, "blend_alpha", 1.0)), 3),
        }
        if hasattr(strip, "color"):
            try:
                out["color"] = [round(float(c), 3) for c in strip.color[:3]]
            except Exception:
                pass
        if hasattr(strip, "text"):
            out["text"] = str(strip.text)
        return out

    def _build_vse_state(self, scene: Any) -> dict[str, Any]:
        seq = getattr(scene, "sequence_editor", None)
        strips = [self._strip_to_dict(s) for s in seq.strips] if seq is not None else []
        return {
            "type": "vse_state",
            "frame_current": int(scene.frame_current),
            "frame_start": int(scene.frame_start),
            "frame_end": int(scene.frame_end),
            "strips": strips,
        }

    def op_vse_op(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        scene = self.engine._scene()
        action = str(params.get("action", "list")).lower()
        if action not in _VSE_ACTIONS:
            return OpResult(False, "vse_op", "", f"Invalid VSE action '{action}'", self.engine.revision, [], [])
        if action == "list":
            st = self._build_vse_state(scene)
            return OpResult(True, "vse_op", "", f"{len(st['strips'])} VSE strip(s)", self.engine.revision, [], [], extra_events=[st])

        seq = scene.sequence_editor or scene.sequence_editor_create()
        if seq is None:
            return OpResult(False, "vse_op", "", "Could not initialize SequenceEditor", self.engine.revision, [], [])

        if action == "add_strip":
            stype = str(params.get("strip_type", "COLOR")).upper()
            if stype not in _STRIP_TYPES:
                return OpResult(False, "vse_op", "", f"Unsupported strip_type '{stype}'", self.engine.revision, [], [])
            name = str(params.get("name", f"{stype.title()}_Strip")).strip() or "Strip"
            channel = max(1, min(32, int(params.get("channel", 1))))
            frame_start = int(params.get("frame_start", scene.frame_current))
            length = max(1, min(10000, int(params.get("length", 30))))
            self.engine._push_undo()
            try:
                if stype in ("COLOR", "TEXT"):
                    strip = seq.strips.new_effect(name=name, type=stype, channel=channel, frame_start=frame_start, length=length)
                    if stype == "COLOR":
                        col = params.get("color") or [0.22, 0.54, 0.88]
                        strip.color = (float(col[0]), float(col[1]), float(col[2]))
                    else:
                        strip.text = str(params.get("text", "SpatialBlend Title"))
                elif stype == "SCENE":
                    strip = seq.strips.new_scene(name=name, scene=scene, channel=channel, frame_start=frame_start)
                else:
                    fp = _safe_media_path(str(params.get("filepath", "")))
                    if not os.path.isfile(fp):
                        return OpResult(False, "vse_op", "", f"File not found: {fp}", self.engine.revision, [], [])
                    if stype == "IMAGE":
                        strip = seq.strips.new_image(name=name, filepath=fp, channel=channel, frame_start=frame_start)
                    elif stype == "MOVIE":
                        strip = seq.strips.new_movie(name=name, filepath=fp, channel=channel, frame_start=frame_start)
                    else:
                        strip = seq.strips.new_sound(name=name, filepath=fp, channel=channel, frame_start=frame_start)
            except Exception as exc:
                return OpResult(False, "vse_op", "", f"Failed to add VSE strip: {exc}", self.engine.revision, [], [])
            self.engine.revision += 1
            return OpResult(True, "vse_op", "", f"Added VSE {stype} strip '{strip.name}'", self.engine.revision, [], [], extra_events=[self._build_vse_state(scene)])

        strip_name = str(params.get("strip_name", "")).strip()
        target = next((s for s in seq.strips if (not strip_name) or s.name == strip_name), None)
        if target is None:
            return OpResult(False, "vse_op", "", f"VSE strip '{strip_name}' not found", self.engine.revision, [], [])

        self.engine._push_undo()
        if action == "edit_strip":
            if "channel" in params:
                target.channel = max(1, min(32, int(params["channel"])))
            if "frame_start" in params:
                target.frame_start = int(params["frame_start"])
            if "length" in params:
                target.frame_final_duration = max(1, int(params["length"]))
            if "blend_alpha" in params:
                target.blend_alpha = max(0.0, min(1.0, float(params["blend_alpha"])))
            if "mute" in params:
                target.mute = bool(params["mute"])
            if "text" in params and hasattr(target, "text"):
                target.text = str(params["text"])
            if "color" in params and hasattr(target, "color") and isinstance(params["color"], (list, tuple)) and len(params["color"]) >= 3:
                target.color = (float(params["color"][0]), float(params["color"][1]), float(params["color"][2]))
            msg = f"Updated VSE strip '{target.name}'"
        elif action == "split_strip":
            split_fr = int(params.get("frame", (int(target.frame_final_start) + int(target.frame_final_end)) // 2))
            f0, f1 = int(target.frame_final_start), int(target.frame_final_end)
            if not (f0 < split_fr < f1):
                return OpResult(False, "vse_op", "", f"Split frame {split_fr} outside [{f0}, {f1}]", self.engine.revision, [], [])
            right_len = max(1, f1 - split_fr)
            left_len = max(1, split_fr - f0)
            target.frame_final_duration = left_len
            if target.type in ("COLOR", "TEXT"):
                right_s = seq.strips.new_effect(
                    name=f"{target.name}_R",
                    type=target.type,
                    channel=int(target.channel),
                    frame_start=split_fr,
                    length=right_len,
                )
                if target.type == "COLOR":
                    right_s.color = tuple(target.color)
                elif target.type == "TEXT":
                    right_s.text = str(target.text)
            msg = f"Split VSE strip '{target.name}' at frame {split_fr}"
        else:  # delete_strip
            sname = target.name
            seq.strips.remove(target)
            msg = f"Deleted VSE strip '{sname}'"

        self.engine.revision += 1
        return OpResult(True, "vse_op", "", msg, self.engine.revision, [], [], extra_events=[self._build_vse_state(scene)])

    # ------------------------------------------------------------------
    # Movie Clip & Motion Tracking (`bpy.data.movieclips`)
    # ------------------------------------------------------------------

    @staticmethod
    def _build_clip_state() -> dict[str, Any]:
        clips_out: list[dict[str, Any]] = []
        for clip in bpy.data.movieclips:
            tracks_out: list[dict[str, Any]] = []
            for tr in clip.tracking.tracks:
                if getattr(tr, "hide", False) and len(tr.markers) == 0:
                    continue
                markers_out = [
                    {"frame": int(mk.frame), "co": [round(float(mk.co[0]), 4), round(float(mk.co[1]), 4)]}
                    for mk in tr.markers
                ]
                pos = markers_out[0]["co"] if markers_out else [0.5, 0.5]
                tracks_out.append({"name": str(tr.name), "position": pos, "markers": markers_out})
            clips_out.append({
                "name": str(clip.name),
                "filepath": str(clip.filepath),
                "size": [int(clip.size[0]), int(clip.size[1])],
                "tracks": tracks_out,
            })
        return {"type": "clip_tracking_state", "clips": clips_out}

    def op_clip_track_op(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        action = str(params.get("action", "list")).lower()
        if action not in _CLIP_ACTIONS:
            return OpResult(False, "clip_track_op", "", f"Invalid clip tracking action '{action}'", self.engine.revision, [], [])
        if action == "list":
            st = self._build_clip_state()
            return OpResult(True, "clip_track_op", "", f"{len(st['clips'])} movie clip(s)", self.engine.revision, [], [], extra_events=[st])

        scene = self.engine._scene()
        if action == "load_clip":
            fp = str(params.get("filepath", "")).strip()
            if not fp and bool(params.get("synthetic", True)):
                fp = _write_synthetic_png()
            else:
                try:
                    fp = _safe_media_path(fp)
                except ValueError as exc:
                    return OpResult(False, "clip_track_op", "", str(exc), self.engine.revision, [], [])
                if not os.path.isfile(fp):
                    return OpResult(False, "clip_track_op", "", f"Clip file not found: {fp}", self.engine.revision, [], [])
            try:
                clip = bpy.data.movieclips.load(fp, check_existing=True)
            except Exception as exc:
                return OpResult(False, "clip_track_op", "", f"Failed to load movie clip: {exc}", self.engine.revision, [], [])
            self.engine.revision += 1
            return OpResult(True, "clip_track_op", "", f"Loaded clip '{clip.name}'", self.engine.revision, [], [], extra_events=[self._build_clip_state()])

        clip_name = str(params.get("clip_name", "")).strip()
        clip = bpy.data.movieclips.get(clip_name) if clip_name else (bpy.data.movieclips[0] if len(bpy.data.movieclips) > 0 else None)
        if clip is None:
            if action == "add_track":
                clip = bpy.data.movieclips.load(_write_synthetic_png(), check_existing=True)
            else:
                return OpResult(False, "clip_track_op", "", f"Movie clip '{clip_name}' not found", self.engine.revision, [], [])

        if action == "add_track":
            pos = params.get("position") or [0.5, 0.5]
            px = max(0.0, min(1.0, float(pos[0])))
            py = max(0.0, min(1.0, float(pos[1])))
            fr = int(params.get("frame", scene.frame_current))
            req_name = str(params.get("track_name", "")).strip() or f"Track_{len(clip.tracking.tracks) + 1}"
            tr = clip.tracking.tracks.new(name=req_name, frame=fr)
            tr.markers.insert_frame(fr, co=(px, py))
            self.engine.revision += 1
            return OpResult(True, "clip_track_op", "", f"Added track '{tr.name}' on '{clip.name}'", self.engine.revision, [], [], extra_events=[self._build_clip_state()])

        track_name = str(params.get("track_name", "")).strip()
        tr = next((t for t in clip.tracking.tracks if (not track_name) or t.name == track_name), None)
        if tr is None:
            return OpResult(False, "clip_track_op", "", f"Track '{track_name}' not found on '{clip.name}'", self.engine.revision, [], [])

        if action == "set_marker":
            fr = int(params.get("frame", scene.frame_current))
            pos = params.get("position") or [0.5, 0.5]
            tr.markers.insert_frame(fr, co=(max(0.0, min(1.0, float(pos[0]))), max(0.0, min(1.0, float(pos[1])))))
            msg = f"Updated marker for '{tr.name}' at frame {fr}"
        elif action == "delete_track":
            tname = tr.name
            for mk in list(tr.markers):
                tr.markers.delete_frame(int(mk.frame))
            tr.hide = True
            tr.select = False
            msg = f"Deleted track '{tname}' from '{clip.name}'"
        else:  # bind_compositor
            nt = getattr(scene, "compositing_node_group", None)
            if nt is None:
                nt = bpy.data.node_groups.new("SpatialCompositor", "CompositorNodeTree")
                scene.compositing_node_group = nt
            node = nt.nodes.new("CompositorNodeTrackPos")
            node.clip = clip
            node.track_name = tr.name
            node.location = (-200.0, -180.0)
            msg = f"Bound track '{tr.name}' to CompositorNodeTrackPos"

        self.engine.revision += 1
        return OpResult(True, "clip_track_op", "", msg, self.engine.revision, [], [], extra_events=[self._build_clip_state()])
