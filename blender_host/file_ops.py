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

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAVES_DIR = os.path.join(PROJECT_ROOT, "saves")
EXPORTS_DIR = os.path.join(PROJECT_ROOT, "exports")
REFERENCES_DIR = os.path.join(PROJECT_ROOT, "references")
RENDERS_DIR = os.path.join(PROJECT_ROOT, "renders")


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


def _is_relative_escape(raw_path: str) -> bool:
    """Reject relative paths attempting parent directory traversal ('..')."""
    if not raw_path or os.path.isabs(raw_path):
        return False
    parts = raw_path.replace("\\", "/").split("/")
    return ".." in parts
def _resolve_path(raw_path: str, default_dir: str, default_stem: str, default_ext: str) -> str:
    _ensure_dirs()
    raw = str(raw_path or "").strip()
    if not raw:
        return os.path.join(default_dir, _safe_filename("", default_stem, default_ext))
    if os.path.isabs(raw):
        parent = os.path.dirname(raw)
        if parent:
            os.makedirs(parent, exist_ok=True)
        return raw
    return os.path.join(default_dir, _safe_filename(raw, default_stem, default_ext))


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
        from mesh_ops import OpResult

        self.engine._push_undo()
        add_starter = bool(params.get("add_starter_cube", True))
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self._reset_engine_caches()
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
        from mesh_ops import OpResult

        _ensure_dirs()
        req_dir = str(params.get("directory", "")).strip()
        base_dir = req_dir if (req_dir and os.path.isdir(req_dir)) else SAVES_DIR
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
            if _is_relative_escape(raw_path):
                return OpResult(False, "open_blend", "", "Path traversal ('..') is not allowed", self.engine.revision, [], [])
            path = raw_path if os.path.isabs(raw_path) else os.path.join(base_dir, raw_path)
            if not path.lower().endswith(".blend"):
                path += ".blend"

        if not os.path.isfile(path):
            return OpResult(False, "open_blend", "", f"File not found: {path}", self.engine.revision, [], [])

        try:
            bpy.ops.wm.open_mainfile(filepath=path, use_scripts=False)
        except Exception as exc:
            return OpResult(False, "open_blend", "", f"Failed to open .blend '{os.path.basename(path)}': {exc}", self.engine.revision, [], [])
        self._reset_engine_caches()
        self.engine._undo_stack.clear()
        self.engine._redo_stack.clear()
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
        from mesh_ops import OpResult

        _ensure_dirs()
        req_dir = str(params.get("directory", "")).strip()
        target_dir = req_dir if (req_dir and os.path.isdir(req_dir)) else SAVES_DIR
        raw_name = str(params.get("path") or params.get("filename") or "").strip()
        if _is_relative_escape(raw_name):
            return OpResult(False, "save_as" if save_as else "save_blend", "", "Path traversal ('..') is not allowed", self.engine.revision, [], [])
        if not save_as and not raw_name and bpy.data.filepath:
            out_path = bpy.data.filepath
        else:
            out_path = _resolve_path(raw_name, target_dir, "spatialblend_scene", ".blend")

        for img in bpy.data.images:
            if getattr(img, "type", "") == "IMAGE" and getattr(img, "has_data", False):
                if getattr(img, "is_dirty", False) or getattr(img, "source", "") == "GENERATED" or (getattr(img, "packed_file", None) is None and not getattr(img, "filepath", "")):
                    try:
                        img.pack()
                    except Exception:
                        pass

        with self.engine._ctx_override():
            bpy.ops.wm.save_as_mainfile(filepath=out_path)
        return OpResult(
            True,
            "save_as" if save_as else "save_blend",
            "",
            f"Saved .blend -> {out_path}",
            self.engine.revision,
            [],
            [],
            extra_events=[{"type": "file_saved", "path": out_path, "filename": os.path.basename(out_path)}],
        )

    def op_import_asset(self, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        _ensure_dirs()
        req_dir = str(params.get("directory", "")).strip()
        raw_path = str(params.get("path") or params.get("filename") or "").strip()
        if not raw_path:
            supported = (".glb", ".gltf", ".obj", ".fbx", ".usd", ".usdc", ".usda", ".stl")
            candidates: list[str] = []
            search_dirs = [d for d in (req_dir, EXPORTS_DIR, SAVES_DIR) if d and os.path.isdir(d)]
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
                    f"No .glb/.obj/.fbx/.usd/.stl files found in {req_dir or EXPORTS_DIR}",
                    self.engine.revision,
                    [],
                    [],
                )
            path = candidates[0]
        else:
            if _is_relative_escape(raw_path):
                return OpResult(False, "import_asset", "", "Path traversal ('..') is not allowed", self.engine.revision, [], [])
            base_imp = req_dir if (req_dir and os.path.isdir(req_dir)) else EXPORTS_DIR
            path = raw_path if os.path.isabs(raw_path) else os.path.join(base_imp, raw_path)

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
        target_exp = req_dir if (req_dir and os.path.isdir(req_dir)) else EXPORTS_DIR
        raw_out_name = str(params.get("path") or params.get("filename") or "").strip()
        if _is_relative_escape(raw_out_name):
            return OpResult(False, "export_asset", "", "Path traversal ('..') is not allowed", self.engine.revision, [], [])
        out_path = _resolve_path(
            raw_out_name,
            target_exp,
            "spatialblend_export",
            ext,
        )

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
        custom_dir = req_dir if (req_dir and os.path.isdir(req_dir)) else ""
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
                "current_blend": bpy.data.filepath or "",
                "files": listing,
            }],
        )

    def op_load_reference_image(self, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        _ensure_dirs()
        req_dir = str(params.get("directory", "")).strip()
        ref_dir = req_dir if (req_dir and os.path.isdir(req_dir)) else REFERENCES_DIR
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
            if _is_relative_escape(raw_path):
                return OpResult(False, "load_reference_image", "", "Path traversal ('..') is not allowed", self.engine.revision, [], [])
            path = raw_path if os.path.isabs(raw_path) else os.path.join(ref_dir, raw_path)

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
