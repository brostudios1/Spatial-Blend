#!/usr/bin/env python3
"""
SpatialBlend Pro Geometry, RNA Inspector, Sculpt, Rigging & Scene Engine (Blender 4.x / 5.x).

Implements the full Blender production pipeline in VR & Multiplayer:
  Milestone 1 — Dynamic RNA Inspector + Modifier Stack + Outliner + .blend/.glb I/O
  Milestone 2 — Proportional Editing (falloff sphere) + Loop Cut / Edge Loop Select /
                Fill / Dissolve + Live Boolean Cutters
  Milestone 3 — 3D Mid-Air Curves/Tubes + 6-DoF Sculpt Brushes + Voxel Remesh +
                6-DoF Avatar Pose Mode + Shape Keys
  Core        — Object/Vertex/Edge/Face selection & transforms, PBR & procedural
                shader nodes, cameras, lights, 19-bone humanoid rig, & still renders
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import logging
import math
import os
import struct
import time
from typing import Any

logger = logging.getLogger("spatialblend.mesh_ops")

try:
    import numpy as np

    HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore[assignment]
    HAS_NUMPY = False

try:
    import bmesh
    import bpy
    from mathutils import Euler, Matrix, Quaternion, Vector

    HAS_BPY = True
except ImportError:
    bmesh = None  # type: ignore[assignment]
    bpy = None  # type: ignore[assignment]
    Euler = Matrix = Quaternion = Vector = None  # type: ignore[assignment]
    HAS_BPY = False


# ---------------------------------------------------------------------------
# SBMS v1 Binary Format Constants & Coordinate Math
# ---------------------------------------------------------------------------

SBMS_MAGIC = b"SBMS"
SBMS_VERSION = 1
SBMS_HEADER_SIZE = 80

SBTP_MAGIC = b"SBTP"
SBTP_VERSION = 1
SBTP_HEADER_SIZE = 48

SBTP_HAS_SEAMS = 0x01
SBTP_HAS_WEIGHTS = 0x02
SBTP_EDIT_ACTIVE = 0x04

FLAG_HAS_NORMALS = 0x01
FLAG_HAS_UVS = 0x02
FLAG_HAS_COLORS = 0x04
FLAG_HAS_EDGES = 0x08

def _pad4(data: bytes) -> bytes:
    rem = len(data) % 4
    return data if rem == 0 else data + (b"\x00" * (4 - rem))


def _pack_bitmask(count: int, selected: set[int]) -> bytes:
    nbytes = (count + 7) // 8
    buf = bytearray(nbytes)
    for idx in selected:
        if 0 <= idx < count:
            buf[idx >> 3] |= 1 << (idx & 7)
    return _pad4(bytes(buf))


def pack_sbtp_packet(
    object_id: str,
    revision: int,
    vert_positions: Any,
    edge_indices: Any,
    face_centers: Any,
    face_normals: Any,
    sel_verts: set[int] | None = None,
    sel_edges: set[int] | None = None,
    sel_faces: set[int] | None = None,
    edit_mode_active: bool = True,
    seam_edges: set[int] | None = None,
    vert_weights_u8: list[int] | None = None,
) -> bytes:
    """Pack raw BMesh Edit-Mode topology (quads/n-gons, verts, selection bitmasks, UV seams, weights) into SBTP v1."""
    name_bytes = object_id.encode("utf-8")
    name_padded = _pad4(name_bytes)

    if HAS_NUMPY:
        vp = np.ascontiguousarray(vert_positions, dtype=np.float32).reshape(-1, 3) if len(vert_positions) else np.zeros((0, 3), dtype=np.float32)
        ei = np.ascontiguousarray(edge_indices, dtype=np.uint32).reshape(-1, 2) if len(edge_indices) else np.zeros((0, 2), dtype=np.uint32)
        fc = np.ascontiguousarray(face_centers, dtype=np.float32).reshape(-1, 3) if len(face_centers) else np.zeros((0, 3), dtype=np.float32)
        fn = np.ascontiguousarray(face_normals, dtype=np.float32).reshape(-1, 3) if len(face_normals) else np.zeros((0, 3), dtype=np.float32)
        v_count = int(vp.shape[0])
        e_count = int(ei.shape[0])
        f_count = int(fc.shape[0])
        vp_bytes = vp.tobytes()
        ei_bytes = ei.tobytes()
        fc_bytes = fc.tobytes()
        fn_bytes = fn.tobytes()
    else:
        v_count = len(vert_positions)
        e_count = len(edge_indices)
        f_count = len(face_centers)
        vp_bytes = b"".join(struct.pack("<3f", *v) for v in vert_positions)
        ei_bytes = b"".join(struct.pack("<2I", *e) for e in edge_indices)
        fc_bytes = b"".join(struct.pack("<3f", *c) for c in face_centers)
        fn_bytes = b"".join(struct.pack("<3f", *n) for n in face_normals)

    sv_mask = _pack_bitmask(v_count, sel_verts or set())
    se_mask = _pack_bitmask(e_count, sel_edges or set())
    sf_mask = _pack_bitmask(f_count, sel_faces or set())

    flags = SBTP_EDIT_ACTIVE if edit_mode_active else 0
    seam_mask = b""
    if seam_edges is not None and len(seam_edges) > 0:
        flags |= SBTP_HAS_SEAMS
        seam_mask = _pack_bitmask(e_count, seam_edges)

    weight_buf = b""
    if vert_weights_u8 is not None and len(vert_weights_u8) == v_count and v_count > 0:
        flags |= SBTP_HAS_WEIGHTS
        weight_buf = _pad4(bytes(max(0, min(255, int(w))) for w in vert_weights_u8))

    header = struct.pack(
        "<4sHHIIIIIIIIII",
        SBTP_MAGIC,
        SBTP_VERSION,
        len(name_bytes),
        int(revision),
        v_count,
        e_count,
        f_count,
        len(sv_mask),
        len(se_mask),
        len(sf_mask),
        flags,
        len(seam_mask),
        len(weight_buf),
    )
    assert len(header) == SBTP_HEADER_SIZE
    return header + name_padded + vp_bytes + ei_bytes + fc_bytes + fn_bytes + sv_mask + se_mask + sf_mask + seam_mask + weight_buf

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RENDERS_DIR = os.path.join(PROJECT_ROOT, "renders")
SAVES_DIR = os.path.join(PROJECT_ROOT, "saves")
EXPORTS_DIR = os.path.join(PROJECT_ROOT, "exports")

RNA_SKIP_PROPS = frozenset({
    "rna_type",
    "name",
    "type",
    "show_viewport",
    "show_render",
    "show_in_editmode",
    "show_on_cage",
    "show_expanded",
    "is_active",
    "is_override_data",
    "use_pin_to_last",
    "persistent_uid",
    "execution_time",
    "use_apply_on_spline",
    "debug_options",
})


def _finite_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _all_finite(seq: Any, expected_len: int) -> bool:
    if not isinstance(seq, (list, tuple)) or len(seq) < expected_len:
        return False
    for i in range(expected_len):
        try:
            if not math.isfinite(float(seq[i])):
                return False
        except (TypeError, ValueError, OverflowError):
            return False
    return True


def blender_vec_to_godot(v: tuple[float, float, float]) -> list[float]:
    return [float(v[0]), float(v[2]), float(-v[1])]


def godot_vec_to_blender(v: list[float] | tuple[float, float, float]) -> tuple[float, float, float]:
    return (_finite_float(v[0], 0.0), -_finite_float(v[2], 0.0), _finite_float(v[1], 0.0))


def blender_scale_to_godot(s: tuple[float, float, float]) -> list[float]:
    return [float(s[0]), float(s[2]), float(s[1])]


def godot_scale_to_blender(s: list[float] | tuple[float, float, float]) -> tuple[float, float, float]:
    return (_finite_float(s[0], 1.0), _finite_float(s[2], 1.0), _finite_float(s[1], 1.0))


def blender_quat_to_godot(q_wxyz: tuple[float, float, float, float]) -> list[float]:
    w, x, y, z = q_wxyz
    return [float(x), float(z), float(-y), float(w)]


def godot_quat_to_blender(q_xyzw: list[float] | tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    qx = _finite_float(q_xyzw[0], 0.0)
    qy = _finite_float(q_xyzw[1], 0.0)
    qz = _finite_float(q_xyzw[2], 0.0)
    qw = _finite_float(q_xyzw[3], 1.0)
    if (qx * qx + qy * qy + qz * qz + qw * qw) < 1e-12:
        return (1.0, 0.0, 0.0, 0.0)
    return (qw, qx, -qz, qy)


def blender_array_to_godot(arr: Any) -> Any:
    out = np.empty_like(arr, dtype=np.float32)
    out[:, 0] = arr[:, 0]
    out[:, 1] = arr[:, 2]
    out[:, 2] = -arr[:, 1]
    return out


def pack_sbms_packet(
    object_id: str,
    revision: int,
    positions: Any,
    indices: Any,
    pos: list[float] | tuple[float, float, float] = (0.0, 0.0, 0.0),
    rot: list[float] | tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0),
    scale: list[float] | tuple[float, float, float] = (1.0, 1.0, 1.0),
    base_color: list[float] | tuple[float, float, float, float] = (0.78, 0.80, 0.84, 1.0),
    normals: Any = None,
    uvs: Any = None,
    colors: Any = None,
    edge_indices: Any = None,
) -> bytes:
    """Pack Godot-native Y-up mesh arrays into a 4-byte-aligned SBMS v1 binary packet."""
    pos_arr = np.ascontiguousarray(positions, dtype="<f4").reshape(-1, 3)
    idx_arr = np.ascontiguousarray(indices, dtype="<u4").reshape(-1)
    v_count = int(pos_arr.shape[0])
    i_count = int(idx_arr.shape[0])

    flags = 0
    chunks: list[bytes] = [pos_arr.tobytes()]

    if normals is not None and len(normals) == v_count:
        flags |= FLAG_HAS_NORMALS
        chunks.append(np.ascontiguousarray(normals, dtype="<f4").reshape(-1, 3).tobytes())

    if uvs is not None and len(uvs) == v_count:
        flags |= FLAG_HAS_UVS
        chunks.append(np.ascontiguousarray(uvs, dtype="<f4").reshape(-1, 2).tobytes())

    if colors is not None and len(colors) == v_count:
        flags |= FLAG_HAS_COLORS
        chunks.append(np.ascontiguousarray(colors, dtype="<f4").reshape(-1, 4).tobytes())

    chunks.append(idx_arr.tobytes())

    e_count = 0
    if edge_indices is not None and len(edge_indices) > 0:
        edge_arr = np.ascontiguousarray(edge_indices, dtype="<u4").reshape(-1)
        e_count = int(edge_arr.shape[0])
        flags |= FLAG_HAS_EDGES
        chunks.append(edge_arr.tobytes())

    name_bytes = object_id.encode("utf-8")[:65535]
    name_len = len(name_bytes)
    pad_len = (4 - ((SBMS_HEADER_SIZE + name_len) % 4)) % 4

    header = struct.pack(
        "<4sBBHIIII10f4f",
        SBMS_MAGIC,
        SBMS_VERSION,
        flags,
        name_len,
        int(revision) & 0xFFFFFFFF,
        v_count,
        i_count,
        e_count,
        float(pos[0]), float(pos[1]), float(pos[2]),
        float(rot[0]), float(rot[1]), float(rot[2]), float(rot[3]),
        float(scale[0]), float(scale[1]), float(scale[2]),
        float(base_color[0]), float(base_color[1]), float(base_color[2]), float(base_color[3]),
    )
    assert len(header) == SBMS_HEADER_SIZE
    return b"".join([header, name_bytes, b"\x00" * pad_len, *chunks])


def unpack_sbms_packet(data: bytes) -> dict[str, Any]:
    if len(data) < SBMS_HEADER_SIZE:
        raise ValueError("Packet shorter than SBMS header")
    unpacked = struct.unpack_from("<4sBBHIIII10f4f", data, 0)
    magic, version, flags, name_len, revision, v_count, i_count, e_count = unpacked[:8]
    if magic != SBMS_MAGIC:
        raise ValueError(f"Invalid magic: {magic!r}")
    if version != SBMS_VERSION:
        raise ValueError(f"Unsupported SBMS version: {version}")

    pos = list(unpacked[8:11])
    rot = list(unpacked[11:15])
    scale = list(unpacked[15:18])
    base_color = list(unpacked[18:22])

    name_end = SBMS_HEADER_SIZE + name_len
    object_id = data[SBMS_HEADER_SIZE:name_end].decode("utf-8")
    offset = (name_end + 3) & ~3

    positions = np.frombuffer(data, dtype="<f4", count=v_count * 3, offset=offset).reshape(v_count, 3)
    offset += v_count * 12

    normals = None
    if flags & FLAG_HAS_NORMALS:
        normals = np.frombuffer(data, dtype="<f4", count=v_count * 3, offset=offset).reshape(v_count, 3)
        offset += v_count * 12

    uvs = None
    if flags & FLAG_HAS_UVS:
        uvs = np.frombuffer(data, dtype="<f4", count=v_count * 2, offset=offset).reshape(v_count, 2)
        offset += v_count * 8

    colors = None
    if flags & FLAG_HAS_COLORS:
        colors = np.frombuffer(data, dtype="<f4", count=v_count * 4, offset=offset).reshape(v_count, 4)
        offset += v_count * 16

    indices = np.frombuffer(data, dtype="<u4", count=i_count, offset=offset)
    offset += i_count * 4

    edge_indices = None
    if flags & FLAG_HAS_EDGES and e_count > 0:
        edge_indices = np.frombuffer(data, dtype="<u4", count=e_count, offset=offset)
        offset += e_count * 4

    return {
        "object_id": object_id,
        "revision": revision,
        "flags": flags,
        "pos": pos,
        "rot": rot,
        "scale": scale,
        "base_color": base_color,
        "positions": positions.copy(),
        "normals": normals.copy() if normals is not None else None,
        "uvs": uvs.copy() if uvs is not None else None,
        "colors": colors.copy() if colors is not None else None,
        "indices": indices.copy(),
        "edge_indices": edge_indices.copy() if edge_indices is not None else None,
    }


@dataclass
class _LightSnapshot:
    name: str
    light_type: str
    energy: float
    color: tuple[float, float, float]
    size: float
    spot_size: float
    location: tuple[float, float, float]
    rotation_quaternion: tuple[float, float, float, float]
    rotation_mode: str = "QUATERNION"
    rotation_values: tuple[float, ...] = ()
    data_copy_ref: tuple[str, str, int] = ("", "", 0)
    data_name: str = ""


@dataclass
class _ModifierSnapshot:
    name: str
    mod_type: str
    show_viewport: bool
    scalar_props: dict[str, Any] = field(default_factory=dict)
    array_props: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    object_refs: dict[str, str] = field(default_factory=dict)
    gn_group_name: str = ""
    gn_inputs: dict[str, Any] = field(default_factory=dict)


@dataclass
class _MeshBlob:
    n_v: int
    n_e: int
    n_p: int
    n_l: int
    co_a: Any
    hv_a: Any
    ev_a: Any
    se_a: Any
    he_a: Any
    ls_a: Any
    lt_a: Any
    lv_a: Any
    sm_a: Any
    mi_a: Any
    hf_a: Any
    uv_arrays: list[tuple[str, Any]]
    sk_arrays: list[tuple[str, float, Any]]


@dataclass
class _ObjectSnapshot:
    name: str
    location: tuple[float, float, float]
    rotation_quaternion: tuple[float, float, float, float]
    scale: tuple[float, float, float]
    color: tuple[float, float, float, float]
    metallic: float
    roughness: float
    emission: float
    texture_type: str
    texture_scale: float
    verts: list[tuple[float, float, float]]
    edges: list[tuple[int, int]]
    faces: list[tuple[int, ...]]
    smooth_flags: list[bool]
    vgroup_weights: list[tuple[str, list[tuple[int, float]]]] = field(default_factory=list)
    mat_indices: list[int] = field(default_factory=list)
    seam_edges: list[bool] = field(default_factory=list)
    uv_layers: list[tuple[str, list[tuple[float, float]]]] = field(default_factory=list)
    shape_keys: list[tuple[str, float, list[tuple[float, float, float]]]] = field(default_factory=list)
    material_slots: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    active_material_index: int = 0
    active_vgroup_name: str = ""
    modifiers: list[_ModifierSnapshot] = field(default_factory=list)
    data_name: str = ""
    hidden_verts: list[bool] = field(default_factory=list)
    hidden_edges: list[bool] = field(default_factory=list)
    hidden_faces: list[bool] = field(default_factory=list)
    display_type: str = "TEXTURED"
    hide_render: bool = False
    sb_is_cutter: bool = False
    _blob: Any = None
    rotation_mode: str = "QUATERNION"
    rotation_values: tuple[float, ...] = ()
    data_copy_ref: tuple[str, str, int] = ("", "", 0)


@dataclass
class _ParentSnapshot:
    parent_name: str
    parent_type: str
    parent_bone: str
    matrix_parent_inverse: tuple[tuple[float, float, float, float], ...]


@dataclass
class _ConstraintSnapshot:
    name: str
    ctype: str
    enabled: bool = True
    mute: bool = False
    influence: float = 1.0
    scalar_props: dict[str, Any] = field(default_factory=dict)
    array_props: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    matrix_props: dict[str, tuple[tuple[float, ...], ...]] = field(default_factory=dict)
    object_refs: dict[str, str] = field(default_factory=dict)


@dataclass
class _NodeSnapshot:
    bl_idname: str
    name: str
    label: str
    location: tuple[float, float]
    width: float
    mute: bool
    hide: bool
    use_custom_color: bool
    color: tuple[float, float, float]
    parent_name: str = ""
    node_tree_name: str = ""
    image_name: str = ""
    sb_pos3d: tuple[float, float, float] | None = None
    scalar_props: dict[str, Any] = field(default_factory=dict)
    array_props: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    color_ramp: tuple[str, str, list[tuple[float, tuple[float, float, float, float]]]] | None = None
    input_defaults: list[tuple[int, str, str, Any]] = field(default_factory=list)


@dataclass
class _NodeTreeSnapshot:
    tree_name: str
    bl_idname: str
    interface_sockets: list[tuple[str, str, str, str]] = field(default_factory=list)
    nodes: list[_NodeSnapshot] = field(default_factory=list)
    links: list[tuple[str, int, str, str, int, str, bool]] = field(default_factory=list)


@dataclass
class _FModifierSnapshot:
    mtype: str
    name: str
    mute: bool = False
    use_restricted_range: bool = False
    frame_start: float = 0.0
    frame_end: float = 0.0
    blend_in: float = 0.0
    blend_out: float = 0.0
    use_influence: bool = False
    influence: float = 1.0
    scalar_props: dict[str, Any] = field(default_factory=dict)
    array_props: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    envelope_points: list[tuple[float, float, float]] = field(default_factory=list)


@dataclass
class _KeyframeSnapshot:
    co: tuple[float, float]
    interpolation: str
    handle_left_type: str
    handle_right_type: str
    handle_left: tuple[float, float]
    handle_right: tuple[float, float]
    easing: str = "AUTO"
    kp_type: str = "KEYFRAME"


@dataclass
class _FCurveSnapshot:
    data_path: str
    array_index: int
    extrapolation: str = "CONSTANT"
    mute: bool = False
    lock: bool = False
    auto_smoothing: str = "NONE"
    keyframes: list[_KeyframeSnapshot] = field(default_factory=list)
    modifiers: list[_FModifierSnapshot] = field(default_factory=list)


@dataclass
class _ActionSlotSnapshot:
    identifier: str
    target_id_type: str
    name_display: str
    fcurves: list[_FCurveSnapshot] = field(default_factory=list)


@dataclass
class _ActionSnapshot:
    name: str
    use_frame_range: bool = False
    use_cyclic: bool = False
    frame_start: float = 0.0
    frame_end: float = 0.0
    slots: list[_ActionSlotSnapshot] = field(default_factory=list)


@dataclass
class _NlaStripSnapshot:
    name: str
    strip_type: str
    action_name: str
    action_slot_identifier: str
    frame_start: float
    frame_end: float
    action_frame_start: float
    action_frame_end: float
    scale: float
    repeat: float
    blend_type: str
    extrapolation: str
    influence: float
    blend_in: float
    blend_out: float
    use_auto_blend: bool
    mute: bool
    use_reverse: bool
    use_sync_length: bool


@dataclass
class _NlaTrackSnapshot:
    name: str
    mute: bool = False
    is_solo: bool = False
    lock: bool = False
    strips: list[_NlaStripSnapshot] = field(default_factory=list)


@dataclass
class _DriverTargetSnapshot:
    id_type: str
    id_name: str
    data_path: str
    bone_target: str
    transform_type: str
    rotation_mode: str
    transform_space: str
    context_property: str
    use_fallback_value: bool
    fallback_value: float


@dataclass
class _DriverVarSnapshot:
    name: str
    var_type: str
    targets: list[_DriverTargetSnapshot] = field(default_factory=list)


@dataclass
class _DriverSnapshot:
    data_path: str
    array_index: int
    driver_type: str
    expression: str
    use_self: bool = False
    variables: list[_DriverVarSnapshot] = field(default_factory=list)


@dataclass
class _AnimDataSnapshot:
    action_name: str = ""
    slot_identifier: str = ""
    use_nla: bool = True
    action_extrapolation: str = "HOLD"
    action_blend_type: str = "REPLACE"
    action_influence: float = 1.0
    use_tweak_mode: bool = False
    nla_tracks: list[_NlaTrackSnapshot] = field(default_factory=list)
    drivers: list[_DriverSnapshot] = field(default_factory=list)


@dataclass
class _BoneSnapshot:
    name: str
    parent: str
    use_connect: bool
    head: tuple[float, float, float]
    tail: tuple[float, float, float]
    roll: float
    pose_rot: tuple[float, float, float, float]
    pose_loc: tuple[float, float, float]
    use_deform: bool = True
    pose_scale: tuple[float, float, float] = (1.0, 1.0, 1.0)
    pose_rot_mode: str = "QUATERNION"
    pose_rot_values: tuple[float, ...] = ()
    constraints: list[_ConstraintSnapshot] = field(default_factory=list)


@dataclass
class _ArmatureSnapshot:
    name: str
    location: tuple[float, float, float]
    rotation_quaternion: tuple[float, float, float, float]
    scale: tuple[float, float, float]
    bones: list[_BoneSnapshot]
    sel_state: dict[str, Any]
    rotation_mode: str = "QUATERNION"
    rotation_values: tuple[float, ...] = ()


@dataclass
class _GreasePencilSnapshot:
    name: str
    location: tuple[float, float, float]
    rotation_quaternion: tuple[float, float, float, float]
    scale: tuple[float, float, float]
    color: tuple[float, float, float, float]
    layers: list[tuple[str, list[tuple[int, list[list[tuple[tuple[float, float, float], float, float, tuple[float, float, float, float]]]]]]]]
    rotation_mode: str = "QUATERNION"
    rotation_values: tuple[float, ...] = ()
    data_copy_ref: tuple[str, str, int] = ("", "", 0)
    data_name: str = ""
    has_material: bool = False


@dataclass
class _CurveSnapshot:
    name: str
    location: tuple[float, float, float]
    rotation_quaternion: tuple[float, float, float, float]
    scale: tuple[float, float, float]
    bevel_depth: float
    bevel_resolution: int
    extrude: float
    use_fill_caps: bool
    mirror_x: bool
    color: tuple[float, float, float, float]
    splines: list[tuple[str, list[tuple[tuple[float, float, float, float], float]]]]
    rotation_mode: str = "QUATERNION"
    rotation_values: tuple[float, ...] = ()
    data_copy_ref: tuple[str, str, int] = ("", "", 0)
    data_name: str = ""
    has_material: bool = False


@dataclass
class _SceneSnapshot:
    meshes: list[_ObjectSnapshot]
    armatures: list[_ArmatureSnapshot]
    active_object: str = ""
    edit_objects: list[str] = field(default_factory=list)
    explicit_mode: str = ""
    extra_transforms: list[tuple[str, tuple[float, float, float], tuple[float, float, float, float], tuple[float, float, float]]] = field(default_factory=list)
    hidden_objects: list[str] = field(default_factory=list)
    locked_objects: list[str] = field(default_factory=list)
    lights: list[_LightSnapshot] = field(default_factory=list)
    grease_pencils: list[_GreasePencilSnapshot] = field(default_factory=list)
    curves: list[_CurveSnapshot] = field(default_factory=list)
    extra_objects: list[tuple[str, str, tuple[float, float, float], str, tuple[float, ...], tuple[float, float, float], str, tuple[str, str, int]]] = field(default_factory=list)
    parenting: dict[str, _ParentSnapshot] = field(default_factory=dict)
    object_constraints: dict[str, list[_ConstraintSnapshot]] = field(default_factory=dict)
    material_node_trees: dict[str, _NodeTreeSnapshot] = field(default_factory=dict)
    geometry_node_trees: dict[str, _NodeTreeSnapshot] = field(default_factory=dict)
    compositor_tree: _NodeTreeSnapshot | None = None
    compositor_use_nodes: bool = False
    anim_data: dict[str, _AnimDataSnapshot] = field(default_factory=dict)
    actions: dict[str, _ActionSnapshot] = field(default_factory=dict)


@dataclass
class OpResult:
    ok: bool
    op: str = ""
    object_id: str = ""
    message: str = ""
    revision: int = 0
    dirty_objects: list[str] = field(default_factory=list)
    removed_objects: list[str] = field(default_factory=list)
    full_sync: bool = False
    extra_events: list[dict[str, Any]] = field(default_factory=list)
    topology_objects: list[str] = field(default_factory=list)
    extra_binary_packets: list[bytes] = field(default_factory=list)
    data: Any = None
    error: str = ""

    @classmethod
    def make_ok(cls, message: str = "OK", *, op: str = "", object_id: str = "", revision: int = 0, dirty: list[str] | None = None, extra_events: list[dict[str, Any]] | None = None) -> "OpResult":
        return cls(True, op, object_id, message, revision, list(dirty or []), [], extra_events=list(extra_events or []))

    @classmethod
    def make_err(cls, message: str = "Error", *, op: str = "", object_id: str = "", revision: int = 0) -> "OpResult":
        return cls(False, op, object_id, message, revision, [], [])

    @classmethod
    def success(cls, message: str = "OK", data: Any = None, *, op: str = "", object_id: str = "", revision: int = 0, dirty_objects: list[str] | None = None, extra_events: list[dict[str, Any]] | None = None) -> "OpResult":
        return cls(True, op, object_id, message, revision, list(dirty_objects or []), [], extra_events=list(extra_events or []), data=data)

    @classmethod
    def failure(cls, message: str = "Error", *, op: str = "", object_id: str = "", revision: int = 0) -> "OpResult":
        return cls(False, op, object_id, message, revision, [], [], error=message)


# ---------------------------------------------------------------------------
# Blender Full Production Pipeline Engine
# ---------------------------------------------------------------------------

class BlenderMeshEngine:
    MAX_UNDO_STEPS = 40

    def __init__(self, keep_default_scene: bool = False) -> None:
        if not HAS_BPY:
            raise RuntimeError("BlenderMeshEngine must be executed inside Blender (bpy not found)")
        from anim_ops import AnimOpsHandler
        from deform_ops import DeformOpsHandler
        from file_ops import FileOpsHandler
        from node_ops import NodeOpsHandler
        from vse_clip_ops import VSEClipOpsHandler
        from physics_ops import PhysicsOpsHandler
        from render_ops import RenderLookDevHandler
        from rig_ops import RigOpsHandler
        from scene_tree import SceneTreeHandler
        from sculpt_draw_ops import SculptDrawHandler
        from uv_paint_ops import UVPaintOpsHandler

        self.revision: int = 1
        self._undo_stack: list[_SceneSnapshot] = []
        self._redo_stack: list[_SceneSnapshot] = []
        self._solo_active: str = ""
        self._pre_solo_hidden: set[str] | None = None
        self._pending_renamed: dict[str, str] | None = None
        self._edit_mode_objects: set[str] = set()
        self._edit_select_mode: str = "vertex"
        self._selection_store: dict[str, dict[str, set[int]]] = {}
        self._last_op_record: dict[str, Any] | None = None
        self._explicit_mode_override: str = ""
        self._in_adjust_last_op: bool = False
        self._open_drag_undo: set[tuple[str, str]] = set()
        self._preexisting_orphans: set[int] = set()
        self._pending_central_snap: _SceneSnapshot | None = None
        self._handler_pushed_undo: bool = False

        from modifier_stack_ops import ModifierStackOpsHandler
        from node_registry_ext import NodeRegistryExtHandler
        from object_types_ops import ObjectTypesOpsHandler
        from mesh_extra_ops import MeshExtraOpsHandler
        from gp3_ext_ops import GP3ExtOpsHandler
        from sculpt_paint_ext_ops import SculptPaintExtOpsHandler
        from anim_rig_ext_ops import AnimRigExtOpsHandler
        from physics_ext_ops import PhysicsExtOpsHandler
        from render_ext_ops import RenderExtOpsHandler
        from vse_clip_ext_ops import VSEClipExtOpsHandler
        from viewport_image_ops import ViewportImageOpsHandler
        from files_assets_ops import FilesAssetsOpsHandler
        from outliner_prefs_f3_ops import OutlinerPrefsF3OpsHandler
        from panel_introspector import PanelIntrospectorHandler
        from viewport_inspector_ops import ViewportInspectorOpsHandler
        self._op_history: list[dict[str, Any]] = []
        self._op_handlers: dict[str, Any] | None = None
        self.file_ops = FileOpsHandler(self)
        self.scene_tree = SceneTreeHandler(self)
        self.sculpt_draw = SculptDrawHandler(self)
        self.node_ops = NodeOpsHandler(self)
        self.anim_ops = AnimOpsHandler(self)
        self.vse_clip = VSEClipOpsHandler(self)
        self.rig_ops = RigOpsHandler(self)
        self.uv_paint = UVPaintOpsHandler(self)
        self.deform_ops = DeformOpsHandler(self)
        self.physics_ops = PhysicsOpsHandler(self)
        self.render_ops = RenderLookDevHandler(self)
        self.modifier_stack_ops = ModifierStackOpsHandler(self)
        self.node_registry_ext = NodeRegistryExtHandler(self)
        self.object_types_ops = ObjectTypesOpsHandler(self)
        self.mesh_extra_ops = MeshExtraOpsHandler(self)
        self.gp3_ext_ops = GP3ExtOpsHandler(self)
        self.sculpt_paint_ext_ops = SculptPaintExtOpsHandler(self)
        self.anim_rig_ext_ops = AnimRigExtOpsHandler(self)
        self.physics_ext_ops = PhysicsExtOpsHandler(self)
        self.render_ext_ops = RenderExtOpsHandler(self)
        self.vse_clip_ext_ops = VSEClipExtOpsHandler(self)
        self.viewport_image_ops = ViewportImageOpsHandler(self)
        self.files_assets_ops = FilesAssetsOpsHandler(self)
        self.outliner_prefs_f3_ops = OutlinerPrefsF3OpsHandler(self)
        self.panel_introspector = PanelIntrospectorHandler(self)
        self.viewport_inspector_ops = ViewportInspectorOpsHandler(self)
        self._ensure_studio_hdri_cache()

        if not keep_default_scene:
            self._prepare_studio_scene()

    def _ensure_studio_hdri_cache(self) -> None:
        """Cache Blender's bundled Material Preview HDRI (forest.exr) as Radiance .hdr once for Godot 1:1 parity."""
        try:
            import tempfile
            out_hdr = os.path.join(tempfile.gettempdir(), "spatialblend_studio_hdri.hdr")
            if os.path.isfile(out_hdr) and os.path.getsize(out_hdr) > 1024:
                return
            ver_dir = f"{bpy.app.version[0]}.{bpy.app.version[1]}"
            exr_path = os.path.join(os.path.dirname(bpy.app.binary_path), ver_dir, "datafiles", "studiolights", "world", "forest.exr")
            if not os.path.isfile(exr_path):
                return
            img = bpy.data.images.load(exr_path, check_existing=False)
            try:
                _ = img.pixels[0]
                img.filepath_raw = out_hdr
                img.file_format = "HDR"
                img.save()
            finally:
                bpy.data.images.remove(img)
        except Exception:
            pass

    def _scene(self) -> Any:
        return getattr(bpy.context, "scene", None) or bpy.data.scenes[0]

    def _view_layer(self) -> Any:
        return getattr(bpy.context, "view_layer", None) or self._scene().view_layers[0]

    def _ctx_override(self, active_obj: Any = None, selected_objs: list[Any] | None = None) -> Any:
        """Build a headless- & GUI-safe bpy.context.temp_override with VIEW_3D window/area when present."""
        kwargs: dict[str, Any] = {}
        try:
            wm = getattr(bpy.context, "window_manager", None)
            if wm is not None and wm.windows:
                for win in wm.windows:
                    scr = getattr(win, "screen", None)
                    if scr is None:
                        continue
                    for area in scr.areas:
                        if area.type == "VIEW_3D":
                            kwargs["window"] = win
                            kwargs["screen"] = scr
                            kwargs["area"] = area
                            for reg in area.regions:
                                if reg.type == "WINDOW":
                                    kwargs["region"] = reg
                                    break
                            break
                    if "area" in kwargs:
                        break
        except Exception:
            pass
        if active_obj is not None:
            kwargs["object"] = active_obj
            kwargs["active_object"] = active_obj
        if selected_objs is not None:
            sel = [o for o in selected_objs if o is not None]
            kwargs["selected_objects"] = sel
            kwargs["selected_editable_objects"] = sel
        return bpy.context.temp_override(**kwargs)

    _EULER_MODES: tuple[str, ...] = ("XYZ", "XZY", "YXZ", "YZX", "ZXY", "ZYX")
    _DATA_COL_BY_OBJ_TYPE: dict[str, str] = {
        "MESH": "meshes",
        "CURVE": "curves",
        "SURFACE": "curves",
        "FONT": "curves",
        "CURVES": "hair_curves",
        "GREASEPENCIL": "grease_pencils",
        "META": "metaballs",
        "POINTCLOUD": "pointclouds",
        "LATTICE": "lattices",
        "VOLUME": "volumes",
        "LIGHT_PROBE": "lightprobes",
        "SPEAKER": "speakers",
        "CAMERA": "cameras",
        "LIGHT": "lights",
    }

    @staticmethod
    def _read_native_rotation(target: Any) -> tuple[str, tuple[float, ...]]:
        mode = str(getattr(target, "rotation_mode", "QUATERNION"))
        if mode == "QUATERNION":
            q = target.rotation_quaternion
            return ("QUATERNION", (float(q.w), float(q.x), float(q.y), float(q.z)))
        if mode == "AXIS_ANGLE":
            aa = target.rotation_axis_angle
            return ("AXIS_ANGLE", (float(aa[0]), float(aa[1]), float(aa[2]), float(aa[3])))
        e = target.rotation_euler
        return (mode if mode in BlenderMeshEngine._EULER_MODES else "XYZ", (float(e.x), float(e.y), float(e.z)))

    @staticmethod
    def _write_native_rotation(target: Any, mode: str, vals: tuple[float, ...]) -> None:
        if mode == "QUATERNION" and len(vals) >= 4:
            target.rotation_mode = "QUATERNION"
            target.rotation_quaternion = Quaternion((float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3])))
        elif mode == "AXIS_ANGLE" and len(vals) >= 4:
            target.rotation_mode = "AXIS_ANGLE"
            target.rotation_axis_angle = (float(vals[0]), float(vals[1]), float(vals[2]), float(vals[3]))
        elif len(vals) >= 3:
            order = mode if mode in BlenderMeshEngine._EULER_MODES else "XYZ"
            target.rotation_mode = order
            target.rotation_euler = Euler((float(vals[0]), float(vals[1]), float(vals[2])), order)

    @staticmethod
    def _read_rotation_quaternion(target: Any) -> Quaternion:
        mode = str(getattr(target, "rotation_mode", "QUATERNION"))
        if mode == "QUATERNION":
            q = target.rotation_quaternion
            return Quaternion((float(q.w), float(q.x), float(q.y), float(q.z)))
        if mode == "AXIS_ANGLE":
            aa = target.rotation_axis_angle
            return Quaternion(Vector((float(aa[1]), float(aa[2]), float(aa[3]))), float(aa[0]))
        order = mode if mode in BlenderMeshEngine._EULER_MODES else "XYZ"
        return Euler(target.rotation_euler, order).to_quaternion()

    @staticmethod
    def _write_rotation_quaternion_preserving_mode(target: Any, q: Quaternion) -> None:
        mode = str(getattr(target, "rotation_mode", "QUATERNION"))
        qn = q.normalized()
        if mode == "QUATERNION":
            target.rotation_quaternion = qn
        elif mode == "AXIS_ANGLE":
            axis, angle = qn.to_axis_angle()
            target.rotation_axis_angle = (float(angle), float(axis.x), float(axis.y), float(axis.z))
        else:
            order = mode if mode in BlenderMeshEngine._EULER_MODES else "XYZ"
            target.rotation_euler = qn.to_euler(order, target.rotation_euler)

    @staticmethod
    def _rotation_keyframe_data_path(target: Any) -> str:
        mode = str(getattr(target, "rotation_mode", "QUATERNION"))
        if mode == "QUATERNION":
            return "rotation_quaternion"
        if mode == "AXIS_ANGLE":
            return "rotation_axis_angle"
        return "rotation_euler"

    @staticmethod
    def _clone_datablock_for_snapshot(obj_type: str, data: Any) -> tuple[str, str, int]:
        if data is None or not HAS_BPY:
            return ("", "", 0)
        col_attr = BlenderMeshEngine._DATA_COL_BY_OBJ_TYPE.get(obj_type, "")
        if not col_attr or not hasattr(data, "copy"):
            return ("", "", 0)
        try:
            cp = data.copy()
            cp.name = "__sb_undo_" + str(data.name)
            cp.use_fake_user = False
            cp.use_extra_user = True
            if hasattr(cp, "is_runtime_data"):
                cp.is_runtime_data = True
            sk = getattr(cp, "shape_keys", None)
            if sk is not None and hasattr(sk, "is_runtime_data"):
                sk.is_runtime_data = True
            return (col_attr, str(cp.name), int(cp.session_uid))
        except Exception:
            return ("", "", 0)

    @staticmethod
    def _restore_datablock_from_snapshot(ref: tuple[str, str, int], orig_name: str = "") -> Any | None:
        col_attr, copy_name, uid = ref
        if not col_attr or not copy_name or not HAS_BPY:
            return None
        col = getattr(bpy.data, col_attr, None)
        if col is None:
            return None
        src = col.get(copy_name)
        if src is None or int(getattr(src, "session_uid", -1)) != int(uid):
            return None
        cp = src.copy()
        if hasattr(cp, "is_runtime_data"):
            cp.is_runtime_data = False
        cp.use_extra_user = False
        cp.use_fake_user = False
        sk = getattr(cp, "shape_keys", None)
        if sk is not None:
            if hasattr(sk, "is_runtime_data"):
                sk.is_runtime_data = False
            try:
                sk.use_extra_user = False
                sk.use_fake_user = False
            except Exception:
                pass
        if orig_name:
            cp.name = orig_name
        return cp

    @staticmethod
    def _free_datablock_ref(ref: tuple[str, str, int]) -> None:
        col_attr, copy_name, uid = ref
        if not col_attr or not copy_name or not HAS_BPY:
            return
        col = getattr(bpy.data, col_attr, None)
        if col is None:
            return
        src = col.get(copy_name)
        if src is None or int(getattr(src, "session_uid", -1)) != int(uid):
            return
        try:
            src.use_extra_user = False
            src.use_fake_user = False
        except Exception:
            pass
        try:
            col.remove(src, do_unlink=True)
        except Exception:
            pass

    @staticmethod
    def _ensure_quaternion_rotation(target: Any) -> None:
        """Convert Euler/Axis-Angle rotation to Quaternion BEFORE switching rotation_mode so rotations are never wiped."""
        if target is None or not hasattr(target, "rotation_mode"):
            return
        cur_mode = getattr(target, "rotation_mode", "QUATERNION")
        if cur_mode == "QUATERNION":
            return
        try:
            if cur_mode == "AXIS_ANGLE":
                aa = target.rotation_axis_angle
                q = Quaternion(Vector((aa[1], aa[2], aa[3])), float(aa[0]))
            else:
                q = target.rotation_euler.to_quaternion()
            target.rotation_mode = "QUATERNION"
            target.rotation_quaternion = q.normalized()
        except Exception:
            try:
                target.rotation_mode = "QUATERNION"
            except Exception:
                pass

    def _prepare_studio_scene(self) -> None:
        scene = self._scene()
        meshes = [o for o in scene.objects if o.type == "MESH"]
        if not meshes:
            self._create_primitive_internal("cube", name="Cube", pos_godot=[0.0, 1.0, 0.0], size=0.8)
        else:
            for obj in meshes:
                if obj.name == "Cube" and obj.location.length < 1e-4:
                    obj.location = Vector((0.0, 0.0, 1.0))
                    obj.scale = Vector((0.4, 0.4, 0.4))
                self._ensure_material(obj)

    def _get_mesh_objects(self) -> list[Any]:
        """Return all renderable geometry objects (MESH + beveled CURVE)."""
        return [o for o in self._scene().objects if o.type in ("MESH", "CURVE")]

    def _find_object(self, object_id: str, allow_curve: bool = False, allow_any: bool = False) -> Any | None:
        obj = bpy.data.objects.get(object_id)
        if obj is None or obj.name not in self._scene().objects:
            return None
        if allow_any:
            return obj
        if obj.type == "MESH":
            return obj
        if allow_curve and obj.type == "CURVE":
            return obj
        return None

    def _find_boolean_dependents(self, cutter_name: str) -> list[str]:
        deps: list[str] = []
        for obj in self._get_mesh_objects():
            if obj.name == cutter_name:
                continue
            for mod in obj.modifiers:
                if mod.type == "BOOLEAN" and getattr(mod, "object", None) is not None and mod.object.name == cutter_name:
                    deps.append(obj.name)
                    break
        return deps

    def _find_armature_dependents(self, arm_name: str) -> list[str]:
        deps: list[str] = []
        for obj in self._get_mesh_objects():
            if obj.parent is not None and obj.parent.name == arm_name:
                deps.append(obj.name)
                continue
            for mod in obj.modifiers:
                if mod.type == "ARMATURE" and getattr(mod, "object", None) is not None and mod.object.name == arm_name:
                    deps.append(obj.name)
                    break
        return deps

    # ------------------------------------------------------------------
    # Dynamic Blender RNA Introspection (Milestone 1)
    # ------------------------------------------------------------------

    def introspect_modifiers_rna(self, obj: Any) -> list[dict[str, Any]]:
        """Auto-extract full live Blender 5.3 RNA schema (props + collapsible subpanels) for every modifier."""
        import rna_introspector as ri
        result: list[dict[str, Any]] = []
        for mod in getattr(obj, "modifiers", []):
            card = ri.introspect_modifier_card(obj, mod)
            # Keep backward-compatible ENUM `items` alias for existing tests
            for p in card.get("props", []):
                if p.get("kind") == "ENUM" and "options" in p and "items" not in p:
                    p["items"] = p["options"]
            result.append(card)
        return result

    def introspect_shader_fx_rna(self, obj: Any) -> list[dict[str, Any]]:
        """Auto-extract full live Blender 5.3 RNA schema for Grease Pencil ShaderFx visual effects."""
        import rna_introspector as ri
        return [ri.introspect_shader_fx_card(obj, fx) for fx in getattr(obj, "shader_effects", [])]

    # ------------------------------------------------------------------
    # Materials & Shader Nodes
    # ------------------------------------------------------------------

    def _ensure_material(self, obj: Any, rgba: tuple[float, float, float, float] | None = None) -> Any:
        if obj.data.materials:
            idx = max(0, min(len(obj.data.materials) - 1, int(getattr(obj, "active_material_index", 0))))
            mat = obj.data.materials[idx]
            if mat is not None:
                if rgba is not None:
                    self._apply_material_props(mat, color=list(rgba))
                return mat

        color = list(rgba or (0.78, 0.82, 0.88, 1.0))
        mat = bpy.data.materials.new(name=f"Mat_{obj.name}")
        if getattr(mat, "node_tree", None) is None and hasattr(mat, "use_nodes"):
            mat.use_nodes = True
        self._apply_material_props(mat, color=color, roughness=0.45, metallic=0.05, emission_strength=0.0, texture_type="solid", texture_scale=5.0)
        if obj.data.materials:
            idx = max(0, min(len(obj.data.materials) - 1, int(getattr(obj, "active_material_index", 0))))
            obj.data.materials[idx] = mat
        else:
            obj.data.materials.append(mat)
        return mat

    def _get_material_meta_from_mat(self, mat: Any) -> dict[str, Any]:
        color = [0.78, 0.82, 0.88, 1.0]
        metallic = float(mat.get("sb_metallic", 0.05))
        roughness = float(mat.get("sb_roughness", 0.45))
        emission = float(mat.get("sb_emission", 0.0))
        transmission = float(mat.get("sb_transmission", 0.0))
        tex_type = str(mat.get("sb_texture_type", "solid"))
        tex_scale = float(mat.get("sb_texture_scale", 5.0))

        nt = getattr(mat, "node_tree", None)
        if nt is not None:
            bsdf = nt.nodes.get("Principled BSDF")
            if bsdf is not None:
                c = bsdf.inputs["Base Color"].default_value
                color = [float(c[0]), float(c[1]), float(c[2]), float(c[3])]
                if "Metallic" in bsdf.inputs:
                    metallic = float(bsdf.inputs["Metallic"].default_value)
                if "Roughness" in bsdf.inputs:
                    roughness = float(bsdf.inputs["Roughness"].default_value)
                if "Emission Strength" in bsdf.inputs:
                    emission = float(bsdf.inputs["Emission Strength"].default_value)
                if "Transmission Weight" in bsdf.inputs:
                    transmission = float(bsdf.inputs["Transmission Weight"].default_value)
                elif "Transmission" in bsdf.inputs:
                    transmission = float(bsdf.inputs["Transmission"].default_value)
            elif "sb_base_color" in mat:
                saved_c = list(mat["sb_base_color"])
                if len(saved_c) == 4:
                    color = [float(x) for x in saved_c]
        elif hasattr(mat, "diffuse_color"):
            c = mat.diffuse_color
            color = [float(c[0]), float(c[1]), float(c[2]), float(c[3])]
            if "sb_base_color" in mat:
                saved_c = list(mat["sb_base_color"])
                if len(saved_c) == 4:
                    color = [float(x) for x in saved_c]

        return {
            "color": color,
            "metallic": metallic,
            "roughness": roughness,
            "emission": emission,
            "transmission": transmission,
            "texture_type": tex_type,
            "texture_scale": tex_scale,
        }

    def _get_material_meta(self, obj: Any) -> dict[str, Any]:
        # Read-only: serialization must never create materials in the user's file.
        mats = getattr(obj.data, "materials", None)
        mat = None
        if mats:
            idx = max(0, min(len(mats) - 1, int(getattr(obj, "active_material_index", 0))))
            mat = mats[idx]
        return self._get_material_meta_from_mat(mat if mat is not None else {})

    def _apply_material_props(
        self,
        mat: Any,
        color: list[float] | None = None,
        metallic: float | None = None,
        roughness: float | None = None,
        emission_strength: float | None = None,
        transmission: float | None = None,
        texture_type: str | None = None,
        texture_scale: float | None = None,
        image_path: str | None = None,
    ) -> None:
        if getattr(mat, "node_tree", None) is None and hasattr(mat, "use_nodes"):
            mat.use_nodes = True
        nt = getattr(mat, "node_tree", None)
        if nt is None:
            if color is not None:
                mat.diffuse_color = tuple(color[:4])
            return

        bsdf = nt.nodes.get("Principled BSDF")
        if bsdf is None:
            bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
            out_node = nt.nodes.get("Material Output") or nt.nodes.new("ShaderNodeOutputMaterial")
            nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

        cur_color = list(mat.get("sb_base_color", [0.78, 0.82, 0.88, 1.0]))
        if color is not None and len(color) >= 3:
            cur_color = [float(color[0]), float(color[1]), float(color[2]), float(color[3] if len(color) > 3 else 1.0)]
        mat["sb_base_color"] = cur_color
        mat.diffuse_color = tuple(cur_color)
        bsdf.inputs["Base Color"].default_value = tuple(cur_color)

        if metallic is not None:
            m_val = max(0.0, min(1.0, float(metallic)))
            mat["sb_metallic"] = m_val
            if "Metallic" in bsdf.inputs:
                bsdf.inputs["Metallic"].default_value = m_val

        if roughness is not None:
            r_val = max(0.02, min(1.0, float(roughness)))
            mat["sb_roughness"] = r_val
            if "Roughness" in bsdf.inputs:
                bsdf.inputs["Roughness"].default_value = r_val

        if emission_strength is not None:
            e_val = max(0.0, min(10.0, float(emission_strength)))
            mat["sb_emission"] = e_val
            if "Emission Color" in bsdf.inputs:
                bsdf.inputs["Emission Color"].default_value = tuple(cur_color)
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = e_val

        if transmission is not None:
            t_val = max(0.0, min(1.0, float(transmission)))
            mat["sb_transmission"] = t_val
            if "Transmission Weight" in bsdf.inputs:
                bsdf.inputs["Transmission Weight"].default_value = t_val
            elif "Transmission" in bsdf.inputs:
                bsdf.inputs["Transmission"].default_value = t_val

        cur_tex = texture_type if texture_type is not None else str(mat.get("sb_texture_type", "solid"))
        cur_scale = float(texture_scale) if texture_scale is not None else float(mat.get("sb_texture_scale", 5.0))
        mat["sb_texture_type"] = cur_tex
        mat["sb_texture_scale"] = cur_scale

        # Preserve external/painted ShaderNodeTexImage links unless texture_type was explicitly changed!
        tex_explicit = texture_type is not None or image_path is not None
        has_painted_tex = any(
            link.to_socket == bsdf.inputs["Base Color"]
            and not link.from_node.name.startswith("SB_Tex_")
            for link in nt.links
        )
        if not tex_explicit and has_painted_tex and cur_tex == "solid":
            return

        for node in list(nt.nodes):
            if node.name.startswith("SB_Tex_"):
                nt.nodes.remove(node)
        for link in list(nt.links):
            if link.to_socket == bsdf.inputs["Base Color"]:
                if tex_explicit or link.from_node.name.startswith("SB_Tex_"):
                    nt.links.remove(link)

        if cur_tex == "solid":
            return

        coord = nt.nodes.new("ShaderNodeTexCoord")
        coord.name = "SB_Tex_Coord"
        coord.location = (-700, 200)
        sec_color = (max(0.0, cur_color[0] * 0.28), max(0.0, cur_color[1] * 0.28), max(0.0, cur_color[2] * 0.28), 1.0)

        if cur_tex == "checker":
            tex = nt.nodes.new("ShaderNodeTexChecker")
            tex.name = "SB_Tex_Checker"
            tex.inputs["Scale"].default_value = cur_scale
            tex.inputs["Color1"].default_value = tuple(cur_color)
            tex.inputs["Color2"].default_value = sec_color
            nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        elif cur_tex == "brick":
            tex = nt.nodes.new("ShaderNodeTexBrick")
            tex.name = "SB_Tex_Brick"
            tex.inputs["Scale"].default_value = cur_scale
            tex.inputs["Color1"].default_value = tuple(cur_color)
            tex.inputs["Color2"].default_value = sec_color
            nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        elif cur_tex in ("noise", "voronoi"):
            tex = nt.nodes.new("ShaderNodeTexNoise" if cur_tex == "noise" else "ShaderNodeTexVoronoi")
            tex.name = f"SB_Tex_{cur_tex.capitalize()}"
            tex.inputs["Scale"].default_value = cur_scale
            nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
            mix = nt.nodes.new("ShaderNodeMix")
            mix.name = "SB_Tex_Mix"
            mix.data_type = "RGBA"
            rgba_ins = [s for s in mix.inputs if s.type == "RGBA"]
            rgba_outs = [s for s in mix.outputs if s.type == "RGBA"]
            fac_in = next((s for s in mix.inputs if s.type == "VALUE" and not s.hide), mix.inputs[0])
            if len(rgba_ins) >= 2 and rgba_outs:
                rgba_ins[0].default_value = sec_color
                rgba_ins[1].default_value = tuple(cur_color)
                fac_out = tex.outputs["Fac"] if "Fac" in tex.outputs else tex.outputs["Distance"]
                nt.links.new(fac_out, fac_in)
                nt.links.new(rgba_outs[0], bsdf.inputs["Base Color"])
            else:
                nt.links.new(tex.outputs[0], bsdf.inputs["Base Color"])
        elif cur_tex == "image" and image_path and os.path.isfile(image_path):
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.name = "SB_Tex_Image"
            tex.image = bpy.data.images.load(image_path, check_existing=True)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    # ------------------------------------------------------------------
    # Undo / Redo Snapshots
    # ------------------------------------------------------------------

    @staticmethod
    def _capture_one_modifier(mod: Any) -> _ModifierSnapshot:
        scalars: dict[str, Any] = {}
        arrays: dict[str, tuple[Any, ...]] = {}
        obj_refs: dict[str, str] = {}
        for prop in mod.bl_rna.properties:
            pid = prop.identifier
            if pid in RNA_SKIP_PROPS or pid.startswith("open_") or prop.is_readonly:
                continue
            ptype = prop.type
            arr_len = getattr(prop, "array_length", 0)
            try:
                val = getattr(mod, pid)
            except Exception:
                continue
            if ptype == "FLOAT" and arr_len == 0:
                scalars[pid] = float(val)
            elif ptype == "INT" and arr_len == 0:
                scalars[pid] = int(val)
            elif ptype == "BOOLEAN" and arr_len == 0:
                scalars[pid] = bool(val)
            elif ptype == "ENUM" and not getattr(prop, "is_enum_flag", False):
                scalars[pid] = str(val)
            elif ptype in ("FLOAT", "BOOLEAN") and arr_len > 0:
                try:
                    arrays[pid] = tuple(bool(x) if ptype == "BOOLEAN" else float(x) for x in val)
                except (TypeError, ValueError):
                    pass
            elif ptype == "POINTER" and getattr(getattr(prop, "fixed_type", None), "identifier", "") == "Object":
                obj_refs[pid] = val.name if val is not None else ""
        gn_name = ""
        gn_ins: dict[str, Any] = {}
        if mod.type == "NODES" and getattr(mod, "node_group", None) is not None:
            gn_name = mod.node_group.name
            iface = getattr(mod.node_group, "interface", None)
            for item in (getattr(iface, "items_tree", []) if iface else []):
                sid = getattr(item, "identifier", "")
                if getattr(item, "item_type", "") == "SOCKET" and getattr(item, "in_out", "") == "INPUT" and sid:
                    try:
                        v_gn = mod[sid]
                        if isinstance(v_gn, (bool, int, float, str)):
                            gn_ins[sid] = v_gn
                    except Exception:
                        pass
        return _ModifierSnapshot(
            name=mod.name,
            mod_type=mod.type,
            show_viewport=bool(mod.show_viewport),
            scalar_props=scalars,
            array_props=arrays,
            object_refs=obj_refs,
            gn_group_name=gn_name,
            gn_inputs=gn_ins,
        )

    def _capture_modifiers_snapshot(self, obj: Any) -> list[_ModifierSnapshot]:
        return [self._capture_one_modifier(m) for m in getattr(obj, "modifiers", [])]

    def _restore_modifiers_snapshot(self, obj: Any, mod_snaps: list[_ModifierSnapshot]) -> None:
        if not hasattr(obj, "modifiers"):
            return
        cur_mods = [self._capture_one_modifier(m) for m in obj.modifiers]
        if cur_mods == mod_snaps:
            return
        same_layout = ([(m.name, m.type) for m in obj.modifiers] == [(ms.name, ms.mod_type) for ms in mod_snaps])
        if not same_layout:
            obj.modifiers.clear()
            for ms in mod_snaps:
                obj.modifiers.new(name=ms.name, type=ms.mod_type)
        for mod, ms in zip(obj.modifiers, mod_snaps):
            mod.show_viewport = bool(ms.show_viewport)
            if ms.mod_type == "NODES" and ms.gn_group_name:
                ng = bpy.data.node_groups.get(ms.gn_group_name)
                if ng is not None and mod.node_group != ng:
                    mod.node_group = ng
                for sid, v_gn in ms.gn_inputs.items():
                    try:
                        mod[sid] = v_gn
                    except Exception:
                        pass
            for pid, v in ms.scalar_props.items():
                try:
                    if getattr(mod, pid, v) != v:
                        setattr(mod, pid, v)
                except Exception:
                    pass
            for pid, arr in ms.array_props.items():
                try:
                    setattr(mod, pid, arr)
                except Exception:
                    pass
            for pid, oname in ms.object_refs.items():
                try:
                    tgt = bpy.data.objects.get(oname) if oname else None
                    if getattr(mod, pid, None) != tgt:
                        setattr(mod, pid, tgt)
                except Exception:
                    pass

    _CONSTRAINT_SKIP_PROPS: frozenset[str] = frozenset({
        "rna_type", "name", "type", "enabled", "mute", "influence",
        "is_valid", "is_override_data", "error_location", "error_rotation",
        "active", "show_expanded", "set_inverse_pending",
    })

    _NODE_SKIP_PROPS: frozenset[str] = frozenset({
        "rna_type", "type", "bl_idname", "bl_label", "bl_description", "bl_icon",
        "bl_static_type", "bl_width_default", "bl_width_min", "bl_width_max",
        "bl_height_default", "bl_height_min", "bl_height_max", "name", "label",
        "location", "location_absolute", "width", "height", "dimensions", "select",
        "mute", "hide", "use_custom_color", "color", "color_tag", "show_options",
        "show_preview", "show_texture", "warning_propagation", "parent", "node_tree",
        "image",
    })

    _FMOD_SKIP_PROPS: frozenset[str] = frozenset({
        "rna_type", "type", "name", "is_valid", "active", "show_expanded",
        "mute", "use_restricted_range", "frame_start", "frame_end",
        "blend_in", "blend_out", "use_influence", "influence", "control_points",
    })

    _ID_TYPE_TO_COLLECTION: dict[str, str] = {
        "OBJECT": "objects", "MESH": "meshes", "ARMATURE": "armatures",
        "CAMERA": "cameras", "LIGHT": "lights", "MATERIAL": "materials",
        "SCENE": "scenes", "WORLD": "worlds", "COLLECTION": "collections",
        "KEY": "shape_keys", "ACTION": "actions", "NODETREE": "node_groups",
        "TEXTURE": "textures", "IMAGE": "images", "CURVE": "curves",
        "LATTICE": "lattices", "METABALL": "metaballs", "FONT": "fonts",
        "SPEAKER": "speakers", "VOLUME": "volumes", "GREASEPENCIL": "grease_pencils",
    }

    def _capture_parenting_snapshot(self) -> dict[str, _ParentSnapshot]:
        out: dict[str, _ParentSnapshot] = {}
        for obj in self._scene().objects:
            par = obj.parent
            if par is None:
                continue
            out[obj.name] = _ParentSnapshot(
                parent_name=par.name,
                parent_type=str(obj.parent_type),
                parent_bone=str(obj.parent_bone),
                matrix_parent_inverse=tuple(
                    tuple(float(c) for c in row) for row in obj.matrix_parent_inverse
                ),
            )
        return out

    def _restore_parenting_snapshot(self, parenting: dict[str, _ParentSnapshot]) -> None:
        scene_objs = list(self._scene().objects)
        # Pass 1: clear removed or changed parenting first to avoid transient hierarchy cycles
        for obj in scene_objs:
            ps = parenting.get(obj.name)
            cur_par_name = obj.parent.name if obj.parent is not None else ""
            cur_type = str(obj.parent_type)
            cur_bone = str(obj.parent_bone)
            if ps is None:
                if obj.parent is not None:
                    obj.parent = None
                    obj.parent_type = "OBJECT"
                    obj.parent_bone = ""
                    obj.matrix_parent_inverse = Matrix.Identity(4)
                continue
            if (cur_par_name, cur_type, cur_bone) != (ps.parent_name, ps.parent_type, ps.parent_bone):
                obj.parent = None
                obj.parent_type = "OBJECT"
                obj.parent_bone = ""
                obj.matrix_parent_inverse = Matrix.Identity(4)
        # Pass 2: apply snapshotted parents & matrix_parent_inverse after all objects/bones exist
        for obj_name, ps in parenting.items():
            obj = bpy.data.objects.get(obj_name)
            if obj is None:
                continue
            par = bpy.data.objects.get(ps.parent_name)
            if par is None or par is obj:
                continue
            try:
                obj.parent = par
                obj.parent_type = ps.parent_type
                if ps.parent_type in ("BONE", "BONE_RELATIVE") and ps.parent_bone:
                    obj.parent_bone = ps.parent_bone
                obj.matrix_parent_inverse = Matrix(ps.matrix_parent_inverse)
            except Exception:
                pass

    @classmethod
    def _capture_one_constraint(cls, con: Any) -> _ConstraintSnapshot:
        scalars: dict[str, Any] = {}
        arrays: dict[str, tuple[Any, ...]] = {}
        matrices: dict[str, tuple[tuple[float, ...], ...]] = {}
        obj_refs: dict[str, str] = {}
        for prop in con.bl_rna.properties:
            pid = prop.identifier
            if pid in cls._CONSTRAINT_SKIP_PROPS or prop.is_readonly:
                continue
            ptype = prop.type
            arr_len = getattr(prop, "array_length", 0)
            try:
                val = getattr(con, pid)
            except Exception:
                continue
            if ptype == "FLOAT" and arr_len == 0:
                scalars[pid] = float(val)
            elif ptype == "INT" and arr_len == 0:
                scalars[pid] = int(val)
            elif ptype == "BOOLEAN" and arr_len == 0:
                scalars[pid] = bool(val)
            elif ptype == "STRING":
                scalars[pid] = str(val)
            elif ptype == "ENUM" and not getattr(prop, "is_enum_flag", False):
                scalars[pid] = str(val)
            elif ptype in ("FLOAT", "INT", "BOOLEAN") and arr_len > 0:
                if Matrix is not None and isinstance(val, Matrix):
                    matrices[pid] = tuple(tuple(float(c) for c in row) for row in val)
                else:
                    try:
                        if ptype == "BOOLEAN":
                            arrays[pid] = tuple(bool(x) for x in val)
                        elif ptype == "INT":
                            arrays[pid] = tuple(int(x) for x in val)
                        else:
                            arrays[pid] = tuple(float(x) for x in val)
                    except (TypeError, ValueError):
                        pass
            elif ptype == "POINTER" and getattr(getattr(prop, "fixed_type", None), "identifier", "") == "Object":
                obj_refs[pid] = val.name if val is not None else ""
        return _ConstraintSnapshot(
            name=str(con.name),
            ctype=str(con.type),
            enabled=bool(getattr(con, "enabled", True)),
            mute=bool(getattr(con, "mute", False)),
            influence=float(getattr(con, "influence", 1.0)),
            scalar_props=scalars,
            array_props=arrays,
            matrix_props=matrices,
            object_refs=obj_refs,
        )

    def _capture_constraints_snapshot(self, ccoll: Any) -> list[_ConstraintSnapshot]:
        return [self._capture_one_constraint(c) for c in ccoll]

    def _restore_constraints_snapshot(self, ccoll: Any, con_snaps: list[_ConstraintSnapshot]) -> None:
        if len(ccoll) == 0 and not con_snaps:
            return
        cur = [self._capture_one_constraint(c) for c in ccoll]
        if cur == con_snaps:
            return
        same_layout = ([(c.name, c.type) for c in ccoll] == [(s.name, s.ctype) for s in con_snaps])
        if not same_layout:
            for c in list(ccoll):
                ccoll.remove(c)
            for s in con_snaps:
                c = ccoll.new(type=s.ctype)
                try:
                    c.name = s.name
                except Exception:
                    pass
        for con, snap in zip(ccoll, con_snaps):
            try:
                if con.name != snap.name:
                    con.name = snap.name
            except Exception:
                pass
            for attr, val in (("enabled", bool(snap.enabled)), ("mute", bool(snap.mute)), ("influence", float(snap.influence))):
                try:
                    if hasattr(con, attr) and getattr(con, attr) != val:
                        setattr(con, attr, val)
                except Exception:
                    pass
            # Restore Object references BEFORE string subtargets so Blender accepts subtarget names
            for pid, oname in snap.object_refs.items():
                try:
                    tgt = bpy.data.objects.get(oname) if oname else None
                    if getattr(con, pid, None) != tgt:
                        setattr(con, pid, tgt)
                except Exception:
                    pass
            for pid, v in snap.scalar_props.items():
                try:
                    if getattr(con, pid, v) != v:
                        setattr(con, pid, v)
                except Exception:
                    pass
            for pid, arr in snap.array_props.items():
                try:
                    setattr(con, pid, arr)
                except Exception:
                    pass
            for pid, mat in snap.matrix_props.items():
                try:
                    setattr(con, pid, Matrix(mat))
                except Exception:
                    pass

    @classmethod
    def _capture_node_tree_snapshot(cls, nt: Any) -> _NodeTreeSnapshot:
        iface: list[tuple[str, str, str, str]] = []
        for it in getattr(getattr(nt, "interface", None), "items_tree", ()) or ():
            if getattr(it, "item_type", "") != "SOCKET":
                continue
            st = str(getattr(it, "socket_type", "") or getattr(it, "bl_socket_idname", ""))
            iface.append((
                str(it.name),
                str(getattr(it, "in_out", "")),
                st,
                str(getattr(it, "description", "")),
            ))
        nodes: list[_NodeSnapshot] = []
        for node in getattr(nt, "nodes", ()) or ():
            scalars: dict[str, Any] = {}
            arrays: dict[str, tuple[Any, ...]] = {}
            for prop in node.bl_rna.properties:
                pid = prop.identifier
                if pid in cls._NODE_SKIP_PROPS or prop.is_readonly:
                    continue
                ptype = prop.type
                arr_len = getattr(prop, "array_length", 0)
                try:
                    val = getattr(node, pid)
                except Exception:
                    continue
                if ptype == "FLOAT" and arr_len == 0:
                    scalars[pid] = float(val)
                elif ptype == "INT" and arr_len == 0:
                    scalars[pid] = int(val)
                elif ptype == "BOOLEAN" and arr_len == 0:
                    scalars[pid] = bool(val)
                elif ptype == "STRING":
                    scalars[pid] = str(val)
                elif ptype == "ENUM" and not getattr(prop, "is_enum_flag", False):
                    scalars[pid] = str(val)
                elif ptype in ("FLOAT", "INT", "BOOLEAN") and 0 < arr_len <= 16:
                    try:
                        if ptype == "BOOLEAN":
                            arrays[pid] = tuple(bool(x) for x in val)
                        elif ptype == "INT":
                            arrays[pid] = tuple(int(x) for x in val)
                        else:
                            arrays[pid] = tuple(float(x) for x in val)
                    except (TypeError, ValueError):
                        pass
            ramp: tuple[str, str, list[tuple[float, tuple[float, float, float, float]]]] | None = None
            if hasattr(node, "color_ramp"):
                try:
                    cr = node.color_ramp
                    ramp = (
                        str(getattr(cr, "color_mode", "")),
                        str(getattr(cr, "interpolation", "")),
                        [
                            (float(e.position), (float(e.color[0]), float(e.color[1]), float(e.color[2]), float(e.color[3])))
                            for e in cr.elements
                        ],
                    )
                except Exception:
                    ramp = None
            defaults: list[tuple[int, str, str, Any]] = []
            for idx, sock in enumerate(getattr(node, "inputs", ()) or ()):
                if not hasattr(sock, "default_value"):
                    continue
                stype = str(getattr(sock, "type", "")).upper()
                if stype == "CUSTOM":
                    continue
                try:
                    val = sock.default_value
                except Exception:
                    continue
                if stype in ("OBJECT", "MATERIAL", "COLLECTION", "IMAGE"):
                    stored: Any = val.name if val is not None else ""
                elif stype == "BOOLEAN":
                    stored = bool(val)
                elif stype == "INT":
                    stored = int(val)
                elif stype == "VALUE":
                    stored = float(val)
                elif stype in ("STRING", "MENU"):
                    stored = str(val)
                else:
                    try:
                        stored = tuple(float(x) for x in val)
                    except (TypeError, ValueError):
                        continue
                defaults.append((idx, str(getattr(sock, "identifier", "")), stype, stored))
            sb: tuple[float, float, float] | None = None
            try:
                if "sb_pos3d" in node:
                    raw = node["sb_pos3d"]
                    sb = (float(raw[0]), float(raw[1]), float(raw[2]))
            except Exception:
                sb = None
            parent = getattr(node, "parent", None)
            ntree = getattr(node, "node_tree", None)
            img = getattr(node, "image", None)
            loc = getattr(node, "location", (0.0, 0.0))
            col = getattr(node, "color", (0.0, 0.0, 0.0))
            nodes.append(_NodeSnapshot(
                bl_idname=str(getattr(node, "bl_idname", "")),
                name=str(getattr(node, "name", "")),
                label=str(getattr(node, "label", "")),
                location=(float(loc[0]), float(loc[1])),
                width=float(getattr(node, "width", 140.0)),
                mute=bool(getattr(node, "mute", False)),
                hide=bool(getattr(node, "hide", False)),
                use_custom_color=bool(getattr(node, "use_custom_color", False)),
                color=(float(col[0]), float(col[1]), float(col[2])),
                parent_name=str(parent.name) if parent is not None else "",
                node_tree_name=str(ntree.name) if ntree is not None else "",
                image_name=str(img.name) if img is not None else "",
                sb_pos3d=sb,
                scalar_props=scalars,
                array_props=arrays,
                color_ramp=ramp,
                input_defaults=defaults,
            ))
        links: list[tuple[str, int, str, str, int, str, bool]] = []
        for link in getattr(nt, "links", ()) or ():
            try:
                fn, tn = link.from_node, link.to_node
                fs, ts = link.from_socket, link.to_socket
                if fn is None or tn is None or fs is None or ts is None:
                    continue
                fouts = list(fn.outputs)
                tins = list(tn.inputs)
                fidx = fouts.index(fs) if fs in fouts else 0
                tidx = tins.index(ts) if ts in tins else 0
                links.append((
                    str(fn.name),
                    int(fidx),
                    str(getattr(fs, "identifier", "")),
                    str(tn.name),
                    int(tidx),
                    str(getattr(ts, "identifier", "")),
                    bool(getattr(link, "is_muted", False)),
                ))
            except Exception:
                continue
        return _NodeTreeSnapshot(
            tree_name=str(getattr(nt, "name", "")),
            bl_idname=str(getattr(nt, "bl_idname", "")),
            interface_sockets=iface,
            nodes=nodes,
            links=links,
        )

    def _restore_node_tree_snapshot(self, nt: Any, nt_snap: _NodeTreeSnapshot) -> bool:
        if self._capture_node_tree_snapshot(nt) == nt_snap:
            return False
        iface = getattr(nt, "interface", None)
        if iface is not None:
            cur_iface = [
                (
                    str(it.name),
                    str(getattr(it, "in_out", "")),
                    str(getattr(it, "socket_type", "") or getattr(it, "bl_socket_idname", "")),
                )
                for it in getattr(iface, "items_tree", ()) or ()
                if getattr(it, "item_type", "") == "SOCKET"
            ]
            want_iface = [(n, io, st) for n, io, st, _ in nt_snap.interface_sockets]
            if cur_iface != want_iface:
                for it in list(getattr(iface, "items_tree", ()) or ()):
                    if getattr(it, "item_type", "") == "SOCKET":
                        try:
                            iface.remove(it)
                        except Exception:
                            pass
                for name, in_out, stype, desc in nt_snap.interface_sockets:
                    try:
                        sock_it = iface.new_socket(name=name, description=desc, in_out=in_out, socket_type=stype)
                        if desc and hasattr(sock_it, "description"):
                            sock_it.description = desc
                    except Exception:
                        pass
        nt.links.clear()
        nt.nodes.clear()
        created: dict[str, Any] = {}
        # Pass 1: create nodes & restore properties that affect dynamic socket layout
        for ns in nt_snap.nodes:
            try:
                node = nt.nodes.new(ns.bl_idname)
            except Exception:
                continue
            node.name = ns.name
            node.label = ns.label
            try:
                node.width = ns.width
            except Exception:
                pass
            node.mute = ns.mute
            node.hide = ns.hide
            node.use_custom_color = ns.use_custom_color
            node.color = ns.color
            if ns.sb_pos3d is not None:
                try:
                    node["sb_pos3d"] = list(ns.sb_pos3d)
                except Exception:
                    pass
            if ns.node_tree_name:
                grp = bpy.data.node_groups.get(ns.node_tree_name)
                if grp is not None and hasattr(node, "node_tree"):
                    try:
                        node.node_tree = grp
                    except Exception:
                        pass
            if ns.image_name:
                img = bpy.data.images.get(ns.image_name)
                if img is not None and hasattr(node, "image"):
                    try:
                        node.image = img
                    except Exception:
                        pass
            for pid, val in ns.scalar_props.items():
                try:
                    if getattr(node, pid, None) != val:
                        setattr(node, pid, val)
                except Exception:
                    pass
            for pid, val in ns.array_props.items():
                try:
                    setattr(node, pid, val)
                except Exception:
                    pass
            if ns.color_ramp is not None and hasattr(node, "color_ramp"):
                try:
                    cr = node.color_ramp
                    cr.color_mode = ns.color_ramp[0]
                    cr.interpolation = ns.color_ramp[1]
                    elems = ns.color_ramp[2]
                    if elems:
                        while len(cr.elements) > 1:
                            cr.elements.remove(cr.elements[-1])
                        while len(cr.elements) < len(elems):
                            cr.elements.new(0.5)
                        for i, (pos, col) in enumerate(elems):
                            e = cr.elements[i]
                            e.position = pos
                            e.color = col
                except Exception:
                    pass
            created[ns.name] = node
        # Pass 2: restore frame parenting then node locations (locations are parent-relative)
        for ns in nt_snap.nodes:
            node = created.get(ns.name)
            if node is None:
                continue
            if ns.parent_name:
                parent = created.get(ns.parent_name)
                if parent is not None:
                    try:
                        node.parent = parent
                    except Exception:
                        pass
            node.location = ns.location
        # Pass 3: restore socket input default_values
        for ns in nt_snap.nodes:
            node = created.get(ns.name)
            if node is None:
                continue
            for idx, ident, stype, val in ns.input_defaults:
                sock = None
                if 0 <= idx < len(node.inputs):
                    cand = node.inputs[idx]
                    if not ident or getattr(cand, "identifier", "") == ident:
                        sock = cand
                if sock is None and ident:
                    sock = next((s for s in node.inputs if getattr(s, "identifier", "") == ident), None)
                if sock is None and 0 <= idx < len(node.inputs):
                    sock = node.inputs[idx]
                if sock is None or not hasattr(sock, "default_value"):
                    continue
                try:
                    if stype in ("OBJECT", "MATERIAL", "COLLECTION", "IMAGE"):
                        if not val:
                            sock.default_value = None
                        else:
                            coll = {
                                "OBJECT": bpy.data.objects,
                                "MATERIAL": bpy.data.materials,
                                "COLLECTION": bpy.data.collections,
                                "IMAGE": bpy.data.images,
                            }[stype]
                            sock.default_value = coll.get(str(val))
                    elif stype == "BOOLEAN":
                        sock.default_value = bool(val)
                    elif stype == "INT":
                        sock.default_value = int(val)
                    elif stype == "VALUE":
                        sock.default_value = float(val)
                    elif stype in ("STRING", "MENU"):
                        sock.default_value = str(val)
                    elif isinstance(val, tuple):
                        cur = sock.default_value
                        n = len(cur) if hasattr(cur, "__len__") else len(val)
                        floats = [float(x) for x in val[:n]]
                        while len(floats) < n:
                            floats.append(1.0 if len(floats) == 3 else 0.0)
                        sock.default_value = tuple(floats)
                except Exception:
                    pass
        # Pass 4: restore node links
        for fn, fidx, fid, tn, tidx, tid, muted in nt_snap.links:
            fnode = created.get(fn)
            tnode = created.get(tn)
            if fnode is None or tnode is None:
                continue
            fsock = None
            if 0 <= fidx < len(fnode.outputs):
                cand = fnode.outputs[fidx]
                if not fid or getattr(cand, "identifier", "") == fid:
                    fsock = cand
            if fsock is None and fid:
                fsock = next((s for s in fnode.outputs if getattr(s, "identifier", "") == fid), None)
            if fsock is None and 0 <= fidx < len(fnode.outputs):
                fsock = fnode.outputs[fidx]
            tsock = None
            if 0 <= tidx < len(tnode.inputs):
                cand = tnode.inputs[tidx]
                if not tid or getattr(cand, "identifier", "") == tid:
                    tsock = cand
            if tsock is None and tid:
                tsock = next((s for s in tnode.inputs if getattr(s, "identifier", "") == tid), None)
            if tsock is None and 0 <= tidx < len(tnode.inputs):
                tsock = tnode.inputs[tidx]
            if fsock is not None and tsock is not None:
                try:
                    lk = nt.links.new(fsock, tsock)
                    if muted and hasattr(lk, "is_muted"):
                        lk.is_muted = True
                except Exception:
                    pass
        return True

    @classmethod
    def _capture_fmodifier_snapshot(cls, fmod: Any) -> _FModifierSnapshot:
        scalars: dict[str, Any] = {}
        arrays: dict[str, tuple[Any, ...]] = {}
        for prop in fmod.bl_rna.properties:
            pid = prop.identifier
            if pid in cls._FMOD_SKIP_PROPS or prop.is_readonly:
                continue
            ptype = prop.type
            arr_len = getattr(prop, "array_length", 0)
            try:
                val = getattr(fmod, pid)
            except Exception:
                continue
            if ptype == "FLOAT" and arr_len == 0:
                scalars[pid] = float(val)
            elif ptype == "INT" and arr_len == 0:
                scalars[pid] = int(val)
            elif ptype == "BOOLEAN" and arr_len == 0:
                scalars[pid] = bool(val)
            elif ptype == "STRING":
                scalars[pid] = str(val)
            elif ptype == "ENUM" and not getattr(prop, "is_enum_flag", False):
                scalars[pid] = str(val)
            elif ptype in ("FLOAT", "INT", "BOOLEAN") and arr_len > 0:
                try:
                    if ptype == "BOOLEAN":
                        arrays[pid] = tuple(bool(x) for x in val)
                    elif ptype == "INT":
                        arrays[pid] = tuple(int(x) for x in val)
                    else:
                        arrays[pid] = tuple(float(x) for x in val)
                except (TypeError, ValueError):
                    pass
        env_pts: list[tuple[float, float, float]] = []
        if fmod.type == "ENVELOPE" and hasattr(fmod, "control_points"):
            for cp in fmod.control_points:
                env_pts.append((float(cp.frame), float(cp.min), float(cp.max)))
        return _FModifierSnapshot(
            mtype=str(fmod.type),
            name=str(getattr(fmod, "name", "")),
            mute=bool(getattr(fmod, "mute", False)),
            use_restricted_range=bool(getattr(fmod, "use_restricted_range", False)),
            frame_start=float(getattr(fmod, "frame_start", 0.0)),
            frame_end=float(getattr(fmod, "frame_end", 0.0)),
            blend_in=float(getattr(fmod, "blend_in", 0.0)),
            blend_out=float(getattr(fmod, "blend_out", 0.0)),
            use_influence=bool(getattr(fmod, "use_influence", False)),
            influence=float(getattr(fmod, "influence", 1.0)),
            scalar_props=scalars,
            array_props=arrays,
            envelope_points=env_pts,
        )

    @classmethod
    def _capture_action_snapshot(cls, action: Any) -> _ActionSnapshot:
        slots_out: list[_ActionSlotSnapshot] = []
        for slot in getattr(action, "slots", ()) or ():
            cbag = None
            for layer in getattr(action, "layers", ()) or ():
                for strip in getattr(layer, "strips", ()) or ():
                    if hasattr(strip, "channelbag"):
                        cand = strip.channelbag(slot)
                        if cand is not None:
                            cbag = cand
                            break
                if cbag is not None:
                    break
            fcs_out: list[_FCurveSnapshot] = []
            if cbag is not None:
                for fc in cbag.fcurves:
                    kfs = [
                        _KeyframeSnapshot(
                            co=(float(kp.co[0]), float(kp.co[1])),
                            interpolation=str(kp.interpolation),
                            handle_left_type=str(kp.handle_left_type),
                            handle_right_type=str(kp.handle_right_type),
                            handle_left=(float(kp.handle_left[0]), float(kp.handle_left[1])),
                            handle_right=(float(kp.handle_right[0]), float(kp.handle_right[1])),
                            easing=str(getattr(kp, "easing", "AUTO")),
                            kp_type=str(getattr(kp, "type", "KEYFRAME")),
                        )
                        for kp in fc.keyframe_points
                    ]
                    fmods = [cls._capture_fmodifier_snapshot(m) for m in fc.modifiers]
                    fcs_out.append(_FCurveSnapshot(
                        data_path=str(fc.data_path),
                        array_index=int(fc.array_index),
                        extrapolation=str(fc.extrapolation),
                        mute=bool(fc.mute),
                        lock=bool(fc.lock),
                        auto_smoothing=str(getattr(fc, "auto_smoothing", "NONE")),
                        keyframes=kfs,
                        modifiers=fmods,
                    ))
            slots_out.append(_ActionSlotSnapshot(
                identifier=str(getattr(slot, "identifier", "")),
                target_id_type=str(getattr(slot, "target_id_type", "OBJECT")),
                name_display=str(getattr(slot, "name_display", "")),
                fcurves=fcs_out,
            ))
        return _ActionSnapshot(
            name=str(action.name),
            use_frame_range=bool(getattr(action, "use_frame_range", False)),
            use_cyclic=bool(getattr(action, "use_cyclic", False)),
            frame_start=float(getattr(action, "frame_start", 0.0)),
            frame_end=float(getattr(action, "frame_end", 0.0)),
            slots=slots_out,
        )

    def _restore_action_snapshot(self, act_snap: _ActionSnapshot) -> Any:
        import bpy_extras.anim_utils as anim_utils

        act = bpy.data.actions.get(act_snap.name)
        if act is None:
            act = bpy.data.actions.new(act_snap.name)
        elif self._capture_action_snapshot(act) == act_snap:
            return act

        act.use_frame_range = act_snap.use_frame_range
        act.use_cyclic = act_snap.use_cyclic
        act.frame_start = act_snap.frame_start
        act.frame_end = act_snap.frame_end

        keep_slot_ids: set[str] = set()
        for ssnap in act_snap.slots:
            slot = None
            for existing in act.slots:
                if (
                    str(getattr(existing, "identifier", "")) == ssnap.identifier
                    or (
                        str(getattr(existing, "name_display", "")) == ssnap.name_display
                        and str(getattr(existing, "target_id_type", "")) == ssnap.target_id_type
                    )
                ):
                    slot = existing
                    break
            if slot is None:
                id_type = ssnap.target_id_type if ssnap.target_id_type and ssnap.target_id_type != "UNSPECIFIED" else "OBJECT"
                slot = act.slots.new(id_type=id_type, name=ssnap.name_display or act_snap.name)
            keep_slot_ids.add(str(getattr(slot, "identifier", "")))
            cbag = anim_utils.action_ensure_channelbag_for_slot(act, slot)
            for fc in list(cbag.fcurves):
                cbag.fcurves.remove(fc)
            for fsnap in ssnap.fcurves:
                fc = cbag.fcurves.new(data_path=fsnap.data_path, index=fsnap.array_index)
                fc.extrapolation = fsnap.extrapolation
                fc.mute = fsnap.mute
                fc.lock = fsnap.lock
                try:
                    fc.auto_smoothing = fsnap.auto_smoothing
                except Exception:
                    pass
                if fsnap.keyframes:
                    fc.keyframe_points.add(len(fsnap.keyframes))
                    for kp, ks in zip(fc.keyframe_points, fsnap.keyframes):
                        kp.co = ks.co
                        kp.interpolation = ks.interpolation
                        try:
                            kp.easing = ks.easing
                            kp.type = ks.kp_type
                        except Exception:
                            pass
                        kp.handle_left_type = ks.handle_left_type
                        kp.handle_right_type = ks.handle_right_type
                        kp.handle_left = ks.handle_left
                        kp.handle_right = ks.handle_right
                    fc.update()
                for msnap in fsnap.modifiers:
                    fmod = fc.modifiers.new(type=msnap.mtype)
                    if msnap.name:
                        try:
                            fmod.name = msnap.name
                        except Exception:
                            pass
                    for attr, val in (
                        ("mute", msnap.mute),
                        ("use_restricted_range", msnap.use_restricted_range),
                        ("frame_start", msnap.frame_start),
                        ("frame_end", msnap.frame_end),
                        ("blend_in", msnap.blend_in),
                        ("blend_out", msnap.blend_out),
                        ("use_influence", msnap.use_influence),
                        ("influence", msnap.influence),
                    ):
                        try:
                            setattr(fmod, attr, val)
                        except Exception:
                            pass
                    if msnap.mtype == "GENERATOR" and "poly_order" in msnap.scalar_props:
                        try:
                            fmod.poly_order = int(msnap.scalar_props["poly_order"])
                        except Exception:
                            pass
                    for pid, val in msnap.scalar_props.items():
                        if msnap.mtype == "GENERATOR" and pid == "poly_order":
                            continue
                        try:
                            setattr(fmod, pid, val)
                        except Exception:
                            pass
                    for pid, arr in msnap.array_props.items():
                        try:
                            setattr(fmod, pid, arr)
                        except Exception:
                            pass
                    if msnap.mtype == "ENVELOPE" and hasattr(fmod, "control_points"):
                        for fr, mn, mx in msnap.envelope_points:
                            try:
                                cp = fmod.control_points.add(fr)
                                cp.min = mn
                                cp.max = mx
                            except Exception:
                                pass
        for s_extra in list(act.slots):
            if str(getattr(s_extra, "identifier", "")) not in keep_slot_ids:
                try:
                    act.slots.remove(s_extra)
                except Exception:
                    pass
        return act

    @staticmethod
    def _capture_anim_data_snapshot(ad: Any) -> _AnimDataSnapshot | None:
        if ad is None:
            return None
        if ad.action is None and len(ad.nla_tracks) == 0 and len(ad.drivers) == 0:
            return None
        tracks_out: list[_NlaTrackSnapshot] = []
        for track in ad.nla_tracks:
            strips_out = [
                _NlaStripSnapshot(
                    name=str(st.name),
                    strip_type=str(st.type),
                    action_name=str(st.action.name) if st.action is not None else "",
                    action_slot_identifier=str(getattr(getattr(st, "action_slot", None), "identifier", "")),
                    frame_start=float(st.frame_start),
                    frame_end=float(st.frame_end),
                    action_frame_start=float(st.action_frame_start),
                    action_frame_end=float(st.action_frame_end),
                    scale=float(st.scale),
                    repeat=float(st.repeat),
                    blend_type=str(st.blend_type),
                    extrapolation=str(st.extrapolation),
                    influence=float(st.influence),
                    blend_in=float(st.blend_in),
                    blend_out=float(st.blend_out),
                    use_auto_blend=bool(st.use_auto_blend),
                    mute=bool(st.mute),
                    use_reverse=bool(st.use_reverse),
                    use_sync_length=bool(st.use_sync_length),
                )
                for st in track.strips
            ]
            tracks_out.append(_NlaTrackSnapshot(
                name=str(track.name),
                mute=bool(track.mute),
                is_solo=bool(getattr(track, "is_solo", False)),
                lock=bool(getattr(track, "lock", False)),
                strips=strips_out,
            ))
        drivers_out: list[_DriverSnapshot] = []
        for fc in ad.drivers:
            drv = fc.driver
            vars_out: list[_DriverVarSnapshot] = []
            for var in drv.variables:
                tgts_out = [
                    _DriverTargetSnapshot(
                        id_type=str(getattr(tgt, "id_type", "OBJECT")),
                        id_name=str(tgt.id.name) if tgt.id is not None else "",
                        data_path=str(tgt.data_path),
                        bone_target=str(tgt.bone_target),
                        transform_type=str(tgt.transform_type),
                        rotation_mode=str(tgt.rotation_mode),
                        transform_space=str(tgt.transform_space),
                        context_property=str(getattr(tgt, "context_property", "ACTIVE_SCENE")),
                        use_fallback_value=bool(getattr(tgt, "use_fallback_value", False)),
                        fallback_value=float(getattr(tgt, "fallback_value", 0.0)),
                    )
                    for tgt in var.targets
                ]
                vars_out.append(_DriverVarSnapshot(name=str(var.name), var_type=str(var.type), targets=tgts_out))
            drivers_out.append(_DriverSnapshot(
                data_path=str(fc.data_path),
                array_index=int(fc.array_index),
                driver_type=str(drv.type),
                expression=str(drv.expression),
                use_self=bool(getattr(drv, "use_self", False)),
                variables=vars_out,
            ))
        return _AnimDataSnapshot(
            action_name=str(ad.action.name) if ad.action is not None else "",
            slot_identifier=str(getattr(getattr(ad, "action_slot", None), "identifier", "")),
            use_nla=bool(getattr(ad, "use_nla", True)),
            action_extrapolation=str(getattr(ad, "action_extrapolation", "HOLD")),
            action_blend_type=str(getattr(ad, "action_blend_type", "REPLACE")),
            action_influence=float(getattr(ad, "action_influence", 1.0)),
            use_tweak_mode=bool(getattr(ad, "use_tweak_mode", False)),
            nla_tracks=tracks_out,
            drivers=drivers_out,
        )

    def _restore_anim_data_snapshot(
        self, owner: Any, ad_snap: _AnimDataSnapshot | None, actions_map: dict[str, _ActionSnapshot]
    ) -> bool:
        cur_ad = self._capture_anim_data_snapshot(getattr(owner, "animation_data", None))
        if cur_ad == ad_snap:
            if ad_snap is None:
                return False
            ref_names: list[str] = []
            if ad_snap.action_name:
                ref_names.append(ad_snap.action_name)
            for tsnap in ad_snap.nla_tracks:
                for ss in tsnap.strips:
                    if ss.action_name:
                        ref_names.append(ss.action_name)
            all_match = True
            for aname in ref_names:
                a_obj = bpy.data.actions.get(aname)
                if a_obj is None or aname not in actions_map or self._capture_action_snapshot(a_obj) != actions_map[aname]:
                    all_match = False
                    break
            if all_match:
                return False

        if ad_snap is None:
            ad_cur = getattr(owner, "animation_data", None)
            if ad_cur is None:
                return False
            try:
                ad_cur.use_tweak_mode = False
            except Exception:
                pass
            ad_cur.action = None
            for tr in list(ad_cur.nla_tracks):
                ad_cur.nla_tracks.remove(tr)
            for fc in list(ad_cur.drivers):
                ad_cur.drivers.remove(fc)
            owner.animation_data_clear()
            return True

        ad = getattr(owner, "animation_data", None) or owner.animation_data_create()
        if bool(getattr(ad, "use_tweak_mode", False)):
            try:
                ad.use_tweak_mode = False
            except Exception:
                pass
        for tr in list(ad.nla_tracks):
            ad.nla_tracks.remove(tr)
        for fc in list(ad.drivers):
            ad.drivers.remove(fc)

        if ad_snap.action_name and ad_snap.action_name in actions_map:
            act = self._restore_action_snapshot(actions_map[ad_snap.action_name])
            ad.action = act
            if act is not None and hasattr(ad, "action_slot"):
                slot = None
                if ad_snap.slot_identifier:
                    slot = next((s for s in act.slots if str(getattr(s, "identifier", "")) == ad_snap.slot_identifier), None)
                if slot is None and len(act.slots) > 0:
                    slot = act.slots[0]
                if slot is not None:
                    try:
                        ad.action_slot = slot
                    except Exception:
                        pass
        else:
            ad.action = None

        ad.use_nla = ad_snap.use_nla
        ad.action_extrapolation = ad_snap.action_extrapolation
        ad.action_blend_type = ad_snap.action_blend_type
        ad.action_influence = ad_snap.action_influence

        for tsnap in ad_snap.nla_tracks:
            tr = ad.nla_tracks.new()
            tr.name = tsnap.name
            for ss in sorted(tsnap.strips, key=lambda s: s.frame_start):
                if ss.action_name in actions_map:
                    s_act = self._restore_action_snapshot(actions_map[ss.action_name])
                else:
                    s_act = bpy.data.actions.get(ss.action_name) if ss.action_name else None
                if s_act is None:
                    continue
                st = tr.strips.new(ss.name, int(round(ss.frame_start)), s_act)
                if hasattr(st, "action_slot"):
                    slot = None
                    if ss.action_slot_identifier:
                        slot = next((s for s in s_act.slots if str(getattr(s, "identifier", "")) == ss.action_slot_identifier), None)
                    if slot is None and len(s_act.slots) > 0:
                        slot = s_act.slots[0]
                    if slot is not None:
                        try:
                            st.action_slot = slot
                        except Exception:
                            pass
                for attr, val in (
                    ("use_sync_length", ss.use_sync_length),
                    ("action_frame_start", ss.action_frame_start),
                    ("action_frame_end", ss.action_frame_end),
                    ("scale", ss.scale),
                    ("repeat", ss.repeat),
                    ("blend_type", ss.blend_type),
                    ("extrapolation", ss.extrapolation),
                    ("influence", ss.influence),
                    ("use_auto_blend", ss.use_auto_blend),
                    ("blend_in", ss.blend_in),
                    ("blend_out", ss.blend_out),
                    ("mute", ss.mute),
                    ("use_reverse", ss.use_reverse),
                ):
                    try:
                        setattr(st, attr, val)
                    except Exception:
                        pass
                try:
                    st.frame_start = ss.frame_start
                    st.frame_end = ss.frame_end
                except Exception:
                    try:
                        st.frame_start_raw = ss.frame_start
                        st.frame_end_raw = ss.frame_end
                    except Exception:
                        pass
            tr.mute = tsnap.mute
            tr.is_solo = tsnap.is_solo
            tr.lock = tsnap.lock

        for dsnap in ad_snap.drivers:
            try:
                fc = ad.drivers.new(dsnap.data_path, index=dsnap.array_index)
            except Exception:
                try:
                    fc = owner.driver_add(dsnap.data_path, dsnap.array_index)
                except Exception:
                    continue
            drv = fc.driver
            drv.type = dsnap.driver_type
            drv.expression = dsnap.expression
            try:
                drv.use_self = dsnap.use_self
            except Exception:
                pass
            for vsnap in dsnap.variables:
                var = drv.variables.new()
                var.name = vsnap.name
                var.type = vsnap.var_type
                for tgt, ts in zip(var.targets, vsnap.targets):
                    try:
                        if ts.id_type:
                            tgt.id_type = ts.id_type
                    except Exception:
                        pass
                    if ts.id_name:
                        coll_name = self._ID_TYPE_TO_COLLECTION.get(ts.id_type, "objects")
                        coll = getattr(bpy.data, coll_name, None)
                        if coll is not None:
                            try:
                                tgt.id = coll.get(ts.id_name)
                            except Exception:
                                pass
                    for attr, val in (
                        ("data_path", ts.data_path),
                        ("bone_target", ts.bone_target),
                        ("transform_type", ts.transform_type),
                        ("rotation_mode", ts.rotation_mode),
                        ("transform_space", ts.transform_space),
                        ("context_property", ts.context_property),
                        ("use_fallback_value", ts.use_fallback_value),
                        ("fallback_value", ts.fallback_value),
                    ):
                        try:
                            if hasattr(tgt, attr):
                                setattr(tgt, attr, val)
                        except Exception:
                            pass
        try:
            ad.use_tweak_mode = ad_snap.use_tweak_mode
        except Exception:
            pass
        return True

    def _capture_snapshot(self) -> _SceneSnapshot:
        snaps: list[_ObjectSnapshot] = []
        arm_snaps: list[_ArmatureSnapshot] = []
        light_snaps: list[_LightSnapshot] = []
        gp_snaps: list[_GreasePencilSnapshot] = []
        curve_snaps: list[_CurveSnapshot] = []
        extra_objs: list[tuple[str, str, tuple[float, float, float], str, tuple[float, ...], tuple[float, float, float], str, tuple[str, str, int]]] = []
        data_copy_cache: dict[tuple[str, int], tuple[str, str, int]] = {}
        mesh_data_cache: dict[int, tuple[Any, ...]] = {}
        for obj in self._scene().objects:
            if obj.type == "MESH":
                me = obj.data
                mptr = me.as_pointer() if me is not None else 0
                dkey = ("MESH", mptr)
                dref = data_copy_cache.get(dkey)
                if dref is None and me is not None:
                    dref = self._clone_datablock_for_snapshot("MESH", me)
                    data_copy_cache[dkey] = dref
                dref = dref or ("", "", 0)
                if dref[0]:
                    verts, edges, faces, smooth_flags, mat_indices = [], [], [], [], []
                    seam_edges, hidden_verts, hidden_edges, hidden_faces = [], [], [], []
                    uv_layers_snap, sk_snap, blob = [], [], None
                else:
                    cached_me = mesh_data_cache.get(mptr)
                    if cached_me is None:
                        blob = self._capture_mesh_blob(me) if HAS_NUMPY else None
                        if blob is not None:
                            cached_me = ([], [], [], [], [], [], [], [], [], [], [], blob)
                        else:
                            verts = [(float(v.co.x), float(v.co.y), float(v.co.z)) for v in me.vertices]
                            edges = [(int(e.vertices[0]), int(e.vertices[1])) for e in me.edges]
                            faces = [tuple(int(vi) for vi in p.vertices) for p in me.polygons]
                            smooth_flags = [bool(p.use_smooth) for p in me.polygons]
                            mat_indices = [int(p.material_index) for p in me.polygons]
                            seam_edges = [bool(e.use_seam) for e in me.edges]
                            hidden_verts = [bool(v.hide) for v in me.vertices]
                            hidden_edges = [bool(e.hide) for e in me.edges]
                            hidden_faces = [bool(p.hide) for p in me.polygons]
                            uv_layers_snap = [(uv_l.name, [(float(d.uv.x), float(d.uv.y)) for d in uv_l.data]) for uv_l in me.uv_layers]
                            sk_snap = []
                            if getattr(me, "shape_keys", None) is not None:
                                for kb in me.shape_keys.key_blocks:
                                    sk_snap.append((kb.name, float(kb.value), [(float(pt.co.x), float(pt.co.y), float(pt.co.z)) for pt in kb.data]))
                            cached_me = (
                                verts, edges, faces, smooth_flags, mat_indices,
                                seam_edges, hidden_verts, hidden_edges, hidden_faces,
                                uv_layers_snap, sk_snap, None,
                            )
                        mesh_data_cache[mptr] = cached_me
                    (
                        verts, edges, faces, smooth_flags, mat_indices,
                        seam_edges, hidden_verts, hidden_edges, hidden_faces,
                        uv_layers_snap, sk_snap, blob,
                    ) = cached_me
                vg_snap: list[tuple[str, list[tuple[int, float]]]] = []
                if obj.vertex_groups:
                    by_idx: dict[int, list[tuple[int, float]]] = {vg.index: [] for vg in obj.vertex_groups}
                    for v in me.vertices:
                        for g in v.groups:
                            if g.group in by_idx and g.weight > 1e-6:
                                by_idx[g.group].append((int(v.index), float(g.weight)))
                    for vg in obj.vertex_groups:
                        vg_snap.append((vg.name, by_idx.get(vg.index, [])))
                meta = self._get_material_meta(obj)
                c = meta["color"]
                slots_snap: list[tuple[str, dict[str, Any]]] = [
                    (
                        slot.material.name if slot.material else "",
                        self._get_material_meta_from_mat(slot.material) if slot.material else {},
                    )
                    for slot in getattr(obj, "material_slots", [])
                ]
                mods_snap = self._capture_modifiers_snapshot(obj)
                obj_rmode, obj_rvals = self._read_native_rotation(obj)
                obj_q = self._read_rotation_quaternion(obj)
                snaps.append(
                    _ObjectSnapshot(
                        name=obj.name,
                        location=(float(obj.location.x), float(obj.location.y), float(obj.location.z)),
                        rotation_quaternion=(float(obj_q.w), float(obj_q.x), float(obj_q.y), float(obj_q.z)),
                        scale=(float(obj.scale.x), float(obj.scale.y), float(obj.scale.z)),
                        color=(c[0], c[1], c[2], c[3]),
                        metallic=meta["metallic"],
                        roughness=meta["roughness"],
                        emission=meta["emission"],
                        texture_type=meta["texture_type"],
                        texture_scale=meta["texture_scale"],
                        verts=verts,
                        edges=edges,
                        faces=faces,
                        smooth_flags=smooth_flags,
                        vgroup_weights=vg_snap,
                        mat_indices=mat_indices,
                        seam_edges=seam_edges,
                        uv_layers=uv_layers_snap,
                        shape_keys=sk_snap,
                        material_slots=slots_snap,
                        active_material_index=int(getattr(obj, "active_material_index", 0)),
                        active_vgroup_name=(obj.vertex_groups.active.name if (obj.vertex_groups and obj.vertex_groups.active) else ""),
                        modifiers=mods_snap,
                        data_name=(me.name if me is not None else ""),
                        hidden_verts=hidden_verts,
                        hidden_edges=hidden_edges,
                        hidden_faces=hidden_faces,
                        display_type=str(getattr(obj, "display_type", "TEXTURED")),
                        hide_render=bool(getattr(obj, "hide_render", False)),
                        sb_is_cutter=bool(obj.get("sb_is_cutter", False)),
                        _blob=blob,
                        rotation_mode=obj_rmode,
                        rotation_values=obj_rvals,
                        data_copy_ref=dref,
                    )
                )
            elif obj.type == "ARMATURE":
                bones_s: list[_BoneSnapshot] = []
                for dbone in obj.data.bones:
                    pbone = obj.pose.bones.get(dbone.name) if obj.pose else None
                    pr = (1.0, 0.0, 0.0, 0.0)
                    pr_mode = "QUATERNION"
                    pr_vals: tuple[float, ...] = pr
                    pl = (0.0, 0.0, 0.0)
                    ps = (1.0, 1.0, 1.0)
                    if pbone is not None:
                        pr_mode, pr_vals = self._read_native_rotation(pbone)
                        q = self._read_rotation_quaternion(pbone)
                        pr = (float(q.w), float(q.x), float(q.y), float(q.z))
                        pl = (float(pbone.location.x), float(pbone.location.y), float(pbone.location.z))
                        ps = (float(pbone.scale.x), float(pbone.scale.y), float(pbone.scale.z))
                    bones_s.append(
                        _BoneSnapshot(
                            name=dbone.name,
                            parent=dbone.parent.name if dbone.parent else "",
                            use_connect=bool(dbone.use_connect),
                            head=(float(dbone.head_local.x), float(dbone.head_local.y), float(dbone.head_local.z)),
                            tail=(float(dbone.tail_local.x), float(dbone.tail_local.y), float(dbone.tail_local.z)),
                            roll=float(getattr(dbone, "roll", 0.0)),
                            pose_rot=pr,
                            pose_loc=pl,
                            use_deform=bool(getattr(dbone, "use_deform", True)),
                            pose_scale=ps,
                            pose_rot_mode=pr_mode,
                            pose_rot_values=pr_vals,
                            constraints=self._capture_constraints_snapshot(pbone.constraints) if pbone is not None else [],
                        )
                    )
                sel_st = dict(self.rig_ops._get_sel_state(obj))
                sel_st["selected"] = list(sel_st.get("selected", []))
                arm_rmode, arm_rvals = self._read_native_rotation(obj)
                arm_q = self._read_rotation_quaternion(obj)
                arm_snaps.append(
                    _ArmatureSnapshot(
                        name=obj.name,
                        location=(float(obj.location.x), float(obj.location.y), float(obj.location.z)),
                        rotation_quaternion=(float(arm_q.w), float(arm_q.x), float(arm_q.y), float(arm_q.z)),
                        scale=(float(obj.scale.x), float(obj.scale.y), float(obj.scale.z)),
                        bones=bones_s,
                        sel_state=sel_st,
                        rotation_mode=arm_rmode,
                        rotation_values=arm_rvals,
                    )
                )
            elif obj.type == "LIGHT" and obj.data is not None:
                ld = obj.data
                lc = ld.color
                l_rmode, l_rvals = self._read_native_rotation(obj)
                l_q = self._read_rotation_quaternion(obj)
                l_key = ("LIGHT", ld.as_pointer())
                l_ref = data_copy_cache.get(l_key)
                if l_ref is None:
                    l_ref = self._clone_datablock_for_snapshot("LIGHT", ld)
                    data_copy_cache[l_key] = l_ref
                light_snaps.append(
                    _LightSnapshot(
                        name=obj.name,
                        light_type=str(ld.type),
                        energy=float(ld.energy),
                        color=(float(lc[0]), float(lc[1]), float(lc[2])),
                        size=float(getattr(ld, "size", 1.2)),
                        spot_size=float(getattr(ld, "spot_size", 0.7854)),
                        location=(float(obj.location.x), float(obj.location.y), float(obj.location.z)),
                        rotation_quaternion=(float(l_q.w), float(l_q.x), float(l_q.y), float(l_q.z)),
                        rotation_mode=l_rmode,
                        rotation_values=l_rvals,
                        data_copy_ref=l_ref,
                        data_name=str(ld.name),
                    )
                )
            elif obj.type == "GREASEPENCIL" and obj.data is not None:
                raw_col = obj.get("sb_gp_color", [1.0, 0.85, 0.25, 1.0])
                gp_col = (
                    float(raw_col[0]) if len(raw_col) > 0 else 1.0,
                    float(raw_col[1]) if len(raw_col) > 1 else 0.85,
                    float(raw_col[2]) if len(raw_col) > 2 else 0.25,
                    float(raw_col[3]) if len(raw_col) > 3 else 1.0,
                )
                gp_key = ("GREASEPENCIL", obj.data.as_pointer())
                gp_ref = data_copy_cache.get(gp_key)
                if gp_ref is None:
                    gp_ref = self._clone_datablock_for_snapshot("GREASEPENCIL", obj.data)
                    data_copy_cache[gp_key] = gp_ref
                gp_rmode, gp_rvals = self._read_native_rotation(obj)
                gp_q = self._read_rotation_quaternion(obj)
                gp_snaps.append(
                    _GreasePencilSnapshot(
                        name=obj.name,
                        location=(float(obj.location.x), float(obj.location.y), float(obj.location.z)),
                        rotation_quaternion=(float(gp_q.w), float(gp_q.x), float(gp_q.y), float(gp_q.z)),
                        scale=(float(obj.scale.x), float(obj.scale.y), float(obj.scale.z)),
                        color=gp_col,
                        layers=[],
                        rotation_mode=gp_rmode,
                        rotation_values=gp_rvals,
                        data_copy_ref=gp_ref,
                        data_name=str(obj.data.name),
                        has_material=any(m is not None for m in getattr(obj.data, "materials", ())),
                    )
                )
            elif obj.type == "CURVE" and obj.data is not None:
                cd = obj.data
                c_meta = self._get_material_meta(obj)
                cc = c_meta["color"]
                c_key = ("CURVE", cd.as_pointer())
                c_ref = data_copy_cache.get(c_key)
                if c_ref is None:
                    c_ref = self._clone_datablock_for_snapshot("CURVE", cd)
                    data_copy_cache[c_key] = c_ref
                c_rmode, c_rvals = self._read_native_rotation(obj)
                c_q = self._read_rotation_quaternion(obj)
                has_mir_x = any(m.type == "MIRROR" and bool(m.use_axis[0]) for m in obj.modifiers)
                curve_snaps.append(
                    _CurveSnapshot(
                        name=obj.name,
                        location=(float(obj.location.x), float(obj.location.y), float(obj.location.z)),
                        rotation_quaternion=(float(c_q.w), float(c_q.x), float(c_q.y), float(c_q.z)),
                        scale=(float(obj.scale.x), float(obj.scale.y), float(obj.scale.z)),
                        bevel_depth=float(cd.bevel_depth),
                        bevel_resolution=int(cd.bevel_resolution),
                        extrude=float(cd.extrude),
                        use_fill_caps=bool(getattr(cd, "use_fill_caps", True)),
                        mirror_x=has_mir_x,
                        color=(cc[0], cc[1], cc[2], cc[3]),
                        splines=[],
                        rotation_mode=c_rmode,
                        rotation_values=c_rvals,
                        data_copy_ref=c_ref,
                        data_name=str(cd.name),
                        has_material=any(m is not None for m in getattr(cd, "materials", ())),
                    )
                )
            else:
                e_rmode, e_rvals = self._read_native_rotation(obj)
                e_ref: tuple[str, str, int] = ("", "", 0)
                e_dname = ""
                if obj.data is not None:
                    e_dname = str(obj.data.name)
                    e_key = (str(obj.type), obj.data.as_pointer())
                    cached_e = data_copy_cache.get(e_key)
                    if cached_e is None:
                        cached_e = self._clone_datablock_for_snapshot(str(obj.type), obj.data)
                        data_copy_cache[e_key] = cached_e
                    e_ref = cached_e
                extra_objs.append((
                    obj.name,
                    str(obj.type),
                    (float(obj.location.x), float(obj.location.y), float(obj.location.z)),
                    e_rmode,
                    e_rvals,
                    (float(obj.scale.x), float(obj.scale.y), float(obj.scale.z)),
                    e_dname,
                    e_ref,
                ))
        vl = self._view_layer()
        scene = self._scene()
        cur_act = vl.objects.active.name if (vl is not None and vl.objects.active is not None) else ""
        hidden_objs = [o.name for o in scene.objects if o.hide_viewport]
        locked_objs = [o.name for o in scene.objects if bool(getattr(o, "hide_select", False))]
        parenting_map = self._capture_parenting_snapshot()
        obj_constraints_map: dict[str, list[_ConstraintSnapshot]] = {}
        mat_trees: dict[str, _NodeTreeSnapshot] = {}
        geo_trees: dict[str, _NodeTreeSnapshot] = {}
        anim_data_map: dict[str, _AnimDataSnapshot] = {}
        actions_map: dict[str, _ActionSnapshot] = {}
        for o in scene.objects:
            if len(o.constraints) > 0:
                obj_constraints_map[o.name] = self._capture_constraints_snapshot(o.constraints)
            for slot in getattr(o, "material_slots", ()):
                m_it = getattr(slot, "material", None)
                if (
                    m_it is not None
                    and m_it.name not in mat_trees
                    and getattr(m_it, "use_nodes", False)
                    and getattr(m_it, "node_tree", None) is not None
                ):
                    mat_trees[m_it.name] = self._capture_node_tree_snapshot(m_it.node_tree)
            for mod in getattr(o, "modifiers", ()):
                if mod.type == "NODES" and getattr(mod, "node_group", None) is not None:
                    ng = mod.node_group
                    if ng.name not in geo_trees:
                        geo_trees[ng.name] = self._capture_node_tree_snapshot(ng)
            ad_o = getattr(o, "animation_data", None)
            ad_snap = self._capture_anim_data_snapshot(ad_o)
            if ad_snap is not None:
                anim_data_map[o.name] = ad_snap
                if ad_o.action is not None and ad_o.action.name not in actions_map:
                    actions_map[ad_o.action.name] = self._capture_action_snapshot(ad_o.action)
                for tr in ad_o.nla_tracks:
                    for st in tr.strips:
                        if st.action is not None and st.action.name not in actions_map:
                            actions_map[st.action.name] = self._capture_action_snapshot(st.action)
        comp_ng = getattr(scene, "compositing_node_group", None)
        comp_tree_snap = self._capture_node_tree_snapshot(comp_ng) if comp_ng is not None else None
        comp_use_nodes = bool(getattr(scene, "use_nodes", False))
        return _SceneSnapshot(
            meshes=snaps,
            armatures=arm_snaps,
            active_object=cur_act,
            edit_objects=sorted(self._edit_mode_objects),
            explicit_mode=self._explicit_mode_override,
            extra_transforms=[],
            hidden_objects=hidden_objs,
            locked_objects=locked_objs,
            lights=light_snaps,
            grease_pencils=gp_snaps,
            curves=curve_snaps,
            extra_objects=extra_objs,
            parenting=parenting_map,
            object_constraints=obj_constraints_map,
            material_node_trees=mat_trees,
            geometry_node_trees=geo_trees,
            compositor_tree=comp_tree_snap,
            compositor_use_nodes=comp_use_nodes,
            anim_data=anim_data_map,
            actions=actions_map,
        )

    @staticmethod
    def _collect_snapshot_refs(snap: _SceneSnapshot | None) -> list[tuple[str, str, int]]:
        if snap is None:
            return []
        refs: list[tuple[str, str, int]] = []
        for s in snap.meshes:
            if s.data_copy_ref[0]:
                refs.append(s.data_copy_ref)
        for ls in snap.lights:
            if ls.data_copy_ref[0]:
                refs.append(ls.data_copy_ref)
        for gs in snap.grease_pencils:
            if gs.data_copy_ref[0]:
                refs.append(gs.data_copy_ref)
        for cs in snap.curves:
            if cs.data_copy_ref[0]:
                refs.append(cs.data_copy_ref)
        for eo in snap.extra_objects:
            if eo[7][0]:
                refs.append(eo[7])
        return refs

    def _active_snapshot_refs(self) -> set[tuple[str, str, int]]:
        active: set[tuple[str, str, int]] = set()
        for st in (self._undo_stack, self._redo_stack):
            for sn in st:
                active.update(self._collect_snapshot_refs(sn))
        if self._pending_central_snap is not None:
            active.update(self._collect_snapshot_refs(self._pending_central_snap))
        if isinstance(self._last_op_record, dict):
            pre_s = self._last_op_record.get("pre_snapshot")
            if isinstance(pre_s, _SceneSnapshot):
                active.update(self._collect_snapshot_refs(pre_s))
        return active

    def _free_snapshot(self, snap: _SceneSnapshot | None) -> None:
        refs = self._collect_snapshot_refs(snap)
        if not refs:
            return
        keep = self._active_snapshot_refs()
        seen: set[tuple[str, str, int]] = set()
        for ref in refs:
            if ref in seen or ref in keep:
                continue
            seen.add(ref)
            self._free_datablock_ref(ref)

    @staticmethod
    def is_sender_host(params: dict[str, Any] | None) -> bool:
        """Return True iff the command comes from a trusted session host (or direct local engine call without sender_id)."""
        if not isinstance(params, dict):
            return True
        if "_sender_is_host" in params:
            return bool(params["_sender_is_host"])
        if params.get("_sender_id"):
            return False
        return True

    @staticmethod
    def _collect_snapshot_node_group_names(snap_rec: _SceneSnapshot) -> set[str]:
        """Collect all node_group names referenced by modifiers, GN trees, compositor, and nested Group nodes."""
        names: set[str] = set()
        for ms_obj in snap_rec.meshes:
            for ms in ms_obj.modifiers:
                if ms.gn_group_name:
                    names.add(ms.gn_group_name)
        for gn_name in snap_rec.geometry_node_trees.keys():
            if gn_name:
                names.add(gn_name)
        if snap_rec.compositor_tree is not None and snap_rec.compositor_tree.tree_name:
            names.add(snap_rec.compositor_tree.tree_name)
        trees: list[_NodeTreeSnapshot] = list(snap_rec.material_node_trees.values()) + list(
            snap_rec.geometry_node_trees.values()
        )
        if snap_rec.compositor_tree is not None:
            trees.append(snap_rec.compositor_tree)
        for nt_snap in trees:
            for ns in nt_snap.nodes:
                if ns.node_tree_name:
                    names.add(ns.node_tree_name)
        return names

    def _commit_undo_snapshot(self, snap: _SceneSnapshot) -> None:
        self._undo_stack.append(snap)
        evicted: _SceneSnapshot | None = None
        if len(self._undo_stack) > self.MAX_UNDO_STEPS:
            evicted = self._undo_stack.pop(0)
        dropped_redo = list(self._redo_stack)
        self._redo_stack.clear()
        if evicted is not None:
            self._free_snapshot(evicted)
        dropped_ng_names: set[str] = set()
        for rs in dropped_redo:
            dropped_ng_names.update(self._collect_snapshot_node_group_names(rs))
            self._free_snapshot(rs)
        if dropped_ng_names and HAS_BPY:
            for ng in bpy.data.node_groups:
                if ng.name in dropped_ng_names and getattr(ng, "users", 1) == 0:
                    self._preexisting_orphans.discard(int(ng.session_uid))
        if dropped_redo:
            self._purge_orphan_datablocks(preserve_redo_ngs=False)
        elif evicted is not None:
            self._purge_orphan_datablocks(preserve_redo_ngs=bool(self._redo_stack))

    def _push_undo(self) -> None:
        if self._in_adjust_last_op:
            return
        if self._pending_central_snap is not None:
            snap = self._pending_central_snap
            self._pending_central_snap = None
        else:
            snap = self._capture_snapshot()
        self._handler_pushed_undo = True
        self._commit_undo_snapshot(snap)

    def _discard_last_undo(self) -> None:
        if self._undo_stack:
            sn = self._undo_stack.pop()
            self._free_snapshot(sn)

    def clear_undo_stacks(self) -> None:
        dropped = list(self._undo_stack) + list(self._redo_stack)
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._open_drag_undo.clear()
        old_rec = self._last_op_record
        self._last_op_record = None
        if isinstance(old_rec, dict) and isinstance(old_rec.get("pre_snapshot"), _SceneSnapshot):
            dropped.append(old_rec["pre_snapshot"])
        for sn in dropped:
            self._free_snapshot(sn)

    def _record_drag_undo(self, op_family: str, target_key: str, record_undo: bool) -> None:
        """Capture pre-drag snapshot on the FIRST streaming packet (record_undo=False) and close on commit (record_undo=True)."""
        if self._in_adjust_last_op:
            return
        key = (op_family, target_key)
        if not record_undo:
            if key not in self._open_drag_undo:
                self._push_undo()
                self._open_drag_undo.add(key)
        else:
            if key in self._open_drag_undo:
                self._open_drag_undo.discard(key)
            else:
                self._push_undo()

    @staticmethod
    def _armature_bones_match(arm_obj: Any, bones_snap: list[_BoneSnapshot]) -> bool:
        dbones = arm_obj.data.bones
        if len(dbones) != len(bones_snap):
            return False
        for db, bs in zip(dbones, bones_snap):
            if db.name != bs.name:
                return False
            par = db.parent.name if db.parent else ""
            if par != bs.parent or bool(db.use_connect) != bs.use_connect:
                return False
            if bool(getattr(db, "use_deform", True)) != bs.use_deform:
                return False
            if (db.head_local - Vector(bs.head)).length_squared > 1e-8:
                return False
            if (db.tail_local - Vector(bs.tail)).length_squared > 1e-8:
                return False
            if abs(float(getattr(db, "roll", 0.0)) - bs.roll) > 1e-4:
                return False
        return True

    def _remove_object_and_orphans(self, obj: Any) -> None:
        """Remove obj from scene/blendfile and purge zero-user data, materials, images, actions & node_groups."""
        obj_name = str(getattr(obj, "name", ""))
        data = getattr(obj, "data", None)
        obj_type = str(getattr(obj, "type", ""))
        mats = [getattr(s, "material", None) for s in getattr(obj, "material_slots", []) if getattr(s, "material", None) is not None]
        cand_acts: list[Any] = []
        for ad_owner in (obj, data, getattr(data, "shape_keys", None) if data is not None else None):
            ad = getattr(ad_owner, "animation_data", None) if ad_owner is not None else None
            if ad is not None and getattr(ad, "action", None) is not None:
                cand_acts.append(ad.action)
        ngs = [getattr(m, "node_group", None) for m in getattr(obj, "modifiers", []) if getattr(m, "node_group", None) is not None]
        for ng_item in ngs:
            ad_ng = getattr(ng_item, "animation_data", None)
            if ad_ng is not None and getattr(ad_ng, "action", None) is not None:
                cand_acts.append(ad_ng.action)

        bpy.data.objects.remove(obj, do_unlink=True)

        if data is not None and getattr(data, "users", 1) == 0:
            col_map = {
                "MESH": ("meshes",),
                "ARMATURE": ("armatures",),
                "CURVE": ("curves",),
                "SURFACE": ("curves",),
                "FONT": ("curves",),
                "CURVES": ("hair_curves",),
                "LIGHT": ("lights",),
                "CAMERA": ("cameras",),
                "GREASEPENCIL": ("grease_pencils_v3", "grease_pencils"),
                "META": ("metaballs",),
                "POINTCLOUD": ("pointclouds",),
                "LATTICE": ("lattices",),
                "VOLUME": ("volumes",),
                "LIGHT_PROBE": ("lightprobes",),
                "SPEAKER": ("speakers",),
            }
            for attr in col_map.get(obj_type, ()):
                col = getattr(bpy.data, attr, None)
                if col is not None:
                    try:
                        col.remove(data)
                        break
                    except Exception:
                        pass

        cand_imgs: list[Any] = []
        if hasattr(self, "uv_paint") and self.uv_paint is not None and obj_name:
            backed_im = self.uv_paint._checker_backup.pop(obj_name, None)
            if backed_im is not None:
                cand_imgs.append(backed_im)
        for mat in mats:
            if getattr(mat, "users", 1) == 0:
                nt_m = getattr(mat, "node_tree", None)
                if nt_m is not None:
                    for n in getattr(nt_m, "nodes", []):
                        im = getattr(n, "image", None)
                        if im is not None:
                            cand_imgs.append(im)
                try:
                    bpy.data.materials.remove(mat)
                except Exception:
                    pass

        for im in cand_imgs:
            if getattr(im, "users", 1) == 0:
                if hasattr(self, "uv_paint") and self.uv_paint is not None:
                    self.uv_paint._canvases.pop(im.name, None)
                try:
                    bpy.data.images.remove(im)
                except Exception:
                    pass

        for ng in ngs:
            if getattr(ng, "users", 1) == 0:
                try:
                    bpy.data.node_groups.remove(ng)
                except Exception:
                    pass

        for a_item in cand_acts:
            if a_item is not None and getattr(a_item, "users", 1) == 0:
                try:
                    bpy.data.actions.remove(a_item)
                except Exception:
                    pass

        self._purge_orphan_datablocks(preserve_redo_ngs=bool(self._redo_stack))

    @staticmethod
    def _zero_user_uids() -> set[int]:
        return {
            int(item.session_uid)
            for coll in (bpy.data.materials, bpy.data.images, bpy.data.node_groups, bpy.data.actions)
            for item in coll
            if item.users == 0
        }

    def _purge_orphan_datablocks(self, preserve_redo_ngs: bool = False) -> None:
        """Sweep zero-user materials, images, node_groups, and actions while keeping active backups/redo trees."""
        backed_imgs: set[Any] = set()
        if hasattr(self, "uv_paint") and self.uv_paint is not None:
            live_names = {o.name for o in self._scene().objects}
            for k in list(self.uv_paint._checker_backup.keys()):
                if k not in live_names:
                    self.uv_paint._checker_backup.pop(k, None)
            backed_imgs = set(self.uv_paint._checker_backup.values())

        for mat_item in list(bpy.data.materials):
            if getattr(mat_item, "users", 1) == 0 and mat_item.session_uid not in self._preexisting_orphans:
                try:
                    bpy.data.materials.remove(mat_item)
                except Exception:
                    pass

        for im_item in list(bpy.data.images):
            if getattr(im_item, "users", 1) == 0 and im_item not in backed_imgs and im_item.session_uid not in self._preexisting_orphans:
                if hasattr(self, "uv_paint") and self.uv_paint is not None:
                    self.uv_paint._canvases.pop(im_item.name, None)
                try:
                    bpy.data.images.remove(im_item)
                except Exception:
                    pass

        keep_ng_names: set[str] = set()
        comp_ng = getattr(self._scene(), "compositing_node_group", None)
        if comp_ng is not None:
            keep_ng_names.add(comp_ng.name)
        if preserve_redo_ngs:
            for snap_rec in self._redo_stack:
                keep_ng_names.update(self._collect_snapshot_node_group_names(snap_rec))

        for _ in range(4):
            removed_any = False
            for ng_item in list(bpy.data.node_groups):
                if getattr(ng_item, "users", 1) == 0 and ng_item.name not in keep_ng_names and ng_item.session_uid not in self._preexisting_orphans:
                    try:
                        bpy.data.node_groups.remove(ng_item)
                        removed_any = True
                    except Exception:
                        pass
            if not removed_any:
                break

        for act_item in list(bpy.data.actions):
            if getattr(act_item, "users", 1) == 0 and act_item.session_uid not in self._preexisting_orphans:
                try:
                    bpy.data.actions.remove(act_item)
                except Exception:
                    pass

    @staticmethod
    def _capture_mesh_blob(me: Any) -> _MeshBlob | None:
        if not HAS_NUMPY or me is None:
            return None
        n_v = len(me.vertices)
        n_e = len(me.edges)
        n_p = len(me.polygons)
        n_l = len(me.loops)
        co_a = np.empty(n_v * 3, dtype=np.float32) if n_v > 0 else np.empty(0, dtype=np.float32)
        hv_a = np.empty(n_v, dtype=bool) if n_v > 0 else np.empty(0, dtype=bool)
        if n_v > 0:
            me.vertices.foreach_get("co", co_a)
            me.vertices.foreach_get("hide", hv_a)
        ev_a = np.empty(n_e * 2, dtype=np.int32) if n_e > 0 else np.empty(0, dtype=np.int32)
        se_a = np.empty(n_e, dtype=bool) if n_e > 0 else np.empty(0, dtype=bool)
        he_a = np.empty(n_e, dtype=bool) if n_e > 0 else np.empty(0, dtype=bool)
        if n_e > 0:
            me.edges.foreach_get("vertices", ev_a)
            me.edges.foreach_get("use_seam", se_a)
            me.edges.foreach_get("hide", he_a)
        ls_a = np.empty(n_p, dtype=np.int32) if n_p > 0 else np.empty(0, dtype=np.int32)
        lt_a = np.empty(n_p, dtype=np.int32) if n_p > 0 else np.empty(0, dtype=np.int32)
        lv_a = np.empty(n_l, dtype=np.int32) if n_l > 0 else np.empty(0, dtype=np.int32)
        sm_a = np.empty(n_p, dtype=bool) if n_p > 0 else np.empty(0, dtype=bool)
        mi_a = np.empty(n_p, dtype=np.int32) if n_p > 0 else np.empty(0, dtype=np.int32)
        hf_a = np.empty(n_p, dtype=bool) if n_p > 0 else np.empty(0, dtype=bool)
        if n_p > 0:
            me.polygons.foreach_get("loop_start", ls_a)
            me.polygons.foreach_get("loop_total", lt_a)
            me.polygons.foreach_get("use_smooth", sm_a)
            me.polygons.foreach_get("material_index", mi_a)
            me.polygons.foreach_get("hide", hf_a)
        if n_l > 0:
            me.loops.foreach_get("vertex_index", lv_a)
        uv_arrays: list[tuple[str, Any]] = []
        for uv_l in me.uv_layers:
            nuv = len(uv_l.data)
            uv_a = np.empty(nuv * 2, dtype=np.float32) if nuv > 0 else np.empty(0, dtype=np.float32)
            if nuv > 0:
                uv_l.data.foreach_get("uv", uv_a)
            uv_arrays.append((uv_l.name, uv_a))
        sk_arrays: list[tuple[str, float, Any]] = []
        if getattr(me, "shape_keys", None) is not None:
            for kb in me.shape_keys.key_blocks:
                nkb = len(kb.data)
                kb_a = np.empty(nkb * 3, dtype=np.float32) if nkb > 0 else np.empty(0, dtype=np.float32)
                if nkb > 0:
                    kb.data.foreach_get("co", kb_a)
                sk_arrays.append((kb.name, float(kb.value), kb_a))
        return _MeshBlob(
            n_v=n_v, n_e=n_e, n_p=n_p, n_l=n_l,
            co_a=co_a, hv_a=hv_a, ev_a=ev_a, se_a=se_a, he_a=he_a,
            ls_a=ls_a, lt_a=lt_a, lv_a=lv_a, sm_a=sm_a, mi_a=mi_a, hf_a=hf_a,
            uv_arrays=uv_arrays, sk_arrays=sk_arrays,
        )

    @staticmethod
    def _unpack_blob_geometry(blob: _MeshBlob) -> tuple[list[tuple[float, ...]], list[tuple[int, ...]], list[tuple[int, ...]], list[bool], list[int], list[bool], list[bool], list[bool], list[bool]]:
        verts = [tuple(row) for row in blob.co_a.reshape(blob.n_v, 3).tolist()] if blob.n_v > 0 else []
        edges = [tuple(row) for row in blob.ev_a.reshape(blob.n_e, 2).tolist()] if blob.n_e > 0 else []
        if blob.n_p > 0:
            lv_list = blob.lv_a.tolist()
            faces = [tuple(lv_list[s : s + t]) for s, t in zip(blob.ls_a.tolist(), blob.lt_a.tolist())]
            smooth_flags = blob.sm_a.tolist()
            mat_indices = blob.mi_a.tolist()
            hidden_faces = blob.hf_a.tolist()
        else:
            faces, smooth_flags, mat_indices, hidden_faces = [], [], [], []
        seam_edges = blob.se_a.tolist() if blob.n_e > 0 else []
        hidden_verts = blob.hv_a.tolist() if blob.n_v > 0 else []
        hidden_edges = blob.he_a.tolist() if blob.n_e > 0 else []
        return verts, edges, faces, smooth_flags, mat_indices, seam_edges, hidden_verts, hidden_edges, hidden_faces

    @staticmethod
    def _materialize_snap(snap: _ObjectSnapshot) -> None:
        blob: _MeshBlob | None = snap._blob
        if blob is None:
            return
        (
            snap.verts, snap.edges, snap.faces, snap.smooth_flags, snap.mat_indices,
            snap.seam_edges, snap.hidden_verts, snap.hidden_edges, snap.hidden_faces,
        ) = BlenderMeshEngine._unpack_blob_geometry(blob)

    @staticmethod
    def _mesh_matches_blob(me: Any, blob: _MeshBlob) -> bool:
        if len(me.vertices) != blob.n_v or len(me.edges) != blob.n_e or len(me.polygons) != blob.n_p or len(me.loops) != blob.n_l:
            return False
        if blob.n_p == 0:
            return True
        cur_ls = np.empty(blob.n_p, dtype=np.int32)
        cur_lt = np.empty(blob.n_p, dtype=np.int32)
        me.polygons.foreach_get("loop_start", cur_ls)
        me.polygons.foreach_get("loop_total", cur_lt)
        if not (np.array_equal(cur_ls, blob.ls_a) and np.array_equal(cur_lt, blob.lt_a)):
            return False
        if blob.n_l > 0:
            cur_lv = np.empty(blob.n_l, dtype=np.int32)
            me.loops.foreach_get("vertex_index", cur_lv)
            if not np.array_equal(cur_lv, blob.lv_a):
                return False
        return True

    def _restore_snapshot(self, scene_snap: _SceneSnapshot) -> list[str]:
        self._open_drag_undo.clear()
        vl = self._view_layer()
        # Preserve the user's current active object & Edit/Pose Mode across Undo/Redo!
        keep_active_name = vl.objects.active.name if (vl is not None and vl.objects.active is not None) else scene_snap.active_object
        keep_edit_objects = set(self._edit_mode_objects)
        keep_explicit_mode = self._explicit_mode_override

        # Ensure OBJECT mode before mutating/removing objects in bpy.data
        if vl is not None and vl.objects.active is not None and getattr(vl.objects.active, "mode", "OBJECT") != "OBJECT":
            try:
                with self._ctx_override(active_obj=vl.objects.active, selected_objs=[vl.objects.active]):
                    bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass

        old_names = {o.name for o in self._scene().objects}
        snap_mesh_names = {s.name for s in scene_snap.meshes}
        snap_arm_names = {s.name for s in scene_snap.armatures}
        snap_light_names = {ls.name for ls in scene_snap.lights}
        snap_gp_names = {gs.name for gs in scene_snap.grease_pencils}
        snap_curve_names = {cs.name for cs in scene_snap.curves}
        snap_extra_names = {eo[0] for eo in scene_snap.extra_objects} | {et[0] for et in scene_snap.extra_transforms}
        all_snap_names = snap_mesh_names | snap_arm_names | snap_light_names | snap_gp_names | snap_curve_names | snap_extra_names

        # Remove only objects that did not exist in the snapshot; update surviving objects IN-PLACE
        # so modifiers, constraints, parenting, and armature links survive Undo/Redo!
        for obj in [o for o in list(self._scene().objects) if o.name not in all_snap_names]:
            self._remove_object_and_orphans(obj)

        restored_data_by_ref: dict[tuple[str, str, int], Any] = {}
        new_names: set[str] = set()
        for snap in scene_snap.meshes:
            existing = bpy.data.objects.get(snap.name)
            rebuilt_topology = False
            restored_from_copy = False
            blob: _MeshBlob | None = snap._blob
            if snap.data_copy_ref[0]:
                fresh_me = restored_data_by_ref.get(snap.data_copy_ref)
                first_use = fresh_me is None
                if first_use:
                    fresh_me = self._restore_datablock_from_snapshot(snap.data_copy_ref, "")
                if fresh_me is not None:
                    restored_data_by_ref[snap.data_copy_ref] = fresh_me
                    restored_from_copy = True
                    if existing is not None and existing.type == "MESH" and existing.name in self._scene().objects:
                        obj = existing
                        old_me = obj.data
                        obj.data = fresh_me
                        if old_me is not None and old_me is not fresh_me and getattr(old_me, "users", 1) == 0:
                            try:
                                bpy.data.meshes.remove(old_me, do_unlink=True)
                            except Exception:
                                pass
                    else:
                        obj = bpy.data.objects.new(snap.name, fresh_me)
                        self._scene().collection.objects.link(obj)
                    if first_use and snap.data_name and fresh_me.name != snap.data_name:
                        try:
                            fresh_me.name = snap.data_name
                        except Exception:
                            pass
            if not restored_from_copy and existing is not None and existing.type == "MESH" and existing.name in self._scene().objects:
                obj = existing
                me = obj.data
                if blob is not None:
                    topo_same = self._mesh_matches_blob(me, blob)
                else:
                    topo_same = (
                        len(me.vertices) == len(snap.verts)
                        and len(me.polygons) == len(snap.faces)
                        and all(tuple(int(vi) for vi in p.vertices) == snap.faces[fi] for fi, p in enumerate(me.polygons))
                    )
                if topo_same:
                    if blob is not None:
                        if blob.n_v > 0:
                            me.vertices.foreach_set("co", blob.co_a)
                            me.vertices.foreach_set("hide", blob.hv_a)
                        if blob.n_p > 0:
                            me.polygons.foreach_set("use_smooth", blob.sm_a)
                            me.polygons.foreach_set("material_index", blob.mi_a)
                            me.polygons.foreach_set("hide", blob.hf_a)
                        if blob.n_e > 0:
                            me.edges.foreach_set("use_seam", blob.se_a)
                            me.edges.foreach_set("hide", blob.he_a)
                    else:
                        if snap.verts:
                            flat_co = [c for vco in snap.verts for c in vco]
                            me.vertices.foreach_set("co", flat_co)
                        if len(me.polygons) == len(snap.smooth_flags):
                            me.polygons.foreach_set("use_smooth", snap.smooth_flags)
                        if len(me.polygons) == len(snap.mat_indices):
                            me.polygons.foreach_set("material_index", snap.mat_indices)
                        if len(me.edges) == len(snap.seam_edges):
                            me.edges.foreach_set("use_seam", snap.seam_edges)
                        if len(me.vertices) == len(snap.hidden_verts):
                            me.vertices.foreach_set("hide", snap.hidden_verts)
                        if len(me.edges) == len(snap.hidden_edges):
                            me.edges.foreach_set("hide", snap.hidden_edges)
                        if len(me.polygons) == len(snap.hidden_faces):
                            me.polygons.foreach_set("hide", snap.hidden_faces)
                    me.update()
                else:
                    self._materialize_snap(snap)
                    rebuilt_topology = True
                    if getattr(me, "shape_keys", None) is not None:
                        try:
                            obj.shape_key_clear()
                        except Exception:
                            pass
                    bm = bmesh.new()
                    try:
                        bm_verts = [bm.verts.new(vco) for vco in snap.verts]
                        bm.verts.index_update()
                        bm.verts.ensure_lookup_table()
                        # Create edges in snapshot order first so edge indices & seams survive topology Undo 1:1
                        for e_idx, (e0, e1) in enumerate(snap.edges):
                            try:
                                be = bm.edges.new((bm_verts[e0], bm_verts[e1]))
                                if e_idx < len(snap.seam_edges) and snap.seam_edges[e_idx]:
                                    be.seam = True
                            except ValueError:
                                pass
                        if snap.faces:
                            for f_idx, fv in enumerate(snap.faces):
                                try:
                                    f = bm.faces.new([bm_verts[vi] for vi in fv])
                                    if f_idx < len(snap.smooth_flags):
                                        f.smooth = snap.smooth_flags[f_idx]
                                    if f_idx < len(snap.mat_indices):
                                        f.material_index = snap.mat_indices[f_idx]
                                except ValueError:
                                    pass
                        bm.edges.index_update()
                        bm.edges.ensure_lookup_table()
                        bm.to_mesh(me)
                        if len(me.vertices) == len(snap.hidden_verts):
                            me.vertices.foreach_set("hide", snap.hidden_verts)
                        if len(me.edges) == len(snap.hidden_edges):
                            me.edges.foreach_set("hide", snap.hidden_edges)
                        if len(me.polygons) == len(snap.hidden_faces):
                            me.polygons.foreach_set("hide", snap.hidden_faces)
                        me.update()
                    finally:
                        bm.free()
            elif not restored_from_copy:
                self._materialize_snap(snap)
                rebuilt_topology = True
                shared_me = None
                if snap.data_name:
                    for other_o in self._scene().objects:
                        if other_o.type == "MESH" and other_o.data is not None and other_o.data.name == snap.data_name:
                            shared_me = other_o.data
                            break
                if shared_me is not None:
                    me = shared_me
                else:
                    me = bpy.data.meshes.new(name=snap.data_name or snap.name)
                    me.from_pydata(snap.verts, snap.edges if not snap.faces else [], snap.faces)
                    if len(me.polygons) == len(snap.smooth_flags):
                        me.polygons.foreach_set("use_smooth", snap.smooth_flags)
                    if len(me.polygons) == len(snap.mat_indices):
                        me.polygons.foreach_set("material_index", snap.mat_indices)
                    if len(me.edges) == len(snap.seam_edges):
                        me.edges.foreach_set("use_seam", snap.seam_edges)
                    if len(me.vertices) == len(snap.hidden_verts):
                        me.vertices.foreach_set("hide", snap.hidden_verts)
                    if len(me.edges) == len(snap.hidden_edges):
                        me.edges.foreach_set("hide", snap.hidden_edges)
                    if len(me.polygons) == len(snap.hidden_faces):
                        me.polygons.foreach_set("hide", snap.hidden_faces)
                    me.update()
                obj = bpy.data.objects.new(snap.name, me)
                self._scene().collection.objects.link(obj)
                if shared_me is None and snap.material_slots:
                    mat = self._ensure_material(obj)
                    self._apply_material_props(
                        mat, color=list(snap.color), metallic=snap.metallic, roughness=snap.roughness,
                        emission_strength=snap.emission, texture_type=snap.texture_type, texture_scale=snap.texture_scale,
                    )

            if not restored_from_copy and blob is not None and blob.uv_arrays:
                n_loops = len(obj.data.loops)
                for uv_name, uv_a in blob.uv_arrays:
                    if len(uv_a) == n_loops * 2 and n_loops > 0:
                        uv_l = obj.data.uv_layers.get(uv_name) or obj.data.uv_layers.new(name=uv_name)
                        uv_l.data.foreach_set("uv", uv_a)
                obj.data.update()
            elif not restored_from_copy and snap.uv_layers:
                n_loops = len(obj.data.loops)
                for uv_name, uv_coords in snap.uv_layers:
                    if len(uv_coords) == n_loops and n_loops > 0:
                        uv_l = obj.data.uv_layers.get(uv_name) or obj.data.uv_layers.new(name=uv_name)
                        flat_uv = [c for uv in uv_coords for c in uv]
                        uv_l.data.foreach_set("uv", flat_uv)
                obj.data.update()

            if not restored_from_copy and blob is not None and blob.sk_arrays:
                v_cnt = len(obj.data.vertices)
                cur_sk_obj = getattr(obj.data, "shape_keys", None)
                cur_sk_names = [kb.name for kb in cur_sk_obj.key_blocks] if cur_sk_obj is not None else []
                snap_sk_names = [sk_name for sk_name, _, _ in blob.sk_arrays]
                if rebuilt_topology or cur_sk_obj is None or cur_sk_names != snap_sk_names:
                    if cur_sk_obj is not None:
                        try:
                            obj.shape_key_clear()
                        except Exception:
                            pass
                    for sk_name, sk_val, sk_a in blob.sk_arrays:
                        if len(sk_a) == v_cnt * 3:
                            kb = obj.shape_key_add(name=sk_name, from_mix=False)
                            kb.value = sk_val
                            if v_cnt > 0:
                                kb.data.foreach_set("co", sk_a)
                else:
                    kblocks = cur_sk_obj.key_blocks
                    for sk_name, sk_val, sk_a in blob.sk_arrays:
                        kb = kblocks.get(sk_name)
                        if kb is not None and len(sk_a) == v_cnt * 3:
                            kb.value = sk_val
                            if v_cnt > 0:
                                kb.data.foreach_set("co", sk_a)
            elif not restored_from_copy and snap.shape_keys:
                v_cnt = len(obj.data.vertices)
                cur_sk_obj = getattr(obj.data, "shape_keys", None)
                cur_sk_names = [kb.name for kb in cur_sk_obj.key_blocks] if cur_sk_obj is not None else []
                snap_sk_names = [sk_name for sk_name, _, _ in snap.shape_keys]
                if rebuilt_topology or cur_sk_obj is None or cur_sk_names != snap_sk_names:
                    if cur_sk_obj is not None:
                        try:
                            obj.shape_key_clear()
                        except Exception:
                            pass
                    for sk_name, sk_val, sk_coords in snap.shape_keys:
                        if len(sk_coords) == v_cnt:
                            kb = obj.shape_key_add(name=sk_name, from_mix=False)
                            kb.value = sk_val
                            flat_sk = [c for pt in sk_coords for c in pt]
                            kb.data.foreach_set("co", flat_sk)
                else:
                    kblocks = cur_sk_obj.key_blocks
                    for sk_name, sk_val, sk_coords in snap.shape_keys:
                        kb = kblocks.get(sk_name)
                        if kb is not None and len(sk_coords) == v_cnt:
                            kb.value = sk_val
                            flat_sk = [c for pt in sk_coords for c in pt]
                            kb.data.foreach_set("co", flat_sk)
            elif not restored_from_copy and getattr(obj.data, "shape_keys", None) is not None:
                try:
                    obj.shape_key_clear()
                except Exception:
                    pass

            obj.location = Vector(snap.location)
            self._write_native_rotation(obj, snap.rotation_mode, snap.rotation_values or snap.rotation_quaternion)
            obj.scale = Vector(snap.scale)
            obj.display_type = snap.display_type
            obj.hide_render = snap.hide_render
            if snap.sb_is_cutter:
                obj["sb_is_cutter"] = True
            elif "sb_is_cutter" in obj:
                del obj["sb_is_cutter"]
            if snap.material_slots and getattr(obj, "data", None) is not None and hasattr(obj.data, "materials"):
                cur_slot_names = [s.material.name if s.material else "" for s in obj.material_slots]
                snap_slot_names = [sn for sn, _ in snap.material_slots]
                if cur_slot_names != snap_slot_names:
                    obj.data.materials.clear()
                    for mname, mmeta in snap.material_slots:
                        if mname:
                            mat_r = bpy.data.materials.get(mname) or bpy.data.materials.new(name=mname)
                            obj.data.materials.append(mat_r)
                        else:
                            obj.data.materials.append(None)
                for s_idx, (mname, mmeta) in enumerate(snap.material_slots):
                    if s_idx < len(obj.data.materials) and obj.data.materials[s_idx] is not None and mmeta:
                        mat_r = obj.data.materials[s_idx]
                        if self._get_material_meta_from_mat(mat_r) != mmeta:
                            self._apply_material_props(
                                mat_r,
                                color=mmeta.get("color"),
                                metallic=mmeta.get("metallic"),
                                roughness=mmeta.get("roughness"),
                                emission_strength=mmeta.get("emission"),
                                transmission=mmeta.get("transmission"),
                                texture_type=mmeta.get("texture_type"),
                                texture_scale=mmeta.get("texture_scale"),
                            )
                if len(obj.data.materials) > 0:
                    obj.active_material_index = max(0, min(len(obj.data.materials) - 1, snap.active_material_index))
            elif not snap.material_slots and getattr(obj, "data", None) is not None and hasattr(obj.data, "materials") and len(obj.data.materials) > 0:
                obj.data.materials.clear()
            if snap.vgroup_weights:
                obj.vertex_groups.clear()
                v_limit = len(obj.data.vertices)
                for vg_name, vw_list in snap.vgroup_weights:
                    vg = obj.vertex_groups.new(name=vg_name)
                    for vi, wt in vw_list:
                        if 0 <= vi < v_limit:
                            vg.add([vi], wt, "REPLACE")
                if snap.active_vgroup_name and snap.active_vgroup_name in obj.vertex_groups:
                    obj.vertex_groups.active_index = obj.vertex_groups[snap.active_vgroup_name].index
                    self.uv_paint._active_weight_group[obj.name] = snap.active_vgroup_name
                elif obj.name in self.uv_paint._active_weight_group:
                    self.uv_paint._active_weight_group.pop(obj.name, None)
            elif obj.vertex_groups:
                obj.vertex_groups.clear()
                self.uv_paint._active_weight_group.pop(obj.name, None)
            self._restore_modifiers_snapshot(obj, snap.modifiers)
            new_names.add(obj.name)

        for asnap in scene_snap.armatures:
            existing_arm = bpy.data.objects.get(asnap.name)
            recreate_arm = False
            if existing_arm is not None and existing_arm.type == "ARMATURE" and existing_arm.name in self._scene().objects:
                arm_obj = existing_arm
            else:
                arm_data = bpy.data.armatures.new(asnap.name)
                arm_obj = bpy.data.objects.new(asnap.name, arm_data)
                self._scene().collection.objects.link(arm_obj)
                recreate_arm = True
            arm_obj.location = Vector(asnap.location)
            self._write_native_rotation(arm_obj, asnap.rotation_mode, asnap.rotation_values or asnap.rotation_quaternion)
            arm_obj.scale = Vector(asnap.scale)
            # Only rebuild edit bones when bone topology actually changed — preserves pose constraints,
            # bone collections, custom shapes, B-Bone settings, and use_deform!
            if recreate_arm or not self._armature_bones_match(arm_obj, asnap.bones):
                with self.rig_ops._edit_armature(arm_obj) as edit_bones:
                    for eb in list(edit_bones):
                        edit_bones.remove(eb)
                    for bsnap in asnap.bones:
                        eb = edit_bones.new(bsnap.name)
                        eb.head = Vector(bsnap.head)
                        eb.tail = Vector(bsnap.tail)
                        eb.roll = bsnap.roll
                        eb.use_deform = bsnap.use_deform
                    for bsnap in asnap.bones:
                        if bsnap.parent and bsnap.parent in edit_bones and bsnap.name in edit_bones:
                            edit_bones[bsnap.name].parent = edit_bones[bsnap.parent]
                            edit_bones[bsnap.name].use_connect = bsnap.use_connect
            for bsnap in asnap.bones:
                pbone = arm_obj.pose.bones.get(bsnap.name) if arm_obj.pose else None
                if pbone is not None:
                    self._write_native_rotation(pbone, bsnap.pose_rot_mode, bsnap.pose_rot_values or bsnap.pose_rot)
                    pbone.location = Vector(bsnap.pose_loc)
                    pbone.scale = Vector(bsnap.pose_scale)
            self.rig_ops._bone_sel[arm_obj.name] = dict(asnap.sel_state)
            new_names.add(arm_obj.name)

        for gs in scene_snap.grease_pencils:
            gp_obj = bpy.data.objects.get(gs.name)
            gp_restored_copy = False
            if gs.data_copy_ref[0]:
                fresh_gp = restored_data_by_ref.get(gs.data_copy_ref)
                first_gp = fresh_gp is None
                if first_gp:
                    fresh_gp = self._restore_datablock_from_snapshot(gs.data_copy_ref, "")
                if fresh_gp is not None:
                    restored_data_by_ref[gs.data_copy_ref] = fresh_gp
                    gp_restored_copy = True
                    if gp_obj is not None and gp_obj.type == "GREASEPENCIL":
                        if gp_obj.name not in self._scene().objects:
                            self._scene().collection.objects.link(gp_obj)
                        old_gp = gp_obj.data
                        gp_obj.data = fresh_gp
                        gp_col = getattr(bpy.data, gs.data_copy_ref[0], None)
                        if old_gp is not None and old_gp is not fresh_gp and gp_col is not None and getattr(old_gp, "users", 1) == 0:
                            try:
                                gp_col.remove(old_gp, do_unlink=True)
                            except Exception:
                                pass
                    else:
                        gp_obj = bpy.data.objects.new(gs.name, fresh_gp)
                        self._scene().collection.objects.link(gp_obj)
                    if first_gp and gs.data_name and fresh_gp.name != gs.data_name:
                        try:
                            fresh_gp.name = gs.data_name
                        except Exception:
                            pass
                    gp_data = fresh_gp
            if not gp_restored_copy and gp_obj is not None and gp_obj.type == "GREASEPENCIL" and gp_obj.data is not None:
                if gp_obj.name not in self._scene().objects:
                    self._scene().collection.objects.link(gp_obj)
                gp_data = gp_obj.data
            elif not gp_restored_copy:
                gp_data = bpy.data.grease_pencils.new(gs.name)
                gp_obj = bpy.data.objects.new(gs.name, gp_data)
                self._scene().collection.objects.link(gp_obj)
            gp_obj.location = gs.location
            self._write_native_rotation(gp_obj, gs.rotation_mode, gs.rotation_values or gs.rotation_quaternion)
            gp_obj.scale = gs.scale
            gp_obj["sb_gp_color"] = list(gs.color)
            if not gp_restored_copy:
                if gs.has_material and len(gp_data.materials) == 0:
                    gp_mat = bpy.data.materials.get("SB_GP3_Ink")
                    if gp_mat is None:
                        gp_mat = bpy.data.materials.new("SB_GP3_Ink")
                        if hasattr(bpy.data.materials, "create_gpencil_data"):
                            bpy.data.materials.create_gpencil_data(gp_mat)
                        if getattr(gp_mat, "grease_pencil", None) is not None:
                            gp_mat.grease_pencil.color = (1.0, 1.0, 1.0, 1.0)
                    gp_data.materials.append(gp_mat)
                snap_layer_map = {lname: frames_list for lname, frames_list in gs.layers}
                for cur_layer in list(gp_data.layers):
                    if cur_layer.name not in snap_layer_map:
                        for fr in list(cur_layer.frames):
                            drw = getattr(fr, "drawing", None)
                            if drw is not None and len(drw.strokes) > 0:
                                drw.remove_strokes(indices=list(range(len(drw.strokes))))
                            try:
                                cur_layer.frames.remove(fr.frame_number)
                            except Exception:
                                pass
                for lname, frames_list in gs.layers:
                    gp_layer = gp_data.layers.get(lname) or gp_data.layers.new(lname)
                    target_fnums = {fnum for fnum, _ in frames_list}
                    for fr in list(gp_layer.frames):
                        if fr.frame_number not in target_fnums:
                            drw = getattr(fr, "drawing", None)
                            if drw is not None and len(drw.strokes) > 0:
                                drw.remove_strokes(indices=list(range(len(drw.strokes))))
                            try:
                                gp_layer.frames.remove(fr.frame_number)
                            except Exception:
                                pass
                    for fnum, strokes_list in frames_list:
                        fr = gp_layer.get_frame_at(fnum)
                        if fr is None:
                            fr = gp_layer.frames.new(fnum)
                        drw = getattr(fr, "drawing", None)
                        if drw is None:
                            continue
                        if len(drw.strokes) > 0:
                            drw.remove_strokes(indices=list(range(len(drw.strokes))))
                        if strokes_list:
                            drw.add_strokes([len(pts) for pts in strokes_list])
                            for s_idx, pts in enumerate(strokes_list):
                                st = drw.strokes[s_idx]
                                for p_idx, (pco, prad, popa, pvc) in enumerate(pts):
                                    pt = st.points[p_idx]
                                    pt.position = pco
                                    pt.radius = prad
                                    if hasattr(pt, "opacity"):
                                        pt.opacity = popa
                                    if hasattr(pt, "vertex_color"):
                                        pt.vertex_color = pvc
                        if hasattr(drw, "tag_positions_changed"):
                            drw.tag_positions_changed()
            new_names.add(gp_obj.name)

        for cs in scene_snap.curves:
            c_obj = bpy.data.objects.get(cs.name)
            c_restored_copy = False
            if cs.data_copy_ref[0]:
                fresh_c = restored_data_by_ref.get(cs.data_copy_ref)
                first_c = fresh_c is None
                if first_c:
                    fresh_c = self._restore_datablock_from_snapshot(cs.data_copy_ref, "")
                if fresh_c is not None:
                    restored_data_by_ref[cs.data_copy_ref] = fresh_c
                    c_restored_copy = True
                    if c_obj is not None and c_obj.type == "CURVE":
                        if c_obj.name not in self._scene().objects:
                            self._scene().collection.objects.link(c_obj)
                        old_c = c_obj.data
                        c_obj.data = fresh_c
                        if old_c is not None and old_c is not fresh_c and getattr(old_c, "users", 1) == 0:
                            try:
                                bpy.data.curves.remove(old_c, do_unlink=True)
                            except Exception:
                                pass
                    else:
                        c_obj = bpy.data.objects.new(cs.name, fresh_c)
                        self._scene().collection.objects.link(c_obj)
                    if first_c and cs.data_name and fresh_c.name != cs.data_name:
                        try:
                            fresh_c.name = cs.data_name
                        except Exception:
                            pass
                    c_data = fresh_c
            if not c_restored_copy and c_obj is not None and c_obj.type == "CURVE" and c_obj.data is not None:
                if c_obj.name not in self._scene().objects:
                    self._scene().collection.objects.link(c_obj)
                c_data = c_obj.data
            elif not c_restored_copy:
                c_data = bpy.data.curves.new(name=f"{cs.name}_Curve", type="CURVE")
                c_data.dimensions = "3D"
                c_obj = bpy.data.objects.new(cs.name, c_data)
                self._scene().collection.objects.link(c_obj)
            if not c_restored_copy:
                c_data.bevel_depth = float(cs.bevel_depth)
                c_data.bevel_resolution = int(cs.bevel_resolution)
                c_data.extrude = float(cs.extrude)
                c_data.use_fill_caps = bool(cs.use_fill_caps)
                c_data.splines.clear()
                for stype, pts_s in cs.splines:
                    if not pts_s:
                        continue
                    sp = c_data.splines.new(type="POLY" if stype not in ("POLY", "NURBS") else stype)
                    sp.points.add(len(pts_s) - 1)
                    for pi, (co4, rad) in enumerate(pts_s):
                        sp.points[pi].co = co4
                        sp.points[pi].radius = float(rad)
                if cs.has_material:
                    self._ensure_material(c_obj, list(cs.color))
            c_obj.location = Vector(cs.location)
            self._write_native_rotation(c_obj, cs.rotation_mode, cs.rotation_values or cs.rotation_quaternion)
            c_obj.scale = Vector(cs.scale)
            has_mx = any(m.type == "MIRROR" and bool(m.use_axis[0]) for m in c_obj.modifiers)
            if cs.mirror_x and not has_mx:
                m_x = c_obj.modifiers.new(name="MirrorX", type="MIRROR")
                m_x.use_axis[0] = True
            elif not cs.mirror_x and has_mx:
                for m in list(c_obj.modifiers):
                    if m.type == "MIRROR":
                        c_obj.modifiers.remove(m)
            c_data.update_tag()
            new_names.add(c_obj.name)

        for ls in scene_snap.lights:
            lobj = bpy.data.objects.get(ls.name)
            l_restored_copy = False
            if ls.data_copy_ref[0]:
                fresh_l = restored_data_by_ref.get(ls.data_copy_ref)
                first_l = fresh_l is None
                if first_l:
                    fresh_l = self._restore_datablock_from_snapshot(ls.data_copy_ref, "")
                if fresh_l is not None:
                    restored_data_by_ref[ls.data_copy_ref] = fresh_l
                    l_restored_copy = True
                    if lobj is not None and lobj.type == "LIGHT":
                        if lobj.name not in self._scene().objects:
                            self._scene().collection.objects.link(lobj)
                        old_l = lobj.data
                        lobj.data = fresh_l
                        l_col = getattr(bpy.data, ls.data_copy_ref[0], None)
                        if old_l is not None and old_l is not fresh_l and l_col is not None and getattr(old_l, "users", 1) == 0:
                            try:
                                l_col.remove(old_l, do_unlink=True)
                            except Exception:
                                pass
                    else:
                        lobj = bpy.data.objects.new(name=ls.name, object_data=fresh_l)
                        self._scene().collection.objects.link(lobj)
                    if first_l and ls.data_name and fresh_l.name != ls.data_name:
                        try:
                            fresh_l.name = ls.data_name
                        except Exception:
                            pass
            if not l_restored_copy:
                if lobj is not None and lobj.type == "LIGHT" and lobj.data is not None:
                    if lobj.name not in self._scene().objects:
                        self._scene().collection.objects.link(lobj)
                    ldata = lobj.data
                else:
                    ldata = bpy.data.lights.new(name=ls.name, type=ls.light_type if ls.light_type in ("POINT", "SUN", "SPOT", "AREA") else "POINT")
                    lobj = bpy.data.objects.new(name=ls.name, object_data=ldata)
                    self._scene().collection.objects.link(lobj)
                if ldata.type != ls.light_type and ls.light_type in ("POINT", "SUN", "SPOT", "AREA"):
                    ldata.type = ls.light_type
                ldata.energy = float(ls.energy)
                ldata.color = tuple(ls.color)
                if hasattr(ldata, "size"):
                    ldata.size = float(ls.size)
                if hasattr(ldata, "spot_size"):
                    ldata.spot_size = float(ls.spot_size)
            lobj.location = Vector(ls.location)
            self._write_native_rotation(lobj, ls.rotation_mode, ls.rotation_values or ls.rotation_quaternion)
            new_names.add(lobj.name)

        for ename, etype, eloc, ermode, ervals, eslc, edname, eref in scene_snap.extra_objects:
            eobj = bpy.data.objects.get(ename)
            restored_d = None
            first_e = False
            if eref[0]:
                restored_d = restored_data_by_ref.get(eref)
                first_e = restored_d is None
                if first_e:
                    restored_d = self._restore_datablock_from_snapshot(eref, "")
                if restored_d is not None:
                    restored_data_by_ref[eref] = restored_d
            if eobj is not None and eobj.type == etype:
                if eobj.name not in self._scene().objects:
                    self._scene().collection.objects.link(eobj)
                if restored_d is not None:
                    old_d = eobj.data
                    eobj.data = restored_d
                    ecol = getattr(bpy.data, eref[0], None)
                    if old_d is not None and old_d is not restored_d and ecol is not None and getattr(old_d, "users", 1) == 0:
                        try:
                            ecol.remove(old_d, do_unlink=True)
                        except Exception:
                            pass
            elif etype == "EMPTY" or restored_d is not None:
                eobj = bpy.data.objects.new(ename, None if etype == "EMPTY" else restored_d)
                self._scene().collection.objects.link(eobj)
            if first_e and restored_d is not None and edname and restored_d.name != edname:
                try:
                    restored_d.name = edname
                except Exception:
                    pass
            if eobj is not None and eobj.name in self._scene().objects:
                eobj.location = Vector(eloc)
                self._write_native_rotation(eobj, ermode, ervals)
                eobj.scale = Vector(eslc)
                new_names.add(eobj.name)

        for ename, eloc, erot, eslc in scene_snap.extra_transforms:
            eobj = bpy.data.objects.get(ename)
            if eobj is not None and eobj.name in self._scene().objects:
                eobj.location = Vector(eloc)
                self._write_native_rotation(eobj, "QUATERNION", erot)
                eobj.scale = Vector(eslc)
                new_names.add(eobj.name)

        hidden_set = set(scene_snap.hidden_objects)
        locked_set = set(scene_snap.locked_objects)
        for o_vis in self._scene().objects:
            o_vis.hide_viewport = o_vis.name in hidden_set
            o_vis.hide_select = o_vis.name in locked_set
        self._solo_active = ""
        self._pre_solo_hidden = None

        # Pass 2: update view layer so recreated armature bones/objects exist before parenting & constraints
        try:
            self._view_layer().update()
        except Exception:
            pass

        # Pass 2a: Object & Bone Parenting (all object types)
        self._restore_parenting_snapshot(scene_snap.parenting)

        # Pass 2b: Object & PoseBone Constraints
        for obj_c in self._scene().objects:
            self._restore_constraints_snapshot(obj_c.constraints, scene_snap.object_constraints.get(obj_c.name, []))
        for asnap in scene_snap.armatures:
            arm_c = bpy.data.objects.get(asnap.name)
            if arm_c is not None and arm_c.pose is not None:
                for bsnap in asnap.bones:
                    pb_c = arm_c.pose.bones.get(bsnap.name)
                    if pb_c is not None:
                        self._restore_constraints_snapshot(pb_c.constraints, bsnap.constraints)

        # Pass 2c: Node Trees (Shader, Geometry Nodes, Blender 5.3 Compositor) in-place
        dirty_node_trees: list[tuple[str, str]] = []
        for mat_name, nt_snap in scene_snap.material_node_trees.items():
            mat_r = bpy.data.materials.get(mat_name)
            if mat_r is None:
                continue
            if not getattr(mat_r, "use_nodes", False):
                mat_r.use_nodes = True
            nt_r = getattr(mat_r, "node_tree", None)
            if nt_r is not None and self._restore_node_tree_snapshot(nt_r, nt_snap):
                for o_m in self._scene().objects:
                    if any(getattr(s, "material", None) == mat_r for s in getattr(o_m, "material_slots", ())):
                        dirty_node_trees.append(("SHADER", o_m.name))
        for ng_name, nt_snap in scene_snap.geometry_node_trees.items():
            ng_r = bpy.data.node_groups.get(ng_name)
            created_ng = False
            if ng_r is None:
                ng_r = bpy.data.node_groups.new(ng_name, nt_snap.bl_idname or "GeometryNodeTree")
                created_ng = True
            changed_ng = self._restore_node_tree_snapshot(ng_r, nt_snap) or created_ng
            for osnap in scene_snap.meshes:
                mobj = bpy.data.objects.get(osnap.name)
                if mobj is None:
                    continue
                for mod, ms in zip(mobj.modifiers, osnap.modifiers):
                    if ms.mod_type == "NODES" and ms.gn_group_name == ng_name:
                        if mod.node_group != ng_r:
                            mod.node_group = ng_r
                            changed_ng = True
                            for sid, v_gn in ms.gn_inputs.items():
                                try:
                                    mod[sid] = v_gn
                                except Exception:
                                    pass
                        if changed_ng:
                            dirty_node_trees.append(("GEOMETRY", mobj.name))
        scene_r = self._scene()
        cur_comp = getattr(scene_r, "compositing_node_group", None)
        if scene_snap.compositor_tree is None:
            if cur_comp is not None:
                scene_r.compositing_node_group = None
                dirty_node_trees.append(("COMPOSITOR", "Scene"))
            try:
                scene_r.use_nodes = bool(scene_snap.compositor_use_nodes)
            except Exception:
                pass
        else:
            ct_snap = scene_snap.compositor_tree
            comp_ng = cur_comp
            if comp_ng is None or comp_ng.name != ct_snap.tree_name:
                comp_ng = bpy.data.node_groups.get(ct_snap.tree_name)
                if comp_ng is None:
                    comp_ng = bpy.data.node_groups.new(
                        ct_snap.tree_name or "SpatialCompositor",
                        ct_snap.bl_idname or "CompositorNodeTree",
                    )
                scene_r.compositing_node_group = comp_ng
                self._restore_node_tree_snapshot(comp_ng, ct_snap)
                dirty_node_trees.append(("COMPOSITOR", "Scene"))
            elif self._restore_node_tree_snapshot(comp_ng, ct_snap):
                dirty_node_trees.append(("COMPOSITOR", "Scene"))
            try:
                scene_r.use_nodes = bool(scene_snap.compositor_use_nodes)
            except Exception:
                pass
        self._last_restore_dirty_node_trees = dirty_node_trees

        # Pass 2d: Animation Data (Blender 5.3 Slotted Actions, NLA Tracks/Strips, Drivers)
        anim_changed: set[str] = set()
        for obj_a in self._scene().objects:
            ad_snap = scene_snap.anim_data.get(obj_a.name)
            if self._restore_anim_data_snapshot(obj_a, ad_snap, scene_snap.actions):
                anim_changed.add(obj_a.name)
        self._last_restore_anim_changed = anim_changed

        # Keep Edit Mode active for objects that still exist after undo/redo!
        self._edit_mode_objects = {
            n for n in keep_edit_objects
            if n in new_names and self._is_mode_compatible_with_obj("EDIT", bpy.data.objects.get(n))
        }

        # Restore active object & reconcile explicit mode override (P1-06 / VRS-14):
        # If the active object that owned keep_explicit_mode was deleted by undo/redo, do not keep a stale override.
        active_was_deleted = bool(keep_active_name) and (keep_active_name not in new_names)
        restored_active = bpy.data.objects.get(keep_active_name) if keep_active_name in new_names else None
        if restored_active is None and self._edit_mode_objects:
            restored_active = bpy.data.objects.get(sorted(self._edit_mode_objects)[0])
        if restored_active is None and scene_snap.active_object in new_names:
            restored_active = bpy.data.objects.get(scene_snap.active_object)

        if active_was_deleted:
            keep_explicit_mode = scene_snap.explicit_mode or ""
        if keep_explicit_mode and (restored_active is None or not self._is_mode_compatible_with_obj(keep_explicit_mode, restored_active)):
            keep_explicit_mode = ""
        self._explicit_mode_override = keep_explicit_mode

        if vl is not None:
            if restored_active is not None:
                try:
                    vl.objects.active = restored_active
                    restored_active.select_set(True)
                    if keep_explicit_mode == "POSE" and restored_active.type == "ARMATURE" and getattr(restored_active, "mode", "OBJECT") != "POSE":
                        with self._ctx_override(active_obj=restored_active, selected_objs=[restored_active]):
                            bpy.ops.object.mode_set(mode="POSE")
                    elif keep_explicit_mode in ("WEIGHT_PAINT", "SCULPT", "TEXTURE_PAINT", "VERTEX_PAINT") and restored_active.type == "MESH":
                        if getattr(restored_active, "mode", "OBJECT") != keep_explicit_mode:
                            with self._ctx_override(active_obj=restored_active, selected_objs=[restored_active]):
                                bpy.ops.object.mode_set(mode=keep_explicit_mode)
                except Exception:
                    pass
            else:
                try:
                    vl.objects.active = None
                except Exception:
                    pass
        try:
            self._view_layer().update()
        except Exception:
            pass

        # Sweep zero-user datablocks orphaned by undo/redo snapshot restoration
        self._purge_orphan_datablocks(preserve_redo_ngs=True)

        return sorted(old_names - new_names)

    # ------------------------------------------------------------------
    # Fast NumPy Serialization (Supports MESH & Evaluated CURVE)
    # ------------------------------------------------------------------

    def serialize_object_mesh(self, obj: Any) -> bytes:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        eval_obj = obj.evaluated_get(depsgraph)
        mesh = eval_obj.to_mesh()

        try:
            mesh.calc_loop_triangles()

            n_verts = len(mesh.vertices)
            n_loops = len(mesh.loops)
            n_tris = len(mesh.loop_triangles)
            n_edges = len(mesh.edges)

            if n_verts == 0 or n_loops == 0 or n_tris == 0:
                positions_g = np.zeros((0, 3), dtype=np.float32)
                normals_g = np.zeros((0, 3), dtype=np.float32)
                indices_cw = np.zeros((0,), dtype=np.uint32)
                edge_indices = np.zeros((0,), dtype=np.uint32)
                uvs = None
                colors_arr = None
            else:
                vert_cos = np.empty(n_verts * 3, dtype=np.float32)
                mesh.vertices.foreach_get("co", vert_cos)
                vert_cos = vert_cos.reshape(n_verts, 3)

                loop_vidx = np.empty(n_loops, dtype=np.int32)
                mesh.loops.foreach_get("vertex_index", loop_vidx)
                positions_g = blender_array_to_godot(vert_cos[loop_vidx])

                normals_b = np.empty(n_loops * 3, dtype=np.float32)
                if hasattr(mesh, "corner_normals") and len(mesh.corner_normals) == n_loops:
                    mesh.corner_normals.foreach_get("vector", normals_b)
                    normals_b = normals_b.reshape(n_loops, 3)
                else:
                    v_norms = np.empty(n_verts * 3, dtype=np.float32)
                    mesh.vertices.foreach_get("normal", v_norms)
                    normals_b = v_norms.reshape(n_verts, 3)[loop_vidx]
                normals_g = blender_array_to_godot(normals_b)

                uvs = None
                if mesh.uv_layers.active is not None and len(mesh.uv_layers.active.data) == n_loops:
                    uv_flat = np.empty(n_loops * 2, dtype=np.float32)
                    mesh.uv_layers.active.data.foreach_get("uv", uv_flat)
                    uvs = uv_flat.reshape(n_loops, 2)
                    uvs[:, 1] = 1.0 - uvs[:, 1]

                # Stream Sculpt Face Sets pastel tints + dark-charcoal Sculpt Mask shading via SBMS vertex colors
                colors_arr = None
                fs_attr = obj.data.attributes.get(".sculpt_face_set") if hasattr(obj.data, "attributes") else None
                if fs_attr is not None and len(fs_attr.data) == len(mesh.polygons) and len(mesh.polygons) > 0:
                    fsv = np.empty(len(mesh.polygons), dtype=np.int32)
                    fs_attr.data.foreach_get("value", fsv)
                    if len(np.unique(np.abs(fsv))) > 1:
                        palette = np.array([
                            [0.86, 0.88, 0.92, 1.0],
                            [0.42, 0.78, 0.96, 1.0],
                            [0.95, 0.56, 0.42, 1.0],
                            [0.46, 0.88, 0.58, 1.0],
                            [0.96, 0.82, 0.38, 1.0],
                            [0.78, 0.54, 0.96, 1.0],
                            [0.36, 0.90, 0.84, 1.0],
                            [0.95, 0.52, 0.74, 1.0],
                        ], dtype=np.float32)
                        loop_poly_idx = np.empty(n_loops, dtype=np.int32)
                        for p_i, poly_obj in enumerate(mesh.polygons):
                            loop_poly_idx[poly_obj.loop_start : poly_obj.loop_start + poly_obj.loop_total] = p_i
                        colors_arr = palette[np.abs(fsv[loop_poly_idx]) % len(palette)].copy()
                mask_attr = obj.data.attributes.get(".sculpt_mask") if hasattr(obj.data, "attributes") else None
                if mask_attr is not None and len(mask_attr.data) == n_verts:
                    mv = np.empty(n_verts, dtype=np.float32)
                    mask_attr.data.foreach_get("value", mv)
                    if float(np.max(mv)) > 0.01:
                        lm = np.clip(mv[loop_vidx], 0.0, 1.0)
                        shade = 1.0 - 0.72 * lm
                        if colors_arr is None:
                            colors_arr = np.column_stack([shade, shade, shade, np.ones_like(shade)]).astype(np.float32)
                        else:
                            colors_arr[:, :3] *= shade[:, None]

                tri_loops = np.empty(n_tris * 3, dtype=np.int32)
                mesh.loop_triangles.foreach_get("loops", tri_loops)
                indices_cw = tri_loops.reshape(n_tris, 3)[:, [0, 2, 1]].astype(np.uint32).reshape(-1)

                if n_edges > 0:
                    edge_verts = np.empty(n_edges * 2, dtype=np.int32)
                    mesh.edges.foreach_get("vertices", edge_verts)
                    v_to_loop = np.full(n_verts, -1, dtype=np.int32)
                    v_to_loop[loop_vidx] = np.arange(n_loops, dtype=np.int32)

                    # Append any loose vertices (e.g. from single-vertex extrude) so wire edges & nodes render!
                    loose_vidx = np.where(v_to_loop < 0)[0]
                    if len(loose_vidx) > 0:
                        loose_pos_g = blender_array_to_godot(vert_cos[loose_vidx])
                        loose_nrm_g = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(loose_vidx), 1))
                        base_idx = len(positions_g)
                        positions_g = np.vstack([positions_g, loose_pos_g])
                        normals_g = np.vstack([normals_g, loose_nrm_g])
                        if uvs is not None:
                            uvs = np.vstack([uvs, np.zeros((len(loose_vidx), 2), dtype=np.float32)])
                        if colors_arr is not None:
                            colors_arr = np.vstack([colors_arr, np.ones((len(loose_vidx), 4), dtype=np.float32)])
                        v_to_loop[loose_vidx] = np.arange(base_idx, base_idx + len(loose_vidx), dtype=np.int32)

                    edge_indices = v_to_loop[edge_verts].astype(np.uint32)
                else:
                    edge_indices = np.zeros((0,), dtype=np.uint32)

            w_loc, w_rot, w_scl = eval_obj.matrix_world.decompose()
            inv_parent = eval_obj.matrix_world.inverted_safe()
            loc_g = blender_vec_to_godot((w_loc.x, w_loc.y, w_loc.z))
            rot_g = blender_quat_to_godot((w_rot.w, w_rot.x, w_rot.y, w_rot.z))
            scale_g = blender_scale_to_godot((w_scl.x, w_scl.y, w_scl.z))
            color = self._get_material_meta(obj)["color"]
        finally:
            eval_obj.to_mesh_clear()

        # Safely collect unrealized Geometry Nodes instances AFTER eval_obj.to_mesh_clear()
        # reading inst.object.data directly (never calling to_mesh() inside object_instances iteration!)
        has_gn = any(m.type == "NODES" and m.show_viewport for m in obj.modifiers)
        if has_gn and HAS_NUMPY:
            max_total_verts = 60000
            extra_pos: list[Any] = []
            extra_nrm: list[Any] = []
            extra_idx: list[Any] = []
            extra_uv: list[Any] = []
            mesh_cache: dict[int, tuple[Any, Any, Any, Any | None]] = {}
            vert_offset = len(positions_g)
            eval_parent_name = obj.name

            # Snapshot instance (mesh_data, matrix_world_copy) tuples first without mutating depsgraph
            inst_list: list[tuple[Any, Any]] = []
            for inst in depsgraph.object_instances:
                if not inst.is_instance or inst.parent is None or inst.parent.name != eval_parent_name:
                    continue
                iobj = inst.object
                if iobj is None or iobj.type != "MESH" or iobj.data is None:
                    continue
                inst_list.append((iobj.data, inst.matrix_world.copy()))
                if len(inst_list) >= 512:
                    break

            for ime, imat in inst_list:
                if vert_offset >= max_total_verts:
                    break
                mid = ime.as_pointer()
                cached = mesh_cache.get(mid)
                if cached is None:
                    in_v = len(ime.vertices)
                    in_l = len(ime.loops)
                    if in_v == 0 or in_l == 0:
                        continue
                    ime.calc_loop_triangles()
                    in_t = len(ime.loop_triangles)
                    if in_t == 0:
                        continue
                    iv_cos = np.empty(in_v * 3, dtype=np.float32)
                    ime.vertices.foreach_get("co", iv_cos)
                    iv_cos = iv_cos.reshape(in_v, 3)

                    il_vidx = np.empty(in_l, dtype=np.int32)
                    ime.loops.foreach_get("vertex_index", il_vidx)
                    il_pos = iv_cos[il_vidx]

                    inrm_b = np.empty(in_l * 3, dtype=np.float32)
                    if hasattr(ime, "corner_normals") and len(ime.corner_normals) == in_l:
                        ime.corner_normals.foreach_get("vector", inrm_b)
                        inrm_b = inrm_b.reshape(in_l, 3)
                    else:
                        iv_n = np.empty(in_v * 3, dtype=np.float32)
                        ime.vertices.foreach_get("normal", iv_n)
                        inrm_b = iv_n.reshape(in_v, 3)[il_vidx]

                    itri = np.empty(in_t * 3, dtype=np.int32)
                    ime.loop_triangles.foreach_get("loops", itri)
                    iidx_local = itri.reshape(in_t, 3)[:, [0, 2, 1]].astype(np.uint32).reshape(-1)

                    iuv_local = None
                    if ime.uv_layers.active is not None and len(ime.uv_layers.active.data) == in_l:
                        iuv = np.empty(in_l * 2, dtype=np.float32)
                        ime.uv_layers.active.data.foreach_get("uv", iuv)
                        iuv_local = iuv.reshape(in_l, 2)
                        iuv_local[:, 1] = 1.0 - iuv_local[:, 1]

                    cached = (il_pos, inrm_b, iidx_local, iuv_local)
                    mesh_cache[mid] = cached

                il_pos, il_nrm, iidx_local, iuv_local = cached
                in_l = len(il_pos)
                if vert_offset + in_l > max_total_verts:
                    break

                rel_mat = inv_parent @ imat
                rot3 = rel_mat.to_3x3()
                rot_np = np.array(
                    [[rot3[0][0], rot3[0][1], rot3[0][2]],
                     [rot3[1][0], rot3[1][1], rot3[1][2]],
                     [rot3[2][0], rot3[2][1], rot3[2][2]]],
                    dtype=np.float32,
                )
                tr_np = np.array([rel_mat.translation.x, rel_mat.translation.y, rel_mat.translation.z], dtype=np.float32)

                ipos_g = blender_array_to_godot((il_pos @ rot_np.T) + tr_np)
                inrm_t = il_nrm @ rot_np.T
                inrm_len = np.linalg.norm(inrm_t, axis=1, keepdims=True)
                inrm_t = np.where(inrm_len > 1e-6, inrm_t / np.maximum(inrm_len, 1e-6), np.array([[0.0, 0.0, 1.0]], dtype=np.float32))
                inrm_g = blender_array_to_godot(inrm_t)

                extra_pos.append(ipos_g)
                extra_nrm.append(inrm_g)
                extra_idx.append(iidx_local + np.uint32(vert_offset))
                if uvs is not None:
                    extra_uv.append(iuv_local if iuv_local is not None else np.zeros((in_l, 2), dtype=np.float32))
                vert_offset += in_l

            if extra_pos:
                positions_g = np.vstack([positions_g] + extra_pos) if len(positions_g) > 0 else np.vstack(extra_pos)
                normals_g = np.vstack([normals_g] + extra_nrm) if len(normals_g) > 0 else np.vstack(extra_nrm)
                indices_cw = np.concatenate([indices_cw] + extra_idx) if len(indices_cw) > 0 else np.concatenate(extra_idx)
                if uvs is not None and extra_uv:
                    uvs = np.vstack([uvs] + extra_uv)

        return pack_sbms_packet(
            object_id=obj.name,
            revision=self.revision,
            positions=positions_g,
            indices=indices_cw,
            pos=loc_g,
            rot=rot_g,
            scale=scale_g,
            base_color=color,
            normals=normals_g,
            uvs=uvs,
            colors=colors_arr if (colors_arr is not None and len(colors_arr) == len(positions_g)) else None,
            edge_indices=edge_indices,
        )

    def serialize_object_topology(self, obj: Any) -> bytes:
        """Serialize BMesh topology (and evaluated deformed positions in Pose/Weight Paint) into SBTP v1."""
        if obj.type != "MESH" or obj.data is None:
            return pack_sbtp_packet(obj.name, self.revision, [], [], [], [], edit_mode_active=False)

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            n_v = len(bm.verts)

            has_arm_or_sk = (
                any(m.type == "ARMATURE" and m.show_viewport and getattr(m, "object", None) is not None for m in getattr(obj, "modifiers", []))
                or (getattr(obj.data, "shape_keys", None) is not None)
            )
            if obj.name not in self._edit_mode_objects and has_arm_or_sk and n_v > 0:
                dg = bpy.context.evaluated_depsgraph_get()
                eval_obj = obj.evaluated_get(dg)
                eval_me = eval_obj.to_mesh()
                try:
                    if len(eval_me.vertices) == n_v:
                        for i, ev in enumerate(eval_me.vertices):
                            bm.verts[i].co = ev.co.copy()
                finally:
                    eval_obj.to_mesh_clear()

            bm.normal_update()
            n_e = len(bm.edges)
            n_f = len(bm.faces)

            if HAS_NUMPY and n_v > 0:
                vp_b = np.array([(v.co.x, v.co.y, v.co.z) for v in bm.verts], dtype=np.float32)
                vp_g = blender_array_to_godot(vp_b)
            else:
                vp_g = [blender_vec_to_godot((v.co.x, v.co.y, v.co.z)) for v in bm.verts]

            if HAS_NUMPY and n_e > 0:
                ei = np.array([(e.verts[0].index, e.verts[1].index) for e in bm.edges], dtype=np.uint32)
            else:
                ei = [(e.verts[0].index, e.verts[1].index) for e in bm.edges]

            if HAS_NUMPY and n_f > 0:
                fc_b = np.array([(f.calc_center_median().x, f.calc_center_median().y, f.calc_center_median().z) for f in bm.faces], dtype=np.float32)
                fn_b = np.array([(f.normal.x, f.normal.y, f.normal.z) for f in bm.faces], dtype=np.float32)
                fc_g = blender_array_to_godot(fc_b)
                fn_g = blender_array_to_godot(fn_b)
            else:
                fc_g = [blender_vec_to_godot(tuple(f.calc_center_median())) for f in bm.faces]
                fn_g = [blender_vec_to_godot(tuple(f.normal)) for f in bm.faces]

            sel = self._selection_store.get(obj.name, {})
            sv = {i for i in sel.get("verts", set()) if 0 <= i < n_v}
            se = {i for i in sel.get("edges", set()) if 0 <= i < n_e}
            sf = {i for i in sel.get("faces", set()) if 0 <= i < n_f}
            seams = {e.index for e in bm.edges if e.seam}
            weights_u8 = self.uv_paint.get_active_weights_u8(obj)
            return pack_sbtp_packet(
                object_id=obj.name,
                revision=self.revision,
                vert_positions=vp_g,
                edge_indices=ei,
                face_centers=fc_g,
                face_normals=fn_g,
                sel_verts=sv,
                sel_edges=se,
                sel_faces=sf,
                edit_mode_active=(obj.name in self._edit_mode_objects),
                seam_edges=seams,
                vert_weights_u8=weights_u8,
            )
        finally:
            bm.free()

    def build_scene_state(self, removed: list[str] | None = None) -> dict[str, Any]:
        scene = self._scene()
        objects_meta: list[dict[str, Any]] = []
        outliner_meta: list[dict[str, Any]] = self.scene_tree.build_outliner_entries()
        cameras_meta: list[dict[str, Any]] = []
        lights_meta: list[dict[str, Any]] = []
        armatures_meta: list[dict[str, Any]] = self.rig_ops.serialize_armatures()

        depsgraph = bpy.context.evaluated_depsgraph_get() if (scene.rigidbody_world is not None or any(len(getattr(o, "constraints", [])) > 0 for o in scene.objects)) else None
        for obj in scene.objects:
            eval_src = obj.evaluated_get(depsgraph) if (depsgraph is not None and (getattr(obj, "rigid_body", None) is not None or len(getattr(obj, "constraints", [])) > 0)) else obj
            w_loc, w_rot, w_scl = eval_src.matrix_world.decompose()
            loc_g = blender_vec_to_godot((w_loc.x, w_loc.y, w_loc.z))
            rot_g = blender_quat_to_godot((w_rot.w, w_rot.x, w_rot.y, w_rot.z))
            scale_g = blender_scale_to_godot((w_scl.x, w_scl.y, w_scl.z))
            visible = not bool(obj.hide_viewport)
            is_cutter = bool(obj.get("sb_is_cutter", False)) or obj.display_type == "WIRE"
            is_splat = bool(obj.get("sb_is_splat_proxy", False))

            if obj.type in ("MESH", "CURVE", "CURVES", "SURFACE", "FONT", "META", "LATTICE", "POINTCLOUD", "VOLUME", "GREASEPENCIL", "EMPTY", "LIGHT_PROBE", "SPEAKER"):
                mat_meta = self._get_material_meta(obj)
                shape_keys_out: list[dict[str, Any]] = []
                if obj.type == "MESH" and getattr(obj.data, "shape_keys", None) is not None:
                    for kb in obj.data.shape_keys.key_blocks:
                        shape_keys_out.append({"name": kb.name, "value": float(kb.value)})

                curve_points_out: list[list[float]] = []
                if obj.type == "CURVE" and obj.data and len(obj.data.splines) > 0:
                    sp = obj.data.splines[0]
                    mw = obj.matrix_world
                    pts_iter = sp.bezier_points if sp.type == "BEZIER" else sp.points
                    for cp in pts_iter:
                        wp = mw @ Vector((cp.co[0], cp.co[1], cp.co[2]))
                        curve_points_out.append(blender_vec_to_godot((wp.x, wp.y, wp.z)))

                bound_arm_name = ""
                for m_arm in obj.modifiers:
                    if m_arm.type == "ARMATURE" and getattr(m_arm, "object", None) is not None and m_arm.object.type == "ARMATURE":
                        bound_arm_name = m_arm.object.name
                        break
                if not bound_arm_name and obj.parent is not None and obj.parent.type == "ARMATURE":
                    bound_arm_name = obj.parent.name

                objects_meta.append({
                    "object_id": obj.name,
                    "name": obj.name,
                    "obj_type": obj.type,
                    "visible": visible,
                    "locked": bool(obj.hide_select),
                    "parent": obj.parent.name if obj.parent else "",
                    "parent_bone": obj.parent_bone if (obj.parent and obj.parent_type == "BONE") else "",
                    "bound_armature": bound_arm_name,
                    "is_cutter": is_cutter,
                    "is_splat_proxy": is_splat,
                    "in_edit_mode": obj.name in self._edit_mode_objects,
                    "revision": self.revision,
                    "pos": loc_g,
                    "rot": rot_g,
                    "scale": scale_g,
                    "color": mat_meta["color"],
                    "material": mat_meta,
                    "material_slots": [
                        {
                            "index": i,
                            "name": (slot.material.name if slot.material else f"Empty Slot {i + 1}"),
                            "color": self._get_material_meta_from_mat(slot.material)["color"] if slot.material else [0.8, 0.8, 0.8, 1.0],
                        }
                        for i, slot in enumerate(getattr(obj, "material_slots", []))
                    ],
                    "active_material_index": int(getattr(obj, "active_material_index", 0)),
                    "modifiers_rna": self.introspect_modifiers_rna(obj),
                    "shader_effects_rna": self.introspect_shader_fx_rna(obj) if obj.type == "GREASEPENCIL" else [],
                    "shape_keys": shape_keys_out,
                    "active_shape_key": (obj.active_shape_key.name if getattr(obj, "active_shape_key", None) else ""),
                    "vertex_groups": [vg.name for vg in obj.vertex_groups] if hasattr(obj, "vertex_groups") else [],
                    "active_vertex_group": (obj.vertex_groups.active.name if (hasattr(obj, "vertex_groups") and obj.vertex_groups.active) else ""),
                    "constraints": self.deform_ops.serialize_constraints(obj),
                    "physics": self.physics_ops.serialize_physics_meta(obj) if obj.type == "MESH" else {},
                    "curve_points": curve_points_out,
                    "vertex_count": len(obj.data.vertices) if obj.type == "MESH" else len(curve_points_out),
                    "face_count": len(obj.data.polygons) if obj.type == "MESH" else 0,
                })
            elif obj.type == "CAMERA":
                cameras_meta.append({
                    "name": obj.name,
                    "active": scene.camera == obj,
                    "pos": loc_g,
                    "rot": rot_g,
                    "lens": float(obj.data.lens),
                })
            elif obj.type == "LIGHT":
                lc = obj.data.color
                l_info: dict[str, Any] = {
                    "name": obj.name,
                    "light_type": str(obj.data.type),
                    "pos": loc_g,
                    "rot": rot_g,
                    "energy": float(obj.data.energy),
                    "color": [float(lc[0]), float(lc[1]), float(lc[2])],
                }
                if obj.data.type == "AREA":
                    l_info["size"] = float(getattr(obj.data, "size", 1.2))
                    l_info["size_y"] = float(getattr(obj.data, "size_y", l_info["size"]))
                    l_info["shape"] = str(getattr(obj.data, "shape", "RECTANGLE"))
                elif obj.data.type == "SPOT":
                    l_info["spot_size"] = float(getattr(obj.data, "spot_size", 0.785))
                lights_meta.append(l_info)

        ren_meta = dict(self._pending_renamed) if self._pending_renamed else None
        self._pending_renamed = None

        return {
            "type": "scene_state",
            "revision": self.revision,
            "objects": objects_meta,
            "outliner": outliner_meta,
            "collections": self.scene_tree.build_collections_snapshot(),
            "cameras": cameras_meta,
            "lights": lights_meta,
            "armatures": armatures_meta,
            "gp_strokes": self.sculpt_draw.build_gp3_snapshot(),
            "edit_mode_objects": sorted(self._edit_mode_objects),
            "timeline": {
                "frame_current": int(scene.frame_current),
                "frame_start": int(scene.frame_start),
                "frame_end": int(scene.frame_end),
                "fps": int(scene.render.fps),
                "is_playing": self.anim_ops.is_playing,
                "auto_key": self.anim_ops.auto_key,
            },
            "last_op": (
                {
                    "op": self._last_op_record["op"],
                    "object_id": self._last_op_record["object_id"],
                    "params": self._last_op_record["params"],
                }
                if self._last_op_record is not None
                else None
            ),
            "world": self.render_ops.build_world_state(),
            "compositor": self.render_ops.build_compositor_state(),
            "blender_context": self._build_blender_context_state(),
            "host_is_background": bool(getattr(bpy.app, "background", True)) if HAS_BPY else True,
            "removed": removed or [],
            "renamed": ren_meta,
        }

    def _build_blender_context_state(self) -> dict[str, Any]:
        """Broadcast active Blender mode, selection type, edit component mode, and derived UI context."""
        scene = self._scene()
        active_obj = None
        try:
            vl = bpy.context.view_layer
            active_obj = vl.objects.active if vl is not None else None
        except Exception:
            active_obj = None
        # Do NOT auto-fallback to scene.objects[0] when active_obj is None, so Clear Selection (Alt+A) stays cleared!

        raw_mode = "OBJECT"
        try:
            if active_obj is not None and hasattr(active_obj, "mode"):
                raw_mode = str(active_obj.mode).upper()
            elif hasattr(bpy.context, "mode"):
                raw_mode = str(bpy.context.mode).upper()
        except Exception:
            raw_mode = "OBJECT"

        if active_obj is not None and active_obj.name in self._edit_mode_objects and raw_mode in ("OBJECT", "POSE"):
            raw_mode = "EDIT"
        elif self._explicit_mode_override and raw_mode == "OBJECT":
            if active_obj is not None and self._is_mode_compatible_with_obj(self._explicit_mode_override, active_obj):
                raw_mode = self._explicit_mode_override
            else:
                self._explicit_mode_override = ""

        edit_comp = self._edit_select_mode or "vertex"
        try:
            msm = scene.tool_settings.mesh_select_mode
            if msm[2]:
                edit_comp = "face"
            elif msm[1]:
                edit_comp = "edge"
            elif self._edit_select_mode in ("vertex", "edge", "face"):
                edit_comp = self._edit_select_mode
            else:
                edit_comp = "vertex"
        except Exception:
            edit_comp = self._edit_select_mode or "vertex"

        sel_type = str(active_obj.type).upper() if active_obj is not None else "NONE"
        has_anim = False
        has_nodes = False
        if active_obj is not None:
            ad = getattr(active_obj, "animation_data", None)
            has_anim = bool(ad is not None and ad.action is not None)
            has_nodes = any(m.type == "NODES" for m in getattr(active_obj, "modifiers", []))
            if not has_nodes and active_obj.type == "MESH" and active_obj.data and active_obj.data.materials:
                mat0 = active_obj.data.materials[0]
                if mat0 is not None and getattr(mat0, "use_nodes", False) and mat0.node_tree is not None:
                    has_nodes = len(mat0.node_tree.nodes) > 2

        if raw_mode.startswith("EDIT"):
            ui_mode = "edit"
        elif "WEIGHT" in raw_mode:
            ui_mode = "weight_paint"
        elif raw_mode == "POSE":
            ui_mode = "pose" if sel_type == "ARMATURE" else "animation"
        elif raw_mode in ("SCULPT", "SCULPT_CURVES", "SCULPT_GREASE_PENCIL"):
            ui_mode = "sculpt"
        elif raw_mode in ("PAINT_TEXTURE", "TEXTURE_PAINT"):
            ui_mode = "texture_paint"
        elif raw_mode in ("PAINT_VERTEX", "VERTEX_PAINT", "VERTEX_GREASE_PENCIL"):
            ui_mode = "vertex_paint"
        elif raw_mode in ("PAINT_GREASE_PENCIL", "PAINT_GPENCIL", "GP3_DRAW"):
            ui_mode = "gp3_draw"
        else:
            ui_mode = "object"

        bound_arm = ""
        if active_obj is not None:
            if active_obj.type == "ARMATURE":
                bound_arm = active_obj.name
            else:
                for m_arm in getattr(active_obj, "modifiers", []):
                    if m_arm.type == "ARMATURE" and getattr(m_arm, "object", None) is not None and m_arm.object.type == "ARMATURE":
                        bound_arm = m_arm.object.name
                        break
                if not bound_arm and active_obj.parent is not None and active_obj.parent.type == "ARMATURE":
                    bound_arm = active_obj.parent.name

        return {
            "active_object": active_obj.name if active_obj is not None else "",
            "active_mode": raw_mode,
            "selection_type": sel_type,
            "edit_select_mode": edit_comp,
            "has_animation": has_anim,
            "has_nodes": has_nodes,
            "bound_armature": bound_arm,
            "ui_context_mode": ui_mode,
        }

    # ------------------------------------------------------------------
    # Command Dispatcher
    # ------------------------------------------------------------------

    # Sub-handler `op_*` methods that are internal helpers or registered under an explicit alias below.
    _SKIP_AUTO_SUB_OPS: frozenset[str] = frozenset({
        "move_modifier_ext",
        "paint_undo_redo",
        "select_all_bones",
        "select_bones_in_sphere",
        "toggle_lock",
        "viewport_action",
    })

    def get_handlers(self) -> dict[str, Any]:
        """Build and cache the command dispatch map once via auto-discovery + explicit aliases."""
        if self._op_handlers is not None:
            return self._op_handlers

        handlers: dict[str, Any] = {}
        # 1. Core engine `_op_<name>` methods
        for attr_name in dir(self):
            if attr_name.startswith("_op_"):
                fn = getattr(self, attr_name, None)
                if callable(fn):
                    handlers[attr_name[4:]] = fn

        # 2. Sub-handler `op_<name>(object_id, params)` methods
        sub_handlers = (
            self.file_ops, self.scene_tree, self.sculpt_draw, self.node_ops,
            self.anim_ops, self.vse_clip, self.rig_ops, self.uv_paint,
            self.deform_ops, self.physics_ops, self.render_ops,
            self.modifier_stack_ops, self.node_registry_ext, self.object_types_ops,
            self.mesh_extra_ops, self.gp3_ext_ops, self.sculpt_paint_ext_ops,
            self.anim_rig_ext_ops, self.physics_ext_ops, self.render_ext_ops,
            self.vse_clip_ext_ops, self.viewport_image_ops, self.files_assets_ops,
            self.outliner_prefs_f3_ops, self.panel_introspector,
            self.viewport_inspector_ops,
        )
        for sub in sub_handlers:
            for attr_name in dir(sub):
                if attr_name.startswith("op_"):
                    op_key = attr_name[3:]
                    if op_key in self._SKIP_AUTO_SUB_OPS:
                        continue
                    fn = getattr(sub, attr_name, None)
                    if callable(fn):
                        handlers[op_key] = fn

        # 3. Explicit aliases & 1-arg `(params,)` / flag-adapted wrappers
        handlers.update({
            "delete": self._op_delete_elements,
            "new_scene": lambda _oid, p: self.file_ops.op_new_scene(p),
            "open_blend": lambda _oid, p: self.file_ops.op_open_blend(p),
            "save_blend": lambda _oid, p: self.file_ops.op_save_blend(p, save_as=False),
            "save_as": lambda _oid, p: self.file_ops.op_save_blend(p, save_as=True),
            "prepare_gui_handoff": lambda _oid, p: self.file_ops.op_prepare_gui_handoff(p),
            "import_asset": lambda _oid, p: self.file_ops.op_import_asset(p),
            "export_asset": lambda _oid, p: self.file_ops.op_export_asset(p),
            "export_glb": lambda _oid, p: self.file_ops.op_export_asset({**p, "format": "glb"}),
            "list_files": lambda _oid, p: self.file_ops.op_list_files(p),
            "load_reference_image": lambda _oid, p: self.file_ops.op_load_reference_image(p),
            "move_modifier": self.modifier_stack_ops.op_move_modifier_ext,
            "set_lock": self.scene_tree.op_toggle_lock,
            "create_collection": lambda _oid, p: self.scene_tree.op_create_collection(p),
            "add_curve_stroke": lambda _oid, p: self.sculpt_draw.op_add_ribbon_stroke(p),
            "add_ribbon_stroke": lambda _oid, p: self.sculpt_draw.op_add_ribbon_stroke(p),
            "paint_undo": lambda oid, _p: self.uv_paint.op_paint_undo_redo(oid, is_redo=False),
            "paint_redo": lambda oid, _p: self.uv_paint.op_paint_undo_redo(oid, is_redo=True),
            "add_shape_key": self.deform_ops.op_shapekey_add,
            "set_shape_key": self.deform_ops.op_shapekey_set_value,
            "viewport_action_op": self.viewport_image_ops.op_viewport_action,
        })

        self._op_handlers = handlers
        self._last_handlers_keys = sorted(handlers.keys())
        return handlers

    _READ_OPS: frozenset[str] = frozenset({
        "camera_preview", "copy_pose", "f3_search", "get_constraint_catalog", "get_editor_inspector",
        "get_fcurves", "get_full_node_catalog", "get_last_op_schema", "get_modifier_catalog",
        "get_motion_path", "get_node_catalog", "get_onion_skin", "get_properties_context",
        "get_shader_fx_catalog", "get_spreadsheet_data", "get_timeline", "get_viewport_popover",
        "get_viewport_sidebar", "list_files", "mesh_select_ext", "pack_node_tree",
        "select_all", "select_bone", "select_edge_loop", "select_elements", "select_lasso",
        "select_linked", "select_objects", "set_blender_mode", "set_edit_mode", "set_frame",
        "solo_object", "sync_all", "uv_get_layout",
    })
    _EXTERNAL_OPS: frozenset[str] = frozenset({
        "adjust_last_op", "cycles_bake", "dispatch_f3_op", "export_asset", "export_glb",
        "new_scene", "open_blend", "paint_dabs", "paint_flood_fill", "paint_redo",
        "paint_undo", "physics_bake_cancel", "physics_bake_start", "prepare_gui_handoff",
        "redo", "render_cancel", "render_queue_start", "render_still", "repeat_last",
        "save_as", "save_blend", "undo", "viewport_action_op",
    })
    _STREAMING_DRAG_OPS: frozenset[str] = frozenset({
        "gp3_edit_points", "gp3_layer_op", "gp3_sculpt_stroke", "move_bone_joint",
        "move_curve_point", "move_elements", "pose_bone", "rotate_elements", "scale_elements",
        "sculpt_face_set_op", "sculpt_mask_clear", "sculpt_stroke", "set_camera_props",
        "set_fcurve_handle", "set_light_props", "set_pose_bone_transform", "set_rna_prop",
        "shapekey_keyframe", "shapekey_set_value", "transform", "transform_multi", "uv_pin",
        "uv_stitch", "uv_transform_islands", "weight_paint_stroke", "weight_set_active_group",
    })

    _NON_REPEATABLE_OPS: frozenset[str] = frozenset({
        "repeat_last", "adjust_last_op", "undo", "redo", "dispatch_f3_op",
        "new_scene", "open_blend", "save_blend", "save_as", "prepare_gui_handoff",
        "export_asset", "export_glb", "import_asset", "import_export_ext",
        "blend_data_ops", "library_link_append", "render_queue_start", "render_cancel",
        "render_still", "cycles_bake", "physics_bake_start", "physics_bake_cancel",
        "preferences_and_addons",
    })

    @classmethod
    def get_op_category(cls, op_name: str) -> str:
        """Classify an operation as 'read', 'external', or 'mutate' for central undo recording."""
        key = str(op_name or "").strip().lower()
        if key in cls._READ_OPS:
            return "read"
        if key in cls._EXTERNAL_OPS:
            return "external"
        return "mutate"

    def execute_command(self, op: str, object_id: str, params: dict[str, Any]) -> OpResult:
        op_lower = op.strip().lower()
        handlers = self.get_handlers()
        handler = handlers.get(op_lower)
        if handler is None:
            return OpResult(False, op, object_id, f"Unknown modeling operation: '{op}'", self.revision, [], [])

        op_cat = self.get_op_category(op_lower)

        # Anything already unused before this operation belongs to the user, not to us.
        if op_cat != "read" and not self._in_adjust_last_op:
            self._preexisting_orphans = self._zero_user_uids()

        adjustable_ops = {
            "extrude", "inset", "bevel", "subdivide", "loop_cut", "smooth",
            "relax_edge_loops", "curve_edge_loops", "space_edge_loops", "flatten_elements",
            "add_primitive", "voxel_remesh",
        }
        pre_mesh_geo = None
        prev_undo_snap = self._undo_stack[-1] if self._undo_stack else None
        if op_lower in adjustable_ops and not self._in_adjust_last_op and op_lower != "add_primitive":
            tgt_obj = self._find_object(object_id)
            if tgt_obj is not None and tgt_obj.type == "MESH" and len(tgt_obj.data.polygons) <= 30000:
                me = tgt_obj.data
                st_map = self._selection_store.get(tgt_obj.name, {})
                blob = self._capture_mesh_blob(me)
                if blob is not None:
                    pre_mesh_geo = {
                        "blob": blob,
                        "selection": {k: set(v) for k, v in st_map.items()},
                        "edit_select_mode": self._edit_select_mode,
                    }
                else:
                    uv_snap: list[tuple[str, list[tuple[float, float]]]] = []
                    for uvl in getattr(me, "uv_layers", []):
                        uv_snap.append((
                            uvl.name,
                            [(float(uvl.uv[li].vector.x), float(uvl.uv[li].vector.y)) for li in range(len(me.loops))],
                        ))
                    pre_mesh_geo = {
                        "verts": [(float(v.co.x), float(v.co.y), float(v.co.z)) for v in me.vertices],
                        "edges": [(int(e.vertices[0]), int(e.vertices[1])) for e in me.edges],
                        "faces": [tuple(int(vi) for vi in p.vertices) for p in me.polygons],
                        "smooth_flags": [bool(p.use_smooth) for p in me.polygons],
                        "mat_indices": [int(p.material_index) for p in me.polygons],
                        "seam_edges": [bool(e.use_seam) for e in me.edges],
                        "hidden_verts": [bool(v.hide) for v in me.vertices],
                        "hidden_edges": [bool(e.hide) for e in me.edges],
                        "hidden_faces": [bool(p.hide) for p in me.polygons],
                        "uv_layers": uv_snap,
                        "selection": {k: set(v) for k, v in st_map.items()},
                        "edit_select_mode": self._edit_select_mode,
                    }

        # Guard against Blender GUI native EDIT mode colliding with BMesh bm.to_mesh(obj.data)
        _gui_edit_obj_name = ""
        try:
            vl_chk = self._view_layer()
            act_chk = vl_chk.objects.active if vl_chk is not None else None
            if (
                act_chk is not None
                and act_chk.type == "MESH"
                and getattr(act_chk, "mode", "OBJECT") == "EDIT"
                and op_lower != "set_blender_mode"
            ):
                _gui_edit_obj_name = str(act_chk.name)
                with self._ctx_override(active_obj=act_chk, selected_objs=[act_chk]):
                    bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            _gui_edit_obj_name = ""

        owns_central_snap = False
        if (
            op_cat == "mutate"
            and not self._in_adjust_last_op
            and op_lower not in self._STREAMING_DRAG_OPS
            and self._pending_central_snap is None
            and HAS_BPY
        ):
            self._pending_central_snap = self._capture_snapshot()
            self._handler_pushed_undo = False
            owns_central_snap = True

        try:
            raw_res = handler(object_id, params)
            if isinstance(raw_res, OpResult):
                res = raw_res
                if not res.op:
                    res.op = op_lower
                if not res.object_id and object_id:
                    res.object_id = object_id
                if isinstance(res.dirty_objects, bool):
                    res.dirty_objects = [res.object_id] if (res.dirty_objects and res.object_id) else []
            else:
                ok_v = bool(getattr(raw_res, "ok", False))
                msg_v = str(getattr(raw_res, "message", getattr(raw_res, "msg", "")))
                oid_v = str(getattr(raw_res, "object_id", getattr(raw_res, "oid", object_id)))
                d_v = getattr(raw_res, "dirty_objects", getattr(raw_res, "dirty", []))
                if isinstance(d_v, bool):
                    d_v = [oid_v] if (d_v and oid_v) else []
                elif not isinstance(d_v, list):
                    d_v = []
                ev_v = getattr(raw_res, "extra_events", [])
                res = OpResult(ok_v, op_lower, oid_v, msg_v, self.revision, list(d_v), [], extra_events=list(ev_v or []))
            self._op_history.append({"op": op_lower, "object_id": res.object_id, "ok": res.ok, "message": res.message})
            if len(self._op_history) > 200:
                self._op_history = self._op_history[-200:]
        except Exception as exc:
            logger.error("Operation '%s' on '%s' raised unhandled exception: %s", op, object_id, exc)
            rollback_snap: _SceneSnapshot | None = None
            if owns_central_snap and self._pending_central_snap is not None:
                rollback_snap = self._pending_central_snap
                self._pending_central_snap = None
            elif self._handler_pushed_undo and self._undo_stack and self._undo_stack[-1] is not prev_undo_snap:
                rollback_snap = self._undo_stack.pop()
            self._handler_pushed_undo = False
            if rollback_snap is not None:
                try:
                    self._restore_snapshot(rollback_snap)
                except Exception as rb_exc:
                    logger.error("Rollback after failed op '%s' raised: %s", op, rb_exc)
                finally:
                    self._free_snapshot(rollback_snap)
            return OpResult(False, op, object_id, f"Operation '{op}' failed: {exc}", self.revision, [], [])
        finally:
            if (
                _gui_edit_obj_name
                and not bpy.app.background
                and _gui_edit_obj_name in self._edit_mode_objects
            ):
                _restore_edit_obj = self._scene().objects.get(_gui_edit_obj_name)
                if _restore_edit_obj is not None and _restore_edit_obj.type == "MESH":
                    try:
                        vl_fin = self._view_layer()
                        vl_fin.objects.active = _restore_edit_obj
                        _restore_edit_obj.select_set(True)
                        with self._ctx_override(active_obj=_restore_edit_obj, selected_objs=[_restore_edit_obj]):
                            bpy.ops.object.mode_set(mode="EDIT")
                    except Exception:
                        pass

        if owns_central_snap:
            pending_sn = self._pending_central_snap
            self._pending_central_snap = None
            if pending_sn is not None:
                if res.ok and not self._handler_pushed_undo:
                    self._commit_undo_snapshot(pending_sn)
                else:
                    self._free_snapshot(pending_sn)
            self._handler_pushed_undo = False

        post_undo_snap = (
            self._undo_stack[-1]
            if (op_lower == "add_primitive" and res.ok and self._undo_stack and self._undo_stack[-1] is not prev_undo_snap)
            else None
        )
        if (
            res.ok
            and (post_undo_snap is not None or pre_mesh_geo is not None)
            and not self._in_adjust_last_op
            and op_lower not in self._NON_REPEATABLE_OPS
            and not op_lower.startswith("portal_")
        ):
            old_rec = self._last_op_record
            clean_params = {k: v for k, v in params.items() if not str(k).startswith("_sender_")}
            self._last_op_record = {
                "op": op_lower,
                "object_id": res.object_id or object_id,
                "params": clean_params,
                "sender_id": str(params.get("_sender_id") or ""),
                "pre_snapshot": post_undo_snap,
                "pre_mesh_geo": pre_mesh_geo,
            }
            if isinstance(old_rec, dict) and isinstance(old_rec.get("pre_snapshot"), _SceneSnapshot):
                self._free_snapshot(old_rec["pre_snapshot"])

        # Propagate dirty_objects across linked instances sharing the same mesh/curve data-block
        if res.ok and res.dirty_objects and op_lower not in ("add_primitive", "duplicate", "clone_pull", "linked_duplicate", "separate_selection"):
            dirty_data_ids: set[int] = set()
            for dn in res.dirty_objects:
                d_obj = self._find_object(dn, allow_curve=True)
                if d_obj is not None and d_obj.type in ("MESH", "CURVE") and getattr(d_obj, "data", None) is not None:
                    dirty_data_ids.add(id(d_obj.data))
            if dirty_data_ids:
                for scene_obj in self._scene().objects:
                    if (
                        scene_obj.type in ("MESH", "CURVE")
                        and getattr(scene_obj, "data", None) is not None
                        and id(scene_obj.data) in dirty_data_ids
                        and scene_obj.name not in res.dirty_objects
                    ):
                        res.dirty_objects.append(scene_obj.name)

        # Auto-stream SBTP Edit-Mode topology for any dirty object currently in Edit Mode!
        if res.ok and res.dirty_objects:
            for dn in res.dirty_objects:
                if dn in self._edit_mode_objects and dn not in res.topology_objects:
                    res.topology_objects.append(dn)

        return res

    # ------------------------------------------------------------------
    # Sub-Object Spatial Target Resolver & Proportional Falloff
    # ------------------------------------------------------------------

    def _is_object_in_edit_mode(self, obj: Any, params: dict[str, Any] | None = None) -> bool:
        if obj is None or obj.type not in ("MESH", "ARMATURE", "CURVE"):
            return False
        if obj.type == "ARMATURE":
            return (
                obj.name in self._edit_mode_objects
                or str(getattr(obj, "mode", "OBJECT")).upper() == "EDIT"
                or str(getattr(bpy.context, "mode", "OBJECT")).upper() == "EDIT_ARMATURE"
            )
        if obj.type == "CURVE":
            return (
                obj.name in self._edit_mode_objects
                or str(getattr(obj, "mode", "OBJECT")).upper() == "EDIT"
            )
        sel_mode = str((params or {}).get("selection_mode", "object")).lower().strip()
        return (
            obj.name in self._edit_mode_objects
            or str(getattr(obj, "mode", "OBJECT")).upper().startswith("EDIT")
            or str(getattr(bpy.context, "mode", "OBJECT")).upper() == "EDIT_MESH"
            or sel_mode in ("vertex", "edge", "face")
        )

    def _resolve_edit_selection_mode(self, params: dict[str, Any] | None = None) -> str:
        sel_mode = str((params or {}).get("selection_mode", "")).lower().strip()
        if sel_mode in ("vertex", "edge", "face"):
            return sel_mode
        ctx = self._build_blender_context_state()
        return str(ctx.get("edit_select_mode", "face"))

    def _clear_selection_store(self, obj_name: str) -> None:
        if obj_name in self._selection_store:
            self._selection_store[obj_name]["verts"].clear()
            self._selection_store[obj_name]["edges"].clear()
            self._selection_store[obj_name]["faces"].clear()

    def _resolve_bmesh_targets(
        self, obj: Any, bm: Any, selection_mode: str, params: dict[str, Any]
    ) -> tuple[list[Any], list[Any], list[Any]]:
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        mode = selection_mode.lower().strip()
        sel_verts: list[Any] = []
        sel_edges: list[Any] = []
        sel_faces: list[Any] = []

        raw_pts = params.get("selected_points")
        pts_b: list[Any] = []
        if isinstance(raw_pts, list):
            for p in raw_pts:
                if isinstance(p, list) and len(p) == 3:
                    pts_b.append(Vector(godot_vec_to_blender(p)))

        if mode == "vertex":
            seen: set[int] = set()
            explicit_v = params.get("selected_vert_indices") or params.get("indices")
            if isinstance(explicit_v, list) and explicit_v:
                for vi in explicit_v:
                    idx = int(vi)
                    if 0 <= idx < len(bm.verts) and idx not in seen:
                        seen.add(idx)
                        sel_verts.append(bm.verts[idx])
            for p in pts_b:
                if not bm.verts:
                    break
                nearest = min(bm.verts, key=lambda v: (v.co - p).length_squared)
                if nearest.index not in seen:
                    seen.add(nearest.index)
                    sel_verts.append(nearest)
            if not sel_verts and obj.name in self._selection_store:
                for idx in sorted(self._selection_store[obj.name].get("verts", set())):
                    if 0 <= idx < len(bm.verts) and idx not in seen:
                        seen.add(idx)
                        sel_verts.append(bm.verts[idx])
            if not sel_verts and params.get("hit_point") and bm.verts:
                hp = obj.matrix_world.inverted_safe() @ Vector(godot_vec_to_blender(params["hit_point"]))
                nearest = min(bm.verts, key=lambda v: (v.co - hp).length_squared)
                seen.add(nearest.index)
                sel_verts.append(nearest)
            # Also resolve any edges/faces completely spanned by the selected vertices
            # (e.g., selecting all 4 corners of a quad enables Face Extrude, Inset, Subdivide!).
            conn_edges = [e for e in bm.edges if e.verts[0].index in seen and e.verts[1].index in seen]
            conn_faces = [f for f in bm.faces if all(v.index in seen for v in f.verts)]
            return sel_verts, conn_edges, conn_faces

        if mode == "edge":
            seen_e: set[int] = set()
            explicit_e = params.get("selected_edge_indices") or params.get("indices")
            if isinstance(explicit_e, list) and explicit_e:
                for ei in explicit_e:
                    idx = int(ei)
                    if 0 <= idx < len(bm.edges) and idx not in seen_e:
                        seen_e.add(idx)
                        sel_edges.append(bm.edges[idx])
            raw_edges = params.get("selected_edges")
            if not sel_edges and isinstance(raw_edges, list) and raw_edges and bm.edges:
                for pair in raw_edges:
                    if isinstance(pair, list) and len(pair) == 2:
                        a = Vector(godot_vec_to_blender(pair[0]))
                        b = Vector(godot_vec_to_blender(pair[1]))
                        best_e = min(
                            bm.edges,
                            key=lambda e: min(
                                (e.verts[0].co - a).length_squared + (e.verts[1].co - b).length_squared,
                                (e.verts[0].co - b).length_squared + (e.verts[1].co - a).length_squared,
                            ),
                        )
                        if best_e.index not in seen_e:
                            seen_e.add(best_e.index)
                            sel_edges.append(best_e)
            elif not sel_edges and pts_b and bm.edges:
                for p in pts_b:
                    best_e = min(bm.edges, key=lambda e: (((e.verts[0].co + e.verts[1].co) * 0.5) - p).length_squared)
                    if best_e.index not in seen_e:
                        seen_e.add(best_e.index)
                        sel_edges.append(best_e)
            elif not sel_edges and obj.name in self._selection_store:
                for idx in sorted(self._selection_store[obj.name].get("edges", set())):
                    if 0 <= idx < len(bm.edges) and idx not in seen_e:
                        seen_e.add(idx)
                        sel_edges.append(bm.edges[idx])
            elif not sel_edges and params.get("hit_point") and bm.edges:
                hp = obj.matrix_world.inverted_safe() @ Vector(godot_vec_to_blender(params["hit_point"]))
                sel_edges.append(min(bm.edges, key=lambda e: (((e.verts[0].co + e.verts[1].co) * 0.5) - hp).length_squared))
            v_set: dict[int, Any] = {}
            for e in sel_edges:
                for v in e.verts:
                    v_set[v.index] = v
            return list(v_set.values()), sel_edges, []

        if mode == "face":
            seen_f: set[int] = set()
            explicit_f = params.get("selected_face_indices") or params.get("indices")
            if isinstance(explicit_f, list) and explicit_f:
                for fi in explicit_f:
                    idx = int(fi)
                    if 0 <= idx < len(bm.faces) and idx not in seen_f:
                        seen_f.add(idx)
                        sel_faces.append(bm.faces[idx])
            raw_faces = params.get("selected_faces")
            if not sel_faces and isinstance(raw_faces, list) and raw_faces and bm.faces:
                for f_item in raw_faces:
                    if not isinstance(f_item, dict):
                        continue
                    c_g = f_item.get("center")
                    n_g = f_item.get("normal")
                    if not (isinstance(c_g, list) and len(c_g) == 3):
                        continue
                    c_b = Vector(godot_vec_to_blender(c_g))
                    n_b = Vector(godot_vec_to_blender(n_g)).normalized() if isinstance(n_g, list) and len(n_g) == 3 else None

                    def _fscore(f: Any) -> float:
                        s = (f.calc_center_median() - c_b).length
                        if n_b is not None:
                            s += max(0.0, 1.0 - f.normal.dot(n_b)) * 0.5
                        return s

                    best_f = min(bm.faces, key=_fscore)
                    if best_f.index not in seen_f:
                        seen_f.add(best_f.index)
                        sel_faces.append(best_f)
            if not sel_faces and obj.name in self._selection_store:
                for idx in sorted(self._selection_store[obj.name].get("faces", set())):
                    if 0 <= idx < len(bm.faces) and idx not in seen_f:
                        seen_f.add(idx)
                        sel_faces.append(bm.faces[idx])
            if not sel_faces:
                sel_faces = self._select_target_faces(obj, bm, params)
            v_set = {}
            e_set: dict[int, Any] = {}
            for f in sel_faces:
                for v in f.verts:
                    v_set[v.index] = v
                for e in f.edges:
                    e_set[e.index] = e
            return list(v_set.values()), list(e_set.values()), sel_faces

        return list(bm.verts), list(bm.edges), list(bm.faces)

    @staticmethod
    def _compute_proportional_weights(
        bm: Any,
        selected_verts: list[Any],
        proportional: bool,
        radius_local: float,
        falloff: str = "SMOOTH",
    ) -> dict[Any, float]:
        weights: dict[Any, float] = {v: 1.0 for v in selected_verts}
        if not proportional or radius_local <= 1e-4 or not selected_verts:
            return weights

        sel_cos = [v.co.copy() for v in selected_verts]
        r2 = radius_local * radius_local
        fmode = falloff.upper()
        for v in bm.verts:
            if v in weights:
                continue
            min_d2 = min((v.co - sc).length_squared for sc in sel_cos)
            if min_d2 >= r2:
                continue
            t = 1.0 - (math.sqrt(min_d2) / radius_local)
            if fmode == "SPHERE":
                w = math.sqrt(max(0.0, 1.0 - (1.0 - t) ** 2))
            elif fmode == "SHARP":
                w = t * t
            elif fmode == "LINEAR":
                w = t
            else:  # SMOOTH
                w = t * t * (3.0 - 2.0 * t)
            if w > 1e-4:
                weights[v] = w
        return weights

    # ------------------------------------------------------------------
    # Primitives & Object Transforms (Auto-Updates Live Boolean Targets!)
    # ------------------------------------------------------------------

    def _create_primitive_internal(
        self,
        primitive: str,
        name: str | None = None,
        pos_godot: list[float] | None = None,
        size: float = 0.6,
        color: list[float] | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> Any:
        prim = primitive.lower().strip()
        size = max(0.05, min(20.0, float(size)))
        ep = extra_params or {}
        bm = bmesh.new()
        try:
            if prim == "cube":
                bmesh.ops.create_cube(bm, size=size)
            elif prim in ("sphere", "uvsphere", "uv_sphere", "uv-sphere"):
                u_seg = max(8, min(64, int(ep.get("u_segments", ep.get("segments", 24)))))
                v_seg = max(6, min(48, int(ep.get("v_segments", 16))))
                rad = max(0.025, min(10.0, float(ep["radius"]))) if "radius" in ep else size * 0.5
                bmesh.ops.create_uvsphere(bm, u_segments=u_seg, v_segments=v_seg, radius=rad)
                prim = "uvsphere"
            elif prim == "icosphere":
                subd = max(1, min(4, int(ep.get("subdivisions", 2))))
                rad = max(0.025, min(10.0, float(ep["radius"]))) if "radius" in ep else size * 0.5
                bmesh.ops.create_icosphere(bm, subdivisions=subd, radius=rad)
            elif prim == "cylinder":
                segs = max(6, min(64, int(ep.get("segments", 24))))
                rad = max(0.025, min(10.0, float(ep["radius"]))) if "radius" in ep else size * 0.4
                bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=rad, radius2=rad, depth=size)
            elif prim == "cone":
                segs = max(6, min(64, int(ep.get("segments", 24))))
                rad = max(0.025, min(10.0, float(ep["radius"]))) if "radius" in ep else size * 0.5
                bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs, radius1=rad, radius2=0.0, depth=size)
            elif prim == "plane":
                x_seg = max(1, min(32, int(ep.get("x_segments", ep.get("subdivisions", 8)))))
                y_seg = max(1, min(32, int(ep.get("y_segments", ep.get("subdivisions", 8)))))
                bmesh.ops.create_grid(bm, x_segments=x_seg, y_segments=y_seg, size=size * 0.5)
            elif prim == "torus":
                maj_seg = max(8, min(64, int(ep.get("major_segments", 28))))
                min_seg = max(6, min(48, int(ep.get("minor_segments", 12))))
                self._build_torus_bmesh(bm, major_radius=size * 0.45, minor_radius=size * 0.16, major_seg=maj_seg, minor_seg=min_seg)
            elif prim in ("monkey", "suzanne"):
                bmesh.ops.create_monkey(bm)
                bmesh.ops.scale(bm, vec=Vector((size * 0.5, size * 0.5, size * 0.5)), verts=bm.verts)
                prim = "monkey"
            else:
                bmesh.ops.create_cube(bm, size=size)
                prim = "cube"

            base_name = (name or prim.capitalize()).strip()[:48] or "Mesh"
            me = bpy.data.meshes.new(name=base_name)
            bm.to_mesh(me)
            if prim in ("sphere", "uvsphere", "icosphere", "torus", "monkey"):
                me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
            me.update()
        finally:
            bm.free()

        obj = bpy.data.objects.new(base_name, me)
        self._scene().collection.objects.link(obj)
        obj.rotation_mode = "QUATERNION"
        obj.location = Vector(godot_vec_to_blender(pos_godot)) if (pos_godot and len(pos_godot) == 3) else Vector((0.0, 0.0, 1.0))
        rgba = tuple(float(c) for c in color[:4]) if (color and len(color) == 4) else None
        self._ensure_material(obj, rgba)
        return obj

    @staticmethod
    def _build_torus_bmesh(bm: Any, major_radius: float, minor_radius: float, major_seg: int = 28, minor_seg: int = 14) -> None:
        rings: list[list[Any]] = []
        for i in range(major_seg):
            theta = (2.0 * math.pi * i) / major_seg
            cos_t, sin_t = math.cos(theta), math.sin(theta)
            ring: list[Any] = []
            for j in range(minor_seg):
                phi = (2.0 * math.pi * j) / minor_seg
                r = major_radius + minor_radius * math.cos(phi)
                ring.append(bm.verts.new((r * cos_t, r * sin_t, minor_radius * math.sin(phi))))
            rings.append(ring)
        bm.verts.ensure_lookup_table()
        for i in range(major_seg):
            ni = (i + 1) % major_seg
            for j in range(minor_seg):
                nj = (j + 1) % minor_seg
                bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    def _op_add_primitive(self, _object_id: str, params: dict[str, Any]) -> OpResult:
        prim = str(params.get("primitive", "cube")).lower()
        pos_g = params.get("pos", [0.0, 1.0, 0.0])
        if not _all_finite(pos_g, 3):
            return OpResult(False, "add_primitive", "", "Invalid non-finite 'pos' parameter", self.revision, [], [])
        try:
            size = float(params.get("size", 0.6))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "add_primitive", "", "Invalid 'size' parameter", self.revision, [], [])
        if not math.isfinite(size):
            return OpResult(False, "add_primitive", "", "Non-finite 'size' parameter", self.revision, [], [])
        self._push_undo()
        if prim in ("quad_sphere", "quadsphere", "quad-sphere"):
            obj = self.scene_tree.create_quad_sphere(
                str(params.get("name") or "QuadSphere"),
                pos_g,
                size,
                int(params.get("subdivisions", 3)),
                method=str(params.get("method", "EVEN_AREA")).upper(),
                segments=params.get("segments"),
            )
        elif prim in ("gaussian_splat", "splat", "splat_proxy"):
            obj = self.scene_tree.create_gaussian_splat_proxy(
                str(params.get("name") or "GaussianSplat"),
                pos_g,
                size,
                str(params.get("splat_path", "")),
            )
        else:
            obj = self._create_primitive_internal(
                prim, name=params.get("name"), pos_godot=pos_g, size=size, color=params.get("color"), extra_params=params
            )
        try:
            vl = self._view_layer()
            for o in self._scene().objects:
                o.select_set(False)
            obj.select_set(True)
            vl.objects.active = obj
            vl.update()
        except Exception:
            pass
        self.revision += 1
        return OpResult(True, "add_primitive", obj.name, f"Added {prim} '{obj.name}'", self.revision, [obj.name], [])

    @staticmethod
    def _apply_world_transform_record(obj: Any, rec: dict[str, Any], skip_relative_delta: bool = False) -> None:
        """Apply incoming world-space pos/rot/scale or deltas cleanly via obj.matrix_world (prevents parent double-transform!)."""
        from mathutils import Matrix
        w_loc, w_rot, w_scl = obj.matrix_world.decompose()
        changed = False
        if "pos" in rec and isinstance(rec["pos"], list) and len(rec["pos"]) == 3:
            w_loc = Vector(godot_vec_to_blender(rec["pos"]))
            changed = True
        elif not skip_relative_delta and "delta_pos" in rec and isinstance(rec["delta_pos"], list) and len(rec["delta_pos"]) == 3:
            w_loc = w_loc + Vector(godot_vec_to_blender(rec["delta_pos"]))
            changed = True

        if "rot" in rec and isinstance(rec["rot"], list) and len(rec["rot"]) == 4:
            w_rot = Quaternion(godot_quat_to_blender(rec["rot"])).normalized()
            changed = True
        elif not skip_relative_delta and "delta_rot" in rec and isinstance(rec["delta_rot"], list) and len(rec["delta_rot"]) == 4:
            dq = Quaternion(godot_quat_to_blender(rec["delta_rot"])).normalized()
            w_rot = (dq @ w_rot).normalized()
            changed = True

        if "scale" in rec and isinstance(rec["scale"], list) and len(rec["scale"]) == 3:
            s = godot_scale_to_blender(rec["scale"])
            w_scl = Vector((max(0.01, s[0]), max(0.01, s[1]), max(0.01, s[2])))
            changed = True
        elif not skip_relative_delta and "scale_vec" in rec and isinstance(rec["scale_vec"], list) and len(rec["scale_vec"]) == 3:
            sv = godot_scale_to_blender(rec["scale_vec"])
            w_scl = Vector((
                max(0.01, w_scl.x * max(0.05, min(20.0, sv[0]))),
                max(0.01, w_scl.y * max(0.05, min(20.0, sv[1]))),
                max(0.01, w_scl.z * max(0.05, min(20.0, sv[2]))),
            ))
            changed = True
        elif not skip_relative_delta and "scale_factor" in rec:
            sf = max(0.05, min(20.0, _finite_float(rec["scale_factor"], 1.0)))
            w_scl = Vector((max(0.01, w_scl.x * sf), max(0.01, w_scl.y * sf), max(0.01, w_scl.z * sf)))
            changed = True

        if changed:
            obj.matrix_world = Matrix.LocRotScale(w_loc, w_rot, w_scl)

    @staticmethod
    def _ancestor_depth(obj: Any) -> int:
        depth = 0
        cur = obj.parent
        seen: set[int] = set()
        while cur is not None and id(cur) not in seen and depth < 32:
            seen.add(id(cur))
            depth += 1
            cur = cur.parent
        return depth

    @staticmethod
    def _has_ancestor_in_set(obj: Any, names: set[str]) -> bool:
        cur = obj.parent
        seen: set[int] = set()
        while cur is not None and id(cur) not in seen:
            seen.add(id(cur))
            if cur.name in names:
                return True
            cur = cur.parent
        return False

    # Modifiers whose result depends only on the object's own mesh, never on where the object is.
    _TRANSFORM_INVARIANT_MODIFIERS = frozenset({
        "BEVEL", "DECIMATE", "EDGE_SPLIT", "MULTIRES", "REMESH", "SOLIDIFY", "SUBSURF",
        "TRIANGULATE", "WEIGHTED_NORMAL", "WELD", "WIREFRAME",
    })

    def _transform_changes_geometry(self, obj: Any) -> bool:
        """True if moving `obj` can change its evaluated local-space mesh, so clients need a new SBMS packet.

        A plain move/rotate/scale only changes the transform, which `scene_state` already carries.
        """
        if obj.name in self._edit_mode_objects:
            return True
        shape_keys = getattr(obj.data, "shape_keys", None)
        for owner in (obj, obj.data, shape_keys):
            anim = getattr(owner, "animation_data", None)
            if anim is not None and len(anim.drivers) > 0:
                return True
        for mod in obj.modifiers:
            if mod.type in self._TRANSFORM_INVARIANT_MODIFIERS:
                continue
            if mod.type == "MIRROR" and mod.mirror_object is None:
                continue
            if mod.type == "ARRAY" and not mod.use_object_offset and mod.fit_type != "FIT_CURVE":
                continue
            return True
        return False

    def _op_transform(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True, allow_any=True)
        if obj is None:
            return OpResult(False, "transform", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        if bool(getattr(obj, "hide_select", False)):
            return OpResult(False, "transform", obj.name, f"Object '{obj.name}' is selection-locked", self.revision, [], [])
        rec_undo = bool(params.get("record_undo", True))
        self._record_drag_undo("transform", obj.name, rec_undo)

        self._apply_world_transform_record(obj, params, skip_relative_delta=False)

        auto_keyed = False
        if self.anim_ops.auto_key and rec_undo:
            fr = int(self._scene().frame_current)
            try:
                obj.keyframe_insert(data_path="location", frame=fr)
                obj.keyframe_insert(data_path=self._rotation_keyframe_data_path(obj), frame=fr)
                obj.keyframe_insert(data_path="scale", frame=fr)
                auto_keyed = True
            except Exception:
                pass

        self._view_layer().update()
        try:
            bpy.context.evaluated_depsgraph_get().update()
        except Exception:
            pass
        self.revision += 1
        dirty = self._find_boolean_dependents(obj.name)
        if obj.type in ("MESH", "CURVE") and self._transform_changes_geometry(obj):
            dirty.insert(0, obj.name)
        topo_set: list[str] = []
        if obj.type == "ARMATURE":
            for sk in self.rig_ops._find_skinned_children(obj):
                if sk not in dirty:
                    dirty.append(sk)
                if sk not in topo_set:
                    topo_set.append(sk)
        elif obj.type == "MESH" and (
            obj.name in self._edit_mode_objects
            or any(m.type == "ARMATURE" and getattr(m, "object", None) is not None for m in getattr(obj, "modifiers", []))
        ):
            topo_set.append(obj.name)
        extra_ev = [self.anim_ops.build_timeline_state()] if auto_keyed else []
        return OpResult(True, "transform", obj.name, f"Transformed '{obj.name}'", self.revision, dirty, [], extra_events=extra_ev, topology_objects=topo_set)

    def _op_transform_multi(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Apply simultaneous multi-object world transforms parent-first so parented children never double-transform."""
        items = params.get("transforms")
        if not isinstance(items, list) or not items:
            return self._op_transform(object_id, params)

        resolved: list[tuple[Any, dict[str, Any]]] = []
        batch_names: set[str] = set()
        for rec in items:
            if not isinstance(rec, dict):
                continue
            oid = str(rec.get("object_id", "")).strip()
            if not oid:
                continue
            obj = self._find_object(oid, allow_curve=True, allow_any=True)
            if obj is not None and not bool(getattr(obj, "hide_select", False)):
                resolved.append((obj, rec))
                batch_names.add(obj.name)

        if not resolved:
            return OpResult(False, "transform_multi", object_id, "No unlocked targets in transform_multi", self.revision, [], [])

        rec_undo = bool(params.get("record_undo", True))
        self._record_drag_undo("transform_multi", ",".join(sorted(batch_names)), rec_undo)

        resolved.sort(key=lambda pair: self._ancestor_depth(pair[0]))

        dirty_set: list[str] = []
        topo_set: list[str] = []
        updated_names: list[str] = []
        vl = self._view_layer()
        auto_keyed = False

        for obj, rec in resolved:
            has_parent_in_batch = self._has_ancestor_in_set(obj, batch_names)
            if has_parent_in_batch:
                vl.update()
            self._apply_world_transform_record(obj, rec, skip_relative_delta=has_parent_in_batch)

            if self.anim_ops.auto_key and rec_undo:
                fr = int(self._scene().frame_current)
                try:
                    obj.keyframe_insert(data_path="location", frame=fr)
                    obj.keyframe_insert(data_path=self._rotation_keyframe_data_path(obj), frame=fr)
                    obj.keyframe_insert(data_path="scale", frame=fr)
                    auto_keyed = True
                except Exception:
                    pass

            updated_names.append(obj.name)
            if obj.type in ("MESH", "CURVE") and obj.name not in dirty_set and self._transform_changes_geometry(obj):
                dirty_set.append(obj.name)
            if obj.type == "MESH" and (
                has_parent_in_batch
                or obj.name in self._edit_mode_objects
                or any(m.type == "ARMATURE" and getattr(m, "object", None) is not None for m in getattr(obj, "modifiers", []))
            ):
                if obj.name not in topo_set:
                    topo_set.append(obj.name)
            for bdep in self._find_boolean_dependents(obj.name):
                if bdep not in dirty_set:
                    dirty_set.append(bdep)
            if obj.type == "ARMATURE":
                for sk in self.rig_ops._find_skinned_children(obj):
                    if sk not in dirty_set:
                        dirty_set.append(sk)
                    if sk not in topo_set:
                        topo_set.append(sk)

        vl.update()
        try:
            bpy.context.evaluated_depsgraph_get().update()
        except Exception:
            pass
        self.revision += 1
        extra_ev = [self.anim_ops.build_timeline_state()] if auto_keyed else []
        return OpResult(
            True,
            "transform_multi",
            updated_names[0],
            f"Transformed {len(updated_names)} objects ({', '.join(updated_names[:3])})",
            self.revision,
            dirty_set,
            [],
            extra_events=extra_ev,
            topology_objects=topo_set,
        )

    # ------------------------------------------------------------------
    # Sub-Object Transforms with Proportional Editing (Milestone 2)
    # ------------------------------------------------------------------

    @staticmethod
    def _mirror_edit_partners(
        bm: Any, weights: dict[Any, float], params: dict[str, Any], tol: float = 0.025
    ) -> list[tuple[Any, float, tuple[float, float, float]]]:
        """Expand Edit Mode vertex transform weights onto mirrored partner vertices for X/Y/Z symmetry."""
        sym_x = bool(params.get("symmetry_x", False))
        # Godot Y symmetry == Blender Z; Godot Z symmetry == Blender Y.
        sym_zb = bool(params.get("symmetry_y", False))
        sym_yb = bool(params.get("symmetry_z", False))
        base_set = set(weights.keys())
        out: list[tuple[Any, float, tuple[float, float, float]]] = [
            (v, w, (1.0, 1.0, 1.0)) for v, w in weights.items()
        ]
        if not (sym_x or sym_yb or sym_zb):
            return out
        xs = (1.0, -1.0) if sym_x else (1.0,)
        ybs = (1.0, -1.0) if sym_yb else (1.0,)
        zbs = (1.0, -1.0) if sym_zb else (1.0,)
        seen_mv = set(base_set)
        tol_sq = tol * tol
        for v, w in weights.items():
            for sx in xs:
                for syb in ybs:
                    for szb in zbs:
                        if sx > 0 and syb > 0 and szb > 0:
                            continue
                        target_co = Vector((v.co.x * sx, v.co.y * syb, v.co.z * szb))
                        best_mv = min(bm.verts, key=lambda cand: (cand.co - target_co).length_squared, default=None)
                        if best_mv is not None and best_mv not in seen_mv and (best_mv.co - target_co).length_squared <= tol_sq:
                            seen_mv.add(best_mv)
                            out.append((best_mv, w, (sx, syb, szb)))
        return out

    def _apply_bmesh_selection_store(
        self, obj_name: str, bm: Any, verts: Any = (), edges: Any = (), faces: Any = ()
    ) -> None:
        """Update per-object Edit Mode selection cache from live BMesh elements."""
        bm.verts.index_update()
        bm.edges.index_update()
        bm.faces.index_update()
        store = self._selection_store.setdefault(obj_name, {"verts": set(), "edges": set(), "faces": set()})
        store["verts"] = {v.index for v in verts if getattr(v, "is_valid", False)}
        store["edges"] = {e.index for e in edges if getattr(e, "is_valid", False)}
        store["faces"] = {f.index for f in faces if getattr(f, "is_valid", False)}

    def _edit_topo_list(self, obj: Any) -> list[str]:
        return [obj.name] if obj.name in self._edit_mode_objects else []

    def _op_move_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "move_elements", object_id, f"Object '{object_id}' not found", self.revision, [], [])

        delta_g = params.get("delta_pos", [0.0, 0.0, 0.0])
        if not (isinstance(delta_g, list) and len(delta_g) == 3):
            return OpResult(False, "move_elements", object_id, "Missing delta_pos", self.revision, [], [])

        mode = str(params.get("selection_mode", "vertex")).lower()
        if mode == "object":
            return self._op_transform(object_id, {"delta_pos": delta_g, "record_undo": params.get("record_undo", True)})

        self._record_drag_undo("move_elements", obj.name, bool(params.get("record_undo", True)))

        delta_b = Vector(godot_vec_to_blender(delta_g))
        delta_local_b = (obj.matrix_world.to_3x3().inverted_safe() @ delta_b) if str(params.get("space", "world")) == "world" else delta_b

        proportional = bool(params.get("proportional", False))
        avg_scale = max(0.01, (obj.scale.x + obj.scale.y + obj.scale.z) / 3.0)
        prop_radius_local = float(params.get("proportional_radius", 0.5)) / avg_scale
        prop_falloff = str(params.get("proportional_falloff", "SMOOTH"))

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bm.verts.ensure_lookup_table()
            active_sk = getattr(obj, "active_shape_key", None)
            use_sk = active_sk is not None and obj.active_shape_key_index > 0 and len(active_sk.data) == len(bm.verts)
            if use_sk:
                for v in bm.verts:
                    v.co = active_sk.data[v.index].co.copy()
            verts, _, _ = self._resolve_bmesh_targets(obj, bm, mode, params)
            if not verts:
                return OpResult(False, "move_elements", object_id, f"No {mode} elements matched", self.revision, [], [])
            weights = self._compute_proportional_weights(bm, verts, proportional, prop_radius_local, prop_falloff)
            sym_targets = self._mirror_edit_partners(bm, weights, params)
            for v, w, signs in sym_targets:
                v.co += Vector((delta_local_b.x * signs[0], delta_local_b.y * signs[1], delta_local_b.z * signs[2])) * w
            if use_sk:
                for v in bm.verts:
                    active_sk.data[v.index].co = v.co.copy()
                obj.data.update()
            else:
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                bm.to_mesh(obj.data)
                obj.data.update()
        finally:
            bm.free()

        self.revision += 1
        tag = f" (proportional {len(weights)} verts)" if proportional else ""
        return OpResult(True, "move_elements", obj.name, f"Moved {len(verts)} {mode} vert(s){tag}", self.revision, [obj.name], [], topology_objects=self._edit_topo_list(obj))

    def _op_scale_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "scale_elements", object_id, f"Object '{object_id}' not found", self.revision, [], [])

        sf = max(0.05, min(10.0, float(params.get("scale_factor", 1.1))))
        raw_sv = params.get("scale_vec", None)
        if isinstance(raw_sv, (list, tuple)) and len(raw_sv) == 3:
            # Godot (x, y, z) -> Blender (x, z, y) axis mapping for non-uniform scale vector
            sv_b = (
                max(0.05, min(10.0, float(raw_sv[0]))),
                max(0.05, min(10.0, float(raw_sv[2]))),
                max(0.05, min(10.0, float(raw_sv[1]))),
            )
        else:
            sv_b = (sf, sf, sf)

        mode = str(params.get("selection_mode", "object")).lower()
        if mode == "object":
            if isinstance(raw_sv, (list, tuple)) and len(raw_sv) == 3:
                self._record_drag_undo("scale_elements", obj.name, bool(params.get("record_undo", True)))
                obj.scale = Vector((
                    max(0.01, obj.scale.x * sv_b[0]),
                    max(0.01, obj.scale.y * sv_b[1]),
                    max(0.01, obj.scale.z * sv_b[2]),
                ))
                self.revision += 1
                return OpResult(True, "scale_elements", obj.name, f"Scaled '{obj.name}' ({sv_b[0]:.2f}, {sv_b[1]:.2f}, {sv_b[2]:.2f})", self.revision, [], [])
            return self._op_transform(object_id, {"scale_factor": sf, "record_undo": params.get("record_undo", True)})

        self._record_drag_undo("scale_elements", obj.name, bool(params.get("record_undo", True)))

        space = str(params.get("space", "local")).strip().lower()
        basis_mat: Matrix | None = None
        basis_rot = params.get("basis_rot")
        scale_basis = params.get("scale_basis")
        if isinstance(basis_rot, (list, tuple)) and len(basis_rot) == 4:
            basis_mat = Quaternion(godot_quat_to_blender(basis_rot)).normalized().to_matrix()
        elif isinstance(scale_basis, (list, tuple)) and len(scale_basis) == 3:
            try:
                col0 = Vector(godot_vec_to_blender(scale_basis[0])).normalized()
                col1 = Vector(godot_vec_to_blender(scale_basis[2])).normalized()
                col2 = Vector(godot_vec_to_blender(scale_basis[1])).normalized()
                basis_mat = Matrix((
                    (col0.x, col1.x, col2.x),
                    (col0.y, col1.y, col2.y),
                    (col0.z, col1.z, col2.z),
                ))
            except Exception:
                basis_mat = None
        if space == "world" and basis_mat is None:
            basis_mat = Matrix.Identity(3)

        proportional = bool(params.get("proportional", False))
        avg_scale = max(0.01, (obj.scale.x + obj.scale.y + obj.scale.z) / 3.0)
        prop_radius_local = float(params.get("proportional_radius", 0.5)) / avg_scale
        prop_falloff = str(params.get("proportional_falloff", "SMOOTH"))

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, _, _ = self._resolve_bmesh_targets(obj, bm, mode, params)
            if not verts:
                return OpResult(False, "scale_elements", object_id, f"No {mode} elements matched", self.revision, [], [])

            pivot = Vector((0.0, 0.0, 0.0)) if len(verts) == 1 else sum((v.co for v in verts), Vector((0.0, 0.0, 0.0))) / float(len(verts))
            weights = self._compute_proportional_weights(bm, verts, proportional, prop_radius_local, prop_falloff)
            if basis_mat is not None:
                mw3 = obj.matrix_world.to_3x3()
                inv_mw3 = mw3.inverted_safe()
                inv_basis = basis_mat.inverted_safe()
                for v, w, signs in self._mirror_edit_partners(bm, weights, params):
                    sx = 1.0 + (sv_b[0] - 1.0) * w
                    sy = 1.0 + (sv_b[1] - 1.0) * w
                    sz = 1.0 + (sv_b[2] - 1.0) * w
                    p_mir = Vector((pivot.x * signs[0], pivot.y * signs[1], pivot.z * signs[2]))
                    rel = v.co - p_mir
                    rel_b = inv_basis @ (mw3 @ rel)
                    scaled_b = Vector((rel_b.x * sx, rel_b.y * sy, rel_b.z * sz))
                    v.co = p_mir + (inv_mw3 @ (basis_mat @ scaled_b))
            else:
                for v, w, signs in self._mirror_edit_partners(bm, weights, params):
                    sx = 1.0 + (sv_b[0] - 1.0) * w
                    sy = 1.0 + (sv_b[1] - 1.0) * w
                    sz = 1.0 + (sv_b[2] - 1.0) * w
                    p_mir = Vector((pivot.x * signs[0], pivot.y * signs[1], pivot.z * signs[2]))
                    rel = v.co - p_mir
                    v.co = p_mir + Vector((rel.x * sx, rel.y * sy, rel.z * sz))
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        self.revision += 1
        return OpResult(True, "scale_elements", obj.name, f"Scaled {len(weights)} vert(s) ({sv_b[0]:.2f},{sv_b[1]:.2f},{sv_b[2]:.2f})", self.revision, [obj.name], [], topology_objects=self._edit_topo_list(obj))

    def _op_rotate_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "rotate_elements", object_id, f"Object '{object_id}' not found", self.revision, [], [])

        rot_g = params.get("delta_rot", [0.0, 0.0, 0.0, 1.0])
        mode = str(params.get("selection_mode", "object")).lower()
        if mode == "object":
            return self._op_transform(object_id, {"delta_rot": rot_g, "record_undo": params.get("record_undo", True)})

        self._record_drag_undo("rotate_elements", obj.name, bool(params.get("record_undo", True)))

        space = str(params.get("space", "world")).strip().lower()
        dq_in = Quaternion(godot_quat_to_blender(rot_g)).normalized()
        if space == "world":
            rot_w = obj.matrix_world.to_quaternion().normalized()
            dq = (rot_w.inverted() @ dq_in @ rot_w).normalized()
        else:
            dq = dq_in
        ident = Quaternion((1.0, 0.0, 0.0, 0.0))
        proportional = bool(params.get("proportional", False))
        avg_scale = max(0.01, (obj.scale.x + obj.scale.y + obj.scale.z) / 3.0)
        prop_radius_local = float(params.get("proportional_radius", 0.5)) / avg_scale
        prop_falloff = str(params.get("proportional_falloff", "SMOOTH"))

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, _, _ = self._resolve_bmesh_targets(obj, bm, mode, params)
            if not verts:
                return OpResult(False, "rotate_elements", object_id, f"No {mode} elements matched", self.revision, [], [])
            pivot = sum((v.co for v in verts), Vector((0.0, 0.0, 0.0))) / float(len(verts))
            weights = self._compute_proportional_weights(bm, verts, proportional, prop_radius_local, prop_falloff)
            for v, w, signs in self._mirror_edit_partners(bm, weights, params):
                det = signs[0] * signs[1] * signs[2]
                dq_m = Quaternion((dq.w, dq.x * det * signs[0], dq.y * det * signs[1], dq.z * det * signs[2])).normalized()
                p_mir = Vector((pivot.x * signs[0], pivot.y * signs[1], pivot.z * signs[2]))
                rm = ident.slerp(dq_m, w).to_matrix()
                v.co = p_mir + rm @ (v.co - p_mir)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        self.revision += 1
        return OpResult(True, "rotate_elements", obj.name, f"Rotated {len(weights)} vert(s)", self.revision, [obj.name], [], topology_objects=self._edit_topo_list(obj))

    # ------------------------------------------------------------------
    # Core & Pro Quad-Flow Topology Ops (Milestone 2)
    # ------------------------------------------------------------------

    def _select_target_faces(self, obj: Any, bm: Any, params: dict[str, Any]) -> list[Any]:
        bm.faces.ensure_lookup_table()
        if not bm.faces:
            return []
        hit_point_g = params.get("hit_point")
        if isinstance(hit_point_g, list) and len(hit_point_g) == 3:
            hit_world_b = Vector(godot_vec_to_blender(hit_point_g))
            inv_mat = obj.matrix_world.inverted_safe()
            hit_local_b = inv_mat @ hit_world_b
            hit_normal_g = params.get("hit_normal")
            hit_normal_local = None
            if isinstance(hit_normal_g, list) and len(hit_normal_g) == 3:
                n_world_b = Vector(godot_vec_to_blender(hit_normal_g)).normalized()
                hit_normal_local = (inv_mat.to_3x3().transposed().inverted_safe() @ n_world_b).normalized()

            best_face = min(
                bm.faces,
                key=lambda f: (f.calc_center_median() - hit_local_b).length
                + (max(0.0, 1.0 - f.normal.dot(hit_normal_local)) * 0.5 if hit_normal_local is not None else 0.0),
            )
            return [best_face]
        return [max(bm.faces, key=lambda f: (f.normal.z, f.calc_center_median().z))]

    @staticmethod
    def _walk_edge_loop(seed_edge: Any) -> list[Any]:
        """Walk quad edge loop across 4-valence vertices."""
        loop_edges: list[Any] = [seed_edge]
        visited: set[int] = {seed_edge.index}

        for start_vert in seed_edge.verts:
            cur_edge = seed_edge
            cur_vert = start_vert
            for _ in range(256):
                if len(cur_vert.link_edges) != 4:
                    break
                cur_faces = set(cur_edge.link_faces)
                next_edge = None
                for cand in cur_vert.link_edges:
                    if cand == cur_edge:
                        continue
                    if not (set(cand.link_faces) & cur_faces):
                        next_edge = cand
                        break
                if next_edge is None or next_edge.index in visited:
                    break
                visited.add(next_edge.index)
                loop_edges.append(next_edge)
                cur_vert = next_edge.other_vert(cur_vert)
                cur_edge = next_edge
        return loop_edges

    @staticmethod
    def _walk_edge_ring(seed_edge: Any) -> list[Any]:
        """Walk quad edge ring across opposite edges of adjacent quad faces (for Ctrl+R Loop Cut)."""
        ring_edges: list[Any] = [seed_edge]
        visited: set[int] = {seed_edge.index}

        for start_face in seed_edge.link_faces:
            cur_edge = seed_edge
            cur_face = start_face
            for _ in range(256):
                if len(cur_face.edges) != 4:
                    break
                # Opposite edge in a quad shares no vertices with cur_edge
                cur_vset = set(cur_edge.verts)
                opp = None
                for e in cur_face.edges:
                    if not (set(e.verts) & cur_vset):
                        opp = e
                        break
                if opp is None or opp.index in visited:
                    break
                visited.add(opp.index)
                ring_edges.append(opp)
                next_faces = [f for f in opp.link_faces if f != cur_face]
                if not next_faces:
                    break
                cur_face = next_faces[0]
                cur_edge = opp
        return ring_edges

    def _op_select_edge_loop(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "select_edge_loop", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            _, edges, _ = self._resolve_bmesh_targets(obj, bm, "edge", params)
            if not edges:
                return OpResult(False, "select_edge_loop", object_id, "Click an edge first to select its loop", self.revision, [], [])
            loop = self._walk_edge_loop(edges[0])
            store = self._selection_store.setdefault(obj.name, {"verts": set(), "edges": set(), "faces": set()})
            store["edges"] = {e.index for e in loop}
            store["verts"] = {v.index for e in loop for v in e.verts}
            out_edges = [
                [blender_vec_to_godot((e.verts[0].co.x, e.verts[0].co.y, e.verts[0].co.z)),
                 blender_vec_to_godot((e.verts[1].co.x, e.verts[1].co.y, e.verts[1].co.z))]
                for e in loop
            ]
        finally:
            bm.free()

        return OpResult(
            True,
            "select_edge_loop",
            obj.name,
            f"Selected edge loop ({len(out_edges)} edges)",
            self.revision,
            [],
            [],
            extra_events=[{"type": "edge_loop_result", "object_id": obj.name, "edges": out_edges}],
            topology_objects=[obj.name],
        )

    def _op_loop_cut(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "loop_cut", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        try:
            cuts = max(1, min(16, int(params.get("cuts", 1))))
            smoothness = float(params.get("smoothness", 0.0))
            slide = float(params.get("slide", 0.0))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "loop_cut", object_id, "Invalid loop_cut parameters", self.revision, [], [])
        if not (math.isfinite(smoothness) and math.isfinite(slide)):
            return OpResult(False, "loop_cut", object_id, "Non-finite loop_cut parameters", self.revision, [], [])
        smoothness = max(0.0, min(1.0, smoothness))
        slide = max(-1.0, min(1.0, slide))

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            _, edges, _ = self._resolve_bmesh_targets(obj, bm, "edge", params)
            seed = edges[0] if edges else (bm.edges[0] if bm.edges else None)
            if seed is None:
                return OpResult(False, "loop_cut", object_id, "No edge found for loop cut", self.revision, [], [])
            self._push_undo()
            ring = self._walk_edge_ring(seed)
            ret_lc = bmesh.ops.subdivide_edges(bm, edges=ring, cuts=cuts, smooth=smoothness, use_grid_fill=True)
            inner_e = [g for g in ret_lc.get("geom_inner", []) if isinstance(g, bmesh.types.BMEdge)]
            inner_v = [g for g in ret_lc.get("geom_inner", []) if isinstance(g, bmesh.types.BMVert)]
            if abs(slide) > 1e-5 and inner_v:
                inner_v_set = set(inner_v)
                moves: list[tuple[Any, Vector]] = []
                for v in inner_v:
                    ext = [e.other_vert(v) for e in v.link_edges if e.other_vert(v) not in inner_v_set]
                    if len(ext) >= 2:
                        ext.sort(key=lambda u: (u.co.x, u.co.y, u.co.z))
                        target_u = ext[-1] if slide > 0.0 else ext[0]
                        moves.append((v, v.co.lerp(target_u.co, abs(slide) * 0.5)))
                for v, new_co in moves:
                    v.co = new_co
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            if inner_e or inner_v:
                self._apply_bmesh_selection_store(obj.name, bm, verts=inner_v, edges=inner_e)
            else:
                self._clear_selection_store(obj.name)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        self.revision += 1
        return OpResult(True, "loop_cut", obj.name, f"Inserted {cuts} loop cut(s) across {len(ring)} ring edges", self.revision, [obj.name], [], topology_objects=self._edit_topo_list(obj))

    def _op_fill_face(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "fill_face", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        mode = str(params.get("selection_mode", "edge")).lower()
        self._push_undo()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, _ = self._resolve_bmesh_targets(obj, bm, mode if mode != "object" else "edge", params)
            geom = edges if edges else verts
            if len(geom) < 2:
                return OpResult(False, "fill_face", object_id, "Select 2+ edges or 3+ vertices to fill/bridge", self.revision, [], [])
            ret_f = bmesh.ops.contextual_create(bm, geom=geom)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            new_f = [g for g in ret_f.get("faces", []) if isinstance(g, bmesh.types.BMFace)]
            new_e = [g for g in ret_f.get("edges", []) if isinstance(g, bmesh.types.BMEdge)]
            if new_f or new_e:
                self._apply_bmesh_selection_store(obj.name, bm, edges=new_e, faces=new_f)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        self.revision += 1
        return OpResult(True, "fill_face", obj.name, f"Filled/bridged geometry on '{obj.name}'", self.revision, [obj.name], [], topology_objects=self._edit_topo_list(obj))

    def _op_dissolve_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "dissolve_elements", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        mode = str(params.get("selection_mode", "edge")).lower()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, faces = self._resolve_bmesh_targets(obj, bm, mode, params)
            if not ((mode == "vertex" and verts) or (mode == "edge" and edges) or (mode == "face" and faces)):
                return OpResult(False, "dissolve_elements", object_id, f"No {mode} selection to dissolve", self.revision, [], [])
            self._push_undo()
            if mode == "vertex" and verts:
                bmesh.ops.dissolve_verts(bm, verts=verts)
            elif mode == "edge" and edges:
                bmesh.ops.dissolve_edges(bm, edges=edges, use_verts=True)
            else:
                bmesh.ops.dissolve_faces(bm, faces=faces, use_verts=True)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        self._clear_selection_store(obj.name)
        self.revision += 1
        return OpResult(
            True,
            "dissolve_elements",
            obj.name,
            f"Dissolved {mode} selection on '{obj.name}'",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )

    def _op_enable_mirror_clip(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Ensure a Blender Mirror modifier with centerline clipping (use_clip) is active on the mesh."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "enable_mirror_clip", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        self._push_undo()
        mod = next((m for m in obj.modifiers if m.type == "MIRROR"), None)
        if mod is None:
            mod = obj.modifiers.new(name="Mirror", type="MIRROR")
        mod.use_axis[0] = bool(params.get("axis_x", True))
        mod.use_clip = bool(params.get("use_clip", True))
        mod.use_mirror_merge = True
        self.revision += 1
        return OpResult(True, "enable_mirror_clip", obj.name, f"Mirror plane + centerline clip enabled on '{obj.name}'", self.revision, [obj.name], [])

    def _op_curve_spin_lathe(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """1-Click Curve Spin / Lathe: revolve a curve spline (or mesh profile) 360 deg via bmesh.ops.spin."""
        obj = self._find_object(object_id, allow_curve=True)
        if obj is None:
            return OpResult(False, "curve_spin_lathe", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        profile: list[tuple[float, float, float]] = []
        if obj.type == "CURVE" and obj.data.splines:
            spline = obj.data.splines[0]
            if spline.type == "BEZIER":
                profile = [(float(p.co.x), float(p.co.y), float(p.co.z)) for p in spline.bezier_points]
            else:
                profile = [(float(p.co.x), float(p.co.y), float(p.co.z)) for p in spline.points]
        elif obj.type == "MESH":
            profile = [(float(v.co.x), float(v.co.y), float(v.co.z)) for v in obj.data.vertices]
        if len(profile) < 2:
            return OpResult(False, "curve_spin_lathe", object_id, "Profile needs at least 2 points to Spin", self.revision, [], [])
        self._push_undo()
        bm = bmesh.new()
        try:
            prev = None
            for co in profile:
                v = bm.verts.new(Vector(co))
                if prev is not None:
                    bm.edges.new((prev, v))
                prev = v
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            steps = max(4, min(64, int(params.get("steps", 24))))
            bmesh.ops.spin(
                bm,
                geom=list(bm.verts) + list(bm.edges),
                cent=Vector((0.0, 0.0, 0.0)),
                axis=Vector((0.0, 0.0, 1.0)),
                angle=math.tau,
                steps=steps,
                use_merge=True,
            )
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            mesh = bpy.data.meshes.new(f"{obj.name}_Spin")
            bm.to_mesh(mesh)
        finally:
            bm.free()
        for poly in mesh.polygons:
            poly.use_smooth = True
        new_obj = bpy.data.objects.new(f"{obj.name}_Spin", mesh)
        new_obj.matrix_world = obj.matrix_world.copy()
        self._scene().collection.objects.link(new_obj)
        self.revision += 1
        return OpResult(True, "curve_spin_lathe", new_obj.name, f"Revolved curve into '{new_obj.name}'", self.revision, [new_obj.name], [])

    def _op_curve_bridge_loft(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """1-Click Curve Bridge Loft: loft a clean quad mesh between 2 curves or 2 splines."""
        samples = max(4, min(64, int(params.get("samples", 16))))
        curves: list[Any] = []
        for name in (params.get("selected_objects", []) or []):
            o = self._find_object(str(name), allow_curve=True)
            if o is not None and o.type == "CURVE" and o not in curves:
                curves.append(o)
        base_name = object_id or "Curve"
        if len(curves) < 2:
            obj = self._find_object(object_id, allow_curve=True)
            if obj is None or obj.type != "CURVE" or len(obj.data.splines) < 2:
                return OpResult(False, "curve_bridge_loft", object_id, "Select 2 Curve objects (or a Curve with 2 splines) to Loft", self.revision, [], [])
            curves = [obj, obj]
            base_name = obj.name
        else:
            base_name = curves[0].name

        def _spline_pts(c_obj: Any, s_idx: int) -> list[Vector]:
            sp = c_obj.data.splines[s_idx]
            pts = [Vector((float(p.co.x), float(p.co.y), float(p.co.z))) for p in (sp.bezier_points if sp.type == "BEZIER" else sp.points)]
            return [c_obj.matrix_world @ p for p in pts]

        def _resample(pts: list[Vector], n: int) -> list[Vector]:
            if len(pts) < 2:
                return [pts[0].copy() for _ in range(n)] if pts else []
            segs = [(pts[i + 1] - pts[i]).length for i in range(len(pts) - 1)]
            total = sum(segs)
            if total <= 1e-8:
                return [pts[0].copy() for _ in range(n)]
            out: list[Vector] = []
            for i in range(n):
                t = total * (i / (n - 1))
                acc = 0.0
                for j, sl in enumerate(segs):
                    if acc + sl >= t or j == len(segs) - 1:
                        u = 0.0 if sl <= 1e-8 else max(0.0, min(1.0, (t - acc) / sl))
                        out.append(pts[j].lerp(pts[j + 1], u))
                        break
                    acc += sl
            return out

        pts_a = _spline_pts(curves[0], 0)
        pts_b = _spline_pts(curves[1], 1 if curves[0] is curves[1] else 0)
        row_a, row_b = _resample(pts_a, samples), _resample(pts_b, samples)
        if len(row_a) < 2 or len(row_b) < 2:
            return OpResult(False, "curve_bridge_loft", object_id, "Degenerate curve spline", self.revision, [], [])

        self._push_undo()
        bm = bmesh.new()
        try:
            va = [bm.verts.new(p) for p in row_a]
            vb = [bm.verts.new(p) for p in row_b]
            bm.verts.ensure_lookup_table()
            for i in range(samples - 1):
                try:
                    bm.faces.new((va[i], va[i + 1], vb[i + 1], vb[i]))
                except ValueError:
                    pass
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            mesh = bpy.data.meshes.new(f"{base_name}_Loft")
            bm.to_mesh(mesh)
        finally:
            bm.free()
        for poly in mesh.polygons:
            poly.use_smooth = True
        new_obj = bpy.data.objects.new(f"{base_name}_Loft", mesh)
        self._scene().collection.objects.link(new_obj)
        self.revision += 1
        return OpResult(True, "curve_bridge_loft", new_obj.name, f"Lofted surface '{new_obj.name}'", self.revision, [new_obj.name], [])

    def _op_snap_to_floor(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Align active object's world bounding-box bottom flush with studio floor Z=0."""
        obj = self._find_object(object_id, allow_curve=True, allow_any=True)
        if obj is None:
            return OpResult(False, "snap_to_floor", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        mw = obj.matrix_world
        min_z = min((mw @ Vector(corner)).z for corner in obj.bound_box)
        floor_z = float(params.get("floor_z", 0.0))
        if not math.isfinite(floor_z):
            floor_z = 0.0
        self._push_undo()
        bpy.context.view_layer.update()
        mw = obj.matrix_world
        min_z = min((mw @ Vector(corner)).z for corner in obj.bound_box)
        obj.location.z -= (min_z - floor_z)
        bpy.context.view_layer.update()
        self.revision += 1
        return OpResult(True, "snap_to_floor", obj.name, f"Snapped '{obj.name}' flush to floor Z={floor_z:.2f}", self.revision, [obj.name], [])

    def _op_separate_selected(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Edit-Mode Separate (P): split selected geometry (or LOOSE parts) into a new mesh object."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "separate_selected", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        sel_mode = str(params.get("selection_mode", "face")).lower()
        sep_type = str(params.get("type", "SELECTED")).upper()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            verts, edges, faces = self._resolve_bmesh_targets(obj, bm, sel_mode, params)
            if sep_type == "LOOSE":
                seen: set[int] = set()
                islands: list[list[Any]] = []
                for v in bm.verts:
                    if v.index in seen:
                        continue
                    stack, comp = [v], []
                    seen.add(v.index)
                    while stack:
                        cur = stack.pop()
                        comp.append(cur)
                        for e in cur.link_edges:
                            ov = e.other_vert(cur)
                            if ov.index not in seen:
                                seen.add(ov.index)
                                stack.append(ov)
                    islands.append(comp)
                if len(islands) < 2:
                    return OpResult(False, "separate_selected", object_id, "No loose parts to separate", self.revision, [], [])
                islands.sort(key=len, reverse=True)
                keep_v_idx = {v.index for comp in islands[1:] for v in comp}
                sep_faces = [f for f in bm.faces if all(v.index in keep_v_idx for v in f.verts)]
            else:
                sep_faces = list(faces)
                if not sep_faces and edges:
                    ev = {v.index for e in edges for v in e.verts}
                    sep_faces = [f for f in bm.faces if all(v.index in ev for v in f.verts)]
                if not sep_faces and verts:
                    vv = {v.index for v in verts}
                    sep_faces = [f for f in bm.faces if all(v.index in vv for v in f.verts)]
                if not sep_faces:
                    return OpResult(False, "separate_selected", object_id, "Select at least one face (or connected loop) to Separate", self.revision, [], [])

            self._push_undo()
            new_mesh = obj.data.copy()
            new_mesh.name = f"{obj.data.name}_Part"
            new_obj = bpy.data.objects.new(f"{obj.name}_Part", new_mesh)
            new_obj.matrix_world = obj.matrix_world.copy()
            for coll in obj.users_collection:
                coll.objects.link(new_obj)
            if not obj.users_collection:
                self._scene().collection.objects.link(new_obj)

            nbm = bmesh.new()
            try:
                nbm.from_mesh(new_mesh)
                nbm.verts.ensure_lookup_table()
                nbm.faces.ensure_lookup_table()
                sep_f_idx = {f.index for f in sep_faces}
                del_f = [f for f in nbm.faces if f.index not in sep_f_idx]
                if del_f:
                    bmesh.ops.delete(nbm, geom=del_f, context="FACES")
                nbm.verts.ensure_lookup_table()
                del_v = [v for v in nbm.verts if not v.link_faces]
                if del_v:
                    bmesh.ops.delete(nbm, geom=del_v, context="VERTS")
                nbm.to_mesh(new_mesh)
            finally:
                nbm.free()
            new_mesh.update()

            bmesh.ops.delete(bm, geom=sep_faces, context="FACES")
            bm.verts.ensure_lookup_table()
            orphan_v = [v for v in bm.verts if not v.link_faces and not v.link_edges]
            if orphan_v:
                bmesh.ops.delete(bm, geom=orphan_v, context="VERTS")
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()
        self._clear_selection_store(obj.name)
        self.revision += 1
        return OpResult(
            True,
            "separate_selected",
            obj.name,
            f"Separated selection into '{new_obj.name}'",
            self.revision,
            [obj.name, new_obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_rip_selected(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Edit-Mode Rip (V): split selected edges/vertices and offset the torn side slightly."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "rip_selected", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        sel_mode = str(params.get("selection_mode", "edge")).lower()
        offset = max(0.01, min(1.0, float(params.get("offset", 0.06))))
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            verts, edges, faces = self._resolve_bmesh_targets(obj, bm, sel_mode, params)
            split_edges = list(edges)
            if not split_edges and verts:
                split_edges = list({e for v in verts for e in v.link_edges})
            if not split_edges and faces:
                split_edges = list({e for f in faces for e in f.edges})
            if not split_edges:
                return OpResult(False, "rip_selected", object_id, "Select at least one vertex or edge to Rip", self.revision, [], [])

            acc = Vector((0.0, 0.0, 0.0))
            cnt = 0
            for e in split_edges:
                for f in e.link_faces:
                    acc += f.normal
                    cnt += 1
            nudge = (acc / cnt).normalized() * offset if (cnt > 0 and acc.length > 1e-6) else Vector((0.0, 0.0, offset))

            self._push_undo()
            before_count = len(bm.verts)
            split_verts_arg = list({v for e in split_edges for v in e.verts}) if len(split_edges) == 1 else []
            bmesh.ops.split_edges(bm, edges=split_edges, verts=split_verts_arg, use_verts=bool(split_verts_arg))
            bm.verts.ensure_lookup_table()
            if len(bm.verts) <= before_count:
                # Fallback for single boundary/hinge edge: detach one adjacent face cleanly along the edge
                adj_faces = [f for e in split_edges for f in e.link_faces]
                if adj_faces:
                    bmesh.ops.split(bm, geom=[adj_faces[0]], use_only_faces=True)
                    bm.verts.ensure_lookup_table()
            for v in bm.verts[before_count:]:
                v.co += nudge
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()
        self.revision += 1
        return OpResult(
            True,
            "rip_selected",
            obj.name,
            f"Ripped {len(split_edges)} edge(s) on '{obj.name}'",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_add_boolean_cutter(self, object_id: str, params: dict[str, Any]) -> OpResult:
        target = self._find_object(object_id)
        if target is None:
            return OpResult(False, "add_boolean_cutter", object_id, f"Select a target mesh first", self.revision, [], [])
        if "pos" in params and not _all_finite(params.get("pos"), 3):
            return OpResult(False, "add_boolean_cutter", object_id, "Invalid non-finite cutter 'pos'", self.revision, [], [])

        prim = str(params.get("primitive", "cylinder"))
        operation = str(params.get("operation", "DIFFERENCE")).upper()
        if operation not in ("DIFFERENCE", "UNION", "INTERSECT"):
            operation = "DIFFERENCE"

        self._push_undo()
        target_pos_g = blender_vec_to_godot((target.location.x, target.location.y, target.location.z))
        spawn_pos = params.get("pos") or [target_pos_g[0] + 0.12, target_pos_g[1] + 0.12, target_pos_g[2]]
        cutter = self._create_primitive_internal(prim, name=f"Cutter_{prim.capitalize()}", pos_godot=spawn_pos, size=0.45, color=[1.0, 0.28, 0.28, 0.35])
        cutter["sb_is_cutter"] = True
        cutter.display_type = "WIRE"
        cutter.hide_render = True

        mod = target.modifiers.new(name=f"Bool_{cutter.name}", type="BOOLEAN")
        mod.operation = operation
        if hasattr(mod, "solver"):
            mod.solver = "FLOAT"
        mod.object = cutter

        self.revision += 1
        return OpResult(
            True,
            "add_boolean_cutter",
            cutter.name,
            f"Added live {operation} cutter '{cutter.name}' on '{target.name}' — grab cutter to carve live!",
            self.revision,
            [target.name, cutter.name],
            [],
        )

    def _op_extrude(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "extrude", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        if len(obj.data.polygons) > 20000:
            return OpResult(False, "extrude", object_id, "VR polygon safety cap reached", self.revision, [], [])
        try:
            raw_amt = float(params.get("amount", params.get("distance", 0.25)))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "extrude", object_id, "Invalid extrude amount", self.revision, [], [])
        if not math.isfinite(raw_amt):
            return OpResult(False, "extrude", object_id, "Non-finite extrude amount", self.revision, [], [])
        amount = max(-5.0, min(5.0, raw_amt))
        along_normals = bool(params.get("along_normals", True))
        mode = str(params.get("selection_mode", "face")).lower()
        self._push_undo()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, faces = self._resolve_bmesh_targets(obj, bm, mode if mode != "object" else "face", params)
            new_v: list[Any] = []
            new_e: list[Any] = []
            new_f: list[Any] = []
            if mode == "vertex" and verts:
                # Smart Blender-style vertex extrude: if selected verts form face(s) or edge(s),
                # extrude the spanned face/edge region; otherwise extrude individual vertex spikes!
                if faces:
                    orig_faces = list(faces)
                    if along_normals:
                        avg_n = sum((f.normal for f in orig_faces), Vector((0.0, 0.0, 0.0)))
                        avg_n = avg_n.normalized() if avg_n.length > 1e-5 else Vector((0.0, 0.0, 1.0))
                    else:
                        avg_n = Vector((0.0, 0.0, 1.0))
                    ret = bmesh.ops.extrude_face_region(bm, geom=orig_faces)
                    new_v = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMVert)]
                    new_e = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMEdge)]
                    new_f = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMFace)]
                    bmesh.ops.translate(bm, verts=new_v, vec=avg_n * amount)
                    # Remove interior non-manifold faces left behind by extrude_face_region so normals stay outward!
                    interior = [f for f in orig_faces if f.is_valid and all(len(e.link_faces) >= 3 for e in f.edges)]
                    if interior:
                        bmesh.ops.delete(bm, geom=interior, context="FACES_ONLY")
                    msg = f"Extruded {len(orig_faces)} face(s) from {len(verts)} verts by {amount:.2f}m"
                elif edges:
                    if along_normals:
                        avg_n = sum((v.normal for v in verts), Vector((0.0, 0.0, 0.0)))
                        avg_n = avg_n.normalized() if avg_n.length > 1e-5 else Vector((0.0, 0.0, 1.0))
                    else:
                        avg_n = Vector((0.0, 0.0, 1.0))
                    ret = bmesh.ops.extrude_edge_only(bm, edges=edges)
                    new_v = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMVert)]
                    new_e = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMEdge)]
                    bmesh.ops.translate(bm, verts=new_v, vec=avg_n * amount)
                    msg = f"Extruded {len(edges)} edge(s) from {len(verts)} verts by {amount:.2f}m"
                else:
                    if along_normals:
                        avg_n = sum((v.normal for v in verts), Vector((0.0, 0.0, 0.0)))
                        avg_n = avg_n.normalized() if avg_n.length > 1e-5 else Vector((0.0, 0.0, 1.0))
                    else:
                        avg_n = Vector((0.0, 0.0, 1.0))
                    ret = bmesh.ops.extrude_vert_indiv(bm, verts=verts)
                    new_v = list(ret["verts"])
                    bmesh.ops.translate(bm, verts=new_v, vec=avg_n * amount)
                    msg = f"Extruded {len(verts)} vertex(es) by {amount:.2f}m"
            elif mode == "edge" and edges:
                if along_normals:
                    avg_n = sum((v.normal for v in verts), Vector((0.0, 0.0, 0.0)))
                    avg_n = avg_n.normalized() if avg_n.length > 1e-5 else Vector((0.0, 0.0, 1.0))
                else:
                    avg_n = Vector((0.0, 0.0, 1.0))
                ret = bmesh.ops.extrude_edge_only(bm, edges=edges)
                new_v = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMVert)]
                new_e = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMEdge)]
                bmesh.ops.translate(bm, verts=new_v, vec=avg_n * amount)
                msg = f"Extruded {len(edges)} edge(s) by {amount:.2f}m"
            else:
                if not faces:
                    return OpResult(False, "extrude", object_id, "No faces to extrude", self.revision, [], [])
                orig_faces = list(faces)
                if along_normals:
                    avg_n = sum((f.normal for f in orig_faces), Vector((0.0, 0.0, 0.0)))
                    avg_n = avg_n.normalized() if avg_n.length > 1e-5 else Vector((0.0, 0.0, 1.0))
                else:
                    avg_n = Vector((0.0, 0.0, 1.0))
                ret = bmesh.ops.extrude_face_region(bm, geom=orig_faces)
                new_v = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMVert)]
                new_e = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMEdge)]
                new_f = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMFace)]
                bmesh.ops.translate(bm, verts=new_v, vec=avg_n * amount)
                interior = [f for f in orig_faces if f.is_valid and all(len(e.link_faces) >= 3 for e in f.edges)]
                if interior:
                    bmesh.ops.delete(bm, geom=interior, context="FACES_ONLY")
                msg = f"Extruded {len(orig_faces)} face(s) by {amount:.2f}m"

            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            # Carry Edit-Mode selection forward to the newly extruded tip (matching native Blender!)
            if new_v:
                self._apply_bmesh_selection_store(obj.name, bm, verts=new_v, edges=new_e, faces=new_f)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()
        self.revision += 1
        return OpResult(True, "extrude", obj.name, msg, self.revision, [obj.name], [], topology_objects=self._edit_topo_list(obj))

    def _op_inset(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "inset", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        if len(obj.data.polygons) > 15000:
            return OpResult(False, "inset", object_id, "VR polygon safety cap reached", self.revision, [], [])
        try:
            raw_th = float(params.get("thickness", 0.08))
            raw_dep = float(params.get("depth", 0.0))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "inset", object_id, "Invalid inset parameters", self.revision, [], [])
        if not (math.isfinite(raw_th) and math.isfinite(raw_dep)):
            return OpResult(False, "inset", object_id, "Non-finite inset parameters", self.revision, [], [])
        thickness = max(0.005, min(1.5, raw_th))
        depth = max(-1.0, min(1.0, raw_dep))
        use_individual = bool(params.get("use_individual", False))
        mode = str(params.get("selection_mode", "face")).lower()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            _, _, faces = self._resolve_bmesh_targets(obj, bm, mode if mode in ("vertex", "face") else "face", params)
            if not faces:
                return OpResult(False, "inset", object_id, "No faces to inset", self.revision, [], [])
            self._push_undo()
            if use_individual:
                bmesh.ops.inset_individual(bm, faces=faces, thickness=thickness, depth=depth, use_even_offset=True)
            else:
                ret_ir = bmesh.ops.inset_region(bm, faces=faces, thickness=thickness, depth=depth, use_boundary=True, use_even_offset=True)
                # Closed shell with all faces selected has no region boundary -> fall back to per-face inset_individual!
                if not ret_ir.get("faces"):
                    bmesh.ops.inset_individual(bm, faces=faces, thickness=thickness, depth=depth, use_even_offset=True)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            live_faces = [f for f in faces if f.is_valid]
            live_verts = {v for f in live_faces for v in f.verts}
            live_edges = {e for f in live_faces for e in f.edges}
            self._apply_bmesh_selection_store(obj.name, bm, verts=live_verts, edges=live_edges, faces=live_faces)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()
        self.revision += 1
        return OpResult(True, "inset", obj.name, f"Inset {len(faces)} face(s)", self.revision, [obj.name], [], topology_objects=self._edit_topo_list(obj))

    def _op_bevel(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "bevel", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        n_poly_b = len(obj.data.polygons)
        if n_poly_b > 15000:
            return OpResult(False, "bevel", object_id, "VR polygon safety cap reached", self.revision, [], [])
        try:
            raw_off = float(params.get("offset", params.get("width", 0.06)))
            raw_seg = int(params.get("segments", 2))
            raw_prof = float(params.get("profile", 0.5))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "bevel", object_id, "Invalid bevel parameters", self.revision, [], [])
        if not (math.isfinite(raw_off) and math.isfinite(raw_prof)):
            return OpResult(False, "bevel", object_id, "Non-finite bevel parameters", self.revision, [], [])
        offset = max(0.002, min(2.0, raw_off))
        segments = max(1, min(16, raw_seg))
        profile = max(0.0, min(1.0, raw_prof))
        clamp_overlap = bool(params.get("clamp_overlap", True))
        req_affect = str(params.get("affect", "")).strip().upper()
        if n_poly_b > 6000:
            segments = 1
        elif len(obj.data.edges) * segments > 24000:
            segments = max(1, min(segments, 2))
        mode = str(params.get("selection_mode", "object")).lower()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, _ = self._resolve_bmesh_targets(obj, bm, mode, params)
            if req_affect == "VERTICES":
                geom, affect = (verts if verts else list(bm.verts)), "VERTICES"
            elif req_affect == "EDGES":
                geom, affect = (edges if edges else list(bm.edges)), "EDGES"
            elif mode == "vertex" and verts:
                geom, affect = verts, "VERTICES"
            elif mode in ("edge", "face") and edges:
                geom, affect = edges, "EDGES"
            else:
                geom, affect = list(bm.edges), "EDGES"
            if not geom:
                return OpResult(False, "bevel", object_id, f"No {affect.lower()} to bevel", self.revision, [], [])
            self._push_undo()
            ret_bv = bmesh.ops.bevel(bm, geom=geom, offset=offset, offset_type="OFFSET", segments=segments, profile=profile, affect=affect, clamp_overlap=clamp_overlap)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            self._apply_bmesh_selection_store(
                obj.name, bm, verts=ret_bv.get("verts", ()), edges=ret_bv.get("edges", ()), faces=ret_bv.get("faces", ())
            )
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()
        self.revision += 1
        return OpResult(True, "bevel", obj.name, f"Beveled {len(geom)} {affect.lower()}", self.revision, [obj.name], [], topology_objects=self._edit_topo_list(obj))

    def _op_subdivide(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "subdivide", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        n_poly = len(obj.data.polygons)
        if n_poly > 15000:
            return OpResult(False, "subdivide", object_id, "VR polygon safety cap reached", self.revision, [], [])
        try:
            raw_cuts = int(params.get("cuts", 1))
            raw_sm = float(params.get("smoothness", 0.0))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "subdivide", object_id, "Invalid subdivide parameters", self.revision, [], [])
        if not math.isfinite(raw_sm):
            return OpResult(False, "subdivide", object_id, "Non-finite subdivide smoothness", self.revision, [], [])
        cuts = max(1, min(3, raw_cuts))
        while cuts > 1 and n_poly * ((cuts + 1) ** 2) > 35000:
            cuts -= 1
        smoothness = max(0.0, min(1.0, raw_sm))
        mode = str(params.get("selection_mode", "object")).lower()
        self._push_undo()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            _, edges, _ = self._resolve_bmesh_targets(obj, bm, mode, params)
            target_edges = edges if (mode in ("vertex", "edge", "face") and edges) else list(bm.edges)
            ret_sub = bmesh.ops.subdivide_edges(bm, edges=target_edges, cuts=cuts, smooth=smoothness, use_grid_fill=True)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            sub_g = list(ret_sub.get("geom", ())) + list(ret_sub.get("geom_inner", ()))
            sub_v = [g for g in sub_g if isinstance(g, bmesh.types.BMVert)]
            sub_e = [g for g in sub_g if isinstance(g, bmesh.types.BMEdge)]
            sub_f = [g for g in sub_g if isinstance(g, bmesh.types.BMFace)]
            if sub_v or sub_e or sub_f:
                self._apply_bmesh_selection_store(obj.name, bm, verts=sub_v, edges=sub_e, faces=sub_f)
            else:
                self._clear_selection_store(obj.name)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()
        self.revision += 1
        return OpResult(True, "subdivide", obj.name, f"Subdivided {len(target_edges)} edge(s)", self.revision, [obj.name], [], topology_objects=self._edit_topo_list(obj))

    def _op_smooth(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True)
        if obj is None:
            return OpResult(False, "smooth", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        factor = max(0.05, min(1.0, float(params.get("factor", 0.5))))
        iterations = max(1, min(20, int(params.get("iterations", params.get("repeat", 2)))))
        if obj.type == "CURVE" and obj.data and len(obj.data.splines) > 0:
            for sp in obj.data.splines:
                pts = sp.bezier_points if sp.type == "BEZIER" else sp.points
                n_pts = len(pts)
                if n_pts >= 3:
                    for _ in range(iterations):
                        orig = [Vector((p.co[0], p.co[1], p.co[2])) for p in pts]
                        for i in range(1, n_pts - 1):
                            avg = (orig[i - 1] + orig[i + 1]) * 0.5
                            sm = orig[i].lerp(avg, factor)
                            if sp.type == "BEZIER":
                                pts[i].co = sm
                            else:
                                pts[i].co = (sm.x, sm.y, sm.z, pts[i].co[3])
            self.revision += 1
            return OpResult(True, "smooth", obj.name, f"Smoothed curve '{obj.name}'", self.revision, [obj.name], [])
        if obj.type != "MESH":
            return OpResult(False, "smooth", object_id, f"Object '{object_id}' is not smoothable", self.revision, [], [])
        mode = str(params.get("selection_mode", "object")).lower()
        self._push_undo()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, _, _ = self._resolve_bmesh_targets(obj, bm, mode, params)
            target_verts = verts if verts else list(bm.verts)
            for _ in range(iterations):
                bmesh.ops.smooth_vert(bm, verts=target_verts, factor=factor, use_axis_x=True, use_axis_y=True, use_axis_z=True)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            if mode == "object":
                obj.data.polygons.foreach_set("use_smooth", [True] * len(obj.data.polygons))
            obj.data.update()
        finally:
            bm.free()
        self.revision += 1
        return OpResult(True, "smooth", obj.name, f"Smoothed {len(target_verts)} vert(s)", self.revision, [obj.name], [])

    def _op_merge_verts(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "merge_verts", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        mode = str(params.get("selection_mode", "vertex")).lower()
        method = str(params.get("method", "CENTER")).upper()
        thresh = max(1e-5, float(params.get("distance", params.get("threshold", 0.01))))
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, _, _ = self._resolve_bmesh_targets(obj, bm, mode if mode != "object" else "vertex", params)
            if len(verts) < 2:
                return OpResult(False, "merge_verts", object_id, "Select at least 2 vertices to merge", self.revision, [], [])
            self._push_undo()
            n_before = len(verts)
            if method == "BY_DISTANCE":
                bmesh.ops.remove_doubles(bm, verts=verts, dist=thresh)
                msg_m = f"Merged vertices within {thresh:.4f}m"
            else:
                center = sum((v.co for v in verts), Vector((0.0, 0.0, 0.0))) / float(n_before)
                bmesh.ops.pointmerge(bm, verts=verts, merge_co=center)
                msg_m = f"Merged {n_before} vertices"
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()
        self._clear_selection_store(obj.name)
        self.revision += 1
        return OpResult(
            True,
            "merge_verts",
            obj.name,
            msg_m,
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_delete_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "delete", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        in_edit = self._is_object_in_edit_mode(obj, params)
        if in_edit and obj.type == "ARMATURE":
            return self.rig_ops.op_delete_bone(obj.name, params)
        if not in_edit or obj.type != "MESH":
            if bool(getattr(obj, "hide_select", False)):
                return OpResult(False, "delete", obj.name, f"Object '{obj.name}' is selection-locked", self.revision, [], [])
            if obj.type == "MESH":
                self._push_undo()
            name = obj.name
            self._edit_mode_objects.discard(name)
            self._selection_store.pop(name, None)
            deps = self._find_boolean_dependents(name)
            for dep_name in deps:
                dep = bpy.data.objects.get(dep_name)
                if dep:
                    for m in list(dep.modifiers):
                        if m.type == "BOOLEAN" and getattr(m, "object", None) == obj:
                            dep.modifiers.remove(m)
            self._remove_object_and_orphans(obj)
            self.revision += 1
            return OpResult(True, "delete", name, f"Deleted '{name}'", self.revision, deps, [name])

        mode = self._resolve_edit_selection_mode(params)
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, faces = self._resolve_bmesh_targets(obj, bm, mode, params)
            has_targets = (
                (mode == "vertex" and bool(verts))
                or (mode == "edge" and bool(edges))
                or (mode == "face" and bool(faces))
            )
            if not has_targets:
                return OpResult(False, "delete_elements", object_id, f"No {mode} selection to delete", self.revision, [], [])
            self._push_undo()
            if mode == "vertex" and verts:
                bmesh.ops.delete(bm, geom=verts, context="VERTS")
            elif mode == "edge" and edges:
                bmesh.ops.delete(bm, geom=edges, context="EDGES")
            elif mode == "face" and faces:
                bmesh.ops.delete(bm, geom=faces, context="FACES")
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()
        self._clear_selection_store(obj.name)
        self.revision += 1
        return OpResult(
            True,
            "delete_elements",
            obj.name,
            f"Deleted {mode} selection",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_duplicate(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True, allow_any=True)
        if obj is None:
            return OpResult(False, "duplicate", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        # Route strictly by active mode: NEVER duplicate the whole object when in Edit Mode!
        if self._is_object_in_edit_mode(obj, params):
            if obj.type == "ARMATURE":
                return self.rig_ops.op_duplicate_bone(obj.name, params)
            merged = dict(params)
            merged["selection_mode"] = self._resolve_edit_selection_mode(params)
            return self._op_duplicate_elements(obj.name, merged)
        self._push_undo()
        new_obj = obj.copy()
        if obj.data is not None:
            new_obj.data = obj.data.copy()
        self._scene().collection.objects.link(new_obj)
        new_obj.location = obj.location + Vector((0.35, 0.0, 0.0))
        self.revision += 1
        dirty = [new_obj.name] if new_obj.type in ("MESH", "CURVE") else []
        return OpResult(True, "duplicate", new_obj.name, f"Duplicated '{obj.name}' -> '{new_obj.name}'", self.revision, dirty, [])

    def _op_linked_duplicate(self, object_id: str, params: dict[str, Any]) -> OpResult:
        merged = dict(params)
        merged["linked"] = True
        return self._op_clone_pull(object_id, merged)

    def _op_duplicate_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Edit Mode Shift+D: duplicate selected BMesh geometry in place & select the new duplicates."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "duplicate_elements", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        mode = str(params.get("selection_mode", "face")).lower()
        if mode == "object":
            return self._op_duplicate(object_id, params)

        offset_g = params.get("delta_pos")
        offset_local = Vector((0.0, 0.0, 0.0))
        if isinstance(offset_g, list) and len(offset_g) == 3:
            offset_local = obj.matrix_world.to_3x3().inverted_safe() @ Vector(godot_vec_to_blender(offset_g))

        self._push_undo()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, faces = self._resolve_bmesh_targets(obj, bm, mode, params)
            geom_set: list[Any] = []
            seen_g: set[int] = set()
            for item in list(verts) + list(edges) + list(faces):
                if id(item) not in seen_g:
                    seen_g.add(id(item))
                    geom_set.append(item)
            if not geom_set:
                return OpResult(False, "duplicate_elements", object_id, f"No {mode} selection to duplicate", self.revision, [], [])

            ret = bmesh.ops.duplicate(bm, geom=geom_set)
            new_geom = ret.get("geom", [])
            new_verts = [g for g in new_geom if isinstance(g, bmesh.types.BMVert)]
            new_edges = [g for g in new_geom if isinstance(g, bmesh.types.BMEdge)]
            new_faces = [g for g in new_geom if isinstance(g, bmesh.types.BMFace)]
            if offset_local.length > 1e-6 and new_verts:
                bmesh.ops.translate(bm, verts=new_verts, vec=offset_local)
            elif new_verts and bool(params.get("nudge_normal", True)):
                avg_n = sum((f.normal for f in new_faces), Vector((0.0, 0.0, 0.0))) if new_faces else Vector((0.0, 0.0, 0.0))
                if avg_n.length <= 1e-5:
                    avg_n = sum((v.normal for v in new_verts), Vector((0.0, 0.0, 0.0)))
                if avg_n.length <= 1e-5:
                    avg_n = Vector((0.0, 0.0, 1.0))
                bmesh.ops.translate(bm, verts=new_verts, vec=avg_n.normalized() * 0.06)

            bm.verts.index_update()
            bm.edges.index_update()
            bm.faces.index_update()
            store = self._selection_store.setdefault(obj.name, {"verts": set(), "edges": set(), "faces": set()})
            store["verts"] = {v.index for v in new_verts}
            store["edges"] = {e.index for e in new_edges}
            store["faces"] = {f.index for f in new_faces}

            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
            n_new_v = len(new_verts)
            n_new_f = len(new_faces)
        finally:
            bm.free()

        self.revision += 1
        return OpResult(
            True,
            "duplicate_elements",
            obj.name,
            f"Duplicated {n_new_v} vert(s) / {n_new_f} face(s) in '{obj.name}'",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_separate_selection(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Edit Mode P: separate selected BMesh faces/verts into a brand-new Mesh object."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "separate_selection", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        has_explicit = bool(
            params.get("selected_faces")
            or params.get("selected_face_indices")
            or params.get("selected_points")
            or params.get("selected_vert_indices")
            or params.get("selected_edges")
            or params.get("selected_edge_indices")
        )
        if not self._is_object_in_edit_mode(obj, params) and not has_explicit:
            return OpResult(
                False,
                "separate_selection",
                object_id,
                "Switch to Edit Mode [Tab] and select geometry to Separate",
                self.revision,
                [],
                [],
            )
        mode = self._resolve_edit_selection_mode(params)

        self._push_undo()
        bm = bmesh.new()
        new_bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, faces = self._resolve_bmesh_targets(obj, bm, mode, params)
            if not faces and verts:
                sel_v_ids = {v.index for v in verts}
                faces = [f for f in bm.faces if all(v.index in sel_v_ids for v in f.verts)]
            if not faces and not verts:
                return OpResult(False, "separate_selection", object_id, "No selection to separate", self.revision, [], [])

            # Copy selected geometry into new_bm
            v_map: dict[int, Any] = {}
            src_verts = {v for f in faces for v in f.verts} if faces else set(verts)
            for v in src_verts:
                v_map[v.index] = new_bm.verts.new(v.co.copy())
            new_bm.verts.ensure_lookup_table()

            for f in faces:
                try:
                    nf = new_bm.faces.new([v_map[v.index] for v in f.verts])
                    nf.smooth = f.smooth
                except ValueError:
                    pass
            if not faces:
                for e in edges:
                    if e.verts[0].index in v_map and e.verts[1].index in v_map:
                        try:
                            new_bm.edges.new((v_map[e.verts[0].index], v_map[e.verts[1].index]))
                        except ValueError:
                            pass

            # Remove separated faces (or loose verts) from source mesh
            if faces:
                bmesh.ops.delete(bm, geom=faces, context="FACES")
                # Clean up any vertices left with zero edges after removing separated faces
                loose = [v for v in bm.verts if len(v.link_edges) == 0]
                if loose:
                    bmesh.ops.delete(bm, geom=loose, context="VERTS")
            else:
                bmesh.ops.delete(bm, geom=verts, context="VERTS")

            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()

            new_name = str(params.get("new_name", "")).strip() or f"{obj.name}_Part"
            new_me = bpy.data.meshes.new(name=f"{new_name}_Mesh")
            bmesh.ops.recalc_face_normals(new_bm, faces=new_bm.faces)
            new_bm.to_mesh(new_me)
            new_me.update()
        finally:
            bm.free()
            new_bm.free()

        new_obj = bpy.data.objects.new(new_name, new_me)
        # Link to same collections as source object (or scene root)
        if obj.users_collection:
            for col in obj.users_collection:
                col.objects.link(new_obj)
        else:
            self._scene().collection.objects.link(new_obj)
        new_obj.rotation_mode = "QUATERNION"
        new_obj.matrix_world = obj.matrix_world.copy()
        if obj.data.materials and obj.data.materials[0] is not None:
            new_obj.data.materials.append(obj.data.materials[0].copy())
        else:
            self._ensure_material(new_obj)

        # Clear selection on source object since those elements moved to new_obj
        store = self._selection_store.setdefault(obj.name, {"verts": set(), "edges": set(), "faces": set()})
        store["verts"].clear()
        store["edges"].clear()
        store["faces"].clear()

        self.revision += 1
        return OpResult(
            True,
            "separate_selection",
            new_obj.name,
            f"Separated selection from '{obj.name}' -> '{new_obj.name}' ({len(new_me.vertices)} verts)",
            self.revision,
            [obj.name, new_obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_join_objects(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Object Mode Ctrl+J: join one or more source mesh objects into active target mesh."""
        target = self._find_object(object_id)
        if target is None or target.type != "MESH":
            return OpResult(False, "join_objects", object_id, f"Target mesh '{object_id}' not found", self.revision, [], [])
        if self._is_object_in_edit_mode(target, params):
            return OpResult(
                False,
                "join_objects",
                object_id,
                "Switch to Object Mode [Tab] to Join meshes",
                self.revision,
                [],
                [],
            )
        raw_sources = params.get("source_ids") or []
        if not raw_sources and params.get("source_id"):
            raw_sources = [params["source_id"]]
        sources = [bpy.data.objects.get(str(sid)) for sid in raw_sources]
        sources = [o for o in sources if o is not None and o.type == "MESH" and o != target]
        if not sources:
            # Fallback: join nearest other visible MESH object (never CURVE) if caller didn't pass source_ids
            others = [o for o in self._scene().objects if o.type == "MESH" and o != target and not o.hide_viewport]
            if not others:
                return OpResult(False, "join_objects", object_id, "Need another mesh object to join", self.revision, [], [])
            sources = [min(others, key=lambda o: (o.location - target.location).length_squared)]

        self._push_undo()
        inv_target = target.matrix_world.inverted_safe()
        bm = bmesh.new()
        removed: list[str] = []
        try:
            bm.from_mesh(target.data)
            for src in sources:
                rel_mat = inv_target @ src.matrix_world
                src_bm = bmesh.new()
                try:
                    src_bm.from_mesh(src.data)
                    bmesh.ops.transform(src_bm, matrix=rel_mat, verts=src_bm.verts)
                    v_map = {v.index: bm.verts.new(v.co.copy()) for v in src_bm.verts}
                    for f in src_bm.faces:
                        try:
                            nf = bm.faces.new([v_map[v.index] for v in f.verts])
                            nf.smooth = f.smooth
                        except ValueError:
                            pass
                finally:
                    src_bm.free()
                sname = src.name
                sme = src.data
                bpy.data.objects.remove(src, do_unlink=True)
                if sme and sme.users == 0:
                    bpy.data.meshes.remove(sme)
                removed.append(sname)

            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(target.data)
            target.data.update()
        finally:
            bm.free()

        self.revision += 1
        return OpResult(
            True,
            "join_objects",
            target.name,
            f"Joined {len(removed)} mesh(es) into '{target.name}'",
            self.revision,
            [target.name],
            removed,
        )

    def _op_apply_transforms(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Object Mode Ctrl+A: bake Location / Rotation / Scale into mesh or armature data cleanly."""
        obj = self._find_object(object_id, allow_any=True)
        if obj is None or obj.type not in ("MESH", "ARMATURE"):
            return OpResult(False, "apply_transforms", object_id, f"Mesh or Armature '{object_id}' not found", self.revision, [], [])
        apply_loc = bool(params.get("location", False))
        apply_rot = bool(params.get("rotation", True))
        apply_scl = bool(params.get("scale", True))

        self._push_undo()
        from mathutils import Matrix
        mat_loc = Matrix.Translation(obj.location) if apply_loc else Matrix.Identity(4)
        mat_rot = self._read_rotation_quaternion(obj).to_matrix().to_4x4() if apply_rot else Matrix.Identity(4)
        mat_scl = Matrix.Diagonal((obj.scale.x, obj.scale.y, obj.scale.z, 1.0)) if apply_scl else Matrix.Identity(4)
        bake_mat = mat_loc @ mat_rot @ mat_scl

        if obj.type == "ARMATURE":
            with self.rig_ops._edit_armature(obj) as edit_bones:
                for eb in edit_bones:
                    eb.head = bake_mat @ eb.head
                    eb.tail = bake_mat @ eb.tail
        else:
            bm = bmesh.new()
            try:
                bm.from_mesh(obj.data)
                bmesh.ops.transform(bm, matrix=bake_mat, verts=bm.verts)
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                bm.to_mesh(obj.data)
                obj.data.update()
            finally:
                bm.free()

        if apply_loc:
            obj.location = Vector((0.0, 0.0, 0.0))
        if apply_rot:
            self._write_rotation_quaternion_preserving_mode(obj, Quaternion((1.0, 0.0, 0.0, 0.0)))
        if apply_scl:
            obj.scale = Vector((1.0, 1.0, 1.0))

        self._view_layer().update()
        self.revision += 1
        dirty = [obj.name] if obj.type == "MESH" else self.rig_ops._find_skinned_children(obj)
        return OpResult(True, "apply_transforms", obj.name, f"Applied transforms on '{obj.name}'", self.revision, dirty, [])

    def _op_origin_to_geometry(self, object_id: str, _params: dict[str, Any]) -> OpResult:
        """Recenter mesh or armature origin to its geometry/bone centroid without brittle viewport context calls."""
        obj = self._find_object(object_id, allow_any=True)
        if obj is None or obj.type not in ("MESH", "ARMATURE") or obj.data is None:
            return OpResult(False, "origin_to_geometry", object_id, f"Mesh or Armature '{object_id}' not found", self.revision, [], [])
        if bool(getattr(obj, "hide_select", False)):
            return OpResult(False, "origin_to_geometry", obj.name, f"Object '{obj.name}' is selection-locked", self.revision, [], [])
        if obj.type == "ARMATURE":
            if len(obj.data.bones) == 0:
                return OpResult(False, "origin_to_geometry", object_id, "Armature has no bones", self.revision, [], [])
            self._push_undo()
            pts = [b.head_local for b in obj.data.bones] + [b.tail_local for b in obj.data.bones]
            centroid = sum(pts, Vector((0.0, 0.0, 0.0))) / float(len(pts))
            if centroid.length > 1e-6:
                with self.rig_ops._edit_armature(obj) as edit_bones:
                    for eb in edit_bones:
                        eb.head -= centroid
                        eb.tail -= centroid
                world_delta = obj.matrix_world.to_3x3() @ centroid
                mw = obj.matrix_world.copy()
                mw.translation += world_delta
                obj.matrix_world = mw
                self._view_layer().update()
            self.revision += 1
            return OpResult(True, "origin_to_geometry", obj.name, f"Origin set to bone geometry on '{obj.name}'", self.revision, self.rig_ops._find_skinned_children(obj), [])
        if len(obj.data.vertices) == 0:
            return OpResult(False, "origin_to_geometry", object_id, f"Mesh '{object_id}' is empty", self.revision, [], [])
        self._push_undo()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            if len(bm.verts) == 0:
                return OpResult(False, "origin_to_geometry", object_id, "Mesh has no vertices", self.revision, [], [])
            centroid = sum((v.co for v in bm.verts), Vector((0.0, 0.0, 0.0))) / float(len(bm.verts))
            if centroid.length > 1e-6:
                bmesh.ops.translate(bm, verts=bm.verts, vec=-centroid)
                bm.to_mesh(obj.data)
                obj.data.update()
                world_delta = obj.matrix_world.to_3x3() @ centroid
                mw = obj.matrix_world.copy()
                mw.translation += world_delta
                obj.matrix_world = mw
        finally:
            bm.free()
        self.revision += 1
        return OpResult(True, "origin_to_geometry", obj.name, f"Origin set to geometry on '{obj.name}'", self.revision, [obj.name], [])

    def _apply_shading_mode(self, object_id: str, op_name: str, mode_action: str, params: dict[str, Any]) -> OpResult:
        """Apply Smooth / Flat / Toggle shading to entire object (Object Mode) or selected faces (Edit Mode)."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data is None:
            return OpResult(False, op_name, object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        self._push_undo()
        if self._is_object_in_edit_mode(obj, params):
            sel_mode = self._resolve_edit_selection_mode(params)
            bm = bmesh.new()
            try:
                bm.from_mesh(obj.data)
                verts, _, faces = self._resolve_bmesh_targets(obj, bm, sel_mode, params)
                if not faces and verts:
                    vids = {v.index for v in verts}
                    faces = [f for f in bm.faces if all(v.index in vids for v in f.verts)]
                target_faces = faces if faces else list(bm.faces)
                if mode_action == "toggle":
                    make_smooth = any(not f.smooth for f in target_faces)
                else:
                    make_smooth = (mode_action == "smooth")
                for f in target_faces:
                    f.smooth = make_smooth
                bm.to_mesh(obj.data)
                obj.data.update()
                n_f = len(target_faces)
            finally:
                bm.free()
            self.revision += 1
            lbl = "Smooth" if make_smooth else "Flat"
            scope = f"{n_f} selected face(s)" if faces else f"'{obj.name}'"
            return OpResult(True, op_name, obj.name, f"Shade {lbl} applied to {scope}", self.revision, [obj.name], [])

        polys = obj.data.polygons
        if mode_action == "toggle":
            make_smooth = any(not p.use_smooth for p in polys)
        else:
            make_smooth = (mode_action == "smooth")
        polys.foreach_set("use_smooth", [make_smooth] * len(polys))
        obj.data.update()
        self.revision += 1
        lbl = "Smooth" if make_smooth else "Flat"
        return OpResult(True, op_name, obj.name, f"Shade {lbl} applied to '{obj.name}'", self.revision, [obj.name], [])

    def _op_shade_toggle(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Toggle Shade Smooth / Shade Flat on target mesh or Edit Mode face selection."""
        return self._apply_shading_mode(object_id, "shade_toggle", "toggle", params)

    def _op_snap_to_grid(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Snap active object location (Object Mode) or selected vertices (Edit Mode) cleanly to grid increments."""
        obj = self._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "snap_to_grid", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        if not self._is_object_in_edit_mode(obj, params) and bool(getattr(obj, "hide_select", False)):
            return OpResult(False, "snap_to_grid", obj.name, f"Object '{obj.name}' is selection-locked", self.revision, [], [])
        step = max(0.01, float(params.get("step", 0.25)))
        if self._is_object_in_edit_mode(obj, params):
            if obj.type == "ARMATURE":
                st = self.rig_ops._get_sel_state(obj)
                targets = list(st.get("selected") or [])
                if not targets and st.get("active"):
                    targets = [str(st["active"])]
                if not targets:
                    return OpResult(False, "snap_to_grid", obj.name, "No selected bone to snap", self.revision, [], [])
                self._push_undo()
                mw = obj.matrix_world
                inv_mw = mw.inverted_safe()
                with self.rig_ops._edit_armature(obj) as edit_bones:
                    for bn in targets:
                        eb = edit_bones.get(bn)
                        if eb is None:
                            continue
                        for attr in ("head", "tail"):
                            w = mw @ getattr(eb, attr)
                            sn = Vector((round(w.x / step) * step, round(w.y / step) * step, round(w.z / step) * step))
                            setattr(eb, attr, inv_mw @ sn)
                self.revision += 1
                return OpResult(True, "snap_to_grid", obj.name, f"Snapped {len(targets)} bone(s) to {step:.2f}m grid", self.revision, self.rig_ops._find_skinned_children(obj), [])
            if obj.type != "MESH":
                return OpResult(False, "snap_to_grid", obj.name, f"Edit-mode snap unsupported on {obj.type}", self.revision, [], [])
            sel_mode = self._resolve_edit_selection_mode(params)
            self._push_undo()
            mw = obj.matrix_world
            inv_mw = mw.inverted_safe()
            bm = bmesh.new()
            try:
                bm.from_mesh(obj.data)
                verts, _, _ = self._resolve_bmesh_targets(obj, bm, sel_mode, params)
                if not verts:
                    return OpResult(False, "snap_to_grid", object_id, f"No {sel_mode} selection to snap", self.revision, [], [])
                for v in verts:
                    w = mw @ v.co
                    snapped_w = Vector((
                        round(w.x / step) * step,
                        round(w.y / step) * step,
                        round(w.z / step) * step,
                    ))
                    v.co = inv_mw @ snapped_w
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                bm.to_mesh(obj.data)
                obj.data.update()
                n_v = len(verts)
            finally:
                bm.free()
            self.revision += 1
            return OpResult(
                True,
                "snap_to_grid",
                obj.name,
                f"Snapped {n_v} selected vert(s) to {step:.2f}m grid",
                self.revision,
                [obj.name],
                [],
                topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
            )

        self._push_undo()
        obj.location = Vector((
            round(obj.location.x / step) * step,
            round(obj.location.y / step) * step,
            round(obj.location.z / step) * step,
        ))
        self.revision += 1
        dirty = [obj.name] if obj.type in ("MESH", "CURVE") else []
        return OpResult(True, "snap_to_grid", obj.name, f"Snapped '{obj.name}' to {step:.2f}m grid", self.revision, dirty, [])

    @staticmethod
    def _is_mode_compatible_with_obj(mode: str, obj: Any) -> bool:
        """Authoritative Blender 5.3 mode vs object-type compatibility check."""
        if mode == "OBJECT":
            return True
        if obj is None:
            return False
        otype = str(getattr(obj, "type", "")).upper()
        if mode == "EDIT":
            return otype in ("MESH", "ARMATURE", "CURVE", "SURFACE", "FONT", "META", "LATTICE", "CURVES", "GREASEPENCIL")
        if mode in ("SCULPT", "VERTEX_PAINT", "WEIGHT_PAINT", "TEXTURE_PAINT", "PARTICLE_EDIT"):
            return otype == "MESH"
        if mode == "POSE":
            return otype == "ARMATURE"
        if mode == "SCULPT_CURVES":
            return otype == "CURVES"
        if mode in ("EDIT_GPENCIL", "SCULPT_GREASE_PENCIL", "PAINT_GREASE_PENCIL", "WEIGHT_GREASE_PENCIL", "VERTEX_GREASE_PENCIL"):
            return otype == "GREASEPENCIL"
        return False

    def _op_set_blender_mode(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Sync mode selection safely to Blender across all Blender 5.3 modes & object types."""
        if "lock_object_mode" in params:
            ts = getattr(bpy.context.scene, "tool_settings", None)
            if ts is not None and hasattr(ts, "lock_object_mode"):
                ts.lock_object_mode = bool(params["lock_object_mode"])
                if "mode" not in params:
                    self.revision += 1
                    return OpResult(True, "set_blender_mode", object_id, f"Lock Object Modes = {ts.lock_object_mode}", self.revision, [], [])

        raw_mode = str(params.get("mode", "OBJECT")).upper()
        mode_aliases = {
            "EDIT_MESH": "EDIT", "EDIT_CURVE": "EDIT", "EDIT_SURFACE": "EDIT",
            "EDIT_TEXT": "EDIT", "EDIT_ARMATURE": "EDIT", "EDIT_METABALL": "EDIT",
            "EDIT_LATTICE": "EDIT", "EDIT_CURVES": "EDIT", "EDIT_GREASE_PENCIL": "EDIT",
            "EDIT_GPENCIL": "EDIT",
            "PAINT_VERTEX": "VERTEX_PAINT", "PAINT_WEIGHT": "WEIGHT_PAINT",
            "PAINT_TEXTURE": "TEXTURE_PAINT", "PARTICLE": "PARTICLE_EDIT",
            "PAINT_GPENCIL": "PAINT_GREASE_PENCIL", "GP3_DRAW": "PAINT_GREASE_PENCIL",
        }
        target_mode = mode_aliases.get(raw_mode, raw_mode)
        vl = self._view_layer()
        obj = self._find_object(object_id, allow_any=True) if object_id else None
        if obj is None and not object_id:
            obj = getattr(vl.objects, "active", None) if vl is not None else None

        # First-class POSE mode: resolve target Armature from an active Armature OR from a bound Mesh's Armature modifier!
        if target_mode == "POSE":
            arm_target = None
            if obj is not None and obj.type == "ARMATURE":
                arm_target = obj
            elif obj is not None:
                for m_arm in getattr(obj, "modifiers", []):
                    if m_arm.type == "ARMATURE" and getattr(m_arm, "object", None) is not None and m_arm.object.type == "ARMATURE":
                        arm_target = m_arm.object
                        break
                if arm_target is None and obj.parent is not None and obj.parent.type == "ARMATURE":
                    arm_target = obj.parent
            if arm_target is None and not object_id:
                arm_target = self.rig_ops._resolve_armature("")
            if arm_target is None:
                cur_mode = str(getattr(obj, "mode", "OBJECT")) if obj is not None else "OBJECT"
                return OpResult(False, "set_blender_mode", object_id, f"No Armature found for Pose Mode (active mode: {cur_mode})", self.revision, [], [])
            obj = arm_target

        # WEIGHT_PAINT on an Armature: resolve bound skinned Mesh if one exists.
        if target_mode == "WEIGHT_PAINT" and obj is not None and obj.type == "ARMATURE":
            wmesh = self.uv_paint._resolve_weight_mesh(obj.name)
            if wmesh is not None:
                obj = wmesh

        real_mode = str(getattr(obj, "mode", "OBJECT")) if obj is not None else "OBJECT"
        if target_mode != "OBJECT" and (obj is None or not self._is_mode_compatible_with_obj(target_mode, obj)):
            otype = str(getattr(obj, "type", "NONE")) if obj is not None else "NONE"
            return OpResult(
                False,
                "set_blender_mode",
                obj.name if obj is not None else object_id,
                f"Mode '{target_mode}' is incompatible with '{obj.name if obj else 'None'}' ({otype}) (active mode: {real_mode})",
                self.revision,
                [],
                [],
            )

        if obj is not None:
            try:
                if vl.objects.active is not None and getattr(vl.objects.active, "mode", "OBJECT") != "OBJECT" and vl.objects.active != obj:
                    with self._ctx_override(active_obj=vl.objects.active, selected_objs=[vl.objects.active]):
                        bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass
            try:
                vl.objects.active = obj
                obj.select_set(True)
            except Exception as exc:
                return OpResult(
                    False,
                    "set_blender_mode",
                    obj.name,
                    f"Cannot activate '{obj.name}' for mode '{target_mode}': {exc} (active mode: {getattr(obj, 'mode', 'OBJECT')})",
                    self.revision,
                    [],
                    [],
                )

            if getattr(obj, "mode", "OBJECT") != target_mode:
                try:
                    with self._ctx_override(active_obj=obj, selected_objs=[obj]):
                        res_mode = bpy.ops.object.mode_set(mode=target_mode)
                except Exception as exc:
                    return OpResult(
                        False,
                        "set_blender_mode",
                        obj.name,
                        f"mode_set('{target_mode}') failed on '{obj.name}': {exc} (active mode: {getattr(obj, 'mode', 'OBJECT')})",
                        self.revision,
                        [],
                        [],
                    )
                if "FINISHED" not in res_mode:
                    return OpResult(
                        False,
                        "set_blender_mode",
                        obj.name,
                        f"mode_set('{target_mode}') returned {res_mode} (active mode: {getattr(obj, 'mode', 'OBJECT')})",
                        self.revision,
                        [],
                        [],
                    )

        if target_mode == "EDIT" and obj is not None:
            self._edit_mode_objects.add(obj.name)
            self._explicit_mode_override = "EDIT"
        elif target_mode == "OBJECT":
            if obj is not None:
                self._edit_mode_objects.discard(obj.name)
            else:
                self._edit_mode_objects.clear()
            self._explicit_mode_override = ""
        else:
            if obj is not None:
                self._edit_mode_objects.discard(obj.name)
            self._explicit_mode_override = target_mode

        try:
            vl.update()
            bpy.context.evaluated_depsgraph_get().update()
        except Exception:
            pass

        self.revision += 1
        dirty = self.rig_ops._find_skinned_children(obj) if (obj is not None and obj.type == "ARMATURE" and target_mode == "POSE") else []
        topo = [obj.name] if (obj is not None and obj.type in ("MESH", "CURVE", "SURFACE", "LATTICE") and target_mode in ("EDIT", "WEIGHT_PAINT", "VERTEX_PAINT")) else []
        return OpResult(True, "set_blender_mode", obj.name if obj else "", f"Mode -> {target_mode}", self.revision, dirty, [], topology_objects=topo)

    def _op_set_light_props(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True)
        if obj is None or obj.type != "LIGHT" or obj.data is None:
            return OpResult(False, "set_light_props", object_id, f"Light '{object_id}' not found", self.revision, [], [])
        self._record_drag_undo("light", obj.name, bool(params.get("record_undo", True)))
        ldata = obj.data
        if "light_type" in params:
            lt = str(params["light_type"]).upper()
            if lt in ("POINT", "SUN", "SPOT", "AREA"):
                ldata.type = lt
        if "energy" in params:
            ldata.energy = max(0.0, float(params["energy"]))
        if "color" in params and isinstance(params["color"], list) and len(params["color"]) >= 3:
            c = params["color"]
            ldata.color = (max(0.0, min(1.0, float(c[0]))), max(0.0, min(1.0, float(c[1]))), max(0.0, min(1.0, float(c[2]))))
        if "size" in params and hasattr(ldata, "size"):
            ldata.size = max(0.05, float(params["size"]))
        if "spot_size" in params and hasattr(ldata, "spot_size"):
            ldata.spot_size = max(0.1, min(3.14, float(params["spot_size"])))
        self.revision += 1
        return OpResult(True, "set_light_props", obj.name, f"Updated light '{obj.name}'", self.revision, [], [])

    def _op_set_camera_props(self, object_id: str, params: dict[str, Any]) -> OpResult:
        scene = self._scene()
        cand = self._find_object(object_id, allow_any=True) if object_id else None
        obj = None
        if cand is not None and cand.type == "CAMERA" and cand.data is not None:
            obj = cand
        elif cand is not None or not object_id or bool(params.get("align_to_view", False)):
            # Never target a non-camera Mesh (e.g. align_camera_to_view while Cube is selected):
            # resolve active scene.camera, else selected camera, else first scene camera (P1-39 / VRC-15).
            if scene.camera is not None and scene.camera.type == "CAMERA" and scene.camera.data is not None:
                obj = scene.camera
            else:
                obj = next((o for o in scene.objects if o.type == "CAMERA" and o.data is not None and o.select_get()), None)
                if obj is None:
                    obj = next((o for o in scene.objects if o.type == "CAMERA" and o.data is not None), None)
        if obj is None or obj.type != "CAMERA" or obj.data is None:
            return OpResult(False, "set_camera_props", object_id, f"Camera '{object_id}' not found", self.revision, [], [])
        self._record_drag_undo("camera", obj.name, bool(params.get("record_undo", True)))
        if "lens" in params:
            lens_v = float(params["lens"])
            if math.isfinite(lens_v):
                obj.data.lens = max(8.0, min(250.0, lens_v))
        if "use_dof" in params and hasattr(obj.data, "dof"):
            obj.data.dof.use_dof = bool(params["use_dof"])
        if "focus_distance" in params and hasattr(obj.data, "dof"):
            fd = float(params["focus_distance"])
            if math.isfinite(fd):
                obj.data.dof.focus_distance = max(0.1, min(500.0, fd))
        if "show_passepartout" in params and hasattr(obj.data, "show_passepartout"):
            obj.data.show_passepartout = bool(params["show_passepartout"])
        if "show_composition_thirds" in params and hasattr(obj.data, "show_composition_thirds"):
            obj.data.show_composition_thirds = bool(params["show_composition_thirds"])
        if "show_safe_areas" in params and hasattr(obj.data, "show_safe_areas"):
            obj.data.show_safe_areas = bool(params["show_safe_areas"])
        if bool(params.get("set_active", False)):
            scene.camera = obj
        if "location" in params and isinstance(params["location"], (list, tuple)) and len(params["location"]) >= 3:
            lx, ly, lz = float(params["location"][0]), float(params["location"][1]), float(params["location"][2])
            if math.isfinite(lx) and math.isfinite(ly) and math.isfinite(lz):
                obj.location = Vector((lx, ly, lz))
        elif "pos" in params and _all_finite(params["pos"], 3):
            obj.location = Vector(godot_vec_to_blender(params["pos"]))

        if "rot" in params and _all_finite(params["rot"], 4):
            q_b = Quaternion(godot_quat_to_blender(params["rot"])).normalized()
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = (q_b @ Quaternion((math.cos(math.pi * 0.25), math.sin(math.pi * 0.25), 0.0, 0.0))).normalized()
        elif "rotation_quaternion" in params and _all_finite(params["rotation_quaternion"], 4):
            rq = params["rotation_quaternion"]
            obj.rotation_mode = "QUATERNION"
            obj.rotation_quaternion = Quaternion((float(rq[0]), float(rq[1]), float(rq[2]), float(rq[3]))).normalized()
        elif "rotation_euler" in params and _all_finite(params["rotation_euler"], 3):
            re_v = params["rotation_euler"]
            eul = Euler((float(re_v[0]), float(re_v[1]), float(re_v[2])), "XYZ")
            if obj.rotation_mode == "QUATERNION":
                obj.rotation_quaternion = eul.to_quaternion()
            else:
                obj.rotation_euler = eul
        elif "rotation" in params:
            rv = params["rotation"]
            if _all_finite(rv, 4):
                q_b = Quaternion(godot_quat_to_blender(rv)).normalized()
                obj.rotation_mode = "QUATERNION"
                obj.rotation_quaternion = (q_b @ Quaternion((math.cos(math.pi * 0.25), math.sin(math.pi * 0.25), 0.0, 0.0))).normalized()
            elif _all_finite(rv, 3):
                eul = Euler((float(rv[0]), float(rv[1]), float(rv[2])), "XYZ")
                if obj.rotation_mode == "QUATERNION":
                    obj.rotation_quaternion = eul.to_quaternion()
                else:
                    obj.rotation_euler = eul

        try:
            self._view_layer().update()
        except Exception:
            pass
        self.revision += 1
        return OpResult(True, "set_camera_props", obj.name, f"Updated camera '{obj.name}'", self.revision, [], [])

    def _op_shade_smooth(self, object_id: str, params: dict[str, Any]) -> OpResult:
        return self._apply_shading_mode(object_id, "shade_smooth", "smooth", params)

    def _op_shade_flat(self, object_id: str, params: dict[str, Any]) -> OpResult:
        return self._apply_shading_mode(object_id, "shade_flat", "flat", params)

    def _op_mirror_x(self, object_id: str, _params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True)
        if obj is None:
            return OpResult(False, "mirror_x", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        self._push_undo()
        existing = obj.modifiers.get("SB_MirrorX")
        if existing is not None:
            obj.modifiers.remove(existing)
            msg = f"Removed Mirror X on '{obj.name}'"
        else:
            mod = obj.modifiers.new(name="SB_MirrorX", type="MIRROR")
            mod.use_axis = (True, False, False)
            mod.use_clip = True
            msg = f"Enabled Mirror X on '{obj.name}'"
        self.revision += 1
        return OpResult(True, "mirror_x", obj.name, msg, self.revision, [obj.name], [])

    def _op_subsurf(self, object_id: str, _params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True)
        if obj is None:
            return OpResult(False, "subsurf", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        self._push_undo()
        mod = obj.modifiers.get("SB_Subsurf")
        if mod is None:
            mod = obj.modifiers.new(name="SB_Subsurf", type="SUBSURF")
            mod.levels = 1
            mod.render_levels = 2
            msg = f"Subsurf level 1 on '{obj.name}'"
        elif mod.levels < 2:
            mod.levels += 1
            msg = f"Subsurf level {mod.levels} on '{obj.name}'"
        else:
            obj.modifiers.remove(mod)
            msg = f"Removed Subsurf on '{obj.name}'"
        self.revision += 1
        return OpResult(True, "subsurf", obj.name, msg, self.revision, [obj.name], [])

    # ------------------------------------------------------------------
    # Milestone 1: Generic Modifier Stack, RNA Setter, Outliner & I/O
    # ------------------------------------------------------------------

    def _op_add_modifier(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True)
        if obj is None or not hasattr(obj, "modifiers"):
            return OpResult(False, "add_modifier", object_id, f"Object '{object_id}' not found or has no modifiers", self.revision, [], [])
        mtype = str(params.get("mod_type") or params.get("modifier_type") or ("GREASE_PENCIL_ENVELOPE" if obj.type == "GREASEPENCIL" else "SOLIDIFY")).upper()
        if obj.type == "MESH" and obj.data is not None:
            base_p = len(obj.data.polygons)
            if mtype in ("SUBSURF", "BEVEL", "SOLIDIFY", "MIRROR", "ARRAY"):
                gen_count = sum(1 for m in obj.modifiers if m.type in ("SUBSURF", "BEVEL", "SOLIDIFY", "MIRROR", "ARRAY"))
                if gen_count >= 4:
                    return OpResult(False, "add_modifier", object_id, "VR generative modifier stack cap reached", self.revision, [], [])
                if base_p > 20000:
                    return OpResult(False, "add_modifier", object_id, "VR polygon safety cap reached for generative modifier", self.revision, [], [])
                if mtype == "SUBSURF":
                    sub_mult = 1
                    for m in obj.modifiers:
                        if m.type == "SUBSURF":
                            sub_mult *= (4 ** max(1, int(getattr(m, "levels", 1))))
                        elif m.type == "SOLIDIFY":
                            sub_mult *= 2
                        elif m.type == "MIRROR":
                            sub_mult *= 2
                    if base_p * sub_mult > 20000:
                        return OpResult(False, "add_modifier", object_id, "VR Subsurf polygon cap reached", self.revision, [], [])
        self._push_undo()
        mname = str(params.get("name") or mtype.title())
        mod = obj.modifiers.new(name=mname, type=mtype)
        # Sensible visual defaults so user sees immediate effect in VR
        if mtype == "SOLIDIFY":
            mod.thickness = 0.06
        elif mtype == "BEVEL":
            mod.width = 0.04
            mod.segments = 1 if (obj.type == "MESH" and len(obj.data.polygons) > 4000) else 2
        elif mtype == "ARRAY":
            mod.count = 3
        elif mtype == "SUBSURF":
            lv = max(1, min(4, int(params.get("levels", 1))))
            base_p = len(obj.data.polygons) if (obj.type == "MESH" and obj.data) else 0
            while lv > 1 and base_p * (4 ** lv) > 45000:
                lv -= 1
            mod.levels = lv
            mod.render_levels = max(mod.levels, min(3, int(params.get("render_levels", 2))))
        elif mtype == "MIRROR":
            mod.use_axis = (True, False, False)
            mod.use_clip = True
        elif mtype == "WIREFRAME":
            mod.thickness = 0.025
        elif mtype == "REMESH":
            mod.mode = "VOXEL"
            mod.voxel_size = 0.08
        elif mtype == "DECIMATE":
            mod.ratio = 0.5
        elif mtype == "SHRINKWRAP":
            mod.wrap_method = "NEAREST_SURFACEPOINT"
            mod.offset = float(params.get("offset", 0.005))
            if params.get("target"):
                mod.target = bpy.data.objects.get(str(params["target"]))
        elif mtype == "NODES":
            if mod.node_group is None:
                nt = bpy.data.node_groups.new(f"GeoNodes_{obj.name}", "GeometryNodeTree")
                nt.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
                nt.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
                n_in = nt.nodes.new("NodeGroupInput")
                n_in.location = (-260.0, 0.0)
                n_out = nt.nodes.new("NodeGroupOutput")
                n_out.location = (260.0, 0.0)
                nt.links.new(n_in.outputs[0], n_out.inputs[0])
                mod.node_group = nt
        elif mtype == "SIMPLE_DEFORM":
            mod.deform_method = "TWIST"
            mod.angle = 0.785
        elif mtype == "BOOLEAN":
            mod.operation = str(params.get("operation", "DIFFERENCE")).upper()
            if hasattr(mod, "solver"):
                mod.solver = "FLOAT"
            if params.get("object"):
                mod.object = bpy.data.objects.get(str(params["object"]))
        elif mtype == "GREASE_PENCIL_ENVELOPE":
            mod.mode = str(params.get("mode", "SEGMENTS")).upper()
            mod.spread = int(params.get("spread", 10))
            mod.thickness = float(params.get("thickness", 1.0))
            mod.strength = float(params.get("strength", 1.0))
            mod.mat_nr = int(params.get("mat_nr", -1))
            mod.skip = int(params.get("skip", 0))
        elif mtype == "GREASE_PENCIL_NOISE":
            mod.factor = float(params.get("factor", 0.5))
        elif mtype == "GREASE_PENCIL_SUBDIV":
            mod.level = int(params.get("level", 1))
        elif mtype == "GREASE_PENCIL_ARRAY":
            mod.count = int(params.get("count", 3))
        self.revision += 1
        dirty = [obj.name] if obj.type in ("MESH", "CURVE", "SURFACE", "FONT", "META", "LATTICE") else []
        return OpResult(True, "add_modifier", obj.name, f"Added {mtype} modifier '{mod.name}'", self.revision, dirty, [])

    def _op_remove_modifier(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True)
        if obj is None or not hasattr(obj, "modifiers"):
            return OpResult(False, "remove_modifier", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        mod = obj.modifiers.get(str(params.get("modifier_name", "")))
        if mod is None:
            return OpResult(False, "remove_modifier", object_id, "Modifier not found", self.revision, [], [])
        self._push_undo()
        mname = mod.name
        obj.modifiers.remove(mod)
        self._purge_orphan_datablocks(preserve_redo_ngs=False)
        self.revision += 1
        return OpResult(True, "remove_modifier", obj.name, f"Removed modifier '{mname}'", self.revision, [obj.name], [])

    def _op_toggle_modifier(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True)
        if obj is None or not hasattr(obj, "modifiers"):
            return OpResult(False, "toggle_modifier", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        mod = obj.modifiers.get(str(params.get("modifier_name", "")))
        if mod is None:
            return OpResult(False, "toggle_modifier", object_id, "Modifier not found", self.revision, [], [])
        self._push_undo()
        mod.show_viewport = not bool(mod.show_viewport)
        self.revision += 1
        dirty = [obj.name] if obj.type in ("MESH", "CURVE", "SURFACE", "FONT", "META", "LATTICE") else []
        return OpResult(True, "toggle_modifier", obj.name, f"{'Enabled' if mod.show_viewport else 'Muted'} '{mod.name}'", self.revision, dirty, [])

    def _op_move_modifier(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True)
        if obj is None:
            return OpResult(False, "move_modifier", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        mname = str(params.get("modifier_name", ""))
        direction = str(params.get("direction", "up")).lower()
        idx = next((i for i, m in enumerate(obj.modifiers) if m.name == mname), -1)
        if idx < 0:
            return OpResult(False, "move_modifier", object_id, "Modifier not found", self.revision, [], [])
        self._push_undo()
        new_idx = max(0, min(len(obj.modifiers) - 1, idx - 1 if direction == "up" else idx + 1))
        obj.modifiers.move(idx, new_idx)
        self.revision += 1
        return OpResult(True, "move_modifier", obj.name, f"Moved '{mname}' to slot {new_idx}", self.revision, [obj.name], [])

    def _op_apply_modifier(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True)
        if obj is None or not hasattr(obj, "modifiers"):
            return OpResult(False, "apply_modifier", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        mname = str(params.get("modifier_name", ""))
        mod = obj.modifiers.get(mname)
        if mod is None:
            return OpResult(False, "apply_modifier", object_id, "Modifier not found", self.revision, [], [])

        self._push_undo()
        if obj.type != "MESH":
            with self._ctx_override(active_obj=obj, selected_objs=[obj]):
                bpy.ops.object.modifier_apply(modifier=mname)
            self.revision += 1
            return OpResult(True, "apply_modifier", obj.name, f"Applied modifier '{mname}' into '{obj.name}'", self.revision, [], [])
        # Bake evaluated depsgraph mesh directly (works cleanly in headless & timer contexts!)
        saved_states = [(m, m.show_viewport) for m in obj.modifiers]
        for m, _ in saved_states:
            m.show_viewport = (m == mod)
        try:
            self._view_layer().update()
        except Exception:
            pass
        depsgraph = bpy.context.evaluated_depsgraph_get()
        depsgraph.update()
        eval_obj = obj.evaluated_get(depsgraph)
        baked = bpy.data.meshes.new_from_object(eval_obj, preserve_all_data_layers=True, depsgraph=depsgraph)
        old_me = obj.data
        obj.data = baked
        for m, was_on in saved_states:
            if m != mod:
                m.show_viewport = was_on
        obj.modifiers.remove(mod)
        if old_me.users == 0:
            bpy.data.meshes.remove(old_me)
        self._purge_orphan_datablocks(preserve_redo_ngs=False)

        self.revision += 1
        return OpResult(True, "apply_modifier", obj.name, f"Applied modifier '{mname}' into '{obj.name}'", self.revision, [obj.name], [])

    def _op_set_rna_prop(self, object_id: str, params: dict[str, Any]) -> OpResult:
        target_kind = str(params.get("target", "modifier")).lower()
        if target_kind != "modifier":
            return self.modifier_stack_ops.op_set_struct_rna_prop(object_id, params)
        obj = self._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "set_rna_prop", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        prop_name = str(params.get("prop", ""))
        raw_val = params.get("value")
        mod = obj.modifiers.get(str(params.get("modifier_name", "")))
        if mod is None:
            return OpResult(False, "set_rna_prop", object_id, "Modifier not found", self.revision, [], [])
        self._record_drag_undo("rna", obj.name, bool(params.get("record_undo", True)))
        import rna_introspector as ri
        ok, msg = ri.apply_rna_prop_value(mod, prop_name, raw_val)
        if not ok:
            return OpResult(False, "set_rna_prop", object_id, msg, self.revision, [], [])
        obj.update_tag()
        self.revision += 1
        dirty = [obj.name] if obj.type in ("MESH", "CURVE", "SURFACE", "FONT", "META", "LATTICE") else []
        return OpResult(True, "set_rna_prop", obj.name, f"Set {prop_name} = {raw_val}", self.revision, dirty, [])

    def _op_set_visibility(self, object_id: str, params: dict[str, Any]) -> OpResult:
        if params.get("unhide_all"):
            self._push_undo()
            for o in self._scene().objects:
                o.hide_viewport = False
            self._solo_active = ""
            self.revision += 1
            return OpResult(True, "set_visibility", "", "Unhid all objects", self.revision, [], [])

        obj = self._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "set_visibility", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        self._push_undo()
        if "visible" in params:
            obj.hide_viewport = not bool(params["visible"])
        else:
            obj.hide_viewport = not bool(obj.hide_viewport)
        self.revision += 1
        return OpResult(True, "set_visibility", obj.name, f"{'Hidden' if obj.hide_viewport else 'Visible'}: '{obj.name}'", self.revision, [], [])

    def _op_solo_object(self, object_id: str, _params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "solo_object", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        self._push_undo()
        if self._solo_active == obj.name:
            restore_hidden = self._pre_solo_hidden if self._pre_solo_hidden is not None else set()
            for o in self._scene().objects:
                o.hide_viewport = o.name in restore_hidden
            self._solo_active = ""
            self._pre_solo_hidden = None
            msg = "Exited Solo mode"
        else:
            self._pre_solo_hidden = {o.name for o in self._scene().objects if o.hide_viewport}
            for o in self._scene().objects:
                o.hide_viewport = (o.name != obj.name)
            self._solo_active = obj.name
            msg = f"Soloing '{obj.name}'"
        self.revision += 1
        return OpResult(True, "solo_object", obj.name, msg, self.revision, [], [])

    def _op_rename_object(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "rename_object", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        new_name = str(params.get("new_name", "")).strip()[:48]
        if not new_name:
            return OpResult(False, "rename_object", object_id, "Empty name", self.revision, [], [])
        old_name = obj.name
        obj.name = new_name
        self.revision += 1
        return OpResult(True, "rename_object", obj.name, f"Renamed '{old_name}' -> '{obj.name}'", self.revision, [obj.name] if obj.type in ("MESH", "CURVE") else [], [old_name])

    def _op_save_blend(self, _object_id: str, params: dict[str, Any]) -> OpResult:
        return self.file_ops.op_save_blend(params, save_as=False)

    def _op_export_glb(self, _object_id: str, params: dict[str, Any]) -> OpResult:
        return self.file_ops.op_export_asset({**params, "format": "glb"})

    # ------------------------------------------------------------------
    # Milestone 3: 3D Mid-Air Curves/Tubes, 6-DoF Sculpt, Voxel Remesh, Pose & Shape Keys
    # ------------------------------------------------------------------

    def _op_add_curve_stroke(self, _object_id: str, params: dict[str, Any]) -> OpResult:
        raw_pts = params.get("points")
        if not isinstance(raw_pts, list) or len(raw_pts) < 2:
            return OpResult(False, "add_curve_stroke", "", "Need at least 2 3D points for a curve stroke", self.revision, [], [])
        try:
            raw_r = float(params.get("radius", 0.035))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "add_curve_stroke", "", "Invalid curve radius", self.revision, [], [])
        if not math.isfinite(raw_r):
            return OpResult(False, "add_curve_stroke", "", "Non-finite curve radius", self.revision, [], [])
        radius = max(0.005, min(0.5, raw_r))
        mirror_x = bool(params.get("mirror_x", False))

        pts_b: list[Vector] = []
        for p in raw_pts:
            if not isinstance(p, (list, tuple)) or len(p) != 3:
                return OpResult(False, "add_curve_stroke", "", "Invalid curve point coordinates", self.revision, [], [])
            try:
                coords = (float(p[0]), float(p[1]), float(p[2]))
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "add_curve_stroke", "", "Invalid curve point float", self.revision, [], [])
            if not all(math.isfinite(c) for c in coords):
                return OpResult(False, "add_curve_stroke", "", "Non-finite curve point coordinates", self.revision, [], [])
            pts_b.append(Vector(godot_vec_to_blender(coords)))
        if len(pts_b) < 2:
            return OpResult(False, "add_curve_stroke", "", "Invalid curve points", self.revision, [], [])
        self._push_undo()

        # Center curve around its midpoint (or X=0 if mirrored) so transforms feel clean
        centroid = sum(pts_b, Vector((0.0, 0.0, 0.0))) / float(len(pts_b))
        if mirror_x:
            centroid.x = 0.0

        curve_data = bpy.data.curves.new(name="TubeStroke", type="CURVE")
        curve_data.dimensions = "3D"
        curve_data.bevel_depth = radius
        curve_data.bevel_resolution = 4
        curve_data.use_fill_caps = True
        curve_data.resolution_u = 8

        spline = curve_data.splines.new(type="NURBS")
        spline.points.add(len(pts_b) - 1)
        for i, pt in enumerate(pts_b):
            local_p = pt - centroid
            spline.points[i].co = (local_p.x, local_p.y, local_p.z, 1.0)
        spline.use_endpoint_u = True
        spline.order_u = min(4, len(pts_b))

        obj = bpy.data.objects.new("TubeStroke", curve_data)
        self._scene().collection.objects.link(obj)
        obj.rotation_mode = "QUATERNION"
        obj.location = centroid
        self._ensure_material(obj)

        if mirror_x:
            mod = obj.modifiers.new(name="SB_MirrorX", type="MIRROR")
            mod.use_axis = (True, False, False)
            mod.use_clip = True

        self.revision += 1
        return OpResult(True, "add_curve_stroke", obj.name, f"Created 3D curve tube '{obj.name}' ({len(pts_b)} pts)", self.revision, [obj.name], [])

    def _op_voxel_remesh(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "voxel_remesh", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])

        try:
            raw_vs = float(params.get("voxel_size", 0.06))
        except (TypeError, ValueError):
            return OpResult(False, "voxel_remesh", object_id, "Invalid voxel_size parameter", self.revision, [], [])
        if not math.isfinite(raw_vs) or raw_vs <= 0.0:
            return OpResult(False, "voxel_remesh", object_id, f"voxel_size must be > 0 (got {raw_vs})", self.revision, [], [])

        voxel_size = max(0.02, min(0.5, raw_vs))
        bbox = list(getattr(obj, "bound_box", []))
        if bbox:
            xs = [float(v[0]) for v in bbox]
            ys = [float(v[1]) for v in bbox]
            zs = [float(v[2]) for v in bbox]
            lx = max(0.01, max(xs) - min(xs))
            ly = max(0.01, max(ys) - min(ys))
            lz = max(0.01, max(zs) - min(zs))
            approx_area = 2.0 * (lx * ly + ly * lz + lx * lz)
            voxel_size = max(voxel_size, min(0.5, math.sqrt(approx_area / 35000.0)))

        # Apply via temporary REMESH modifier baked through evaluated depsgraph
        # (100% immune to Blender UI/mode context restrictions in timers & --background!)
        mod = obj.modifiers.new(name="SB_TempVoxelRemesh", type="REMESH")
        mod.mode = "VOXEL"
        mod.voxel_size = voxel_size
        try:
            adapt = float(params.get("adaptivity", 0.0))
            if math.isfinite(adapt):
                mod.adaptivity = max(0.0, min(1.0, adapt))
        except (TypeError, ValueError):
            pass
        mod.use_smooth_shade = True

        depsgraph = bpy.context.evaluated_depsgraph_get()
        eval_obj = obj.evaluated_get(depsgraph)
        remeshed = bpy.data.meshes.new_from_object(eval_obj)
        obj.modifiers.remove(mod)
        if len(remeshed.polygons) > 65000:
            bpy.data.meshes.remove(remeshed)
            return OpResult(
                False,
                "voxel_remesh",
                obj.name,
                f"Voxel remesh exceeded VR polygon safety limit ({len(remeshed.polygons)} quads)",
                self.revision,
                [],
                [],
            )

        self._push_undo()
        old_me = obj.data
        obj.data = remeshed
        if old_me.users == 0:
            bpy.data.meshes.remove(old_me)

        self.revision += 1
        return OpResult(
            True,
            "voxel_remesh",
            obj.name,
            f"Voxel Remeshed '{obj.name}' (size={voxel_size:.3f}m, {len(obj.data.polygons)} quads)",
            self.revision,
            [obj.name],
            [],
        )

    def _op_pose_bone(self, object_id: str, params: dict[str, Any]) -> OpResult:
        arm_name = object_id or str(params.get("armature_name", ""))
        arm_obj = bpy.data.objects.get(arm_name) if arm_name else None
        if arm_obj is None or arm_obj.type != "ARMATURE":
            arms = [o for o in self._scene().objects if o.type == "ARMATURE"]
            arm_obj = arms[0] if arms else None
        if arm_obj is None:
            return OpResult(False, "pose_bone", object_id, "No AvatarRig armature in scene", self.revision, [], [])

        bone_name = str(params.get("bone_name", ""))
        pb = arm_obj.pose.bones.get(bone_name)
        if pb is None:
            return OpResult(False, "pose_bone", arm_obj.name, f"Bone '{bone_name}' not found", self.revision, [], [])

        pb.rotation_mode = "QUATERNION"
        if "delta_rot" in params and len(params["delta_rot"]) == 4:
            dq = Quaternion(godot_quat_to_blender(params["delta_rot"])).normalized()
            pb.rotation_quaternion = (dq @ pb.rotation_quaternion).normalized()
        elif "rot" in params and len(params["rot"]) == 4:
            pb.rotation_quaternion = Quaternion(godot_quat_to_blender(params["rot"])).normalized()

        if "delta_pos" in params and len(params["delta_pos"]) == 3:
            pb.location += Vector(godot_vec_to_blender(params["delta_pos"]))

        if params.get("insert_keyframe", False):
            frame = int(params.get("frame", self._scene().frame_current))
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
            pb.keyframe_insert(data_path="location", frame=frame)

        self._view_layer().update()
        self.revision += 1
        dirty_meshes = self._find_armature_dependents(arm_obj.name)
        return OpResult(True, "pose_bone", arm_obj.name, f"Posed bone '{bone_name}'", self.revision, dirty_meshes, [])

    def _op_reset_pose(self, object_id: str, _params: dict[str, Any]) -> OpResult:
        arm_obj = bpy.data.objects.get(object_id) if object_id else None
        if arm_obj is None or arm_obj.type != "ARMATURE":
            arms = [o for o in self._scene().objects if o.type == "ARMATURE"]
            arm_obj = arms[0] if arms else None
        if arm_obj is None:
            return OpResult(False, "reset_pose", object_id, "No armature in scene", self.revision, [], [])

        for pb in arm_obj.pose.bones:
            pb.location = Vector((0.0, 0.0, 0.0))
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
            pb.scale = Vector((1.0, 1.0, 1.0))

        self._view_layer().update()
        self.revision += 1
        return OpResult(True, "reset_pose", arm_obj.name, f"Reset pose on '{arm_obj.name}'", self.revision, self._find_armature_dependents(arm_obj.name), [])

    def _op_add_shape_key(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None:
            return OpResult(False, "add_shape_key", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        self._push_undo()
        if getattr(obj.data, "shape_keys", None) is None:
            obj.shape_key_add(name="Basis", from_mix=False)
        key_name = str(params.get("name", f"Key_{len(obj.data.shape_keys.key_blocks)}"))
        kb = obj.shape_key_add(name=key_name, from_mix=False)
        kb.value = float(params.get("value", 1.0))
        obj.active_shape_key_index = len(obj.data.shape_keys.key_blocks) - 1
        self.revision += 1
        return OpResult(True, "add_shape_key", obj.name, f"Added Shape Key '{kb.name}' on '{obj.name}'", self.revision, [obj.name], [])

    def _op_set_shape_key(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None or getattr(obj.data, "shape_keys", None) is None:
            return OpResult(False, "set_shape_key", object_id, "No shape keys on object", self.revision, [], [])
        key_name = str(params.get("name", ""))
        kb = obj.data.shape_keys.key_blocks.get(key_name)
        if kb is None:
            return OpResult(False, "set_shape_key", object_id, f"Shape key '{key_name}' not found", self.revision, [], [])
        self._record_drag_undo("shape_key", f"{obj.name}:{key_name}", bool(params.get("record_undo", True)))
        kb.value = max(0.0, min(1.0, float(params.get("value", 0.0))))
        self.revision += 1
        return OpResult(True, "set_shape_key", obj.name, f"Shape Key '{kb.name}' = {kb.value:.2f}", self.revision, [obj.name], [])

    # ------------------------------------------------------------------
    # Materials, Cameras, Lights, Avatar Rig, & Still Render
    # ------------------------------------------------------------------

    def _op_set_material(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True)
        if obj is None:
            return OpResult(False, "set_material", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        self._record_drag_undo("material", obj.name, bool(params.get("record_undo", True)))
        if "slot_index" in params and obj.data.materials:
            sidx = max(0, min(len(obj.data.materials) - 1, int(params["slot_index"])))
            obj.active_material_index = sidx
        mat = self._ensure_material(obj)
        self._apply_material_props(
            mat, color=params.get("color"), metallic=params.get("metallic"),
            roughness=params.get("roughness"), emission_strength=params.get("emission"),
            transmission=params.get("transmission"),
            texture_type=params.get("texture_type"), texture_scale=params.get("texture_scale"),
            image_path=params.get("image_path"),
        )
        self.revision += 1
        return OpResult(True, "set_material", obj.name, f"Updated material on '{obj.name}'", self.revision, [obj.name], [])

    def _op_add_material_slot(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True)
        if obj is None or obj.data is None:
            return OpResult(False, "add_material_slot", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        self._push_undo()
        slot_num = len(obj.data.materials) + 1
        mat_name = str(params.get("name") or f"Mat_{obj.name}_{slot_num}")
        mat = bpy.data.materials.new(name=mat_name)
        if getattr(mat, "node_tree", None) is None and hasattr(mat, "use_nodes"):
            mat.use_nodes = True
        color = params.get("color") or [0.78, 0.82, 0.88, 1.0]
        self._apply_material_props(mat, color=color, roughness=0.45, metallic=0.05, emission_strength=0.0, texture_type="solid", texture_scale=5.0)
        obj.data.materials.append(mat)
        obj.active_material_index = len(obj.data.materials) - 1
        self.revision += 1
        return OpResult(True, "add_material_slot", obj.name, f"Added material slot '{mat.name}' (#{obj.active_material_index + 1})", self.revision, [obj.name], [])

    def _op_remove_material_slot(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True)
        if obj is None or obj.data is None or len(obj.data.materials) <= 1:
            return OpResult(False, "remove_material_slot", object_id, "Cannot remove last material slot", self.revision, [], [])
        self._push_undo()
        idx = int(params.get("slot_index", obj.active_material_index))
        idx = max(0, min(len(obj.data.materials) - 1, idx))
        obj.data.materials.pop(index=idx)
        obj.active_material_index = max(0, min(len(obj.data.materials) - 1, idx - 1))
        self._purge_orphan_datablocks(preserve_redo_ngs=False)
        self.revision += 1
        return OpResult(True, "remove_material_slot", obj.name, f"Removed material slot #{idx + 1}", self.revision, [obj.name], [])

    def _op_set_active_material_slot(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_curve=True)
        if obj is None or obj.data is None or not obj.data.materials:
            return OpResult(False, "set_active_material_slot", object_id, f"Object '{object_id}' has no material slots", self.revision, [], [])
        idx = max(0, min(len(obj.data.materials) - 1, int(params.get("slot_index", 0))))
        obj.active_material_index = idx
        self.revision += 1
        return OpResult(True, "set_active_material_slot", obj.name, f"Active material slot -> #{idx + 1}", self.revision, [obj.name], [])

    def _op_assign_material_slot(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH" or not obj.data.materials:
            return OpResult(False, "assign_material_slot", object_id, f"Mesh '{object_id}' has no material slots", self.revision, [], [])
        self._push_undo()
        idx = max(0, min(len(obj.data.materials) - 1, int(params.get("slot_index", obj.active_material_index))))
        obj.active_material_index = idx
        sel_faces = self._selection_store.get(obj.name, {}).get("faces", set())
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bm.faces.ensure_lookup_table()
            targets = [bm.faces[fi] for fi in sel_faces if 0 <= fi < len(bm.faces)] if sel_faces else list(bm.faces)
            for f in targets:
                f.material_index = idx
            bm.to_mesh(obj.data)
            obj.data.update()
            n_assigned = len(targets)
        finally:
            bm.free()
        self.revision += 1
        return OpResult(True, "assign_material_slot", obj.name, f"Assigned slot #{idx + 1} to {n_assigned} face(s)", self.revision, [obj.name], [])

    def _op_place_camera(self, _object_id: str, params: dict[str, Any]) -> OpResult:
        scene = self._scene()
        cam_name = str(params.get("name", "RenderCamera"))
        cam_obj = bpy.data.objects.get(cam_name)
        if cam_obj is None or cam_obj.type != "CAMERA":
            cam_data = bpy.data.cameras.new(cam_name)
            cam_obj = bpy.data.objects.new(cam_name, cam_data)
            scene.collection.objects.link(cam_obj)
        elif cam_obj.name not in scene.objects:
            scene.collection.objects.link(cam_obj)

        cam_obj.rotation_mode = "QUATERNION"
        cam_obj.location = Vector(godot_vec_to_blender(params.get("pos", [0.0, 1.6, 2.8])))
        q_b = Quaternion(godot_quat_to_blender(params.get("rot", [0.0, 0.0, 0.0, 1.0]))).normalized()
        cam_obj.rotation_quaternion = (q_b @ Quaternion((math.cos(math.pi * 0.25), math.sin(math.pi * 0.25), 0.0, 0.0))).normalized()
        if "lens" in params:
            cam_obj.data.lens = max(12.0, min(200.0, float(params["lens"])))
        scene.camera = cam_obj
        self.revision += 1
        return OpResult(True, "place_camera", cam_obj.name, f"Placed active camera '{cam_obj.name}'", self.revision, [], [])

    def _op_add_light(self, _object_id: str, params: dict[str, Any]) -> OpResult:
        pos_g = params.get("pos", [1.5, 2.4, 1.5])
        if not _all_finite(pos_g, 3):
            return OpResult(False, "add_light", "", "Invalid non-finite light 'pos'", self.revision, [], [])
        self._push_undo()
        scene = self._scene()
        ltype = str(params.get("light_type", "POINT")).upper()
        if ltype not in ("POINT", "AREA", "SPOT", "SUN"):
            ltype = "POINT"
        lname = str(params.get("name", f"Light_{ltype.capitalize()}"))
        ldata = bpy.data.lights.new(name=lname, type=ltype)
        ldata.energy = max(0.0, min(100000.0, _finite_float(params.get("energy", 120.0 if ltype != "SUN" else 3.0), 120.0)))
        col = params.get("color", [1.0, 0.96, 0.90])
        if isinstance(col, list) and len(col) >= 3:
            ldata.color = (max(0.0, min(1.0, _finite_float(col[0], 1.0))), max(0.0, min(1.0, _finite_float(col[1], 0.96))), max(0.0, min(1.0, _finite_float(col[2], 0.9))))
        if ltype == "AREA" and hasattr(ldata, "size"):
            ldata.size = max(0.01, min(50.0, _finite_float(params.get("size", 1.2), 1.2)))
        lobj = bpy.data.objects.new(name=lname, object_data=ldata)
        scene.collection.objects.link(lobj)
        lobj.rotation_mode = "QUATERNION"
        lobj.location = Vector(godot_vec_to_blender(pos_g))
        if "rot" in params and len(params["rot"]) == 4:
            q_b = Quaternion(godot_quat_to_blender(params["rot"])).normalized()
            lobj.rotation_quaternion = (q_b @ Quaternion((math.cos(math.pi * 0.25), math.sin(math.pi * 0.25), 0.0, 0.0))).normalized()
        self.revision += 1
        return OpResult(True, "add_light", lobj.name, f"Added {ltype} light '{lobj.name}'", self.revision, [], [])

    def _op_add_armature(self, _object_id: str, params: dict[str, Any]) -> OpResult:
        pos_g = params.get("pos", [0.0, 0.0, 0.0])
        if not _all_finite(pos_g, 3):
            return OpResult(False, "add_armature", "", "Invalid non-finite 'pos' parameter", self.revision, [], [])
        try:
            raw_h = float(params.get("height", 1.72))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "add_armature", "", "Invalid armature 'height' parameter", self.revision, [], [])
        if not math.isfinite(raw_h):
            return OpResult(False, "add_armature", "", "Non-finite armature 'height' parameter", self.revision, [], [])
        self._push_undo()
        scene = self._scene()
        preset = str(params.get("preset", "humanoid")).lower().strip()
        default_name = "Armature" if preset == "single_bone" else "AvatarRig"
        arm_name = str(params.get("name", default_name))
        s = max(0.4, min(4.0, raw_h)) / 1.72

        arm_data = bpy.data.armatures.new(arm_name)
        arm_obj = bpy.data.objects.new(arm_name, arm_data)
        scene.collection.objects.link(arm_obj)
        arm_obj.location = Vector(godot_vec_to_blender(pos_g))

        vl = self._view_layer()
        vl.objects.active = arm_obj
        for o in scene.objects:
            try:
                o.select_set(o == arm_obj)
            except Exception:
                pass

        if preset == "single_bone":
            bone_len = max(0.15, min(2.0, float(params.get("length", 0.60))))
            bone_specs = [
                ("Bone", None, (0.0, 0.0, 0.0), (0.0, 0.0, bone_len)),
            ]
        elif preset == "ik_chain":
            bone_specs = [
                ("UpperBone", None, (0.0, 0.0, 0.0), (0.0, 0.0, 0.5 * s)),
                ("LowerBone", "UpperBone", (0.0, 0.0, 0.5 * s), (0.0, 0.0, 1.0 * s)),
                ("IK_Control", None, (0.25 * s, 0.0, 1.0 * s), (0.25 * s, 0.0, 1.2 * s)),
            ]
        else:
            bone_specs = [
                ("Hips", None, (0.0, 0.0, 0.92 * s), (0.0, 0.0, 1.06 * s)),
                ("Spine", "Hips", (0.0, 0.0, 1.06 * s), (0.0, 0.0, 1.24 * s)),
                ("Chest", "Spine", (0.0, 0.0, 1.24 * s), (0.0, 0.0, 1.44 * s)),
                ("Neck", "Chest", (0.0, 0.0, 1.44 * s), (0.0, 0.0, 1.54 * s)),
                ("Head", "Neck", (0.0, 0.0, 1.54 * s), (0.0, 0.0, 1.72 * s)),
                ("Shoulder.L", "Chest", (0.04 * s, 0.0, 1.42 * s), (0.18 * s, 0.0, 1.42 * s)),
                ("UpperArm.L", "Shoulder.L", (0.18 * s, 0.0, 1.42 * s), (0.46 * s, 0.0, 1.40 * s)),
                ("Forearm.L", "UpperArm.L", (0.46 * s, 0.0, 1.40 * s), (0.72 * s, 0.0, 1.38 * s)),
                ("Hand.L", "Forearm.L", (0.72 * s, 0.0, 1.38 * s), (0.84 * s, 0.0, 1.38 * s)),
                ("Shoulder.R", "Chest", (-0.04 * s, 0.0, 1.42 * s), (-0.18 * s, 0.0, 1.42 * s)),
                ("UpperArm.R", "Shoulder.R", (-0.18 * s, 0.0, 1.42 * s), (-0.46 * s, 0.0, 1.40 * s)),
                ("Forearm.R", "UpperArm.R", (-0.46 * s, 0.0, 1.40 * s), (-0.72 * s, 0.0, 1.38 * s)),
                ("Hand.R", "Forearm.R", (-0.72 * s, 0.0, 1.38 * s), (-0.84 * s, 0.0, 1.38 * s)),
                ("Thigh.L", "Hips", (0.10 * s, 0.0, 0.90 * s), (0.10 * s, 0.0, 0.48 * s)),
                ("Shin.L", "Thigh.L", (0.10 * s, 0.0, 0.48 * s), (0.10 * s, 0.0, 0.08 * s)),
                ("Foot.L", "Shin.L", (0.10 * s, 0.0, 0.08 * s), (0.10 * s, -0.18 * s, 0.0)),
                ("Thigh.R", "Hips", (-0.10 * s, 0.0, 0.90 * s), (-0.10 * s, 0.0, 0.48 * s)),
                ("Shin.R", "Thigh.R", (-0.10 * s, 0.0, 0.48 * s), (-0.10 * s, 0.0, 0.08 * s)),
                ("Foot.R", "Shin.R", (-0.10 * s, 0.0, 0.08 * s), (-0.10 * s, -0.18 * s, 0.0)),
                ("IK_Control.L", None, (0.72 * s, -0.10 * s, 1.38 * s), (0.86 * s, -0.10 * s, 1.38 * s)),
            ]
        try:
            with self._ctx_override(active_obj=arm_obj, selected_objs=[arm_obj]):
                bpy.ops.object.mode_set(mode="EDIT")
                created: dict[str, Any] = {}
                for bname, pname, hco, tco in bone_specs:
                    eb = arm_data.edit_bones.new(bname)
                    eb.head = Vector(hco)
                    eb.tail = Vector(tco)
                    if pname and pname in created:
                        eb.parent = created[pname]
                        eb.use_connect = (eb.head - created[pname].tail).length < 0.01
                    created[bname] = eb
        finally:
            try:
                with self._ctx_override(active_obj=arm_obj, selected_objs=[arm_obj]):
                    bpy.ops.object.mode_set(mode="OBJECT")
            except Exception:
                pass
            vl.objects.active = arm_obj
            self._view_layer().update()

        self.rig_ops._get_sel_state(arm_obj)
        self.revision += 1
        msg = f"Added Single Bone Armature '{arm_obj.name}'" if preset == "single_bone" else f"Added {len(bone_specs)}-bone rig '{arm_obj.name}'"
        return OpResult(True, "add_armature", arm_obj.name, msg, self.revision, [], [])

    def _op_select_objects(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Mirror VR/Desktop multi-object selection set directly onto Blender scene.objects."""
        scene = self._scene()
        vl = self._view_layer()
        sel_ids = params.get("selected_objects")
        sel_set: set[str] = set()
        if isinstance(sel_ids, list):
            for sid in sel_ids:
                s = str(sid).strip()
                if s:
                    sel_set.add(s)
        if object_id:
            sel_set.add(object_id)

        act_obj = bpy.data.objects.get(object_id) if object_id else None
        if act_obj is None and sel_set:
            act_obj = bpy.data.objects.get(sorted(sel_set)[0])

        # Reconcile explicit mode override against newly selected active object (P1-06 / VRS-04)
        keep_pose = (
            act_obj is not None
            and act_obj.type == "ARMATURE"
            and (self._explicit_mode_override == "POSE" or getattr(act_obj, "mode", "") == "POSE")
        )
        if self._explicit_mode_override and (act_obj is None or not self._is_mode_compatible_with_obj(self._explicit_mode_override, act_obj)):
            self._explicit_mode_override = ""

        try:
            prev_act = vl.objects.active
            if prev_act is not None and getattr(prev_act, "mode", "OBJECT") != "OBJECT":
                should_exit = (
                    (prev_act != act_obj and not (keep_pose and act_obj == prev_act))
                    or (act_obj is None)
                    or (not self._edit_mode_objects and not self._explicit_mode_override)
                )
                if should_exit:
                    with self._ctx_override(active_obj=prev_act, selected_objs=[prev_act]):
                        bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass

        for o in scene.objects:
            try:
                o.select_set(o.name in sel_set)
            except Exception:
                pass
        try:
            vl.objects.active = act_obj
            vl.update()
        except Exception:
            pass
        return OpResult(
            True,
            "select_objects",
            act_obj.name if act_obj is not None else "",
            f"Selected {len(sel_set)} object(s)" if sel_set else "Cleared selection",
            self.revision,
            [],
            [],
        )

    def _op_parent_to_armature(self, object_id: str, params: dict[str, Any]) -> OpResult:
        scene = self._scene()
        vl = self._view_layer()

        # Gather ALL candidate meshes + target Armature regardless of VR selection order!
        sel_param = params.get("selected_objects") or params.get("object_ids")
        cand_names: list[str] = []
        if isinstance(sel_param, list):
            for nm in sel_param:
                sn = str(nm).strip()
                if sn and sn not in cand_names:
                    cand_names.append(sn)
        if object_id and object_id not in cand_names:
            cand_names.append(object_id)
        for o in scene.objects:
            try:
                if o.select_get() and o.name not in cand_names:
                    cand_names.append(o.name)
            except Exception:
                pass

        arm_name = str(params.get("armature_name") or params.get("armature_id") or "").strip()
        arm_obj = bpy.data.objects.get(arm_name) if arm_name else None
        mesh_objs: list[Any] = []

        req_mesh = str(params.get("mesh_id") or "").strip()
        if req_mesh:
            mo = bpy.data.objects.get(req_mesh)
            if mo is not None and mo.type == "MESH":
                mesh_objs.append(mo)

        for cname in cand_names:
            co = bpy.data.objects.get(cname)
            if co is None or co.name not in scene.objects:
                continue
            if co.type == "ARMATURE" and arm_obj is None:
                arm_obj = co
            elif co.type == "MESH" and co not in mesh_objs:
                mesh_objs.append(co)

        if arm_obj is None or arm_obj.type != "ARMATURE":
            arms = [o for o in scene.objects if o.type == "ARMATURE" and not o.hide_viewport]
            arm_obj = arms[0] if arms else None
        if arm_obj is None:
            return OpResult(False, "parent_to_armature", object_id, "No Armature in scene to bind", self.revision, [], [])

        if not mesh_objs:
            meshes = [o for o in scene.objects if o.type == "MESH" and not o.hide_viewport]
            if meshes:
                mesh_objs.append(meshes[0])
        if not mesh_objs:
            return OpResult(False, "parent_to_armature", object_id, "No target Mesh found to bind to Armature", self.revision, [], [])

        bind_mode = str(params.get("bind_mode", "auto_weights")).lower()
        orig_active = bpy.data.objects.get(object_id) if object_id else vl.objects.active
        self._push_undo()

        # Ensure OBJECT mode, select all target MESH objects + Armature, and pin Armature as ACTIVE!
        try:
            if vl.objects.active is not None and getattr(vl.objects.active, "mode", "OBJECT") != "OBJECT":
                with self._ctx_override(active_obj=vl.objects.active, selected_objs=[vl.objects.active]):
                    bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            pass
        self._edit_mode_objects.clear()

        for o in scene.objects:
            try:
                o.select_set(False)
            except Exception:
                pass
        for mo in mesh_objs:
            try:
                mo.select_set(True)
            except Exception:
                pass
        try:
            arm_obj.select_set(True)
            vl.objects.active = arm_obj
            vl.update()
        except Exception:
            pass

        # 1. Try Blender's native Ctrl+P -> Armature Deform With Automatic Weights first!
        native_ok = False
        try:
            ptype = "ARMATURE_NAME" if bind_mode == "empty_groups" else "ARMATURE_AUTO"
            with self._ctx_override(active_obj=arm_obj, selected_objs=[*mesh_objs, arm_obj]):
                res_set = bpy.ops.object.parent_set(type=ptype, keep_transform=True)
            native_ok = ("FINISHED" in res_set)
        except Exception:
            native_ok = False

        # 2. Verify every bound mesh has an Armature modifier linked to arm_obj and valid non-zero weights
        #    (falls back seamlessly to smooth inverse-distance weights if bone heat solver declined!).
        bone_segs = [
            (b.name, arm_obj.matrix_world @ b.head_local, arm_obj.matrix_world @ b.tail_local)
            for b in arm_obj.data.bones
            if getattr(b, "use_deform", True)
        ]
        bound_names: list[str] = []
        for obj in mesh_objs:
            mw_keep = obj.matrix_world.copy()
            has_arm_mod = any(m.type == "ARMATURE" and m.object == arm_obj for m in obj.modifiers)
            if not has_arm_mod:
                mod = obj.modifiers.get("SB_Armature") or obj.modifiers.new(name="SB_Armature", type="ARMATURE")
                mod.object = arm_obj
            if obj.parent != arm_obj:
                obj.parent = arm_obj
                obj.parent_type = "OBJECT"
                obj.parent_bone = ""
                obj.matrix_parent_inverse = arm_obj.matrix_world.inverted_safe()
                obj.matrix_world = mw_keep
            vl.update()

            for bname, _, _ in bone_segs:
                if bname not in obj.vertex_groups:
                    obj.vertex_groups.new(name=bname)

            if bind_mode != "empty_groups" and bone_segs:
                # Check whether native ARMATURE_AUTO actually assigned weights to vertices
                weighted_verts = 0
                for v in obj.data.vertices:
                    if any(g.weight > 1e-4 for g in v.groups):
                        weighted_verts += 1
                if (not native_ok) or weighted_verts == 0:
                    for v in obj.data.vertices:
                        vw = obj.matrix_world @ v.co
                        dists: list[tuple[float, str]] = []
                        for bname, hb, tb in bone_segs:
                            ab = tb - hb
                            l2 = ab.length_squared
                            t_proj = max(0.0, min(1.0, (vw - hb).dot(ab) / l2)) if l2 > 1e-8 else 0.0
                            closest = hb + ab * t_proj
                            dists.append(((vw - closest).length, bname))
                        dists.sort(key=lambda x: x[0])
                        top = dists[:2]
                        raw_w = [(1.0 / (d * d + 0.0025), bn) for d, bn in top]
                        w_sum = sum(w for w, _ in raw_w)
                        for w, bn in raw_w:
                            obj.vertex_groups[bn].add([v.index], w / max(1e-6, w_sum), "REPLACE")
            bound_names.append(obj.name)

        # Transition cleanly into POSE Mode with arm_obj active so bound meshes deform live via depsgraph!
        self._edit_mode_objects.discard(arm_obj.name)
        self._explicit_mode_override = "POSE"
        try:
            for o in scene.objects:
                o.select_set(o == arm_obj)
            vl.objects.active = arm_obj
            with self._ctx_override(active_obj=arm_obj, selected_objs=[arm_obj]):
                bpy.ops.object.mode_set(mode="POSE")
            vl.update()
            bpy.context.evaluated_depsgraph_get().update()
        except Exception:
            pass

        self.revision += 1
        label_str = ", ".join(bound_names)
        return OpResult(
            True,
            "parent_to_armature",
            arm_obj.name,
            f"Bound {label_str} -> '{arm_obj.name}' ({bind_mode}) — Pose Mode active",
            self.revision,
            bound_names,
            [],
            topology_objects=bound_names,
        )

    def _op_render_still(self, _object_id: str, params: dict[str, Any]) -> OpResult:
        scene = self._scene()
        if scene.camera is None:
            self._op_place_camera("", {"name": "RenderCamera", "pos": params.get("cam_pos", [0.0, 1.6, 2.8]), "rot": params.get("cam_rot", [0.0, 0.0, 0.0, 1.0]), "lens": 35.0})
        if not any(o.type == "LIGHT" for o in scene.objects):
            self._op_add_light("", {"light_type": "SUN", "name": "StudioSun", "pos": [2.0, 4.0, 2.0], "energy": 3.5})

        os.makedirs(RENDERS_DIR, exist_ok=True)
        out_path = os.path.join(RENDERS_DIR, f"spatialblend_{time.strftime('%Y%m%d_%H%M%S')}.png")

        req_engine = str(params.get("engine", "EEVEE")).upper()
        if req_engine == "CYCLES":
            scene.render.engine = "CYCLES"
            if hasattr(scene, "cycles"):
                scene.cycles.samples = int(params.get("samples", 24))
        else:
            scene.render.engine = "BLENDER_EEVEE"

        scene.render.resolution_x = max(256, min(1920, int(params.get("width", 640))))
        scene.render.resolution_y = max(256, min(1080, int(params.get("height", 360))))
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = out_path
        with self._ctx_override():
            bpy.ops.render.render(write_still=True)

        png_b64 = ""
        extra_bins: list[bytes] = []
        if os.path.isfile(out_path):
            with open(out_path, "rb") as f:
                raw_png = f.read()
            png_b64 = base64.b64encode(raw_png).decode("ascii")
            try:
                from uv_paint_ops import SBTX_ENC_PNG, SBTX_FLAG_RENDER_RESULT, compute_asset_hash, pack_sbtx_packet
                extra_bins.append(
                    pack_sbtx_packet(
                        flags=SBTX_FLAG_RENDER_RESULT,
                        encoding=SBTX_ENC_PNG,
                        asset_hash=compute_asset_hash(out_path),
                        rect_x=0,
                        rect_y=0,
                        rect_w=int(scene.render.resolution_x),
                        rect_h=int(scene.render.resolution_y),
                        payload=raw_png,
                    )
                )
            except Exception as exc:
                logger.error("Failed to pack render_still SBTX packet for '%s': %s", out_path, exc)
                return OpResult(
                    False,
                    "render_still",
                    scene.camera.name if scene.camera else "",
                    f"Rendered still to {out_path}, but SBTX packing failed: {exc}",
                    self.revision,
                    [],
                    [],
                )

        return OpResult(
            True, "render_still", scene.camera.name if scene.camera else "", f"Rendered still to {out_path}", self.revision, [], [],
            extra_events=[{"type": "render_result", "ok": True, "path": out_path, "width": scene.render.resolution_x, "height": scene.render.resolution_y, "png_base64": png_b64}],
            extra_binary_packets=extra_bins,
        )

    def _collect_undo_topology_objects(self) -> list[str]:
        topo_objs = [
            n for n in sorted(self._edit_mode_objects)
            if bpy.data.objects.get(n) is not None and bpy.data.objects[n].type == "MESH"
        ]
        if self._explicit_mode_override == "WEIGHT_PAINT":
            vl = self._view_layer()
            act = vl.objects.active if vl is not None else None
            if act is not None and act.type == "MESH" and act.name not in topo_objs:
                topo_objs.append(act.name)
            for m in self._get_mesh_objects():
                if m.type == "MESH" and len(m.vertex_groups) > 0 and m.name not in topo_objs:
                    topo_objs.append(m.name)
        return topo_objs

    def _collect_undo_extra_events(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        vl = self._view_layer()
        act = vl.objects.active if vl is not None else None
        if act is not None and act.type == "MESH" and act.data.uv_layers.active is not None:
            events.append(self.uv_paint._build_uv_layout_event(act))
        else:
            for mo in self._get_mesh_objects():
                if mo.type == "MESH" and mo.data is not None and mo.data.uv_layers.active is not None:
                    events.append(self.uv_paint._build_uv_layout_event(mo))
                    break

        events.append(self.anim_ops.build_timeline_state())

        seen_trees: set[tuple[str, str]] = set()
        tree_keys: list[tuple[str, str]] = []
        for key in sorted(getattr(self.node_ops, "_unpacked_trees", ())):
            kind, _, owner_id = str(key).partition("::")
            tree_keys.append((kind, owner_id))
        for kind, owner_id in getattr(self, "_last_restore_dirty_node_trees", ()):
            tree_keys.append((str(kind), str(owner_id)))
        for kind, owner_id in tree_keys:
            if (kind, owner_id) in seen_trees:
                continue
            seen_trees.add((kind, owner_id))
            obj, nt, _ = self.node_ops._resolve_node_tree(
                "" if kind == "COMPOSITOR" else owner_id, kind, create_if_missing=False
            )
            if nt is not None:
                events.append(self.node_ops.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False))
            else:
                events.append({
                    "type": "node_tree_state",
                    "object_id": "" if kind == "COMPOSITOR" else owner_id,
                    "tree_kind": kind,
                    "tree_name": "",
                    "use_nodes": False,
                    "packed": False,
                    "nodes": [],
                    "links": [],
                    "catalog": [],
                })

        anim_targets: list[Any] = []
        seen_objs: set[str] = set()
        last_anim_changed = getattr(self, "_last_restore_anim_changed", set())
        if act is not None and (
            getattr(act, "animation_data", None) is not None
            or act.name in last_anim_changed
        ):
            anim_targets.append(act)
            seen_objs.add(act.name)
        for oname in sorted(last_anim_changed):
            if oname in seen_objs:
                continue
            obj = self._find_object(oname, allow_any=True)
            if obj is not None:
                anim_targets.append(obj)
                seen_objs.add(oname)
        for obj in anim_targets:
            events.append(self.anim_ops._build_fcurve_state(obj))
            events.append(self.anim_ops._build_nla_state(obj))
            events.append(self.anim_ops._build_driver_state(obj))
        return events

    def _op_undo(self, _object_id: str, _params: dict[str, Any]) -> OpResult:
        if not self._undo_stack:
            return OpResult(False, "undo", "", "Nothing to undo", self.revision, [], [])
        popped = self._undo_stack.pop()
        self._redo_stack.append(self._capture_snapshot())
        removed = self._restore_snapshot(popped)
        self._free_snapshot(popped)
        self.revision += 1
        topo_objs = self._collect_undo_topology_objects()
        return OpResult(
            True,
            "undo",
            "",
            f"Undo restored ({len(self._undo_stack)} left)",
            self.revision,
            [o.name for o in self._get_mesh_objects()],
            removed,
            full_sync=True,
            extra_events=self._collect_undo_extra_events(),
            topology_objects=topo_objs,
        )

    def _op_redo(self, _object_id: str, _params: dict[str, Any]) -> OpResult:
        if not self._redo_stack:
            return OpResult(False, "redo", "", "Nothing to redo", self.revision, [], [])
        popped = self._redo_stack.pop()
        self._undo_stack.append(self._capture_snapshot())
        removed = self._restore_snapshot(popped)
        self._free_snapshot(popped)
        self.revision += 1
        topo_objs = self._collect_undo_topology_objects()
        return OpResult(
            True,
            "redo",
            "",
            f"Redo applied ({len(self._redo_stack)} left)",
            self.revision,
            [o.name for o in self._get_mesh_objects()],
            removed,
            full_sync=True,
            extra_events=self._collect_undo_extra_events(),
            topology_objects=topo_objs,
        )

    def _op_sync_all(self, _object_id: str, _params: dict[str, Any]) -> OpResult:
        return OpResult(
            True,
            "sync_all",
            "",
            "Full scene synchronized",
            self.revision,
            [o.name for o in self._get_mesh_objects()],
            [],
            full_sync=True,
            topology_objects=self._collect_undo_topology_objects(),
        )

    # ------------------------------------------------------------------
    # SpatialBlend v2 Phase 1 & 2: Edit-Mode Topology (SBTP), Selection,
    # Clone-Pull, F9 Adjust Last Op, Knife Bisect, Bridge & LoopTools
    # ------------------------------------------------------------------

    def _op_set_edit_mode(self, object_id: str, params: dict[str, Any]) -> OpResult:
        enabled = bool(params.get("enabled", True))
        if not enabled:
            if object_id:
                self._edit_mode_objects.discard(object_id)
            else:
                self._edit_mode_objects.clear()
            if self._explicit_mode_override == "EDIT":
                self._explicit_mode_override = ""
            return OpResult(True, "set_edit_mode", object_id, "Exited Edit Mode", self.revision, [], [], topology_objects=[object_id] if object_id else [])

        obj = self._find_object(object_id, allow_curve=True, allow_any=True)
        if obj is None or obj.type not in ("MESH", "ARMATURE", "CURVE"):
            return OpResult(False, "set_edit_mode", object_id, f"Editable object '{object_id}' not found", self.revision, [], [])
        try:
            self._view_layer().objects.active = obj
            obj.select_set(True)
        except Exception:
            pass
        self._edit_mode_objects.add(obj.name)
        if obj.type == "ARMATURE":
            self._explicit_mode_override = ""
            try:
                if getattr(obj, "mode", "OBJECT") != "OBJECT":
                    with self._ctx_override(active_obj=obj, selected_objs=[obj]):
                        bpy.ops.object.mode_set(mode="OBJECT")
                self._view_layer().update()
            except Exception:
                pass
            self.rig_ops._get_sel_state(obj)
            self.revision += 1
            return OpResult(True, "set_edit_mode", obj.name, f"Entered Armature Edit Mode on '{obj.name}'", self.revision, [], [])
        req_comp = str(params.get("edit_select_mode", "")).lower().strip()
        if req_comp in ("vertex", "edge", "face"):
            self._edit_select_mode = req_comp
            try:
                self._scene().tool_settings.mesh_select_mode = (
                    req_comp == "vertex",
                    req_comp == "edge",
                    req_comp == "face",
                )
            except Exception:
                pass
        self._selection_store.setdefault(obj.name, {"verts": set(), "edges": set(), "faces": set()})
        return OpResult(
            True,
            "set_edit_mode",
            obj.name,
            f"Entered Edit Mode on '{obj.name}'",
            self.revision,
            [],
            [],
            topology_objects=[obj.name],
        )

    @staticmethod
    def _point_in_poly_2d(px: float, py: float, poly: list[list[float]]) -> bool:
        inside = False
        n = len(poly)
        if n < 3:
            return False
        j = n - 1
        for i in range(n):
            xi, yi = poly[i][0], poly[i][1]
            xj, yj = poly[j][0], poly[j][1]
            if (yi > py) != (yj > py):
                denom = yj - yi
                if denom != 0.0 and px < (xj - xi) * (py - yi) / denom + xi:
                    inside = not inside
            j = i
        return inside

    def _op_select_lasso(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Headless-safe 2D screen-polygon / 3D camera-projected lasso selection."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH" or obj.data is None:
            return OpResult(False, "select_lasso", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        raw_poly = params.get("polygon") or []
        if not isinstance(raw_poly, (list, tuple)) or len(raw_poly) < 3:
            return OpResult(False, "select_lasso", object_id, "Lasso polygon requires >= 3 points", self.revision, [], [])
        poly: list[list[float]] = []
        for pt in raw_poly:
            if not isinstance(pt, (list, tuple)) or len(pt) < 2:
                return OpResult(False, "select_lasso", object_id, "Malformed lasso polygon point", self.revision, [], [])
            poly.append([float(pt[0]), float(pt[1])])

        mode = str(params.get("selection_mode", "vertex")).lower()
        if mode not in ("vertex", "edge", "face"):
            mode = "vertex"
        action = str(params.get("action", "replace")).lower()
        if action not in ("replace", "add", "subtract"):
            action = "replace"

        mat = None
        view_proj = params.get("view_proj")
        if isinstance(view_proj, (list, tuple)) and len(view_proj) == 16:
            try:
                vals = [float(v) for v in view_proj]
                mat = Matrix((
                    (vals[0], vals[4], vals[8], vals[12]),
                    (vals[1], vals[5], vals[9], vals[13]),
                    (vals[2], vals[6], vals[10], vals[14]),
                    (vals[3], vals[7], vals[11], vals[15]),
                ))
            except Exception:
                mat = None

        cam_pos = params.get("cam_pos")
        cam_right = params.get("cam_right")
        cam_up = params.get("cam_up")
        cam_forward = params.get("cam_forward")
        use_cam = mat is None and all(isinstance(v, (list, tuple)) and len(v) == 3 for v in (cam_pos, cam_right, cam_up, cam_forward))
        if mat is None and not use_cam:
            return OpResult(False, "select_lasso", object_id, "Missing view_proj or camera basis", self.revision, [], [])

        cam_pos_v = Vector(cam_pos) if use_cam else None
        cam_right_v = Vector(cam_right).normalized() if use_cam else None
        cam_up_v = Vector(cam_up).normalized() if use_cam else None
        cam_fwd_v = Vector(cam_forward).normalized() if use_cam else None
        fov_y_deg = max(5.0, min(170.0, float(params.get("fov_y_deg", 60.0))))
        aspect = max(0.2, float(params.get("aspect", 1.777)))
        tan_half = math.tan(math.radians(fov_y_deg) * 0.5)
        mw = obj.matrix_world

        def _proj(co_local: Vector) -> tuple[float, float] | None:
            bw = mw @ co_local
            gw = Vector((bw.x, bw.z, -bw.y))
            if mat is not None:
                v4 = mat @ Vector((gw.x, gw.y, gw.z, 1.0))
                if abs(v4.w) < 1e-9 or v4.w < 0.0:
                    return None
                return (v4.x / v4.w * 0.5 + 0.5, 0.5 - (v4.y / v4.w) * 0.5)
            rel = gw - cam_pos_v
            depth = rel.dot(cam_fwd_v)
            if depth <= 1e-6:
                return None
            ndc_x = rel.dot(cam_right_v) / (depth * tan_half * aspect)
            ndc_y = rel.dot(cam_up_v) / (depth * tan_half)
            return (ndc_x * 0.5 + 0.5, 0.5 - ndc_y * 0.5)

        store = self._selection_store.setdefault(obj.name, {"verts": set(), "edges": set(), "faces": set()})
        hit_verts: set[int] = set()
        hit_edges: set[int] = set()
        hit_faces: set[int] = set()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()
            if mode == "vertex":
                for v in bm.verts:
                    p = _proj(v.co)
                    if p is not None and self._point_in_poly_2d(p[0], p[1], poly):
                        hit_verts.add(v.index)
            elif mode == "edge":
                for e in bm.edges:
                    p = _proj((e.verts[0].co + e.verts[1].co) * 0.5)
                    if p is not None and self._point_in_poly_2d(p[0], p[1], poly):
                        hit_edges.add(e.index)
            else:
                for f in bm.faces:
                    p = _proj(f.calc_center_median())
                    if p is not None and self._point_in_poly_2d(p[0], p[1], poly):
                        hit_faces.add(f.index)
        finally:
            bm.free()

        key = "verts" if mode == "vertex" else ("edges" if mode == "edge" else "faces")
        hits = hit_verts if mode == "vertex" else (hit_edges if mode == "edge" else hit_faces)
        if action == "replace":
            store["verts"].clear()
            store["edges"].clear()
            store["faces"].clear()
            store[key].update(hits)
        elif action == "add":
            store[key].update(hits)
        else:
            store[key].difference_update(hits)

        self.revision += 1
        return OpResult(
            True,
            "select_lasso",
            obj.name,
            f"Lasso selected {len(store[key])} {mode}(s) on '{obj.name}'",
            self.revision,
            [],
            [],
            topology_objects=[obj.name],
        )

    def _op_select_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Update persistent BMesh selection bitmasks or Armature bone selection (point, multi, or Orb Brush)."""
        raw_obj = self._find_object(object_id, allow_any=True)
        if raw_obj is not None and raw_obj.type == "ARMATURE":
            action_a = str(params.get("action", "replace")).lower()
            if action_a == "clear":
                return self.rig_ops.op_select_bone(raw_obj.name, {"clear": True})
            if "sphere_center" in params:
                return self.rig_ops.op_select_bones_in_sphere(raw_obj.name, params)
            return self.rig_ops.op_select_bone(raw_obj.name, params)

        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "select_elements", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])

        mode = str(params.get("selection_mode", "vertex")).lower()
        action = str(params.get("action", "replace")).lower()  # replace | add | remove | toggle | clear
        store = self._selection_store.setdefault(obj.name, {"verts": set(), "edges": set(), "faces": set()})

        if action == "clear":
            store["verts"].clear()
            store["edges"].clear()
            store["faces"].clear()
            return OpResult(True, "select_elements", obj.name, "Cleared selection", self.revision, [], [], topology_objects=[obj.name])

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bm.verts.ensure_lookup_table()
            bm.edges.ensure_lookup_table()
            bm.faces.ensure_lookup_table()

            hit_verts: set[int] = set()
            hit_edges: set[int] = set()
            hit_faces: set[int] = set()

            # Direct indices from Godot SBTP pick, Drag-Sphere paint select, or explicit index params
            raw_gen_indices = params.get("indices") or []
            raw_vi = params.get("vert_indices") or params.get("selected_vert_indices") or (raw_gen_indices if mode == "vertex" else [])
            raw_ei = params.get("edge_indices") or params.get("selected_edge_indices") or (raw_gen_indices if mode == "edge" else [])
            raw_fi = params.get("face_indices") or params.get("selected_face_indices") or (raw_gen_indices if mode == "face" else [])
            for vi in raw_vi:
                idx = int(vi)
                if 0 <= idx < len(bm.verts):
                    hit_verts.add(idx)
            for ei in raw_ei:
                idx = int(ei)
                if 0 <= idx < len(bm.edges):
                    hit_edges.add(idx)
            for fi in raw_fi:
                idx = int(fi)
                if 0 <= idx < len(bm.faces):
                    hit_faces.add(idx)

            # Optional spatial picks from Godot Pick Ray (selected_points / selected_edges / selected_faces)
            if not (hit_verts or hit_edges or hit_faces) and (
                params.get("selected_points") or params.get("selected_edges") or params.get("selected_faces")
            ):
                rv, re_list, rf = self._resolve_bmesh_targets(obj, bm, mode, params)
                for v in rv:
                    hit_verts.add(v.index)
                for e in re_list:
                    hit_edges.add(e.index)
                for f in rf:
                    hit_faces.add(f.index)

            # Optional world-space Orb / Drag-Sphere selection query
            if "sphere_center" in params and isinstance(params["sphere_center"], list) and len(params["sphere_center"]) == 3:
                sc_local = obj.matrix_world.inverted_safe() @ Vector(godot_vec_to_blender(params["sphere_center"]))
                avg_s = max(0.01, (obj.scale.x + obj.scale.y + obj.scale.z) / 3.0)
                rad_local = max(0.01, float(params.get("sphere_radius", 0.15))) / avg_s
                rad_sq = rad_local * rad_local
                if mode == "vertex":
                    for v in bm.verts:
                        if (v.co - sc_local).length_squared <= rad_sq:
                            hit_verts.add(v.index)
                elif mode == "edge":
                    for e in bm.edges:
                        mid = (e.verts[0].co + e.verts[1].co) * 0.5
                        if (mid - sc_local).length_squared <= rad_sq:
                            hit_edges.add(e.index)
                elif mode == "face":
                    for f in bm.faces:
                        if (f.calc_center_median() - sc_local).length_squared <= rad_sq:
                            hit_faces.add(f.index)

            key = "verts" if mode == "vertex" else ("edges" if mode == "edge" else "faces")
            incoming = hit_verts if key == "verts" else (hit_edges if key == "edges" else hit_faces)

            if action == "replace":
                store["verts"].clear()
                store["edges"].clear()
                store["faces"].clear()
                store[key] = set(incoming)
            elif action == "add":
                store[key].update(incoming)
            elif action == "remove":
                store[key].difference_update(incoming)
            elif action == "toggle":
                for idx in incoming:
                    if idx in store[key]:
                        store[key].discard(idx)
                    else:
                        store[key].add(idx)

            # Propagate coherent derived selections (e.g., 4 selected verts select their quad face)
            if key == "verts":
                sv = store["verts"]
                store["edges"] = {e.index for e in bm.edges if e.verts[0].index in sv and e.verts[1].index in sv}
                store["faces"] = {f.index for f in bm.faces if all(v.index in sv for v in f.verts)}
            elif key == "edges":
                se = store["edges"]
                store["verts"] = {v.index for ei in se if ei < len(bm.edges) for v in bm.edges[ei].verts}
                store["faces"] = {f.index for f in bm.faces if all(e.index in se for e in f.edges)}
            elif key == "faces":
                sf = store["faces"]
                store["edges"] = {e.index for fi in sf if fi < len(bm.faces) for e in bm.faces[fi].edges}
                store["verts"] = {v.index for fi in sf if fi < len(bm.faces) for v in bm.faces[fi].verts}

            count = len(store[key])
        finally:
            bm.free()

        return OpResult(
            True,
            "select_elements",
            obj.name,
            f"Selected {count} {mode}(s) on '{obj.name}'",
            self.revision,
            [],
            [],
            topology_objects=[obj.name],
        )

    def _op_select_all(self, object_id: str, params: dict[str, Any]) -> OpResult:
        select_flag = bool(params.get("select", True))
        if str(params.get("action", "")).upper() == "DESELECT":
            select_flag = False
        sel_mode = str(params.get("selection_mode", "")).lower()

        # Object-mode deselect/select all (works cleanly even when object_id is empty!)
        raw_target = self._find_object(object_id, allow_any=True) if object_id else None
        if raw_target is not None and raw_target.type == "ARMATURE" and (raw_target.name in self._edit_mode_objects or sel_mode != "object"):
            return self.rig_ops.op_select_all_bones(raw_target.name, select_flag)

        if sel_mode == "object" or (not object_id and not self._edit_mode_objects):
            scene = self._scene()
            first_visible = None
            for o in scene.objects:
                if select_flag and (bool(o.hide_viewport) or bool(getattr(o, "hide_select", False))):
                    continue
                try:
                    o.select_set(select_flag)
                    if select_flag and first_visible is None and o.select_get():
                        first_visible = o
                except Exception:
                    pass
                if not select_flag and o.name in self._selection_store:
                    self._selection_store[o.name]["verts"].clear()
                    self._selection_store[o.name]["edges"].clear()
                    self._selection_store[o.name]["faces"].clear()
            if select_flag:
                try:
                    vl = self._view_layer()
                    if (vl.objects.active is None or vl.objects.active.hide_viewport) and first_visible is not None:
                        vl.objects.active = first_visible
                except Exception:
                    pass
            if not select_flag:
                self._explicit_mode_override = ""
                try:
                    self._view_layer().objects.active = None
                except Exception:
                    pass
            return OpResult(
                True,
                "select_all",
                "",
                "Selected all scene objects" if select_flag else "Cleared object selection",
                self.revision,
                [],
                [],
            )

        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "select_all", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        store = self._selection_store.setdefault(obj.name, {"verts": set(), "edges": set(), "faces": set()})
        if select_flag:
            store["verts"] = {i for i, v in enumerate(obj.data.vertices) if not bool(v.hide)}
            store["edges"] = {i for i, e in enumerate(obj.data.edges) if not bool(e.hide)}
            store["faces"] = {i for i, p in enumerate(obj.data.polygons) if not bool(p.hide)}
        else:
            store["verts"].clear()
            store["edges"].clear()
            store["faces"].clear()
        try:
            obj.data.vertices.foreach_set("select", [select_flag and not bool(v.hide) for v in obj.data.vertices])
            obj.data.edges.foreach_set("select", [select_flag and not bool(e.hide) for e in obj.data.edges])
            obj.data.polygons.foreach_set("select", [select_flag and not bool(p.hide) for p in obj.data.polygons])
            obj.data.update()
        except Exception:
            pass
        return OpResult(
            True,
            "select_all",
            obj.name,
            f"{'Selected all' if select_flag else 'Cleared selection on'} '{obj.name}'",
            self.revision,
            [],
            [],
            topology_objects=[obj.name],
        )

    def _op_select_linked(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Select entire connected mesh island (Blender `L` key)."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "select_linked", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        mode = str(params.get("selection_mode", "vertex")).lower()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, _, _ = self._resolve_bmesh_targets(obj, bm, mode if mode != "object" else "vertex", params)
            verts = [v for v in verts if not v.hide]
            if not verts:
                verts = [v for v in bm.verts if not v.hide][:1]
            visited: set[int] = set()
            stack = list(verts)
            while stack:
                v = stack.pop()
                if v.hide or v.index in visited:
                    continue
                visited.add(v.index)
                for e in v.link_edges:
                    if e.hide:
                        continue
                    ov = e.other_vert(v)
                    if not ov.hide and ov.index not in visited:
                        stack.append(ov)
            store = self._selection_store.setdefault(obj.name, {"verts": set(), "edges": set(), "faces": set()})
            store["verts"] = visited
            store["edges"] = {e.index for e in bm.edges if not e.hide and e.verts[0].index in visited and e.verts[1].index in visited}
            store["faces"] = {f.index for f in bm.faces if not f.hide and all(v.index in visited for v in f.verts)}
            count = len(visited)
        finally:
            bm.free()
        return OpResult(
            True,
            "select_linked",
            obj.name,
            f"Selected linked island ({count} vertices)",
            self.revision,
            [],
            [],
            topology_objects=[obj.name],
        )

    def _op_hide_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True)
        if obj is None:
            return OpResult(False, "hide_elements", object_id, f"Object '{object_id}' not found", self.revision, [], [])
        if self._is_object_in_edit_mode(obj, params):
            if obj.type == "ARMATURE":
                st = self.rig_ops._get_sel_state(obj)
                targets = list(st.get("selected") or [])
                if not targets and st.get("active"):
                    targets = [str(st["active"])]
                if not targets:
                    return OpResult(False, "hide_elements", obj.name, "No selected bone to hide", self.revision, [], [])
                with self.rig_ops._edit_armature(obj) as edit_bones:
                    for bn in targets:
                        eb = edit_bones.get(bn)
                        if eb is not None:
                            eb.hide = True
                self.revision += 1
                return OpResult(True, "hide_elements", obj.name, f"Hid {len(targets)} bone(s) on '{obj.name}'", self.revision, [], [])
            if obj.type != "MESH":
                return OpResult(False, "hide_elements", obj.name, f"Edit-mode hide unsupported on {obj.type}", self.revision, [], [])
            sel_mode = self._resolve_edit_selection_mode(params)
            bm = bmesh.new()
            try:
                bm.from_mesh(obj.data)
                verts, edges, faces = self._resolve_bmesh_targets(obj, bm, sel_mode, params)
                if not (verts or edges or faces):
                    return OpResult(False, "hide_elements", object_id, f"No {sel_mode} selection to hide", self.revision, [], [])
                self._push_undo()
                if sel_mode == "face" and faces:
                    for f in faces:
                        f.hide_set(True)
                    for e in bm.edges:
                        if e.link_faces and all(lf.hide for lf in e.link_faces):
                            e.hide_set(True)
                    for v in bm.verts:
                        if v.link_faces and all(lf.hide for lf in v.link_faces):
                            v.hide_set(True)
                    n_hid = len(faces)
                elif sel_mode == "edge" and edges:
                    for e in edges:
                        e.hide_set(True)
                    n_hid = len(edges)
                else:
                    for v in verts:
                        v.hide_set(True)
                    n_hid = len(verts)
                bm.to_mesh(obj.data)
                obj.data.update()
            finally:
                bm.free()
            self._clear_selection_store(obj.name)
            self.revision += 1
            return OpResult(
                True,
                "hide_elements",
                obj.name,
                f"Hid {n_hid} {sel_mode}(s) on '{obj.name}'",
                self.revision,
                [obj.name],
                [],
                topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
            )

        self._push_undo()
        obj.hide_viewport = True
        self.revision += 1
        return OpResult(True, "hide_elements", obj.name, f"Hid '{obj.name}'", self.revision, [], [])

    def _op_unhide_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        obj = self._find_object(object_id, allow_any=True) if object_id else None
        if obj is not None and self._is_object_in_edit_mode(obj, params):
            if obj.type == "ARMATURE":
                self._push_undo()
                with self.rig_ops._edit_armature(obj) as edit_bones:
                    for eb in edit_bones:
                        eb.hide = False
                self.revision += 1
                return OpResult(True, "unhide_elements", obj.name, f"Unhid all bones on '{obj.name}'", self.revision, [], [])
            if obj.type != "MESH":
                return OpResult(False, "unhide_elements", obj.name, f"Edit-mode unhide unsupported on {obj.type}", self.revision, [], [])
            self._push_undo()
            bm = bmesh.new()
            try:
                bm.from_mesh(obj.data)
                for v in bm.verts:
                    v.hide_set(False)
                for e in bm.edges:
                    e.hide_set(False)
                for f in bm.faces:
                    f.hide_set(False)
                bm.to_mesh(obj.data)
                obj.data.update()
            finally:
                bm.free()
            self.revision += 1
            return OpResult(
                True,
                "unhide_elements",
                obj.name,
                f"Unhid all geometry on '{obj.name}'",
                self.revision,
                [obj.name],
                [],
                topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
            )
        self._push_undo()
        for o in self._scene().objects:
            o.hide_viewport = False
        self.revision += 1
        return OpResult(True, "unhide_elements", "", "Unhid all objects", self.revision, [], [])

    def _op_knife_bisect(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Cleanly slice mesh along a 3D VR Knife / Bisect Plane."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "knife_bisect", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])

        plane_co_g = params.get("plane_co") or params.get("hit_point") or blender_vec_to_godot(tuple(obj.location))
        plane_no_g = params.get("plane_no") or [1.0, 0.0, 0.0]
        clear_inner = bool(params.get("clear_inner", False))
        clear_outer = bool(params.get("clear_outer", False))
        use_fill = bool(params.get("use_fill", clear_inner or clear_outer))

        inv_mw = obj.matrix_world.inverted_safe()
        co_local = inv_mw @ Vector(godot_vec_to_blender(plane_co_g))
        no_local = (obj.matrix_world.to_3x3().inverted_safe() @ Vector(godot_vec_to_blender(plane_no_g)))
        no_local = no_local.normalized() if no_local.length > 1e-6 else Vector((1.0, 0.0, 0.0))

        self._push_undo()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
            ret = bmesh.ops.bisect_plane(
                bm,
                geom=geom,
                dist=0.0001,
                plane_co=co_local,
                plane_no=no_local,
                clear_inner=clear_inner,
                clear_outer=clear_outer,
                use_snap_center=False,
            )
            if use_fill:
                cut_edges = [g for g in ret.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge)]
                if cut_edges:
                    try:
                        bmesh.ops.edgenet_fill(bm, edges=cut_edges)
                    except Exception:
                        pass
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
            cut_count = len(ret.get("geom_cut", []))
        finally:
            bm.free()

        self._clear_selection_store(obj.name)
        self.revision += 1
        return OpResult(
            True,
            "knife_bisect",
            obj.name,
            f"Bisected '{obj.name}' ({cut_count} cut elements)",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_bridge_edge_loops(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Bridge two selected edge loops (or boundary loops) with optional interpolation cuts."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "bridge_edge_loops", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        try:
            cuts = max(0, min(16, int(params.get("cuts", 0))))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "bridge_edge_loops", object_id, "Invalid bridge 'cuts' parameter", self.revision, [], [])
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            _, edges, _ = self._resolve_bmesh_targets(obj, bm, "edge", params)
            if len(edges) < 4:
                # Fallback to boundary edges if user did not pre-pick two full loops
                edges = [e for e in bm.edges if e.is_boundary]
            if len(edges) < 2:
                return OpResult(False, "bridge_edge_loops", object_id, "Select two edge loops (or boundary rings) to bridge", self.revision, [], [])
            self._push_undo()
            ret = bmesh.ops.bridge_loops(bm, edges=edges, use_pairs=False, use_cyclic=False, use_merge=False)
            if cuts > 0:
                new_edges = [g for g in ret.get("edges", []) if isinstance(g, bmesh.types.BMEdge)]
                if new_edges:
                    bmesh.ops.subdivide_edges(bm, edges=new_edges, cuts=cuts, use_grid_fill=True)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
            n_faces = len(ret.get("faces", []))
        finally:
            bm.free()

        self._clear_selection_store(obj.name)
        self.revision += 1
        return OpResult(
            True,
            "bridge_edge_loops",
            obj.name,
            f"Bridged edge loops (+{n_faces} faces)",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_relax_edge_loops(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Blender 5.3 Built-in LoopTools Relax Edge Loops (with deterministic BMesh curve fallback)."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "relax_edge_loops", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        iterations = max(1, min(12, int(params.get("iterations", 3))))
        factor = max(0.05, min(1.0, float(params.get("factor", 0.5))))

        self._push_undo()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, _ = self._resolve_bmesh_targets(obj, bm, str(params.get("selection_mode", "edge")), params)
            target_verts = verts if verts else list(bm.verts)
            # Smoothly relax selected loop vertices along their connected neighbors
            for _ in range(iterations):
                moves: list[tuple[Any, Vector]] = []
                for v in target_verts:
                    nbrs = [e.other_vert(v) for e in v.link_edges]
                    if len(nbrs) >= 2:
                        avg = sum((n.co for n in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
                        moves.append((v, v.co.lerp(avg, factor)))
                for v, co in moves:
                    v.co = co
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        self.revision += 1
        return OpResult(
            True,
            "relax_edge_loops",
            obj.name,
            f"Relaxed {len(target_verts)} edge-loop vertices ({iterations}x)",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_curve_edge_loops(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Blender 5.3 Built-in Curve Edge Loops smoothing/evening along selected loop."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "curve_edge_loops", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        factor = max(0.05, min(1.0, float(params.get("factor", 0.65))))
        self._push_undo()

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, _ = self._resolve_bmesh_targets(obj, bm, "edge", params)
            if edges:
                loop = self._walk_edge_loop(edges[0])
                # Collect ordered vertices along loop
                ordered_v: list[Any] = []
                seen_v: set[int] = set()
                for e in loop:
                    for v in e.verts:
                        if v.index not in seen_v:
                            seen_v.add(v.index)
                            ordered_v.append(v)
                n = len(ordered_v)
                is_closed_loop = n >= 3 and any(ordered_v[0] in e.verts for e in ordered_v[-1].link_edges)
                if is_closed_loop:
                    orig_cos = [v.co.copy() for v in ordered_v]
                    for i in range(n):
                        prev_c = orig_cos[(i - 1) % n]
                        next_c = orig_cos[(i + 1) % n]
                        ordered_v[i].co = orig_cos[i].lerp((prev_c + next_c) * 0.5, factor * 0.5)
                elif n >= 3:
                    start_co = ordered_v[0].co.copy()
                    end_co = ordered_v[-1].co.copy()
                    mid_co = ordered_v[n // 2].co.copy()
                    for i in range(1, n - 1):
                        t = float(i) / float(n - 1)
                        # Quadratic Bezier curve interpolation through start -> mid -> end
                        bez = ((1.0 - t) ** 2) * start_co + 2.0 * (1.0 - t) * t * mid_co + (t ** 2) * end_co
                        ordered_v[i].co = ordered_v[i].co.lerp(bez, factor)
            elif verts:
                for v in verts:
                    nbrs = [e.other_vert(v) for e in v.link_edges]
                    if nbrs:
                        avg = sum((n.co for n in nbrs), Vector((0.0, 0.0, 0.0))) / len(nbrs)
                        v.co = v.co.lerp(avg, factor)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        self.revision += 1
        return OpResult(
            True,
            "curve_edge_loops",
            obj.name,
            f"Curved edge loop on '{obj.name}'",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_space_edge_loops(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Blender 5.3 Built-in Space Edge Loops Evenly (uniform arc-length redistribution)."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "space_edge_loops", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])
        factor = max(0.05, min(1.0, float(params.get("factor", 1.0))))
        self._push_undo()

        moved = 0
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, _ = self._resolve_bmesh_targets(obj, bm, str(params.get("selection_mode", "edge")), params)
            if not edges:
                _, edges, _ = self._resolve_bmesh_targets(obj, bm, "edge", params)
            ordered_v: list[Any] = []
            is_closed = False
            if edges:
                walked = self._walk_edge_loop(edges[0])
                loop_edges = edges if (len(edges) >= 2 and len(edges) >= len(walked)) else walked
                edge_set = set(loop_edges)
                # Build adjacency over loop edges and walk from an endpoint (or arbitrary start if closed)
                adj: dict[Any, list[Any]] = {}
                for e in loop_edges:
                    v0, v1 = e.verts[0], e.verts[1]
                    adj.setdefault(v0, []).append(v1)
                    adj.setdefault(v1, []).append(v0)
                endpoints = [v for v, nbrs in adj.items() if len(nbrs) == 1]
                start_v = endpoints[0] if endpoints else (loop_edges[0].verts[0] if loop_edges else None)
                is_closed = len(endpoints) == 0 and len(adj) >= 3
                if start_v is not None:
                    cur = start_v
                    prev = None
                    visited: set[int] = set()
                    while cur is not None and cur.index not in visited:
                        ordered_v.append(cur)
                        visited.add(cur.index)
                        nxt = None
                        for cand in adj.get(cur, []):
                            if cand != prev and cand.index not in visited:
                                # Ensure traversing loop edges
                                if any(e in edge_set for e in cur.link_edges if cand in e.verts):
                                    nxt = cand
                                    break
                        prev = cur
                        cur = nxt
            elif len(verts) >= 3:
                ordered_v = list(verts)

            n = len(ordered_v)
            if n < 3:
                return OpResult(False, "space_edge_loops", obj.name, "Need >=3 vertices in edge loop to space evenly", self.revision, [], [])

            pts = [v.co.copy() for v in ordered_v]
            if is_closed:
                pts.append(ordered_v[0].co.copy())
            cum = [0.0]
            for i in range(1, len(pts)):
                cum.append(cum[-1] + float((pts[i] - pts[i - 1]).length))
            total_len = cum[-1]
            if total_len > 1e-8:
                def _sample_at(target_d: float) -> Vector:
                    for seg_i in range(len(pts) - 1):
                        d0, d1 = cum[seg_i], cum[seg_i + 1]
                        if target_d <= d1 or seg_i == len(pts) - 2:
                            span = max(1e-8, d1 - d0)
                            alpha = max(0.0, min(1.0, (target_d - d0) / span))
                            return pts[seg_i].lerp(pts[seg_i + 1], alpha)
                    return pts[-1].copy()

                denom = float(n if is_closed else (n - 1))
                end_idx = n if is_closed else (n - 1)
                new_positions: list[tuple[Any, Vector]] = []
                for i in range(1, end_idx):
                    target_co = _sample_at(total_len * (float(i) / denom))
                    new_positions.append((ordered_v[i], ordered_v[i].co.lerp(target_co, factor)))
                for v, co in new_positions:
                    v.co = co
                    moved += 1
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        self.revision += 1
        return OpResult(
            True,
            "space_edge_loops",
            obj.name,
            f"Spaced {moved} interior loop vertices evenly on '{obj.name}'",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_flatten_elements(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Blender 5.3 Built-in Flatten (`bpy.ops.mesh.flatten` parity: BEST_FIT/NORMAL + axis lock)."""
        obj = self._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "flatten_elements", object_id, f"Mesh '{object_id}' not found", self.revision, [], [])

        sel_mode = self._resolve_edit_selection_mode(params)
        factor = max(0.0, min(1.0, float(params.get("factor", 1.0))))
        method = str(params.get("method", "BEST_FIT")).upper()
        if method not in ("BEST_FIT", "NORMAL", "VIEW"):
            method = "BEST_FIT"
        raw_lock = params.get("lock", [False, False, False])
        lock = [
            bool(raw_lock[i]) if isinstance(raw_lock, (list, tuple)) and i < len(raw_lock) else False
            for i in range(3)
        ]

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            verts, edges, faces = self._resolve_bmesh_targets(obj, bm, sel_mode, params)
            seen_ids: set[int] = set()
            target_verts: list[Any] = []
            for v in verts:
                if v.index not in seen_ids:
                    seen_ids.add(v.index)
                    target_verts.append(v)
            for e in edges:
                for v in e.verts:
                    if v.index not in seen_ids:
                        seen_ids.add(v.index)
                        target_verts.append(v)
            for f in faces:
                for v in f.verts:
                    if v.index not in seen_ids:
                        seen_ids.add(v.index)
                        target_verts.append(v)

            if len(target_verts) < 3:
                return OpResult(False, "flatten_elements", obj.name, "Select >=3 vertices/edges or >=1 face to flatten", self.revision, [], [])

            self._push_undo()
            centroid = sum((v.co for v in target_verts), Vector((0.0, 0.0, 0.0))) / float(len(target_verts))
            avg_n = Vector((0.0, 0.0, 0.0))
            if faces:
                for f in faces:
                    avg_n += f.normal
            if avg_n.length <= 1e-6:
                for v in target_verts:
                    avg_n += v.normal
            plane_n = avg_n.normalized() if avg_n.length > 1e-6 else Vector((0.0, 0.0, 1.0))

            if method == "BEST_FIT":
                try:
                    import numpy as _np
                    pts = _np.array([[v.co.x - centroid.x, v.co.y - centroid.y, v.co.z - centroid.z] for v in target_verts], dtype=_np.float64)
                    cov = pts.T @ pts
                    eigvals, eigvecs = _np.linalg.eigh(cov)
                    cand = Vector(tuple(float(x) for x in eigvecs[:, int(_np.argmin(eigvals))]))
                    if cand.length > 1e-6:
                        if cand.dot(plane_n) < 0.0:
                            cand = -cand
                        plane_n = cand.normalized()
                except Exception:
                    pass

            for v in target_verts:
                signed_d = (v.co - centroid).dot(plane_n)
                proj = v.co - plane_n * signed_d
                blended = v.co.lerp(proj, factor)
                v.co = Vector((
                    v.co.x if lock[0] else blended.x,
                    v.co.y if lock[1] else blended.y,
                    v.co.z if lock[2] else blended.z,
                ))

            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()

        self.revision += 1
        return OpResult(
            True,
            "flatten_elements",
            obj.name,
            f"Flattened {len(target_verts)} vertices ({method}) on '{obj.name}'",
            self.revision,
            [obj.name],
            [],
            topology_objects=[obj.name] if obj.name in self._edit_mode_objects else [],
        )


    def _op_clone_pull(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Spatial Clone-Pull: X + Dominant Grip pulls a Shift+D duplicate or Alt+D linked instance."""
        obj = self._find_object(object_id, allow_curve=True, allow_any=True)
        if obj is None:
            return OpResult(False, "clone_pull", object_id, f"Object '{object_id}' not found", self.revision, [], [])

        # Route strictly by active mode: in Edit Mode duplicate ONLY selected elements, never the whole object!
        if self._is_object_in_edit_mode(obj, params):
            if obj.type == "ARMATURE":
                return self.rig_ops.op_duplicate_bone(obj.name, params)
            merged = dict(params)
            merged["selection_mode"] = self._resolve_edit_selection_mode(params)
            if "delta_pos" not in merged:
                merged["nudge_normal"] = True
            return self._op_duplicate_elements(obj.name, merged)

        if "pos" in params and not _all_finite(params.get("pos"), 3):
            return OpResult(False, "clone_pull", object_id, "Invalid non-finite 'pos' parameter", self.revision, [], [])
        if "delta_pos" in params and not _all_finite(params.get("delta_pos"), 3):
            return OpResult(False, "clone_pull", object_id, "Invalid non-finite 'delta_pos' parameter", self.revision, [], [])
        linked = bool(params.get("linked", False))
        self._push_undo()
        dup = obj.copy()
        if not linked and obj.data is not None:
            dup.data = obj.data.copy()
        self._scene().collection.objects.link(dup)
        self._ensure_quaternion_rotation(dup)

        if "pos" in params and isinstance(params["pos"], list) and len(params["pos"]) == 3:
            dup.location = Vector(godot_vec_to_blender(params["pos"]))
        elif "delta_pos" in params and isinstance(params["delta_pos"], list) and len(params["delta_pos"]) == 3:
            dup.location = obj.location + Vector(godot_vec_to_blender(params["delta_pos"]))
        else:
            dup.location = obj.location + Vector((0.25, 0.0, 0.0))

        self.revision += 1
        kind_label = "linked instance (Alt+D)" if linked else "duplicate (Shift+D)"
        dirty = [dup.name] if dup.type in ("MESH", "CURVE") else []
        return OpResult(True, "clone_pull", dup.name, f"Clone-pulled {kind_label} '{dup.name}'", self.revision, dirty, [])

    def _op_repeat_last(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Blender Shift+R Repeat Last Operation — replays the most recent safe repeatable command with caller context."""
        if self._last_op_record is None:
            return OpResult(False, "repeat_last", object_id, "No previous operation to repeat", self.revision, [], [])
        rec = dict(self._last_op_record)
        op_name = str(rec.get("op", "")).strip().lower()
        if not op_name or op_name in self._NON_REPEATABLE_OPS or op_name.startswith("portal_"):
            return OpResult(False, "repeat_last", object_id, f"Operation '{op_name}' cannot be repeated", self.revision, [], [])

        rec_oid = str(rec.get("object_id", "")).strip()
        caller_id = str(params.get("_sender_id") or "")
        caller_is_host = self.is_sender_host(params)
        rec_sender_id = str(rec.get("sender_id") or "")
        # Prevent non-host peer from implicitly targeting another peer's object by omitting object_id (P1-17 / REL-11)
        if not object_id and rec_oid and not caller_is_host and (caller_id or "_sender_is_host" in params):
            if not rec_sender_id or rec_sender_id != caller_id:
                return OpResult(False, "repeat_last", rec_oid, "Explicit object_id required to repeat another peer's operation", self.revision, [], [])

        target_oid = object_id or rec_oid
        replay_params = {k: v for k, v in (rec.get("params") or {}).items() if not str(k).startswith("_sender_")}
        for sk in ("_sender_id", "_sender_is_host", "_sender_name"):
            if sk in params:
                replay_params[sk] = params[sk]
        return self.execute_command(op_name, target_oid, replay_params)

    def _op_adjust_last_op(self, _object_id: str, params: dict[str, Any]) -> OpResult:
        """Blender F9 Adjust Last Operation — replays last modeling op with updated Radial Puppet params."""
        if self._last_op_record is None:
            return OpResult(False, "adjust_last_op", "", "No adjustable previous operation", self.revision, [], [])

        rec = self._last_op_record
        merged_params = dict(rec["params"])
        updates = params.get("params") if isinstance(params.get("params"), dict) else params
        alias_to_canonical = {
            "bevel": {"width": "offset"},
            "extrude": {"distance": "amount"},
            "smooth": {"repeat": "iterations"},
        }.get(str(rec.get("op", "")).lower(), {})
        for k, v in updates.items():
            if k not in ("op", "object_id") and not str(k).startswith("_sender_"):
                canon_k = alias_to_canonical.get(k, k)
                merged_params[canon_k] = v
                if canon_k != k:
                    merged_params.pop(k, None)

        # Restore pre-op geometry cleanly (in-place when editing a single mesh so modifiers/collections stay intact!)
        removed: list[str] = []
        pre_geo = rec.get("pre_mesh_geo")
        if pre_geo is not None:
            tgt = self._find_object(rec["object_id"])
            if tgt is not None and tgt.type == "MESH":
                me_tgt = tgt.data
                blob = pre_geo.get("blob")
                if blob is not None:
                    (
                        verts, edges, faces, smooth_flags, mat_indices,
                        seam_edges, hidden_verts, hidden_edges, hidden_faces,
                    ) = self._unpack_blob_geometry(blob)
                    uv_layers_data = [
                        (uname, [(float(ua[i * 2]), float(ua[i * 2 + 1])) for i in range(len(ua) // 2)])
                        for uname, ua in blob.uv_arrays
                    ]
                else:
                    verts = pre_geo["verts"]
                    edges = pre_geo["edges"]
                    faces = pre_geo["faces"]
                    smooth_flags = pre_geo["smooth_flags"]
                    mat_indices = pre_geo.get("mat_indices", [])
                    seam_edges = pre_geo.get("seam_edges", [])
                    hidden_verts = pre_geo.get("hidden_verts", [])
                    hidden_edges = pre_geo.get("hidden_edges", [])
                    hidden_faces = pre_geo.get("hidden_faces", [])
                    uv_layers_data = pre_geo.get("uv_layers", [])
                me_tgt.clear_geometry()
                me_tgt.from_pydata(verts, edges if not faces else [], faces)
                if len(me_tgt.polygons) == len(smooth_flags):
                    me_tgt.polygons.foreach_set("use_smooth", smooth_flags)
                if len(me_tgt.polygons) == len(mat_indices) and mat_indices:
                    me_tgt.polygons.foreach_set("material_index", mat_indices)
                if len(me_tgt.edges) == len(seam_edges) and seam_edges:
                    me_tgt.edges.foreach_set("use_seam", seam_edges)
                if len(me_tgt.vertices) == len(hidden_verts) and hidden_verts:
                    me_tgt.vertices.foreach_set("hide", hidden_verts)
                if len(me_tgt.edges) == len(hidden_edges) and hidden_edges:
                    me_tgt.edges.foreach_set("hide", hidden_edges)
                if len(me_tgt.polygons) == len(hidden_faces) and hidden_faces:
                    me_tgt.polygons.foreach_set("hide", hidden_faces)
                for uv_name, uv_coords in uv_layers_data:
                    uvl = me_tgt.uv_layers.get(uv_name) or me_tgt.uv_layers.new(name=uv_name)
                    if len(me_tgt.loops) == len(uv_coords):
                        if HAS_NUMPY and blob is not None:
                            flat_uv = next((ua for uname, ua in blob.uv_arrays if uname == uv_name), None)
                            if flat_uv is not None and len(flat_uv) == len(me_tgt.loops) * 2:
                                uvl.data.foreach_set("uv", flat_uv)
                                continue
                        for li, (u_v, v_v) in enumerate(uv_coords):
                            uvl.uv[li].vector = (u_v, v_v)
                if blob is not None and blob.sk_arrays:
                    v_cnt = len(me_tgt.vertices)
                    if getattr(me_tgt, "shape_keys", None) is not None:
                        try:
                            tgt.shape_key_clear()
                        except Exception:
                            pass
                    for sk_name, sk_val, sk_a in blob.sk_arrays:
                        if len(sk_a) == v_cnt * 3:
                            kb = tgt.shape_key_add(name=sk_name, from_mix=False)
                            kb.value = sk_val
                            if v_cnt > 0:
                                kb.data.foreach_set("co", sk_a)
                me_tgt.update()
                if "selection" in pre_geo:
                    self._selection_store[tgt.name] = {k: set(v) for k, v in pre_geo["selection"].items()}
                if "edit_select_mode" in pre_geo:
                    self._edit_select_mode = str(pre_geo["edit_select_mode"])
        elif rec.get("pre_snapshot") is not None:
            removed = self._restore_snapshot(rec["pre_snapshot"])
        self._in_adjust_last_op = True
        try:
            res = self.execute_command(rec["op"], rec["object_id"], merged_params)
        finally:
            self._in_adjust_last_op = False

        if res.ok:
            rec["params"] = merged_params
            for rem in removed:
                if rem not in res.removed_objects:
                    res.removed_objects.append(rem)
            res.message = f"F9 Adjusted {rec['op']}: {res.message}"
        res.op = "adjust_last_op"
        return res
