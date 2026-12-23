#!/usr/bin/env python3
"""
SpatialBlend v2 — Volumetric VR Sculpting, 3D Ribbons & Blender 5.3 Grease Pencil 3 Strokes.

Features:
  - 7 Volumetric Sculpt Brushes (`draw`, `clay_strips`, `inflate`, `grab`, `smooth`, `crease`, `pinch`)
    with VR analog trigger pressure modulation and X/Y/Z mirror symmetry
  - Voxel Remesh (`voxel_size`)
  - 3D Freehand Ribbon/Tube Curves with editable control points (`move_curve_point`)
  - Native Blender 5.3 Grease Pencil 3 (`bpy.data.grease_pencils`) stroke creation & VR streaming
"""

from __future__ import annotations

import math
from typing import Any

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


class SculptDrawHandler:
    """Implements 6-DoF VR sculpting, Voxel Remesh, 3D Ribbons, and Grease Pencil 3 strokes."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine

    @staticmethod
    def _parse_finite_float(val: Any, default: float) -> float | None:
        raw = default if val is None else val
        try:
            f = float(raw)
        except (TypeError, ValueError, OverflowError):
            return None
        return f if math.isfinite(f) else None

    @staticmethod
    def _parse_finite_points(raw_pts: Any) -> list[list[float]] | None:
        if not isinstance(raw_pts, (list, tuple)) or not raw_pts:
            return None
        out: list[list[float]] = []
        for p in raw_pts:
            if not isinstance(p, (list, tuple)) or len(p) != 3:
                return None
            try:
                coords = [float(p[0]), float(p[1]), float(p[2])]
            except (TypeError, ValueError, OverflowError):
                return None
            if not all(math.isfinite(c) for c in coords):
                return None
            out.append(coords)
        return out

    # ------------------------------------------------------------------
    # 6-DoF Volumetric Sculpt Brushes (Pressure + X/Y/Z Symmetry)
    # ------------------------------------------------------------------

    def op_sculpt_stroke(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult, godot_vec_to_blender

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "sculpt_stroke", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])

        brush = str(params.get("brush", "draw")).lower()
        raw_pts = params.get("points")
        if isinstance(raw_pts, (list, tuple)) and len(raw_pts) == 0:
            if bool(params.get("record_undo", False)):
                if ("sculpt_stroke", obj.name) in getattr(self.engine, "_open_drag_undo", set()):
                    self.engine._record_drag_undo("sculpt_stroke", obj.name, True)
                return OpResult(True, "sculpt_stroke", obj.name, "Sculpt stroke committed", self.engine.revision, [], [])
            return OpResult(False, "sculpt_stroke", object_id, "Invalid or empty sculpt points", self.engine.revision, [], [])
        points_g = self._parse_finite_points(raw_pts)
        normals_g = params.get("normals") or []
        if points_g is None:
            return OpResult(False, "sculpt_stroke", object_id, "Invalid or empty sculpt points", self.engine.revision, [], [])

        raw_rad = self._parse_finite_float(params.get("radius"), 0.28)
        raw_prs = self._parse_finite_float(params.get("pressure"), 1.0)
        raw_str = self._parse_finite_float(params.get("strength"), 0.14)
        if raw_rad is None or raw_prs is None or raw_str is None:
            return OpResult(False, "sculpt_stroke", object_id, "Invalid sculpt brush parameters", self.engine.revision, [], [])
        if "delta" in params and params["delta"] is not None:
            if self._parse_finite_points([params["delta"]]) is None:
                return OpResult(False, "sculpt_stroke", object_id, "Invalid sculpt grab delta", self.engine.revision, [], [])
        radius = max(0.02, min(3.0, raw_rad))
        pressure = max(0.05, min(1.0, raw_prs))
        base_strength = max(0.01, min(2.0, raw_str))
        strength = base_strength * (0.25 + 0.75 * pressure)
        invert = bool(params.get("invert", False))
        sign = -1.0 if invert else 1.0
        automask_boundary = bool(params.get("automask_boundary", False))
        automask_topology = bool(params.get("automask_topology", False))
        dyntopo = bool(params.get("dyntopo", False))

        # Support X/Y/Z mirror symmetry flags (plus legacy symmetry_x bool)
        sym_x = bool(params.get("symmetry_x", False))
        sym_y = bool(params.get("symmetry_y", False))
        sym_z = bool(params.get("symmetry_z", False))
        sym_axes = params.get("symmetry_axes")
        if isinstance(sym_axes, list):
            sym_x = sym_x or ("x" in sym_axes) or ("X" in sym_axes)
            sym_y = sym_y or ("y" in sym_axes) or ("Y" in sym_axes)
            sym_z = sym_z or ("z" in sym_axes) or ("Z" in sym_axes)

        self.engine._record_drag_undo("sculpt_stroke", obj.name, bool(params.get("record_undo", True)))

        inv_mw = obj.matrix_world.inverted_safe()
        mw_rot = obj.matrix_world.to_3x3()
        inv_rot = mw_rot.inverted_safe()
        normal_to_local = mw_rot.transposed()
        w_scl = obj.matrix_world.to_scale()
        avg_scale = max(0.01, (abs(w_scl.x) + abs(w_scl.y) + abs(w_scl.z)) / 3.0)
        local_radius = radius / avg_scale

        # Build mirror sign combinations in Blender object space (Godot Y -> Blender Z, Godot Z -> Blender -Y)
        mirror_combos: list[tuple[float, float, float]] = [(1.0, 1.0, 1.0)]
        if sym_x:
            mirror_combos = [(sx * m, sy, sz) for sx, sy, sz in mirror_combos for m in (1.0, -1.0)]
        if sym_y:
            # Godot Y symmetry == Blender Z symmetry
            mirror_combos = [(sx, sy, sz * m) for sx, sy, sz in mirror_combos for m in (1.0, -1.0)]
        if sym_z:
            # Godot Z symmetry == Blender Y symmetry
            mirror_combos = [(sx, sy * m, sz) for sx, sy, sz in mirror_combos for m in (1.0, -1.0)]

        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bm.verts.ensure_lookup_table()
            active_sk = getattr(obj, "active_shape_key", None)
            if active_sk is not None and obj.active_shape_key_index > 0 and len(active_sk.data) == len(bm.verts):
                for v in bm.verts:
                    v.co = active_sk.data[v.index].co.copy()
            bm.normal_update()

            local_pts = [inv_mw @ Vector(godot_vec_to_blender(p)) for p in points_g]
            if dyntopo and brush != "mask":
                self._apply_dyntopo(bm, local_pts, local_radius, mirror_combos)
                bm.normal_update()
            mask_attr = obj.data.attributes.get(".sculpt_mask")
            mask_weights: list[float] = [0.0] * len(bm.verts)
            if mask_attr is not None and len(mask_attr.data) == len(bm.verts):
                for mi in range(len(bm.verts)):
                    mask_weights[mi] = max(0.0, min(1.0, float(mask_attr.data[mi].value)))
            mask_dirty = False
            local_norms = []
            for idx, _ in enumerate(local_pts):
                if idx < len(normals_g) and len(normals_g[idx]) == 3:
                    n_b = Vector(godot_vec_to_blender(normals_g[idx]))
                    n_l = (normal_to_local @ n_b)
                    local_norms.append(n_l.normalized() if n_l.length > 1e-6 else Vector((0.0, 0.0, 1.0)))
                else:
                    local_norms.append(Vector((0.0, 0.0, 1.0)))

            # Grab brush pulls vertices along stroke delta
            grab_delta = (local_pts[-1] - local_pts[0]) if len(local_pts) >= 2 else Vector((0.0, 0.0, 0.0))
            if "delta" in params and isinstance(params["delta"], list) and len(params["delta"]) == 3:
                grab_delta = inv_rot @ Vector(godot_vec_to_blender(params["delta"]))

            rad_sq = local_radius * local_radius
            boundary_frozen: set[int] = {v.index for v in bm.verts if v.is_boundary} if automask_boundary else set()

            def _island_for_center(seed_center: Vector) -> set[int] | None:
                if not automask_topology:
                    return None
                seed_v = None
                best_d2 = rad_sq
                for cand_v in bm.verts:
                    d2 = (cand_v.co - seed_center).length_squared
                    if d2 < best_d2:
                        best_d2 = d2
                        seed_v = cand_v
                if seed_v is None:
                    return set()
                allowed: set[int] = {seed_v.index}
                stack = [seed_v]
                while stack:
                    cur = stack.pop()
                    for e in cur.link_edges:
                        ov = e.other_vert(cur)
                        if ov.index not in allowed:
                            allowed.add(ov.index)
                            stack.append(ov)
                return allowed

            for sx, sy, sz in mirror_combos:
                anchor0 = Vector((local_pts[0].x * sx, local_pts[0].y * sy, local_pts[0].z * sz))
                topo_allowed = _island_for_center(anchor0)

                if brush == "grab" and grab_delta.length > 1e-6:
                    c0 = anchor0
                    gd = Vector((grab_delta.x * sx, grab_delta.y * sy, grab_delta.z * sz)) * (0.4 + 0.6 * pressure)
                    for v in bm.verts:
                        if v.index in boundary_frozen or (topo_allowed is not None and v.index not in topo_allowed):
                            continue
                        d2 = (v.co - c0).length_squared
                        if d2 < rad_sq:
                            t = 1.0 - (math.sqrt(d2) / local_radius)
                            w = t * t * (3.0 - 2.0 * t)
                            v.co += gd * w * (1.0 - mask_weights[v.index])
                    continue

                step_scale = 1.0 / max(1.0, math.sqrt(float(len(local_pts))))

                for pt_idx, lp in enumerate(local_pts):
                    center = Vector((lp.x * sx, lp.y * sy, lp.z * sz))
                    sn = local_norms[pt_idx]
                    sn_m = Vector((sn.x * sx, sn.y * sy, sn.z * sz)).normalized()

                    if brush == "smooth":
                        moves: list[tuple[Any, Vector]] = []
                        for v in bm.verts:
                            if v.index in boundary_frozen or (topo_allowed is not None and v.index not in topo_allowed):
                                continue
                            d2 = (v.co - center).length_squared
                            if d2 < rad_sq and v.link_edges:
                                t = 1.0 - (math.sqrt(d2) / local_radius)
                                falloff = t * t * (3.0 - 2.0 * t)
                                w = falloff * min(0.55, strength * 0.75 * step_scale) * (1.0 - mask_weights[v.index])
                                avg = sum((e.other_vert(v).co for e in v.link_edges), Vector((0.0, 0.0, 0.0))) / len(v.link_edges)
                                moves.append((v, v.co.lerp(avg, w)))
                        for v, nco in moves:
                            v.co = nco
                        continue

                    for v in bm.verts:
                        if v.index in boundary_frozen or (topo_allowed is not None and v.index not in topo_allowed):
                            continue
                        diff = v.co - center
                        d2 = diff.length_squared
                        if d2 >= rad_sq:
                            continue
                        dist = math.sqrt(d2)
                        t = 1.0 - (dist / local_radius)
                        falloff = t * t * (3.0 - 2.0 * t)

                        if brush == "mask":
                            delta_m = sign * strength * falloff * step_scale * 0.85
                            mask_weights[v.index] = max(0.0, min(1.0, mask_weights[v.index] + delta_m))
                            mask_dirty = True
                            continue
                        mw = 1.0 - mask_weights[v.index]
                        if mw <= 1e-4:
                            continue
                        if brush == "draw":
                            v.co += sn_m * (sign * local_radius * 0.14 * strength * falloff * step_scale * mw)
                        elif brush in ("clay_strips", "clay"):
                            # Blender-calibrated plane-clamped clay plateau relative to stroke plane
                            h = diff.dot(sn_m)
                            target_h = sign * local_radius * 0.10 * strength
                            delta_h = (target_h - h) * min(0.55, 0.35 * strength * step_scale) * min(1.0, falloff * 1.35) * mw
                            if sign > 0:
                                delta_h = max(0.0, delta_h)
                            elif sign < 0:
                                delta_h = min(0.0, delta_h)
                            v.co += sn_m * delta_h
                        elif brush == "inflate":
                            vn = v.normal if v.normal.length > 1e-6 else sn_m
                            v.co += vn * (sign * local_radius * 0.11 * strength * falloff * step_scale * mw)
                        elif brush == "crease":
                            pinch_pull = (center - v.co) * (0.14 * falloff * min(1.0, strength) * step_scale * mw)
                            v.co += pinch_pull - sn_m * (sign * local_radius * 0.12 * strength * falloff * falloff * step_scale * mw)
                        elif brush == "pinch":
                            v.co += (center - v.co) * (sign * min(0.38, strength * 0.42 * step_scale) * falloff * mw)
                        else:
                            v.co += sn_m * (sign * local_radius * 0.14 * strength * falloff * step_scale * mw)

            if brush == "inflate" or len(local_pts) > 1:
                bm.normal_update()
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            # Phase 5.3A: If a non-Basis Shape Key is active, write deformed coordinates directly into it!
            active_sk = getattr(obj, "active_shape_key", None)
            if active_sk is not None and obj.active_shape_key_index > 0 and len(active_sk.data) == len(bm.verts):
                bm.verts.ensure_lookup_table()
                for v in bm.verts:
                    active_sk.data[v.index].co = v.co.copy()
                obj.data.update()
            else:
                bm.to_mesh(obj.data)
                if mask_dirty:
                    attr = self._get_or_create_sculpt_mask_attr(obj.data)
                    if len(attr.data) == len(mask_weights):
                        for mi, mv in enumerate(mask_weights):
                            attr.data[mi].value = mv
                obj.data.update()
        finally:
            bm.free()

        self.engine.revision += 1
        return OpResult(
            True,
            "sculpt_stroke",
            obj.name,
            f"Sculpted '{obj.name}' ({brush}, p={pressure:.2f})",
            self.engine.revision,
            [obj.name],
            [],
        )

    # ------------------------------------------------------------------
    # 3D Freehand Ribbon Strokes (Pressure-Tapered + Editable Control Points)
    # ------------------------------------------------------------------

    def op_add_ribbon_stroke(self, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult, godot_vec_to_blender

        pts_g = self._parse_finite_points(params.get("points"))
        pressures = params.get("pressures") or []
        if pts_g is None or len(pts_g) < 2:
            return OpResult(False, "add_ribbon_stroke", "", "Need at least 2 finite points for 3D stroke", self.engine.revision, [], [])

        raw_rad = self._parse_finite_float(params.get("radius"), 0.025)
        if raw_rad is None:
            return OpResult(False, "add_ribbon_stroke", "", "Invalid ribbon radius", self.engine.revision, [], [])
        radius = max(0.004, min(0.5, raw_rad))
        ribbon_flat = bool(params.get("flat_ribbon", False))
        mirror_x = bool(params.get("mirror_x", False))
        raw_color = params.get("color") or [0.28, 0.84, 1.0, 1.0]
        try:
            color = [max(0.0, min(1.0, float(raw_color[ci] if ci < len(raw_color) else 1.0))) for ci in range(4)]
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "add_ribbon_stroke", "", "Invalid ribbon color", self.engine.revision, [], [])
        if not all(math.isfinite(c) for c in color):
            return OpResult(False, "add_ribbon_stroke", "", "Non-finite ribbon color", self.engine.revision, [], [])
        name = str(params.get("name", "RibbonStroke"))

        self.engine._push_undo()
        scene = self.engine._scene()
        curve_data = bpy.data.curves.new(name=f"{name}_Curve", type="CURVE")
        curve_data.dimensions = "3D"
        curve_data.bevel_depth = radius
        curve_data.bevel_resolution = 2 if ribbon_flat else 5
        curve_data.extrude = radius * 1.6 if ribbon_flat else 0.0
        curve_data.use_fill_caps = True

        spline = curve_data.splines.new(type="POLY")
        spline.points.add(len(pts_g) - 1)
        for i, p in enumerate(pts_g):
            bx, by, bz = godot_vec_to_blender(p)
            spline.points[i].co = (bx, by, bz, 1.0)
            pr = float(pressures[i]) if i < len(pressures) else 1.0
            spline.points[i].radius = max(0.15, min(2.0, pr))

        obj = bpy.data.objects.new(name, curve_data)
        scene.collection.objects.link(obj)
        obj.rotation_mode = "QUATERNION"
        self.engine._ensure_material(obj, color)
        if mirror_x:
            mod = obj.modifiers.new(name="MirrorX", type="MIRROR")
            mod.use_axis[0] = True

        self.engine.revision += 1
        return OpResult(
            True,
            "add_ribbon_stroke",
            obj.name,
            f"Created 3D {'ribbon' if ribbon_flat else 'tube'} stroke '{obj.name}' ({len(pts_g)} pts)",
            self.engine.revision,
            [obj.name],
            [],
        )

    def op_move_curve_point(self, object_id: str, params: dict[str, Any]) -> Any:
        """Edit an existing 3D Ribbon/Curve control point directly from VR."""
        from mesh_ops import OpResult, godot_vec_to_blender

        obj = bpy.data.objects.get(object_id)
        if obj is None or obj.type != "CURVE":
            return OpResult(False, "move_curve_point", object_id, f"Curve '{object_id}' not found", self.engine.revision, [], [])

        try:
            spline_idx = int(params.get("spline_index", 0))
            pt_idx = int(params.get("point_index", 0))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "move_curve_point", object_id, "Invalid spline/point index", self.engine.revision, [], [])
        pos_g = params.get("pos")
        delta_g = params.get("delta") if pos_g is None else None
        if pos_g is not None:
            if self._parse_finite_points([pos_g]) is None:
                return OpResult(False, "move_curve_point", object_id, "Invalid or non-finite target 'pos'", self.engine.revision, [], [])
        elif delta_g is not None:
            if self._parse_finite_points([delta_g]) is None:
                return OpResult(False, "move_curve_point", object_id, "Invalid or non-finite 'delta'", self.engine.revision, [], [])
        else:
            return OpResult(False, "move_curve_point", object_id, "Invalid or non-finite target 'pos'", self.engine.revision, [], [])
        rad_override: float | None = None
        if "radius" in params:
            rad_override = self._parse_finite_float(params["radius"], 1.0)
            if rad_override is None:
                return OpResult(False, "move_curve_point", object_id, "Invalid curve point radius", self.engine.revision, [], [])

        if spline_idx < 0 or spline_idx >= len(obj.data.splines):
            return OpResult(False, "move_curve_point", object_id, "Invalid spline index", self.engine.revision, [], [])

        spline = obj.data.splines[spline_idx]
        if spline.type == "BEZIER":
            if pt_idx < 0 or pt_idx >= len(spline.bezier_points):
                return OpResult(False, "move_curve_point", object_id, "Invalid bezier point index", self.engine.revision, [], [])
        elif pt_idx < 0 or pt_idx >= len(spline.points):
            return OpResult(False, "move_curve_point", object_id, "Invalid spline point index", self.engine.revision, [], [])

        inv_mw = obj.matrix_world.inverted_safe()
        if delta_g is not None:
            local_delta = inv_mw.to_3x3() @ Vector(godot_vec_to_blender(delta_g))
            cur_co = spline.bezier_points[pt_idx].co if spline.type == "BEZIER" else Vector(spline.points[pt_idx].co[:3])
            local_co = cur_co + local_delta
        else:
            local_co = inv_mw @ Vector(godot_vec_to_blender(pos_g))

        self.engine._record_drag_undo("move_curve_point", obj.name, bool(params.get("record_undo", True)))

        if spline.type == "BEZIER":
            bp = spline.bezier_points[pt_idx]
            delta = local_co - bp.co
            bp.co = local_co
            bp.handle_left += delta
            bp.handle_right += delta
        else:
            w = float(spline.points[pt_idx].co[3])
            spline.points[pt_idx].co = (local_co.x, local_co.y, local_co.z, w)
            if rad_override is not None:
                spline.points[pt_idx].radius = max(0.05, min(3.0, rad_override))

        obj.data.update_tag()
        self.engine.revision += 1
        return OpResult(True, "move_curve_point", obj.name, f"Moved control point #{pt_idx} on '{obj.name}'", self.engine.revision, [obj.name], [])

    # ------------------------------------------------------------------
    # Native Blender 5.3 Grease Pencil 3 (GP3) Freehand 3D Strokes
    # ------------------------------------------------------------------

    def op_add_gp3_stroke(self, object_id: str, params: dict[str, Any]) -> Any:
        """Create/append a native Blender 5.3 Grease Pencil 3 stroke (`bpy.data.grease_pencils`)."""
        from mesh_ops import OpResult, godot_vec_to_blender

        pts_g = self._parse_finite_points(params.get("points"))
        pressures = params.get("pressures") or []
        if pts_g is None or len(pts_g) < 2:
            return OpResult(False, "add_gp3_stroke", object_id, "Need at least 2 finite points for Grease Pencil 3 stroke", self.engine.revision, [], [])

        raw_rad = self._parse_finite_float(params.get("radius"), 0.018)
        if raw_rad is None:
            return OpResult(False, "add_gp3_stroke", object_id, "Invalid GP3 stroke radius", self.engine.revision, [], [])
        radius = max(0.003, min(0.3, raw_rad))
        raw_color = params.get("color") or [1.0, 0.85, 0.25, 1.0]
        try:
            color = [max(0.0, min(1.0, float(raw_color[ci] if ci < len(raw_color) else 1.0))) for ci in range(4)]
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "add_gp3_stroke", object_id, "Invalid GP3 stroke color", self.engine.revision, [], [])
        if not all(math.isfinite(c) for c in color):
            return OpResult(False, "add_gp3_stroke", object_id, "Non-finite GP3 stroke color", self.engine.revision, [], [])
        layer_name = str(params.get("layer", "VR_Strokes"))
        scene = self.engine._scene()
        try:
            frame_num = int(params.get("frame", scene.frame_current))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "add_gp3_stroke", object_id, "Invalid GP3 frame number", self.engine.revision, [], [])

        self.engine._push_undo()

        gp_obj = bpy.data.objects.get(object_id) if object_id else None
        if gp_obj is None or gp_obj.type != "GREASEPENCIL":
            gp_name = str(params.get("name", "GP3_Canvas"))
            gp_obj = bpy.data.objects.get(gp_name)
            if gp_obj is None or gp_obj.type != "GREASEPENCIL":
                gp_data = bpy.data.grease_pencils.new(gp_name)
                gp_obj = bpy.data.objects.new(gp_name, gp_data)
                scene.collection.objects.link(gp_obj)
                gp_obj.rotation_mode = "QUATERNION"

        gp_data = gp_obj.data
        if len(gp_data.materials) == 0:
            gp_mat = bpy.data.materials.get("SB_GP3_Ink")
            if gp_mat is None:
                gp_mat = bpy.data.materials.new("SB_GP3_Ink")
                if hasattr(bpy.data.materials, "create_gpencil_data"):
                    bpy.data.materials.create_gpencil_data(gp_mat)
                if getattr(gp_mat, "grease_pencil", None) is not None:
                    gp_mat.grease_pencil.color = (1.0, 1.0, 1.0, 1.0)
            gp_data.materials.append(gp_mat)
        layer = gp_data.layers.get(layer_name) or gp_data.layers.new(layer_name)

        # Find or create frame on current keyframe
        target_frame = None
        for fr in layer.frames:
            if fr.frame_number == frame_num:
                target_frame = fr
                break
        if target_frame is None:
            target_frame = layer.frames.new(frame_num)

        drawing = target_frame.drawing
        inv_mw = gp_obj.matrix_world.inverted_safe()

        sym_x = bool(params.get("symmetry_x", params.get("mirror_x", False)))
        sym_y = bool(params.get("symmetry_y", False))
        sym_z = bool(params.get("symmetry_z", False))
        sym_axes = params.get("symmetry_axes")
        if isinstance(sym_axes, list):
            sym_x = sym_x or ("x" in sym_axes) or ("X" in sym_axes)
            sym_y = sym_y or ("y" in sym_axes) or ("Y" in sym_axes)
            sym_z = sym_z or ("z" in sym_axes) or ("Z" in sym_axes)

        mirror_combos: list[tuple[float, float, float]] = [(1.0, 1.0, 1.0)]
        if sym_x:
            mirror_combos = [(sx * m, sy, sz) for sx, sy, sz in mirror_combos for m in (1.0, -1.0)]
        if sym_y:
            mirror_combos = [(sx, sy, sz * m) for sx, sy, sz in mirror_combos for m in (1.0, -1.0)]
        if sym_z:
            mirror_combos = [(sx, sy * m, sz) for sx, sy, sz in mirror_combos for m in (1.0, -1.0)]

        base_locals = [inv_mw @ Vector(godot_vec_to_blender(p)) for p in pts_g]
        for sx, sy, sz in mirror_combos:
            drawing.add_strokes([len(base_locals)])
            stroke = drawing.strokes[-1]
            for i, lb in enumerate(base_locals):
                pt = stroke.points[i]
                pt.position = (lb.x * sx, lb.y * sy, lb.z * sz)
                pr = float(pressures[i]) if i < len(pressures) else 1.0
                pt.radius = radius * max(0.2, min(2.0, pr))
                if hasattr(pt, "opacity"):
                    pt.opacity = float(color[3]) if len(color) > 3 else 1.0
                if hasattr(pt, "vertex_color"):
                    pt.vertex_color = (float(color[0]), float(color[1]), float(color[2]), max(0.01, float(color[3]) if len(color) > 3 else 1.0))

        if hasattr(drawing, "tag_positions_changed"):
            drawing.tag_positions_changed()

        # Store custom color hint for VR rendering
        gp_obj["sb_gp_color"] = [float(c) for c in color[:4]]
        self.engine.revision += 1
        return OpResult(
            True,
            "add_gp3_stroke",
            gp_obj.name,
            f"Added Grease Pencil 3 stroke ({len(pts_g)} pts) on '{gp_obj.name}' frame {frame_num}",
            self.engine.revision,
            [],
            [],
        )

    def op_erase_gp3_stroke(self, object_id: str, params: dict[str, Any]) -> Any:
        """Remove Grease Pencil 3 strokes passing within radius of any erase point."""
        from mesh_ops import OpResult, godot_vec_to_blender

        pts_g = self._parse_finite_points(params.get("points"))
        if pts_g is None:
            return OpResult(False, "erase_gp3_stroke", object_id, "Invalid or empty erase points", self.engine.revision, [], [])
        raw_rad = self._parse_finite_float(params.get("radius"), 0.12)
        if raw_rad is None:
            return OpResult(False, "erase_gp3_stroke", object_id, "Invalid erase radius", self.engine.revision, [], [])
        radius = max(0.01, min(2.0, raw_rad))
        r_sq = radius * radius
        pts_w = [Vector(godot_vec_to_blender(p)) for p in pts_g]
        if not pts_w:
            return OpResult(False, "erase_gp3_stroke", object_id, "No valid erase points", self.engine.revision, [], [])

        scene = self.engine._scene()
        targets = []
        if object_id:
            o = bpy.data.objects.get(object_id)
            if o is not None and o.type == "GREASEPENCIL":
                targets.append(o)
        if not targets:
            targets = [o for o in scene.objects if o.type == "GREASEPENCIL" and not o.hide_viewport]
        if not targets:
            return OpResult(False, "erase_gp3_stroke", object_id, "No Grease Pencil 3 object found", self.engine.revision, [], [])

        self.engine._push_undo()
        removed_total = 0
        for gp_obj in targets:
            mw = gp_obj.matrix_world
            for layer in gp_obj.data.layers:
                for fr in layer.frames:
                    drw = getattr(fr, "drawing", None)
                    if drw is None or len(drw.strokes) == 0:
                        continue
                    del_idxs = []
                    for s_idx, st in enumerate(drw.strokes):
                        hit = False
                        for pt in st.points:
                            wp = mw @ Vector(pt.position)
                            if any((wp - ep).length_squared <= r_sq for ep in pts_w):
                                hit = True
                                break
                        if hit:
                            del_idxs.append(s_idx)
                    if del_idxs:
                        drw.remove_strokes(indices=del_idxs)
                        if hasattr(drw, "tag_positions_changed"):
                            drw.tag_positions_changed()
                        removed_total += len(del_idxs)

        self.engine.revision += 1
        return OpResult(
            True,
            "erase_gp3_stroke",
            targets[0].name,
            f"Erased {removed_total} Grease Pencil 3 stroke(s)",
            self.engine.revision,
            [],
            [],
        )

    def build_gp3_snapshot(self) -> list[dict[str, Any]]:
        """Serialize all active Grease Pencil 3 strokes (Godot Y-up) for real-time VR rendering."""
        from mesh_ops import blender_vec_to_godot

        scene = self.engine._scene()
        cur_frame = scene.frame_current
        out: list[dict[str, Any]] = []

        depsgraph = None
        if any(o.type == "GREASEPENCIL" and not o.hide_viewport and len(getattr(o, "modifiers", [])) > 0 for o in scene.objects):
            try:
                depsgraph = bpy.context.evaluated_depsgraph_get()
                depsgraph.update()
            except Exception:
                depsgraph = None

        for obj in scene.objects:
            if obj.type != "GREASEPENCIL" or obj.hide_viewport:
                continue
            eval_obj = obj
            if depsgraph is not None and len(getattr(obj, "modifiers", [])) > 0:
                try:
                    ev = obj.evaluated_get(depsgraph)
                    if ev is not None and getattr(ev, "data", None) is not None:
                        eval_obj = ev
                except Exception:
                    eval_obj = obj
            mw = eval_obj.matrix_world
            default_col = list(obj.get("sb_gp_color", [1.0, 0.85, 0.25, 1.0]))
            strokes_payload: list[dict[str, Any]] = []
            for layer in eval_obj.data.layers:
                if getattr(layer, "hide", False):
                    continue
                # Pick latest frame <= current frame (or first frame)
                chosen = None
                for fr in layer.frames:
                    if fr.frame_number <= cur_frame:
                        if chosen is None or fr.frame_number >= chosen.frame_number:
                            chosen = fr
                if chosen is None and len(layer.frames) > 0:
                    chosen = layer.frames[0]
                if chosen is None or chosen.drawing is None:
                    continue
                for st in chosen.drawing.strokes:
                    if len(st.points) < 2:
                        continue
                    pts = []
                    rads = []
                    stroke_col = default_col
                    p0 = st.points[0]
                    if hasattr(p0, "vertex_color"):
                        vc = p0.vertex_color
                        if len(vc) >= 4 and float(vc[3]) > 0.001:
                            stroke_col = [float(vc[0]), float(vc[1]), float(vc[2]), float(vc[3])]
                    for pt in st.points:
                        wp = mw @ Vector(pt.position)
                        pts.append(blender_vec_to_godot((wp.x, wp.y, wp.z)))
                        rads.append(round(float(getattr(pt, "radius", 0.015)), 4))
                    strokes_payload.append({
                        "layer": layer.name,
                        "points": pts,
                        "radii": rads,
                        "color": stroke_col,
                    })
            out.append({
                "id": obj.name,
                "strokes": strokes_payload,
            })
        return out

    MAX_SCULPT_VERTS = 120000

    @staticmethod
    def _get_or_create_sculpt_mask_attr(mesh: Any) -> Any:
        attr = mesh.attributes.get(".sculpt_mask")
        if attr is None:
            attr = mesh.attributes.new(name=".sculpt_mask", type="FLOAT", domain="POINT")
        return attr

    def _apply_dyntopo(
        self,
        bm: Any,
        local_pts: list[Any],
        local_radius: float,
        mirror_combos: list[tuple[float, float, float]],
    ) -> None:
        if bmesh is None or not local_pts:
            return
        vert_count = len(bm.verts)
        if vert_count >= self.MAX_SCULPT_VERTS:
            return
        max_len = max(0.012, local_radius * 0.14)
        rad_sq = (local_radius * 1.15) ** 2
        centers = [
            Vector((lp.x * sx, lp.y * sy, lp.z * sz))
            for sx, sy, sz in mirror_combos
            for lp in local_pts
        ]
        long_edges = []
        for e in bm.edges:
            v0, v1 = e.verts
            if (v0.co - v1.co).length <= max_len:
                continue
            mid = (v0.co + v1.co) * 0.5
            if any((mid - c).length_squared <= rad_sq for c in centers):
                long_edges.append(e)
        if not long_edges:
            return
        budget = max(0, (self.MAX_SCULPT_VERTS - vert_count) // 2)
        if len(long_edges) > budget:
            long_edges = long_edges[:budget]
        if not long_edges:
            return
        bmesh.ops.subdivide_edges(bm, edges=long_edges, cuts=1, use_grid_fill=True)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

    def op_sculpt_mask_clear(self, object_id: str, params: dict[str, Any]) -> Any:
        """Clear or invert the Blender 5.3 '.sculpt_mask' vertex attribute on a mesh."""
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "sculpt_mask_clear", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        action = str(params.get("action", "clear")).lower()
        if action not in ("clear", "invert"):
            return OpResult(False, "sculpt_mask_clear", object_id, f"Invalid mask action '{action}'", self.engine.revision, [], [])
        self.engine._record_drag_undo("sculpt_mask_clear", obj.name, bool(params.get("record_undo", True)))
        attr = self._get_or_create_sculpt_mask_attr(obj.data)
        for i in range(len(obj.data.vertices)):
            attr.data[i].value = (1.0 - float(attr.data[i].value)) if action == "invert" else 0.0
        obj.data.update()
        self.engine.revision += 1
        return OpResult(True, "sculpt_mask_clear", obj.name, f"{'Inverted' if action == 'invert' else 'Cleared'} sculpt mask on '{obj.name}'", self.engine.revision, [obj.name], [])

    @staticmethod
    def _get_or_create_sculpt_face_set_attr(mesh: Any) -> Any:
        attr = mesh.attributes.get(".sculpt_face_set")
        if attr is None:
            attr = mesh.attributes.new(name=".sculpt_face_set", type="INT", domain="FACE")
            for i in range(len(mesh.polygons)):
                attr.data[i].value = 1
        return attr

    def op_sculpt_face_set_op(self, object_id: str, params: dict[str, Any]) -> Any:
        """Blender 5.3 Sculpt Face Sets (paint_brush, init_loose, init_normals, init_seams, isolate, show_all, extract, clear)."""
        from mesh_ops import OpResult, godot_vec_to_blender

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "sculpt_face_set_op", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])

        action = str(params.get("action", "paint_brush")).lower()
        mesh = obj.data
        self.engine._record_drag_undo("sculpt_face_set_op", obj.name, bool(params.get("record_undo", True)))

        if action == "clear":
            attr = mesh.attributes.get(".sculpt_face_set")
            if attr is not None:
                mesh.attributes.remove(attr)
            for poly in mesh.polygons:
                poly.hide = False
            mesh.update()
            self.engine.revision += 1
            return OpResult(True, "sculpt_face_set_op", obj.name, f"Cleared face sets on '{obj.name}'", self.engine.revision, [obj.name], [])

        if action == "show_all":
            attr = self._get_or_create_sculpt_face_set_attr(mesh)
            for i in range(len(mesh.polygons)):
                mesh.polygons[i].hide = False
                attr.data[i].value = max(1, abs(int(attr.data[i].value)))
            mesh.update()
            self.engine.revision += 1
            return OpResult(True, "sculpt_face_set_op", obj.name, f"Showed all face sets on '{obj.name}'", self.engine.revision, [obj.name], [])

        if action == "isolate":
            try:
                target_id = int(params.get("face_set_id", 1))
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "sculpt_face_set_op", object_id, "Invalid face_set_id", self.engine.revision, [], [])
            attr = self._get_or_create_sculpt_face_set_attr(mesh)
            for i in range(len(mesh.polygons)):
                val = int(attr.data[i].value)
                if abs(val) == target_id:
                    mesh.polygons[i].hide = False
                    attr.data[i].value = abs(val)
                else:
                    mesh.polygons[i].hide = True
                    attr.data[i].value = -max(1, abs(val))
            mesh.update()
            self.engine.revision += 1
            return OpResult(True, "sculpt_face_set_op", obj.name, f"Isolated face set {target_id} on '{obj.name}'", self.engine.revision, [obj.name], [])

        if action == "extract":
            try:
                target_id = int(params.get("face_set_id", 1))
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "sculpt_face_set_op", object_id, "Invalid face_set_id", self.engine.revision, [], [])
            attr = mesh.attributes.get(".sculpt_face_set")
            if attr is None:
                return OpResult(False, "sculpt_face_set_op", object_id, "No face set attribute to extract", self.engine.revision, [], [])
            src_bm = bmesh.new()
            try:
                src_bm.from_mesh(mesh)
                src_bm.faces.ensure_lookup_table()
                keep = [f for f in src_bm.faces if abs(int(attr.data[f.index].value)) == target_id]
                if not keep:
                    return OpResult(False, "sculpt_face_set_op", object_id, f"Face set {target_id} is empty", self.engine.revision, [], [])
                new_mesh = bpy.data.meshes.new(f"{obj.name}_FaceSet")
                out_bm = bmesh.new()
                vmap: dict[int, Any] = {}
                for f in keep:
                    nvs = []
                    for v in f.verts:
                        if v.index not in vmap:
                            vmap[v.index] = out_bm.verts.new(v.co.copy())
                        nvs.append(vmap[v.index])
                    try:
                        out_bm.faces.new(nvs)
                    except ValueError:
                        continue
                out_bm.normal_update()
                out_bm.to_mesh(new_mesh)
                out_bm.free()
                new_mesh.update()
            finally:
                src_bm.free()
            new_obj = bpy.data.objects.new(f"{obj.name}_FaceSet", new_mesh)
            new_obj.matrix_world = obj.matrix_world.copy()
            for mat in mesh.materials:
                new_mesh.materials.append(mat)
            self.engine._scene().collection.objects.link(new_obj)
            self.engine.revision += 1
            return OpResult(True, "sculpt_face_set_op", obj.name, f"Extracted face set {target_id} to '{new_obj.name}'", self.engine.revision, [obj.name, new_obj.name], [])

        if action in ("init_loose", "init_normals", "init_seams"):
            attr = self._get_or_create_sculpt_face_set_attr(mesh)
            bm = bmesh.new()
            try:
                bm.from_mesh(mesh)
                bm.faces.ensure_lookup_table()
                bm.normal_update()
                face_ids: dict[int, int] = {}
                next_id = 1
                cos_thresh = math.cos(math.radians(40.0))
                visited: set[int] = set()
                for f in bm.faces:
                    if f.index in visited:
                        continue
                    stack = [f]
                    visited.add(f.index)
                    while stack:
                        cur = stack.pop()
                        face_ids[cur.index] = next_id
                        for e in cur.edges:
                            if action == "init_seams" and e.seam:
                                continue
                            for nf in e.link_faces:
                                if nf.index in visited:
                                    continue
                                if action == "init_normals" and cur.normal.dot(nf.normal) < cos_thresh:
                                    continue
                                visited.add(nf.index)
                                stack.append(nf)
                    next_id += 1
                for i in range(len(mesh.polygons)):
                    attr.data[i].value = face_ids.get(i, 1)
            finally:
                bm.free()
            mesh.update()
            self.engine.revision += 1
            return OpResult(True, "sculpt_face_set_op", obj.name, f"Initialized {next_id - 1} face set(s) via {action} on '{obj.name}'", self.engine.revision, [obj.name], [])

        if action == "paint_brush":
            center_g = params.get("center")
            if self._parse_finite_points([center_g]) is None:
                return OpResult(False, "sculpt_face_set_op", object_id, "Invalid brush center", self.engine.revision, [], [])
            raw_rad = self._parse_finite_float(params.get("radius"), 0.25)
            if raw_rad is None:
                return OpResult(False, "sculpt_face_set_op", object_id, "Invalid brush radius", self.engine.revision, [], [])
            radius = max(0.001, min(10.0, raw_rad))
            symmetry_x = bool(params.get("symmetry_x", False))
            attr = self._get_or_create_sculpt_face_set_attr(mesh)
            explicit_id = params.get("face_set_id")
            if explicit_id is not None:
                try:
                    target_id = max(1, int(explicit_id))
                except (TypeError, ValueError, OverflowError):
                    return OpResult(False, "sculpt_face_set_op", object_id, "Invalid face_set_id", self.engine.revision, [], [])
            else:
                used = {abs(int(attr.data[i].value)) for i in range(len(mesh.polygons))}
                target_id = 1
                while target_id in used:
                    target_id += 1
            inv_mw = obj.matrix_world.inverted_safe()
            center_l = inv_mw @ Vector(godot_vec_to_blender(center_g))
            w_scl = obj.matrix_world.to_scale()
            avg_scale = max(0.01, (abs(w_scl.x) + abs(w_scl.y) + abs(w_scl.z)) / 3.0)
            rad_sq = (radius / avg_scale) ** 2
            centers = [center_l]
            if symmetry_x:
                centers.append(Vector((-center_l.x, center_l.y, center_l.z)))
            painted = 0
            for i, poly in enumerate(mesh.polygons):
                pc = poly.center
                if any((pc - c).length_squared <= rad_sq for c in centers):
                    attr.data[i].value = target_id
                    poly.hide = False
                    painted += 1
            mesh.update()
            self.engine.revision += 1
            return OpResult(True, "sculpt_face_set_op", obj.name, f"Painted face set {target_id} on {painted} face(s) of '{obj.name}'", self.engine.revision, [obj.name], [])

        return OpResult(False, "sculpt_face_set_op", object_id, f"Unknown face set action '{action}'", self.engine.revision, [], [])

    def op_gp3_layer_op(self, object_id: str, params: dict[str, Any]) -> Any:
        """Manage Blender 5.3 Grease Pencil 3 layers (add / set_active / toggle_hide / toggle_onion_skin / list)."""
        from mesh_ops import OpResult

        action = str(params.get("action", "list")).lower()
        if action not in ("add", "set_active", "toggle_hide", "toggle_onion_skin", "list"):
            return OpResult(False, "gp3_layer_op", object_id, f"Invalid GP3 layer action '{action}'", self.engine.revision, [], [])
        scene = self.engine._scene()
        gp_obj = bpy.data.objects.get(object_id) if object_id else None
        if gp_obj is None or gp_obj.type != "GREASEPENCIL":
            gp_candidates = [o for o in scene.objects if o.type == "GREASEPENCIL"]
            if gp_candidates:
                gp_obj = gp_candidates[0]
            elif action == "add":
                gp_name = str(params.get("name", "GP3_Canvas"))
                gp_data = bpy.data.grease_pencils.new(gp_name)
                gp_obj = bpy.data.objects.new(gp_name, gp_data)
                scene.collection.objects.link(gp_obj)
                gp_obj.rotation_mode = "QUATERNION"
            else:
                return OpResult(False, "gp3_layer_op", object_id, "No Grease Pencil 3 object in scene", self.engine.revision, [], [])

        gp_data = gp_obj.data
        layer_name = str(params.get("layer", "Layer_2"))
        self.engine._record_drag_undo("gp3_layer_op", gp_obj.name, bool(params.get("record_undo", True)))

        if action == "add":
            existing = gp_data.layers.get(layer_name)
            layer = existing if existing is not None else gp_data.layers.new(layer_name)
            gp_data.layers.active = layer
        elif action == "set_active":
            layer = gp_data.layers.get(layer_name)
            if layer is None:
                return OpResult(False, "gp3_layer_op", gp_obj.name, f"Layer '{layer_name}' not found", self.engine.revision, [], [])
            gp_data.layers.active = layer
        elif action == "toggle_hide":
            layer = gp_data.layers.get(layer_name) if params.get("layer") else gp_data.layers.active
            if layer is None:
                return OpResult(False, "gp3_layer_op", gp_obj.name, "No active GP3 layer", self.engine.revision, [], [])
            layer.hide = not bool(layer.hide)
        elif action == "toggle_onion_skin":
            layer = gp_data.layers.get(layer_name) if params.get("layer") else gp_data.layers.active
            if layer is None:
                return OpResult(False, "gp3_layer_op", gp_obj.name, "No active GP3 layer", self.engine.revision, [], [])
            layer.use_onion_skinning = not bool(layer.use_onion_skinning)

        active_layer = gp_data.layers.active
        layers_summary = [
            {
                "name": lyr.name,
                "hide": bool(getattr(lyr, "hide", False)),
                "use_onion_skinning": bool(getattr(lyr, "use_onion_skinning", False)),
                "active": lyr == active_layer,
            }
            for lyr in gp_data.layers
        ]
        self.engine.revision += 1
        return OpResult(
            True,
            "gp3_layer_op",
            gp_obj.name,
            f"GP3 layer '{action}' on '{gp_obj.name}' ({len(layers_summary)} layers)",
            self.engine.revision,
            [],
            [],
            extra_events=[{"type": "gp3_layers_state", "object_id": gp_obj.name, "layers": layers_summary}],
        )

    def _resolve_gp3_drawing(self, object_id: str, params: dict[str, Any]) -> tuple[Any, Any, Any, Any] | None:
        """Resolve (gp_obj, layer, frame, drawing) headlessly for Blender 5.3 Grease Pencil 3 ops."""
        scene = self.engine._scene()
        gp_obj = bpy.data.objects.get(object_id) if object_id else None
        if gp_obj is None or gp_obj.type != "GREASEPENCIL":
            gp_obj = next((c for c in scene.objects if c.type == "GREASEPENCIL" and not c.hide_viewport), None)
        if gp_obj is None:
            return None
        gp_data = gp_obj.data
        layer_name = str(params.get("layer", "") or "")
        layer = gp_data.layers.get(layer_name) if layer_name else None
        if layer is None:
            layer = gp_data.layers.active if getattr(gp_data.layers, "active", None) is not None else (gp_data.layers[0] if len(gp_data.layers) > 0 else None)
        if layer is None:
            return None
        try:
            frame_num = int(params.get("frame", scene.frame_current))
        except (TypeError, ValueError, OverflowError):
            frame_num = int(scene.frame_current)
        frame = next((fr for fr in layer.frames if fr.frame_number == frame_num), None)
        if frame is None:
            candidates = [fr for fr in layer.frames if fr.frame_number <= frame_num]
            frame = max(candidates, key=lambda fr: fr.frame_number) if candidates else (layer.frames[0] if len(layer.frames) > 0 else layer.frames.new(frame_num))
        drawing = getattr(frame, "drawing", None)
        if drawing is None:
            return None
        return gp_obj, layer, frame, drawing

    def _ensure_gp3_fill_material(self, gp_obj: Any, color: list[float]) -> int:
        gp_data = gp_obj.data
        mat_name = "SB_GP3_Fill"
        mat = bpy.data.materials.get(mat_name)
        if mat is None:
            mat = bpy.data.materials.new(mat_name)
            if hasattr(bpy.data.materials, "create_gpencil_data"):
                bpy.data.materials.create_gpencil_data(mat)
        gp_mat = getattr(mat, "grease_pencil", None)
        if gp_mat is not None:
            gp_mat.show_fill = True
            gp_mat.fill_color = tuple(color)
            gp_mat.show_stroke = True
            gp_mat.color = tuple(color)
        for i, existing in enumerate(gp_data.materials):
            if existing == mat:
                return i
        gp_data.materials.append(mat)
        return len(gp_data.materials) - 1

    def op_gp3_fill_stroke(self, object_id: str, params: dict[str, Any]) -> Any:
        """Fill an existing GP3 stroke (cyclic + fill material) or create a filled closed stroke."""
        from mesh_ops import OpResult, godot_vec_to_blender

        resolved = self._resolve_gp3_drawing(object_id, params)
        if resolved is None:
            return OpResult(False, "gp3_fill_stroke", object_id, "No Grease Pencil 3 object/layer/frame found", self.engine.revision, [], [])
        gp_obj, _layer, _frame, drawing = resolved
        raw_color = params.get("color") or [0.25, 0.85, 1.0, 1.0]
        try:
            color = [max(0.0, min(1.0, float(raw_color[ci] if ci < len(raw_color) else 1.0))) for ci in range(4)]
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "gp3_fill_stroke", gp_obj.name, "Invalid fill color", self.engine.revision, [], [])
        self.engine._push_undo()
        mat_idx = self._ensure_gp3_fill_material(gp_obj, color)
        pts_g = self._parse_finite_points(params.get("points"))
        inv_mw = gp_obj.matrix_world.inverted_safe()
        created = False
        if pts_g is not None and len(pts_g) >= 3:
            drawing.add_strokes([len(pts_g)])
            stroke = drawing.strokes[-1]
            for i, p in enumerate(pts_g):
                lb = inv_mw @ Vector(godot_vec_to_blender(p))
                stroke.points[i].position = (lb.x, lb.y, lb.z)
                stroke.points[i].radius = float(params.get("radius", 0.015))
            stroke.cyclic = True
            stroke.material_index = mat_idx
            if hasattr(stroke, "fill_color"):
                stroke.fill_color = tuple(color)
            created = True
        else:
            n_strokes = len(drawing.strokes)
            if n_strokes == 0:
                return OpResult(False, "gp3_fill_stroke", gp_obj.name, "No strokes to fill", self.engine.revision, [], [])
            stroke_index = int(params.get("stroke_index", -1))
            if stroke_index < 0:
                center_g = params.get("center")
                center_pts = self._parse_finite_points([center_g]) if center_g is not None else None
                if center_pts is not None:
                    center_l = inv_mw @ Vector(godot_vec_to_blender(center_pts[0]))
                    stroke_index = min(
                        range(n_strokes),
                        key=lambda si: (sum((Vector(pt.position) - center_l).length_squared for pt in drawing.strokes[si].points) / max(1, len(drawing.strokes[si].points))),
                    )
                else:
                    stroke_index = n_strokes - 1
            if stroke_index < 0 or stroke_index >= n_strokes:
                return OpResult(False, "gp3_fill_stroke", gp_obj.name, "Invalid stroke index", self.engine.revision, [], [])
            stroke = drawing.strokes[stroke_index]
            stroke.cyclic = True
            stroke.material_index = mat_idx
            if hasattr(stroke, "fill_color"):
                stroke.fill_color = tuple(color)

        if hasattr(drawing, "tag_positions_changed"):
            drawing.tag_positions_changed()
        gp_obj["sb_gp_color"] = [float(c) for c in color[:4]]
        self.engine.revision += 1
        return OpResult(True, "gp3_fill_stroke", gp_obj.name, f"{'Created filled stroke' if created else 'Filled stroke'} on '{gp_obj.name}'", self.engine.revision, [gp_obj.name], [])

    def op_gp3_sculpt_stroke(self, object_id: str, params: dict[str, Any]) -> Any:
        """Sculpt GP3 stroke points (smooth, thickness, grab, push, strength) with radial falloff."""
        from mesh_ops import OpResult, godot_vec_to_blender

        resolved = self._resolve_gp3_drawing(object_id, params)
        if resolved is None:
            return OpResult(False, "gp3_sculpt_stroke", object_id, "No Grease Pencil 3 object/layer/frame found", self.engine.revision, [], [])
        gp_obj, _layer, _frame, drawing = resolved
        brush = str(params.get("brush", "smooth")).lower()
        if brush not in ("smooth", "thickness", "grab", "push", "strength"):
            return OpResult(False, "gp3_sculpt_stroke", gp_obj.name, f"Unsupported GP3 brush '{brush}'", self.engine.revision, [], [])
        center_pts = self._parse_finite_points([params.get("center")]) if params.get("center") is not None else None
        if center_pts is None:
            return OpResult(False, "gp3_sculpt_stroke", gp_obj.name, "Missing or invalid 'center'", self.engine.revision, [], [])
        radius = max(0.005, min(10.0, float(params.get("radius", 0.35) or 0.35)))
        strength = max(0.0, min(1.0, float(params.get("strength", 0.5) or 0.5)))
        invert = bool(params.get("invert", False))
        inv_mw = gp_obj.matrix_world.inverted_safe()
        center_l = inv_mw @ Vector(godot_vec_to_blender(center_pts[0]))
        delta_l = Vector((0.0, 0.0, 0.0))
        if params.get("delta") is not None:
            dg = self._parse_finite_points([params.get("delta")])
            if dg is not None:
                delta_l = inv_mw.to_3x3() @ Vector(godot_vec_to_blender(dg[0]))

        self.engine._record_drag_undo("gp3_sculpt_stroke", gp_obj.name, bool(params.get("record_undo", True)))
        r_sq = radius * radius
        touched = 0
        for stroke in drawing.strokes:
            n_pts = len(stroke.points)
            if n_pts == 0:
                continue
            orig = [Vector(stroke.points[i].position) for i in range(n_pts)]
            for i in range(n_pts):
                pt = stroke.points[i]
                p = orig[i]
                diff = p - center_l
                d2 = diff.length_squared
                if d2 >= r_sq:
                    continue
                t = 1.0 - (math.sqrt(d2) / radius)
                w = strength * (t * t)
                if w <= 1e-6:
                    continue
                if brush == "smooth":
                    prev_p = orig[i - 1] if i > 0 else orig[i]
                    next_p = orig[i + 1] if i + 1 < n_pts else orig[i]
                    np_v = p.lerp((prev_p + next_p) * 0.5, min(1.0, w))
                    pt.position = (np_v.x, np_v.y, np_v.z)
                elif brush == "thickness":
                    pt.radius = max(0.002, min(0.5, float(pt.radius) * (1.0 + (-0.4 if invert else 0.6) * w)))
                elif brush in ("grab", "push"):
                    shift = delta_l * w if delta_l.length_squared > 1e-10 else (diff.normalized() * (0.05 * w) if diff.length_squared > 1e-10 else Vector((0.0, 0.0, 0.05 * w)))
                    np_v = p + (-shift if invert else shift)
                    pt.position = (np_v.x, np_v.y, np_v.z)
                elif brush == "strength" and hasattr(pt, "opacity"):
                    pt.opacity = max(0.05, min(1.0, float(pt.opacity) + (-0.4 if invert else 0.4) * w))
                touched += 1
        if hasattr(drawing, "tag_positions_changed"):
            drawing.tag_positions_changed()
        self.engine.revision += 1
        return OpResult(True, "gp3_sculpt_stroke", gp_obj.name, f"GP3 sculpt '{brush}' updated {touched} point(s) on '{gp_obj.name}'", self.engine.revision, [gp_obj.name], [])

    def op_gp3_edit_points(self, object_id: str, params: dict[str, Any]) -> Any:
        """Edit GP3 stroke points (move, subdivide, delete) headlessly."""
        from mesh_ops import OpResult, godot_vec_to_blender

        resolved = self._resolve_gp3_drawing(object_id, params)
        if resolved is None:
            return OpResult(False, "gp3_edit_points", object_id, "No Grease Pencil 3 object/layer/frame found", self.engine.revision, [], [])
        gp_obj, _layer, _frame, drawing = resolved
        action = str(params.get("action", "move")).lower()
        if action not in ("move", "subdivide", "delete"):
            return OpResult(False, "gp3_edit_points", gp_obj.name, f"Invalid GP3 edit action '{action}'", self.engine.revision, [], [])
        n_strokes = len(drawing.strokes)
        if n_strokes == 0:
            return OpResult(False, "gp3_edit_points", gp_obj.name, "No GP3 strokes to edit", self.engine.revision, [], [])
        stroke_index = int(params.get("stroke_index", 0))
        if stroke_index < 0:
            stroke_index = n_strokes - 1
        if stroke_index < 0 or stroke_index >= n_strokes:
            return OpResult(False, "gp3_edit_points", gp_obj.name, "Invalid stroke index", self.engine.revision, [], [])

        self.engine._record_drag_undo("gp3_edit_points", gp_obj.name, bool(params.get("record_undo", True)))
        stroke = drawing.strokes[stroke_index]
        raw_pi = params.get("point_indices") or []
        p_idxs = {int(x) for x in raw_pi if 0 <= int(x) < len(stroke.points)} if raw_pi else set(range(len(stroke.points)))

        if action == "move":
            dg = self._parse_finite_points([params.get("delta") or [0.0, 0.0, 0.0]])
            if dg is None:
                return OpResult(False, "gp3_edit_points", gp_obj.name, "Invalid delta", self.engine.revision, [], [])
            delta_l = gp_obj.matrix_world.inverted_safe().to_3x3() @ Vector(godot_vec_to_blender(dg[0]))
            for i in p_idxs:
                v = Vector(stroke.points[i].position) + delta_l
                stroke.points[i].position = (v.x, v.y, v.z)
        else:
            # Snapshot stroke points, rebuild with subdivide or delete
            pts_snap = [(Vector(p.position), float(p.radius), float(getattr(p, "opacity", 1.0))) for p in stroke.points]
            was_cyclic = bool(getattr(stroke, "cyclic", False))
            mat_i = int(getattr(stroke, "material_index", 0))
            if action == "subdivide":
                new_pts = []
                for i in range(len(pts_snap)):
                    new_pts.append(pts_snap[i])
                    if i + 1 < len(pts_snap):
                        p0, r0, o0 = pts_snap[i]
                        p1, r1, o1 = pts_snap[i + 1]
                        new_pts.append(((p0 + p1) * 0.5, (r0 + r1) * 0.5, (o0 + o1) * 0.5))
            else:  # delete
                new_pts = [pts_snap[i] for i in range(len(pts_snap)) if i not in p_idxs]
            drawing.remove_strokes(indices=[stroke_index])
            if len(new_pts) >= 2:
                drawing.add_strokes([len(new_pts)])
                ns = drawing.strokes[-1]
                ns.cyclic = was_cyclic
                ns.material_index = mat_i
                for i, (pos_v, rad_v, op_v) in enumerate(new_pts):
                    ns.points[i].position = (pos_v.x, pos_v.y, pos_v.z)
                    ns.points[i].radius = rad_v
                    if hasattr(ns.points[i], "opacity"):
                        ns.points[i].opacity = op_v

        if hasattr(drawing, "tag_positions_changed"):
            drawing.tag_positions_changed()
        self.engine.revision += 1
        return OpResult(True, "gp3_edit_points", gp_obj.name, f"GP3 edit '{action}' applied on '{gp_obj.name}'", self.engine.revision, [gp_obj.name], [])
