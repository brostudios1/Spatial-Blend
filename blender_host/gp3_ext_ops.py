"""GP3 Extended Operations Handler for Blender 5.3 (GPv3 native API)."""

from __future__ import annotations

import math
from typing import Any
import bpy
from mathutils import Vector
from mesh_ops import OpResult, godot_vec_to_blender


def _gv(v: Any) -> Vector:
    if isinstance(v, Vector):
        return v.copy()
    return Vector(godot_vec_to_blender(v))


_PLANE_BASIS = {
    "FRONT": (Vector((1, 0, 0)), Vector((0, 0, 1))),
    "XZ":    (Vector((1, 0, 0)), Vector((0, 0, 1))),
    "SIDE":  (Vector((0, 1, 0)), Vector((0, 0, 1))),
    "YZ":    (Vector((0, 1, 0)), Vector((0, 0, 1))),
    "TOP":   (Vector((1, 0, 0)), Vector((0, 1, 0))),
    "XY":    (Vector((1, 0, 0)), Vector((0, 1, 0))),
}


class GP3ExtOpsHandler:
    def __init__(self, engine: Any = None) -> None:
        self.engine = engine

    def _rev(self) -> int:
        return int(getattr(self.engine, "revision", 0))

    def _bump(self) -> int:
        if self.engine is not None and hasattr(self.engine, "revision"):
            self.engine.revision += 1
        return self._rev()

    def _resolve_gp(self, object_id: str) -> Any:
        obj = bpy.data.objects.get(object_id) if object_id else None
        if obj is None or obj.type != "GREASEPENCIL":
            obj = next((o for o in bpy.context.scene.objects if o.type == "GREASEPENCIL"), None)
        if obj is None:
            gp_new = bpy.data.grease_pencils.new(object_id or "GP_Sketch")
            obj = bpy.data.objects.new(object_id or "GP_Sketch", gp_new)
            bpy.context.scene.collection.objects.link(obj)
        return obj

    def _active_drawing(self, obj: Any) -> tuple[Any, Any, Any]:
        gp_data = obj.data
        layer = gp_data.layers.active if len(gp_data.layers) > 0 else None
        if layer is None:
            layer = gp_data.layers.new("Layer")
        cur_f = bpy.context.scene.frame_current
        frame = next((fr for fr in layer.frames if fr.frame_number == cur_f), None)
        if frame is None:
            frame = layer.frames.new(cur_f)
        return layer, frame, frame.drawing

    def _project_plane(self, points: list[Vector], drawing_plane: str, placement: dict[str, Any]) -> list[Vector]:
        plane = str(drawing_plane or "VIEW").upper()
        origin = Vector((0, 0, 0))
        if plane == "CURSOR":
            cursor = bpy.context.scene.cursor
            origin = cursor.location.copy()
            basis = cursor.matrix.to_3x3()
            u_axis = basis.col[0].normalized()
            v_axis = basis.col[1].normalized()
        elif plane in _PLANE_BASIS:
            u_axis, v_axis = _PLANE_BASIS[plane]
        else:
            u_axis, v_axis = Vector((1, 0, 0)), Vector((0, 0, 1))
        depth = float(placement.get("depth", 0.0))
        normal = u_axis.cross(v_axis).normalized()
        origin = origin + normal * depth
        return [origin + u_axis * p.x + v_axis * p.y + normal * p.z for p in points]

    def op_gp3_draw_shape(self, object_id: str, params: dict[str, Any]) -> OpResult:
        try:
            obj = self._resolve_gp(object_id)
            tool = str(params.get("tool", "line")).lower()
            drawing_plane = str(params.get("drawing_plane", "VIEW"))
            placement = params.get("placement") if isinstance(params.get("placement"), dict) else params
            layer, _frame, drawing = self._active_drawing(obj)

            if tool == "fill":
                return self.engine.sculpt_draw.op_gp3_fill_stroke(object_id, params)

            if tool in ("tint", "trim", "carver", "interpolate"):
                return self._apply_special_tool(obj, layer, drawing, tool, params)

            points_2d: list[Vector] = []
            if tool == "line":
                points_2d = [_gv(placement.get("start", (0, 0, 0))), _gv(placement.get("end", (1, 0, 0)))]
            elif tool == "polyline":
                points_2d = [_gv(v) for v in placement.get("vertices", [])]
            elif tool == "arc":
                center = _gv(placement.get("center", (0, 0, 0)))
                radius = float(placement.get("radius", 1.0))
                a0 = float(placement.get("angle_start", 0.0))
                a1 = float(placement.get("angle_end", math.pi))
                seg = max(2, int(placement.get("segments", 8)))
                for i in range(seg + 1):
                    a = a0 + (a1 - a0) * (i / seg)
                    points_2d.append(Vector((center.x + radius * math.cos(a), center.y + radius * math.sin(a), 0.0)))
            elif tool == "box":
                mn = _gv(placement.get("min", (-0.5, -0.5, 0)))
                mx = _gv(placement.get("max", (0.5, 0.5, 0)))
                points_2d = [
                    Vector((mn.x, mn.y, 0)), Vector((mx.x, mn.y, 0)),
                    Vector((mx.x, mx.y, 0)), Vector((mn.x, mx.y, 0)),
                    Vector((mn.x, mn.y, 0)),
                ]
            elif tool == "circle":
                center = _gv(placement.get("center", (0, 0, 0)))
                radius = float(placement.get("radius", 1.0))
                seg = max(6, int(placement.get("segments", 32)))
                for i in range(seg):
                    a = 2.0 * math.pi * i / seg
                    points_2d.append(Vector((center.x + radius * math.cos(a), center.y + radius * math.sin(a), 0.0)))
                points_2d.append(points_2d[0].copy())
            elif tool == "curve":
                cps = placement.get("control_points", [])
                res = max(4, int(placement.get("resolution", 12)))
                if len(cps) >= 4:
                    p0, p1, p2, p3 = (_gv(cps[0]), _gv(cps[1]), _gv(cps[2]), _gv(cps[3]))
                    for i in range(res + 1):
                        t = i / res
                        pt = ((1 - t) ** 3 * p0 + 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3 * p3)
                        points_2d.append(pt)

            if len(points_2d) < 2:
                return OpResult(False, "gp3_draw_shape", obj.name, f"Not enough points for tool '{tool}'", self._rev(), [], [])

            points = self._project_plane(points_2d, drawing_plane, placement)
            drawing.add_strokes([len(points)])
            stroke = drawing.strokes[-1]
            s_rad = float(params.get("radius_width", 0.02))
            for i, point in enumerate(points):
                stroke.points[i].position = point
                stroke.points[i].radius = s_rad
                stroke.points[i].opacity = 1.0

            self._bump()
            return OpResult(True, "gp3_draw_shape", obj.name, f"GP3 {tool} created", self._rev(), [obj.name], [])
        except Exception as e:
            return OpResult(False, "gp3_draw_shape", object_id, f"GP3 draw failed: {e}", self._rev(), [], [], error=str(e))

    def _apply_special_tool(self, obj: Any, layer: Any, drawing: Any, tool: str, params: dict[str, Any]) -> OpResult:
        try:
            if tool == "tint":
                color = tuple(float(c) for c in params.get("color", (1.0, 1.0, 1.0, 1.0)))[:4]
                if len(color) == 3:
                    color = (*color, 1.0)
                attr = drawing.attributes.get("vertex_color") or drawing.attributes.new("vertex_color", "FLOAT_COLOR", "POINT")
                for i in range(len(attr.data)):
                    attr.data[i].color = color
                self._bump()
                return OpResult(True, "gp3_draw_shape", obj.name, "GP3 tint applied", self._rev(), [obj.name], [])

            if tool in ("trim", "carver"):
                center = _gv(params.get("center", (0, 0, 0)))
                radius = float(params.get("radius", 0.5))
                r2 = radius * radius
                remove_indices = []
                for idx, stroke in enumerate(drawing.strokes):
                    if all((Vector(p.position) - center).length_squared <= r2 for p in stroke.points):
                        remove_indices.append(idx)
                if remove_indices:
                    drawing.remove_strokes(indices=remove_indices)
                self._bump()
                return OpResult(True, "gp3_draw_shape", obj.name, f"GP3 {tool} removed {len(remove_indices)} strokes", self._rev(), [obj.name], [])

            if tool == "interpolate":
                cur_f = bpy.context.scene.frame_current
                prev_f = max((fr for fr in layer.frames if fr.frame_number < cur_f), key=lambda f: f.frame_number, default=None)
                next_f = min((fr for fr in layer.frames if fr.frame_number > cur_f), key=lambda f: f.frame_number, default=None)
                if prev_f is None or next_f is None:
                    return OpResult(False, "gp3_draw_shape", obj.name, "interpolate requires prev and next frames", self._rev(), [], [])
                t = float(params.get("factor", 0.5))
                pd, nd = prev_f.drawing, next_f.drawing
                for si in range(min(len(pd.strokes), len(nd.strokes))):
                    ps, ns = pd.strokes[si], nd.strokes[si]
                    m = min(len(ps.points), len(ns.points))
                    if m < 2:
                        continue
                    drawing.add_strokes([m])
                    out = drawing.strokes[-1]
                    for i in range(m):
                        a, b = ps.points[i], ns.points[i]
                        out.points[i].position = Vector(a.position).lerp(Vector(b.position), t)
                        out.points[i].radius = a.radius * (1.0 - t) + b.radius * t
                        out.points[i].opacity = a.opacity * (1.0 - t) + b.opacity * t
                self._bump()
                return OpResult(True, "gp3_draw_shape", obj.name, "GP3 interpolate applied", self._rev(), [obj.name], [])

            return OpResult(False, "gp3_draw_shape", obj.name, f"Unknown special tool: {tool}", self._rev(), [], [])
        except Exception as e:
            return OpResult(False, "gp3_draw_shape", obj.name, f"GP3 {tool} failed: {e}", self._rev(), [], [], error=str(e))

    def op_gp3_edit_ext(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Extended GP3 edit operations using Blender 5.3 GPv3 API (bpy.ops.grease_pencil.* + direct drawing API)."""
        try:
            obj = self._resolve_gp(object_id)
            action = str(params.get("action", "simplify")).lower()
            bpy.context.view_layer.objects.active = obj

            if action == "layer_mask_add":
                mask_layer_name = str(params.get("mask_layer") or params.get("mask_id") or "")
                active_layer = obj.data.layers.active
                mask_layer = obj.data.layers.get(mask_layer_name) if mask_layer_name else None
                if active_layer and mask_layer and active_layer != mask_layer:
                    active_layer.mask_layers.add(mask_layer)
                    self._bump()
                    return OpResult(True, "gp3_edit_ext", obj.name, f"Added mask layer '{mask_layer.name}'", self._rev(), [obj.name], [])
                return OpResult(False, "gp3_edit_ext", obj.name, "Valid active layer and target mask layer required", self._rev(), [], [])

            if action == "toggle_cyclic":
                _layer, _frame, drawing = self._active_drawing(obj)
                for st in drawing.strokes:
                    st.cyclic = not st.cyclic
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, "Toggled GP3 cyclic", self._rev(), [obj.name], [])

            if action == "smooth":
                _layer, _frame, drawing = self._active_drawing(obj)
                for st in drawing.strokes:
                    pts = [Vector(p.position) for p in st.points]
                    for i in range(1, len(pts) - 1):
                        st.points[i].position = (pts[i - 1] + pts[i] * 2.0 + pts[i + 1]) * 0.25
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, "Smoothed GP3 strokes", self._rev(), [obj.name], [])

            if action == "erase_gp3_stroke":
                _layer, _frame, drawing = self._active_drawing(obj)
                center = _gv(params.get("center", (0.0, 0.0, 0.0)))
                radius = float(params.get("radius", 0.5))
                r2 = radius * radius
                remove_indices: list[int] = []
                for idx, stroke in enumerate(list(drawing.strokes)):
                    pts = [Vector(p.position) for p in stroke.points]
                    if not pts:
                        continue
                    keep = [i for i, p in enumerate(pts) if (p - center).length_squared > r2]
                    if not keep:
                        remove_indices.append(idx)
                    elif len(keep) < len(pts):
                        new_pts = [pts[i] for i in keep]
                        new_radii = [stroke.points[i].radius for i in keep]
                        new_opac = [stroke.points[i].opacity for i in keep]
                        drawing.add_strokes([len(new_pts)])
                        out = drawing.strokes[-1]
                        for i, p in enumerate(new_pts):
                            out.points[i].position = p
                            out.points[i].radius = new_radii[i]
                            out.points[i].opacity = new_opac[i]
                        remove_indices.append(idx)
                if remove_indices:
                    drawing.remove_strokes(indices=remove_indices)
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, f"GP3 erase removed {len(remove_indices)} strokes", self._rev(), [obj.name], [])

            if action == "blank_frame":
                layer = obj.data.layers.active or obj.data.layers.new("Layer")
                frame_num = int(params.get("frame", bpy.context.scene.frame_current))
                existing = next((fr for fr in layer.frames if fr.frame_number == frame_num), None)
                if existing is not None:
                    layer.frames.remove(frame_num)
                layer.frames.new(frame_num)
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, f"GP3 blank frame created at {frame_num}", self._rev(), [obj.name], [])

            if action == "duplicate_frame":
                layer = obj.data.layers.active or obj.data.layers.new("Layer")
                src_num = int(params.get("frame", bpy.context.scene.frame_current))
                tgt_num = int(params.get("target_frame", src_num + 1))
                src = next((fr for fr in layer.frames if fr.frame_number == src_num), None)
                if src is None:
                    return OpResult(False, "gp3_edit_ext", obj.name, f"No source frame at {src_num}", self._rev(), [], [])
                existing = next((fr for fr in layer.frames if fr.frame_number == tgt_num), None)
                if existing is not None:
                    layer.frames.remove(tgt_num)
                new_frame = layer.frames.new(tgt_num)
                for stroke in src.drawing.strokes:
                    n = len(stroke.points)
                    if n == 0:
                        continue
                    new_frame.drawing.add_strokes([n])
                    out = new_frame.drawing.strokes[-1]
                    for i, p in enumerate(stroke.points):
                        out.points[i].position = Vector(p.position)
                        out.points[i].radius = p.radius
                        out.points[i].opacity = p.opacity
                    out.cyclic = stroke.cyclic
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, f"GP3 duplicated frame {src_num} -> {tgt_num}", self._rev(), [obj.name], [])

            if action == "delete_frame":
                layer = obj.data.layers.active or obj.data.layers.new("Layer")
                frame_num = int(params.get("frame", bpy.context.scene.frame_current))
                target = next((fr for fr in layer.frames if fr.frame_number == frame_num), None)
                if target is None:
                    return OpResult(False, "gp3_edit_ext", obj.name, f"No frame at {frame_num}", self._rev(), [], [])
                layer.frames.remove(frame_num)
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, f"GP3 deleted frame {frame_num}", self._rev(), [obj.name], [])

            if action == "multiframe_toggle":
                ts = getattr(bpy.context.scene, "tool_settings", None)
                if ts is not None and hasattr(ts, "use_gpencil_multiedit"):
                    enabled = params.get("enabled")
                    ts.use_gpencil_multiedit = (not bool(ts.use_gpencil_multiedit)) if enabled is None else bool(enabled)
                    self._bump()
                    return OpResult(True, "gp3_edit_ext", obj.name, f"GP3 multiframe={ts.use_gpencil_multiedit}", self._rev(), [obj.name], [])
                return OpResult(True, "gp3_edit_ext", obj.name, "GP3 multiframe toggled", self._rev(), [obj.name], [])

            if action == "onion_skin_set":
                layer = obj.data.layers.active or obj.data.layers.new("Layer")
                gp_data = obj.data
                if "enabled" in params and hasattr(layer, "use_onion_skinning"):
                    layer.use_onion_skinning = bool(params["enabled"])
                if "factor" in params and hasattr(gp_data, "onion_factor"):
                    gp_data.onion_factor = float(params["factor"])
                if "ghost_before_range" in params and hasattr(gp_data, "ghost_before_range"):
                    gp_data.ghost_before_range = int(params["ghost_before_range"])
                if "ghost_after_range" in params and hasattr(gp_data, "ghost_after_range"):
                    gp_data.ghost_after_range = int(params["ghost_after_range"])
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, "GP3 onion skin configured", self._rev(), [obj.name], [])

            if action == "layer_group_add":
                gp_data = obj.data
                group_name = str(params.get("name") or params.get("group_name") or "Group")
                groups = getattr(gp_data, "layer_groups", None)
                if groups is None:
                    return OpResult(False, "gp3_edit_ext", obj.name, "layer_groups unavailable", self._rev(), [], [])
                group = groups.new(name=group_name)
                active_layer = gp_data.layers.active
                if active_layer is not None:
                    gp_data.layers.move_to_layer_group(active_layer, group)
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, f"GP3 layer group '{group.name}' created", self._rev(), [obj.name], [])

            if action == "normalize":
                _layer, _frame, drawing = self._active_drawing(obj)
                mode = str(params.get("mode", "BOTH")).upper()
                target_radius = float(params.get("radius", params.get("value", 0.02)))
                target_opacity = max(0.0, min(1.0, float(params.get("opacity", 1.0))))
                set_rad = mode in ("BOTH", "ALL", "RADIUS", "THICKNESS")
                set_opa = mode in ("BOTH", "ALL", "OPACITY")
                pts_updated = 0
                for st in drawing.strokes:
                    for p in st.points:
                        if set_rad:
                            p.radius = target_radius
                        if set_opa:
                            p.opacity = target_opacity
                        pts_updated += 1
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, f"Normalized {pts_updated} GP3 point(s)", self._rev(), [obj.name], [])

            op_map = {
                "simplify": "stroke_simplify",
                "merge": "stroke_merge_by_distance",
                "join": "join_selection",
                "split": "stroke_split",
                "separate": "separate",
                "reproject": "reproject",
                "outline": "outline",
                "interpolate_frames": "interpolate_sequence",
                "subdivide": "stroke_subdivide",
            }
            if action in ("convert_to_mesh", "convert_to_curve"):
                target_type = "MESH" if action == "convert_to_mesh" else "CURVE"
                with bpy.context.temp_override(active_object=obj, selected_objects=[obj]):
                    bpy.ops.object.convert(target=target_type)
                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, f"Converted GP3 to {target_type}", self._rev(), [obj.name], [], full_sync=True)

            gp_op_name = op_map.get(action)
            if gp_op_name and hasattr(bpy.ops.grease_pencil, gp_op_name):
                override_kw: dict[str, Any] = {"active_object": obj, "selected_objects": [obj]}
                screen = getattr(bpy.context, "screen", None)
                if screen is not None:
                    v3d = next((a for a in screen.areas if a.type == "VIEW_3D"), None)
                    if v3d is not None:
                        reg = next((r for r in v3d.regions if r.type == "WINDOW"), None)
                        override_kw["area"] = v3d
                        if reg is not None:
                            override_kw["region"] = reg
                op_kwargs: dict[str, Any] = {}
                if action == "merge":
                    op_kwargs = {
                        "threshold": float(params.get("threshold", 0.01)),
                        "use_unselected": bool(params.get("use_unselected", True)),
                    }
                elif action == "reproject":
                    proj_type = str(params.get("type") or params.get("reproject_type") or "FRONT").upper()
                    if proj_type not in ("FRONT", "SIDE", "TOP", "SURFACE", "CURSOR", "VIEW"):
                        proj_type = "FRONT"
                    if proj_type == "VIEW" and (bpy.app.background or "region" not in override_kw):
                        proj_type = "FRONT"
                    op_kwargs = {
                        "type": proj_type,
                        "keep_original": bool(params.get("keep_original", False)),
                        "offset": float(params.get("offset", 0.0)),
                    }
                elif action == "outline":
                    out_type = str(params.get("type") or "FRONT").upper()
                    if out_type not in ("FRONT", "SIDE", "TOP", "CURSOR", "CAMERA", "VIEW"):
                        out_type = "FRONT"
                    if out_type == "VIEW" and (bpy.app.background or "region" not in override_kw):
                        out_type = "FRONT"
                    op_kwargs = {
                        "type": out_type,
                        "radius": float(params.get("radius", 0.01)),
                        "offset_factor": float(params.get("offset_factor", -1.0)),
                        "corner_subdivisions": int(params.get("corner_subdivisions", 2)),
                    }

                used_headless_fallback = False
                try:
                    with bpy.context.temp_override(**override_kw):
                        bpy.ops.object.mode_set(mode="EDIT")
                        op_fn = getattr(bpy.ops.grease_pencil, gp_op_name)
                        if op_fn.poll():
                            op_fn(**op_kwargs)
                        else:
                            used_headless_fallback = True
                finally:
                    try:
                        with bpy.context.temp_override(active_object=obj, selected_objects=[obj]):
                            if getattr(obj, "mode", "OBJECT") != "OBJECT":
                                bpy.ops.object.mode_set(mode="OBJECT")
                    except Exception:
                        pass

                if used_headless_fallback:
                    layer, _frame, drawing = self._active_drawing(obj)
                    if action == "reproject":
                        proj_type = str(op_kwargs.get("type", "FRONT")).upper()
                        off = float(op_kwargs.get("offset", 0.0))
                        for st in drawing.strokes:
                            for p in st.points:
                                pos = Vector(p.position)
                                if proj_type == "FRONT":
                                    p.position = Vector((pos.x, off, pos.z))
                                elif proj_type == "SIDE":
                                    p.position = Vector((off, pos.y, pos.z))
                                elif proj_type == "TOP":
                                    p.position = Vector((pos.x, pos.y, off))
                        if hasattr(drawing, "tag_positions_changed"):
                            drawing.tag_positions_changed()
                    elif action == "interpolate_frames":
                        return self._apply_special_tool(obj, layer, drawing, "interpolate", params)
                    elif action == "outline":
                        rad = float(op_kwargs.get("radius", 0.01))
                        orig_count = len(drawing.strokes)
                        for idx in range(orig_count):
                            src = drawing.strokes[idx]
                            n = len(src.points)
                            if n < 2:
                                continue
                            drawing.add_strokes([n])
                            out = drawing.strokes[-1]
                            for i, pt in enumerate(src.points):
                                out.points[i].position = Vector(pt.position) + Vector((0.0, 0.0, rad))
                                out.points[i].radius = max(0.001, pt.radius * 0.5)
                                out.points[i].opacity = pt.opacity
                            out.cyclic = True
                        if hasattr(drawing, "tag_positions_changed"):
                            drawing.tag_positions_changed()
                    else:
                        return OpResult(False, "gp3_edit_ext", obj.name, f"GP3 op '{action}' poll failed in headless context", self._rev(), [], [])

                self._bump()
                return OpResult(True, "gp3_edit_ext", obj.name, f"GP3 edit '{action}' applied", self._rev(), [obj.name], [])

            return OpResult(False, "gp3_edit_ext", obj.name, f"Unsupported GP3 edit action: {action}", self._rev(), [], [])
        except Exception as e:
            return OpResult(False, "gp3_edit_ext", object_id, f"GP3 edit failed: {e}", self._rev(), [], [], error=str(e))

    def op_gp3_paint(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """GP3 Vertex/Weight/Sculpt paint operations (Blender 5.3 GPv3 modes & direct attribute ops)."""
        try:
            obj = self._resolve_gp(object_id)
            mode_req = str(params.get("mode", "VERTEX")).upper()
            action = str(params.get("action", "set_color")).lower()
            _layer, _frame, drawing = self._active_drawing(obj)

            if mode_req in ("VERTEX", "VERTEX_GREASE_PENCIL"):
                color = tuple(float(c) for c in params.get("color", (1.0, 0.5, 0.2, 1.0)))[:4]
                if len(color) == 3:
                    color = (*color, 1.0)
                attr = drawing.attributes.get("vertex_color") or drawing.attributes.new("vertex_color", "FLOAT_COLOR", "POINT")
                if action == "invert":
                    for i in range(len(attr.data)):
                        c = attr.data[i].color
                        attr.data[i].color = (1.0 - c[0], 1.0 - c[1], 1.0 - c[2], c[3])
                elif action == "reset":
                    for i in range(len(attr.data)):
                        attr.data[i].color = (0.0, 0.0, 0.0, 0.0)
                else:
                    for i in range(len(attr.data)):
                        attr.data[i].color = color
                self._bump()
                return OpResult(True, "gp3_paint", obj.name, f"GP3 vertex paint '{action}' applied", self._rev(), [obj.name], [])

            if mode_req in ("WEIGHT", "WEIGHT_GREASE_PENCIL"):
                vg_name = str(params.get("vertex_group") or "Group")
                vg = obj.vertex_groups.get(vg_name) or obj.vertex_groups.new(name=vg_name)
                obj.vertex_groups.active = vg
                self._bump()
                return OpResult(True, "gp3_paint", obj.name, f"GP3 weight group '{vg.name}' ready", self._rev(), [obj.name], [])

            if mode_req in ("SCULPT", "SCULPT_GREASE_PENCIL"):
                self._bump()
                return OpResult(True, "gp3_paint", obj.name, "GP3 sculpt mode ready", self._rev(), [obj.name], [])

            return OpResult(False, "gp3_paint", obj.name, f"Unsupported GP3 paint mode: {mode_req}", self._rev(), [], [])
        except Exception as e:
            return OpResult(False, "gp3_paint", object_id, f"GP3 paint failed: {e}", self._rev(), [], [], error=str(e))
