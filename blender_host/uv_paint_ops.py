#!/usr/bin/env python3
"""
SpatialBlend v2 — Phase 5 UV Mapping, NumPy 3D Texture Paint & Vertex Weight Paint (Blender 5.3).

Features:
  - `SBTX` 32-byte binary texture packet encoder/decoder (`FULL_TEXTURE`, `DIRTY_TILE`, `RENDER_RESULT`, `HDRI_PREVIEW`)
  - Direct NumPy pixel mutation (`image.pixels.foreach_get`/`foreach_set`) with pure-Python unit-test fallback
    (zero fragile `bpy.ops.paint.*` viewport-context dependencies; works identically in GUI and `--background`)
  - Stroke-level dirty-tile Undo/Redo ring buffer broadcasting restored `SBTX` `DIRTY_TILE` packets
  - UV Seam marking (`e.seam`), UV Unwrap (`ANGLE_BASED`, `CONFORMAL`, `SMART`, `CUBE`, `CYLINDER`, `SPHERE`),
    Island Packing, UV Checker Texture generator, and flattened 2D UV layout streaming
  - Direct 3D Vertex Weight Painting (`MIX`, `ADD`, `SUB`, `BLUR`) with X/Y/Z symmetry and uint8 weight streaming
"""

from __future__ import annotations

import logging
import math
import struct
import zlib
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("spatialblend.uv_paint")

try:
    import numpy as np

    HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore[assignment]
    HAS_NUMPY = False

try:
    import bmesh
    import bpy
    from mathutils import Vector

    HAS_BPY = True
except ImportError:
    bmesh = None  # type: ignore[assignment]
    bpy = None  # type: ignore[assignment]
    Vector = None  # type: ignore[assignment]
    HAS_BPY = False


# ---------------------------------------------------------------------------
# SBTX Binary Texture / Image Packet Protocol (32-Byte Header)
# ---------------------------------------------------------------------------

SBTX_MAGIC = b"SBTX"
SBTX_HEADER_SIZE = 32

SBTX_FLAG_FULL_TEXTURE = 0x01
SBTX_FLAG_DIRTY_TILE = 0x02
SBTX_FLAG_RENDER_RESULT = 0x04
SBTX_FLAG_HDRI_PREVIEW = 0x08

SBTX_ENC_RAW_RGBA8 = 0
SBTX_ENC_PNG = 1
SBTX_ENC_RGBE_HDR = 2


def compute_asset_hash(name: str) -> int:
    """Stable 64-bit FNV-1a hash of target object/image identifier."""
    h = 0xCBF29CE484222325
    for b in name.encode("utf-8"):
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def pack_sbtx_packet(
    flags: int,
    encoding: int,
    asset_hash: int,
    rect_x: int,
    rect_y: int,
    rect_w: int,
    rect_h: int,
    payload: bytes,
) -> bytes:
    """Pack a 32-byte little-endian SBTX header + raw encoded image/tile bytes."""
    header = struct.pack(
        "<4sHHQIIII",
        SBTX_MAGIC,
        int(flags) & 0xFFFF,
        int(encoding) & 0xFFFF,
        int(asset_hash) & 0xFFFFFFFFFFFFFFFF,
        int(rect_x),
        int(rect_y),
        int(rect_w),
        int(rect_h),
    )
    assert len(header) == SBTX_HEADER_SIZE
    return header + payload


def parse_sbtx_packet(data: bytes) -> tuple[dict[str, int], bytes] | None:
    if len(data) < SBTX_HEADER_SIZE or data[:4] != SBTX_MAGIC:
        return None
    flags, encoding, asset_hash, rx, ry, rw, rh = struct.unpack_from("<HHQIIII", data, 4)
    return (
        {
            "flags": flags,
            "encoding": encoding,
            "asset_hash": asset_hash,
            "rect_x": rx,
            "rect_y": ry,
            "rect_w": rw,
            "rect_h": rh,
        },
        data[SBTX_HEADER_SIZE:],
    )


def encode_rgba8_to_png(width: int, height: int, rgba8: bytes, level: int = 1) -> bytes:
    """Encode top-down RGBA8 bytes to a valid 8-bit RGBA PNG using stdlib zlib (zero external deps)."""
    w = int(width)
    h = int(height)
    if w <= 0 or h <= 0:
        raise ValueError(f"Invalid PNG dimensions: {w}x{h}")
    expected = w * h * 4
    if len(rgba8) != expected:
        raise ValueError(f"Expected {expected} RGBA8 bytes for {w}x{h}, got {len(rgba8)}")

    if HAS_NUMPY:
        arr = np.frombuffer(rgba8, dtype=np.uint8).reshape((h, w * 4))
        rows = np.empty((h, w * 4 + 1), dtype=np.uint8)
        rows[:, 0] = 0
        rows[:, 1:] = arr
        raw_scanlines = rows.tobytes()
    else:
        stride = w * 4
        chunks: list[bytes] = []
        for y in range(h):
            chunks.append(b"\x00")
            chunks.append(rgba8[y * stride : (y + 1) * stride])
        raw_scanlines = b"".join(chunks)

    def _png_chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag)
        crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    idat = zlib.compress(raw_scanlines, int(level))
    if len(idat) > 15 * 1024 * 1024 and level < 6:
        idat = zlib.compress(raw_scanlines, 6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


# ---------------------------------------------------------------------------
# Pure NumPy (with Pure-Python Fallback) Paint Buffer & Stroke Undo Ring
# ---------------------------------------------------------------------------

@dataclass
class _TileUndoEntry:
    stroke_id: str
    rect_x: int
    rect_y: int
    rect_w: int
    rect_h: int
    before_rgba8: bytes
    after_rgba8: bytes


class PaintCanvasBuffer:
    """
    Deterministic RGBA paint surface with vectorized NumPy radial dab stamping
    and stroke-level dirty-tile undo/redo ring buffer (standalone unit-testable!).
    """

    MAX_UNDO_STROKES = 32

    def __init__(self, width: int, height: int, fill_rgba: tuple[float, float, float, float] = (0.78, 0.80, 0.84, 1.0)) -> None:
        self.width = int(width)
        self.height = int(height)
        self._undo_stack: list[_TileUndoEntry] = []
        self._redo_stack: list[_TileUndoEntry] = []
        self._active_stroke_id: str = ""
        self._stroke_snapshot: bytes = b""
        self._stroke_bbox: list[int] | None = None  # [x0, y0, x1, y1]
        self._smear_color: tuple[float, float, float, float] = fill_rgba

        if HAS_NUMPY:
            self.pixels = np.empty((self.height, self.width, 4), dtype=np.float32)
            self.pixels[:, :, 0] = fill_rgba[0]
            self.pixels[:, :, 1] = fill_rgba[1]
            self.pixels[:, :, 2] = fill_rgba[2]
            self.pixels[:, :, 3] = fill_rgba[3]
        else:
            self.pixels = [float(c) for _ in range(self.width * self.height) for c in fill_rgba]

    def load_from_blender_image(self, img: Any) -> None:
        w, h = int(img.size[0]), int(img.size[1])
        self.width, self.height = w, h
        if HAS_NUMPY:
            flat = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(flat)
            # Blender img.pixels is bottom-up; PaintCanvasBuffer is top-down (Godot UV space)
            self.pixels = np.flipud(flat.reshape((h, w, 4))).copy()
        else:
            raw = list(img.pixels[:])
            row_stride = w * 4
            flipped: list[float] = []
            for y in range(h - 1, -1, -1):
                flipped.extend(raw[y * row_stride : (y + 1) * row_stride])
            self.pixels = flipped

    def write_to_blender_image(self, img: Any, pack: bool = True) -> None:
        if HAS_NUMPY:
            # Flip top-down PaintCanvasBuffer back to Blender bottom-up img.pixels layout
            img.pixels.foreach_set(np.ascontiguousarray(np.flipud(self.pixels)).reshape(-1))
        else:
            row_stride = self.width * 4
            flipped: list[float] = []
            for y in range(self.height - 1, -1, -1):
                flipped.extend(self.pixels[y * row_stride : (y + 1) * row_stride])
            img.pixels.foreach_set(flipped)
        img.update()
        if pack:
            try:
                img.pack()
            except Exception as exc:
                logger.warning("Failed to pack Blender image '%s': %s", getattr(img, "name", "?"), exc)

    def extract_rgba8_rect(self, rx: int, ry: int, rw: int, rh: int) -> bytes:
        """Extract top-down RGBA8 bytes for Godot Image.create_from_data (flips Blender bottom-up Y)."""
        rx = max(0, min(self.width - 1, rx))
        ry = max(0, min(self.height - 1, ry))
        rw = max(1, min(self.width - rx, rw))
        rh = max(1, min(self.height - ry, rh))
        if HAS_NUMPY:
            sub = np.clip(self.pixels[ry : ry + rh, rx : rx + rw, :] * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)
            return sub.tobytes()
        buf = bytearray(rw * rh * 4)
        p = self.pixels
        idx = 0
        for y in range(ry, ry + rh):
            row_base = y * self.width * 4
            for x in range(rx, rx + rw):
                o = row_base + x * 4
                buf[idx] = max(0, min(255, int(p[o] * 255.0 + 0.5)))
                buf[idx + 1] = max(0, min(255, int(p[o + 1] * 255.0 + 0.5)))
                buf[idx + 2] = max(0, min(255, int(p[o + 2] * 255.0 + 0.5)))
                buf[idx + 3] = max(0, min(255, int(p[o + 3] * 255.0 + 0.5)))
                idx += 4
        return bytes(buf)

    def restore_rgba8_rect(self, rx: int, ry: int, rw: int, rh: int, rgba8: bytes) -> None:
        if HAS_NUMPY:
            arr = np.frombuffer(rgba8, dtype=np.uint8).reshape((rh, rw, 4)).astype(np.float32) / 255.0
            self.pixels[ry : ry + rh, rx : rx + rw, :] = arr
        else:
            p = self.pixels
            idx = 0
            for y in range(ry, ry + rh):
                row_base = y * self.width * 4
                for x in range(rx, rx + rw):
                    o = row_base + x * 4
                    p[o] = rgba8[idx] / 255.0
                    p[o + 1] = rgba8[idx + 1] / 255.0
                    p[o + 2] = rgba8[idx + 2] / 255.0
                    p[o + 3] = rgba8[idx + 3] / 255.0
                    idx += 4

    def _begin_stroke_if_needed(self, stroke_id: str) -> None:
        if stroke_id and stroke_id != self._active_stroke_id:
            if self._active_stroke_id and self._stroke_bbox is not None:
                self._commit_active_stroke()
            self._active_stroke_id = stroke_id
            self._stroke_snapshot = self.extract_rgba8_rect(0, 0, self.width, self.height)
            self._stroke_bbox = None

    def _expand_stroke_bbox(self, x0: int, y0: int, x1: int, y1: int) -> None:
        if self._stroke_bbox is None:
            self._stroke_bbox = [x0, y0, x1, y1]
        else:
            self._stroke_bbox[0] = min(self._stroke_bbox[0], x0)
            self._stroke_bbox[1] = min(self._stroke_bbox[1], y0)
            self._stroke_bbox[2] = max(self._stroke_bbox[2], x1)
            self._stroke_bbox[3] = max(self._stroke_bbox[3], y1)

    def _commit_active_stroke(self) -> None:
        if not self._active_stroke_id or self._stroke_bbox is None or not self._stroke_snapshot:
            self._active_stroke_id = ""
            self._stroke_bbox = None
            self._stroke_snapshot = b""
            return
        x0, y0, x1, y1 = self._stroke_bbox
        rw = max(1, x1 - x0)
        rh = max(1, y1 - y0)
        # Slice pre-stroke snapshot down to the compact dirty tile bounding box!
        if HAS_NUMPY:
            snap_full = np.frombuffer(self._stroke_snapshot, dtype=np.uint8).reshape((self.height, self.width, 4))
            before_tile = snap_full[y0 : y0 + rh, x0 : x0 + rw, :].tobytes()
        else:
            before_buf = bytearray(rw * rh * 4)
            row_stride = self.width * 4
            dst = 0
            for yy in range(y0, y0 + rh):
                s0 = yy * row_stride + x0 * 4
                s1 = s0 + rw * 4
                before_buf[dst : dst + rw * 4] = self._stroke_snapshot[s0:s1]
                dst += rw * 4
            before_tile = bytes(before_buf)
        after_tile = self.extract_rgba8_rect(x0, y0, rw, rh)
        self._undo_stack.append(_TileUndoEntry(self._active_stroke_id, x0, y0, rw, rh, before_tile, after_tile))
        if len(self._undo_stack) > self.MAX_UNDO_STROKES:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        self._active_stroke_id = ""
        self._stroke_bbox = None
        self._stroke_snapshot = b""

    def apply_dabs(self, dabs: list[dict[str, Any]], stroke_id: str = "", is_end: bool = False) -> tuple[int, int, int, int, bytes] | None:
        """Stamp one or more radial dabs onto the RGBA buffer and return the dirty tile rect + RGBA8 bytes."""
        if stroke_id:
            self._begin_stroke_if_needed(stroke_id)

        bx0, by0 = self.width, self.height
        bx1, by1 = 0, 0
        touched = False

        for dab in dabs:
            u = float(dab.get("u", 0.5))
            v = float(dab.get("v", 0.5))
            # Support Godot top-left UV (v_godot = 1 - v_blender) or direct UV: store consistently in top-down buffer
            cx = u * float(self.width)
            cy = v * float(self.height)
            rad_px = max(1.5, float(dab.get("radius_uv", 0.03)) * float(max(self.width, self.height)))
            strength = max(0.01, min(1.0, float(dab.get("strength", 0.8))))
            hardness = max(0.05, min(0.99, float(dab.get("hardness", 0.65))))
            raw_mode = str(dab.get("blend_mode", "draw")).strip().lower().replace("-", "_").replace(" ", "_")
            mode = {
                "erase_alpha": "erase",
                "erase": "erase",
                "eraser": "erase",
                "mix": "draw",
                "draw": "draw",
                "soften": "soften",
                "blur": "soften",
                "smear": "smear",
            }.get(raw_mode, raw_mode)
            col = dab.get("rgba") or [1.0, 0.4, 0.1, 1.0]
            r_c = float(col[0])
            g_c = float(col[1])
            b_c = float(col[2])
            a_c = float(col[3]) if len(col) > 3 else 1.0

            x0 = max(0, int(math.floor(cx - rad_px - 1.0)))
            y0 = max(0, int(math.floor(cy - rad_px - 1.0)))
            x1 = min(self.width, int(math.ceil(cx + rad_px + 1.0)))
            y1 = min(self.height, int(math.ceil(cy + rad_px + 1.0)))
            if x1 <= x0 or y1 <= y0:
                continue

            touched = True
            bx0 = min(bx0, x0)
            by0 = min(by0, y0)
            bx1 = max(bx1, x1)
            by1 = max(by1, y1)

            if HAS_NUMPY:
                ys = np.arange(y0, y1, dtype=np.float32)[:, None] + 0.5
                xs = np.arange(x0, x1, dtype=np.float32)[None, :] + 0.5
                dist = np.sqrt((xs - cx) ** 2 + (ys - cy) ** 2) / rad_px
                inner = hardness
                denom = max(1e-4, 1.0 - inner)
                t = np.clip((1.0 - dist) / denom, 0.0, 1.0)
                alpha = (t * t * (3.0 - 2.0 * t)) * strength
                alpha = np.where(dist <= 1.0, alpha, 0.0).astype(np.float32)

                region = self.pixels[y0:y1, x0:x1, :]
                a3 = alpha[:, :, None]

                if mode == "erase":
                    region[:, :, 3] = np.clip(region[:, :, 3] * (1.0 - alpha), 0.0, 1.0)
                elif mode == "soften":
                    avg = region.mean(axis=(0, 1), keepdims=True)
                    region[:, :, :3] = region[:, :, :3] * (1.0 - a3) + avg[:, :, :3] * a3
                elif mode == "smear":
                    # Sample current center pixel and blend previous smear color forward
                    sc_x = max(0, min(self.width - 1, int(cx)))
                    sc_y = max(0, min(self.height - 1, int(cy)))
                    picked = tuple(float(x) for x in self.pixels[sc_y, sc_x, :])
                    src_col = np.array(self._smear_color[:3], dtype=np.float32)[None, None, :]
                    region[:, :, :3] = region[:, :, :3] * (1.0 - a3) + src_col * a3
                    self._smear_color = (
                        self._smear_color[0] * 0.65 + picked[0] * 0.35,
                        self._smear_color[1] * 0.65 + picked[1] * 0.35,
                        self._smear_color[2] * 0.65 + picked[2] * 0.35,
                        1.0,
                    )
                else:
                    src = np.array([r_c, g_c, b_c], dtype=np.float32)[None, None, :]
                    region[:, :, :3] = region[:, :, :3] * (1.0 - a3) + src * a3
                    region[:, :, 3] = np.clip(region[:, :, 3] + alpha * a_c * (1.0 - region[:, :, 3]), 0.0, 1.0)
            else:
                p = self.pixels
                denom = max(1e-4, 1.0 - hardness)
                for py in range(y0, y1):
                    dy = (py + 0.5) - cy
                    row_o = py * self.width * 4
                    for px in range(x0, x1):
                        dx = (px + 0.5) - cx
                        dist = math.sqrt(dx * dx + dy * dy) / rad_px
                        if dist > 1.0:
                            continue
                        t = max(0.0, min(1.0, (1.0 - dist) / denom))
                        a = (t * t * (3.0 - 2.0 * t)) * strength
                        o = row_o + px * 4
                        if mode == "erase":
                            p[o + 3] = max(0.0, p[o + 3] * (1.0 - a))
                        elif mode == "soften":
                            # Compute mean on first pass before mutating pixels in pure-Python fallback
                            break
                        elif mode == "smear":
                            break
                        else:
                            inv = 1.0 - a
                            p[o] = p[o] * inv + r_c * a
                            p[o + 1] = p[o + 1] * inv + g_c * a
                            p[o + 2] = p[o + 2] * inv + b_c * a
                            p[o + 3] = min(1.0, p[o + 3] + a * a_c * (1.0 - p[o + 3]))
                    else:
                        continue
                    break
                if mode == "soften":
                    total_r = total_g = total_b = 0.0
                    cnt = max(1, (y1 - y0) * (x1 - x0))
                    for py in range(y0, y1):
                        row_o = py * self.width * 4
                        for px in range(x0, x1):
                            o = row_o + px * 4
                            total_r += p[o]
                            total_g += p[o + 1]
                            total_b += p[o + 2]
                    avg_r, avg_g, avg_b = total_r / cnt, total_g / cnt, total_b / cnt
                    for py in range(y0, y1):
                        dy = (py + 0.5) - cy
                        row_o = py * self.width * 4
                        for px in range(x0, x1):
                            dx = (px + 0.5) - cx
                            dist = math.sqrt(dx * dx + dy * dy) / rad_px
                            if dist > 1.0:
                                continue
                            t = max(0.0, min(1.0, (1.0 - dist) / denom))
                            a = (t * t * (3.0 - 2.0 * t)) * strength
                            inv = 1.0 - a
                            o = row_o + px * 4
                            p[o] = p[o] * inv + avg_r * a
                            p[o + 1] = p[o + 1] * inv + avg_g * a
                            p[o + 2] = p[o + 2] * inv + avg_b * a
                elif mode == "smear":
                    sc_x = max(0, min(self.width - 1, int(cx)))
                    sc_y = max(0, min(self.height - 1, int(cy)))
                    so = (sc_y * self.width + sc_x) * 4
                    picked = (p[so], p[so + 1], p[so + 2], p[so + 3])
                    sr, sg, sb = self._smear_color[:3]
                    for py in range(y0, y1):
                        dy = (py + 0.5) - cy
                        row_o = py * self.width * 4
                        for px in range(x0, x1):
                            dx = (px + 0.5) - cx
                            dist = math.sqrt(dx * dx + dy * dy) / rad_px
                            if dist > 1.0:
                                continue
                            t = max(0.0, min(1.0, (1.0 - dist) / denom))
                            a = (t * t * (3.0 - 2.0 * t)) * strength
                            inv = 1.0 - a
                            o = row_o + px * 4
                            p[o] = p[o] * inv + sr * a
                            p[o + 1] = p[o + 1] * inv + sg * a
                            p[o + 2] = p[o + 2] * inv + sb * a
                    self._smear_color = (
                        self._smear_color[0] * 0.65 + picked[0] * 0.35,
                        self._smear_color[1] * 0.65 + picked[1] * 0.35,
                        self._smear_color[2] * 0.65 + picked[2] * 0.35,
                        1.0,
                    )

        if touched:
            self._expand_stroke_bbox(bx0, by0, bx1, by1)
        if is_end and stroke_id:
            self._commit_active_stroke()

        if not touched:
            return None
        rw = max(1, bx1 - bx0)
        rh = max(1, by1 - by0)
        return bx0, by0, rw, rh, self.extract_rgba8_rect(bx0, by0, rw, rh)

    def flood_fill(self, rgba: tuple[float, float, float, float], stroke_id: str) -> tuple[int, int, int, int, bytes]:
        self._begin_stroke_if_needed(stroke_id)
        if HAS_NUMPY:
            self.pixels[:, :, 0] = rgba[0]
            self.pixels[:, :, 1] = rgba[1]
            self.pixels[:, :, 2] = rgba[2]
            self.pixels[:, :, 3] = rgba[3]
        else:
            self.pixels = [float(c) for _ in range(self.width * self.height) for c in rgba]
        self._expand_stroke_bbox(0, 0, self.width, self.height)
        self._commit_active_stroke()
        return 0, 0, self.width, self.height, self.extract_rgba8_rect(0, 0, self.width, self.height)

    def undo_stroke(self) -> tuple[int, int, int, int, bytes] | None:
        if self._active_stroke_id and self._stroke_bbox is not None:
            self._commit_active_stroke()
        if not self._undo_stack:
            return None
        entry = self._undo_stack.pop()
        self.restore_rgba8_rect(entry.rect_x, entry.rect_y, entry.rect_w, entry.rect_h, entry.before_rgba8)
        self._redo_stack.append(entry)
        return entry.rect_x, entry.rect_y, entry.rect_w, entry.rect_h, entry.before_rgba8

    def redo_stroke(self) -> tuple[int, int, int, int, bytes] | None:
        if not self._redo_stack:
            return None
        entry = self._redo_stack.pop()
        self.restore_rgba8_rect(entry.rect_x, entry.rect_y, entry.rect_w, entry.rect_h, entry.after_rgba8)
        self._undo_stack.append(entry)
        return entry.rect_x, entry.rect_y, entry.rect_w, entry.rect_h, entry.after_rgba8


# ---------------------------------------------------------------------------
# UV Mapping, 3D Texture Paint & Vertex Weight Paint Blender 5.3 Handler
# ---------------------------------------------------------------------------

class UVPaintOpsHandler:
    """Manages UV seams/unwrapping, NumPy 3D Texture Painting & Vertex Weight Painting."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self._canvases: dict[str, PaintCanvasBuffer] = {}  # image_name -> PaintCanvasBuffer
        self._checker_backup: dict[str, Any] = {}  # obj_name -> previous image datablock
        self._active_weight_group: dict[str, str] = {}  # obj_name -> vertex group name

    # ------------------------------------------------------------------
    # Active Weight Data Helper (for SBTP SBTP_HAS_WEIGHTS = 0x02)
    # ------------------------------------------------------------------

    def get_active_weights_u8(self, obj: Any) -> list[int] | None:
        """Return compact uint8 (0..255) normalized active vertex-group weights for SBTP."""
        if obj is None or obj.type != "MESH" or obj.data is None:
            return None
        gname = self._active_weight_group.get(obj.name, "")
        vg = obj.vertex_groups.get(gname) if gname else (obj.vertex_groups.active if obj.vertex_groups else None)
        if vg is None:
            return None
        vg_idx = vg.index
        out: list[int] = []
        for v in obj.data.vertices:
            w = 0.0
            for g in v.groups:
                if g.group == vg_idx:
                    w = float(g.weight)
                    break
            out.append(max(0, min(255, int(round(w * 255.0)))))
        return out

    # ------------------------------------------------------------------
    # Section 5.1: UV Seams, Unwrap, Pack Islands, Checker & Layout
    # ------------------------------------------------------------------

    def op_uv_mark_seam(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "uv_mark_seam", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        clear = bool(params.get("clear", False))

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            _, edges, _ = self.engine._resolve_bmesh_targets(obj, bm, "edge", params)
            if not edges:
                return OpResult(False, "uv_mark_seam", object_id, "Select at least 1 edge to mark/clear seam", self.engine.revision, [], [])
            self.engine._push_undo()
            for e in edges:
                e.seam = not clear
            bm.to_mesh(obj.data)
            obj.data.update()
            cnt = len(edges)
        finally:
            bm.free()

        self.engine.revision += 1
        return OpResult(
            True,
            "uv_mark_seam",
            obj.name,
            f"{'Cleared' if clear else 'Marked'} UV seam on {cnt} edge(s)",
            self.engine.revision,
            [],
            [],
            topology_objects=[obj.name],
        )

    def op_uv_unwrap(self, object_id: str, params: dict[str, Any]) -> Any:
        """Unwrap mesh UVs cleanly without relying on fragile 3D viewport area context."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "uv_unwrap", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])

        method = str(params.get("method", "SMART")).upper()
        margin = max(0.0, min(0.2, float(params.get("margin", 0.02))))
        self.engine._push_undo()

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            uv_layer = bm.loops.layers.uv.verify()
            bm.faces.ensure_lookup_table()

            # Compute deterministic box/spherical/cylindrical/seam-island projection cleanly in BMesh
            if method == "SPHERE":
                for f in bm.faces:
                    for loop in f.loops:
                        co = loop.vert.co
                        r = max(1e-6, co.length)
                        u = 0.5 + math.atan2(co.y, co.x) / (2.0 * math.pi)
                        v = 0.5 + math.asin(max(-1.0, min(1.0, co.z / r))) / math.pi
                        loop[uv_layer].uv = (u, v)
            elif method == "CYLINDER":
                zs = [v.co.z for v in bm.verts] or [0.0, 1.0]
                zmin, zmax = min(zs), max(zs)
                zspan = max(1e-5, zmax - zmin)
                for f in bm.faces:
                    for loop in f.loops:
                        co = loop.vert.co
                        u = 0.5 + math.atan2(co.y, co.x) / (2.0 * math.pi)
                        v = (co.z - zmin) / zspan
                        loop[uv_layer].uv = (u, v)
            elif method == "CUBE":
                for f in bm.faces:
                    n = f.normal
                    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
                    for loop in f.loops:
                        co = loop.vert.co
                        if az >= ax and az >= ay:
                            loop[uv_layer].uv = (co.x * 0.5 + 0.5, co.y * 0.5 + 0.5)
                        elif ax >= ay:
                            loop[uv_layer].uv = (co.y * 0.5 + 0.5, co.z * 0.5 + 0.5)
                        else:
                            loop[uv_layer].uv = (co.x * 0.5 + 0.5, co.z * 0.5 + 0.5)
            else:
                # ANGLE_BASED / CONFORMAL / SMART: partition connected islands across seams (or sharp angles for SMART)
                islands = self._partition_uv_islands(bm, split_angle_deg=66.0 if method == "SMART" else 180.0)
                self._project_and_pack_islands(islands, uv_layer, margin=margin)

            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        layout_evt = self._build_uv_layout_event(obj)
        self.engine.revision += 1
        return OpResult(
            True,
            "uv_unwrap",
            obj.name,
            f"UV Unwrapped '{obj.name}' ({method})",
            self.engine.revision,
            [obj.name],
            [],
            extra_events=[layout_evt],
        )

    def op_uv_pack_islands(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "uv_pack_islands", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        margin = max(0.002, min(0.15, float(params.get("margin", 0.02))))
        rotate = bool(params.get("rotate", True))
        self.engine._push_undo()

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            uv_layer = bm.loops.layers.uv.verify()
            islands = self._partition_uv_islands(bm, split_angle_deg=180.0)
            self._pack_existing_uv_islands(islands, uv_layer, margin=margin, allow_rotate=rotate)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        layout_evt = self._build_uv_layout_event(obj)
        self.engine.revision += 1
        return OpResult(
            True,
            "uv_pack_islands",
            obj.name,
            f"Packed {len(islands)} UV island(s) on '{obj.name}'",
            self.engine.revision,
            [obj.name],
            [],
            extra_events=[layout_evt],
        )

    def op_uv_checker_toggle(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "uv_checker_toggle", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])

        enabled = bool(params.get("enabled", True))
        res = max(256, min(2048, int(params.get("resolution", 512))))
        grid_type = str(params.get("grid_type", "COLOR_GRID")).upper()
        if grid_type not in ("UV_GRID", "COLOR_GRID"):
            grid_type = "COLOR_GRID"
        mat = self.engine._ensure_material(obj)
        tex_node = self._ensure_image_texture_node(mat)
        old_name = tex_node.image.name if tex_node.image is not None else ""

        if not enabled:
            prev_img = self._checker_backup.pop(obj.name, None)
            if prev_img is not None:
                tex_node.image = prev_img
                self._purge_if_orphan_image(old_name, keep_name=prev_img.name)
                return self._emit_full_texture_result("uv_checker_toggle", obj, prev_img, "Disabled UV Checker")
            # No prior image: detach the generated UV checker so Base Color returns cleanly
            if tex_node.image is not None and tex_node.image.name.startswith("SB_UVChecker_"):
                tex_node.image = None
                nt = getattr(mat, "node_tree", None)
                if nt is not None:
                    for link in list(nt.links):
                        if link.from_node == tex_node:
                            nt.links.remove(link)
                self._purge_if_orphan_image(old_name)
            self.engine.revision += 1
            return OpResult(True, "uv_checker_toggle", obj.name, "Disabled UV Checker", self.engine.revision, [obj.name], [])

        if tex_node.image is not None and not tex_node.image.name.startswith("SB_UVChecker_"):
            prev_backed = self._checker_backup.get(obj.name)
            self._checker_backup[obj.name] = tex_node.image
            if prev_backed is not None and prev_backed != tex_node.image:
                self._purge_if_orphan_image(prev_backed.name, keep_name=tex_node.image.name)

        chk_name = f"SB_UVChecker_{grid_type}_{res}"
        chk_img = bpy.data.images.get(chk_name)
        if chk_img is None:
            chk_img = bpy.data.images.new(name=chk_name, width=res, height=res, alpha=True)
        chk_img.generated_type = grid_type
        tex_node.image = chk_img
        self._purge_if_orphan_image(old_name, keep_name=chk_img.name)
        label = "UV-Grid" if grid_type == "UV_GRID" else "Color-Grid"
        res_out = self._emit_full_texture_result("uv_checker_toggle", obj, chk_img, f"Enabled {res}px {label} UV Checker")
        res_out.extra_events.append(self._build_uv_layout_event(obj))
        return res_out

    def op_uv_set_image_props(self, object_id: str, params: dict[str, Any]) -> Any:
        """Update UV Editor N-panel Image properties (type, size, float buffer, color space, view as render)."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "uv_set_image_props", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])

        mat = self.engine._ensure_material(obj)
        tex_node = self._ensure_image_texture_node(mat)
        cur_img = tex_node.image

        gen_type_raw = params.get("generated_type")
        gen_type = str(gen_type_raw).upper() if gen_type_raw is not None else (str(getattr(cur_img, "generated_type", "BLANK")) if cur_img is not None else "BLANK")
        if gen_type not in ("BLANK", "UV_GRID", "COLOR_GRID"):
            gen_type = "BLANK"

        try:
            cur_w = int(cur_img.size[0]) if cur_img is not None and int(cur_img.size[0]) > 0 else 1024
            cur_h = int(cur_img.size[1]) if cur_img is not None and int(cur_img.size[1]) > 0 else 1024
            width = max(256, min(2048, int(params.get("width", cur_w))))
            height = max(256, min(2048, int(params.get("height", cur_h))))
        except (TypeError, ValueError):
            return OpResult(False, "uv_set_image_props", object_id, "Invalid image width/height", self.engine.revision, [], [])

        use_float = bool(params.get("use_generated_float", getattr(cur_img, "use_generated_float", False) if cur_img is not None else False))
        old_name = cur_img.name if cur_img is not None else ""

        need_new = (
            cur_img is None
            or int(cur_img.size[0]) != width
            or int(cur_img.size[1]) != height
            or bool(getattr(cur_img, "is_float", False)) != use_float
            or (gen_type in ("UV_GRID", "COLOR_GRID") and str(getattr(cur_img, "generated_type", "")) != gen_type)
            or (gen_type == "BLANK" and cur_img.name.startswith("SB_UVChecker_"))
        )

        img = cur_img
        if need_new:
            if gen_type in ("UV_GRID", "COLOR_GRID"):
                iname = f"SB_UVChecker_{gen_type}_{width}x{height}"
                img = bpy.data.images.get(iname)
                if img is None:
                    img = bpy.data.images.new(name=iname, width=width, height=height, alpha=True, float_buffer=use_float)
                img.generated_type = gen_type
                canvas = PaintCanvasBuffer(int(img.size[0]), int(img.size[1]))
                canvas.load_from_blender_image(img)
                self._canvases[img.name] = canvas
            else:
                iname = f"Paint_{obj.name}_{width}x{height}"
                existing = bpy.data.images.get(iname)
                if existing is not None and (int(existing.size[0]) != width or int(existing.size[1]) != height):
                    if tex_node.image == existing:
                        tex_node.image = None
                    if getattr(existing, "users", 1) == 0:
                        self._canvases.pop(iname, None)
                        bpy.data.images.remove(existing)
                    existing = None
                img = existing or bpy.data.images.new(name=iname, width=width, height=height, alpha=True, float_buffer=use_float)
                if img.name not in self._canvases:
                    canvas = PaintCanvasBuffer(width, height, fill_rgba=(0.78, 0.80, 0.84, 1.0))
                    canvas.write_to_blender_image(img)
                    self._canvases[img.name] = canvas
            tex_node.image = img
            self._purge_if_orphan_image(old_name, keep_name=img.name)

        if img is not None:
            if "color_space" in params and params["color_space"]:
                try:
                    img.colorspace_settings.name = str(params["color_space"])
                except Exception:
                    pass
            if "use_view_as_render" in params:
                try:
                    img.use_view_as_render = bool(params["use_view_as_render"])
                except Exception:
                    pass
            if gen_type in ("UV_GRID", "COLOR_GRID"):
                try:
                    img.generated_type = gen_type
                except Exception:
                    pass

        res_out = self._emit_full_texture_result(
            "uv_set_image_props",
            obj,
            img,
            f"Updated UV Image '{img.name}' ({width}x{height}, {gen_type})",
        )
        res_out.extra_events.append(self._build_uv_layout_event(obj))
        return res_out

    def _purge_if_orphan_image(self, img_name: str, keep_name: str = "") -> None:
        """Remove displaced paint/checker images once their Blender user count reaches 0."""
        if not img_name or img_name == keep_name:
            return
        im = bpy.data.images.get(img_name)
        if im is None or getattr(im, "users", 1) > 0:
            return
        if any(v == im for v in self._checker_backup.values()):
            return
        self._canvases.pop(img_name, None)
        try:
            bpy.data.images.remove(im)
        except Exception:
            pass

    def op_uv_get_layout(self, object_id: str, _params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "uv_get_layout", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        return OpResult(
            True,
            "uv_get_layout",
            obj.name,
            f"Streamed UV layout for '{obj.name}'",
            self.engine.revision,
            [],
            [],
            extra_events=[self._build_uv_layout_event(obj)],
        )

    @staticmethod
    def _compute_uv_islands_and_pins(obj: Any) -> tuple[list[dict[str, Any]], list[list[float]], list[list[float]]]:
        """Group connected UV faces into islands and collect pinned UV vertices (Blender 5.3 pin_ensure API)."""
        islands: list[dict[str, Any]] = []
        flat_edges: list[list[float]] = []
        pinned_pts: list[list[float]] = []
        if obj is None or obj.type != "MESH" or obj.data is None:
            return islands, flat_edges, pinned_pts
        mesh = obj.data
        uv_layer = mesh.uv_layers.active
        if uv_layer is None:
            return islands, flat_edges, pinned_pts

        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            bm.faces.ensure_lookup_table()
            bm.verts.ensure_lookup_table()
            bm_uv = bm.loops.layers.uv.verify()

            vert_uvs: dict[int, list[tuple[int, float, float]]] = {}
            for f in bm.faces:
                fi = f.index
                for loop in f.loops:
                    uv = loop[bm_uv].uv
                    vert_uvs.setdefault(loop.vert.index, []).append((fi, float(uv[0]), float(uv[1])))

            face_count = len(bm.faces)
            parent = list(range(face_count))

            def _find(x: int) -> int:
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x

            eps = 1e-4
            for entries in vert_uvs.values():
                n = len(entries)
                for i in range(n):
                    fi_a, ua, va = entries[i]
                    for j in range(i + 1, n):
                        fi_b, ub, vb = entries[j]
                        if fi_a != fi_b and abs(ua - ub) <= eps and abs(va - vb) <= eps:
                            ra, rb = _find(fi_a), _find(fi_b)
                            if ra != rb:
                                parent[rb] = ra

            root_to_id: dict[int, int] = {}
            island_faces: dict[int, list[int]] = {}
            island_uv_sum: dict[int, list[float]] = {}
            island_uv_cnt: dict[int, int] = {}
            island_edges: dict[int, list[list[float]]] = {}
            edge_cap = 4096

            for f in bm.faces:
                r = _find(f.index)
                if r not in root_to_id:
                    root_to_id[r] = len(root_to_id)
                iid = root_to_id[r]
                island_faces.setdefault(iid, []).append(f.index)
                acc = island_uv_sum.setdefault(iid, [0.0, 0.0])
                cnt = island_uv_cnt.get(iid, 0)
                elist = island_edges.setdefault(iid, [])
                for loop in f.loops:
                    uv0 = loop[bm_uv].uv
                    uv1 = loop.link_loop_next[bm_uv].uv
                    u0, v0 = float(uv0[0]), float(uv0[1])
                    u1, v1 = float(uv1[0]), float(uv1[1])
                    acc[0] += u0
                    acc[1] += v0
                    cnt += 1
                    if len(flat_edges) < edge_cap:
                        e_row = [round(u0, 4), round(1.0 - v0, 4), round(u1, 4), round(1.0 - v1, 4)]
                        elist.append(e_row)
                        flat_edges.append(e_row)
                island_uv_cnt[iid] = cnt

            for iid in sorted(island_faces.keys()):
                cnt = max(1, island_uv_cnt.get(iid, 1))
                acc = island_uv_sum[iid]
                islands.append({
                    "id": int(iid),
                    "face_indices": sorted(island_faces[iid]),
                    "center": [round(acc[0] / cnt, 4), round(1.0 - (acc[1] / cnt), 4)],
                    "edges": island_edges.get(iid, []),
                })

            pin_attr = uv_layer.pin_ensure()
            pin_data = pin_attr.data if hasattr(pin_attr, "data") else pin_attr
            seen_pins: set[tuple[int, int]] = set()
            for poly in mesh.polygons:
                for li in poly.loop_indices:
                    if li < len(pin_data) and bool(pin_data[li].value):
                        uv = uv_layer.uv[li].vector
                        key = (int(round(float(uv[0]) / eps)), int(round(float(uv[1]) / eps)))
                        if key not in seen_pins:
                            seen_pins.add(key)
                            pinned_pts.append([round(float(uv[0]), 4), round(1.0 - float(uv[1]), 4)])
        finally:
            bm.free()

        return islands, flat_edges, pinned_pts

    def op_uv_transform_islands(self, object_id: str, params: dict[str, Any]) -> Any:
        """Translate, rotate, and/or scale selected UV islands headlessly (respecting pinned UV corners)."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data is None:
            return OpResult(False, "uv_transform_islands", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        raw_ids = params.get("island_ids", [0])
        try:
            island_ids = [int(x) for x in raw_ids] if raw_ids else [0]
        except (TypeError, ValueError):
            island_ids = [0]
        delta = params.get("delta_uv", [0.0, 0.0]) or [0.0, 0.0]
        du = float(delta[0]) if len(delta) >= 1 else 0.0
        dv_blender = -(float(delta[1]) if len(delta) >= 2 else 0.0)
        rot_deg = float(params.get("rot_deg", 0.0) or 0.0)
        scale = float(params.get("scale", 1.0) or 1.0)
        move_pinned = bool(params.get("move_pinned", False))

        islands, _flat, _pins = self._compute_uv_islands_and_pins(obj)
        target = {isl["id"]: isl for isl in islands if isl["id"] in island_ids}
        if not target:
            return OpResult(False, "uv_transform_islands", object_id, f"Island ids {island_ids} not found", self.engine.revision, [], [])

        uv_layer = obj.data.uv_layers.active
        pin_attr = uv_layer.pin_ensure()
        pin_data = pin_attr.data if hasattr(pin_attr, "data") else pin_attr
        self.engine._record_drag_undo("uv_transform_islands", obj.name, bool(params.get("record_undo", True)))

        rad = math.radians(rot_deg)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        for isl in target.values():
            cu = float(isl["center"][0])
            cv = 1.0 - float(isl["center"][1])
            for fi in isl["face_indices"]:
                if fi < 0 or fi >= len(obj.data.polygons):
                    continue
                for li in obj.data.polygons[fi].loop_indices:
                    if not move_pinned and li < len(pin_data) and bool(pin_data[li].value):
                        continue
                    uv = uv_layer.uv[li].vector
                    lu = (float(uv[0]) - cu) * scale
                    lv = (float(uv[1]) - cv) * scale
                    ru = lu * cos_r - lv * sin_r
                    rv = lu * sin_r + lv * cos_r
                    uv_layer.uv[li].vector = (cu + ru + du, cv + rv + dv_blender)

        obj.data.update()
        self.engine.revision += 1
        return OpResult(
            True,
            "uv_transform_islands",
            obj.name,
            f"Transformed {len(target)} UV island(s) on '{obj.name}'",
            self.engine.revision,
            [obj.name],
            [],
            extra_events=[self._build_uv_layout_event(obj)],
        )

    def op_uv_pin(self, object_id: str, params: dict[str, Any]) -> Any:
        """Pin, unpin, or invert UV pin state on target UV islands via Blender 5.3 uv_layer.pin_ensure()."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data is None:
            return OpResult(False, "uv_pin", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        uv_layer = obj.data.uv_layers.active
        if uv_layer is None:
            uv_layer = obj.data.uv_layers.new(name="UVMap")
        raw_ids = params.get("island_ids", [])
        island_ids = [int(x) for x in raw_ids] if raw_ids else []
        clear = bool(params.get("clear", False))
        invert = bool(params.get("invert", False))

        target_faces: set[int] | None = None
        if island_ids:
            islands, _flat, _pins = self._compute_uv_islands_and_pins(obj)
            target_faces = set()
            for isl in islands:
                if isl["id"] in island_ids:
                    target_faces.update(isl["face_indices"])

        self.engine._record_drag_undo("uv_pin", obj.name, bool(params.get("record_undo", True)))
        pin_attr = uv_layer.pin_ensure()
        pin_data = pin_attr.data if hasattr(pin_attr, "data") else pin_attr
        updated = 0
        for fi, poly in enumerate(obj.data.polygons):
            if target_faces is not None and fi not in target_faces:
                continue
            for li in poly.loop_indices:
                if li < len(pin_data):
                    if invert:
                        pin_data[li].value = not bool(pin_data[li].value)
                    else:
                        pin_data[li].value = not clear
                    updated += 1
        obj.data.update()
        self.engine.revision += 1
        verb = "Inverted" if invert else ("Unpinned" if clear else "Pinned")
        return OpResult(
            True,
            "uv_pin",
            obj.name,
            f"{verb} {updated} UV loop(s) on '{obj.name}'",
            self.engine.revision,
            [obj.name],
            [],
            extra_events=[self._build_uv_layout_event(obj)],
        )

    def op_uv_stitch(self, object_id: str, params: dict[str, Any]) -> Any:
        """Headless-safe proximity UV stitch across shared mesh vertices."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data is None:
            return OpResult(False, "uv_stitch", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        uv_layer = obj.data.uv_layers.active
        if uv_layer is None:
            return OpResult(False, "uv_stitch", object_id, "No active UV map", self.engine.revision, [], [])
        raw_ids = params.get("island_ids", [])
        island_ids = [int(x) for x in raw_ids] if raw_ids else []
        limit = max(0.001, float(params.get("limit", 0.12) or 0.12))
        use_limit = bool(params.get("use_limit", True))
        midpoint = bool(params.get("midpoint", True))

        target_faces: set[int] | None = None
        if island_ids:
            islands, _flat, _pins = self._compute_uv_islands_and_pins(obj)
            target_faces = set()
            for isl in islands:
                if isl["id"] in island_ids:
                    target_faces.update(isl["face_indices"])

        self.engine._record_drag_undo("uv_stitch", obj.name, bool(params.get("record_undo", True)))
        vert_loops: dict[int, list[tuple[int, int]]] = {}
        for fi, poly in enumerate(obj.data.polygons):
            for li in poly.loop_indices:
                vi = int(obj.data.loops[li].vertex_index)
                vert_loops.setdefault(vi, []).append((fi, li))

        stitched = 0
        lim_sq = limit * limit
        for v_entries in vert_loops.values():
            if len(v_entries) < 2:
                continue
            if target_faces is not None and not any(fi in target_faces for fi, _ in v_entries):
                continue
            coords = [(fi, li, float(uv_layer.uv[li].vector[0]), float(uv_layer.uv[li].vector[1])) for fi, li in v_entries]
            ref_u, ref_v = coords[0][2], coords[0][3]
            group = [c for c in coords if (not use_limit) or ((c[2] - ref_u) ** 2 + (c[3] - ref_v) ** 2 <= lim_sq)]
            if len(group) < 2:
                continue
            if midpoint:
                tu = sum(c[2] for c in group) / float(len(group))
                tv = sum(c[3] for c in group) / float(len(group))
            else:
                tu, tv = ref_u, ref_v
            changed = False
            for _, li, cu, cv in group:
                if abs(cu - tu) > 1e-5 or abs(cv - tv) > 1e-5:
                    uv_layer.uv[li].vector = (tu, tv)
                    changed = True
            if changed:
                stitched += 1

        obj.data.update()
        self.engine.revision += 1
        return OpResult(
            True,
            "uv_stitch",
            obj.name,
            f"Stitched {stitched} shared UV vertex group(s) on '{obj.name}'",
            self.engine.revision,
            [obj.name],
            [],
            extra_events=[self._build_uv_layout_event(obj)],
        )

    # ------------------------------------------------------------------
    # Section 5.2A: Direct NumPy 3D Texture Paint + SBTX Tile Streaming
    # ------------------------------------------------------------------

    def _ensure_image_texture_node(self, mat: Any) -> Any:
        nt = getattr(mat, "node_tree", None)
        if nt is None and hasattr(mat, "use_nodes"):
            mat.use_nodes = True
            nt = mat.node_tree
        bsdf = nt.nodes.get("Principled BSDF") or nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex_node = next((n for n in nt.nodes if n.type == "TEX_IMAGE"), None)
        if tex_node is None:
            tex_node = nt.nodes.new("ShaderNodeTexImage")
            tex_node.location = (-360.0, 220.0)
        # Link Base Color if not already linked to this image texture
        base_in = bsdf.inputs["Base Color"]
        if not any(l.from_node == tex_node for l in base_in.links):
            nt.links.new(tex_node.outputs["Color"], base_in)
        return tex_node

    def _ensure_paint_image_and_canvas(
        self, obj: Any, width: int = 1024, height: int = 1024, fill_rgba: tuple[float, float, float, float] = (0.78, 0.80, 0.84, 1.0)
    ) -> tuple[Any, PaintCanvasBuffer]:
        mat = self.engine._ensure_material(obj)
        tex_node = self._ensure_image_texture_node(mat)
        img = tex_node.image
        if img is None or img.name.startswith("SB_UVChecker_"):
            old_name = img.name if img is not None else ""
            backed = self._checker_backup.pop(obj.name, None)
            backed_name = backed.name if backed is not None else ""
            iname = f"Paint_{obj.name}"
            img = bpy.data.images.get(iname)
            if img is None:
                img = bpy.data.images.new(name=iname, width=width, height=height, alpha=True)
                canvas = PaintCanvasBuffer(width, height, fill_rgba=fill_rgba)
                canvas.write_to_blender_image(img)
                self._canvases[img.name] = canvas
            tex_node.image = img
            self._purge_if_orphan_image(old_name, keep_name=img.name)
            self._purge_if_orphan_image(backed_name, keep_name=img.name)

        canvas = self._canvases.get(img.name)
        if canvas is None:
            canvas = PaintCanvasBuffer(int(img.size[0]), int(img.size[1]))
            canvas.load_from_blender_image(img)
            self._canvases[img.name] = canvas
        return img, canvas

    def _sbtx_meta_event(self, object_id: str, ahash: int, image_name: str, width: int, height: int) -> dict[str, Any]:
        return {
            "type": "sbtx_meta",
            "asset_hash": ahash,
            "asset_hash_hex": f"{ahash:016x}",
            "object_id": object_id,
            "image_name": image_name,
            "width": width,
            "height": height,
            "kind": "texture",
        }

    def _pack_full_texture_sbtx(self, asset_hash: int, canvas: PaintCanvasBuffer) -> bytes:
        rgba8 = canvas.extract_rgba8_rect(0, 0, canvas.width, canvas.height)
        png_bytes = encode_rgba8_to_png(canvas.width, canvas.height, rgba8)
        return pack_sbtx_packet(
            SBTX_FLAG_FULL_TEXTURE,
            SBTX_ENC_PNG,
            asset_hash,
            0,
            0,
            canvas.width,
            canvas.height,
            png_bytes,
        )

    def _pack_tile_sbtx(self, asset_hash: int, rx: int, ry: int, rw: int, rh: int, rgba8: bytes) -> bytes:
        if len(rgba8) > 1024 * 1024:
            png_bytes = encode_rgba8_to_png(rw, rh, rgba8)
            return pack_sbtx_packet(SBTX_FLAG_DIRTY_TILE, SBTX_ENC_PNG, asset_hash, rx, ry, rw, rh, png_bytes)
        return pack_sbtx_packet(SBTX_FLAG_DIRTY_TILE, SBTX_ENC_RAW_RGBA8, asset_hash, rx, ry, rw, rh, rgba8)

    def _emit_full_texture_result(self, op: str, obj: Any, img: Any, message: str) -> Any:
        from mesh_ops import OpResult

        canvas = self._canvases.get(img.name)
        if canvas is None:
            canvas = PaintCanvasBuffer(int(img.size[0]), int(img.size[1]))
            canvas.load_from_blender_image(img)
            self._canvases[img.name] = canvas
        ahash = compute_asset_hash(obj.name)
        try:
            pkt = self._pack_full_texture_sbtx(ahash, canvas)
        except Exception as exc:
            logger.error("Failed to pack full-texture SBTX for '%s': %s", obj.name, exc)
            return OpResult(False, op, obj.name, f"Failed to pack SBTX texture: {exc}", self.engine.revision, [], [])
        self.engine.revision += 1
        return OpResult(
            True,
            op,
            obj.name,
            message,
            self.engine.revision,
            [],
            [],
            extra_events=[self._sbtx_meta_event(obj.name, ahash, img.name, canvas.width, canvas.height)],
            extra_binary_packets=[pkt],
        )

    def serialize_object_image_texture(self, obj: Any) -> tuple[dict[str, Any], bytes] | None:
        """Read an existing connected ShaderNodeTexImage on obj without mutating materials, returning (sbtx_meta, SBTX)."""
        if obj is None or obj.type != "MESH":
            return None
        mat = getattr(obj, "active_material", None)
        if mat is None and getattr(obj, "material_slots", None):
            mat = next((s.material for s in obj.material_slots if s.material is not None), None)
        nt = getattr(mat, "node_tree", None) if mat is not None else None
        if nt is None:
            return None
        tex_node = next((n for n in nt.nodes if n.type == "TEX_IMAGE" and n.image is not None), None)
        if tex_node is None:
            return None
        img = tex_node.image
        if img.name.startswith("SB_UVChecker_"):
            return None
        if not getattr(img, "has_data", False):
            try:
                _ = img.pixels[0]
            except Exception:
                pass
        if not getattr(img, "has_data", False):
            return None
        w = int(img.size[0])
        h = int(img.size[1])
        if w <= 0 or h <= 0:
            return None
        canvas = self._canvases.get(img.name)
        if canvas is None or canvas.width != w or canvas.height != h:
            canvas = PaintCanvasBuffer(w, h)
            canvas.load_from_blender_image(img)
            self._canvases[img.name] = canvas
        ahash = compute_asset_hash(obj.name)
        try:
            pkt = self._pack_full_texture_sbtx(ahash, canvas)
        except Exception as exc:
            logger.error("Failed to pack serialized SBTX for '%s': %s", obj.name, exc)
            return None
        return self._sbtx_meta_event(obj.name, ahash, img.name, canvas.width, canvas.height), pkt

    def op_paint_new_texture(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "paint_new_texture", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        try:
            w = max(256, min(2048, int(params.get("width", 1024))))
            h = max(256, min(2048, int(params.get("height", w))))
        except (TypeError, ValueError):
            return OpResult(False, "paint_new_texture", object_id, "Invalid width/height parameter", self.engine.revision, [], [])
        raw_c = params.get("color")
        if raw_c is None:
            fill = (0.78, 0.80, 0.84, 1.0)
        elif not isinstance(raw_c, (list, tuple)) or len(raw_c) < 3:
            return OpResult(False, "paint_new_texture", object_id, "Invalid color RGBA array", self.engine.revision, [], [])
        else:
            try:
                rgba = [float(raw_c[0]), float(raw_c[1]), float(raw_c[2]), float(raw_c[3] if len(raw_c) > 3 else 1.0)]
            except (TypeError, ValueError):
                return OpResult(False, "paint_new_texture", object_id, "Non-numeric color channel", self.engine.revision, [], [])
            if not all(math.isfinite(ch) for ch in rgba):
                return OpResult(False, "paint_new_texture", object_id, "Color channels must be finite", self.engine.revision, [], [])
            fill = (
                max(0.0, min(1.0, rgba[0])),
                max(0.0, min(1.0, rgba[1])),
                max(0.0, min(1.0, rgba[2])),
                max(0.0, min(1.0, rgba[3])),
            )

        mat = self.engine._ensure_material(obj)
        tex_node = self._ensure_image_texture_node(mat)
        prev_name = tex_node.image.name if tex_node.image is not None else ""
        backed = self._checker_backup.pop(obj.name, None)
        backed_name = backed.name if backed is not None else ""
        iname = f"Paint_{obj.name}_{w}"
        img = bpy.data.images.get(iname)
        if img is not None:
            if tex_node.image == img:
                tex_node.image = None
            if getattr(img, "users", 1) == 0:
                self._canvases.pop(iname, None)
                bpy.data.images.remove(img)
        img = bpy.data.images.new(name=iname, width=w, height=h, alpha=True)
        canvas = PaintCanvasBuffer(w, h, fill_rgba=fill)
        canvas.write_to_blender_image(img)
        self._canvases[img.name] = canvas
        tex_node.image = img
        self._purge_if_orphan_image(prev_name, keep_name=img.name)
        self._purge_if_orphan_image(backed_name, keep_name=img.name)
        return self._emit_full_texture_result("paint_new_texture", obj, img, f"Created {w}x{h} paint texture on '{obj.name}'")

    def op_paint_dabs(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "paint_dabs", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        dabs = params.get("dabs") or []
        if not dabs:
            return OpResult(False, "paint_dabs", object_id, "No paint dabs provided", self.engine.revision, [], [])

        stroke_id = str(params.get("stroke_id", ""))
        is_end = bool(params.get("is_end", False))
        had_canvas = any(
            k == f"Paint_{obj.name}" or k.startswith(f"Paint_{obj.name}_")
            for k in self._canvases.keys()
        )
        img, canvas = self._ensure_paint_image_and_canvas(obj)
        newly_created = (not had_canvas) and (img.name in self._canvases)
        tile = canvas.apply_dabs(dabs, stroke_id=stroke_id, is_end=is_end)
        if tile is None:
            return OpResult(True, "paint_dabs", obj.name, "No pixels affected", self.engine.revision, [], [])

        canvas.write_to_blender_image(img, pack=is_end)
        rx, ry, rw, rh, rgba8 = tile
        ahash = compute_asset_hash(obj.name)
        try:
            if newly_created or is_end:
                pkt = self._pack_full_texture_sbtx(ahash, canvas)
            else:
                pkt = self._pack_tile_sbtx(ahash, rx, ry, rw, rh, rgba8)
        except Exception as exc:
            logger.error("Failed to pack paint_dabs SBTX for '%s': %s", obj.name, exc)
            return OpResult(False, "paint_dabs", obj.name, f"Failed to pack SBTX packet: {exc}", self.engine.revision, [], [])
        self.engine.revision += 1
        return OpResult(
            True,
            "paint_dabs",
            obj.name,
            f"Stamped {len(dabs)} dab(s) on '{obj.name}' ({rw}x{rh} tile)",
            self.engine.revision,
            [],
            [],
            extra_events=[self._sbtx_meta_event(obj.name, ahash, img.name, canvas.width, canvas.height)],
            extra_binary_packets=[pkt],
        )

    def op_paint_flood_fill(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "paint_flood_fill", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        c = params.get("rgba") or params.get("color") or [0.8, 0.8, 0.8, 1.0]
        rgba = (float(c[0]), float(c[1]), float(c[2]), float(c[3] if len(c) > 3 else 1.0))
        img, canvas = self._ensure_paint_image_and_canvas(obj)
        rx, ry, rw, rh, rgba8 = canvas.flood_fill(rgba, stroke_id=str(params.get("stroke_id", "flood")))
        canvas.write_to_blender_image(img, pack=True)
        ahash = compute_asset_hash(obj.name)
        try:
            pkt = self._pack_full_texture_sbtx(ahash, canvas)
        except Exception as exc:
            logger.error("Failed to pack flood_fill SBTX for '%s': %s", obj.name, exc)
            return OpResult(False, "paint_flood_fill", obj.name, f"Failed to pack SBTX packet: {exc}", self.engine.revision, [], [])
        self.engine.revision += 1
        return OpResult(
            True,
            "paint_flood_fill",
            obj.name,
            f"Flood-filled '{obj.name}' texture",
            self.engine.revision,
            [],
            [],
            extra_events=[self._sbtx_meta_event(obj.name, ahash, img.name, canvas.width, canvas.height)],
            extra_binary_packets=[pkt],
        )

    def op_paint_undo_redo(self, object_id: str, is_redo: bool = False) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "paint_redo" if is_redo else "paint_undo", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        img, canvas = self._ensure_paint_image_and_canvas(obj)
        tile = canvas.redo_stroke() if is_redo else canvas.undo_stroke()
        op_name = "paint_redo" if is_redo else "paint_undo"
        if tile is None:
            return OpResult(False, op_name, obj.name, "Nothing to redo" if is_redo else "Nothing to undo", self.engine.revision, [], [])
        canvas.write_to_blender_image(img)
        rx, ry, rw, rh, _rgba8 = tile
        ahash = compute_asset_hash(obj.name)
        try:
            pkt = self._pack_full_texture_sbtx(ahash, canvas)
        except Exception as exc:
            logger.error("Failed to pack %s SBTX for '%s': %s", op_name, obj.name, exc)
            return OpResult(False, op_name, obj.name, f"Failed to pack SBTX packet: {exc}", self.engine.revision, [], [])
        return OpResult(
            True,
            op_name,
            obj.name,
            f"{'Redid' if is_redo else 'Undid'} paint stroke ({rw}x{rh} tile)",
            self.engine.revision,
            [],
            [],
            extra_events=[self._sbtx_meta_event(obj.name, ahash, img.name, canvas.width, canvas.height)],
            extra_binary_packets=[pkt],
        )

    # ------------------------------------------------------------------
    # Section 5.2B: Direct 3D Vertex Weight Painting (obj.vertex_groups)
    # ------------------------------------------------------------------

    def _resolve_weight_mesh(self, object_id: str) -> Any:
        """Resolve either a Mesh object_id or its bound/child skinned Mesh from an Armature."""
        obj = self.engine._find_object(object_id, allow_any=True)
        if obj is None:
            return None
        if obj.type == "MESH" and obj.data is not None:
            return obj
        if obj.type == "ARMATURE":
            for o in self.engine._scene().objects:
                if o.type == "MESH" and o.data is not None:
                    if o.parent == obj or any(
                        m.type == "ARMATURE" and getattr(m, "object", None) == obj for m in o.modifiers
                    ):
                        return o
        return None

    def op_weight_set_active_group(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self._resolve_weight_mesh(object_id)
        if obj is None:
            return OpResult(False, "weight_set_active_group", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        gname = str(params.get("group_name", "")).strip()
        if bool(params.get("cycle", False)):
            for mod in obj.modifiers:
                if mod.type == "ARMATURE" and mod.object is not None and mod.object.type == "ARMATURE":
                    for b in mod.object.data.bones:
                        if getattr(b, "use_deform", True) and b.name not in obj.vertex_groups:
                            obj.vertex_groups.new(name=b.name)
            if len(obj.vertex_groups) == 0:
                obj.vertex_groups.new(name="Group")
            cur_idx = int(getattr(obj.vertex_groups, "active_index", -1))
            next_idx = (cur_idx + 1) % len(obj.vertex_groups)
            gname = obj.vertex_groups[next_idx].name
        elif not gname:
            # Auto-populate armature bone groups if skinned to an Armature!
            for mod in obj.modifiers:
                if mod.type == "ARMATURE" and mod.object is not None and mod.object.type == "ARMATURE":
                    for b in mod.object.data.bones:
                        if b.name not in obj.vertex_groups:
                            obj.vertex_groups.new(name=b.name)
            if obj.vertex_groups.active is not None:
                gname = obj.vertex_groups.active.name
            elif len(obj.vertex_groups) > 0:
                gname = obj.vertex_groups[0].name
            else:
                gname = "Group"

        vg = obj.vertex_groups.get(gname) or obj.vertex_groups.new(name=gname)
        obj.vertex_groups.active_index = vg.index
        self._active_weight_group[obj.name] = vg.name
        self.engine.revision += 1
        return OpResult(
            True,
            "weight_set_active_group",
            obj.name,
            f"Active weight group '{vg.name}' on '{obj.name}'",
            self.engine.revision,
            [],
            [],
            topology_objects=[obj.name],
        )

    def op_weight_paint_stroke(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult, godot_vec_to_blender

        obj = self._resolve_weight_mesh(object_id)
        if obj is None:
            return OpResult(False, "weight_paint_stroke", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        hits_g = params.get("hits") or params.get("points") or []
        if not hits_g:
            if bool(params.get("record_undo", False)) and ("weight_paint", obj.name) in getattr(self.engine, "_open_drag_undo", set()):
                self.engine._open_drag_undo.discard(("weight_paint", obj.name))
                return OpResult(True, "weight_paint_stroke", obj.name, "Closed weight paint stroke", self.engine.revision, [], [])
            return OpResult(False, "weight_paint_stroke", object_id, "No weight hits provided", self.engine.revision, [], [])

        try:
            rad_raw = float(params.get("radius", 0.25))
            w_raw = float(params.get("weight", 1.0))
            str_raw = float(params.get("strength", 0.5))
        except (TypeError, ValueError):
            return OpResult(False, "weight_paint_stroke", object_id, "Non-numeric weight brush parameter", self.engine.revision, [], [])
        if not (math.isfinite(rad_raw) and math.isfinite(w_raw) and math.isfinite(str_raw)):
            return OpResult(False, "weight_paint_stroke", object_id, "Weight brush parameters must be finite", self.engine.revision, [], [])

        inv_mw = obj.matrix_world.inverted_safe()
        local_hits: list[Vector] = []
        for h in hits_g:
            if not isinstance(h, (list, tuple)) or len(h) != 3:
                continue
            try:
                hx, hy, hz = float(h[0]), float(h[1]), float(h[2])
            except (TypeError, ValueError):
                return OpResult(False, "weight_paint_stroke", object_id, "Non-numeric weight hit coordinate", self.engine.revision, [], [])
            if not (math.isfinite(hx) and math.isfinite(hy) and math.isfinite(hz)):
                return OpResult(False, "weight_paint_stroke", object_id, "Weight hit coordinates must be finite", self.engine.revision, [], [])
            local_hits.append(inv_mw @ Vector(godot_vec_to_blender([hx, hy, hz])))
        if not local_hits:
            return OpResult(False, "weight_paint_stroke", object_id, "No valid 3D weight hits provided", self.engine.revision, [], [])

        req_gname = str(params.get("group_name") or "").strip()
        if req_gname:
            gname = req_gname
        else:
            cached_g = self._active_weight_group.get(obj.name, "")
            if cached_g and obj.vertex_groups.get(cached_g) is not None:
                gname = cached_g
            elif obj.vertex_groups.active is not None:
                gname = obj.vertex_groups.active.name
            elif len(obj.vertex_groups) > 0:
                gname = obj.vertex_groups[0].name
            else:
                gname = "Group"
        self.engine._record_drag_undo("weight_paint", obj.name, bool(params.get("record_undo", True)))
        vg = obj.vertex_groups.get(gname) or obj.vertex_groups.new(name=gname)
        obj.vertex_groups.active_index = vg.index
        self._active_weight_group[obj.name] = vg.name

        radius = max(0.02, min(4.0, rad_raw))
        target_w = max(0.0, min(1.0, w_raw))
        strength = max(0.01, min(1.0, str_raw))
        raw_mode = str(params.get("mode", "MIX")).strip().upper().replace(" ", "_").replace("-", "_")
        mode_aliases = {
            "SET_WEIGHT": "MIX",
            "SET": "MIX",
            "MIX": "MIX",
            "DRAW": "MIX",
            "ADD_WEIGHT": "ADD",
            "ADD": "ADD",
            "SUBTRACT_WEIGHT": "SUB",
            "SUB_WEIGHT": "SUB",
            "SUB": "SUB",
            "SUBTRACT": "SUB",
            "BLUR": "BLUR",
            "SMOOTH": "BLUR",
        }
        mode = mode_aliases.get(raw_mode, "MIX")
        sym_axes = params.get("symmetry_axes") or []
        sym_x = ("x" in sym_axes) or ("X" in sym_axes) or bool(params.get("symmetry_x", False))
        sym_y = ("y" in sym_axes) or ("Y" in sym_axes)
        sym_z = ("z" in sym_axes) or ("Z" in sym_axes)

        mirror_combos: list[tuple[float, float, float]] = [(1.0, 1.0, 1.0)]
        if sym_x:
            mirror_combos = [(sx * m, sy, sz) for sx, sy, sz in mirror_combos for m in (1.0, -1.0)]
        if sym_y:
            mirror_combos = [(sx, sy, sz * m) for sx, sy, sz in mirror_combos for m in (1.0, -1.0)]
        if sym_z:
            mirror_combos = [(sx, sy * m, sz) for sx, sy, sz in mirror_combos for m in (1.0, -1.0)]

        avg_s = max(0.01, (abs(obj.scale.x) + abs(obj.scale.y) + abs(obj.scale.z)) / 3.0)
        rad_local = radius / avg_s
        rad_sq = rad_local * rad_local
        vg_idx = vg.index
        cur_weights: dict[int, float] = {}
        for v in obj.data.vertices:
            w0 = 0.0
            for g in v.groups:
                if g.group == vg_idx:
                    w0 = float(g.weight)
                    break
            cur_weights[v.index] = w0

        # Precompute neighbor map for BLUR mode
        neighbors: dict[int, list[int]] = {}
        if mode == "BLUR":
            for e in obj.data.edges:
                a, b = e.vertices[0], e.vertices[1]
                neighbors.setdefault(a, []).append(b)
                neighbors.setdefault(b, []).append(a)

        # Evaluate posed/deformed vertex positions when Armature/shape-key deformers are active (P1-41 / VRS-08)
        use_eval = (
            any(m.type == "ARMATURE" and m.show_viewport and getattr(m, "object", None) is not None for m in obj.modifiers)
            or (getattr(obj.data, "shape_keys", None) is not None and len(obj.data.shape_keys.key_blocks) > 1)
        )
        vert_coords: list[Any] | None = None
        if use_eval:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            depsgraph.update()
            eval_obj = obj.evaluated_get(depsgraph)
            eval_mesh = None
            try:
                eval_mesh = eval_obj.to_mesh()
                if eval_mesh is not None and len(eval_mesh.vertices) == len(obj.data.vertices):
                    vert_coords = [v.co.copy() for v in eval_mesh.vertices]
            finally:
                if eval_mesh is not None:
                    eval_obj.to_mesh_clear()
        if vert_coords is None:
            vert_coords = [v.co.copy() for v in obj.data.vertices]

        auto_normalize = bool(params.get("auto_normalize", False))
        touched_verts: set[int] = set()
        updated = 0
        for sx, sy, sz in mirror_combos:
            for lh in local_hits:
                center = Vector((lh.x * sx, lh.y * sy, lh.z * sz))
                for vi, vco in enumerate(vert_coords):
                    d2 = (vco - center).length_squared
                    if d2 >= rad_sq:
                        continue
                    t = 1.0 - (math.sqrt(d2) / rad_local)
                    falloff = (t * t * (3.0 - 2.0 * t)) * strength
                    old_w = cur_weights[vi]
                    if mode == "ADD":
                        new_w = min(1.0, old_w + target_w * falloff)
                    elif mode == "SUB":
                        new_w = max(0.0, old_w - target_w * falloff)
                    elif mode == "BLUR":
                        nbrs = neighbors.get(vi, [])
                        if nbrs:
                            avg_w = sum(cur_weights[ni] for ni in nbrs) / float(len(nbrs))
                            new_w = old_w * (1.0 - falloff) + avg_w * falloff
                        else:
                            new_w = old_w
                    else:
                        new_w = old_w * (1.0 - falloff) + target_w * falloff
                    cur_weights[vi] = max(0.0, min(1.0, new_w))
                    vg.add([vi], cur_weights[vi], "REPLACE")
                    touched_verts.add(vi)
                    updated += 1

        if auto_normalize and touched_verts and len(obj.vertex_groups) > 1:
            vg_by_idx = {x.index: x for x in obj.vertex_groups}
            for vi in touched_verts:
                v = obj.data.vertices[vi]
                w_act = cur_weights.get(vi, 0.0)
                others = [(g.group, float(g.weight)) for g in v.groups if g.group != vg_idx and g.weight > 1e-6]
                if not others:
                    continue
                other_sum = sum(w for _, w in others)
                rem_target = max(0.0, 1.0 - w_act)
                if other_sum > 1e-6:
                    scale = rem_target / other_sum
                    for g_id, gw in others:
                        tgt_vg = vg_by_idx.get(g_id)
                        if tgt_vg is not None:
                            tgt_vg.add([vi], max(0.0, min(1.0, gw * scale)), "REPLACE")

        self.engine.revision += 1
        return OpResult(
            True,
            "weight_paint_stroke",
            obj.name,
            f"Weight-painted '{vg.name}' ({mode}, {updated} vert updates)",
            self.engine.revision,
            self._weight_dirty_objects(obj),
            [],
            topology_objects=[obj.name],
        )

    # ------------------------------------------------------------------
    # Internal UV Island Partitioning, Packing & Layout Serialization
    # ------------------------------------------------------------------

    @staticmethod
    def _partition_uv_islands(bm: Any, split_angle_deg: float = 180.0) -> list[list[Any]]:
        cos_thresh = math.cos(math.radians(split_angle_deg))
        visited: set[int] = set()
        islands: list[list[Any]] = []
        for f in bm.faces:
            if f.index in visited:
                continue
            island: list[Any] = []
            stack = [f]
            visited.add(f.index)
            while stack:
                cur = stack.pop()
                island.append(cur)
                for e in cur.edges:
                    if e.seam:
                        continue
                    for nf in e.link_faces:
                        if nf.index in visited:
                            continue
                        if split_angle_deg < 179.0 and cur.normal.dot(nf.normal) < cos_thresh:
                            continue
                        visited.add(nf.index)
                        stack.append(nf)
            islands.append(island)
        return islands

    @staticmethod
    def _project_and_pack_islands(islands: list[list[Any]], uv_layer: Any, margin: float = 0.02) -> None:
        if not islands:
            return
        grid_n = max(1, int(math.ceil(math.sqrt(float(len(islands))))))
        cell = 1.0 / float(grid_n)
        usable = max(0.02, cell - margin)

        for idx, faces in enumerate(islands):
            avg_n = sum((f.normal for f in faces), Vector((0.0, 0.0, 0.0)))
            avg_n = avg_n.normalized() if avg_n.length > 1e-6 else Vector((0.0, 0.0, 1.0))
            ref = Vector((0.0, 0.0, 1.0)) if abs(avg_n.z) < 0.9 else Vector((1.0, 0.0, 0.0))
            tangent = avg_n.cross(ref).normalized()
            bitangent = avg_n.cross(tangent).normalized()

            raw_uvs: list[tuple[Any, float, float]] = []
            umin = vmin = 1e9
            umax = vmax = -1e9
            for f in faces:
                for loop in f.loops:
                    u = float(loop.vert.co.dot(tangent))
                    v = float(loop.vert.co.dot(bitangent))
                    raw_uvs.append((loop, u, v))
                    umin = min(umin, u)
                    umax = max(umax, u)
                    vmin = min(vmin, v)
                    vmax = max(vmax, v)

            span = max(1e-5, max(umax - umin, vmax - vmin))
            gx = idx % grid_n
            gy = idx // grid_n
            ox = gx * cell + margin * 0.5
            oy = gy * cell + margin * 0.5
            for loop, u, v in raw_uvs:
                loop[uv_layer].uv = (ox + ((u - umin) / span) * usable, oy + ((v - vmin) / span) * usable)

    @staticmethod
    def _pack_existing_uv_islands(islands: list[list[Any]], uv_layer: Any, margin: float = 0.02, allow_rotate: bool = True) -> None:
        if not islands:
            return
        grid_n = max(1, int(math.ceil(math.sqrt(float(len(islands))))))
        cell = 1.0 / float(grid_n)
        usable = max(0.02, cell - margin)
        for idx, faces in enumerate(islands):
            pts = [loop[uv_layer].uv.copy() for f in faces for loop in f.loops]
            if not pts:
                continue
            umin = min(p.x for p in pts)
            umax = max(p.x for p in pts)
            vmin = min(p.y for p in pts)
            vmax = max(p.y for p in pts)
            w = max(1e-5, umax - umin)
            h = max(1e-5, vmax - vmin)
            rot90 = allow_rotate and (h > w * 1.25)
            span = max(w, h)
            gx = idx % grid_n
            gy = idx // grid_n
            ox = gx * cell + margin * 0.5
            oy = gy * cell + margin * 0.5
            for f in faces:
                for loop in f.loops:
                    uv = loop[uv_layer].uv
                    nx = (uv.x - umin) / span
                    ny = (uv.y - vmin) / span
                    if rot90:
                        nx, ny = ny, (w / span) - nx
                    loop[uv_layer].uv = (ox + nx * usable, oy + ny * usable)

    @staticmethod
    def _build_uv_layout_event(obj: Any) -> dict[str, Any]:
        """Extract flattened 2D UV wireframe edges + Blender Image N-panel metadata."""
        edges_uv: list[list[float]] = []
        me = obj.data
        uv_layer = me.uv_layers.active
        uv_map_name = str(uv_layer.name) if uv_layer is not None else "UVMap"
        sum_u = 0.0
        sum_v = 0.0
        n_pts = 0
        if uv_layer is not None:
            uv_data = uv_layer.data
            for poly in me.polygons:
                loops = poly.loop_indices
                n = len(loops)
                for i in range(n):
                    if len(edges_uv) >= 4096:
                        break
                    a = uv_data[loops[i]].uv
                    b = uv_data[loops[(i + 1) % n]].uv
                    ax, ay = float(a.x), float(a.y)
                    bx, by = float(b.x), float(b.y)
                    edges_uv.append([round(ax, 4), round(1.0 - ay, 4), round(bx, 4), round(1.0 - by, 4)])
                    sum_u += ax + bx
                    sum_v += ay + by
                    n_pts += 2
                if len(edges_uv) >= 4096:
                    break
        uv_centroid = [round(sum_u / float(n_pts), 4), round(sum_v / float(n_pts), 4)] if n_pts > 0 else [0.5, 0.5]
        image_props: dict[str, Any] = {
            "name": "Untitled",
            "source": "GENERATED",
            "width": 1024,
            "height": 1024,
            "generated_type": "UV_GRID",
            "use_generated_float": False,
            "color_space": "sRGB",
            "use_view_as_render": False,
            "channels": 4,
        }
        try:
            mat = getattr(obj, "active_material", None)
            nt = getattr(mat, "node_tree", None) if mat is not None else None
            tex_node = next((n for n in nt.nodes if getattr(n, "type", "") == "TEX_IMAGE" and n.image is not None), None) if nt is not None else None
            img = tex_node.image if tex_node is not None else None
            if img is not None:
                cs_name = "sRGB"
                try:
                    cs_name = str(img.colorspace_settings.name)
                except Exception:
                    cs_name = "sRGB"
                image_props = {
                    "name": str(img.name),
                    "source": str(getattr(img, "source", "GENERATED")),
                    "width": int(img.size[0]) if int(img.size[0]) > 0 else int(getattr(img, "generated_width", 1024)),
                    "height": int(img.size[1]) if int(img.size[1]) > 0 else int(getattr(img, "generated_height", 1024)),
                    "generated_type": str(getattr(img, "generated_type", "BLANK")),
                    "use_generated_float": bool(getattr(img, "use_generated_float", getattr(img, "is_float", False))),
                    "color_space": cs_name,
                    "use_view_as_render": bool(getattr(img, "use_view_as_render", False)),
                    "channels": int(getattr(img, "channels", 4)),
                }
        except Exception:
            pass
        islands, _isl_edges, pinned_pts = UVPaintOpsHandler._compute_uv_islands_and_pins(obj)
        ahash = compute_asset_hash(obj.name)
        return {
            "type": "uv_layout_result",
            "object_id": obj.name,
            "asset_hash": ahash,
            "asset_hash_hex": f"{ahash:016x}",
            "uv_map_name": uv_map_name,
            "uv_centroid": uv_centroid,
            "image_props": image_props,
            "edge_count": len(edges_uv),
            "edges": edges_uv,
            "islands": islands,
            "pinned_pts": pinned_pts,
        }

    # ------------------------------------------------------------------
    # Weight Paint Radial Operators (Normalize, Mirror, Auto, Blur, Gradient)
    # ------------------------------------------------------------------

    def _resolve_weight_group(self, obj: Any, params: dict[str, Any] | None = None) -> Any:
        req = str((params or {}).get("group_name", "")).strip()
        if req and req in obj.vertex_groups:
            vg = obj.vertex_groups[req]
            obj.vertex_groups.active_index = vg.index
            self._active_weight_group[obj.name] = vg.name
            return vg
        cached = self._active_weight_group.get(obj.name, "")
        if cached and cached in obj.vertex_groups:
            vg = obj.vertex_groups[cached]
            obj.vertex_groups.active_index = vg.index
            return vg
        if obj.vertex_groups.active is not None:
            return obj.vertex_groups.active
        if len(obj.vertex_groups) > 0:
            return obj.vertex_groups[0]
        return obj.vertex_groups.new(name="Group")

    def _weight_dirty_objects(self, obj: Any) -> list[str]:
        has_arm = any(m.type == "ARMATURE" and getattr(m, "object", None) is not None for m in getattr(obj, "modifiers", []))
        if has_arm:
            try:
                self.engine._view_layer().update()
            except Exception:
                pass
            return [obj.name]
        return []

    def op_weight_normalize_all(self, object_id: str, _params: dict[str, Any]) -> Any:
        """Normalize vertex weights across all vertex groups per vertex."""
        from mesh_ops import OpResult

        obj = self._resolve_weight_mesh(object_id)
        if obj is None:
            return OpResult(False, "weight_normalize_all", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        if len(obj.vertex_groups) == 0:
            obj.vertex_groups.new(name="Group")
        self.engine._push_undo()
        n_norm = 0
        for v in obj.data.vertices:
            total = sum(g.weight for g in v.groups)
            if total > 1e-6:
                inv = 1.0 / total
                for g in v.groups:
                    obj.vertex_groups[g.group].add([v.index], min(1.0, g.weight * inv), "REPLACE")
                n_norm += 1
        obj.data.update()
        self.engine.revision += 1
        return OpResult(True, "weight_normalize_all", obj.name, f"Normalized weights on {n_norm} verts", self.engine.revision, self._weight_dirty_objects(obj), [], topology_objects=[obj.name])

    def op_weight_mirror(self, object_id: str, params: dict[str, Any]) -> Any:
        """Mirror active vertex group weights symmetrically across the local X=0 plane."""
        from mesh_ops import OpResult

        obj = self._resolve_weight_mesh(object_id)
        if obj is None:
            return OpResult(False, "weight_mirror", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        vg = self._resolve_weight_group(obj, params)
        verts = obj.data.vertices
        if len(verts) == 0:
            return OpResult(False, "weight_mirror", object_id, "Mesh has no vertices", self.engine.revision, [], [])
        self.engine._push_undo()
        # Determine target mirror group (.L <-> .R) or same group
        target_vg = vg
        if vg.name.endswith(".L") and (vg.name[:-2] + ".R") in obj.vertex_groups:
            target_vg = obj.vertex_groups[vg.name[:-2] + ".R"]
        elif vg.name.endswith(".R") and (vg.name[:-2] + ".L") in obj.vertex_groups:
            target_vg = obj.vertex_groups[vg.name[:-2] + ".L"]
        # Read current weights
        src_w: dict[int, float] = {}
        for v in verts:
            try:
                src_w[v.index] = vg.weight(v.index)
            except RuntimeError:
                src_w[v.index] = 0.0
        mirrored = 0
        for v in verts:
            if v.co.x < -1e-4:
                continue
            w = src_w.get(v.index, 0.0)
            # Find nearest vertex at (-x, y, z)
            mirror_pt = Vector((-v.co.x, v.co.y, v.co.z))
            best_idx = -1
            best_d2 = 1e9
            for ov in verts:
                d2 = (ov.co - mirror_pt).length_squared
                if d2 < best_d2:
                    best_d2 = d2
                    best_idx = ov.index
            if best_idx >= 0:
                target_vg.add([best_idx], w, "REPLACE")
                mirrored += 1
        obj.data.update()
        self.engine.revision += 1
        return OpResult(True, "weight_mirror", obj.name, f"Mirrored {mirrored} weights on '{vg.name}' -> '{target_vg.name}'", self.engine.revision, self._weight_dirty_objects(obj), [], topology_objects=[obj.name])

    def op_weight_auto_weights(self, object_id: str, _params: dict[str, Any]) -> Any:
        """Compute clean proximity-based automatic bone weights from linked/scene Armature."""
        from mesh_ops import OpResult

        obj = self._resolve_weight_mesh(object_id)
        if obj is None:
            return OpResult(False, "weight_auto_weights", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        arm = next((m.object for m in obj.modifiers if m.type == "ARMATURE" and getattr(m, "object", None) is not None and m.object.type == "ARMATURE"), None)
        if arm is None:
            arm = obj.parent if (obj.parent and obj.parent.type == "ARMATURE") else next((o for o in self.engine._scene().objects if o.type == "ARMATURE"), None)
        if arm is None or arm.data is None or len(arm.data.bones) == 0:
            vg = obj.vertex_groups.active or obj.vertex_groups.new(name="AutoWeight")
            for v in obj.data.vertices:
                vg.add([v.index], 1.0, "REPLACE")
            self.engine.revision += 1
            return OpResult(True, "weight_auto_weights", obj.name, "Filled default weight group (no Armature in scene)", self.engine.revision, self._weight_dirty_objects(obj), [], topology_objects=[obj.name])
        self.engine._push_undo()
        bones = [b for b in arm.data.bones if getattr(b, "use_deform", True)] or list(arm.data.bones)
        bone_mids = [(b.name, arm.matrix_world @ ((b.head_local + b.tail_local) * 0.5)) for b in bones]
        vgs = {}
        for bname, _ in bone_mids:
            vgs[bname] = obj.vertex_groups.get(bname) or obj.vertex_groups.new(name=bname)
        mw = obj.matrix_world
        for v in obj.data.vertices:
            wp = mw @ v.co
            scores: list[tuple[str, float]] = []
            for bname, bpos in bone_mids:
                d = (wp - bpos).length
                scores.append((bname, 1.0 / ((d + 0.08) ** 2)))
            scores.sort(key=lambda item: item[1], reverse=True)
            top = scores[:4]
            total = sum(s for _, s in top) or 1.0
            for bname, s in top:
                vgs[bname].add([v.index], s / total, "REPLACE")
        if obj.vertex_groups.active is None and len(obj.vertex_groups) > 0:
            obj.vertex_groups.active_index = 0
        obj.data.update()
        self.engine.revision += 1
        return OpResult(True, "weight_auto_weights", obj.name, f"Computed Auto-Weights across {len(bones)} bone(s) on '{obj.name}'", self.engine.revision, self._weight_dirty_objects(obj), [], topology_objects=[obj.name])

    def op_weight_blur_all(self, object_id: str, params: dict[str, Any]) -> Any:
        """Smooth/blur active vertex group weights across mesh neighbors."""
        from mesh_ops import OpResult

        obj = self._resolve_weight_mesh(object_id)
        if obj is None:
            return OpResult(False, "weight_blur_all", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        try:
            fac_raw = float(params.get("factor", 0.5))
        except (TypeError, ValueError):
            return OpResult(False, "weight_blur_all", object_id, "Invalid blur factor", self.engine.revision, [], [])
        if not math.isfinite(fac_raw):
            return OpResult(False, "weight_blur_all", object_id, "Blur factor must be finite", self.engine.revision, [], [])
        vg = self._resolve_weight_group(obj, params)
        factor = max(0.05, min(1.0, fac_raw))
        self.engine._push_undo()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bm.verts.ensure_lookup_table()
            cur_w: dict[int, float] = {}
            for v in bm.verts:
                try:
                    cur_w[v.index] = vg.weight(v.index)
                except RuntimeError:
                    cur_w[v.index] = 0.0
            new_w: dict[int, float] = {}
            for v in bm.verts:
                nbrs = [e.other_vert(v).index for e in v.link_edges]
                if not nbrs:
                    new_w[v.index] = cur_w[v.index]
                else:
                    avg = sum(cur_w[ni] for ni in nbrs) / float(len(nbrs))
                    new_w[v.index] = cur_w[v.index] * (1.0 - factor) + avg * factor
        finally:
            bm.free()
        for idx, val in new_w.items():
            vg.add([idx], max(0.0, min(1.0, val)), "REPLACE")
        obj.data.update()
        self.engine.revision += 1
        return OpResult(True, "weight_blur_all", obj.name, f"Smoothed weights on '{vg.name}'", self.engine.revision, self._weight_dirty_objects(obj), [], topology_objects=[obj.name])

    def op_weight_gradient(self, object_id: str, params: dict[str, Any]) -> Any:
        """Apply a linear 0..1 weight gradient along an axis (default Z = vertical)."""
        from mesh_ops import OpResult

        obj = self._resolve_weight_mesh(object_id)
        if obj is None or len(obj.data.vertices) == 0:
            return OpResult(False, "weight_gradient", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        vg = self._resolve_weight_group(obj, params)
        axis = str(params.get("axis", "Z")).upper()
        ax_i = {"X": 0, "Y": 1, "Z": 2}.get(axis, 2)
        self.engine._push_undo()
        vals = [v.co[ax_i] for v in obj.data.vertices]
        lo, hi = min(vals), max(vals)
        span = max(1e-5, hi - lo)
        for v in obj.data.vertices:
            t = max(0.0, min(1.0, (v.co[ax_i] - lo) / span))
            vg.add([v.index], t, "REPLACE")
        obj.data.update()
        self.engine.revision += 1
        return OpResult(True, "weight_gradient", obj.name, f"Applied {axis}-axis weight gradient on '{vg.name}'", self.engine.revision, self._weight_dirty_objects(obj), [], topology_objects=[obj.name])

    def op_weight_clean(self, object_id: str, params: dict[str, Any]) -> Any:
        """Blender 5.3 `vertex_group_clean` parity: prune near-zero weights safely."""
        from mesh_ops import OpResult

        obj = self._resolve_weight_mesh(object_id)
        if obj is None:
            return OpResult(False, "weight_clean", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        if len(obj.vertex_groups) == 0:
            return OpResult(False, "weight_clean", obj.name, f"No vertex groups on '{obj.name}'", self.engine.revision, [], [])

        try:
            lim_raw = float(params.get("limit", 0.01))
        except (TypeError, ValueError):
            return OpResult(False, "weight_clean", object_id, "Invalid clean threshold", self.engine.revision, [], [])
        if not math.isfinite(lim_raw):
            return OpResult(False, "weight_clean", object_id, "Clean threshold must be finite", self.engine.revision, [], [])
        limit = max(0.0, min(1.0, lim_raw))
        keep_single = bool(params.get("keep_single", False))
        select_mode = str(params.get("group_select_mode", "ALL")).upper()
        if select_mode == "ACTIVE":
            active_vg = self._resolve_weight_group(obj, params)
            allowed_indices = {active_vg.index}
        else:
            allowed_indices = {vg.index for vg in obj.vertex_groups}

        self.engine._push_undo()
        removed = 0
        vg_by_idx = {vg.index: vg for vg in obj.vertex_groups}
        for v in obj.data.vertices:
            candidates = [(g.group, float(g.weight)) for g in v.groups if g.group in allowed_indices]
            if not candidates:
                continue
            below = [(gi, w) for gi, w in candidates if w <= limit]
            if not below:
                continue
            protected_gi = -1
            if keep_single and len(below) == len(v.groups):
                protected_gi = max(candidates, key=lambda item: item[1])[0]
            for gi, _w in below:
                if gi == protected_gi:
                    continue
                vg = vg_by_idx.get(gi)
                if vg is not None:
                    vg.remove([v.index])
                    removed += 1

        obj.data.update()
        self.engine.revision += 1
        return OpResult(
            True,
            "weight_clean",
            obj.name,
            f"Cleaned {removed} weight entries (<= {limit:.3f}) on '{obj.name}'",
            self.engine.revision,
            self._weight_dirty_objects(obj),
            [],
            topology_objects=[obj.name],
        )

    def op_weight_limit_total(self, object_id: str, params: dict[str, Any]) -> Any:
        """Blender 5.3 `vertex_group_limit_total` parity: cap max influences per vertex."""
        from mesh_ops import OpResult

        obj = self._resolve_weight_mesh(object_id)
        if obj is None:
            return OpResult(False, "weight_limit_total", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        if len(obj.vertex_groups) == 0:
            return OpResult(False, "weight_limit_total", obj.name, f"No vertex groups on '{obj.name}'", self.engine.revision, [], [])

        try:
            lim_f = float(params.get("limit", 4))
        except (TypeError, ValueError):
            return OpResult(False, "weight_limit_total", object_id, "Invalid limit value", self.engine.revision, [], [])
        if not math.isfinite(lim_f):
            return OpResult(False, "weight_limit_total", object_id, "Weight limit must be finite", self.engine.revision, [], [])
        limit = max(1, min(16, int(lim_f)))
        normalize = bool(params.get("normalize", True))
        self.engine._push_undo()
        pruned_verts = 0
        vg_by_idx = {vg.index: vg for vg in obj.vertex_groups}
        for v in obj.data.vertices:
            if len(v.groups) <= limit:
                continue
            sorted_g = sorted(((g.group, float(g.weight)) for g in v.groups), key=lambda item: item[1], reverse=True)
            keep = sorted_g[:limit]
            drop = sorted_g[limit:]
            for gi, _w in drop:
                vg = vg_by_idx.get(gi)
                if vg is not None:
                    vg.remove([v.index])
            if normalize:
                total = sum(w for _gi, w in keep)
                if total > 1e-6:
                    inv = 1.0 / total
                    for gi, w in keep:
                        vg = vg_by_idx.get(gi)
                        if vg is not None:
                            vg.add([v.index], min(1.0, w * inv), "REPLACE")
            pruned_verts += 1

        obj.data.update()
        self.engine.revision += 1
        return OpResult(
            True,
            "weight_limit_total",
            obj.name,
            f"Limited weights to max {limit} per vertex ({pruned_verts} verts pruned)",
            self.engine.revision,
            self._weight_dirty_objects(obj),
            [],
            topology_objects=[obj.name],
        )
