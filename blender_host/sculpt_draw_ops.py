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
        points_g = self._parse_finite_points(params.get("points"))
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

        inv_mw = obj.matrix_world.inverted()
        mw_rot = obj.matrix_world.to_3x3()
        inv_rot = mw_rot.inverted()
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
                            v.co += gd * w
                    continue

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
                                w = (t * t * (3.0 - 2.0 * t)) * min(0.75, strength * 2.2)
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

                        if brush == "draw":
                            v.co += sn_m * (sign * strength * 0.45 * falloff)
                        elif brush in ("clay_strips", "clay"):
                            # Flat-topped clay plateau push along stroke plane normal
                            plateau = min(1.0, falloff * 1.45)
                            v.co += sn_m * (sign * strength * 0.36 * plateau)
                        elif brush == "inflate":
                            vn = v.normal if v.normal.length > 1e-6 else sn_m
                            v.co += vn * (sign * strength * 0.42 * falloff)
                        elif brush == "crease":
                            # Pinches inward toward center while pushing sharp ridge/valley
                            pinch_pull = (center - v.co) * (0.28 * falloff * min(1.0, strength * 2.0))
                            v.co += pinch_pull - sn_m * (sign * strength * 0.40 * falloff * falloff)
                        elif brush == "pinch":
                            # Pulls vertices tightly toward brush center (or magnifies if inverted)
                            v.co += (center - v.co) * (sign * min(0.65, strength * 1.8) * falloff)
                        else:
                            v.co += sn_m * (sign * strength * 0.40 * falloff)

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
        if self._parse_finite_points([pos_g]) is None:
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

        inv_mw = obj.matrix_world.inverted()
        local_co = inv_mw @ Vector(godot_vec_to_blender(pos_g))

        self.engine._record_drag_undo("move_curve_point", obj.name, bool(params.get("record_undo", True)))

        if spline.type == "BEZIER":
            bp = spline.bezier_points[pt_idx]
            delta = local_co - bp.co
            bp.co = local_co
            bp.handle_left += delta
            bp.handle_right += delta
        else:
            spline.points[pt_idx].co = (local_co.x, local_co.y, local_co.z, 1.0)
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
        inv_mw = gp_obj.matrix_world.inverted()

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

        for obj in scene.objects:
            if obj.type != "GREASEPENCIL" or obj.hide_viewport:
                continue
            mw = obj.matrix_world
            default_col = list(obj.get("sb_gp_color", [1.0, 0.85, 0.25, 1.0]))
            strokes_payload: list[dict[str, Any]] = []
            for layer in obj.data.layers:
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
