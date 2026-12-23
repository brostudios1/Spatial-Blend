#!/usr/bin/env python3
"""
SpatialBlend v2 — Phase 5 World Look-Dev (HDRI/Sky), Blender 5.3 Compositor & Non-Blocking Render Queue.

Strictly Blender 5.3 compliant:
  - Uses `BLENDER_EEVEE` or `CYCLES` (never `BLENDER_EEVEE_NEXT`)
  - Uses `scene.compositing_node_group` + `NodeGroupOutput` (never legacy `scene.node_tree` or removed `CompositorNodeComposite`)
  - Zero-freeze subprocess rendering (`subprocess.Popen([bpy.app.binary_path, "-b", tmp_blend, ...])`)
    with asynchronous stdout progress parsing (`parse_render_progress_line`), cancellation (`render_cancel`),
    and `SBTX` (`RENDER_RESULT` PNG) streaming on completion!
"""

from __future__ import annotations

import logging
import math
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
from typing import Any

try:
    import numpy as np

    HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore[assignment]
    HAS_NUMPY = False

try:
    import bpy

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    HAS_BPY = False

from uv_paint_ops import (
    SBTX_ENC_PNG,
    SBTX_ENC_RAW_RGBA8,
    SBTX_FLAG_HDRI_PREVIEW,
    SBTX_FLAG_RENDER_RESULT,
    compute_asset_hash,
    pack_sbtx_packet,
)


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDERS_DIR = os.path.join(PROJECT_ROOT, "renders")
logger = logging.getLogger("spatialblend.render_ops")

# Regex matchers for Cycles & EEVEE CLI stdout progress lines
_RE_CYCLES_SAMPLE = re.compile(r"Sample\s+(\d+)\s*/\s*(\d+)", re.IGNORECASE)
_RE_EEVEE_SAMPLE = re.compile(r"Rendering\s+(\d+)\s*/\s*(\d+)\s+samples", re.IGNORECASE)
_RE_TILE = re.compile(r"Path\s+Tracing\s+Tile\s+(\d+)\s*/\s*(\d+)", re.IGNORECASE)
_RE_SAVED = re.compile(r"Saved:\s*'([^']+)'", re.IGNORECASE)


def parse_render_progress_line(line: str) -> tuple[float | None, str | None, str | None]:
    """
    Parse one stdout line from a background Blender render subprocess.
    Returns (progress_0_to_1_or_None, status_label_or_None, saved_filepath_or_None).
    """
    m_saved = _RE_SAVED.search(line)
    if m_saved:
        return 1.0, f"Saved {os.path.basename(m_saved.group(1))}", m_saved.group(1)

    m_cyc = _RE_CYCLES_SAMPLE.search(line)
    if m_cyc:
        cur, tot = int(m_cyc.group(1)), max(1, int(m_cyc.group(2)))
        return min(0.99, float(cur) / float(tot)), f"Cycles Sample {cur}/{tot}", None

    m_eevee = _RE_EEVEE_SAMPLE.search(line)
    if m_eevee:
        cur, tot = int(m_eevee.group(1)), max(1, int(m_eevee.group(2)))
        return min(0.99, float(cur) / float(tot)), f"EEVEE Sample {cur}/{tot}", None

    m_tile = _RE_TILE.search(line)
    if m_tile:
        cur, tot = int(m_tile.group(1)), max(1, int(m_tile.group(2)))
        return min(0.99, float(cur) / float(tot)), f"Tile {cur}/{tot}", None

    return None, None, None


class RenderLookDevHandler:
    """Handles World Lighting/HDRI, Blender 5.3 Compositor & Non-Blocking Subprocess Rendering."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self._world_mode: str = "SOLID"  # SOLID | NISHITA | HDRI
        self._hdri_path: str = ""
        self._hdri_rotation: float = 0.0
        self._bg_strength: float = 1.0
        self._sun_elevation: float = 0.45
        self._sun_rotation: float = 0.65
        self._air_density: float = 1.0
        self._dust_density: float = 1.0
        self._solid_color: list[float] = [0.14, 0.17, 0.24]

        # Non-blocking render subprocess state
        self._proc: subprocess.Popen[str] | None = None
        self._proc_lock = threading.Lock()
        self._render_cancel_flag = threading.Event()
        self._render_job_seq: int = 0
        self._event_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._last_render_path: str = ""
        self._active_tmp_blend: str = ""

    # ------------------------------------------------------------------
    # Section 5.5A: World Lighting & HDRI Look-Dev Sync
    # ------------------------------------------------------------------

    def build_world_state(self) -> dict[str, Any]:
        return {
            "type": "world_state",
            "mode": self._world_mode,
            "solid_color": list(self._solid_color),
            "strength": self._bg_strength,
            "sun_elevation": self._sun_elevation,
            "sun_rotation": self._sun_rotation,
            "air_density": self._air_density,
            "dust_density": self._dust_density,
            "hdri_path": self._hdri_path,
            "hdri_rotation": self._hdri_rotation,
        }

    def op_world_set_mode(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        scene = self.engine._scene()
        world = scene.world
        if world is None:
            world = bpy.data.worlds.new("SpatialWorld")
            scene.world = world
        nt = getattr(world, "node_tree", None)
        if nt is None and hasattr(world, "use_nodes"):
            world.use_nodes = True
            nt = world.node_tree

        mode = str(params.get("mode", self._world_mode)).upper()
        if mode not in ("SOLID", "NISHITA", "HDRI"):
            mode = "SOLID"

        # Validate HDRI path via safe_host_path BEFORE mutating state or clearing World nodes!
        cand_hdri = (
            str(params["hdri_path"]).strip()
            if "hdri_path" in params and str(params["hdri_path"]).strip()
            else self._hdri_path
        )
        safe_hdri = ""
        if mode == "HDRI":
            if not cand_hdri:
                return OpResult(False, "world_set_mode", "", f"HDRI file not found: '{cand_hdri}'", self.engine.revision, [], [])
            from file_ops import REFERENCES_DIR, safe_host_path
            try:
                safe_hdri = safe_host_path(cand_hdri, base_dir=REFERENCES_DIR, must_exist=True)
            except (ValueError, FileNotFoundError) as exc:
                return OpResult(False, "world_set_mode", "", str(exc), self.engine.revision, [], [])

        if "strength" in params:
            self._bg_strength = max(0.0, min(20.0, float(params["strength"])))
        if "sun_elevation" in params:
            self._sun_elevation = max(-0.2, min(math.pi * 0.5, float(params["sun_elevation"])))
        if "sun_rotation" in params:
            self._sun_rotation = float(params["sun_rotation"])
        if "air_density" in params:
            self._air_density = max(0.0, min(10.0, float(params["air_density"])))
        if "dust_density" in params:
            self._dust_density = max(0.0, min(10.0, float(params["dust_density"])))
        if "hdri_rotation" in params:
            self._hdri_rotation = float(params["hdri_rotation"])
        if safe_hdri:
            self._hdri_path = safe_hdri
        elif "hdri_path" in params and str(params["hdri_path"]).strip():
            self._hdri_path = str(params["hdri_path"]).strip()
        if isinstance(params.get("solid_color"), list) and len(params["solid_color"]) >= 3:
            self._solid_color = [float(params["solid_color"][0]), float(params["solid_color"][1]), float(params["solid_color"][2])]

        self._world_mode = mode
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputWorld")
        out_n.location = (320.0, 0.0)
        bg_n = nt.nodes.new("ShaderNodeBackground")
        bg_n.location = (80.0, 0.0)
        bg_n.inputs["Strength"].default_value = self._bg_strength
        nt.links.new(bg_n.outputs["Background"], out_n.inputs["Surface"])

        extra_bins: list[bytes] = []
        extra_evts: list[dict[str, Any]] = []

        if mode == "SOLID":
            bg_n.inputs["Color"].default_value = (self._solid_color[0], self._solid_color[1], self._solid_color[2], 1.0)
        elif mode == "NISHITA":
            sky = nt.nodes.new("ShaderNodeTexSky")
            sky.location = (-220.0, 0.0)
            valid_types = [e.identifier for e in sky.bl_rna.properties["sky_type"].enum_items]
            for cand in ("MULTIPLE_SCATTERING", "NISHITA", "SINGLE_SCATTERING", "HOSEK_WILKIE"):
                if cand in valid_types:
                    sky.sky_type = cand
                    break
            if hasattr(sky, "sun_elevation"):
                sky.sun_elevation = self._sun_elevation
            if hasattr(sky, "sun_rotation"):
                sky.sun_rotation = self._sun_rotation
            if hasattr(sky, "air_density"):
                sky.air_density = self._air_density
            if hasattr(sky, "dust_density"):
                sky.dust_density = self._dust_density
            elif hasattr(sky, "aerosol_density"):
                sky.aerosol_density = self._dust_density
            nt.links.new(sky.outputs["Color"], bg_n.inputs["Color"])
        elif mode == "HDRI":
            self._hdri_path = safe_hdri
            tc = nt.nodes.new("ShaderNodeTexCoord")
            tc.location = (-680.0, 0.0)
            mp = nt.nodes.new("ShaderNodeMapping")
            mp.location = (-460.0, 0.0)
            mp.inputs["Rotation"].default_value = (0.0, 0.0, self._hdri_rotation)
            env = nt.nodes.new("ShaderNodeTexEnvironment")
            env.location = (-220.0, 0.0)
            img = bpy.data.images.load(self._hdri_path, check_existing=True)
            env.image = img
            nt.links.new(tc.outputs["Generated"], mp.inputs["Vector"])
            nt.links.new(mp.outputs["Vector"], env.inputs["Vector"])
            nt.links.new(env.outputs["Color"], bg_n.inputs["Color"])

            # Stream a downscaled 512x256 SBTX HDRI_PREVIEW for Godot PanoramaSkyMaterial!
            preview = self._build_hdri_preview_sbtx(img)
            if preview is not None:
                ahash, pw, ph, pkt = preview
                extra_evts.append({
                    "type": "sbtx_meta",
                    "asset_hash": ahash,
                    "object_id": "__WORLD_HDRI__",
                    "image_name": img.name,
                    "width": pw,
                    "height": ph,
                    "kind": "hdri_preview",
                })
                extra_bins.append(pkt)

        extra_evts.append(self.build_world_state())
        self.engine.revision += 1
        return OpResult(
            True,
            "world_set_mode",
            "",
            f"World environment set to {mode} (strength={self._bg_strength:.2f})",
            self.engine.revision,
            [],
            [],
            extra_events=extra_evts,
            extra_binary_packets=extra_bins,
        )

    @staticmethod
    def _build_hdri_preview_sbtx(img: Any, target_w: int = 512, target_h: int = 256) -> tuple[int, int, int, bytes] | None:
        w, h = int(img.size[0]), int(img.size[1])
        if w <= 0 or h <= 0:
            return None
        ahash = compute_asset_hash("__WORLD_HDRI__")
        if HAS_NUMPY:
            flat = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(flat)
            arr = flat.reshape((h, w, 4))
            # Fast stride downsample + Reinhard tone-map for crisp Godot PanoramaSkyMaterial
            ys = np.linspace(h - 1, 0, target_h).astype(np.int32)
            xs = np.linspace(0, w - 1, target_w).astype(np.int32)
            small = arr[np.ix_(ys, xs)]
            rgb = np.maximum(0.0, small[:, :, :3])
            mapped = rgb / (1.0 + rgb)
            mapped = np.power(np.clip(mapped, 0.0, 1.0), 1.0 / 2.2)
            out = np.empty((target_h, target_w, 4), dtype=np.uint8)
            out[:, :, :3] = np.clip(mapped * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)
            out[:, :, 3] = 255
            pkt = pack_sbtx_packet(SBTX_FLAG_HDRI_PREVIEW, SBTX_ENC_RAW_RGBA8, ahash, 0, 0, target_w, target_h, out.tobytes())
            return ahash, target_w, target_h, pkt
        return None

    # ------------------------------------------------------------------
    # Section 5.5B: Blender 5.3 Compositor (`scene.compositing_node_group`)
    # ------------------------------------------------------------------

    def _ensure_compositor_group(self) -> Any:
        scene = self.engine._scene()
        if hasattr(scene, "use_nodes"):
            scene.use_nodes = True
        ng = getattr(scene, "compositing_node_group", None)
        if ng is None:
            ng = bpy.data.node_groups.new("SpatialCompositor", "CompositorNodeTree")
            ng.interface.new_socket(name="Image", in_out="INPUT", socket_type="NodeSocketColor")
            ng.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            scene.compositing_node_group = ng
        return ng

    def build_compositor_state(self) -> dict[str, Any]:
        scene = self.engine._scene()
        ng = getattr(scene, "compositing_node_group", None)
        glare = ng.nodes.get("SB_Glare") if ng is not None else None
        denoise = ng.nodes.get("SB_Denoise") if ng is not None else None
        vs = scene.view_settings
        threshold = 1.0
        mix = 0.0
        size = 7
        if glare is not None:
            if "Threshold" in glare.inputs:
                threshold = float(glare.inputs["Threshold"].default_value)
            if "Strength" in glare.inputs:
                mix = float(glare.inputs["Strength"].default_value)
            elif hasattr(glare, "mix"):
                mix = float(glare.mix)
            if "Size" in glare.inputs:
                size = int(glare.inputs["Size"].default_value)
            elif hasattr(glare, "size"):
                size = int(glare.size)
        return {
            "type": "compositor_state",
            "glare_enabled": (glare is not None and not glare.mute),
            "glare_threshold": round(threshold, 3),
            "glare_mix": round(mix, 3),
            "glare_size": size,
            "denoise_enabled": (denoise is not None and not denoise.mute),
            "exposure": round(float(vs.exposure), 3),
            "gamma": round(float(vs.gamma), 3),
            "view_transform": str(vs.view_transform),
        }

    def op_compositor_update(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        scene = self.engine._scene()
        ng = self._ensure_compositor_group()

        rl = ng.nodes.get("SB_RLayers") or ng.nodes.new("CompositorNodeRLayers")
        rl.name = "SB_RLayers"
        rl.location = (-420.0, 0.0)

        glare = ng.nodes.get("SB_Glare") or ng.nodes.new("CompositorNodeGlare")
        glare.name = "SB_Glare"
        glare.location = (-160.0, 0.0)

        denoise = ng.nodes.get("SB_Denoise") or ng.nodes.new("CompositorNodeDenoise")
        denoise.name = "SB_Denoise"
        denoise.location = (80.0, 0.0)

        cb = ng.nodes.get("SB_ColorBalance") or ng.nodes.new("CompositorNodeColorBalance")
        cb.name = "SB_ColorBalance"
        cb.location = (280.0, 0.0)

        out_n = next((n for n in ng.nodes if n.bl_idname == "NodeGroupOutput"), None) or ng.nodes.new("NodeGroupOutput")
        out_n.location = (520.0, 0.0)

        # Dynamically wire Image sockets explicitly (avoids linking Image into ColorBalance.inputs["Fac"]!)
        def _link_image(src: Any, dst: Any) -> None:
            src_sock = src.outputs.get("Image") or next((s for s in src.outputs if s.type == "RGBA"), None) or (src.outputs[0] if len(src.outputs) > 0 else None)
            dst_sock = dst.inputs.get("Image") or next((s for s in dst.inputs if s.type == "RGBA"), None) or (dst.inputs[0] if len(dst.inputs) > 0 else None)
            if src_sock is not None and dst_sock is not None:
                if not any(l.from_socket == src_sock and l.to_socket == dst_sock for l in ng.links):
                    ng.links.new(src_sock, dst_sock)

        _link_image(rl, glare)
        _link_image(glare, denoise)
        _link_image(denoise, cb)
        _link_image(cb, out_n)

        vs = scene.view_settings
        try:
            if "glare_enabled" in params:
                glare.mute = not bool(params["glare_enabled"])
            if "glare_threshold" in params and "Threshold" in glare.inputs:
                gt = float(params["glare_threshold"])
                if not math.isfinite(gt):
                    return OpResult(False, "compositor_update", "", "Non-finite glare_threshold", self.engine.revision, [], [])
                glare.inputs["Threshold"].default_value = max(0.0, min(10.0, gt))
            if "glare_mix" in params:
                gm = float(params["glare_mix"])
                if not math.isfinite(gm):
                    return OpResult(False, "compositor_update", "", "Non-finite glare_mix", self.engine.revision, [], [])
                if "Strength" in glare.inputs:
                    glare.inputs["Strength"].default_value = max(0.0, min(2.0, gm))
                elif hasattr(glare, "mix"):
                    glare.mix = max(-1.0, min(1.0, gm))
            if "glare_size" in params:
                gsz = max(1, min(9, int(params["glare_size"])))
                if "Size" in glare.inputs:
                    glare.inputs["Size"].default_value = gsz
                elif hasattr(glare, "size"):
                    glare.size = gsz

            if "denoise_enabled" in params:
                denoise.mute = not bool(params["denoise_enabled"])

            if "exposure" in params:
                ex = float(params["exposure"])
                if not math.isfinite(ex):
                    return OpResult(False, "compositor_update", "", "Non-finite exposure", self.engine.revision, [], [])
                vs.exposure = max(-5.0, min(5.0, ex))
            if "gamma" in params:
                gam = float(params["gamma"])
                if not math.isfinite(gam):
                    return OpResult(False, "compositor_update", "", "Non-finite gamma", self.engine.revision, [], [])
                vs.gamma = max(0.1, min(4.0, gam))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "compositor_update", "", "Invalid compositor numeric parameter", self.engine.revision, [], [])
        if "view_transform" in params:
            req_vt = str(params["view_transform"])
            valid_vts = [e.identifier for e in vs.bl_rna.properties["view_transform"].enum_items]
            if req_vt in valid_vts:
                vs.view_transform = req_vt

        self.engine.revision += 1
        return OpResult(
            True,
            "compositor_update",
            "",
            f"Updated Compositor 5.3 & View Transform ({vs.view_transform})",
            self.engine.revision,
            [],
            [],
            extra_events=[self.build_compositor_state()],
        )

    # ------------------------------------------------------------------
    # Section 5.5C: Non-Blocking Subprocess Render Queue
    # ------------------------------------------------------------------

    def op_render_queue_start(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        if params.get("_sender_is_host") is False:
            return OpResult(
                False,
                "render_queue_start",
                "",
                "Only the session host can start renders.",
                self.engine.revision,
                [],
                [],
            )

        with self._proc_lock:
            if self._proc is not None and self._proc.poll() is None:
                return OpResult(False, "render_queue_start", "", "A render is already in progress (cancel it first)", self.engine.revision, [], [])

        scene = self.engine._scene()
        try:
            samples = max(4, min(512, int(params.get("samples", 32))))
            width_rq = max(256, min(3840, int(params.get("width", 1280))))
            height_rq = max(256, min(2160, int(params.get("height", 720))))
            frame_num = int(params.get("frame", scene.frame_current))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "render_queue_start", "", "Invalid samples/resolution/frame parameters", self.engine.revision, [], [])

        if scene.camera is None:
            self.engine._op_place_camera("", {"name": "RenderCamera", "pos": params.get("cam_pos", [0.0, 1.6, 2.8]), "rot": params.get("cam_rot", [0.0, 0.0, 0.0, 1.0]), "lens": 35.0})

        eng = str(params.get("engine", "BLENDER_EEVEE")).upper()
        if eng not in ("BLENDER_EEVEE", "CYCLES"):
            eng = "BLENDER_EEVEE"
        scene.render.engine = eng
        if eng == "CYCLES" and hasattr(scene, "cycles"):
            scene.cycles.samples = samples
            dev = str(params.get("device", "GPU")).upper()
            if hasattr(scene.cycles, "device") and dev in ("GPU", "CPU"):
                scene.cycles.device = dev
        elif hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = samples

        scene.render.resolution_x = width_rq
        scene.render.resolution_y = height_rq
        scene.render.resolution_percentage = 100
        scene.render.film_transparent = bool(params.get("transparent_bg", False))
        scene.render.image_settings.file_format = "PNG"

        os.makedirs(RENDERS_DIR, exist_ok=True)
        with self._proc_lock:
            if self._proc is not None and self._proc.poll() is None:
                return OpResult(False, "render_queue_start", "", "A render is already in progress (cancel it first)", self.engine.revision, [], [])
            self._render_job_seq += 1
            job_id = self._render_job_seq
            job_cancel_ev = threading.Event()
            self._render_cancel_flag = job_cancel_ev
        stamp = f"{time.strftime('%Y%m%d_%H%M%S')}_{job_id}"
        tmp_blend = os.path.join(tempfile.gettempdir(), f"sb_render_snap_{os.getpid()}_{stamp}.blend")
        out_prefix = os.path.join(RENDERS_DIR, f"render_{stamp}_")

        # Embed dirty/generated painted textures in render snapshot before launching subprocess
        for img in bpy.data.images:
            if getattr(img, "type", "") == "IMAGE" and getattr(img, "has_data", False):
                if getattr(img, "is_dirty", False) or getattr(img, "source", "") == "GENERATED" or (getattr(img, "packed_file", None) is None and not getattr(img, "filepath", "")):
                    try:
                        img.pack()
                    except Exception as exc:
                        logger.warning(
                            "Failed to pack image '%s' before render snapshot: %s",
                            getattr(img, "name", "?"),
                            exc,
                        )

        # Save snapshot cleanly on main thread without modifying user's active .blend path!
        with self.engine._ctx_override():
            bpy.ops.wm.save_as_mainfile(filepath=tmp_blend, copy=True)

        with self._proc_lock:
            self._active_tmp_blend = tmp_blend

        self._render_cancel_flag.clear()
        cmd = [
            bpy.app.binary_path,
            "-b",
            tmp_blend,
            "-o",
            out_prefix,
            "-F",
            "PNG",
            "-f",
            str(frame_num),
        ]

        owner_peer_id = str(params.get("_sender_id") or "")

        t = threading.Thread(
            target=self._render_worker_thread,
            args=(cmd, tmp_blend, out_prefix, frame_num, eng, scene.render.resolution_x, scene.render.resolution_y, owner_peer_id, job_cancel_ev),
            name=f"SBRenderQueue-{job_id}",
            daemon=True,
        )
        t.start()

        return OpResult(
            True,
            "render_queue_start",
            scene.camera.name if scene.camera else "",
            f"Queued non-blocking {eng} render ({scene.render.resolution_x}x{scene.render.resolution_y}, {samples} samples)",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "render_progress",
                "sender_id": owner_peer_id,
                "active": True,
                "progress": 0.02,
                "status": f"Launching {eng} worker...",
                "engine": eng,
            }],
        )

    @staticmethod
    def _terminate_subprocess(proc: subprocess.Popen[Any], wait_timeout: float = 2.0) -> None:
        if proc.poll() is not None:
            return
        try:
            proc.terminate()
        except Exception as exc:
            logger.warning("Failed to terminate render subprocess: %s", exc)
        try:
            proc.wait(timeout=wait_timeout)
            return
        except subprocess.TimeoutExpired:
            pass
        except Exception as exc:
            logger.warning("Failed waiting for render subprocess termination: %s", exc)
        try:
            proc.kill()
        except Exception as exc:
            logger.warning("Failed to kill render subprocess: %s", exc)
        try:
            proc.wait(timeout=2.0)
        except Exception as exc:
            logger.warning("Failed waiting for killed render subprocess: %s", exc)

    def shutdown(self) -> None:
        """Terminate any active render subprocess cleanly, close stdout, and unlink temp .blend."""
        self._render_cancel_flag.set()
        proc: subprocess.Popen[str] | None = None
        tmp_blend = ""
        with self._proc_lock:
            proc = self._proc
            tmp_blend = self._active_tmp_blend
            self._proc = None
            self._active_tmp_blend = ""
        if proc is not None:
            self._terminate_subprocess(proc, wait_timeout=2.0)
            if getattr(proc, "stdout", None) is not None:
                try:
                    proc.stdout.close()
                except Exception:
                    pass
        if tmp_blend:
            try:
                if os.path.isfile(tmp_blend):
                    os.remove(tmp_blend)
            except OSError:
                pass

    def op_render_cancel(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        if params.get("_sender_is_host") is False:
            return OpResult(
                False,
                "render_cancel",
                "",
                "Only the session host can cancel renders.",
                self.engine.revision,
                [],
                [],
            )

        self._render_cancel_flag.set()
        proc: subprocess.Popen[str] | None = None
        with self._proc_lock:
            if self._proc is not None and self._proc.poll() is None:
                proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
            except Exception as exc:
                logger.warning("Failed to terminate render subprocess on cancel: %s", exc)
        return OpResult(
            True,
            "render_cancel",
            "",
            "Cancelled active render job",
            self.engine.revision,
            [],
            [],
            extra_events=[{"type": "render_progress", "active": False, "progress": 0.0, "status": "Render cancelled"}],
        )

    def _render_worker_thread(
        self,
        cmd: list[str],
        tmp_blend: str,
        out_prefix: str,
        frame_num: int,
        eng: str,
        width: int,
        height: int,
        owner_peer_id: str = "",
        cancel_ev: threading.Event | None = None,
    ) -> None:
        ev = cancel_ev if cancel_ev is not None else self._render_cancel_flag
        saved_path = f"{out_prefix}{frame_num:04d}.png"
        proc: subprocess.Popen[str] | None = None
        try:
            with self._proc_lock:
                self._active_tmp_blend = tmp_blend
            if ev.is_set():
                return
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            with self._proc_lock:
                self._proc = proc
                cancelled_early = ev.is_set()
            if cancelled_early:
                self._terminate_subprocess(proc, wait_timeout=2.0)
                return

            assert proc.stdout is not None
            for raw_line in proc.stdout:
                if ev.is_set():
                    break
                prog, status, spath = parse_render_progress_line(raw_line)
                if spath:
                    saved_path = spath
                if prog is not None and status:
                    self._event_queue.put(("json", {
                        "type": "render_progress",
                        "sender_id": owner_peer_id,
                        "active": True,
                        "progress": round(prog, 3),
                        "status": status,
                        "engine": eng,
                    }))

            if ev.is_set():
                self._terminate_subprocess(proc, wait_timeout=3.0)
                return

            rc = proc.wait()
            if ev.is_set():
                return

            if rc == 0 and os.path.isfile(saved_path):
                self._last_render_path = saved_path
                with open(saved_path, "rb") as f:
                    png_bytes = f.read()
                ahash = compute_asset_hash("__RENDER_RESULT__")
                pkt = pack_sbtx_packet(SBTX_FLAG_RENDER_RESULT, SBTX_ENC_PNG, ahash, 0, 0, width, height, png_bytes)
                self._event_queue.put(("json", {
                    "type": "sbtx_meta",
                    "sender_id": owner_peer_id,
                    "asset_hash": ahash,
                    "object_id": "__RENDER_RESULT__",
                    "path": saved_path,
                    "width": width,
                    "height": height,
                    "kind": "render_result",
                }))
                self._event_queue.put(("binary", pkt))
                self._event_queue.put(("json", {
                    "type": "render_progress",
                    "sender_id": owner_peer_id,
                    "active": False,
                    "progress": 1.0,
                    "status": f"Done -> {os.path.basename(saved_path)}",
                    "path": saved_path,
                    "engine": eng,
                }))
            else:
                self._event_queue.put(("json", {
                    "type": "render_progress",
                    "sender_id": owner_peer_id,
                    "active": False,
                    "progress": 0.0,
                    "status": f"Render failed (exit {rc})",
                    "engine": eng,
                }))
        except Exception as exc:
            if not ev.is_set():
                self._event_queue.put(("json", {
                    "type": "render_progress",
                    "sender_id": owner_peer_id,
                    "active": False,
                    "progress": 0.0,
                    "status": f"Render error: {exc}",
                    "engine": eng,
                }))
        finally:
            if proc is not None and getattr(proc, "stdout", None) is not None:
                try:
                    proc.stdout.close()
                except Exception:
                    pass
            with self._proc_lock:
                if proc is not None and self._proc is proc:
                    self._proc = None
                if self._active_tmp_blend == tmp_blend:
                    self._active_tmp_blend = ""
            try:
                if os.path.isfile(tmp_blend):
                    os.remove(tmp_blend)
            except OSError:
                pass

    def poll_events(self, max_items: int = 16) -> list[tuple[str, Any]]:
        out: list[tuple[str, Any]] = []
        while len(out) < max_items:
            try:
                out.append(self._event_queue.get_nowait())
            except queue.Empty:
                break
        return out
