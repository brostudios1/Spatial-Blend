#!/usr/bin/env python3
"""
SpatialBlend v2 — File Lifecycle, Asset Import/Export & Reference Media Operations (Blender 5.3).

Supports:
  - New Scene, Open .blend, Save .blend, Save As .blend
  - Import & Export: .glb/.gltf, .obj, .fbx, .usd/.usdc/.usda, .stl
  - Project file browser listing (saves/, exports/, references/, renders/)
  - Reference Image loading (PNG/JPG -> base64 payload + dimensions for VR Reference Boards)
"""

from __future__ import annotations

import base64
import logging
import os
import struct
import time
from typing import Any

try:
    import bpy

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    HAS_BPY = False

logger = logging.getLogger("spatialblend.file_ops")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAVES_DIR = os.path.join(PROJECT_ROOT, "saves")
EXPORTS_DIR = os.path.join(PROJECT_ROOT, "exports")
REFERENCES_DIR = os.path.join(PROJECT_ROOT, "references")
RENDERS_DIR = os.path.join(PROJECT_ROOT, "renders")
HANDOFF_DIR = os.path.join(SAVES_DIR, ".handoff")

HANDOFF_ORIG_PROP = "_sb_handoff_original_filepath"
_handoff_original_filepath: str = ""


def _ensure_dirs() -> None:
    for d in (SAVES_DIR, EXPORTS_DIR, REFERENCES_DIR, RENDERS_DIR):
        os.makedirs(d, exist_ok=True)


def _safe_filename(name: str, default_stem: str, ext: str) -> str:
    cleaned = "".join(c for c in name.strip() if c.isalnum() or c in ("-", "_", ".", " ")).strip().lstrip(".")
    if not cleaned:
        cleaned = f"{default_stem}_{time.strftime('%Y%m%d_%H%M%S')}"
    if not cleaned.lower().endswith(ext.lower()):
        cleaned += ext
    return cleaned


ALLOWED_ROOTS_ENV = "SPATIALBLEND_ALLOWED_ROOTS"
SAFE_IO_OPTIONS: frozenset[str] = frozenset({
    "use_selection", "use_active_collection", "global_scale", "scale",
    "export_format", "export_materials", "export_animations", "export_yup",
    "export_apply", "export_texcoords", "export_normals", "apply_modifiers",
    "check_existing", "forward_axis", "up_axis", "frame_start", "frame_end",
    "use_mesh_modifiers",
})


def get_allowed_roots() -> list[str]:
    """Return deduplicated, normalized real paths allowed for host file operations."""
    _ensure_dirs()
    roots: list[str] = [SAVES_DIR, EXPORTS_DIR, REFERENCES_DIR, RENDERS_DIR]
    extra = os.environ.get(ALLOWED_ROOTS_ENV, "")
    if extra:
        roots.extend(entry.strip() for entry in extra.split(os.pathsep) if entry.strip())
    seen: set[str] = set()
    out: list[str] = []
    for root in roots:
        norm = os.path.normcase(os.path.realpath(root))
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


def safe_host_path(
    raw_path: Any,
    *,
    base_dir: str | None = None,
    default_stem: str = "",
    default_ext: str = "",
    must_exist: bool = False,
    is_dir: bool = False,
    create_parent: bool = False,
) -> str:
    """Resolve a host path and require its real path to stay inside an allowed root."""
    raw = str(raw_path or "").strip()
    if "\x00" in raw:
        raise ValueError("Invalid path: null byte is not allowed")
    if not raw:
        if is_dir and base_dir:
            candidate = base_dir
        elif base_dir and default_stem:
            candidate = os.path.join(base_dir, _safe_filename("", default_stem, default_ext))
        else:
            raise ValueError("Path must be non-empty")
    else:
        if ".." in raw.replace("\\", "/").split("/"):
            raise ValueError("Path traversal ('..') is not allowed")
        if os.path.isabs(raw):
            candidate = raw
        else:
            root = base_dir if base_dir else SAVES_DIR
            if default_ext and not is_dir and not raw.lower().endswith(default_ext.lower()):
                raw = f"{raw}{default_ext}"
            candidate = os.path.join(root, raw)
    real = os.path.realpath(os.path.abspath(candidate))
    norm = os.path.normcase(real)
    allowed = get_allowed_roots()
    if not any(norm == r or norm.startswith(r.rstrip(os.sep) + os.sep) for r in allowed):
        raise ValueError("Path is outside allowed host directories")
    if create_parent and not is_dir:
        parent = os.path.dirname(real)
        if parent:
            os.makedirs(parent, exist_ok=True)
    if must_exist:
        ok = os.path.isdir(real) if is_dir else os.path.isfile(real)
        if not ok:
            raise FileNotFoundError(f"Path not found: {real}")
    return real


def safe_blend_subpath(raw_path: Any, *, must_exist: bool = False) -> str:
    """Validate a path or a Blender library subpath like 'foo.blend/Object/'."""
    raw = str(raw_path or "").strip()
    if not raw:
        raise ValueError("Path must be non-empty")
    if "\x00" in raw or ".." in raw.replace("\\", "/").split("/"):
        raise ValueError("Path traversal ('..') is not allowed")
    lower = raw.replace("\\", "/").lower()
    marker = ".blend/"
    idx = lower.find(marker)
    if idx != -1:
        blend_part = raw[: idx + 6]
        sub_part = raw[idx + 6 :]
        safe_blend = safe_host_path(blend_part, base_dir=SAVES_DIR, must_exist=must_exist)
        return safe_blend + sub_part.replace("\\", "/")
    return safe_host_path(raw, base_dir=SAVES_DIR, must_exist=must_exist)


def cleanup_handoff_blend(raw_path: str) -> bool:
    """Delete a handoff .blend only if it resolves inside HANDOFF_DIR and is a regular file."""
    raw = str(raw_path or "").strip()
    if not raw or not raw.lower().endswith(".blend"):
        return False
    try:
        real = os.path.realpath(os.path.abspath(raw))
        norm = os.path.normcase(real)
        root = os.path.normcase(os.path.realpath(os.path.abspath(HANDOFF_DIR)))
        if not norm.startswith(root.rstrip(os.sep) + os.sep):
            return False
        if not os.path.isfile(real):
            return False
        os.remove(real)
        return True
    except OSError:
        return False


def is_path_in_handoff_dir(raw_path: Any) -> bool:
    """Return True iff raw_path resolves inside (or equals) HANDOFF_DIR."""
    raw = str(raw_path or "").strip()
    if not raw:
        return False
    try:
        norm = os.path.normcase(os.path.realpath(os.path.abspath(raw)))
        root = os.path.normcase(os.path.realpath(os.path.abspath(HANDOFF_DIR)))
    except OSError:
        return False
    return norm == root or norm.startswith(root.rstrip(os.sep) + os.sep)


def _pop_scene_handoff_prop() -> str:
    if not HAS_BPY:
        return ""
    scene = getattr(bpy.context, "scene", None)
    if scene is None:
        return ""
    try:
        if HANDOFF_ORIG_PROP in scene:
            val = str(scene[HANDOFF_ORIG_PROP] or "").strip()
            del scene[HANDOFF_ORIG_PROP]
            return val
    except (KeyError, TypeError, AttributeError):
        pass
    return ""


def set_handoff_original_filepath(path: str) -> None:
    """Record the original .blend filepath restored across GUI handoff (never inside HANDOFF_DIR)."""
    global _handoff_original_filepath
    candidate = str(path or "").strip()
    if candidate and is_path_in_handoff_dir(candidate):
        candidate = ""
    popped = _pop_scene_handoff_prop()
    if not candidate and popped and not is_path_in_handoff_dir(popped):
        candidate = popped
    _handoff_original_filepath = candidate


def get_handoff_original_filepath() -> str:
    """Return cached original .blend path, popping the scene custom property backup if needed."""
    global _handoff_original_filepath
    if _handoff_original_filepath and not is_path_in_handoff_dir(_handoff_original_filepath):
        return _handoff_original_filepath
    popped = _pop_scene_handoff_prop()
    if popped and not is_path_in_handoff_dir(popped):
        _handoff_original_filepath = popped
        return popped
    return ""


def cleanup_stale_handoff_blends(max_age_seconds: float = 600.0) -> int:
    """Delete stale .blend files strictly inside HANDOFF_DIR. Returns count removed."""
    if not os.path.isdir(HANDOFF_DIR):
        return 0
    root_norm = os.path.normcase(os.path.realpath(os.path.abspath(HANDOFF_DIR))).rstrip(os.sep) + os.sep
    removed = 0
    now = time.time()
    try:
        entries = os.listdir(HANDOFF_DIR)
    except OSError:
        return 0
    for fn in entries:
        if not fn.lower().endswith(".blend"):
            continue
        full = os.path.join(HANDOFF_DIR, fn)
        try:
            real_path = os.path.realpath(os.path.abspath(full))
            if not os.path.normcase(real_path).startswith(root_norm):
                continue
            if not os.path.isfile(real_path):
                continue
            st = os.stat(real_path)
            if max_age_seconds <= 0.0 or (now - st.st_mtime) >= max_age_seconds:
                os.remove(real_path)
                removed += 1
        except OSError:
            continue
    return removed


def filter_io_options(raw_options: Any) -> dict[str, Any]:
    """Keep only allowlisted scalar options for Blender import/export operators."""
    if not isinstance(raw_options, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in raw_options.items():
        if isinstance(k, str) and k in SAFE_IO_OPTIONS and isinstance(v, (bool, int, float, str)):
            out[k] = v
    return out


def _is_relative_escape(raw_path: str) -> bool:
    """Reject paths attempting parent directory traversal ('..')."""
    if not raw_path:
        return False
    parts = raw_path.replace("\\", "/").split("/")
    return ".." in parts


def _resolve_path(raw_path: str, default_dir: str, default_stem: str, default_ext: str) -> str:
    raw = str(raw_path or "").strip()
    if not raw:
        return safe_host_path("", base_dir=default_dir, default_stem=default_stem, default_ext=default_ext, create_parent=True)
    if os.path.isabs(raw):
        return safe_host_path(raw, base_dir=default_dir, default_ext=default_ext, create_parent=True)
    if _is_relative_escape(raw):
        raise ValueError("Path traversal ('..') is not allowed")
    return safe_host_path(_safe_filename(raw, default_stem, default_ext), base_dir=default_dir, create_parent=True)


def _probe_image_size(data: bytes) -> tuple[int, int]:
    """Read width/height from PNG or JPEG headers without external dependencies."""
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", data[16:24])
        return int(w), int(h)
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        n = len(data)
        while i + 9 < n:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                return int(w), int(h)
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                i += 2
                continue
            if i + 4 > n:
                break
            seg_len = struct.unpack(">H", data[i + 2 : i + 4])[0]
            if seg_len < 2:
                break
            i += 2 + seg_len
    return 1024, 1024


class FileOpsHandler:
    """Handles Blender 5.3 file lifecycle and multi-format asset I/O."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine

    def _reset_engine_caches(self) -> None:
        self.engine._edit_mode_objects.clear()
        self.engine._selection_store.clear()
        self.engine._explicit_mode_override = ""
        self.engine._solo_active = ""
        self.engine._last_op_record = None
        if hasattr(self.engine, "_open_drag_undo"):
            self.engine._open_drag_undo.clear()
        if hasattr(self.engine, "rig_ops"):
            self.engine.rig_ops._bone_sel.clear()
        if hasattr(self.engine, "uv_paint"):
            self.engine.uv_paint._canvases.clear()
            self.engine.uv_paint._checker_backup.clear()
            self.engine.uv_paint._active_weight_group.clear()
        if hasattr(self.engine, "anim_ops"):
            self.engine.anim_ops._pose_clipboard = None

    def op_new_scene(self, params: dict[str, Any]) -> Any:
        global _handoff_original_filepath
        from mesh_ops import OpResult

        if params.get("_sender_is_host") is False:
            return OpResult(
                False,
                "new_scene",
                "",
                "Only the session host can create a new scene.",
                self.engine.revision,
                [],
                [],
            )

        add_starter = bool(params.get("add_starter_cube", True))
        bpy.ops.wm.read_factory_settings(use_empty=True)
        _handoff_original_filepath = ""
        self._reset_engine_caches()
        self.engine.clear_undo_stacks()
        if add_starter:
            self.engine._create_primitive_internal("cube", name="Cube", pos_godot=[0.0, 0.5, 0.0], size=1.0)
        self.engine.revision += 1
        return OpResult(
            True,
            "new_scene",
            "",
            "Created fresh scene" + (" with starter Cube" if add_starter else " (empty)"),
            self.engine.revision,
            [o.name for o in self.engine._get_mesh_objects()],
            [],
            full_sync=True,
        )

    def op_open_blend(self, params: dict[str, Any]) -> Any:
        global _handoff_original_filepath
        from mesh_ops import OpResult

        if params.get("_sender_is_host") is False:
            return OpResult(
                False,
                "open_blend",
                "",
                "Only the session host can open a .blend file.",
                self.engine.revision,
                [],
                [],
            )

        _ensure_dirs()
        req_dir = str(params.get("directory", "")).strip()
        try:
            base_dir = safe_host_path(req_dir, base_dir=SAVES_DIR, is_dir=True) if req_dir else SAVES_DIR
        except ValueError as exc:
            return OpResult(False, "open_blend", "", str(exc), self.engine.revision, [], [])
        if not os.path.isdir(base_dir):
            return OpResult(False, "open_blend", "", f"Directory not found: {base_dir}", self.engine.revision, [], [])
        raw_path = str(params.get("path", "")).strip()
        if not raw_path:
            blends = sorted(
                [os.path.join(base_dir, f) for f in os.listdir(base_dir) if f.lower().endswith(".blend")],
                key=os.path.getmtime,
                reverse=True,
            )
            if not blends:
                return OpResult(False, "open_blend", "", f"No .blend files found in {base_dir}", self.engine.revision, [], [])
            path = blends[0]
        else:
            try:
                path = safe_host_path(raw_path, base_dir=base_dir, default_ext=".blend")
            except ValueError as exc:
                return OpResult(False, "open_blend", "", str(exc), self.engine.revision, [], [])

        if not os.path.isfile(path):
            return OpResult(False, "open_blend", "", f"File not found: {path}", self.engine.revision, [], [])

        try:
            bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
        except Exception as exc:
            return OpResult(False, "open_blend", "", f"Failed to open .blend '{os.path.basename(path)}': {exc}", self.engine.revision, [], [])
        if is_path_in_handoff_dir(path):
            set_handoff_original_filepath("")
        else:
            _pop_scene_handoff_prop()
            _handoff_original_filepath = ""
        self._reset_engine_caches()
        self.engine.clear_undo_stacks()
        self.engine.revision += 1
        return OpResult(
            True,
            "open_blend",
            "",
            f"Opened '{os.path.basename(path)}'",
            self.engine.revision,
            [o.name for o in self.engine._get_mesh_objects()],
            [],
            full_sync=True,
        )

    def op_save_blend(self, params: dict[str, Any], save_as: bool = False) -> Any:
        global _handoff_original_filepath
        from mesh_ops import OpResult

        op_name = "save_as" if save_as else "save_blend"
        if params.get("_sender_is_host") is False:
            return OpResult(
                False,
                op_name,
                "",
                "Only the session host can save the .blend file.",
                self.engine.revision,
                [],
                [],
            )

        _ensure_dirs()
        req_dir = str(params.get("directory", "")).strip()
        raw_name = str(params.get("path") or params.get("filename") or "").strip()
        try:
            target_dir = safe_host_path(req_dir, base_dir=SAVES_DIR, is_dir=True) if req_dir else SAVES_DIR
            if not os.path.isdir(target_dir):
                target_dir = SAVES_DIR
            if _is_relative_escape(raw_name):
                raise ValueError("Path traversal ('..') is not allowed")
            if not save_as and not raw_name:
                cur_fp = str(getattr(bpy.data, "filepath", "") or "").strip()
                if cur_fp and is_path_in_handoff_dir(cur_fp):
                    restored = get_handoff_original_filepath()
                    if restored and not is_path_in_handoff_dir(restored):
                        out_path = safe_host_path(restored, base_dir=SAVES_DIR, default_ext=".blend", create_parent=True)
                    else:
                        out_path = _resolve_path("", target_dir, "spatialblend_scene", ".blend")
                elif cur_fp:
                    out_path = safe_host_path(cur_fp, base_dir=SAVES_DIR, default_ext=".blend", create_parent=True)
                else:
                    out_path = _resolve_path("", target_dir, "spatialblend_scene", ".blend")
            else:
                out_path = _resolve_path(raw_name, target_dir, "spatialblend_scene", ".blend")
            if is_path_in_handoff_dir(out_path):
                raise ValueError("Cannot save user .blend inside internal .handoff directory")
        except ValueError as exc:
            return OpResult(False, op_name, "", str(exc), self.engine.revision, [], [])

        for img in bpy.data.images:
            if getattr(img, "type", "") == "IMAGE" and getattr(img, "has_data", False):
                if getattr(img, "is_dirty", False) or getattr(img, "source", "") == "GENERATED" or (getattr(img, "packed_file", None) is None and not getattr(img, "filepath", "")):
                    try:
                        img.pack()
                    except Exception as exc:
                        logger.warning(
                            "Failed to pack image '%s' before saving '%s': %s",
                            getattr(img, "name", "?"),
                            os.path.basename(out_path),
                            exc,
                        )

        with self.engine._ctx_override():
            bpy.ops.wm.save_as_mainfile(filepath=out_path)
        _pop_scene_handoff_prop()
        _handoff_original_filepath = ""
        return OpResult(
            True,
            op_name,
            "",
            f"Saved .blend -> {out_path}",
            self.engine.revision,
            [],
            [],
            extra_events=[{"type": "file_saved", "path": out_path, "filename": os.path.basename(out_path)}],
        )

    def op_prepare_gui_handoff(self, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        if not self.engine.is_sender_host(params):
            return OpResult(
                False,
                "prepare_gui_handoff",
                "",
                "Only the session host can toggle Blender GUI mode.",
                self.engine.revision,
                [],
                [],
            )

        os.makedirs(HANDOFF_DIR, exist_ok=True)
        raw_name = str(params.get("path") or params.get("filename") or "").strip()
        try:
            handoff_path = safe_host_path(
                raw_name,
                base_dir=HANDOFF_DIR,
                default_stem="spatialblend_handoff",
                default_ext=".blend",
                create_parent=True,
            )
        except ValueError as exc:
            return OpResult(False, "prepare_gui_handoff", "", str(exc), self.engine.revision, [], [])

        for img in bpy.data.images:
            if getattr(img, "type", "") == "IMAGE" and getattr(img, "has_data", False):
                if (
                    getattr(img, "is_dirty", False)
                    or getattr(img, "source", "") == "GENERATED"
                    or (getattr(img, "packed_file", None) is None and not getattr(img, "filepath", ""))
                ):
                    try:
                        img.pack()
                    except Exception as exc:
                        logger.warning(
                            "Failed to pack image '%s' before GUI handoff: %s",
                            getattr(img, "name", "?"),
                            exc,
                        )

        original_filepath = str(getattr(bpy.data, "filepath", "") or "")
        if is_path_in_handoff_dir(original_filepath):
            original_filepath = get_handoff_original_filepath()

        scene = self.engine._scene()
        had_orig_prop = HANDOFF_ORIG_PROP in scene
        prev_orig_prop = scene[HANDOFF_ORIG_PROP] if had_orig_prop else None
        try:
            scene[HANDOFF_ORIG_PROP] = original_filepath
            with self.engine._ctx_override():
                bpy.ops.wm.save_as_mainfile(
                    filepath=handoff_path,
                    copy=True,
                    check_existing=False,
                    relative_remap=True,
                )
        except Exception as exc:
            return OpResult(
                False,
                "prepare_gui_handoff",
                "",
                f"Failed to save handoff scene: {exc}",
                self.engine.revision,
                [],
                [],
            )
        finally:
            if had_orig_prop:
                scene[HANDOFF_ORIG_PROP] = prev_orig_prop
            elif HANDOFF_ORIG_PROP in scene:
                del scene[HANDOFF_ORIG_PROP]

        was_background = bool(getattr(bpy.app, "background", True))
        target_gui = bool(params.get("target_gui", was_background))
        return OpResult(
            True,
            "prepare_gui_handoff",
            "",
            f"Prepared handoff scene ({'GUI' if target_gui else 'Headless'})",
            self.engine.revision,
            [],
            [],
            data={
                "handoff_path": handoff_path,
                "original_filepath": original_filepath,
                "was_background": was_background,
                "target_gui": target_gui,
                "shutdown": bool(params.get("shutdown", True)),
            },
            extra_events=[{
                "type": "gui_handoff_ready",
                "handoff_path": handoff_path,
                "original_filepath": original_filepath,
                "was_background": was_background,
                "target_gui": target_gui,
            }],
        )

    def op_import_asset(self, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        _ensure_dirs()
        req_dir = str(params.get("directory", "")).strip()
        try:
            safe_req_dir = safe_host_path(req_dir, base_dir=EXPORTS_DIR, is_dir=True) if req_dir else ""
        except ValueError as exc:
            return OpResult(False, "import_asset", "", str(exc), self.engine.revision, [], [])
        raw_path = str(params.get("path") or params.get("filename") or "").strip()
        if not raw_path:
            supported = (".glb", ".gltf", ".obj", ".fbx", ".usd", ".usdc", ".usda", ".stl")
            candidates: list[str] = []
            search_dirs = [d for d in (safe_req_dir, EXPORTS_DIR, SAVES_DIR) if d and os.path.isdir(d)]
            for d in search_dirs:
                for fn in os.listdir(d):
                    if fn.lower().endswith(supported):
                        candidates.append(os.path.join(d, fn))
            candidates.sort(key=os.path.getmtime, reverse=True)
            if not candidates:
                return OpResult(
                    False,
                    "import_asset",
                    "",
                    f"No .glb/.obj/.fbx/.usd/.stl files found in {safe_req_dir or EXPORTS_DIR}",
                    self.engine.revision,
                    [],
                    [],
                )
            path = candidates[0]
        else:
            base_imp = safe_req_dir if (safe_req_dir and os.path.isdir(safe_req_dir)) else EXPORTS_DIR
            try:
                path = safe_host_path(raw_path, base_dir=base_imp)
            except ValueError as exc:
                return OpResult(False, "import_asset", "", str(exc), self.engine.revision, [], [])

        if not os.path.isfile(path):
            return OpResult(False, "import_asset", "", f"Import file not found: {path}", self.engine.revision, [], [])

        ext = os.path.splitext(path)[1].lower()
        if ext not in (".glb", ".gltf", ".obj", ".fbx", ".usd", ".usdc", ".usda", ".stl"):
            return OpResult(False, "import_asset", "", f"Unsupported import format '{ext}'", self.engine.revision, [], [])
        self.engine._push_undo()
        before = set(bpy.data.objects.keys())

        try:
            with self.engine._ctx_override():
                if ext in (".glb", ".gltf"):
                    bpy.ops.import_scene.gltf(filepath=path)
                elif ext == ".obj":
                    bpy.ops.wm.obj_import(filepath=path)
                elif ext == ".fbx":
                    bpy.ops.import_scene.fbx(filepath=path)
                elif ext in (".usd", ".usdc", ".usda"):
                    bpy.ops.wm.usd_import(filepath=path)
                elif ext == ".stl":
                    bpy.ops.wm.stl_import(filepath=path)
                else:
                    return OpResult(False, "import_asset", "", f"Unsupported import format '{ext}'", self.engine.revision, [], [])
        except Exception as exc:
            return OpResult(False, "import_asset", "", f"Import failed ({ext}): {exc}", self.engine.revision, [], [])

        added = [name for name in bpy.data.objects.keys() if name not in before]
        self.engine.revision += 1
        return OpResult(
            True,
            "import_asset",
            added[0] if added else "",
            f"Imported {len(added)} object(s) from '{os.path.basename(path)}'",
            self.engine.revision,
            [o.name for o in self.engine._get_mesh_objects()],
            [],
            full_sync=True,
        )

    def op_export_asset(self, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        if params.get("_sender_is_host") is False:
            return OpResult(
                False,
                "export_asset",
                "",
                "Only the session host can export assets.",
                self.engine.revision,
                [],
                [],
            )

        _ensure_dirs()
        fmt = str(params.get("format", "glb")).lower().lstrip(".")
        ext_map = {
            "glb": ".glb",
            "gltf": ".gltf",
            "obj": ".obj",
            "fbx": ".fbx",
            "usd": ".usdc",
            "usdc": ".usdc",
            "usda": ".usda",
            "stl": ".stl",
        }
        ext = ext_map.get(fmt, ".glb")
        req_dir = str(params.get("directory", "")).strip()
        raw_out_name = str(params.get("path") or params.get("filename") or "").strip()
        try:
            target_exp = safe_host_path(req_dir, base_dir=EXPORTS_DIR, is_dir=True) if req_dir else EXPORTS_DIR
            if not os.path.isdir(target_exp):
                target_exp = EXPORTS_DIR
            if _is_relative_escape(raw_out_name):
                raise ValueError("Path traversal ('..') is not allowed")
            out_path = _resolve_path(raw_out_name, target_exp, "spatialblend_export", ext)
        except ValueError as exc:
            return OpResult(False, "export_asset", "", str(exc), self.engine.revision, [], [])

        try:
            with self.engine._ctx_override():
                if ext == ".glb":
                    bpy.ops.export_scene.gltf(filepath=out_path, export_format="GLB")
                elif ext == ".gltf":
                    bpy.ops.export_scene.gltf(filepath=out_path, export_format="GLTF_SEPARATE")
                elif ext == ".obj":
                    bpy.ops.wm.obj_export(filepath=out_path)
                elif ext == ".fbx":
                    bpy.ops.export_scene.fbx(filepath=out_path)
                elif ext in (".usdc", ".usda"):
                    bpy.ops.wm.usd_export(filepath=out_path)
                elif ext == ".stl":
                    bpy.ops.wm.stl_export(filepath=out_path)
        except Exception as exc:
            return OpResult(False, "export_asset", "", f"Export failed ({ext}): {exc}", self.engine.revision, [], [])

        return OpResult(
            True,
            "export_asset",
            "",
            f"Exported {ext.upper()} -> {out_path}",
            self.engine.revision,
            [],
            [],
            extra_events=[{"type": "file_exported", "path": out_path, "format": fmt, "filename": os.path.basename(out_path)}],
        )

    def op_list_files(self, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        _ensure_dirs()
        category = str(params.get("category", "all")).lower()
        req_dir = str(params.get("directory", "")).strip()
        custom_dir = ""
        if req_dir:
            try:
                cand_dir = safe_host_path(req_dir, base_dir=SAVES_DIR, is_dir=True)
                custom_dir = cand_dir if os.path.isdir(cand_dir) else ""
            except ValueError as exc:
                return OpResult(False, "list_files", "", str(exc), self.engine.revision, [], [])
        dir_map = {
            "saves": (custom_dir or SAVES_DIR, (".blend",)),
            "exports": (custom_dir or EXPORTS_DIR, (".glb", ".gltf", ".obj", ".fbx", ".usd", ".usdc", ".usda", ".stl")),
            "references": (custom_dir or REFERENCES_DIR, (".png", ".jpg", ".jpeg")),
            "renders": (custom_dir or RENDERS_DIR, (".png", ".jpg", ".jpeg")),
        }

        listing: dict[str, list[dict[str, Any]]] = {}
        keys = list(dir_map.keys()) if category == "all" else [category] if category in dir_map else ["saves"]
        for key in keys:
            folder, exts = dir_map[key]
            items: list[dict[str, Any]] = []
            if os.path.isdir(folder):
                for fn in sorted(os.listdir(folder)):
                    if fn.lower().endswith(exts):
                        full = os.path.join(folder, fn)
                        try:
                            st = os.stat(full)
                            items.append({
                                "name": fn,
                                "path": full,
                                "size_bytes": st.st_size,
                                "mtime": round(st.st_mtime, 1),
                            })
                        except OSError:
                            pass
            items.sort(key=lambda x: x["mtime"], reverse=True)
            listing[key] = items[:40]

        current_blend = (
            get_handoff_original_filepath()
            if is_path_in_handoff_dir(getattr(bpy.data, "filepath", ""))
            else (bpy.data.filepath or "")
        )
        return OpResult(
            True,
            "list_files",
            "",
            f"Listed project files ({category})",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "file_list_result",
                "category": category,
                "current_blend": current_blend,
                "files": listing,
            }],
        )

    def op_load_reference_image(self, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        _ensure_dirs()
        req_dir = str(params.get("directory", "")).strip()
        try:
            ref_dir = safe_host_path(req_dir, base_dir=REFERENCES_DIR, is_dir=True) if req_dir else REFERENCES_DIR
        except ValueError as exc:
            return OpResult(False, "load_reference_image", "", str(exc), self.engine.revision, [], [])
        if not os.path.isdir(ref_dir):
            ref_dir = REFERENCES_DIR
        raw_path = str(params.get("path") or params.get("filename") or "").strip()
        if not raw_path:
            imgs = sorted(
                [
                    os.path.join(ref_dir, f)
                    for f in os.listdir(ref_dir)
                    if f.lower().endswith((".png", ".jpg", ".jpeg"))
                ],
                key=os.path.getmtime,
                reverse=True,
            )
            if not imgs:
                return OpResult(
                    False,
                    "load_reference_image",
                    "",
                    f"Place PNG/JPG images in {ref_dir} (or pass full path)",
                    self.engine.revision,
                    [],
                    [],
                )
            path = imgs[0]
        else:
            try:
                path = safe_host_path(raw_path, base_dir=ref_dir)
            except ValueError as exc:
                return OpResult(False, "load_reference_image", "", str(exc), self.engine.revision, [], [])

        if not os.path.isfile(path):
            return OpResult(False, "load_reference_image", "", f"Reference image not found: {path}", self.engine.revision, [], [])

        ext = os.path.splitext(path)[1].lower()
        if ext not in (".png", ".jpg", ".jpeg"):
            return OpResult(False, "load_reference_image", "", "Reference image must be PNG or JPG", self.engine.revision, [], [])

        with open(path, "rb") as f:
            raw_bytes = f.read()
        if len(raw_bytes) > 8 * 1024 * 1024:
            return OpResult(False, "load_reference_image", "", "Reference image exceeds 8 MiB limit", self.engine.revision, [], [])

        w, h = _probe_image_size(raw_bytes)
        b64 = base64.b64encode(raw_bytes).decode("ascii")
        fmt = "png" if ext == ".png" else "jpg"
        return OpResult(
            True,
            "load_reference_image",
            os.path.basename(path),
            f"Loaded reference image '{os.path.basename(path)}' ({w}x{h})",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "reference_image_result",
                "name": os.path.basename(path),
                "path": path,
                "format": fmt,
                "width": w,
                "height": h,
                "image_base64": b64,
            }],
        )
