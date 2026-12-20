"""Blender 5.3 Video Sequence Editor, Movie Clip & Mask Extended Operations Handler."""

from __future__ import annotations

import base64
import os
import tempfile
from typing import Any
import bpy
from mesh_ops import OpResult


class VSEClipExtOpsHandler:
    def __init__(self, engine: Any) -> None:
        self.engine = engine

    def _strips_of(self, sed: Any) -> Any:
        if sed is None:
            return None
        s = getattr(sed, "strips", None)
        if s is not None:
            return s
        return getattr(sed, "sequences", None)

    def _get_strip(self, strip_name: str, *, require_name: bool = False) -> Any:
        sed = bpy.context.scene.sequence_editor
        strips = self._strips_of(sed)
        if strips is None:
            return None
        name = str(strip_name or "").strip()
        if name:
            return strips.get(name)
        if require_name:
            return None
        active = getattr(sed, "active_strip", None)
        if active is not None:
            return active
        return None

    def _require_strip(self, params: dict[str, Any], op: str, object_id: str) -> tuple[Any, OpResult | None]:
        sname = str(params.get("strip_name", "")).strip()
        if not sname:
            return None, OpResult(False, op, object_id, f"Missing strip_name for {op}", self.engine.revision, [], [])
        strip = self._get_strip(sname, require_name=True)
        if strip is None:
            return None, OpResult(False, op, object_id, f"Strip '{sname}' not found", self.engine.revision, [], [])
        return strip, None

    def op_vse_ext(self, object_id: str, params: dict[str, Any]) -> OpResult:
        op = str(params.get("action") or params.get("op") or "")
        extra_events: list[dict[str, Any]] = []

        try:
            if op in ("add_strip_full", "add_color_strip"):
                strip_type = "COLOR" if op == "add_color_strip" else str(params.get("type", "IMAGE")).upper()
                filepath = str(params.get("filepath", ""))
                channel = int(params.get("channel", 1))
                frame_start = int(params.get("frame_start", 1))
                if "frame_end" in params and "length" not in params:
                    length = max(1, int(params["frame_end"]) - frame_start)
                else:
                    length = max(1, int(params.get("length", 25)))
                strip_name = str(params.get("name") or "")

                if not bpy.context.scene.sequence_editor:
                    bpy.context.scene.sequence_editor_create()
                se = bpy.context.scene.sequence_editor
                strips = self._strips_of(se)
                if strips is None:
                    return OpResult(False, op, object_id, "No sequence strips API available", self.engine.revision, [], [])

                if strip_type in ("SOUND", "MOVIE"):
                    from file_ops import REFERENCES_DIR, safe_host_path
                    filepath = safe_host_path(filepath, base_dir=REFERENCES_DIR, must_exist=True)
                created = None
                if strip_type == "SOUND":
                    created = strips.new_sound(name=strip_name or "SoundStrip", filepath=filepath, channel=channel, frame_start=frame_start)
                elif strip_type == "MOVIE":
                    created = strips.new_movie(name=strip_name or "MovieStrip", filepath=filepath, channel=channel, frame_start=frame_start)
                elif strip_type in ("CROSS", "GAMMA_CROSS", "WIPE"):
                    s1 = self._get_strip(str(params.get("strip1", "")))
                    s2 = self._get_strip(str(params.get("strip2", "")))
                    if not (s1 and s2):
                        return OpResult(False, op, object_id, "Two valid strips (strip1, strip2) are required", self.engine.revision, [], [])
                    try:
                        created = strips.new_effect(name=strip_name or f"{strip_type}Transition", type=strip_type, channel=channel, frame_start=frame_start, length=length, input1=s1, input2=s2)
                    except TypeError:
                        created = strips.new_effect(name=strip_name or f"{strip_type}Transition", type=strip_type, channel=channel, frame_start=frame_start, frame_end=frame_start + length, seq1=s1, seq2=s2)
                elif strip_type in ("GAUSSIAN_BLUR", "COLORMIX", "GLOW", "ADJUSTMENT", "SPEED", "MULTICAM", "COLOR", "TEXT"):
                    try:
                        created = strips.new_effect(name=strip_name or f"{strip_type}Effect", type=strip_type, channel=channel, frame_start=frame_start, length=length)
                    except TypeError:
                        created = strips.new_effect(name=strip_name or f"{strip_type}Effect", type=strip_type, channel=channel, frame_start=frame_start, frame_end=frame_start + length)
                else:
                    created = strips.new_scene(name=strip_name or "SceneStrip", scene=bpy.data.scenes[0], channel=channel, frame_start=frame_start)
                if created is not None and strip_name:
                    created.name = strip_name
                self.engine.revision += 1

            elif op == "blade_split":
                sname = str(params.get("strip_name", "")).strip()
                if not sname:
                    return OpResult(False, op, object_id, "Missing strip_name for blade_split", self.engine.revision, [], [])
                strip = self._get_strip(sname, require_name=True)
                if strip is None:
                    return OpResult(False, op, object_id, f"Strip '{sname}' not found", self.engine.revision, [], [])
                split_frame = int(params.get("frame", bpy.context.scene.frame_current))
                split_method = str(params.get("split_method", "SOFT")).upper()
                if not self._blade_split_headless_safe(strip, split_frame, split_method=split_method):
                    return OpResult(False, op, object_id, f"Cannot split '{sname}' at frame {split_frame}", self.engine.revision, [], [])
                self.engine.revision += 1

            elif op == "set_strip_props":
                sname = str(params.get("strip_name", "")).strip()
                if not sname:
                    return OpResult(False, op, object_id, "Missing strip_name for set_strip_props", self.engine.revision, [], [])
                strip = self._get_strip(sname, require_name=True)
                if strip is None:
                    return OpResult(False, op, object_id, f"Strip '{sname}' not found", self.engine.revision, [], [])
                if "opacity" in params:
                    strip.blend_alpha = float(params["opacity"])
                if "blend_type" in params:
                    strip.blend_type = str(params["blend_type"])
                if "mute" in params:
                    strip.mute = bool(params["mute"])
                if "lock" in params and hasattr(strip, "lock"):
                    strip.lock = bool(params["lock"])
                if "volume" in params and hasattr(strip, "volume"):
                    strip.volume = float(params["volume"])
                self.engine.revision += 1

            elif op.startswith("add_strip_modifier"):
                sname = str(params.get("strip_name", "")).strip()
                if not sname:
                    return OpResult(False, op, object_id, f"Missing strip_name for {op}", self.engine.revision, [], [])
                strip = self._get_strip(sname, require_name=True)
                if strip is None:
                    return OpResult(False, op, object_id, f"Strip '{sname}' not found", self.engine.revision, [], [])
                mod_type = str(params.get("mod_type") or params.get("modifier_type") or "COLOR_BALANCE").upper()
                strip.modifiers.new(name=mod_type, type=mod_type)
                self.engine.revision += 1

            elif op == "render_vse_preview":
                frame = int(params.get("frame", bpy.context.scene.frame_current))
                bpy.context.scene.frame_set(frame)
                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
                    tmp_path = tmp.name
                try:
                    bpy.ops.render.render()
                    bpy.data.images["Render Result"].save_render(tmp_path)
                    with open(tmp_path, "rb") as f:
                        jpeg_data = base64.b64encode(f.read()).decode("utf-8")
                finally:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                extra_events.append({"type": "vse_preview", "frame": frame, "jpeg_base64": jpeg_data})

            elif op == "slip":
                strip, err = self._require_strip(params, op, object_id)
                if err is not None:
                    return err
                offset = int(params.get("offset", 5))
                if hasattr(strip, "frame_offset_start"):
                    strip.frame_offset_start = max(0, int(strip.frame_offset_start) + offset)
                strip.frame_start = int(strip.frame_start) + offset
                self.engine.revision += 1

            elif op == "gap_insert":
                se = bpy.context.scene.sequence_editor
                strips = self._strips_of(se)
                if strips is None:
                    return OpResult(False, op, object_id, "No sequence strips API available", self.engine.revision, [], [])
                frame = int(params.get("frame", bpy.context.scene.frame_current))
                frames = int(params.get("frames", 10))
                for s in strips:
                    if int(s.frame_start) >= frame:
                        s.frame_start = int(s.frame_start) + frames
                self.engine.revision += 1

            elif op == "gap_remove":
                se = bpy.context.scene.sequence_editor
                strips = self._strips_of(se)
                if strips is None:
                    return OpResult(False, op, object_id, "No sequence strips API available", self.engine.revision, [], [])
                frame = int(params.get("frame", bpy.context.scene.frame_current))
                prev_end = 0
                for s in strips:
                    if int(s.frame_final_end) <= frame:
                        prev_end = max(prev_end, int(s.frame_final_end))
                shift = frame - prev_end
                if shift > 0:
                    for s in strips:
                        if int(s.frame_start) >= frame:
                            s.frame_start = int(s.frame_start) - shift
                self.engine.revision += 1

            elif op == "sync_markers":
                markers = list(bpy.context.scene.timeline_markers)
                extra_events.append({"type": "timeline_markers", "count": len(markers), "markers": [{"name": m.name, "frame": int(m.frame)} for m in markers]})

            elif op == "reload_strips":
                se = bpy.context.scene.sequence_editor
                strips = self._strips_of(se)
                reloaded = 0
                if strips is not None:
                    for s in strips:
                        fn = getattr(s, "reload_if_needed", None)
                        if callable(fn):
                            try:
                                fn()
                                reloaded += 1
                            except Exception:
                                pass
                self.engine.revision += 1
                extra_events.append({"type": "reload_strips", "reloaded": reloaded})

            elif op == "lock_toggle":
                strip, err = self._require_strip(params, op, object_id)
                if err is not None:
                    return err
                if not hasattr(strip, "lock"):
                    return OpResult(False, op, object_id, "Strip lock unavailable", self.engine.revision, [], [])
                strip.lock = bool(params["locked"]) if "locked" in params else (not bool(strip.lock))
                self.engine.revision += 1

            elif op == "meta_make":
                se = bpy.context.scene.sequence_editor
                strips = self._strips_of(se)
                if strips is None:
                    return OpResult(False, op, object_id, "No sequence strips API available", self.engine.revision, [], [])
                name = str(params.get("name") or "MetaStrip")
                channel = int(params.get("channel", 1))
                frame_start = int(params.get("frame_start", bpy.context.scene.frame_current))
                created = None
                new_meta = getattr(strips, "new_meta", None)
                if callable(new_meta):
                    try:
                        created = new_meta(name=name, channel=channel, frame_start=frame_start)
                    except Exception:
                        created = None
                if created is None:
                    try:
                        with bpy.context.temp_override(sequence_editor=se):
                            bpy.ops.sequencer.meta_make()
                    except Exception as exc:
                        return OpResult(False, op, object_id, f"Failed to create meta strip: {exc}", self.engine.revision, [], [], error=str(exc))
                self.engine.revision += 1

            elif op == "retiming_add":
                strip, err = self._require_strip(params, op, object_id)
                if err is not None:
                    return err
                frame = int(params.get("frame", bpy.context.scene.frame_current))
                speed = float(params.get("speed", 1.0))
                if hasattr(strip, "retiming_keys"):
                    try:
                        strip.retiming_keys.add(frame=frame, speed=speed)
                    except Exception:
                        pass
                if hasattr(strip, "speed_factor"):
                    strip.speed_factor = speed
                if "duration" in params and hasattr(strip, "frame_final_duration"):
                    strip.frame_final_duration = max(1, int(params["duration"]))
                self.engine.revision += 1

            elif op == "strip_transform":
                strip, err = self._require_strip(params, op, object_id)
                if err is not None:
                    return err
                if getattr(strip, "transform", None) is None:
                    return OpResult(False, op, object_id, "Strip transform unavailable", self.engine.revision, [], [])
                tr = strip.transform
                for key in ("offset_x", "offset_y", "scale_x", "scale_y", "rotation"):
                    if key in params and hasattr(tr, key):
                        setattr(tr, key, float(params[key]))
                self.engine.revision += 1

            elif op == "strip_crop":
                strip, err = self._require_strip(params, op, object_id)
                if err is not None:
                    return err
                if getattr(strip, "crop", None) is None:
                    return OpResult(False, op, object_id, "Strip crop unavailable", self.engine.revision, [], [])
                cr = strip.crop
                for key in ("min_x", "max_x", "min_y", "max_y"):
                    if key in params and hasattr(cr, key):
                        setattr(cr, key, int(params[key]))
                self.engine.revision += 1

            elif op == "text_edit":
                strip, err = self._require_strip(params, op, object_id)
                if err is not None:
                    return err
                if str(getattr(strip, "type", "")).upper() != "TEXT":
                    return OpResult(False, op, object_id, "TEXT strip not found", self.engine.revision, [], [])
                if "text" in params:
                    strip.text = str(params["text"])
                if "font_size" in params and hasattr(strip, "font_size"):
                    strip.font_size = float(params["font_size"])
                self.engine.revision += 1

            elif op == "delete_strip":
                se = bpy.context.scene.sequence_editor
                strips = self._strips_of(se)
                sname = str(params.get("strip_name", "")).strip()
                if not sname:
                    return OpResult(False, op, object_id, "Missing strip_name for delete_strip", self.engine.revision, [], [])
                strip = self._get_strip(sname, require_name=True)
                if strips is None or strip is None:
                    return OpResult(False, op, object_id, f"Strip '{sname}' not found", self.engine.revision, [], [])
                strips.remove(strip)
                self.engine.revision += 1

            elif op == "add_fade":
                strip, err = self._require_strip(params, op, object_id)
                if err is not None:
                    return err
                if not hasattr(strip, "blend_alpha"):
                    return OpResult(False, op, object_id, "Strip blend_alpha unavailable", self.engine.revision, [], [])
                duration = max(1, int(params.get("duration", 25)))
                start = int(params.get("frame_start", strip.frame_start))
                strip.blend_alpha = 0.0
                strip.keyframe_insert(data_path="blend_alpha", frame=start)
                strip.blend_alpha = 1.0
                strip.keyframe_insert(data_path="blend_alpha", frame=start + duration)
                self.engine.revision += 1

            else:
                return OpResult(False, op, object_id, f"Unsupported VSE op: '{op}'", self.engine.revision, [], [])

            return OpResult(True, op, object_id, f"VSE op {op} completed", self.engine.revision, [], [], extra_events=extra_events)
        except Exception as e:
            return OpResult(False, op, object_id, str(e), self.engine.revision, [], [], error=str(e))

    def _blade_split_headless_safe(self, strip: Any, split_frame: int, *, split_method: str = "SOFT") -> bool:
        f0, f1 = int(strip.frame_final_start), int(strip.frame_final_end)
        if not (f0 < split_frame < f1):
            return False
        method = split_method if split_method in ("SOFT", "HARD") else "SOFT"
        right = strip.split(frame=split_frame, split_method=method)
        return right is not None

    def op_clip_ext(self, object_id: str, params: dict[str, Any]) -> OpResult:
        op = str(params.get("action") or params.get("op") or "")
        try:
            if op == "get_clip_frame":
                clip_name = str(params.get("clip_name", ""))
                frame = int(params.get("frame", 1))
                clip = bpy.data.movieclips.get(clip_name)
                if not clip:
                    return OpResult(False, op, object_id, f"MovieClip '{clip_name}' not found", self.engine.revision, [], [])
                jpeg_data = self._render_clip_frame_to_base64(clip, frame)
                if jpeg_data is None:
                    return OpResult(False, op, object_id, "Clip frame source unavailable", self.engine.revision, [], [])
                return OpResult(
                    True, op, object_id, "Clip frame rendered", self.engine.revision, [], [],
                    extra_events=[{"type": "clip_preview", "clip": clip_name, "frame": frame, "jpeg_base64": jpeg_data}],
                )

            elif op == "set_camera_intrinsics":
                clip = bpy.data.movieclips.get(str(params.get("clip_name", "")))
                if clip is None:
                    return OpResult(False, op, object_id, "MovieClip not found", self.engine.revision, [], [])
                clip.tracking.camera.focal_length = float(params.get("focal_length", 35.0))
                clip.tracking.camera.sensor_width = float(params.get("sensor_width", 36.0))
                self.engine.revision += 1
                return OpResult(True, op, object_id, "Camera intrinsics set", self.engine.revision, [], [])

            elif op == "track_markers":
                clip = bpy.data.movieclips.get(str(params.get("clip_name", "")))
                if clip is None:
                    return OpResult(False, op, object_id, "MovieClip not found", self.engine.revision, [], [])
                forward = bool(params.get("forward", True))
                self._track_markers_headless_safe(clip, forward)
                self.engine.revision += 1
                return OpResult(True, op, object_id, "Markers tracked", self.engine.revision, [], [])

            elif op == "add_marker":
                clip = bpy.data.movieclips.get(str(params.get("clip_name", ""))) or (bpy.data.movieclips[0] if len(bpy.data.movieclips) else None)
                if clip is None:
                    return OpResult(False, op, object_id, "MovieClip not found", self.engine.revision, [], [])
                frame = int(params.get("frame", bpy.context.scene.frame_current))
                tr = clip.tracking.tracks.new(frame=frame)
                tr.markers[0].co = (float(params.get("x", 0.5)), float(params.get("y", 0.5)))
                self.engine.revision += 1
                return OpResult(True, op, object_id, f"Added marker on '{tr.name}'", self.engine.revision, [], [])

            elif op == "copy_tracks":
                clip = bpy.data.movieclips.get(str(params.get("clip_name", ""))) or (bpy.data.movieclips[0] if len(bpy.data.movieclips) else None)
                if clip is None:
                    return OpResult(False, op, object_id, "MovieClip not found", self.engine.revision, [], [])
                cache = [{"name": tr.name, "markers": [{"frame": int(m.frame), "co": (float(m.co[0]), float(m.co[1]))} for m in tr.markers]} for tr in clip.tracking.tracks]
                self._copied_tracks = cache
                return OpResult(True, op, object_id, f"Copied {len(cache)} tracks", self.engine.revision, [], [], data={"count": len(cache)})

            elif op == "paste_tracks":
                clip = bpy.data.movieclips.get(str(params.get("clip_name", ""))) or (bpy.data.movieclips[0] if len(bpy.data.movieclips) else None)
                if clip is None:
                    return OpResult(False, op, object_id, "MovieClip not found", self.engine.revision, [], [])
                cache = getattr(self, "_copied_tracks", None) or []
                for entry in cache:
                    tr = clip.tracking.tracks.get(entry["name"]) or clip.tracking.tracks.new(name=entry["name"])
                    for mk in entry["markers"]:
                        try:
                            m = tr.markers.insert_frame(mk["frame"])
                            m.co = mk["co"]
                        except Exception:
                            pass
                self.engine.revision += 1
                return OpResult(True, op, object_id, f"Pasted {len(cache)} tracks", self.engine.revision, [], [])

            elif op == "plane_track_add":
                clip = bpy.data.movieclips.get(str(params.get("clip_name", ""))) or (bpy.data.movieclips[0] if len(bpy.data.movieclips) else None)
                if clip is None:
                    return OpResult(False, op, object_id, "MovieClip not found", self.engine.revision, [], [])
                obj_tr = clip.tracking.objects.active
                if obj_tr is None or not hasattr(obj_tr, "plane_tracks"):
                    return OpResult(False, op, object_id, "Plane tracks unavailable", self.engine.revision, [], [])
                try:
                    obj_tr.plane_tracks.new(name=str(params.get("name") or "PlaneTrack"))
                except Exception as exc:
                    return OpResult(False, op, object_id, f"Failed to add plane track: {exc}", self.engine.revision, [], [], error=str(exc))
                self.engine.revision += 1
                return OpResult(True, op, object_id, "Plane track processed", self.engine.revision, [], [])

            elif op == "stabilize_2d":
                clip = bpy.data.movieclips.get(str(params.get("clip_name", ""))) or (bpy.data.movieclips[0] if len(bpy.data.movieclips) else None)
                if clip is None:
                    return OpResult(False, op, object_id, "MovieClip not found", self.engine.revision, [], [])
                clip.tracking.stabilization.use_2d_stabilization = bool(params.get("enabled", True))
                self.engine.revision += 1
                return OpResult(True, op, object_id, "2D stabilization updated", self.engine.revision, [], [])

            elif op in ("solve_camera", "reconstruct_scene"):
                clip = bpy.data.movieclips.get(str(params.get("clip_name", ""))) or (bpy.data.movieclips[0] if len(bpy.data.movieclips) else None)
                if clip is None:
                    return OpResult(False, op, object_id, "MovieClip not found", self.engine.revision, [], [])
                try:
                    with bpy.context.temp_override(edit_movieclip=clip):
                        if op == "solve_camera":
                            bpy.ops.clip.solve_camera()
                        else:
                            bpy.ops.clip.reconstruct_scene()
                except Exception as exc:
                    return OpResult(False, op, object_id, f"Clip {op} failed: {exc}", self.engine.revision, [], [], error=str(exc))
                self.engine.revision += 1
                return OpResult(True, op, object_id, f"Clip {op} executed", self.engine.revision, [], [])

            elif op == "delete_track":
                clip = bpy.data.movieclips.get(str(params.get("clip_name", ""))) or (bpy.data.movieclips[0] if len(bpy.data.movieclips) else None)
                if clip is None:
                    return OpResult(False, op, object_id, "MovieClip not found", self.engine.revision, [], [])
                tracks = clip.tracking.tracks
                tname = str(params.get("track_name", "")).strip()
                if not tname:
                    return OpResult(False, op, object_id, "Missing track_name for delete_track", self.engine.revision, [], [])
                tr = tracks.get(tname)
                if tr is None:
                    return OpResult(False, op, object_id, f"Track '{tname}' not found", self.engine.revision, [], [])
                tracks.remove(tr)
                self.engine.revision += 1
                return OpResult(True, op, object_id, "Track deleted", self.engine.revision, [], [])

            return OpResult(False, op, object_id, f"Unsupported clip op: {op}", self.engine.revision, [], [])
        except Exception as e:
            return OpResult(False, op, object_id, str(e), self.engine.revision, [], [], error=str(e))

    def _render_clip_frame_to_base64(self, clip: Any, frame: int) -> str | None:
        from file_ops import REFERENCES_DIR, safe_host_path
        raw_fp = bpy.path.abspath(str(getattr(clip, "filepath", "")))
        if not raw_fp:
            return None
        try:
            filepath = safe_host_path(raw_fp, base_dir=REFERENCES_DIR, must_exist=True)
        except (ValueError, FileNotFoundError):
            return None
        img = None
        try:
            img = bpy.data.images.load(filepath, check_existing=False)
            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
                tmp_path = tmp.name
            try:
                img.save_render(tmp_path)
                with open(tmp_path, "rb") as f:
                    return base64.b64encode(f.read()).decode("utf-8")
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
        except Exception:
            return None
        finally:
            if img is not None:
                try:
                    bpy.data.images.remove(img)
                except Exception:
                    pass

    def _track_markers_headless_safe(self, clip: Any, forward: bool) -> None:
        with bpy.context.temp_override(edit_movieclip=clip):
            bpy.ops.clip.track_markers(backwards=not forward, sequence=True)

    def op_mask_op(self, object_id: str, params: dict[str, Any]) -> OpResult:
        op = str(params.get("action") or params.get("op") or "")
        def _mask_ev() -> list[dict[str, Any]]:
            return [{"type": "mask_list", "masks": [{"name": m.name, "layers": len(m.layers)} for m in bpy.data.masks]}]
        try:
            if op in ("create_mask", "create"):
                mask_name = str(params.get("mask_name") or params.get("name") or "NewMask")
                mask = bpy.data.masks.new(name=mask_name)
                self.engine.revision += 1
                return OpResult(True, op, object_id, f"Mask {mask.name} created", self.engine.revision, [], [], extra_events=_mask_ev())

            elif op == "list_masks":
                return OpResult(True, op, object_id, f"Found {len(bpy.data.masks)} masks", self.engine.revision, [], [], extra_events=_mask_ev())

            elif op == "add_shape":
                mask = bpy.data.masks.get(str(params.get("mask_name") or params.get("name") or ""))
                shape_type = str(params.get("shape") or params.get("shape_type") or "CIRCLE").upper()
                if mask:
                    layer = mask.layers[0] if len(mask.layers) > 0 else mask.layers.new(name="Layer")
                    sp = layer.splines.new()
                    sp.use_cyclic = True
                    coords = [(0.3, 0.3), (0.7, 0.3), (0.7, 0.7), (0.3, 0.7)] if shape_type == "SQUARE" else [(0.5, 0.75), (0.75, 0.5), (0.5, 0.25), (0.25, 0.5)]
                    sp.points.add(len(coords) - len(sp.points))
                    for i, (cx, cy) in enumerate(coords):
                        sp.points[i].co = (cx, cy)
                        if shape_type == "CIRCLE":
                            sp.points[i].handle_type = 'AUTO'
                    self.engine.revision += 1
                    return OpResult(True, op, object_id, f"{shape_type} shape added to {mask.name}", self.engine.revision, [], [], extra_events=_mask_ev())

            elif op in ("set_handle_type", "set_feather", "toggle_cyclic", "switch_direction"):
                mask_name = str(params.get("mask_name") or params.get("name") or "")
                mask = bpy.data.masks.get(mask_name) if mask_name else (bpy.data.masks[0] if len(bpy.data.masks) else None)
                if mask is None:
                    return OpResult(False, op, object_id, "Mask not found", self.engine.revision, [], [])
                for layer in mask.layers:
                    for sp in layer.splines:
                        if op == "set_handle_type":
                            ht = str(params.get("handle_type", "AUTO")).upper()
                            for pt in sp.points:
                                pt.handle_type = ht
                        elif op == "set_feather":
                            fv = float(params.get("feather", 0.05))
                            for pt in sp.points:
                                if hasattr(pt, "feather"):
                                    pt.feather = fv
                                elif hasattr(pt, "weight"):
                                    pt.weight = fv
                        elif op == "toggle_cyclic":
                            sp.use_cyclic = not bool(sp.use_cyclic)
                        elif op == "switch_direction":
                            coords = [tuple(pt.co) for pt in sp.points]
                            coords.reverse()
                            for i, co in enumerate(coords):
                                sp.points[i].co = co
                self.engine.revision += 1
                return OpResult(True, op, object_id, f"Mask {op} applied", self.engine.revision, [], [], extra_events=_mask_ev())

            return OpResult(False, op, object_id, f"Unsupported mask op: {op}", self.engine.revision, [], [])
        except Exception as e:
            return OpResult(False, op, object_id, str(e), self.engine.revision, [], [], error=str(e))
