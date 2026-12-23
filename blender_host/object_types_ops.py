# blender_host/object_types_ops.py
# Blender 5.3 headless object-type operations handler for SpatialBlend Batch 6.
# Strictly typed, compact, no third-party brand names.

from __future__ import annotations

import math
import os
from typing import Any, Dict, List, Optional, Tuple

import bpy  # type: ignore
from mathutils import Vector  # type: ignore

from mesh_ops import OpResult, blender_vec_to_godot, godot_vec_to_blender


_CURVE_SUBTYPES = {"BEZIER", "CIRCLE", "NURBS", "NURBS_CIRCLE", "PATH"}
_META_SUBTYPES = {"BALL", "CAPSULE", "PLANE", "ELLIPSOID", "CUBE"}
_LATTICE_INTERP = {"KEY_LINEAR", "KEY_CARDINAL", "KEY_CATMULL_ROM", "KEY_BSPLINE"}
_EMPTY_DISPLAY = {
    "PLAIN_AXES", "ARROWS", "SINGLE_ARROW", "CIRCLE",
    "CUBE", "SPHERE", "CONE", "IMAGE",
}
_PROBE_TYPES = {"SPHERE", "PLANE", "VOLUME"}


class ObjectTypesOpsHandler:
    def __init__(self, engine=None):
        self.engine = engine

    """Handler for creating and editing all Blender 5.3 object types headless."""

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _link(obj: Any, collection: Optional[Any] = None) -> None:
        target = collection if collection is not None else bpy.context.scene.collection
        target.objects.link(obj)

    @staticmethod
    def _vec3(params: Dict[str, Any], key: str, default: Tuple[float, float, float]) -> Vector:
        raw = params.get(key, default)
        if isinstance(raw, Vector):
            return raw
        if isinstance(raw, dict):
            return Vector(
                godot_vec_to_blender(
                    (float(raw.get("x", 0.0)), float(raw.get("y", 0.0)), float(raw.get("z", 0.0)))
                )
            )
        return Vector((float(raw[0]), float(raw[1]), float(raw[2])))

    def _rev(self, bump: bool = False) -> int:
        if self.engine is not None:
            if bump:
                self.engine.revision += 1
            return self.engine.revision
        return 0

    def _ok(self, op: str, object_id: str, msg: str = "OK", dirty: Optional[List[str]] = None, data: Any = None) -> OpResult:
        rev = self._rev(bump=True)
        return OpResult(True, op, object_id, msg, rev, dirty_objects=list(dirty) if dirty else ([object_id] if object_id else []), data=data)

    def _err(self, op: str, object_id: str, msg: str) -> OpResult:
        return OpResult(False, op, object_id, msg, self._rev(bump=False), error=msg)

    @staticmethod
    def _find_object(object_id: str) -> Optional[Any]:
        return bpy.data.objects.get(object_id)

    # ------------------------------------------------------------------ #
    # 1. op_add_blender_object
    # ------------------------------------------------------------------ #
    def op_add_blender_object(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        try:
            otype = str(params.get("type") or params.get("obj_type") or "").upper()
            name = str(params.get("name") or object_id or otype.title())
            loc = self._vec3(params, "location", (0.0, 0.0, 0.0))
            rot = self._vec3(params, "rotation", (0.0, 0.0, 0.0))
            scale = self._vec3(params, "scale", (1.0, 1.0, 1.0))

            if otype == "CURVE":
                obj = self._make_curve(name, params)
            elif otype == "CURVES":
                obj = self._make_hair_curves(name, params)
            elif otype == "SURFACE":
                obj = self._make_surface(name, params)
            elif otype == "META":
                obj = self._make_metaball(name, params)
            elif otype == "FONT":
                obj = self._make_font(name, params)
            elif otype == "POINTCLOUD":
                obj = self._make_pointcloud(name, params)
            elif otype == "VOLUME":
                obj = self._make_volume(name, params)
            elif otype == "LATTICE":
                obj = self._make_lattice(name, params)
            elif otype == "EMPTY":
                obj = self._make_empty(name, params)
            elif otype == "LIGHT_PROBE":
                obj = self._make_light_probe(name, params)
            elif otype == "SPEAKER":
                obj = self._make_speaker(name, params)
            else:
                return self._err("add_blender_object", object_id, f"unsupported object type: {otype}")

            if object_id:
                obj.name = object_id
            obj.location = loc
            obj.rotation_euler = rot
            obj.scale = scale
            self._link(obj, params.get("collection"))

            return self._ok(
                "add_blender_object", obj.name, f"Added {obj.type} '{obj.name}'",
                dirty=[obj.name],
                data={
                    "object_id": obj.name,
                    "type": obj.type,
                    "data_name": obj.data.name if obj.data else "",
                },
            )
        except Exception as exc:  # noqa: BLE001
            return self._err("add_blender_object", object_id, f"op_add_blender_object failed: {exc}")

    # ---- per-type builders ------------------------------------------- #
    def _make_curve(self, name: str, params: Dict[str, Any]) -> Any:
        subtype = str(params.get("subtype", "BEZIER")).upper()
        if subtype not in _CURVE_SUBTYPES:
            raise ValueError(f"invalid curve subtype: {subtype}")
        cu = bpy.data.curves.new(name, "CURVE")
        cu.dimensions = str(params.get("dimensions", "3D")).upper()
        cu.resolution_u = int(params.get("resolution_u", 12))
        cu.bevel_depth = float(params.get("bevel_depth", 0.0))
        cu.bevel_resolution = int(params.get("bevel_resolution", 4))

        if subtype == "BEZIER":
            sp = cu.splines.new("BEZIER")
            sp.bezier_points.add(1)
            for i, bp in enumerate(sp.bezier_points):
                bp.co = Vector((float(i), 0.0, 0.0))
                bp.handle_left_type = "AUTO"
                bp.handle_right_type = "AUTO"
        elif subtype == "CIRCLE":
            sp = cu.splines.new("BEZIER")
            sp.bezier_points.add(3)
            r = float(params.get("radius", 1.0))
            for i, bp in enumerate(sp.bezier_points):
                a = (math.pi * 2.0) * (i / 4.0)
                bp.co = Vector((math.cos(a) * r, math.sin(a) * r, 0.0))
                bp.handle_left_type = "AUTO"
                bp.handle_right_type = "AUTO"
            sp.use_cyclic_u = True
        elif subtype == "NURBS":
            sp = cu.splines.new("NURBS")
            sp.points.add(3)
            for i, p in enumerate(sp.points):
                p.co = Vector((float(i), 0.0, 0.0, 1.0))
            sp.order_u = int(params.get("order_u", 4))
            sp.use_endpoint_u = True
        elif subtype == "NURBS_CIRCLE":
            sp = cu.splines.new("NURBS")
            sp.points.add(7)
            r = float(params.get("radius", 1.0))
            for i, p in enumerate(sp.points):
                a = (math.pi * 2.0) * (i / 8.0)
                p.co = Vector((math.cos(a) * r, math.sin(a) * r, 0.0, 1.0))
            sp.order_u = 4
            sp.use_cyclic_u = True
        elif subtype == "PATH":
            sp = cu.splines.new("NURBS")
            sp.points.add(3)
            for i, p in enumerate(sp.points):
                p.co = Vector((float(i), 0.0, 0.0, 1.0))
            sp.order_u = 4
            sp.use_endpoint_u = True
            cu.path_duration = int(params.get("path_duration", 100))

        obj = bpy.data.objects.new(name, cu)
        return obj

    def _make_hair_curves(self, name: str, params: Dict[str, Any]) -> Any:
        hc = bpy.data.hair_curves.new(name)
        strand_count = max(1, int(params.get("strand_count", 8)))
        strand_len = float(params.get("strand_length", 0.5))
        segs = max(2, int(params.get("segments", 4)))
        origin = self._vec3(params, "origin", (0.0, 0.0, 0.0))
        if hasattr(hc, "add_curves"):
            hc.add_curves([segs] * strand_count)
            for s in range(strand_count):
                base = origin + Vector((float(s) * 0.05, 0.0, 0.0))
                for k in range(segs):
                    idx = s * segs + k
                    t = k / max(1, segs - 1)
                    if idx < len(hc.points):
                        hc.points[idx].position = base + Vector((0.0, 0.0, t * strand_len))
        return bpy.data.objects.new(name, hc)

    def _make_surface(self, name: str, params: Dict[str, Any]) -> Any:
        cu = bpy.data.curves.new(name, "SURFACE")
        cu.dimensions = "3D"
        cu.resolution_u = int(params.get("resolution_u", 12))
        cu.resolution_v = int(params.get("resolution_v", 12))
        sp = cu.splines.new("NURBS")
        sp.points.add(15)  # 4x4 grid
        size = float(params.get("size", 1.0))
        for u in range(4):
            for v in range(4):
                idx = u * 4 + v
                x = (u / 3.0 - 0.5) * size
                y = (v / 3.0 - 0.5) * size
                sp.points[idx].co = Vector((x, y, 0.0, 1.0))
        sp.order_u = 4
        sp.order_v = 4
        sp.use_endpoint_u = True
        sp.use_endpoint_v = True
        return bpy.data.objects.new(name, cu)

    def _make_metaball(self, name: str, params: Dict[str, Any]) -> Any:
        mb = bpy.data.metaballs.new(name)
        mb.resolution = float(params.get("resolution", 0.4))
        mb.render_resolution = float(params.get("render_resolution", 0.2))
        mb.threshold = float(params.get("threshold", 0.6))
        subtype = str(params.get("subtype", "BALL")).upper()
        if subtype not in _META_SUBTYPES:
            raise ValueError(f"invalid metaball subtype: {subtype}")
        el = mb.elements.new(type=subtype)
        el.co = self._vec3(params, "co", (0.0, 0.0, 0.0))
        el.radius = float(params.get("radius", 1.0))
        el.stiffness = float(params.get("stiffness", 2.0))
        el.use_negative = bool(params.get("use_negative", False))
        return bpy.data.objects.new(name, mb)

    def _make_font(self, name: str, params: Dict[str, Any]) -> Any:
        cu = bpy.data.curves.new(name, "FONT")
        cu.body = str(params.get("body", "Text"))
        cu.size = float(params.get("size", 1.0))
        cu.extrude = float(params.get("extrude", 0.0))
        cu.bevel_depth = float(params.get("bevel_depth", 0.0))
        cu.bevel_resolution = int(params.get("bevel_resolution", 4))
        cu.align_x = str(params.get("align_x", "LEFT")).upper()
        cu.align_y = str(params.get("align_y", "TOP_BASELINE")).upper()
        cu.space_character = float(params.get("space_character", 1.0))
        cu.space_word = float(params.get("space_word", 1.0))
        cu.space_line = float(params.get("space_line", 1.0))
        cu.shear = float(params.get("shear", 0.0))
        return bpy.data.objects.new(name, cu)

    def _make_pointcloud(self, name: str, params: Dict[str, Any]) -> Any:
        pc = bpy.data.pointclouds.new(name)
        count = max(1, int(params.get("count", 16)))
        radius = float(params.get("radius", 0.05))
        spread = float(params.get("spread", 1.0))
        if hasattr(pc, "resize"):
            pc.resize(count)
            for i in range(count):
                a = (math.pi * 2.0) * (i / max(1, count))
                pc.points[i].co = Vector((math.cos(a) * spread, math.sin(a) * spread, 0.0))
                if hasattr(pc.points[i], "radius"):
                    pc.points[i].radius = radius
        return bpy.data.objects.new(name, pc)

    def _make_volume(self, name: str, params: Dict[str, Any]) -> Any:
        vol = bpy.data.volumes.new(name)
        fp = params.get("filepath")
        if fp:
            from file_ops import EXPORTS_DIR, safe_host_path
            vol.filepath = safe_host_path(fp, base_dir=EXPORTS_DIR)
        vol.display.density = float(params.get("display_density", 1.0))
        return bpy.data.objects.new(name, vol)

    def _make_lattice(self, name: str, params: Dict[str, Any]) -> Any:
        lat = bpy.data.lattices.new(name)
        lat.points_u = int(params.get("points_u", 2))
        lat.points_v = int(params.get("points_v", 2))
        lat.points_w = int(params.get("points_w", 2))
        interp = str(params.get("interpolation", "KEY_BSPLINE")).upper()
        if interp not in _LATTICE_INTERP:
            raise ValueError(f"invalid lattice interpolation: {interp}")
        lat.interpolation_type_u = interp
        lat.interpolation_type_v = interp
        lat.interpolation_type_w = interp
        lat.use_outside = bool(params.get("use_outside", False))
        return bpy.data.objects.new(name, lat)

    def _make_empty(self, name: str, params: Dict[str, Any]) -> Any:
        obj = bpy.data.objects.new(name, None)
        obj.empty_display_type = str(params.get("display_type", "PLAIN_AXES")).upper()
        obj.empty_display_size = float(params.get("display_size", 1.0))
        return obj

    def _make_light_probe(self, name: str, params: Dict[str, Any]) -> Any:
        ptype = str(params.get("probe_type", "SPHERE")).upper()
        if ptype not in _PROBE_TYPES:
            raise ValueError(f"invalid light probe type: {ptype}")
        probe = bpy.data.lightprobes.new(name, ptype)
        obj = bpy.data.objects.new(name, probe)
        if ptype == "SPHERE":
            probe.influence_distance = float(params.get("influence_distance", 1.0))
            if hasattr(probe, "clip_start"):
                probe.clip_start = float(params.get("clip_start", 0.1))
            if hasattr(probe, "clip_end"):
                probe.clip_end = float(params.get("clip_end", 10.0))
        elif ptype == "PLANE":
            probe.influence_distance = float(params.get("influence_distance", 1.0))
            if hasattr(probe, "clip_start"):
                probe.clip_start = float(params.get("clip_start", 0.1))
            if hasattr(probe, "clip_end"):
                probe.clip_end = float(params.get("clip_end", 10.0))
        elif ptype == "VOLUME":
            probe.influence_distance = float(params.get("influence_distance", 1.0))
        return obj

    def _make_speaker(self, name: str, params: Dict[str, Any]) -> Any:
        spk = bpy.data.speakers.new(name)
        spk.volume = float(params.get("volume", 1.0))
        spk.pitch = float(params.get("pitch", 1.0))
        spk.muted = bool(params.get("muted", False))
        fp = params.get("sound_filepath")
        if fp:
            from file_ops import REFERENCES_DIR, safe_host_path
            safe_fp = safe_host_path(fp, base_dir=REFERENCES_DIR, must_exist=True)
            snd = bpy.data.sounds.get(os.path.basename(safe_fp)) or bpy.data.sounds.load(safe_fp)
            spk.sound = snd
        return bpy.data.objects.new(name, spk)

    # ------------------------------------------------------------------ #
    # 2. op_edit_text_object
    # ------------------------------------------------------------------ #
    def op_edit_text_object(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        try:
            obj = self._find_object(object_id)
            if obj is None or obj.type != "FONT":
                return self._err("edit_text_object", object_id, f"FONT object not found: {object_id}")
            cu = obj.data
            for key in ("body", "size", "extrude", "bevel_depth", "bevel_resolution",
                        "align_x", "align_y", "space_character", "space_word",
                        "space_line", "shear"):
                if key in params:
                    val = params[key]
                    if key in ("body", "align_x", "align_y"):
                        setattr(cu, key, str(val))
                    elif key == "bevel_resolution":
                        setattr(cu, key, int(val))
                    else:
                        setattr(cu, key, float(val))
            if hasattr(cu, "body_format"):
                for bf in cu.body_format:
                    if "bold" in params:
                        bf.use_bold = bool(params["bold"])
                    if "italic" in params:
                        bf.use_italic = bool(params["italic"])
                    if "underline" in params:
                        bf.use_underline = bool(params["underline"])
                    if "small_caps" in params:
                        bf.use_small_caps = bool(params["small_caps"])

            if bool(params.get("convert_to_mesh", False)):
                depsgraph = bpy.context.evaluated_depsgraph_get()
                eval_obj = obj.evaluated_get(depsgraph)
                mesh = bpy.data.meshes.new_from_object(eval_obj)
                new_obj = bpy.data.objects.new(obj.name + "_mesh", mesh)
                new_obj.matrix_world = obj.matrix_world.copy()
                self._link(new_obj, obj.users_collection[0] if obj.users_collection else None)
                return self._ok("edit_text_object", new_obj.name, f"Converted '{obj.name}' to MESH", dirty=[new_obj.name], data={"object_id": new_obj.name, "type": "MESH"})

            return self._ok("edit_text_object", obj.name, f"Updated text '{obj.name}'", dirty=[obj.name], data={"object_id": obj.name, "type": obj.type})
        except Exception as exc:  # noqa: BLE001
            return self._err("edit_text_object", object_id, f"op_edit_text_object failed: {exc}")

    # ------------------------------------------------------------------ #
    # 3. op_edit_metaball
    # ------------------------------------------------------------------ #
    def op_edit_metaball(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        try:
            obj = self._find_object(object_id)
            if obj is None or obj.type != "META":
                return self._err("edit_metaball", object_id, f"META object not found: {object_id}")
            mb = obj.data
            action = str(params.get("action", "")).lower()

            if action == "add_element":
                subtype = str(params.get("type", "BALL")).upper()
                if subtype not in _META_SUBTYPES:
                    return self._err("edit_metaball", object_id, f"invalid metaball subtype: {subtype}")
                el = mb.elements.new(type=subtype)
                el.co = self._vec3(params, "co", (0.0, 0.0, 0.0))
                el.radius = float(params.get("radius", 1.0))
                el.stiffness = float(params.get("stiffness", 2.0))
                el.use_negative = bool(params.get("use_negative", False))
                return self._ok("edit_metaball", obj.name, f"Added metaball element ({subtype})", dirty=[obj.name], data={"element_index": len(mb.elements) - 1})

            if action == "set_element":
                idx = int(params.get("index", 0))
                if idx < 0 or idx >= len(mb.elements):
                    return self._err("edit_metaball", object_id, f"element index out of range: {idx}")
                el = mb.elements[idx]
                if "co" in params:
                    el.co = self._vec3(params, "co", (0.0, 0.0, 0.0))
                if "radius" in params:
                    el.radius = float(params["radius"])
                if "stiffness" in params:
                    el.stiffness = float(params["stiffness"])
                if "use_negative" in params:
                    el.use_negative = bool(params["use_negative"])
                return self._ok("edit_metaball", obj.name, f"Updated metaball element {idx}", dirty=[obj.name], data={"element_index": idx})

            if action == "remove_element":
                idx = int(params.get("index", 0))
                if idx < 0 or idx >= len(mb.elements):
                    return self._err("edit_metaball", object_id, f"element index out of range: {idx}")
                mb.elements.remove(mb.elements[idx])
                return self._ok("edit_metaball", obj.name, f"Removed metaball element {idx}", dirty=[obj.name], data={"removed_index": idx})

            if action == "set_resolution":
                if "resolution" in params:
                    mb.resolution = float(params["resolution"])
                if "render_resolution" in params:
                    mb.render_resolution = float(params["render_resolution"])
                if "threshold" in params:
                    mb.threshold = float(params["threshold"])
                return self._ok("edit_metaball", obj.name, "Updated metaball resolution", dirty=[obj.name], data={"resolution": mb.resolution, "threshold": mb.threshold})

            return self._err("edit_metaball", object_id, f"unknown metaball action: {action}")
        except Exception as exc:  # noqa: BLE001
            return self._err("edit_metaball", object_id, f"op_edit_metaball failed: {exc}")

    # ------------------------------------------------------------------ #
    # 4. op_edit_lattice
    # ------------------------------------------------------------------ #
    def op_edit_lattice(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        try:
            obj = self._find_object(object_id)
            if obj is None or obj.type != "LATTICE":
                return self._err("edit_lattice", object_id, f"LATTICE object not found: {object_id}")
            lat = obj.data
            action = str(params.get("action", "")).lower()

            if action == "set_resolution":
                lat.points_u = int(params.get("points_u", lat.points_u))
                lat.points_v = int(params.get("points_v", lat.points_v))
                lat.points_w = int(params.get("points_w", lat.points_w))
                return self._ok("edit_lattice", obj.name, f"Set lattice resolution {lat.points_u}x{lat.points_v}x{lat.points_w}", dirty=[obj.name], data={"points_u": lat.points_u, "points_v": lat.points_v, "points_w": lat.points_w})

            if action == "move_point":
                idx = int(params.get("index", 0))
                if idx < 0 or idx >= len(lat.points):
                    return self._err("edit_lattice", object_id, f"lattice point index out of range: {idx}")
                lat.points[idx].co_deform = self._vec3(params, "co", (0.0, 0.0, 0.0))
                return self._ok("edit_lattice", obj.name, f"Moved lattice point {idx}", dirty=[obj.name], data={"index": idx})

            if action == "set_interpolation":
                interp = str(params.get("interpolation", "KEY_BSPLINE")).upper()
                if interp not in _LATTICE_INTERP:
                    return self._err("edit_lattice", object_id, f"invalid interpolation: {interp}")
                lat.interpolation_type_u = interp
                lat.interpolation_type_v = interp
                lat.interpolation_type_w = interp
                return self._ok("edit_lattice", obj.name, f"Set lattice interpolation {interp}", dirty=[obj.name], data={"interpolation": interp})

            if action == "bind_to_mesh":
                target_id = str(params.get("target_mesh", ""))
                target = self._find_object(target_id)
                if target is None or target.type != "MESH":
                    return self._err("edit_lattice", object_id, f"target mesh not found: {target_id}")
                mod = target.modifiers.new(name="Lattice", type="LATTICE")
                mod.object = obj
                return self._ok("edit_lattice", obj.name, f"Bound lattice to '{target.name}'", dirty=[target.name], data={"target_mesh": target.name, "modifier": mod.name})

            return self._err("edit_lattice", object_id, f"unknown lattice action: {action}")
        except Exception as exc:  # noqa: BLE001
            return self._err("edit_lattice", object_id, f"op_edit_lattice failed: {exc}")

    # ------------------------------------------------------------------ #
    # 5. op_edit_curve_ops
    # ------------------------------------------------------------------ #
    def op_edit_curve_ops(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        try:
            obj = self._find_object(object_id)
            if obj is None or obj.type not in ("CURVE", "SURFACE"):
                return self._err("edit_curve_ops", object_id, f"CURVE/SURFACE object not found: {object_id}")
            cu = obj.data
            action = str(params.get("action", "")).lower()
            spline_idx = int(params.get("spline_index", 0))
            if spline_idx < 0 or spline_idx >= len(cu.splines):
                return self._err("edit_curve_ops", object_id, f"spline index out of range: {spline_idx}")
            sp = cu.splines[spline_idx]

            if action == "set_handle_type":
                htype = str(params.get("handle_type", "AUTO")).upper()
                if sp.type != "BEZIER":
                    return self._err("edit_curve_ops", object_id, "set_handle_type requires BEZIER spline")
                for bp in sp.bezier_points:
                    bp.handle_left_type = htype
                    bp.handle_right_type = htype
                return self._ok("edit_curve_ops", obj.name, f"Set handle type {htype}", dirty=[obj.name], data={"handle_type": htype})

            if action == "toggle_cyclic":
                sp.use_cyclic_u = not sp.use_cyclic_u
                return self._ok("edit_curve_ops", obj.name, f"Cyclic={sp.use_cyclic_u}", dirty=[obj.name], data={"use_cyclic_u": sp.use_cyclic_u})

            if action == "subdivide":
                cuts = int(params.get("cuts", 1))
                if sp.type == "BEZIER":
                    sp.bezier_points.add(cuts)
                else:
                    sp.points.add(cuts)
                return self._ok("edit_curve_ops", obj.name, f"Subdivided spline (+{cuts})", dirty=[obj.name], data={"cuts": cuts})

            if action == "switch_direction":
                if sp.type == "BEZIER":
                    orig = [(bp.co.copy(), bp.handle_left.copy(), bp.handle_right.copy()) for bp in sp.bezier_points]
                    for i, bp in enumerate(sp.bezier_points):
                        co, hl, hr = orig[len(orig) - 1 - i]
                        bp.co = co
                        bp.handle_left = hr
                        bp.handle_right = hl
                else:
                    orig = [p.co.copy() for p in sp.points]
                    for i, p in enumerate(sp.points):
                        p.co = orig[len(orig) - 1 - i]
                return self._ok("edit_curve_ops", obj.name, "Switched spline direction", dirty=[obj.name])

            if action == "set_bevel":
                cu.bevel_depth = float(params.get("bevel_depth", cu.bevel_depth))
                cu.bevel_resolution = int(params.get("bevel_resolution", cu.bevel_resolution))
                if "bevel_mode" in params:
                    cu.bevel_mode = str(params["bevel_mode"]).upper()
                return self._ok("edit_curve_ops", obj.name, f"Set curve bevel {cu.bevel_depth:.3f}", dirty=[obj.name], data={"bevel_depth": cu.bevel_depth, "bevel_resolution": cu.bevel_resolution})

            if action == "set_tilt_radius":
                idx = int(params.get("point_index", 0))
                if sp.type == "BEZIER":
                    if idx < 0 or idx >= len(sp.bezier_points):
                        return self._err("edit_curve_ops", object_id, f"point index out of range: {idx}")
                    bp = sp.bezier_points[idx]
                    if "tilt" in params:
                        bp.tilt = float(params["tilt"])
                    if "radius" in params:
                        bp.radius = float(params["radius"])
                else:
                    if idx < 0 or idx >= len(sp.points):
                        return self._err("edit_curve_ops", object_id, f"Point index out of range: {idx}")
                    pt = sp.points[idx]
                    if "tilt" in params:
                        pt.tilt = float(params["tilt"])
                    if "radius" in params:
                        pt.radius = float(params["radius"])
                return self._ok("edit_curve_ops", obj.name, f"Updated tilt/radius on point {idx}", dirty=[obj.name])

            if action == "convert_to_mesh":
                with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                    bpy.ops.object.convert(target="MESH")
                self.engine.revision += 1
                return OpResult(True, "edit_curve_ops", obj.name, f"Converted '{obj.name}' to MESH", self.engine.revision, [obj.name], [])

            if action == "extrude_point":
                offset = self._vec3(params, "offset", (0.5, 0.0, 0.0))
                if sp.type == "BEZIER":
                    last = sp.bezier_points[-1].co.copy()
                    sp.bezier_points.add(1)
                    nb = sp.bezier_points[-1]
                    nb.co = last + offset
                    nb.handle_left_type = "AUTO"
                    nb.handle_right_type = "AUTO"
                else:
                    last = sp.points[-1].co.copy()
                    sp.points.add(1)
                    sp.points[-1].co = (last.x + offset.x, last.y + offset.y, last.z + offset.z, 1.0)
                return self._ok("edit_curve_ops", obj.name, "Extruded curve point", dirty=[obj.name])

            if action == "draw_curve_stroke":
                pts = params.get("points", [])
                if not pts or len(pts) < 2:
                    return self._err("edit_curve_ops", object_id, "draw_curve_stroke requires >=2 points")
                nsp = cu.splines.new(type="BEZIER")
                nsp.bezier_points.add(len(pts) - 1)
                for i, p in enumerate(pts):
                    bp = nsp.bezier_points[i]
                    bp.co = Vector((float(p[0]), float(p[1]), float(p[2])))
                    bp.handle_left_type = "AUTO"
                    bp.handle_right_type = "AUTO"
                return self._ok("edit_curve_ops", obj.name, f"Added drawn Bezier spline ({len(pts)} pts)", dirty=[obj.name])

            if action == "set_spline_type":
                stype = str(params.get("spline_type", "BEZIER")).upper()
                if stype not in ("POLY", "BEZIER", "NURBS"):
                    return self._err("edit_curve_ops", object_id, f"Invalid spline type: {stype}")
                sp.type = stype
                return self._ok("edit_curve_ops", obj.name, f"Spline type -> {stype}", dirty=[obj.name])

            return OpResult(False, "edit_curve_ops", object_id, f"Unknown curve action '{action}'", self.engine.revision, [], [])
        except Exception as exc:
            return OpResult(False, "edit_curve_ops", object_id, f"Curve edit failed: {exc}", self.engine.revision, [], [])

    def op_edit_point_cloud(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        from mathutils import Vector

        action = str(params.get("action", "add_points")).lower()
        obj = bpy.data.objects.get(object_id)
        if obj is None or obj.type != "POINTCLOUD":
            return OpResult(False, "edit_point_cloud", object_id, f"PointCloud '{object_id}' not found", self.engine.revision, [], [])
        pts = obj.data.points
        if action == "add_points":
            positions = params.get("positions", [])
            radii = params.get("radii", [])
            if not positions:
                return OpResult(False, "edit_point_cloud", obj.name, "No positions provided", self.engine.revision, [], [])
            start = len(pts)
            obj.data.resize(start + len(positions))
            pts = obj.data.points
            for i, pos in enumerate(positions):
                pts[start + i].co = Vector((float(pos[0]), float(pos[1]), float(pos[2])))
                if i < len(radii):
                    pts[start + i].radius = float(radii[i])
        elif action == "set_radius":
            rad = float(params.get("radius", 0.02))
            for p in pts:
                p.radius = rad
        elif action == "clear":
            obj.data.resize(0)
        else:
            return OpResult(False, "edit_point_cloud", obj.name, f"Unknown action '{action}'", self.engine.revision, [], [])
        obj.data.update_tag()
        self.engine.revision += 1
        return OpResult(True, "edit_point_cloud", obj.name, f"PointCloud {action} ({len(pts)} pts)", self.engine.revision, [obj.name], [])

    def serialize_non_mesh_geometry(self, obj: Any) -> dict[str, Any]:
        out: dict[str, Any] = {"type": obj.type}
        if obj.type == "LATTICE" and obj.data is not None:
            lat = obj.data
            out.update({
                "points_u": int(lat.points_u), "points_v": int(lat.points_v), "points_w": int(lat.points_w),
                "points": [[float(p.co_deform.x), float(p.co_deform.y), float(p.co_deform.z)] for p in lat.points],
            })
        elif obj.type == "POINTCLOUD" and obj.data is not None:
            pts = obj.data.points
            out.update({
                "positions": [[float(p.co.x), float(p.co.y), float(p.co.z)] for p in pts],
                "radii": [float(getattr(p, "radius", 0.02)) for p in pts],
            })
        elif obj.type == "CURVES" and obj.data is not None:
            strands = []
            cpts = obj.data.points
            for c in obj.data.curves:
                off = int(getattr(c, "first_point_index", getattr(c, "point_offset", 0)))
                cnt = int(getattr(c, "points_length", getattr(c, "point_count", 0)))
                strands.append([[float(cpts[i].position.x), float(cpts[i].position.y), float(cpts[i].position.z)] for i in range(off, min(len(cpts), off + cnt))])
            out["strands"] = strands
        elif obj.type in ("EMPTY", "LIGHT_PROBE", "SPEAKER"):
            out.update({"display_type": str(getattr(obj, "empty_display_type", "PLAIN_AXES")), "display_size": float(getattr(obj, "empty_display_size", 1.0))})
        return out

    def export_evaluated_mesh_obj(self, obj: Any) -> tuple[Any, Any]:
        if obj.type not in ("CURVE", "SURFACE", "FONT", "META"):
            return None, None
        try:
            depsgraph = bpy.context.evaluated_depsgraph_get()
            ev = obj.evaluated_get(depsgraph)
            return ev, ev.to_mesh()
        except Exception:
            return None, None
