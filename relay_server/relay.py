#!/usr/bin/env python3
"""
SpatialBlend Relay Server (Zero-Dependency Python asyncio RFC-6455 WebSocket Hub).

Implements the Tier-2 decoupled networking hub in "The Splittening" architecture:
  - Manages isolated multiplayer modeling rooms
  - Enforces soft object leases with automatic TTL expiry & disconnect cleanup
  - Broadcasts lightweight cursor/frustum presence between peers
  - Routes modeling commands from clients to the privileged Blender host
  - Fans out binary mesh buffers (SBMS v1) from Blender host to all room clients
  - Caches latest scene_state & binary meshes per room for instant guest join

Zero external dependencies: requires only Python 3.10+ standard library.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
from collections import OrderedDict, deque
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import logging
import math
import os
import secrets
import signal
import socket
import ssl
import struct
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PROTOCOL_VERSION = 1
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
SBMS_MAGIC = b"SBMS"
SBMS_HEADER_SIZE = 80
SBTP_MAGIC = b"SBTP"
SBTP_HEADER_SIZE = 48
SBTX_MAGIC = b"SBTX"
SBTX_HEADER_SIZE = 32
SBVA_MAGIC = b"SBVA"
SBVA_HEADER_SIZE = 12
SBVA_MAX_BYTES = 65536

SBTX_FLAG_FULL_TEXTURE = 0x01
SBTX_FLAG_DIRTY_TILE = 0x02
SBTX_FLAG_RENDER_RESULT = 0x04
SBTX_FLAG_HDRI_PREVIEW = 0x08

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA

DEFAULT_LEASE_TTL = 15.0
DEFAULT_IDLE_PING_SEC = 20.0
DEFAULT_IDLE_TIMEOUT_SEC = 45.0
MAX_PAYLOAD_BYTES = 32 * 1024 * 1024  # 32 MiB max single mesh packet
SEND_QUEUE_LIMIT = 2048
LOSSY_QUEUE_LIMIT = 256
MAX_ROOM_TEXTURE_CACHE_BYTES = 48 * 1024 * 1024  # 48 MiB per-room LRU cap for SBTX texture cache
MAX_LEASES_PER_PEER = 64
MAX_ROOMS = max(1, int(os.environ.get("SPATIALBLEND_MAX_ROOMS", "64")))
MAX_PEERS_PER_ROOM = max(2, int(os.environ.get("SPATIALBLEND_MAX_PEERS", "16")))
MAX_CONNECTIONS_PER_IP = max(4, int(os.environ.get("SPATIALBLEND_MAX_CONN_PER_IP", "64")))
AUTH_LOCKOUT_THRESHOLD = 5
AUTH_BACKOFF_BASE_SEC = 0.5
AUTH_BACKOFF_MAX_SEC = 30.0
AUTH_FAIL_WINDOW_RESET_SEC = 300.0
MIN_AVATAR_SCALE = 0.1
MAX_AVATAR_SCALE = 10.0
MAX_DISPLAY_NAME_LEN = 24

# Operations that mutate a specific object or node tree and therefore respect soft leases.
LEASE_GUARDED_OPS = frozenset({
    "transform",
    "move_elements",
    "scale_elements",
    "rotate_elements",
    "extrude",
    "inset",
    "bevel",
    "subdivide",
    "smooth",
    "merge_verts",
    "delete",
    "delete_elements",
    "dissolve_elements",
    "loop_cut",
    "fill_face",
    "knife_bisect",
    "bridge_edge_loops",
    "relax_edge_loops",
    "curve_edge_loops",
    "space_edge_loops",
    "flatten_elements",
    "set_edit_mode",
    "select_elements",
    "sculpt_stroke",
    "add_gp3_stroke",
    "erase_gp3_stroke",
    "voxel_remesh",
    "move_curve_point",
    "shade_smooth",
    "shade_flat",
    "mirror_x",
    "subsurf",
    "add_modifier",
    "remove_modifier",
    "apply_modifier",
    "toggle_modifier",
    "move_modifier",
    "set_modifier_target",
    "set_rna_prop",
    "set_material",
    "apply_swatch",
    "rename_object",
    "parent_object",
    "parent_to_armature",
    "parent_to_bone",
    "pose_bone",
    "reset_pose",
    "add_shape_key",
    "set_shape_key",
    # Phase 3: Node Tree soft-lease guarded ops
    "add_node",
    "remove_node",
    "move_node",
    "link_sockets",
    "unlink_sockets",
    "set_node_input",
    "bind_object_socket",
    # Phase 4: Timeline keyframe mutations
    "insert_keyframe",
    "move_keyframe",
    "duplicate_keyframe",
    "delete_keyframe",
    "set_keyframe_interpolation",
    "slide_clip",
    "copy_pose",
    "paste_pose",
    "convert_rotation_mode",
    # Rigging & Pose Bone Editing
    "set_pose_bone_transform",
    "pose_bone",
    "reset_pose",
    "parent_to_bone",
    "add_bone",
    "extrude_bone",
    "subdivide_bone",
    "move_bone_joint",
    "delete_bone",
    "duplicate_bone",
    "parent_bone_edit",
    "clear_bone_parent",
    "symmetrize_armature",
    "rename_bone",
    "roll_bone",
    "set_armature_x_mirror",
    # Node Graph Editing
    "add_node",
    "remove_node",
    "move_node",
    "link_sockets",
    "unlink_sockets",
    "set_node_input",
    "bind_object_socket",
    "node_mute",
    "node_reroute",
    "node_frame",
    "node_group",
    # Phase 5: UV, Texture/Weight Paint, Shape Keys, Constraints & Physics
    "uv_mark_seam",
    "uv_unwrap",
    "uv_pack_islands",
    "uv_checker_toggle",
    "paint_new_texture",
    "paint_dabs",
    "paint_flood_fill",
    "paint_undo",
    "paint_redo",
    "weight_paint_stroke",
    "weight_set_active_group",
    "weight_normalize_all",
    "weight_mirror",
    "weight_auto_weights",
    "weight_blur_all",
    "weight_gradient",
    "weight_clean",
    "weight_limit_total",
    "shapekey_add",
    "shapekey_remove",
    "shapekey_rename",
    "shapekey_set_active",
    "shapekey_set_value",
    "shapekey_keyframe",
    "constraint_add",
    "constraint_update",
    "constraint_remove",
    "constraint_reorder",
    "constraint_set_target",
    "physics_set_rigidbody",
    "physics_set_cloth",
    "physics_set_softbody",
    "physics_set_collision",
    "physics_bake_start",
    "physics_bake_cancel",
    "physics_free_bake",
    # Track A audit: previously unguarded object/element/slot mutators
    "add_boolean_cutter",
    "add_material_slot",
    "remove_material_slot",
    "assign_material_slot",
    "set_active_material_slot",
    "apply_transforms",
    "clone_pull",
    "duplicate",
    "duplicate_elements",
    "hide_elements",
    "unhide_elements",
    "join_objects",
    "linked_duplicate",
    "origin_to_geometry",
    "separate_selection",
    "set_camera_props",
    "set_light_props",
    "shade_toggle",
    "snap_to_grid",
    "set_visibility",
    "transform_multi",
    # Blender 5.30 Manual VR Gaps (Batches 1-2)
    "sculpt_face_set_op",
    "select_lasso",
    "uv_transform_islands",
    "uv_pin",
    "uv_stitch",
    "gp3_fill_stroke",
    "gp3_sculpt_stroke",
    "gp3_edit_points",
    "set_fcurve_handle",
    "nla_op",
    "driver_op",
    "vse_op",
    "clip_track_op",
    # Full Manual Parity Batches 1-4: Modifiers, GP3 ShaderFX, Constraints & Universal RNA
    "duplicate_modifier",
    "rename_modifier",
    "pin_modifier",
    "toggle_modifier_flag",
    "copy_modifier_to_selected",
    "apply_modifier_as_shapekey",
    "add_shader_fx",
    "remove_shader_fx",
    "toggle_shader_fx",
    "move_shader_fx",
    "rename_shader_fx",
    "set_struct_rna_prop",
    "toggle_rna_keyframe",
    "constraint_duplicate",
    "constraint_apply",
    "constraint_copy_to_selected",
    "constraint_helper_op",
    "shapekey_set_props",
    "shapekey_transfer",
    # Full Manual Parity Batches 5-18 Mutating Ops
    "texture_node_tree",
    "node_group_nav",
    "node_wrangler_op",
    "add_blender_object",
    "edit_text_object",
    "edit_metaball",
    "edit_lattice",
    "edit_curve_ops",
    "edit_point_cloud",
    "mesh_select_ext",
    "mesh_edit_ext",
    "mesh_data_layers",
    "uv_ext",
    "gp3_draw_shape",
    "gp3_edit_ext",
    "gp3_paint",
    "sculpt_extended",
    "curves_sculpt",
    "paint_ext",
    "armature_ext",
    "pose_ext",
    "timeline_markers_keysets",
    "fmodifier_op",
    "fcurve_channel_op",
    "driver_variables_op",
    "physics_rb_world_and_constraints",
    "physics_fluid",
    "physics_dynamic_paint",
    "add_force_field",
    "particle_system_op",
    "render_engine_props",
    "view_layer_op",
    "light_linking_op",
    "cycles_bake",
    "freestyle_op",
    "vse_ext",
    "clip_ext",
    "mask_op",
    "image_editor_op",
    "scene_object_ext",
    "import_export_ext",
    "blend_data_ops",
    "library_link_append",
    "asset_browser_op",
    "project_settings",
    "outliner_ext",
    "preferences_and_addons",
    "info_and_text_blocks",
    "set_panel_rna_prop",
    "physics_toggle",
    "dispatch_f3_op",
    "viewport_action_op",
    "insert_keyframe_keyingset",
    "clear_keyframes",
    # Audit B-17: remaining object-scoped mutators
    "rip_selected",
    "separate_selected",
    "curve_bridge_loft",
    "curve_spin_lathe",
    "enable_mirror_clip",
    "gp3_layer_op",
    "move_to_collection",
    "reorder_outliner",
    "sculpt_mask_clear",
    "set_lock",
    "set_node_props",
    "snap_to_floor",
    "unpack_node_tree",
    "uv_set_image_props",
})

# Multi-object mutators whose extra target lists must also be checked for foreign leases.
MULTI_OBJECT_LEASE_OPS = frozenset({
    "transform_multi",
    "join_objects",
    "curve_bridge_loft",
    "copy_modifier_to_selected",
    "constraint_copy_to_selected",
    "parent_to_armature",
    "blend_data_ops",
})

# File-wide destructive ops restricted to the session host (and blocked while others hold leases).
HOST_ONLY_FILE_OPS = frozenset({
    "open_blend",
    "new_scene",
    "prepare_gui_handoff",
})

# Host disk/process ops restricted to the session host.
HOST_ONLY_DISK_PROCESS_OPS = frozenset({
    "save_blend",
    "save_as",
    "export_asset",
    "export_glb",
    "import_export_ext",
    "render_queue_start",
    "render_cancel",
})

# Privileged blend_data_ops actions restricted to the session host.
HOST_ONLY_BLEND_DATA_ACTIONS = frozenset({
    "revert",
    "save_incremental",
    "unpack_resources",
    "autosave_list",
})

# Room-wide history/redo ops blocked while another peer holds an active object lease.
ROOM_HISTORY_OPS = frozenset({
    "undo",
    "redo",
    "adjust_last_op",
    "repeat_last",
})

HOST_BROADCAST_EVENTS = frozenset({
    "render_result",
    "edge_loop_result",
    "node_tree_state",
    "node_catalog_result",
    "timeline_state",
    "onion_skin_state",
    "motion_path_state",
    "camera_preview_result",
    "file_list_result",
    "file_saved",
    "file_exported",
    "reference_image_result",
    # Phase 5 events
    "sbtx_meta",
    "uv_layout_result",
    "physics_progress",
    "render_progress",
    "world_state",
    "compositor_state",
    # Blender 5.30 Manual VR Gaps (Batches 3-4)
    "fcurve_state",
    "nla_state",
    "driver_state",
    "vse_state",
    "clip_tracking_state",
    # Full Manual Parity Broadcast Events
    "catalog_result",
    "spreadsheet_state",
    "vse_preview",
    "clip_preview",
    "image_state",
    "asset_browser_state",
    "outliner_data",
    "prefs_state",
    "f3_search_result",
    "info_log_state",
    "text_blocks_state",
    "fmodifier_state",
    "freestyle_state",
    "compositor_preview",
    # Universal Blender 5.30 Feature Windows, Popovers, Sidebars & F9 Schema
    "properties_context_state",
    "viewport_popover_state",
    "viewport_sidebar_state",
    "editor_inspector_state",
    "last_op_schema_state",
    # Wave 1+ Parity Events
    "gp3_layers_state",
    "mask_list",
    "mask_state",
    "markers_state",
    "keying_sets_state",
    "view_layer_state",
    "bake_result",
    "light_linking_state",
    "blend_contents_state",
    "asset_catalogs_state",
    "recovery_files_state",
    "pose_assets_state",
    "bone_collections_state",
    "timeline_markers",
    "reload_strips",
    "gui_handoff_ready",
})

# High-contrast, color-blind-friendly collaborator palette (hex strings).
PEER_COLORS = [
    "#4CC9F0",  # Electric Cyan
    "#F72585",  # Vivid Magenta
    "#FFB703",  # Warm Amber
    "#06D6A0",  # Mint Emerald
    "#B5179E",  # Royal Violet
    "#FB8500",  # Tangerine
    "#80ED99",  # Soft Lime
    "#FF6B6B",  # Coral Red
    "#4EA8DE",  # Sky Blue
    "#C77DFF",  # Lavender
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("spatialblend.relay")


def sanitize_display_name(raw_name: Any, fallback: str) -> str:
    """Strip control characters, collapse whitespace, and cap display names at 24 chars."""
    text = "".join(ch for ch in str(raw_name or "") if ch >= " " and ch != "\x7f").strip()
    clean = " ".join(text.split())[:MAX_DISPLAY_NAME_LEN].strip()
    return clean if clean else fallback[:MAX_DISPLAY_NAME_LEN]


def normalize_mode(raw_mode: Any) -> str:
    return "VR" if str(raw_mode or "").strip().upper() == "VR" else "DESKTOP"


def clamp_avatar_scale(raw_scale: Any, fallback: float = 1.0) -> float:
    try:
        val = float(raw_scale)
    except (TypeError, ValueError):
        return fallback
    if not math.isfinite(val):
        return fallback
    return max(MIN_AVATAR_SCALE, min(MAX_AVATAR_SCALE, val))


def _vec3_list(raw: Any, default: list[float] | None = None) -> list[float]:
    fallback = default if default is not None else [0.0, 0.0, 0.0]
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        return list(fallback)
    out: list[float] = []
    for item in raw:
        try:
            v = float(item)
        except (TypeError, ValueError):
            return list(fallback)
        out.append(v if math.isfinite(v) else 0.0)
    return out


def normalize_head_transform(raw_head: Any, legacy_cam: Any = None) -> dict[str, Any]:
    src = raw_head if isinstance(raw_head, dict) else (legacy_cam if isinstance(legacy_cam, dict) else {})
    pos = _vec3_list(src.get("pos"), [0.0, 1.6, 2.5])
    rot_raw = src.get("rot")
    rot = [0.0, 0.0, 0.0, 1.0]
    if isinstance(rot_raw, (list, tuple)) and len(rot_raw) == 4:
        try:
            cand = [float(x) for x in rot_raw]
            if all(math.isfinite(x) for x in cand):
                rot = cand
        except (TypeError, ValueError):
            pass
    out: dict[str, Any] = {"pos": pos, "rot": rot}
    if "fov" in src:
        try:
            fv = float(src["fov"])
            if math.isfinite(fv):
                out["fov"] = max(10.0, min(179.0, fv))
        except (TypeError, ValueError):
            pass
    if "aspect" in src:
        try:
            av = float(src["aspect"])
            if math.isfinite(av):
                out["aspect"] = max(0.2, min(5.0, av))
        except (TypeError, ValueError):
            pass
    return out


def normalize_pointer(raw_ptr: Any, legacy_cursor: Any = None, force_inactive: bool = False) -> dict[str, Any]:
    if isinstance(raw_ptr, dict):
        active = bool(raw_ptr.get("active", False)) and (not force_inactive)
        origin = _vec3_list(raw_ptr.get("origin"), [0.0, 0.0, 0.0])
        end_point = _vec3_list(raw_ptr.get("end_point"), origin)
        is_interacting = bool(raw_ptr.get("is_interacting", False)) and active
        return {
            "active": active,
            "origin": origin,
            "end_point": end_point,
            "is_interacting": is_interacting,
        }
    if isinstance(legacy_cursor, dict):
        active = bool(legacy_cursor.get("active", False)) and (not force_inactive)
        origin = _vec3_list(legacy_cursor.get("ray_origin"), [0.0, 0.0, 0.0])
        end_point = _vec3_list(legacy_cursor.get("pos"), origin)
        return {
            "active": active,
            "origin": origin,
            "end_point": end_point,
            "is_interacting": bool(legacy_cursor.get("is_interacting", False)) and active,
        }
    return {
        "active": False,
        "origin": [0.0, 0.0, 0.0],
        "end_point": [0.0, 0.0, 0.0],
        "is_interacting": False,
    }


# ---------------------------------------------------------------------------
# Fast RFC-6455 Framing Utilities
# ---------------------------------------------------------------------------

def unmask_payload(payload: bytes, mask_key: bytes) -> bytes:
    """Fast C-accelerated XOR unmasking using Python big-int arithmetic."""
    n = len(payload)
    if n == 0:
        return b""
    full_mask = (mask_key * ((n // 4) + 1))[:n]
    unmasked_int = int.from_bytes(payload, "big") ^ int.from_bytes(full_mask, "big")
    return unmasked_int.to_bytes(n, "big")


def _sanitize_json_value(val: Any) -> Any:
    if isinstance(val, float):
        return val if math.isfinite(val) else 0.0
    if isinstance(val, dict):
        return {k: _sanitize_json_value(v) for k, v in val.items()}
    if isinstance(val, (list, tuple)):
        return [_sanitize_json_value(v) for v in val]
    return val


def _safe_json_bytes(obj: dict[str, Any]) -> bytes:
    try:
        return json.dumps(obj, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        return json.dumps(_sanitize_json_value(obj), separators=(",", ":"), allow_nan=False).encode("utf-8")


def encode_ws_frame(opcode: int, payload: bytes, fin: bool = True) -> bytes:
    """Encode a server-to-client (unmasked) RFC-6455 WebSocket frame."""
    first_byte = (0x80 if fin else 0x00) | (opcode & 0x0F)
    length = len(payload)
    if length < 126:
        header = struct.pack("!BB", first_byte, length)
    elif length < 65536:
        header = struct.pack("!BBH", first_byte, 126, length)
    else:
        header = struct.pack("!BBQ", first_byte, 127, length)
    return header + payload


def parse_sbms_object_id(data: bytes) -> str | None:
    """Extract object_id from an SBMS v1 binary mesh packet header for caching."""
    if len(data) < SBMS_HEADER_SIZE or data[:4] != SBMS_MAGIC:
        return None
    name_len = struct.unpack_from("<H", data, 6)[0]
    if len(data) < SBMS_HEADER_SIZE + name_len:
        return None
    try:
        return data[SBMS_HEADER_SIZE : SBMS_HEADER_SIZE + name_len].decode("utf-8")
    except UnicodeDecodeError:
        return None


def parse_sbtp_object_id(data: bytes) -> str | None:
    """Extract object_id from an SBTP v1 binary Edit-Mode topology packet header."""
    if len(data) < SBTP_HEADER_SIZE or data[:4] != SBTP_MAGIC:
        return None
    name_len = struct.unpack_from("<H", data, 6)[0]
    if len(data) < SBTP_HEADER_SIZE + name_len:
        return None
    try:
        return data[SBTP_HEADER_SIZE : SBTP_HEADER_SIZE + name_len].decode("utf-8")
    except UnicodeDecodeError:
        return None


def parse_sbtx_header(data: bytes) -> tuple[int, int, int, int, int, int, int] | None:
    """Parse 32-byte little-endian SBTX header: (flags, encoding, asset_hash, rx, ry, rw, rh)."""
    if len(data) < SBTX_HEADER_SIZE or data[:4] != SBTX_MAGIC:
        return None
    flags, encoding, asset_hash, rx, ry, rw, rh = struct.unpack_from("<HHQIIII", data, 4)
    return flags, encoding, asset_hash, rx, ry, rw, rh


def rewrite_sbva_sender(data: bytes, sender_id: str) -> bytes | None:
    """Validate an SBVA v1 voice packet and stamp authoritative sender peer_id."""
    if len(data) < SBVA_HEADER_SIZE or len(data) > SBVA_MAX_BYTES or data[:4] != SBVA_MAGIC:
        return None
    version, flags, peer_id_len, sample_rate = struct.unpack_from("<BBHI", data, 4)
    if version != 1 or len(data) < SBVA_HEADER_SIZE + peer_id_len:
        return None
    if not (8000 <= sample_rate <= 48000):
        return None
    pcm = data[SBVA_HEADER_SIZE + peer_id_len :]
    if len(pcm) == 0 or (len(pcm) % 2) != 0:
        return None
    sender_bytes = sender_id.encode("utf-8")
    return struct.pack("<4sBBHI", SBVA_MAGIC, version, flags, len(sender_bytes), sample_rate) + sender_bytes + pcm


# ---------------------------------------------------------------------------
# WebSocket Connection Wrapper
# ---------------------------------------------------------------------------

class WebSocketClosed(Exception):
    """Raised when a WebSocket connection closes cleanly or abruptly."""


class WebSocketConnection:
    """Async RFC-6455 WebSocket transport backed by asyncio StreamReader/Writer."""

    def __init__(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        max_payload_bytes: int = MAX_PAYLOAD_BYTES,
        remote_ip: str = "",
    ) -> None:
        self.reader = reader
        self.writer = writer
        self.max_payload_bytes = max_payload_bytes
        peername = writer.get_extra_info("peername")
        self.remote_addr = remote_ip or peername
        self.closed = False
        self.last_rx_monotonic: float = time.monotonic()
        self._lossless_queue: deque[bytes] = deque()
        self._lossy_queue: deque[bytes] = deque()
        self._close_frame: bytes | None = None
        self._closing_enqueued: bool = False
        self._send_event: asyncio.Event = asyncio.Event()
        self._writer_task: asyncio.Task[None] = asyncio.create_task(self._writer_loop())

    async def _writer_loop(self) -> None:
        try:
            while True:
                if self._lossless_queue:
                    frame = self._lossless_queue.popleft()
                elif self._closing_enqueued:
                    if self._close_frame is not None:
                        self.writer.write(self._close_frame)
                        await self.writer.drain()
                    break
                elif self._lossy_queue:
                    frame = self._lossy_queue.popleft()
                else:
                    self._send_event.clear()
                    if self._lossless_queue or self._lossy_queue or self._closing_enqueued:
                        continue
                    await self._send_event.wait()
                    continue
                self.writer.write(frame)
                await self.writer.drain()
        except (ConnectionError, OSError, asyncio.CancelledError):
            pass
        finally:
            self.closed = True
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass

    def enqueue_frame(self, opcode: int, payload: bytes, drop_if_full: bool = False) -> None:
        """Queue an outgoing WebSocket frame without blocking the caller."""
        if self.closed or self._closing_enqueued:
            return
        frame = encode_ws_frame(opcode, payload)
        if drop_if_full:
            if len(self._lossy_queue) >= LOSSY_QUEUE_LIMIT:
                return
            self._lossy_queue.append(frame)
            self._send_event.set()
            return
        if len(self._lossless_queue) >= SEND_QUEUE_LIMIT:
            # Drop lossy frames first before ever evicting from the lossless queue.
            self._lossy_queue.clear()
            if len(self._lossless_queue) >= SEND_QUEUE_LIMIT:
                self._lossless_queue.popleft()
        self._lossless_queue.append(frame)
        self._send_event.set()

    async def wait_for_queue_space(self, timeout: float = 30.0) -> None:
        """Let the writer catch up so bulk replay never evicts queued frames."""
        deadline = time.monotonic() + timeout
        while not self.closed and len(self._lossless_queue) >= SEND_QUEUE_LIMIT // 2:
            if time.monotonic() >= deadline:
                raise asyncio.TimeoutError("Peer too slow during join replay")
            await asyncio.sleep(0.005)

    def send_json(self, obj: dict[str, Any], drop_if_full: bool = False) -> None:
        raw = _safe_json_bytes(obj)
        self.enqueue_frame(OP_TEXT, raw, drop_if_full=drop_if_full)

    def send_binary(self, data: bytes) -> None:
        self.enqueue_frame(OP_BINARY, data, drop_if_full=False)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        if self.closed and self._closing_enqueued:
            return
        payload = struct.pack("!H", code) + reason.encode("utf-8")[:123]
        self._lossy_queue.clear()
        if len(self._lossless_queue) > 16:
            # Preserve recent control/error frames while discarding stale backlog so OP_CLOSE flushes promptly.
            tail = list(self._lossless_queue)[-4:]
            self._lossless_queue.clear()
            self._lossless_queue.extend(tail)
        self._close_frame = encode_ws_frame(OP_CLOSE, payload)
        self._closing_enqueued = True
        self.closed = True
        self._send_event.set()
        try:
            await asyncio.wait_for(self._writer_task, timeout=1.0)
        except Exception:
            self._writer_task.cancel()

    async def recv_message(self) -> tuple[int, bytes]:
        """Read one complete (possibly fragmented) WebSocket message."""
        fragments: list[bytes] = []
        message_opcode: int | None = None
        total_bytes = 0

        while True:
            try:
                hdr = await self.reader.readexactly(2)
                self.last_rx_monotonic = time.monotonic()
                b1, b2 = hdr[0], hdr[1]
                fin = bool(b1 & 0x80)
                opcode = b1 & 0x0F
                masked = bool(b2 & 0x80)
                length = b2 & 0x7F

                if length == 126:
                    ext = await self.reader.readexactly(2)
                    length = struct.unpack("!H", ext)[0]
                elif length == 127:
                    ext = await self.reader.readexactly(8)
                    length = struct.unpack("!Q", ext)[0]

                if length > self.max_payload_bytes:
                    await self.close(1009, "Message too large")
                    raise WebSocketClosed("Payload exceeded maximum size")

                mask_key = await self.reader.readexactly(4) if masked else b""
                payload = await self.reader.readexactly(length) if length > 0 else b""
                self.last_rx_monotonic = time.monotonic()
            except WebSocketClosed:
                raise
            except (asyncio.IncompleteReadError, ConnectionError, OSError) as exc:
                raise WebSocketClosed() from exc

            if masked:
                payload = unmask_payload(payload, mask_key)

            # Handle control frames (may be interleaved inside fragmented frames).
            if opcode == OP_CLOSE:
                await self.close(1000, "Normal closure")
                raise WebSocketClosed("Peer closed connection")
            if opcode == OP_PING:
                self.enqueue_frame(OP_PONG, payload)
                continue
            if opcode == OP_PONG:
                continue

            if opcode in (OP_TEXT, OP_BINARY):
                if message_opcode is not None:
                    await self.close(1002, "Unexpected new data frame mid-fragment")
                    raise WebSocketClosed("Protocol error")
                message_opcode = opcode
                fragments = [payload]
                total_bytes = len(payload)
            elif opcode == OP_CONT:
                if message_opcode is None:
                    await self.close(1002, "Unexpected continuation frame")
                    raise WebSocketClosed("Protocol error")
                total_bytes += len(payload)
                if total_bytes > self.max_payload_bytes:
                    await self.close(1009, "Fragmented message too large")
                    raise WebSocketClosed("Fragmented payload too large")
                fragments.append(payload)
            else:
                await self.close(1002, f"Unsupported opcode {opcode}")
                raise WebSocketClosed("Unsupported opcode")

            if fin:
                return message_opcode, b"".join(fragments)

    async def recv_message_with_idle(
        self, idle_ping_s: float, idle_timeout_s: float
    ) -> tuple[int, bytes]:
        """Receive next data message, sending RFC-6455 OP_PING when idle and closing on timeout."""
        if idle_timeout_s <= 0.0:
            return await self.recv_message()
        ping_interval = (
            max(0.05, min(idle_ping_s, idle_timeout_s * 0.5))
            if idle_ping_s > 0.0
            else idle_timeout_s
        )
        recv_task = asyncio.create_task(self.recv_message())
        last_ping_sent = 0.0
        try:
            while True:
                now = time.monotonic()
                idle_for = now - self.last_rx_monotonic
                remaining_to_timeout = idle_timeout_s - idle_for
                if remaining_to_timeout <= 0.0:
                    recv_task.cancel()
                    try:
                        await recv_task
                    except (asyncio.CancelledError, WebSocketClosed, Exception):
                        pass
                    await self.close(1001, "Idle heartbeat timeout")
                    raise WebSocketClosed("Idle heartbeat timeout")

                if idle_ping_s > 0.0 and idle_for >= ping_interval and (now - last_ping_sent) >= ping_interval:
                    self.enqueue_frame(OP_PING, b"hb")
                    last_ping_sent = now

                next_check = remaining_to_timeout
                if idle_ping_s > 0.0:
                    wait_idle = ping_interval - idle_for
                    wait_since_ping = (ping_interval - (now - last_ping_sent)) if last_ping_sent > 0.0 else 0.0
                    next_ping = max(0.01, wait_idle, wait_since_ping)
                    next_check = min(next_check, next_ping)

                done, _ = await asyncio.wait({recv_task}, timeout=max(0.01, next_check))
                if recv_task in done:
                    return recv_task.result()
        except BaseException:
            if not recv_task.done():
                recv_task.cancel()
            try:
                await recv_task
            except (asyncio.CancelledError, WebSocketClosed, Exception):
                pass
            raise


# ---------------------------------------------------------------------------
# Room, Peer, and Soft Lease State
# ---------------------------------------------------------------------------

@dataclass
class Peer:
    peer_id: str
    role: str  # "client" | "host"
    room_name: str
    name: str
    color: str
    conn: WebSocketConnection
    tool: str = "select"
    is_host: bool = False
    mode: str = "DESKTOP"
    avatar_scale: float = 1.0
    kicked: bool = False
    authed_password_bytes: bytes = b""
    authed_host_token_bytes: bytes = b""
    joined_at: float = field(default_factory=time.time)

    def public_info(self) -> dict[str, Any]:
        return {
            "peer_id": self.peer_id,
            "role": self.role,
            "name": self.name,
            "display_name": self.name,
            "is_host": self.is_host,
            "mode": self.mode,
            "avatar_scale": self.avatar_scale,
            "color": self.color,
            "tool": self.tool,
        }


@dataclass
class ObjectLease:
    object_id: str
    owner_id: str
    owner_name: str
    owner_color: str
    expires_at: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "owner_id": self.owner_id,
            "owner_name": self.owner_name,
            "owner_color": self.owner_color,
            "expires_at": self.expires_at,
        }


class Room:
    """Manages peers, host authority, soft object leases, and mesh cache for one room."""

    def __init__(self, name: str, lease_ttl: float = DEFAULT_LEASE_TTL) -> None:
        self.name = name
        self.lease_ttl = lease_ttl
        self.password_bytes: bytes = b""
        self.host_token_bytes: bytes = b""
        self.peers: dict[str, Peer] = {}
        self.host: Peer | None = None
        self.session_host_id: str | None = None
        self.leases: dict[str, ObjectLease] = {}
        self.last_scene_state: dict[str, Any] | None = None
        self.mesh_cache: dict[str, bytes] = {}
        self.topology_cache: dict[str, bytes] = {}
        self.texture_cache: OrderedDict[int, bytes] = OrderedDict()  # asset_hash -> latest FULL_TEXTURE / HDRI_PREVIEW SBTX
        self.texture_cache_bytes: int = 0
        self.texture_meta_cache: dict[int, dict[str, Any]] = {}  # asset_hash -> sbtx_meta dict
        self.texture_hash_to_object: dict[int, str] = {}  # asset_hash -> object_id (from sbtx_meta)
        self.dirty_texture_hashes: set[int] = set()
        self.pending_revert_req_ids: set[str] = set()
        self._color_index = 0

    def clear_texture_caches(self) -> None:
        self.texture_cache.clear()
        self.texture_cache_bytes = 0
        self.texture_meta_cache.clear()
        self.texture_hash_to_object.clear()
        self.dirty_texture_hashes.clear()

    def evict_texture_hash(self, asset_hash: int) -> None:
        old = self.texture_cache.pop(asset_hash, None)
        if old is not None:
            self.texture_cache_bytes = max(0, self.texture_cache_bytes - len(old))
        self.texture_meta_cache.pop(asset_hash, None)
        self.texture_hash_to_object.pop(asset_hash, None)
        self.dirty_texture_hashes.discard(asset_hash)

    def cache_texture_packet(self, asset_hash: int, payload: bytes) -> None:
        cap = max(0, int(MAX_ROOM_TEXTURE_CACHE_BYTES))
        old = self.texture_cache.pop(asset_hash, None)
        if old is not None:
            self.texture_cache_bytes = max(0, self.texture_cache_bytes - len(old))
        if len(payload) > cap:
            self.texture_meta_cache.pop(asset_hash, None)
            self.texture_hash_to_object.pop(asset_hash, None)
            self.dirty_texture_hashes.discard(asset_hash)
            return
        while self.texture_cache and (self.texture_cache_bytes + len(payload) > cap):
            evicted_hash, evicted_data = self.texture_cache.popitem(last=False)
            self.texture_cache_bytes = max(0, self.texture_cache_bytes - len(evicted_data))
            self.texture_meta_cache.pop(evicted_hash, None)
            self.texture_hash_to_object.pop(evicted_hash, None)
            self.dirty_texture_hashes.discard(evicted_hash)
        self.texture_cache[asset_hash] = payload
        self.texture_cache_bytes += len(payload)
        self.dirty_texture_hashes.discard(asset_hash)

    def prune_textures_for_live_objects(
        self, live_ids: set[str], removed_ids: set[str] | None = None
    ) -> None:
        removed = removed_ids or set()
        to_evict: list[int] = []
        for ahash, oid in list(self.texture_hash_to_object.items()):
            if not oid or oid == "__WORLD_HDRI__":
                continue
            if oid in removed or oid not in live_ids:
                to_evict.append(ahash)
        for ahash in to_evict:
            self.evict_texture_hash(ahash)

    def get_live_object_ids(self) -> set[str] | None:
        if self.last_scene_state is None:
            return None
        return {
            str(o.get("object_id"))
            for o in (self.last_scene_state.get("objects") or [])
            if isinstance(o, dict) and o.get("object_id")
        }

    def next_color(self) -> str:
        color = PEER_COLORS[self._color_index % len(PEER_COLORS)]
        self._color_index += 1
        return color

    def is_empty(self) -> bool:
        return len(self.peers) == 0

    def broadcast_json(
        self,
        payload: dict[str, Any],
        exclude_id: str | None = None,
        only_role: str | None = None,
        drop_if_full: bool = False,
    ) -> None:
        raw = _safe_json_bytes(payload)
        for peer_id, peer in list(self.peers.items()):
            if peer_id == exclude_id:
                continue
            if only_role is not None and peer.role != only_role:
                continue
            peer.conn.enqueue_frame(OP_TEXT, raw, drop_if_full=drop_if_full)

    def broadcast_binary(
        self,
        data: bytes,
        exclude_id: str | None = None,
        only_role: str | None = "client",
        drop_if_full: bool = False,
    ) -> None:
        for peer_id, peer in list(self.peers.items()):
            if peer_id == exclude_id:
                continue
            if only_role is not None and peer.role != only_role:
                continue
            if drop_if_full:
                peer.conn.enqueue_frame(OP_BINARY, data, drop_if_full=True)
            else:
                peer.conn.send_binary(data)

    def acquire_lease(self, peer: Peer, object_id: str) -> tuple[bool, ObjectLease | None]:
        now = time.time()
        existing = self.leases.get(object_id)
        if existing and existing.expires_at > now and existing.owner_id != peer.peer_id:
            return False, existing
        already_owned = existing is not None and existing.expires_at > now and existing.owner_id == peer.peer_id
        if not already_owned:
            active_owned = sum(
                1 for l in self.leases.values() if l.owner_id == peer.peer_id and l.expires_at > now
            )
            if active_owned >= MAX_LEASES_PER_PEER:
                return False, None

        lease = ObjectLease(
            object_id=object_id,
            owner_id=peer.peer_id,
            owner_name=peer.name,
            owner_color=peer.color,
            expires_at=now + self.lease_ttl,
        )
        self.leases[object_id] = lease
        self.broadcast_json({
            "type": "lease_update",
            "object_id": object_id,
            "owner_id": lease.owner_id,
            "owner_name": lease.owner_name,
            "owner_color": lease.owner_color,
            "expires_at": lease.expires_at,
        })
        return True, lease

    def release_lease(self, peer_id: str, object_id: str, force: bool = False) -> bool:
        existing = self.leases.get(object_id)
        if not existing:
            return False
        if not force and existing.owner_id != peer_id:
            return False
        del self.leases[object_id]
        self.broadcast_json({
            "type": "lease_update",
            "object_id": object_id,
            "owner_id": None,
            "owner_name": None,
            "owner_color": None,
            "expires_at": 0.0,
        })
        return True

    def release_all_leases_for(self, peer_id: str) -> None:
        owned = [oid for oid, lease in self.leases.items() if lease.owner_id == peer_id]
        for oid in owned:
            self.release_lease(peer_id, oid, force=True)

    def expire_stale_leases(self, now: float) -> None:
        expired = [oid for oid, lease in self.leases.items() if lease.expires_at <= now]
        for oid in expired:
            del self.leases[oid]
            self.broadcast_json({
                "type": "lease_update",
                "object_id": oid,
                "owner_id": None,
                "owner_name": None,
                "owner_color": None,
                "expires_at": 0.0,
            })

    def leases_snapshot(self) -> dict[str, Any]:
        now = time.time()
        return {
            oid: lease.to_dict()
            for oid, lease in self.leases.items()
            if lease.expires_at > now
        }


# ---------------------------------------------------------------------------
# Relay Server
# ---------------------------------------------------------------------------

class SpatialBlendRelay:
    """Zero-dependency asyncio WebSocket relay server for SpatialBlend."""

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8765,
        lease_ttl: float = DEFAULT_LEASE_TTL,
        password: str = "",
        tls_cert: str = "",
        tls_key: str = "",
        host_token: str = "",
        idle_ping_s: float = DEFAULT_IDLE_PING_SEC,
        idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_SEC,
        max_connections_per_ip: int | None = None,
        auth_lockout_threshold: int = AUTH_LOCKOUT_THRESHOLD,
        auth_backoff_base_s: float = AUTH_BACKOFF_BASE_SEC,
        trust_proxy: bool | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.lease_ttl = lease_ttl
        self.idle_ping_s = max(0.0, float(idle_ping_s))
        self.idle_timeout_s = max(0.0, float(idle_timeout_s))
        self._max_connections_per_ip = max_connections_per_ip
        self._auth_lockout_threshold = max(1, int(auth_lockout_threshold))
        self._auth_backoff_base_s = max(0.05, float(auth_backoff_base_s))
        if trust_proxy is None:
            self.trust_proxy = bool(
                os.environ.get("FLY_APP_NAME")
                or os.environ.get("FLY_ALLOC_ID")
                or os.environ.get("SPATIALBLEND_TRUST_PROXY") == "1"
            )
        else:
            self.trust_proxy = bool(trust_proxy)
        self._password_bytes: bytes = password.encode("utf-8") if password else b""
        self._host_token_bytes: bytes = host_token.strip().encode("utf-8") if host_token.strip() else b""
        self.tls_cert = tls_cert.strip()
        self.tls_key = tls_key.strip()
        self.rooms: dict[str, Room] = {}
        self._ip_connections: dict[str, int] = {}
        self._auth_failures: dict[tuple[str, str], tuple[int, float, float]] = {}
        self.started_at = time.time()
        self._server: asyncio.AbstractServer | None = None
        self._janitor_task: asyncio.Task[None] | None = None

    def _is_auth_locked(self, client_ip: str, room_name: str) -> bool:
        rec = self._auth_failures.get((client_ip, room_name))
        if rec is None:
            return False
        fails, locked_until, _last_ts = rec
        return fails >= self._auth_lockout_threshold and time.monotonic() < locked_until

    def _record_auth_failure(self, client_ip: str, room_name: str) -> int:
        now_m = time.monotonic()
        key = (client_ip, room_name)
        prev = self._auth_failures.get(key)
        if prev is not None and (now_m - prev[2]) <= AUTH_FAIL_WINDOW_RESET_SEC:
            fails = prev[0] + 1
        else:
            fails = 1
        locked_until = 0.0
        if fails >= self._auth_lockout_threshold:
            backoff = min(
                AUTH_BACKOFF_MAX_SEC,
                self._auth_backoff_base_s * (2 ** (fails - self._auth_lockout_threshold)),
            )
            locked_until = now_m + backoff
        self._auth_failures[key] = (fails, locked_until, now_m)
        return fails

    def _clear_auth_failures(self, client_ip: str, room_name: str) -> None:
        self._auth_failures.pop((client_ip, room_name), None)

    def get_or_create_room(self, room_name: str) -> Room:
        room = self.rooms.get(room_name)
        if room is None:
            room = Room(room_name, lease_ttl=self.lease_ttl)
            self.rooms[room_name] = room
            logger.info("Created room '%s'", room_name)
        return room

    def cleanup_room_if_empty(self, room_name: str) -> None:
        room = self.rooms.get(room_name)
        if room and room.is_empty():
            del self.rooms[room_name]
            logger.info("Removed empty room '%s'", room_name)

    async def start(self) -> None:
        ssl_ctx: ssl.SSLContext | None = None
        if self.tls_cert and self.tls_key:
            ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ssl_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ssl_ctx.load_cert_chain(certfile=self.tls_cert, keyfile=self.tls_key)

        self._server = await asyncio.start_server(
            self._handle_tcp_client, self.host, self.port, ssl=ssl_ctx
        )
        self._janitor_task = asyncio.create_task(self._lease_janitor_loop())
        addrs = ", ".join(str(sock.getsockname()) for sock in (self._server.sockets or []))
        proto_tag = "wss:// TLS" if ssl_ctx is not None else "ws:// plaintext"
        auth_tag = "password-protected" if self._password_bytes else "open"
        logger.info(
            "SpatialBlend Relay listening on %s (%s, %s, protocol v%d)",
            addrs,
            proto_tag,
            auth_tag,
            PROTOCOL_VERSION,
        )

    async def stop(self) -> None:
        if self._janitor_task:
            self._janitor_task.cancel()
            try:
                await self._janitor_task
            except asyncio.CancelledError:
                pass
        for room in list(self.rooms.values()):
            for peer in list(room.peers.values()):
                await peer.conn.close(1001, "Server shutting down")
        if self._server:
            self._server.close()
            await self._server.wait_closed()
        logger.info("SpatialBlend Relay stopped")

    async def _lease_janitor_loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            now = time.time()
            for room in list(self.rooms.values()):
                room.expire_stale_leases(now)
            now_m = time.monotonic()
            for key, (_fails, locked_until, last_ts) in list(self._auth_failures.items()):
                if now_m >= locked_until and (now_m - last_ts) > AUTH_FAIL_WINDOW_RESET_SEC:
                    self._auth_failures.pop(key, None)

    async def _handle_tcp_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """Perform HTTP -> RFC-6455 WebSocket upgrade (or answer GET /health)."""
        sock = writer.get_extra_info("socket")
        if sock is not None:
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                if hasattr(socket, "TCP_KEEPIDLE"):
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 20)
                if hasattr(socket, "TCP_KEEPINTVL"):
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 10)
                if hasattr(socket, "TCP_KEEPCNT"):
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
            except OSError:
                pass

        try:
            raw_headers = await asyncio.wait_for(
                reader.readuntil(b"\r\n\r\n"), timeout=10.0
            )
        except Exception:
            writer.close()
            return

        header_text = raw_headers.decode("iso-8859-1", errors="replace")
        lines = header_text.split("\r\n")
        if not lines:
            writer.close()
            return

        request_parts = lines[0].split(" ")
        if len(request_parts) < 2:
            writer.close()
            return
        method, target = request_parts[0], request_parts[1]
        parsed_url = urlparse(target)

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        # Lightweight HTTP health endpoint for Docker/Fly.io/VPS liveness probes.
        # Redact active room names and per-room password status from unauthenticated responses.
        if method == "GET" and parsed_url.path in ("/health", "/") and "sec-websocket-key" not in headers:
            body = json.dumps({
                "status": "ok",
                "protocol_version": PROTOCOL_VERSION,
                "tls_enabled": bool(self.tls_cert and self.tls_key),
                "auth_required": bool(self._password_bytes),
                "uptime_sec": round(time.time() - self.started_at, 2),
                "rooms_count": len(self.rooms),
                "peers_total": sum(len(r.peers) for r in self.rooms.values()),
            }).encode("utf-8")
            response = (
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: application/json\r\n"
                + f"Content-Length: {len(body)}\r\n".encode("ascii")
                + b"Connection: close\r\n\r\n"
                + body
            )
            writer.write(response)
            await writer.drain()
            writer.close()
            return

        ws_key = headers.get("sec-websocket-key")
        upgrade = headers.get("upgrade", "").lower()
        if method != "GET" or upgrade != "websocket" or not ws_key:
            writer.write(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()
            return

        peername = writer.get_extra_info("peername")
        peer_ip = str(peername[0]) if isinstance(peername, (tuple, list)) and peername else "unknown"
        forwarded_ip = ""
        if self.trust_proxy:
            forwarded_ip = (
                headers.get("fly-client-ip")
                or headers.get("x-forwarded-for", "").split(",")[0].strip()
            )
        client_ip = forwarded_ip or peer_ip

        ip_cap = (
            self._max_connections_per_ip
            if self._max_connections_per_ip is not None
            else MAX_CONNECTIONS_PER_IP
        )
        if self._ip_connections.get(client_ip, 0) >= max(1, int(ip_cap)):
            logger.warning("Rejected connection from %s: per-IP cap (%d) reached", client_ip, ip_cap)
            writer.write(b"HTTP/1.1 429 Too Many Requests\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()
            return

        accept_digest = hashlib.sha1((ws_key + WS_GUID).encode("ascii")).digest()
        accept_key = base64.b64encode(accept_digest).decode("ascii")
        handshake = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept_key}\r\n"
            "\r\n"
        ).encode("ascii")
        writer.write(handshake)
        await writer.drain()

        query = parse_qs(parsed_url.query)
        default_room = (query.get("room") or ["default"])[0].strip() or "default"

        self._ip_connections[client_ip] = self._ip_connections.get(client_ip, 0) + 1
        try:
            conn = WebSocketConnection(reader, writer, remote_ip=forwarded_ip)
            await self._run_peer_session(conn, default_room, client_ip=client_ip)
        finally:
            remaining = self._ip_connections.get(client_ip, 1) - 1
            if remaining <= 0:
                self._ip_connections.pop(client_ip, None)
            else:
                self._ip_connections[client_ip] = remaining

    async def _run_peer_session(
        self, conn: WebSocketConnection, default_room: str, client_ip: str = "unknown"
    ) -> None:
        peer: Peer | None = None
        room: Room | None = None

        try:
            # First frame MUST be a JSON `hello` message.
            opcode, raw = await asyncio.wait_for(conn.recv_message(), timeout=15.0)
            if opcode != OP_TEXT:
                await conn.close(1002, "Expected JSON hello message")
                return
            try:
                hello = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                await conn.close(1002, "Malformed JSON hello message")
                return
            if not isinstance(hello, dict) or hello.get("type") != "hello":
                await conn.close(1002, "First message must be type=hello")
                return

            role = str(hello.get("role", "client")).lower()
            if role not in ("client", "host"):
                await conn.close(1002, "Invalid role; expected 'client' or 'host'")
                return

            room_name = str(hello.get("room") or default_room).strip()[:64] or "default"
            if self._is_auth_locked(client_ip, room_name):
                logger.warning("Rate-limited auth attempt from %s (room='%s')", client_ip, room_name)
                conn.send_json({
                    "type": "error",
                    "code": "auth_rate_limited",
                    "message": "Too many failed auth attempts; try again later",
                })
                await conn.close(4001, "Too many failed auth attempts")
                return

            existing_room = self.rooms.get(room_name)
            if existing_room is None and len(self.rooms) >= MAX_ROOMS:
                conn.send_json({"type": "error", "code": "server_full", "message": "Relay room capacity reached"})
                await conn.close(4008, "Relay room capacity reached")
                return
            if existing_room is not None:
                replacing_existing_host = (role == "host" and existing_room.host is not None)
                if not replacing_existing_host and len(existing_room.peers) >= MAX_PEERS_PER_ROOM:
                    conn.send_json({"type": "error", "code": "room_full", "message": "Room is full"})
                    await conn.close(4008, "Room is full")
                    return
            required_pw_bytes = self._password_bytes or (
                existing_room.password_bytes if existing_room is not None else b""
            )

            authed_pw_bytes = b""
            # Optional HMAC-SHA256 challenge-response authentication (never sends password in plaintext).
            if required_pw_bytes:
                nonce = secrets.token_hex(32)
                conn.send_json({"type": "auth_required", "nonce": nonce})
                try:
                    auth_op, auth_raw = await asyncio.wait_for(conn.recv_message(), timeout=12.0)
                    auth_msg = json.loads(auth_raw.decode("utf-8")) if auth_op == OP_TEXT else {}
                except Exception:
                    self._record_auth_failure(client_ip, room_name)
                    await conn.close(4001, "Authentication timed out")
                    return
                if not isinstance(auth_msg, dict) or auth_msg.get("type") != "auth":
                    self._record_auth_failure(client_ip, room_name)
                    await asyncio.sleep(0.35)
                    conn.send_json({"type": "error", "code": "auth_failed", "message": "Authentication required"})
                    await conn.close(4001, "Authentication required")
                    return
                proof = str(auth_msg.get("proof", "")).strip().lower()
                expected = hmac.new(
                    required_pw_bytes,
                    f"{nonce}:{room_name}:{role}".encode("utf-8"),
                    hashlib.sha256,
                ).hexdigest()
                if not proof or not hmac.compare_digest(expected, proof):
                    self._record_auth_failure(client_ip, room_name)
                    logger.warning("Rejected unauthenticated %s from %s (room='%s')", role, conn.remote_addr, room_name)
                    await asyncio.sleep(0.35)
                    conn.send_json({"type": "error", "code": "auth_failed", "message": "Invalid host password"})
                    await conn.close(4001, "Invalid host password")
                    return
                authed_pw_bytes = required_pw_bytes
                self._clear_auth_failures(client_ip, room_name)

            # Atomic capacity re-check after auth awaits (prevents TOCTOU race on MAX_ROOMS/MAX_PEERS_PER_ROOM).
            existing_room_now = self.rooms.get(room_name)
            if existing_room_now is None:
                if len(self.rooms) >= MAX_ROOMS:
                    conn.send_json({"type": "error", "code": "server_full", "message": "Relay room capacity reached"})
                    await conn.close(4008, "Relay room capacity reached")
                    return
            else:
                replacing_existing_host = (role == "host" and existing_room_now.host is not None)
                if not replacing_existing_host and len(existing_room_now.peers) >= MAX_PEERS_PER_ROOM:
                    conn.send_json({"type": "error", "code": "room_full", "message": "Room is full"})
                    await conn.close(4008, "Room is full")
                    return

            # Re-verify room password if a host registered one while this peer was completing hello/auth.
            if existing_room_now is not None:
                live_pw = self._password_bytes or existing_room_now.password_bytes
                if live_pw and not (authed_pw_bytes and hmac.compare_digest(authed_pw_bytes, live_pw)):
                    conn.send_json({"type": "error", "code": "auth_failed", "message": "Room password required"})
                    await conn.close(4001, "Room password required")
                    return

            # Once a host token exists, only its holder may claim the host role or configure room secrets.
            existing_host_tok = self._host_token_bytes or (
                existing_room_now.host_token_bytes if existing_room_now is not None else b""
            )
            offered_tok = str(hello.get("host_token") or "").strip().encode("utf-8")
            if role == "host" and existing_host_tok:
                if not hmac.compare_digest(existing_host_tok, offered_tok):
                    self._record_auth_failure(client_ip, room_name)
                    logger.warning("Rejected host without valid token (room='%s')", room_name)
                    conn.send_json({"type": "error", "code": "host_forbidden", "message": "Valid host token required"})
                    await conn.close(4003, "Valid host token required")
                    return
                self._clear_auth_failures(client_ip, room_name)

            room = self.get_or_create_room(room_name)

            if role == "host" and not self._password_bytes and not room.password_bytes:
                req_room_pw = str(hello.get("room_password") or "").strip()
                if req_room_pw:
                    room.password_bytes = req_room_pw.encode("utf-8")
                    authed_pw_bytes = room.password_bytes
            if role == "host" and not self._host_token_bytes:
                req_host_tok = str(hello.get("host_token") or "").strip()
                if req_host_tok and not room.host_token_bytes:
                    room.host_token_bytes = req_host_tok.encode("utf-8")

            # Enforce room_password and host_token retroactively on any pre-existing non-host peers.
            if role == "host":
                active_pw = self._password_bytes or room.password_bytes
                active_tok = self._host_token_bytes or room.host_token_bytes
                for existing_peer in list(room.peers.values()):
                    if existing_peer.role == "host":
                        continue
                    has_valid_host_tok = bool(
                        active_tok
                        and existing_peer.authed_host_token_bytes
                        and hmac.compare_digest(existing_peer.authed_host_token_bytes, active_tok)
                    )
                    if has_valid_host_tok:
                        # Legitimate Cloud Host client connected slightly ahead of Blender with matching host_token.
                        if active_pw:
                            existing_peer.authed_password_bytes = active_pw
                        if not existing_peer.is_host:
                            existing_peer.is_host = True
                            room.session_host_id = existing_peer.peer_id
                            room.broadcast_json({
                                "type": "peer_role_updated",
                                "peer_id": existing_peer.peer_id,
                                "is_host": True,
                            })
                        elif room.session_host_id is None:
                            room.session_host_id = existing_peer.peer_id
                        continue
                    if active_pw and not (
                        existing_peer.authed_password_bytes
                        and hmac.compare_digest(existing_peer.authed_password_bytes, active_pw)
                    ):
                        logger.warning(
                            "Evicting unauthenticated pre-host peer %s from room '%s' after password registration",
                            existing_peer.peer_id,
                            room_name,
                        )
                        existing_peer.is_host = False
                        existing_peer.kicked = True
                        room.peers.pop(existing_peer.peer_id, None)
                        if room.session_host_id == existing_peer.peer_id:
                            room.session_host_id = None
                        room.release_all_leases_for(existing_peer.peer_id)
                        existing_peer.conn.send_json({
                            "type": "error",
                            "code": "auth_failed",
                            "message": "Room password required",
                        })
                        room.broadcast_json({
                            "type": "peer_left",
                            "peer_id": existing_peer.peer_id,
                            "role": existing_peer.role,
                            "host_connected": True,
                        })
                        asyncio.create_task(existing_peer.conn.close(4001, "Room password required"))
                        continue
                    if active_tok and existing_peer.is_host:
                        logger.warning(
                            "Revoking pre-host authority from peer %s in room '%s' (missing valid host_token)",
                            existing_peer.peer_id,
                            room_name,
                        )
                        existing_peer.is_host = False
                        if room.session_host_id == existing_peer.peer_id:
                            room.session_host_id = None
                        room.broadcast_json({
                            "type": "peer_role_updated",
                            "peer_id": existing_peer.peer_id,
                            "is_host": False,
                        })

            # Enforce single active host per room (allow takeover if previous host closed).
            if role == "host" and room.host is not None:
                room.clear_texture_caches()
                if room.host.conn.closed:
                    room.peers.pop(room.host.peer_id, None)
                    room.host = None
                else:
                    # Gracefully displace previous host to support fast restarts.
                    old_host = room.host
                    logger.info(
                        "Replacing active host %s in room '%s'",
                        old_host.peer_id,
                        room_name,
                    )
                    old_host.conn.send_json({
                        "type": "error",
                        "code": "host_replaced",
                        "message": "Another Blender host connected to this room",
                    })
                    # Do not await here: the old session's cleanup could delete the room
                    # before the new host is registered in it.
                    asyncio.create_task(old_host.conn.close(4000, "Replaced by newer host"))
                    room.peers.pop(old_host.peer_id, None)
                    room.host = None

            peer_id = f"{'h' if role == 'host' else 'p'}_{secrets.token_hex(4)}"
            fallback_name = "BlenderHost" if role == "host" else f"Guest-{peer_id[-4:]}"
            display_name = sanitize_display_name(hello.get("display_name") or hello.get("name"), fallback_name)
            req_color = str(hello.get("color") or "").strip()
            color = req_color if (req_color.startswith("#") and len(req_color) == 7) else room.next_color()
            init_mode = normalize_mode(hello.get("mode", "DESKTOP"))
            init_scale = clamp_avatar_scale(hello.get("avatar_scale", 1.0))

            effective_host_tok = self._host_token_bytes or room.host_token_bytes
            authed_tok_bytes = b""
            if role == "host":
                is_host_auth = True
                authed_tok_bytes = effective_host_tok or offered_tok
            elif effective_host_tok:
                is_host_auth = bool(offered_tok) and hmac.compare_digest(effective_host_tok, offered_tok)
                if is_host_auth:
                    authed_tok_bytes = effective_host_tok
            else:
                # Without an explicit --host-token, the first client claiming host controls kicks.
                if room.session_host_id is not None and room.session_host_id not in room.peers:
                    room.session_host_id = None
                is_host_auth = (room.session_host_id is None) and (hello.get("is_host", True) is not False)
                if offered_tok:
                    authed_tok_bytes = offered_tok

            if role == "client" and is_host_auth:
                room.session_host_id = peer_id

            peer = Peer(
                peer_id=peer_id,
                role=role,
                room_name=room_name,
                name=display_name,
                color=color,
                conn=conn,
                is_host=is_host_auth,
                mode=init_mode,
                avatar_scale=init_scale,
                authed_password_bytes=authed_pw_bytes,
                authed_host_token_bytes=authed_tok_bytes,
            )
            room.peers[peer_id] = peer
            if role == "host":
                room.host = peer

            logger.info(
                "Peer joined room='%s' id=%s role=%s is_host=%s name='%s'",
                room_name,
                peer_id,
                role,
                is_host_auth,
                display_name,
            )

            # Send authoritative welcome snapshot.
            conn.send_json({
                "type": "welcome",
                "protocol_version": PROTOCOL_VERSION,
                "peer_id": peer_id,
                "room": room_name,
                "role": role,
                "name": display_name,
                "display_name": display_name,
                "is_host": is_host_auth,
                "mode": init_mode,
                "avatar_scale": init_scale,
                "color": color,
                "host_connected": room.host is not None,
                "peers": [
                    p.public_info()
                    for pid, p in room.peers.items()
                    if pid != peer_id
                ],
                "leases": room.leases_snapshot(),
            })

            # Announce arrival to other peers.
            room.broadcast_json(
                {"type": "peer_joined", "peer": peer.public_info()},
                exclude_id=peer_id,
            )

            # If a client joined, immediately replay cached scene_state + binary meshes,
            # and ask host for a sync if cache is empty.
            if role == "client":
                if room.last_scene_state is not None:
                    conn.send_json(room.last_scene_state)
                # Look each entry up at send time so a replay never sends a stale or removed packet.
                for cache, send in (
                    (room.mesh_cache, conn.send_binary),
                    (room.topology_cache, conn.send_binary),
                    (room.texture_meta_cache, conn.send_json),
                    (room.texture_cache, conn.send_binary),
                ):
                    for cache_key in list(cache):
                        await conn.wait_for_queue_space()
                        cached_item = cache.get(cache_key)
                        if cached_item is not None:
                            send(cached_item)
                if room.host is not None and (not room.mesh_cache or room.dirty_texture_hashes):
                    room.host.conn.send_json({
                        "type": "sync_request",
                        "requester_id": peer_id,
                        "room": room_name,
                    })

            # Main message pump.
            while not peer.kicked:
                opcode, payload = await conn.recv_message_with_idle(
                    self.idle_ping_s, self.idle_timeout_s
                )
                if peer.kicked:
                    break
                if opcode == OP_BINARY:
                    self._handle_binary_frame(room, peer, payload)
                elif opcode == OP_TEXT:
                    try:
                        msg = json.loads(payload.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        conn.send_json({
                            "type": "error",
                            "code": "invalid_json",
                            "message": "Malformed JSON frame",
                        })
                        continue
                    if isinstance(msg, dict):
                        self._handle_json_message(room, peer, msg)

        except (WebSocketClosed, asyncio.TimeoutError, ConnectionError, OSError):
            pass
        except Exception:
            logger.exception("Unhandled error in peer session")
        finally:
            if peer is not None and room is not None:
                was_present = room.peers.pop(peer.peer_id, None) is not None
                if room.host is peer:
                    room.host = None
                    room.clear_texture_caches()
                if room.session_host_id == peer.peer_id:
                    room.session_host_id = None
                if was_present:
                    room.release_all_leases_for(peer.peer_id)
                    if room.host is not None and not room.host.conn.closed and peer.role == "client":
                        room.host.conn.send_json({
                            "type": "peer_left",
                            "peer_id": peer.peer_id,
                        })
                    room.broadcast_json({
                        "type": "peer_left",
                        "peer_id": peer.peer_id,
                        "role": peer.role,
                        "host_connected": room.host is not None,
                    })
                    logger.info(
                        "Peer left room='%s' id=%s role=%s",
                        room.name,
                        peer.peer_id,
                        peer.role,
                    )
                self.cleanup_room_if_empty(room.name)
            await conn.close()

    def _handle_binary_frame(self, room: Room, sender: Peer, payload: bytes) -> None:
        """Route SBVA voice packets from clients to other clients, and host binary streams."""
        if sender.kicked:
            return
        if payload.startswith(SBVA_MAGIC):
            if sender.role != "client":
                return
            rewritten = rewrite_sbva_sender(payload, sender.peer_id)
            if rewritten is None:
                return
            room.broadcast_binary(
                rewritten,
                exclude_id=sender.peer_id,
                only_role="client",
                drop_if_full=True,
            )
            return

        if sender.role != "host":
            sender.conn.send_json({
                "type": "error",
                "code": "forbidden",
                "message": "Only the Blender host can publish binary mesh frames",
            })
            return

        object_id = parse_sbms_object_id(payload)
        if object_id is not None:
            room.mesh_cache[object_id] = payload
        else:
            topo_id = parse_sbtp_object_id(payload)
            if topo_id is not None:
                room.topology_cache[topo_id] = payload
            else:
                sbtx_hdr = parse_sbtx_header(payload)
                if sbtx_hdr is not None:
                    flags, _enc, asset_hash, _rx, _ry, _rw, _rh = sbtx_hdr
                    if flags & (SBTX_FLAG_FULL_TEXTURE | SBTX_FLAG_HDRI_PREVIEW):
                        room.cache_texture_packet(asset_hash, payload)
                    elif flags & SBTX_FLAG_DIRTY_TILE:
                        room.dirty_texture_hashes.add(asset_hash)

        # Live window frames show the host's desktop Blender UI: session host only.
        if payload.startswith(b"SBVP"):
            for viewer in list(room.peers.values()):
                if viewer.role == "client" and viewer.is_host:
                    viewer.conn.enqueue_frame(OP_BINARY, payload, drop_if_full=True)
            return

        # Fan out directly to all connected Godot clients in the room.
        room.broadcast_binary(payload, exclude_id=sender.peer_id, only_role="client")

    def _handle_json_message(self, room: Room, sender: Peer, msg: dict[str, Any]) -> None:
        if sender.kicked:
            return
        mtype = msg.get("type")

        if mtype == "ping":
            raw_t = msg.get("t")
            try:
                t_val = float(raw_t) if raw_t is not None else time.time()
                if not math.isfinite(t_val):
                    t_val = time.time()
            except (TypeError, ValueError):
                t_val = time.time()
            sender.conn.send_json({"type": "pong", "t": t_val})
            return

        if mtype == "presence":
            raw_tool = "".join(ch for ch in str(msg.get("tool") or "") if ch >= " " and ch != "\x7f").strip()[:32]
            tool = raw_tool or sender.tool
            sender.tool = tool
            mode = normalize_mode(msg.get("mode", sender.mode))
            sender.mode = mode
            if "display_name" in msg or "name" in msg:
                sender.name = sanitize_display_name(msg.get("display_name") or msg.get("name"), sender.name)
            avatar_scale = clamp_avatar_scale(msg.get("avatar_scale", sender.avatar_scale), sender.avatar_scale)
            sender.avatar_scale = avatar_scale
            head_xform = normalize_head_transform(msg.get("head_transform"), msg.get("camera"))
            primary_ptr = normalize_pointer(msg.get("primary_pointer"), msg.get("cursor"), force_inactive=False)
            secondary_ptr = normalize_pointer(
                msg.get("secondary_pointer"),
                None,
                force_inactive=(mode != "VR"),
            )
            out = {
                "type": "presence",
                "peer_id": sender.peer_id,
                "name": sender.name,
                "display_name": sender.name,
                "is_host": sender.is_host,
                "color": sender.color,
                "mode": mode,
                "avatar_scale": avatar_scale,
                "tool": tool,
                "head_transform": head_xform,
                "primary_pointer": primary_ptr,
                "secondary_pointer": secondary_ptr,
                "camera": head_xform,
                "cursor": {
                    "pos": primary_ptr["end_point"],
                    "ray_origin": primary_ptr["origin"],
                    "active": primary_ptr["active"],
                },
            }
            # Presence is high-frequency ephemeral telemetry: drop if a peer's queue backs up.
            room.broadcast_json(out, exclude_id=sender.peer_id, drop_if_full=True)
            return

        if mtype == "kick_peer":
            self.kick_peer(
                room,
                sender,
                str(msg.get("target_peer_id") or "").strip(),
                str(msg.get("reason") or "Removed by session host"),
            )
            return

        if mtype == "lease_acquire":
            object_id = str(msg.get("object_id") or "").strip()
            if not object_id:
                return
            live_ids = room.get_live_object_ids()
            if live_ids is not None and object_id not in live_ids:
                sender.conn.send_json({
                    "type": "lease_denied",
                    "object_id": object_id,
                    "owner_id": None,
                    "owner_name": "Object not found",
                    "owner_color": None,
                    "expires_at": 0.0,
                })
                return
            ok, lease = room.acquire_lease(sender, object_id)
            if not ok:
                sender.conn.send_json({
                    "type": "lease_denied",
                    "object_id": object_id,
                    "owner_id": lease.owner_id if lease is not None else None,
                    "owner_name": lease.owner_name if lease is not None else f"Lease limit ({MAX_LEASES_PER_PEER}) reached",
                    "owner_color": lease.owner_color if lease is not None else None,
                    "expires_at": lease.expires_at if lease is not None else 0.0,
                })
            return

        if mtype == "lease_release":
            object_id = str(msg.get("object_id") or "").strip()
            if object_id:
                room.release_lease(sender.peer_id, object_id)
            return

        if mtype == "cmd":
            self._handle_modeling_command(room, sender, msg)
            return

        if mtype == "scene_state":
            if sender.role != "host":
                return
            room.last_scene_state = msg
            removed_ids: set[str] = set()
            for removed_id in msg.get("removed") or []:
                rid = str(removed_id)
                removed_ids.add(rid)
                room.mesh_cache.pop(rid, None)
                room.topology_cache.pop(rid, None)
                room.release_lease("", rid, force=True)
            # Prune stale mesh/topology/texture cache entries and leases no longer in the authoritative manifest.
            live_ids = {
                str(o.get("object_id"))
                for o in (msg.get("objects") or [])
                if isinstance(o, dict) and o.get("object_id")
            }
            for cached_id in list(room.mesh_cache.keys()):
                if cached_id not in live_ids:
                    room.mesh_cache.pop(cached_id, None)
            for cached_id in list(room.topology_cache.keys()):
                if cached_id not in live_ids:
                    room.topology_cache.pop(cached_id, None)
            for leased_id in list(room.leases.keys()):
                if leased_id not in live_ids:
                    room.release_lease("", leased_id, force=True)
            room.prune_textures_for_live_objects(live_ids, removed_ids)
            room.broadcast_json(msg, exclude_id=sender.peer_id, only_role="client")
            return

        if mtype == "cmd_ack":
            if sender.role != "host":
                return
            ack_req_id = str(msg.get("req_id") or "")
            was_revert_req = ack_req_id in room.pending_revert_req_ids
            room.pending_revert_req_ids.discard(ack_req_id)
            if msg.get("ok") is True:
                ack_op = str(msg.get("op") or "").strip().lower()
                ack_action = str(msg.get("action") or "").strip().lower()
                ack_msg = str(msg.get("message") or "").strip().lower()
                if (
                    ack_op in ("new_scene", "open_blend")
                    or was_revert_req
                    or (ack_op == "blend_data_ops" and (ack_action == "revert" or "revert" in ack_msg))
                ):
                    room.clear_texture_caches()
            room.broadcast_json(msg, exclude_id=sender.peer_id, only_role="client")
            return

        if mtype in HOST_BROADCAST_EVENTS:
            if sender.role != "host":
                return
            if mtype == "sbtx_meta" and "asset_hash" in msg:
                kind = str(msg.get("kind") or "").strip().lower()
                oid = str(msg.get("object_id") or "").strip()
                if kind != "render_result" and oid != "__RENDER_RESULT__":
                    try:
                        ahash = int(msg["asset_hash"])
                        room.texture_meta_cache[ahash] = msg
                        if oid:
                            room.texture_hash_to_object[ahash] = oid
                    except (TypeError, ValueError):
                        pass
            room.broadcast_json(msg, exclude_id=sender.peer_id, only_role="client")
            return

        sender.conn.send_json({
            "type": "error",
            "code": "unknown_type",
            "message": f"Unsupported message type: {mtype!r}",
        })

    def kick_peer(
        self,
        room: Room,
        requester: Peer,
        target_peer_id: str,
        reason: str = "Removed by session host",
    ) -> bool:
        """Authoritatively kick a remote peer (validates requesting peer is session host)."""
        if not (requester.is_host or requester.role == "host"):
            logger.warning(
                "Rejected unauthorized kick_peer from non-host peer=%s name='%s' targeting=%s",
                requester.peer_id,
                requester.name,
                target_peer_id,
            )
            requester.conn.send_json({
                "type": "error",
                "code": "kick_denied",
                "message": "Only the session host can kick peers",
            })
            return False

        if not target_peer_id or target_peer_id == requester.peer_id:
            requester.conn.send_json({
                "type": "error",
                "code": "invalid_kick_target",
                "message": "Cannot kick yourself or an empty peer_id",
            })
            return False

        target = room.peers.get(target_peer_id)
        if target is None or target.role == "host":
            requester.conn.send_json({
                "type": "error",
                "code": "invalid_kick_target",
                "message": f"Peer '{target_peer_id}' is not kickable",
            })
            return False

        clean_reason = (
            "".join(ch for ch in str(reason or "") if ch >= " " and ch != "\x7f").strip()[:120]
            or "Removed by session host"
        )
        target.kicked = True
        room.peers.pop(target_peer_id, None)
        if room.session_host_id == target_peer_id:
            room.session_host_id = None

        # Notify target first, release locks, notify Blender host & remaining peers, then close transport.
        target.conn.send_json({
            "type": "KICKED",
            "reason": clean_reason,
            "by": requester.name,
        })
        room.release_all_leases_for(target_peer_id)
        if room.host is not None and not room.host.conn.closed:
            room.host.conn.send_json({
                "type": "peer_kicked",
                "peer_id": target_peer_id,
                "reason": clean_reason,
            })
        room.broadcast_json({
            "type": "peer_left",
            "peer_id": target_peer_id,
            "role": target.role,
            "host_connected": room.host is not None,
            "kicked": True,
        })
        logger.info(
            "Host %s kicked peer %s ('%s') from room '%s': %s",
            requester.peer_id,
            target_peer_id,
            target.name,
            room.name,
            clean_reason,
        )

        async def _close_kicked() -> None:
            await asyncio.sleep(0.08)
            await target.conn.close(4003, clean_reason[:100])

        asyncio.create_task(_close_kicked())
        return True

    def _handle_modeling_command(self, room: Room, sender: Peer, msg: dict[str, Any]) -> None:
        req_id = str(msg.get("req_id") or secrets.token_hex(4))
        op = str(msg.get("op") or "").strip()
        object_id = str(msg.get("object_id") or "").strip()

        if room.host is None or room.host.conn.closed:
            sender.conn.send_json({
                "type": "cmd_ack",
                "req_id": req_id,
                "sender_id": sender.peer_id,
                "ok": False,
                "op": op,
                "object_id": object_id,
                "message": "No Blender host connected to this room",
            })
            return

        # The host lowercases op names, so compare the same way here.
        op = op.lower()
        raw_params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        # Resolve dispatch_f3_op inner target so F3 cannot bypass host-only, history, or lease guards.
        effective_op = op
        effective_params = raw_params
        if op == "dispatch_f3_op":
            f3_op = str(raw_params.get("f3_op") or raw_params.get("op_id") or "").strip().lower()
            inner_params = raw_params.get("params") if isinstance(raw_params.get("params"), dict) else {}
            if f3_op == "dispatch_f3_op" or f3_op.startswith("portal_"):
                sender.conn.send_json({
                    "type": "cmd_ack",
                    "req_id": req_id,
                    "sender_id": sender.peer_id,
                    "ok": False,
                    "op": op,
                    "object_id": object_id,
                    "message": f"Operator '{f3_op}' is not allowed via F3 dispatch",
                })
                return
            if f3_op and "." not in f3_op:
                effective_op = f3_op
                effective_params = inner_params

        if effective_op.startswith("portal_") and not sender.is_host:
            sender.conn.send_json({
                "type": "cmd_ack",
                "req_id": req_id,
                "sender_id": sender.peer_id,
                "ok": False,
                "op": op,
                "object_id": object_id,
                "message": "Only the session host can use the live Blender window",
            })
            return

        op_action = str(effective_params.get("action") or "").strip().lower()
        is_revert = (effective_op == "blend_data_ops" and op_action == "revert")
        is_batch_rename = (effective_op == "blend_data_ops" and op_action == "batch_rename")
        is_host_only_blend_data = (
            effective_op == "blend_data_ops" and op_action in HOST_ONLY_BLEND_DATA_ACTIONS
        )
        if (
            effective_op in HOST_ONLY_FILE_OPS
            or effective_op in HOST_ONLY_DISK_PROCESS_OPS
            or is_host_only_blend_data
        ):
            if not sender.is_host:
                sender.conn.send_json({
                    "type": "cmd_ack",
                    "req_id": req_id,
                    "sender_id": sender.peer_id,
                    "ok": False,
                    "op": op,
                    "object_id": object_id,
                    "message": f"Only the session host can execute '{effective_op}'",
                })
                return

        now_l = time.time()
        # Room-level guard: global file/history/batch-rename ops cannot run while another peer holds an active lease.
        if (
            effective_op in HOST_ONLY_FILE_OPS
            or effective_op in ROOM_HISTORY_OPS
            or is_revert
            or is_batch_rename
        ):
            for l_oid, cur_lease in list(room.leases.items()):
                if cur_lease.expires_at <= now_l:
                    room.release_lease("", l_oid, force=True)
                elif cur_lease.owner_id != sender.peer_id:
                    sender.conn.send_json({
                        "type": "cmd_ack",
                        "req_id": req_id,
                        "sender_id": sender.peer_id,
                        "ok": False,
                        "op": op,
                        "object_id": l_oid,
                        "message": f"Cannot run '{effective_op}' while '{l_oid}' is currently leased by {cur_lease.owner_name}",
                    })
                    return

        # Soft-lock check on object-mutating operations (single object or multi-object batch).
        if effective_op in LEASE_GUARDED_OPS:
            lease_targets: list[str] = []
            if object_id:
                lease_targets.append(object_id)
            param_oid = str(effective_params.get("object_id") or "").strip()
            if param_oid and param_oid not in lease_targets:
                lease_targets.append(param_oid)
            if effective_op in MULTI_OBJECT_LEASE_OPS:
                t_items = effective_params.get("transforms")
                if isinstance(t_items, list):
                    for rec in t_items:
                        if isinstance(rec, dict):
                            tid = str(rec.get("object_id") or "").strip()
                            if tid and tid not in lease_targets:
                                lease_targets.append(tid)
                for list_key in ("object_ids", "source_ids", "selected_objects", "targets"):
                    oid_list = effective_params.get(list_key)
                    if isinstance(oid_list, str):
                        tid = oid_list.strip()
                        if tid and tid not in lease_targets:
                            lease_targets.append(tid)
                    elif isinstance(oid_list, list):
                        for tid_raw in oid_list:
                            tid = str(tid_raw or "").strip()
                            if tid and tid not in lease_targets:
                                lease_targets.append(tid)
                for single_key in ("armature_name", "armature_id", "mesh_id", "object_name"):
                    tid = str(effective_params.get(single_key) or "").strip()
                    if tid and tid not in lease_targets:
                        lease_targets.append(tid)
            for l_oid in lease_targets:
                cur_lease = room.leases.get(l_oid)
                if cur_lease is not None:
                    if cur_lease.expires_at <= now_l:
                        room.release_lease("", l_oid, force=True)
                    elif cur_lease.owner_id != sender.peer_id:
                        sender.conn.send_json({
                            "type": "cmd_ack",
                            "req_id": req_id,
                            "sender_id": sender.peer_id,
                            "ok": False,
                            "op": op,
                            "object_id": l_oid,
                            "message": f"Object '{l_oid}' is currently leased by {cur_lease.owner_name}",
                        })
                        return
            live_ids = room.get_live_object_ids()
            for l_oid in lease_targets:
                if live_ids is not None and l_oid not in live_ids:
                    continue
                ok, lease = room.acquire_lease(sender, l_oid)
                if not ok:
                    msg_text = (
                        f"Object '{l_oid}' is currently leased by {lease.owner_name}"
                        if lease is not None
                        else f"Peer lease limit ({MAX_LEASES_PER_PEER}) reached"
                    )
                    sender.conn.send_json({
                        "type": "cmd_ack",
                        "req_id": req_id,
                        "sender_id": sender.peer_id,
                        "ok": False,
                        "op": op,
                        "object_id": l_oid,
                        "message": msg_text,
                    })
                    return

        if is_revert:
            if len(room.pending_revert_req_ids) >= 64:
                room.pending_revert_req_ids.clear()
            room.pending_revert_req_ids.add(req_id)

        clean_params = {
            k: v for k, v in raw_params.items()
            if k not in ("_sender_id", "_sender_is_host", "sender_is_host")
        }
        if op == "dispatch_f3_op" and isinstance(clean_params.get("params"), dict):
            clean_params["params"] = {
                k: v for k, v in clean_params["params"].items()
                if k not in ("_sender_id", "_sender_is_host", "sender_is_host")
            }
        forwarded = {
            "type": "cmd",
            "req_id": req_id,
            "sender_id": sender.peer_id,
            "sender_name": sender.name,
            "sender_is_host": bool(sender.is_host),
            "op": op,
            "object_id": object_id,
            "params": clean_params,
        }
        room.host.conn.send_json(forwarded)


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------

async def _run_server(
    host: str,
    port: int,
    lease_ttl: float,
    password: str = "",
    tls_cert: str = "",
    tls_key: str = "",
    host_token: str = "",
) -> None:
    relay = SpatialBlendRelay(
        host=host,
        port=port,
        lease_ttl=lease_ttl,
        password=password,
        tls_cert=tls_cert,
        tls_key=tls_key,
        host_token=host_token,
    )
    await relay.start()

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    saved_handlers: list[tuple[int, Any]] = []
    for sig_name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            try:
                prev = signal.getsignal(sig)
                signal.signal(
                    sig,
                    lambda _signum, _frame: None if loop.is_closed() else loop.call_soon_threadsafe(stop_event.set),
                )
                saved_handlers.append((sig, prev))
            except (ValueError, OSError):
                pass

    try:
        await stop_event.wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        for sig, prev in saved_handlers:
            try:
                signal.signal(sig, prev)
            except (ValueError, OSError):
                pass
        await relay.stop()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="SpatialBlend Zero-Dependency Asyncio WebSocket Relay Server"
    )
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")), help="Bind port (default: $PORT or 8765)")
    parser.add_argument(
        "--lease-ttl",
        type=float,
        default=DEFAULT_LEASE_TTL,
        help=f"Soft object lease TTL in seconds (default: {DEFAULT_LEASE_TTL})",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("SPATIALBLEND_PASSWORD", ""),
        help="Optional host password for HMAC-SHA256 peer authentication (or set SPATIALBLEND_PASSWORD)",
    )
    parser.add_argument(
        "--tls-cert",
        default=os.environ.get("SPATIALBLEND_TLS_CERT", ""),
        help="Path to PEM TLS certificate to enable wss:// encryption",
    )
    parser.add_argument(
        "--tls-key",
        default=os.environ.get("SPATIALBLEND_TLS_KEY", ""),
        help="Path to PEM TLS private key to enable wss:// encryption",
    )
    parser.add_argument(
        "--host-token",
        default=os.environ.get("SPATIALBLEND_HOST_TOKEN", ""),
        help="Optional secret token authenticating the session host client for kick authority",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging verbosity",
    )
    args = parser.parse_args()
    logging.getLogger().setLevel(getattr(logging, args.log_level))

    if bool(args.tls_cert) != bool(args.tls_key):
        parser.error("Both --tls-cert and --tls-key must be provided together.")

    try:
        asyncio.run(
            _run_server(
                args.host,
                args.port,
                args.lease_ttl,
                password=args.password,
                tls_cert=args.tls_cert,
                tls_key=args.tls_key,
                host_token=args.host_token,
            )
        )
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
