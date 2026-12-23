#!/usr/bin/env python3
"""
SpatialBlend v2 — Scene Tree, Outliner, Primitives, Lights, Cameras & Swatches (Blender 5.3).

Strictly compliant with Blender 5.3 Python API:
  - Native `bpy.ops.mesh.primitive_quad_sphere_add` Quad-Sphere primitive
  - Bounding proxy support for native 3D Gaussian Splats
  - Outliner Collections, Visibility (Eye), Selection Lock, Parent/Unparent, Rename, Reorder
  - Modifier Drag-to-Slot Reference Target Binding + Boolean solver='FLOAT'
  - Lights (`POINT`, `SPOT`, `SUN`, `AREA` -> Godot 4.7 AreaLight3D)
  - Live Camera Viewfinder Preview snapshots via `BLENDER_EEVEE`
"""

from __future__ import annotations

import base64
import math
import os
import tempfile
from typing import Any

try:
    import bmesh
    import bpy
    from mathutils import Quaternion, Vector

    HAS_BPY = True
except ImportError:
    bmesh = None  # type: ignore[assignment]
    bpy = None  # type: ignore[assignment]
    Quaternion = Vector = None  # type: ignore[assignment]
    HAS_BPY = False


MATERIAL_SWATCHES: dict[str, dict[str, Any]] = {
    "clay": {"color": [0.76, 0.72, 0.68, 1.0], "metallic": 0.0, "roughness": 0.72, "emission": 0.0},
    "chrome": {"color": [0.92, 0.94, 0.96, 1.0], "metallic": 1.0, "roughness": 0.08, "emission": 0.0},
    "gold": {"color": [0.96, 0.76, 0.30, 1.0], "metallic": 0.96, "roughness": 0.18, "emission": 0.0},
    "plastic_cyan": {"color": [0.22, 0.78, 0.96, 1.0], "metallic": 0.0, "roughness": 0.28, "emission": 0.0},
    "coral_red": {"color": [0.94, 0.32, 0.30, 1.0], "metallic": 0.0, "roughness": 0.36, "emission": 0.0},
    "emerald": {"color": [0.16, 0.80, 0.56, 1.0], "metallic": 0.05, "roughness": 0.32, "emission": 0.0},
    "matte_dark": {"color": [0.14, 0.16, 0.20, 1.0], "metallic": 0.0, "roughness": 0.85, "emission": 0.0},
    "skin": {"color": [0.88, 0.68, 0.56, 1.0], "metallic": 0.0, "roughness": 0.52, "emission": 0.0},
    "neon_glow": {"color": [0.26, 0.92, 1.0, 1.0], "metallic": 0.0, "roughness": 0.2, "emission": 3.5},
    "glass": {"color": [0.88, 0.96, 1.0, 0.45], "metallic": 0.0, "roughness": 0.05, "emission": 0.0, "transmission": 0.92},
}


class SceneTreeHandler:
    """Manages Outliner hierarchy, Collections, Blender 5.3 primitives, Lights, Cameras & Modifiers."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine

    # ------------------------------------------------------------------
    # Rich Outliner & Collections Snapshot
    # ------------------------------------------------------------------

    def build_collections_snapshot(self) -> list[dict[str, Any]]:
        scene = self.engine._scene()
        out: list[dict[str, Any]] = []

        def _walk(col: Any, parent_name: str, depth: int) -> None:
            objs = sorted(
                list(col.objects),
                key=lambda o: (int(o.get("sb_outliner_order", 10000)), o.name.lower()),
            )
            out.append({
                "name": col.name,
                "parent": parent_name,
                "depth": depth,
                "hide_viewport": bool(col.hide_viewport),
                "objects": [o.name for o in objs],
            })
            for child in col.children:
                _walk(child, col.name, depth + 1)

        _walk(scene.collection, "", 0)
        return out

    def build_outliner_entries(self) -> list[dict[str, Any]]:
        scene = self.engine._scene()
        ordered = sorted(
            list(scene.objects),
            key=lambda o: (int(o.get("sb_outliner_order", 10000)), o.name.lower()),
        )
        entries: list[dict[str, Any]] = []
        for idx, o in enumerate(ordered):
            col_names = [c.name for c in o.users_collection] if hasattr(o, "users_collection") else []
            entries.append({
                "id": o.name,
                "type": o.type,
                "visible": not o.hide_viewport,
                "locked": bool(o.hide_select),
                "parent": o.parent.name if o.parent else "",
                "parent_bone": o.parent_bone if (o.parent and o.parent_type == "BONE") else "",
                "collection": col_names[0] if col_names else scene.collection.name,
                "order": int(o.get("sb_outliner_order", idx)),
                "is_cutter": bool(o.get("sb_is_cutter", False)),
                "is_splat_proxy": bool(o.get("sb_is_splat_proxy", False)),
                "modifiers_count": len(o.modifiers) if hasattr(o, "modifiers") else 0,
            })
        return entries

    # ------------------------------------------------------------------
    # Outliner Operations (Eye, Lock, Rename, Parent, Unparent, Reorder, Collections)
    # ------------------------------------------------------------------

    def op_toggle_lock(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = bpy.data.objects.get(object_id)
        if obj is None:
            return OpResult(False, "set_lock", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        if "locked" in params:
            new_locked = bool(params["locked"])
        else:
            new_locked = not bool(obj.hide_select)
        if bool(obj.hide_select) == new_locked:
            return OpResult(
                True,
                "set_lock",
                obj.name,
                f"'{obj.name}' selection {'locked' if new_locked else 'unlocked'}",
                self.engine.revision,
                [],
                [],
            )
        self.engine._push_undo()
        obj.hide_select = new_locked
        self.engine.revision += 1
        return OpResult(
            True,
            "set_lock",
            obj.name,
            f"'{obj.name}' selection {'locked' if obj.hide_select else 'unlocked'}",
            self.engine.revision,
            [],
            [],
        )

    def op_rename_object(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = bpy.data.objects.get(object_id)
        if obj is None:
            return OpResult(False, "rename_object", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        new_name = str(params.get("new_name", "")).strip()[:60]
        if not new_name:
            return OpResult(False, "rename_object", object_id, "New name cannot be empty", self.engine.revision, [], [])
        old_name = obj.name
        if old_name == new_name:
            return OpResult(True, "rename_object", obj.name, "Name unchanged", self.engine.revision, [], [])
        self.engine._push_undo()
        obj.name = new_name
        actual_name = obj.name
        # Migrate internal engine caches from old_name -> actual_name
        if old_name in self.engine._edit_mode_objects:
            self.engine._edit_mode_objects.discard(old_name)
            self.engine._edit_mode_objects.add(actual_name)
        if old_name in self.engine._selection_store:
            self.engine._selection_store[actual_name] = self.engine._selection_store.pop(old_name)
        if old_name in self.engine.rig_ops._bone_sel:
            self.engine.rig_ops._bone_sel[actual_name] = self.engine.rig_ops._bone_sel.pop(old_name)
        if old_name in self.engine.uv_paint._active_weight_group:
            self.engine.uv_paint._active_weight_group[actual_name] = self.engine.uv_paint._active_weight_group.pop(old_name)
        if self.engine._solo_active == old_name:
            self.engine._solo_active = actual_name
        self.engine._pending_renamed = {"old_id": old_name, "new_id": actual_name}
        self.engine.revision += 1
        dirty = [obj.name] if obj.type in ("MESH", "CURVE") else []
        return OpResult(
            True,
            "rename_object",
            obj.name,
            f"Renamed '{old_name}' -> '{obj.name}'",
            self.engine.revision,
            dirty,
            [old_name],
        )

    def op_parent_object(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        child = bpy.data.objects.get(object_id)
        parent_id = str(params.get("parent_id", "")).strip()
        if child is None:
            return OpResult(False, "parent_object", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        self.engine._push_undo()
        if not parent_id:
            mw = child.matrix_world.copy()
            child.parent = None
            child.parent_type = "OBJECT"
            child.parent_bone = ""
            child.matrix_world = mw
            self.engine.revision += 1
            return OpResult(True, "parent_object", child.name, f"Unparented '{child.name}' (Keep Transform)", self.engine.revision, [child.name] if child.type == "MESH" else [], [])

        parent = bpy.data.objects.get(parent_id)
        if parent is None or parent == child:
            return OpResult(False, "parent_object", object_id, f"Invalid parent '{parent_id}'", self.engine.revision, [], [])
        # Guard against cycles
        walk = parent
        while walk is not None:
            if walk == child:
                return OpResult(False, "parent_object", object_id, "Cannot create cyclic parent relationship", self.engine.revision, [], [])
            walk = walk.parent

        mw = child.matrix_world.copy()
        child.parent = parent
        child.parent_type = "OBJECT"
        child.matrix_parent_inverse = parent.matrix_world.inverted_safe()
        child.matrix_world = mw
        self.engine.revision += 1
        return OpResult(
            True,
            "parent_object",
            child.name,
            f"Parented '{child.name}' -> '{parent.name}'",
            self.engine.revision,
            [child.name] if child.type == "MESH" else [],
            [],
        )

    def op_reorder_outliner(self, object_id: str, params: dict[str, Any]) -> Any:
        """Reorder Outliner objects using Blender 5.3 collection order metadata."""
        from mesh_ops import OpResult

        scene = self.engine._scene()
        ordered = sorted(
            list(scene.objects),
            key=lambda o: (int(o.get("sb_outliner_order", 10000)), o.name.lower()),
        )
        names = [o.name for o in ordered]
        if object_id not in names:
            return OpResult(False, "reorder_outliner", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])

        idx = names.index(object_id)
        direction = str(params.get("direction", "")).lower()
        target_index = params.get("target_index")
        if target_index is not None:
            new_idx = max(0, min(len(ordered) - 1, int(target_index)))
        elif direction == "up":
            new_idx = max(0, idx - 1)
        elif direction == "down":
            new_idx = min(len(ordered) - 1, idx + 1)
        else:
            new_idx = idx

        item = ordered.pop(idx)
        ordered.insert(new_idx, item)
        for i, o in enumerate(ordered):
            o["sb_outliner_order"] = i

        self.engine.revision += 1
        return OpResult(True, "reorder_outliner", object_id, f"Moved '{object_id}' to slot #{new_idx + 1}", self.engine.revision, [], [])

    def op_create_collection(self, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        scene = self.engine._scene()
        cname = str(params.get("name", "Collection")).strip() or "Collection"
        col = bpy.data.collections.new(cname)
        scene.collection.children.link(col)
        self.engine.revision += 1
        return OpResult(True, "create_collection", col.name, f"Created collection '{col.name}'", self.engine.revision, [], [])

    def op_move_to_collection(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = bpy.data.objects.get(object_id)
        col_name = str(params.get("collection", "")).strip()
        if obj is None:
            return OpResult(False, "move_to_collection", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        target_col = bpy.data.collections.get(col_name) or self.engine._scene().collection
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        target_col.objects.link(obj)
        self.engine.revision += 1
        return OpResult(True, "move_to_collection", obj.name, f"Moved '{obj.name}' -> '{target_col.name}'", self.engine.revision, [], [])

    # ------------------------------------------------------------------
    # Blender 5.3 Primitives: Quad-Sphere & 3D Gaussian Splat Proxy
    # ------------------------------------------------------------------

    def create_quad_sphere(
        self,
        name: str,
        pos_godot: list[float],
        size: float,
        subdivisions: int = 3,
        method: str = "EVEN_AREA",
        segments: int | None = None,
    ) -> Any:
        from mesh_ops import godot_vec_to_blender

        scene = self.engine._scene()
        loc_b = Vector(godot_vec_to_blender(pos_godot))
        safe_method = str(method or "EVEN_AREA").upper()
        if safe_method not in ("EVEN_AREA", "EVEN_ANGLE"):
            safe_method = "EVEN_AREA"
        seg_count = (
            max(2, min(16, int(segments)))
            if segments is not None
            else max(2, min(16, int(subdivisions) * 2))
        )
        obj = None

        # Prefer Blender 5.3 native primitive_quad_sphere_add (`segments=`, `method=` RNA parameters).
        if hasattr(bpy.ops.mesh, "primitive_quad_sphere_add"):
            try:
                before = set(bpy.data.objects.keys())
                with self.engine._ctx_override():
                    bpy.ops.mesh.primitive_quad_sphere_add(
                        segments=seg_count,
                        method=safe_method,
                        radius=max(0.05, size * 0.5),
                        location=loc_b,
                    )
                created = [bpy.data.objects[n] for n in bpy.data.objects.keys() if n not in before]
                if created:
                    obj = created[0]
                    obj.name = name
            except Exception:
                obj = None

        # Deterministic BMesh fallback (works even without active 3D viewport context).
        if obj is None:
            mesh = bpy.data.meshes.new(f"{name}_Mesh")
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=size)
            bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=max(1, min(5, int(subdivisions))), use_grid_fill=True)
            radius = max(0.05, size * 0.5)
            for v in bm.verts:
                if v.co.length > 1e-6:
                    v.co = v.co.normalized() * radius
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(mesh)
            bm.free()
            obj = bpy.data.objects.new(name, mesh)
            scene.collection.objects.link(obj)
            obj.location = loc_b

        obj.rotation_mode = "QUATERNION"
        self.engine._ensure_material(obj, [0.78, 0.82, 0.88, 1.0])
        return obj

    def create_gaussian_splat_proxy(self, name: str, pos_godot: list[float], size: float, splat_path: str = "") -> Any:
        """Create a Blender 5.3 3D Gaussian Splat bounding proxy with splat metadata."""
        from mesh_ops import godot_vec_to_blender

        scene = self.engine._scene()
        mesh = bpy.data.meshes.new(f"{name}_SplatProxyMesh")
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=max(0.2, size * 0.6))
        bm.to_mesh(mesh)
        bm.free()

        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        obj.rotation_mode = "QUATERNION"
        obj.location = Vector(godot_vec_to_blender(pos_godot))
        obj["sb_is_splat_proxy"] = True
        obj["sb_splat_path"] = splat_path
        obj["sb_splat_count"] = 250000
        self.engine._ensure_material(obj, [0.44, 0.88, 0.98, 0.55])
        return obj

    # ------------------------------------------------------------------
    # Modifier Drag-to-Slot Reference Target Binding & Swatches
    # ------------------------------------------------------------------

    def op_set_modifier_target(self, object_id: str, params: dict[str, Any]) -> Any:
        """Physical Drag-to-Slot: assign a 3D object reference onto a Modifier slot."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None:
            return OpResult(False, "set_modifier_target", object_id, f"Object '{object_id}' not found", self.engine.revision, [], [])
        mod_name = str(params.get("modifier_name", ""))
        prop_name = str(params.get("prop", "object"))
        target_id = str(params.get("target_object_id", ""))
        mod = obj.modifiers.get(mod_name)
        if mod is None:
            return OpResult(False, "set_modifier_target", object_id, f"Modifier '{mod_name}' not found", self.engine.revision, [], [])

        target_obj = bpy.data.objects.get(target_id) if target_id else None
        if not hasattr(mod, prop_name):
            # Try common object-pointer property names on Blender modifiers
            for fallback in ("object", "mirror_object", "target", "offset_object"):
                if hasattr(mod, fallback):
                    prop_name = fallback
                    break

        if not hasattr(mod, prop_name):
            return OpResult(False, "set_modifier_target", object_id, f"Modifier '{mod_name}' has no object slot '{prop_name}'", self.engine.revision, [], [])
        if target_obj is not None and target_obj == obj:
            return OpResult(False, "set_modifier_target", object_id, f"Cannot bind '{obj.name}' as its own modifier target", self.engine.revision, [], [])

        self.engine._push_undo()
        prev_target = getattr(mod, prop_name, None) if mod.type == "BOOLEAN" else None
        try:
            setattr(mod, prop_name, target_obj)
        except Exception as exc:
            return OpResult(False, "set_modifier_target", object_id, f"Cannot bind '{target_id}': {exc}", self.engine.revision, [], [])

        dirty = [obj.name]
        if mod.type == "BOOLEAN":
            if prev_target is not None and prev_target != target_obj:
                still_referenced = False
                for other_obj in bpy.data.objects:
                    for other_mod in getattr(other_obj, "modifiers", []):
                        if other_mod is mod or other_mod.type != "BOOLEAN":
                            continue
                        if getattr(other_mod, "object", None) == prev_target:
                            still_referenced = True
                            break
                    if still_referenced:
                        break
                if not still_referenced:
                    prev_target.display_type = "TEXTURED"
                    prev_target.hide_render = False
                    if "sb_is_cutter" in prev_target:
                        del prev_target["sb_is_cutter"]
                    if prev_target.name not in dirty:
                        dirty.append(prev_target.name)
            if target_obj is not None:
                if hasattr(mod, "solver"):
                    mod.solver = "FLOAT"
                target_obj["sb_is_cutter"] = True
                target_obj.display_type = "WIRE"
                target_obj.hide_render = True
                if target_obj.name not in dirty:
                    dirty.append(target_obj.name)

        self.engine.revision += 1
        return OpResult(
            True,
            "set_modifier_target",
            obj.name,
            f"Bound '{target_obj.name if target_obj else 'None'}' -> {mod.name}.{prop_name}",
            self.engine.revision,
            dirty,
            [],
        )

    def op_apply_swatch(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        swatch_key = str(params.get("swatch", "clay")).lower()
        spec = MATERIAL_SWATCHES.get(swatch_key, MATERIAL_SWATCHES["clay"])
        merged = dict(spec)
        merged["preset"] = "principled"
        return self.engine._op_set_material(object_id, merged)

    # ------------------------------------------------------------------
    # Live Camera Viewfinder Preview Quad (BLENDER_EEVEE)
    # ------------------------------------------------------------------

    def op_camera_preview(self, object_id: str, params: dict[str, Any]) -> Any:
        """Render a fast low-res preview from a Camera for the floating VR Viewfinder Quad."""
        from mesh_ops import OpResult

        scene = self.engine._scene()
        cam_obj = bpy.data.objects.get(object_id) if object_id else scene.camera
        if cam_obj is None or cam_obj.type != "CAMERA":
            cams = [o for o in scene.objects if o.type == "CAMERA"]
            cam_obj = cams[0] if cams else None
        if cam_obj is None:
            return OpResult(False, "camera_preview", object_id, "No Camera in scene", self.engine.revision, [], [])

        prev_cam = scene.camera
        prev_rx = scene.render.resolution_x
        prev_ry = scene.render.resolution_y
        prev_pct = scene.render.resolution_percentage
        prev_fmt = scene.render.image_settings.file_format
        prev_fp = scene.render.filepath
        prev_eng = scene.render.engine

        tmp_path = os.path.join(tempfile.gettempdir(), f"sb_viewfinder_{os.getpid()}.png")
        try:
            scene.camera = cam_obj
            scene.render.engine = "BLENDER_EEVEE"
            scene.render.resolution_x = max(160, min(640, int(params.get("width", 320))))
            scene.render.resolution_y = max(90, min(360, int(params.get("height", 180))))
            scene.render.resolution_percentage = 100
            scene.render.image_settings.file_format = "PNG"
            scene.render.filepath = tmp_path
            with self.engine._ctx_override():
                bpy.ops.render.render(write_still=True)

            png_b64 = ""
            if os.path.isfile(tmp_path):
                with open(tmp_path, "rb") as f:
                    png_b64 = base64.b64encode(f.read()).decode("ascii")
        finally:
            scene.camera = prev_cam
            scene.render.resolution_x = prev_rx
            scene.render.resolution_y = prev_ry
            scene.render.resolution_percentage = prev_pct
            scene.render.image_settings.file_format = prev_fmt
            scene.render.filepath = prev_fp
            scene.render.engine = prev_eng
            try:
                if os.path.isfile(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass

        return OpResult(
            True,
            "camera_preview",
            cam_obj.name,
            f"Captured viewfinder for '{cam_obj.name}'",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "camera_preview_result",
                "camera_id": cam_obj.name,
                "width": int(params.get("width", 320)),
                "height": int(params.get("height", 180)),
                "png_base64": png_b64,
            }],
        )
