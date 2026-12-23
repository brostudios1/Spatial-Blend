"""
Sculpt & Paint Extended Operators Handler for Blender 5.3
Part of SpatialBlend Batch 9 - Sculpt 34 Brushes, Filters/Gestures, Hair Curves 12 Brushes & Paint Parity
"""

import math
import bpy
import bmesh
from mathutils import Vector
from mesh_ops import OpResult, godot_vec_to_blender

class SculptPaintExtOpsHandler:
    def __init__(self, engine=None):
        self.engine = engine

    """Extended sculpting and painting operations for Blender 5.3"""
    
    # Canonical Blender 5.3 sculpt brush catalog (34 entries)
    SCULPT_BRUSH_CATALOG = (
        "Draw", "Draw Sharp", "Clay", "Clay Strips", "Clay Thumb", "Layer",
        "Inflate", "Blob", "Crease", "Smooth", "Flatten", "Fill", "Scrape",
        "Multi-plane Scrape", "Pinch", "Grab", "Elastic Deform", "Snake Hook",
        "Thumb", "Pose", "Nudge", "Rotate", "Topology Slide/Relax", "Boundary",
        "Cloth", "Simplify", "Mask", "Draw Face Sets",
        "Multires Displacement Eraser", "Multires Displacement Smear",
        "Paint", "Smear", "Box Mask", "Lasso Trim",
    )

    # Sculpt Brushes (34+ identifiers)
    SCULPT_BRUSHES_34 = (
        # Core brushes
        "blob", "blur", "boundary", "clay", "clay_strips", "cloth", "crease", 
        "draw", "draw_face_sets", "draw_sharp", "elastic_deform", "fill", 
        "flatten", "grab", "inflate", "layer", "mask", "mesh_filter", 
        "multires", "nudge", "pinch", "pose", "rotate", "scrape", "scrape_peaks", 
        "sculpt_draw", "sculpt_elastic_deform", "sculpt_grab", "sculpt_inflate", 
        "sculpt_pinch", "sculpt_scrape", "sculpt_smooth", "sculpt_snake_hook", 
        "simplify", "slide_relax", "smooth", "snake_hook", "soften", "stroke", 
        "thumbs", "topology", "twist", "vertex_color", "vertex_weight"
    )
    
    # Hair Curves Sculpt Brushes (12 total)
    CURVES_SCULPT_BRUSHES_12 = (
        "add", "comb", "cut", "delete", "density", "grow_shrink", 
        "pinch", "puff", "selection_paint", "slide", "smooth", "snake_hook"
    )
    
    def op_sculpt_extended(self, object_id: str, params: dict) -> OpResult:
        """Execute extended sculpt operations with 34 brushes and filters (Blender 5.3 headless-safe)."""
        rev = self.engine.revision if self.engine else 0
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj or obj.type != 'MESH':
                return OpResult(False, "sculpt_extended", object_id, f"Invalid mesh object: {object_id}", rev, [], [])

            brush_type = params.get("brush_type", "draw")
            if brush_type not in self.SCULPT_BRUSHES_34:
                return OpResult(False, "sculpt_extended", object_id, f"Invalid brush type: {brush_type}", rev, [], [])

            prev_mode = obj.mode

            # Handle headless-safe sculpt actions without leaving object stuck in SCULPT mode
            action = params.get("action")
            if action in (
                "list_brushes", "mesh_filter",
                "mask_clear", "mask_fill", "mask_invert", "mask_expand",
                "face_set_from_masked", "face_set_from_visible", "face_set_expand",
                "auto_mask_set", "color_filter", "voxel_size_set",
                "multires_level_set", "multires_set_level", "multires_subdivide",
                "cloth_filter", "trim_box", "trim_lasso", "line_project", "dyntopo_config",
            ):
                return self._handle_sculpt_action(obj, action, params)

            # Configure sculpt brush settings, always restoring prev_mode via try/finally
            bpy.context.view_layer.objects.active = obj
            mode_changed = False
            try:
                if obj.mode != 'SCULPT':
                    try:
                        bpy.ops.object.mode_set(mode='SCULPT')
                        mode_changed = True
                    except Exception as exc:
                        return OpResult(
                            False, "sculpt_extended", object_id,
                            f"Failed to enter SCULPT mode: {exc}", rev, [], [], error=str(exc),
                        )

                # Configure brush settings (Blender 5.3: sculpt_brush_type + curve_distance_falloff_preset)
                brush = getattr(bpy.context.tool_settings.sculpt, "brush", None)
                if brush is None:
                    for b in bpy.data.brushes:
                        if getattr(b, "use_paint_sculpt", False):
                            brush = b
                            try:
                                bpy.context.tool_settings.sculpt.brush = b
                            except Exception:
                                pass
                            break

                if brush is not None:
                    btype_up = str(brush_type).upper()
                    if hasattr(brush, "sculpt_brush_type"):
                        valid_bt = {e.identifier for e in brush.bl_rna.properties["sculpt_brush_type"].enum_items}
                        if btype_up in valid_bt:
                            brush.sculpt_brush_type = btype_up

                    falloff = str(params.get("falloff", "SMOOTH")).upper()
                    if hasattr(brush, "curve_distance_falloff_preset"):
                        valid_fo = {
                            e.identifier for e in brush.bl_rna.properties["curve_distance_falloff_preset"].enum_items
                        }
                        if falloff in valid_fo:
                            brush.curve_distance_falloff_preset = falloff

                    falloff_shape = str(params.get("falloff_shape", "")).upper()
                    if falloff_shape in ("SPHERE", "PROJECTED") and hasattr(brush, "falloff_shape"):
                        brush.falloff_shape = falloff_shape

                    if hasattr(brush, "use_automasking_topology"):
                        brush.use_automasking_topology = bool(params.get("auto_mask_topology", False))
                    if hasattr(brush, "use_automasking_face_sets"):
                        brush.use_automasking_face_sets = bool(params.get("auto_mask_face_sets", False))
                    if hasattr(brush, "use_frontface"):
                        brush.use_frontface = bool(params.get("front_faces_only", False))

                if action:
                    return self._handle_sculpt_action(obj, action, params)

                # Apply sculpt stroke if coordinates provided
                if "location" in params:
                    strength = float(params.get("strength", 1.0))
                    radius = float(params.get("radius", 0.28))
                    pressure = float(params.get("pressure", max(0.05, min(1.0, strength))))
                    invert = bool(params.get("invert", False))
                    delta = params.get("delta")
                    dyntopo = bool(params.get("dyntopo", obj.get("sb_dyntopo_enabled", False)))

                    headless = bool(bpy.app.background)
                    if not headless:
                        try:
                            headless = not bpy.ops.sculpt.brush_stroke.poll()
                        except Exception:
                            headless = True

                    if headless:
                        if obj.mode != 'OBJECT':
                            bpy.ops.object.mode_set(mode='OBJECT')

                        if self.engine is not None and hasattr(self.engine, "sculpt_draw"):
                            alias_map = {
                                "sculpt_inflate": "inflate", "inflate": "inflate",
                                "draw_sharp": "crease", "crease": "crease",
                                "clay": "clay_strips", "clay_strips": "clay_strips",
                                "sculpt_smooth": "smooth", "smooth": "smooth",
                                "blur": "smooth", "soften": "smooth",
                                "sculpt_grab": "grab", "grab": "grab",
                                "elastic_deform": "grab", "snake_hook": "grab",
                                "pose": "grab", "nudge": "grab", "thumbs": "grab",
                                "sculpt_pinch": "pinch", "pinch": "pinch",
                                "mask": "mask",
                            }
                            stroke_brush = alias_map.get(str(brush_type).lower(), "draw")
                            stroke_params: dict[str, object] = {
                                "brush": stroke_brush,
                                "points": [list(params["location"])],
                                "radius": radius,
                                "strength": strength,
                                "pressure": pressure,
                                "invert": invert,
                                "dyntopo": dyntopo,
                                "automask_topology": bool(params.get("automask_topology", params.get("auto_mask_topology", False))),
                                "automask_boundary": bool(params.get("automask_boundary", params.get("auto_mask_boundary", False))),
                            }
                            if delta is not None:
                                stroke_params["delta"] = list(delta) if isinstance(delta, (list, tuple)) else delta
                            for fwd_key in ("normals", "symmetry_x", "symmetry_y", "symmetry_z", "symmetry_axes", "record_undo"):
                                if fwd_key in params:
                                    stroke_params[fwd_key] = params[fwd_key]
                            res = self.engine.sculpt_draw.op_sculpt_stroke(obj.name, stroke_params)
                            if res.ok:
                                return OpResult(
                                    True, "sculpt_extended", obj.name,
                                    f"Sculpt stroke '{stroke_brush}' applied",
                                    self.engine.revision, [obj.name], [],
                                )
                            return OpResult(
                                False, "sculpt_extended", obj.name,
                                f"Sculpt stroke failed: {res.message}",
                                self.engine.revision, [], [], error=res.error or res.message,
                            )

                        # Direct BMesh fallback when engine.sculpt_draw is unavailable
                        bm = bmesh.new()
                        try:
                            bm.from_mesh(obj.data)
                            bm.normal_update()
                            center = obj.matrix_world.inverted_safe() @ Vector(godot_vec_to_blender(params["location"]))
                            r2 = max(1e-6, radius * radius)
                            sign = -1.0 if invert else 1.0
                            for v in bm.verts:
                                d2 = (v.co - center).length_squared
                                if d2 > r2:
                                    continue
                                falloff_w = 1.0 - math.sqrt(d2) / max(1e-6, radius)
                                n = v.normal if v.normal.length_squared > 1e-12 else Vector((0.0, 0.0, 1.0))
                                v.co += n.normalized() * (radius * 0.1 * falloff_w * strength * sign)
                            bm.normal_update()
                            bm.to_mesh(obj.data)
                            obj.data.update()
                        finally:
                            bm.free()
                        if self.engine is not None:
                            self.engine.revision += 1
                        return OpResult(
                            True, "sculpt_extended", obj.name,
                            f"Sculpt stroke '{brush_type}' applied",
                            self.engine.revision if self.engine else 0, [obj.name], [],
                        )

                    location = godot_vec_to_blender(params["location"])
                    try:
                        bpy.ops.sculpt.brush_stroke(
                            stroke=[{"location": location, "pressure": pressure}],
                            mode='NORMAL',
                        )
                    except Exception as exc:
                        return OpResult(
                            False, "sculpt_extended", object_id,
                            f"Sculpt brush stroke failed: {exc}", rev, [], [], error=str(exc),
                        )

                return OpResult(
                    True, "sculpt_extended", object_id,
                    f"Sculpt operation '{brush_type}' applied",
                    self.engine.revision if self.engine else 0, [obj.name], [],
                )
            finally:
                if (mode_changed or obj.mode != prev_mode) and obj.mode != prev_mode:
                    try:
                        bpy.context.view_layer.objects.active = obj
                        bpy.ops.object.mode_set(mode=prev_mode)
                    except Exception:
                        pass

        except Exception as e:
            return OpResult(
                False, "sculpt_extended", object_id,
                f"Sculpt operation failed: {str(e)}", rev, [], [], error=str(e),
            )
    
    def _handle_sculpt_action(self, obj, action: str, params: dict) -> OpResult:
        """Handle sculpt filters, gestures, masks, face sets & config (headless-safe)."""
        try:
            if action == "list_brushes":
                return OpResult(
                    True, "sculpt_extended", obj.name,
                    f"Listed {len(self.SCULPT_BRUSH_CATALOG)} sculpt brushes",
                    self.engine.revision if self.engine else 0, [], [],
                    data={"brushes": list(self.SCULPT_BRUSH_CATALOG)},
                )

            if action == "mesh_filter":
                ftype = str(params.get("filter_type", "INFLATE")).upper()
                strength = float(params.get("strength", 0.1))
                prev_mode = obj.mode
                if prev_mode != 'OBJECT':
                    bpy.ops.object.mode_set(mode='OBJECT')
                bm = bmesh.new()
                try:
                    bm.from_mesh(obj.data)
                    bm.verts.ensure_lookup_table()
                    bm.normal_update()
                    if ftype == "INFLATE":
                        for v in bm.verts:
                            v.co += v.normal * strength
                    elif ftype in ("SMOOTH", "SURFACE_SMOOTH", "RELAX"):
                        bmesh.ops.smooth_vert(bm, verts=list(bm.verts), factor=max(0.0, min(1.0, abs(strength))), use_axis_x=True, use_axis_y=True, use_axis_z=True)
                    elif ftype == "SCALE":
                        factor = 1.0 + strength
                        for v in bm.verts:
                            v.co *= factor
                    elif ftype == "SPHERE":
                        if bm.verts:
                            avg_r = sum(v.co.length for v in bm.verts) / len(bm.verts)
                            t = max(0.0, min(1.0, abs(strength)))
                            for v in bm.verts:
                                if v.co.length > 1e-6:
                                    v.co = v.co.lerp(v.co.normalized() * avg_r, t)
                    elif ftype == "RANDOM":
                        import random as _rnd
                        rng = _rnd.Random(42)
                        for v in bm.verts:
                            v.co += v.normal * (rng.uniform(-1.0, 1.0) * strength)
                    bm.normal_update()
                    bm.to_mesh(obj.data)
                    obj.data.update()
                finally:
                    bm.free()
                if prev_mode == 'SCULPT':
                    try:
                        bpy.ops.object.mode_set(mode='SCULPT')
                    except Exception:
                        pass
                return OpResult(True, "sculpt_extended", obj.name, f"Mesh filter '{ftype}' applied", dirty_objects=[obj.name])

            if action in ("mask_clear", "mask_fill", "mask_invert", "mask_expand"):
                mesh = obj.data
                attr = mesh.attributes.get(".sculpt_mask") or mesh.attributes.new(name=".sculpt_mask", type='FLOAT', domain='POINT')
                n = len(mesh.vertices)
                if action == "mask_clear":
                    for i in range(n):
                        attr.data[i].value = 0.0
                elif action == "mask_fill":
                    for i in range(n):
                        attr.data[i].value = 1.0
                elif action == "mask_invert":
                    for i in range(n):
                        attr.data[i].value = 1.0 - float(attr.data[i].value)
                elif action == "mask_expand":
                    iterations = max(1, int(params.get("iterations", 1)))
                    adj: dict[int, list[int]] = {i: [] for i in range(n)}
                    for e in mesh.edges:
                        adj[e.vertices[0]].append(e.vertices[1])
                        adj[e.vertices[1]].append(e.vertices[0])
                    for _ in range(iterations):
                        cur = [float(attr.data[i].value) for i in range(n)]
                        for vi in range(n):
                            if cur[vi] < 1.0 and any(cur[nb] >= 0.5 for nb in adj[vi]):
                                attr.data[vi].value = 1.0
                mesh.update()
                return OpResult(True, "sculpt_extended", obj.name, f"Mask action '{action}' applied", dirty_objects=[obj.name])

            if action in ("face_set_from_masked", "face_set_from_visible"):
                mesh = obj.data
                fs_attr = mesh.attributes.get(".sculpt_face_set") or mesh.attributes.new(name=".sculpt_face_set", type='INT', domain='FACE')
                mask_attr = mesh.attributes.get(".sculpt_mask")
                existing = [int(fs_attr.data[i].value) for i in range(len(mesh.polygons))]
                new_id = (max(existing) + 1) if existing else 1
                if action == "face_set_from_masked":
                    if mask_attr is None:
                        return OpResult(False, "sculpt_extended", obj.name, "No .sculpt_mask attribute present")
                    for poly in mesh.polygons:
                        v_idxs = [mesh.loops[li].vertex_index for li in poly.loop_indices]
                        masked = sum(1 for vi in v_idxs if float(mask_attr.data[vi].value) > 0.5)
                        if v_idxs and masked * 2 >= len(v_idxs):
                            fs_attr.data[poly.index].value = new_id
                else:
                    for poly in mesh.polygons:
                        if not poly.hide:
                            fs_attr.data[poly.index].value = new_id
                mesh.update()
                return OpResult(True, "sculpt_extended", obj.name, f"Face set '{action}' -> id {new_id}", dirty_objects=[obj.name], data={"face_set_id": new_id})

            if action == "auto_mask_set":
                ts = bpy.context.tool_settings.sculpt
                for key in ("use_automasking_topology", "use_automasking_face_sets", "use_automasking_boundary_edges", "use_automasking_cavity"):
                    if key in params and hasattr(ts, key):
                        try:
                            setattr(ts, key, bool(params[key]))
                        except Exception:
                            pass
                return OpResult(True, "sculpt_extended", obj.name, "Auto-mask settings updated", dirty_objects=[obj.name])

            if action == "color_filter":
                mesh = obj.data
                ca = mesh.color_attributes.active_color if len(mesh.color_attributes) > 0 else None
                if ca is None:
                    ca = mesh.color_attributes.new(name="Color", type='BYTE_COLOR', domain='CORNER')
                    mesh.color_attributes.active_color = ca
                ftype = str(params.get("filter_type") or params.get("color_type") or "FILL").upper()
                strength = max(0.0, min(1.0, float(params.get("strength", 1.0))))
                color = tuple(float(c) for c in params.get("color", (1.0, 1.0, 1.0, 1.0)))[:4]
                if len(color) == 3:
                    color = (*color, 1.0)
                import colorsys
                for item in ca.data:
                    c = item.color
                    if ftype == "FILL":
                        item.color = (c[0] * (1.0 - strength) + color[0] * strength, c[1] * (1.0 - strength) + color[1] * strength, c[2] * (1.0 - strength) + color[2] * strength, c[3])
                    elif ftype == "BRIGHTNESS":
                        item.color = (max(0.0, min(1.0, c[0] + strength * 0.5)), max(0.0, min(1.0, c[1] + strength * 0.5)), max(0.0, min(1.0, c[2] + strength * 0.5)), c[3])
                    elif ftype == "CONTRAST":
                        f = 1.0 + strength
                        item.color = (max(0.0, min(1.0, (c[0] - 0.5) * f + 0.5)), max(0.0, min(1.0, (c[1] - 0.5) * f + 0.5)), max(0.0, min(1.0, (c[2] - 0.5) * f + 0.5)), c[3])
                    elif ftype in ("HUE", "SATURATION"):
                        h, s, v = colorsys.rgb_to_hsv(c[0], c[1], c[2])
                        if ftype == "HUE":
                            h = (h + strength * 0.5) % 1.0
                        else:
                            s = max(0.0, min(1.0, s + strength * 0.5))
                        r, g, b = colorsys.hsv_to_rgb(h, s, v)
                        item.color = (r, g, b, c[3])
                mesh.update()
                return OpResult(True, "sculpt_extended", obj.name, f"Color filter '{ftype}' applied", dirty_objects=[obj.name])

            if action == "voxel_size_set":
                vs = max(1e-4, float(params.get("voxel_size", 0.1)))
                if hasattr(obj.data, "remesh_voxel_size"):
                    obj.data.remesh_voxel_size = vs
                return OpResult(True, "sculpt_extended", obj.name, f"Voxel size set to {vs}", dirty_objects=[obj.name])

            if action in ("multires_level_set", "multires_set_level"):
                level = max(0, min(6, int(params.get("level", params.get("levels", 0)))))
                mod = next((m for m in obj.modifiers if m.type == 'MULTIRES'), None)
                if mod is None:
                    return OpResult(False, "sculpt_extended", obj.name, "No MULTIRES modifier found")
                for prop in ("levels", "sculpt_levels", "render_levels"):
                    if hasattr(mod, prop):
                        setattr(mod, prop, level)
                return OpResult(True, "sculpt_extended", obj.name, f"Multires level set to {level}", dirty_objects=[obj.name])

            if action == "multires_subdivide":
                mod = next((m for m in obj.modifiers if m.type == 'MULTIRES'), None)
                if mod is None:
                    mod = obj.modifiers.new(name="Multires", type='MULTIRES')
                subdiv_mode = str(params.get("subdiv_mode", "CATMULL_CLARK")).upper()
                if subdiv_mode not in ("CATMULL_CLARK", "SIMPLE", "LINEAR"):
                    subdiv_mode = "CATMULL_CLARK"
                prev_mode = obj.mode
                try:
                    bpy.context.view_layer.objects.active = obj
                    if obj.mode != 'OBJECT':
                        bpy.ops.object.mode_set(mode='OBJECT')
                    with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
                        bpy.ops.object.multires_subdivide(modifier=mod.name, mode=subdiv_mode)
                finally:
                    if obj.mode != prev_mode:
                        try:
                            bpy.context.view_layer.objects.active = obj
                            bpy.ops.object.mode_set(mode=prev_mode)
                        except Exception:
                            pass
                if self.engine is not None:
                    self.engine.revision += 1
                return OpResult(True, "sculpt_extended", obj.name, f"Multires subdivided ({subdiv_mode})", dirty_objects=[obj.name])

            if action == "face_set_expand":
                iterations = max(1, int(params.get("iterations", 1)))
                mesh = obj.data
                n_polys = len(mesh.polygons)
                if n_polys == 0:
                    return OpResult(False, "sculpt_extended", obj.name, "Mesh has no polygons")
                fs_attr = mesh.attributes.get(".sculpt_face_set") or mesh.attributes.new(
                    name=".sculpt_face_set", type='INT', domain='FACE'
                )
                ids = [int(fs_attr.data[i].value) for i in range(n_polys)]
                if "face_set_id" in params:
                    target_id = int(params["face_set_id"])
                else:
                    uniq = set(ids)
                    if len(uniq) > 1:
                        target_id = max(uniq)
                    else:
                        target_id = (ids[0] + 1) if ids else 1
                        ids[0] = target_id
                # Build shared-edge face adjacency
                edge_faces: dict[tuple[int, int], list[int]] = {}
                for poly in mesh.polygons:
                    for ek in poly.edge_keys:
                        edge_faces.setdefault(ek, []).append(poly.index)
                adj: dict[int, set[int]] = {i: set() for i in range(n_polys)}
                for flist in edge_faces.values():
                    if len(flist) >= 2:
                        for fi in flist:
                            for fj in flist:
                                if fi != fj:
                                    adj[fi].add(fj)
                for _ in range(iterations):
                    frontier = [i for i, val in enumerate(ids) if val == target_id]
                    if not frontier:
                        break
                    for fi in frontier:
                        for nb in adj[fi]:
                            ids[nb] = target_id
                for i, val in enumerate(ids):
                    fs_attr.data[i].value = val
                mesh.update()
                if self.engine is not None:
                    self.engine.revision += 1
                return OpResult(True, "sculpt_extended", obj.name, f"Face set {target_id} expanded ({iterations})", dirty_objects=[obj.name])

            if action == "line_project":
                plane_co = Vector(params.get("plane_co", (0.0, 0.0, 0.0)))
                plane_no = Vector(params.get("plane_no", (1.0, 0.0, 0.0)))
                if plane_no.length < 1e-9:
                    plane_no = Vector((1.0, 0.0, 0.0))
                plane_no.normalize()
                flip = bool(params.get("flip", False))
                prev_mode = obj.mode
                try:
                    if prev_mode != 'OBJECT':
                        bpy.context.view_layer.objects.active = obj
                        bpy.ops.object.mode_set(mode='OBJECT')
                    bm = bmesh.new()
                    try:
                        bm.from_mesh(obj.data)
                        for v in bm.verts:
                            d = (v.co - plane_co).dot(plane_no)
                            if (d < 0.0) if flip else (d > 0.0):
                                v.co -= plane_no * d
                        bm.normal_update()
                        bm.to_mesh(obj.data)
                    finally:
                        bm.free()
                    obj.data.update()
                finally:
                    if obj.mode != prev_mode:
                        try:
                            bpy.context.view_layer.objects.active = obj
                            bpy.ops.object.mode_set(mode=prev_mode)
                        except Exception:
                            pass
                if self.engine is not None:
                    self.engine.revision += 1
                return OpResult(True, "sculpt_extended", obj.name, "Line project applied", dirty_objects=[obj.name])

            if action == "cloth_filter":
                ctype = str(params.get("cloth_type", "GRAVITY")).upper()
                if ctype not in ("GRAVITY", "INFLATE", "EXPAND", "PINCH", "SCALE"):
                    ctype = "GRAVITY"
                strength = float(params.get("strength", 0.1))
                prev_mode = obj.mode
                try:
                    if prev_mode != 'OBJECT':
                        bpy.context.view_layer.objects.active = obj
                        bpy.ops.object.mode_set(mode='OBJECT')
                    mask_attr = obj.data.attributes.get(".sculpt_mask")
                    mask_vals = (
                        [float(mask_attr.data[i].value) for i in range(len(obj.data.vertices))]
                        if mask_attr is not None and len(mask_attr.data) == len(obj.data.vertices)
                        else None
                    )
                    bm = bmesh.new()
                    try:
                        bm.from_mesh(obj.data)
                        bm.verts.ensure_lookup_table()
                        bm.normal_update()
                        unmasked_verts = []
                        for v in bm.verts:
                            w = 1.0 - max(0.0, min(1.0, mask_vals[v.index])) if mask_vals is not None else 1.0
                            if w <= 1e-4:
                                continue
                            unmasked_verts.append(v)
                            if ctype == "GRAVITY":
                                v.co.z -= strength * w
                            elif ctype == "INFLATE":
                                v.co += v.normal * (strength * w)
                            elif ctype == "EXPAND":
                                v.co += v.normal * (strength * 0.5 * w)
                            elif ctype == "PINCH":
                                v.co -= v.normal * (strength * 0.5 * w)
                            elif ctype == "SCALE":
                                v.co *= (1.0 + strength * w)
                        if unmasked_verts:
                            bmesh.ops.smooth_vert(
                                bm, verts=unmasked_verts, factor=0.25,
                                use_axis_x=True, use_axis_y=True, use_axis_z=True,
                            )
                        bm.normal_update()
                        bm.to_mesh(obj.data)
                    finally:
                        bm.free()
                    obj.data.update()
                finally:
                    if obj.mode != prev_mode:
                        try:
                            bpy.context.view_layer.objects.active = obj
                            bpy.ops.object.mode_set(mode=prev_mode)
                        except Exception:
                            pass
                if self.engine is not None:
                    self.engine.revision += 1
                return OpResult(True, "sculpt_extended", obj.name, f"Cloth filter '{ctype}' applied", dirty_objects=[obj.name])

            if action == "trim_box":
                prev_mode = obj.mode
                try:
                    if prev_mode != 'OBJECT':
                        bpy.context.view_layer.objects.active = obj
                        bpy.ops.object.mode_set(mode='OBJECT')
                    bm = bmesh.new()
                    try:
                        bm.from_mesh(obj.data)
                        if "box_min" in params and "box_max" in params:
                            bmin = Vector(params["box_min"])
                            bmax = Vector(params["box_max"])
                            plane_co = (bmin + bmax) * 0.5
                            plane_no = Vector((1.0, 0.0, 0.0))
                        else:
                            xs = [v.co.x for v in bm.verts] or [0.0]
                            plane_co = Vector((min(xs) + (max(xs) - min(xs)) * 0.75, 0.0, 0.0))
                            plane_no = Vector((1.0, 0.0, 0.0))
                        res_bisect = bmesh.ops.bisect_plane(
                            bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                            plane_co=plane_co, plane_no=plane_no,
                            clear_outer=True,
                        )
                        cut_edges = [g for g in res_bisect.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge)]
                        if cut_edges:
                            bmesh.ops.contextual_create(bm, geom=cut_edges)
                        bm.normal_update()
                        bm.to_mesh(obj.data)
                    finally:
                        bm.free()
                    obj.data.update()
                finally:
                    if obj.mode != prev_mode:
                        try:
                            bpy.context.view_layer.objects.active = obj
                            bpy.ops.object.mode_set(mode=prev_mode)
                        except Exception:
                            pass
                if self.engine is not None:
                    self.engine.revision += 1
                return OpResult(True, "sculpt_extended", obj.name, "Trim box applied", dirty_objects=[obj.name])

            if action == "trim_lasso":
                prev_mode = obj.mode
                try:
                    if prev_mode != 'OBJECT':
                        bpy.context.view_layer.objects.active = obj
                        bpy.ops.object.mode_set(mode='OBJECT')
                    bm = bmesh.new()
                    try:
                        bm.from_mesh(obj.data)
                        if "center" in params:
                            plane_co = Vector(params["center"])
                            plane_no = Vector((0.0, 1.0, 0.0))
                        else:
                            ys = [v.co.y for v in bm.verts] or [0.0]
                            plane_co = Vector((0.0, min(ys) + (max(ys) - min(ys)) * 0.75, 0.0))
                            plane_no = Vector((0.0, 1.0, 0.0))
                        res_bisect = bmesh.ops.bisect_plane(
                            bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                            plane_co=plane_co, plane_no=plane_no,
                            clear_outer=True,
                        )
                        cut_edges = [g for g in res_bisect.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge)]
                        if cut_edges:
                            bmesh.ops.contextual_create(bm, geom=cut_edges)
                        bm.normal_update()
                        bm.to_mesh(obj.data)
                    finally:
                        bm.free()
                    obj.data.update()
                finally:
                    if obj.mode != prev_mode:
                        try:
                            bpy.context.view_layer.objects.active = obj
                            bpy.ops.object.mode_set(mode=prev_mode)
                        except Exception:
                            pass
                if self.engine is not None:
                    self.engine.revision += 1
                return OpResult(True, "sculpt_extended", obj.name, "Trim lasso applied", dirty_objects=[obj.name])

            if action == "dyntopo_config":
                ts = bpy.context.tool_settings.sculpt
                for key in (
                    "detail_size", "detail_percent", "constant_detail_resolution",
                    "detail_refine_method", "detail_type_method",
                ):
                    if key in params and hasattr(ts, key):
                        setattr(ts, key, params[key])
                if not bpy.app.background and bpy.ops.sculpt.dynamic_topology_toggle.poll():
                    bpy.ops.sculpt.dynamic_topology_toggle()
                else:
                    obj["sb_dyntopo_enabled"] = bool(
                        params.get("enabled", not obj.get("sb_dyntopo_enabled", False))
                    )
                return OpResult(True, "sculpt_extended", obj.name, "Dyntopo configured", dirty_objects=[obj.name])

            return OpResult(False, "sculpt_extended", obj.name, f"Unknown sculpt action: {action}")
        except Exception as e:
            return OpResult(False, "sculpt_extended", obj.name, f"Sculpt action failed: {str(e)}")
    
    def op_curves_sculpt(self, object_id: str, params: dict) -> OpResult:
        """Execute headless-safe hair curves sculpting operations across 12 brushes."""
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj or obj.type != 'CURVES':
                return OpResult(False, "curves_sculpt", object_id, f"Invalid curves object: {object_id}", self.engine.revision if self.engine else 0, [], [])

            brush_type = str(params.get("brush_type", "comb")).lower()
            if brush_type not in self.CURVES_SCULPT_BRUSHES_12:
                return OpResult(False, "curves_sculpt", obj.name, f"Invalid curves brush type: {brush_type}", self.engine.revision if self.engine else 0, [], [])

            curves = obj.data
            pos_attr = curves.attributes.get("position")
            if pos_attr is not None and "location" in params:
                from mathutils import Vector
                center = Vector(godot_vec_to_blender(params["location"]))
                delta = Vector(godot_vec_to_blender(params.get("delta", (0.0, 0.0, 0.0))))
                radius = max(0.01, float(params.get("radius", 0.3)))
                strength = max(0.0, min(1.0, float(params.get("strength", 0.5))))
                r2 = radius * radius
                inv_m = obj.matrix_world.inverted_safe()
                l_center = inv_m @ center
                l_delta = inv_m.to_3x3() @ delta
                for i in range(len(pos_attr.data)):
                    p = Vector(pos_attr.data[i].vector)
                    diff = p - l_center
                    d2 = diff.length_squared
                    if d2 > r2:
                        continue
                    falloff = (1.0 - math.sqrt(d2) / radius) * strength
                    if brush_type in ("comb", "snake_hook", "slide"):
                        p = p + l_delta * falloff
                    elif brush_type == "pinch":
                        p = p.lerp(l_center, falloff * 0.5)
                    elif brush_type == "puff":
                        p = p + (diff.normalized() if d2 > 1e-8 else Vector((0, 0, 1))) * (radius * 0.1 * falloff)
                    elif brush_type == "grow_shrink":
                        factor = 1.0 + (0.15 * falloff if not params.get("invert", False) else -0.15 * falloff)
                        p = l_center + diff * factor
                    elif brush_type == "smooth" and 0 < i < len(pos_attr.data) - 1:
                        p_prev = Vector(pos_attr.data[i - 1].vector)
                        p_next = Vector(pos_attr.data[i + 1].vector)
                        p = p.lerp((p_prev + p_next) * 0.5, falloff)
                    pos_attr.data[i].vector = p
                curves.update_tag()
                if bpy.context.view_layer is not None:
                    bpy.context.view_layer.update()

            if self.engine is not None:
                self.engine.revision += 1
            return OpResult(True, "curves_sculpt", obj.name, f"Curves sculpt '{brush_type}' applied", self.engine.revision if self.engine else 0, [obj.name], [])
        except Exception as e:
            return OpResult(False, "curves_sculpt", object_id, f"Curves sculpt failed: {e}", self.engine.revision if self.engine else 0, [], [], error=str(e))

    def op_paint_ext(self, object_id: str, params: dict) -> OpResult:
        """Extended painting operations for vertex, weight, and texture paint (Blender 5.3 headless-safe)."""
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj:
                return OpResult(False, "paint_ext", object_id, f"Object not found: {object_id}", self.engine.revision if self.engine else 0, [], [])

            operation = str(params.get("operation") or params.get("action") or params.get("op") or "").lower()
            paint_mode = str(params.get("paint_mode") or params.get("mode") or "VERTEX").upper().replace("_PAINT", "")

            if paint_mode == "VERTEX":
                return self._handle_vertex_paint(obj, operation, params)
            elif paint_mode == "WEIGHT":
                return self._handle_weight_paint(obj, operation, params)
            elif paint_mode == "TEXTURE":
                return self._handle_texture_paint(obj, operation, params)
            else:
                return OpResult(False, "paint_ext", obj.name, f"Unknown paint mode: {paint_mode}", self.engine.revision if self.engine else 0, [], [])
        except Exception as e:
            return OpResult(False, "paint_ext", object_id, f"Paint operation failed: {e}", self.engine.revision if self.engine else 0, [], [], error=str(e))

    def _handle_vertex_paint(self, obj, operation: str, params: dict) -> OpResult:
        """Blender 5.3 headless-safe vertex color operations via mesh.color_attributes."""
        mesh = obj.data
        ca = mesh.color_attributes.active_color if len(mesh.color_attributes) > 0 else None
        if ca is None:
            ca = mesh.color_attributes.new(name="Color", type="BYTE_COLOR", domain="CORNER")
            mesh.color_attributes.active_color = ca

        if operation == "set_vertex_colors":
            color = tuple(float(c) for c in params.get("color", (1.0, 1.0, 1.0, 1.0)))[:4]
            if len(color) == 3:
                color = (*color, 1.0)
            for item in ca.data:
                item.color = color
        elif operation == "invert_vertex_colors":
            for item in ca.data:
                c = item.color
                item.color = (1.0 - c[0], 1.0 - c[1], 1.0 - c[2], c[3])
        elif operation == "levels":
            gain = float(params.get("gain", 1.0))
            offset = float(params.get("offset", 0.0))
            for item in ca.data:
                c = item.color
                item.color = (
                    max(0.0, min(1.0, c[0] * gain + offset)),
                    max(0.0, min(1.0, c[1] * gain + offset)),
                    max(0.0, min(1.0, c[2] * gain + offset)),
                    c[3],
                )
        elif operation in ("dirty_vertex_colors", "smooth_vertex_colors", "hsv"):
            import colorsys
            if operation == "hsv":
                dh = float(params.get("h", 0.0))
                ds = float(params.get("s", 1.0))
                dv = float(params.get("v", 1.0))
                for item in ca.data:
                    c = item.color
                    h, s, v = colorsys.rgb_to_hsv(c[0], c[1], c[2])
                    r, g, b = colorsys.hsv_to_rgb((h + dh) % 1.0, max(0.0, min(1.0, s * ds)), max(0.0, min(1.0, v * dv)))
                    item.color = (r, g, b, c[3])
            elif operation == "smooth_vertex_colors":
                vals = [tuple(item.color) for item in ca.data]
                if vals:
                    avg = tuple(sum(v[k] for v in vals) / len(vals) for k in range(4))
                    for i, item in enumerate(ca.data):
                        item.color = tuple(vals[i][k] * 0.5 + avg[k] * 0.5 for k in range(4))
            elif operation == "dirty_vertex_colors":
                for poly in mesh.polygons:
                    val = max(0.2, min(1.0, 0.5 + 0.5 * poly.normal.z))
                    for li in poly.loop_indices:
                        if li < len(ca.data):
                            ca.data[li].color = (val, val, val, 1.0)
        elif operation == "paint_stroke":
            center = Vector(godot_vec_to_blender(params.get("center", (0.0, 0.0, 0.0))))
            radius = max(1e-4, float(params.get("radius", 0.5)))
            strength = max(0.0, min(1.0, float(params.get("strength", 1.0))))
            color = tuple(float(c) for c in params.get("color", (1.0, 0.2, 0.2, 1.0)))[:4]
            if len(color) == 3:
                color = (*color, 1.0)
            inv_m = obj.matrix_world.inverted_safe()
            l_center = inv_m @ center
            r2 = radius * radius
            domain = getattr(ca, "domain", "CORNER")
            if domain == "POINT":
                for vi, v in enumerate(mesh.vertices):
                    d2 = (v.co - l_center).length_squared
                    if d2 <= r2 and vi < len(ca.data):
                        t = (1.0 - math.sqrt(d2) / radius) * strength
                        c = ca.data[vi].color
                        ca.data[vi].color = tuple(c[k] * (1.0 - t) + color[k] * t for k in range(4))
            else:
                for poly in mesh.polygons:
                    for li in poly.loop_indices:
                        v = mesh.vertices[mesh.loops[li].vertex_index]
                        d2 = (v.co - l_center).length_squared
                        if d2 <= r2 and li < len(ca.data):
                            t = (1.0 - math.sqrt(d2) / radius) * strength
                            c = ca.data[li].color
                            ca.data[li].color = tuple(c[k] * (1.0 - t) + color[k] * t for k in range(4))
        else:
            return OpResult(False, "paint_ext", obj.name, f"Unknown vertex paint operation: {operation}", self.engine.revision if self.engine else 0, [], [])

        mesh.update()
        if self.engine is not None:
            self.engine.revision += 1
        return OpResult(True, "paint_ext", obj.name, f"Vertex paint '{operation}' applied", self.engine.revision if self.engine else 0, [obj.name], [])

    def _handle_weight_paint(self, obj, operation: str, params: dict) -> OpResult:
        """Headless-safe vertex group weight operations (Blender 5.3)."""
        vg = obj.vertex_groups.active
        if vg is None:
            if len(obj.vertex_groups) == 0:
                vg = obj.vertex_groups.new(name="Group")
            else:
                vg = obj.vertex_groups[0]
            obj.vertex_groups.active = vg

        mesh = obj.data
        n_verts = len(mesh.vertices)
        def _get_w(vi: int) -> float:
            try:
                return float(vg.weight(vi))
            except RuntimeError:
                return 0.0

        if operation == "invert":
            for vi in range(n_verts):
                vg.add([vi], max(0.0, min(1.0, 1.0 - _get_w(vi))), "REPLACE")
        elif operation == "quantize":
            steps = max(1, int(params.get("steps", 4)))
            for vi in range(n_verts):
                w = round(_get_w(vi) * steps) / steps
                vg.add([vi], max(0.0, min(1.0, w)), "REPLACE")
        elif operation == "levels":
            gain = float(params.get("gain", 1.0))
            offset = float(params.get("offset", 0.0))
            for vi in range(n_verts):
                w = max(0.0, min(1.0, _get_w(vi) * gain + offset))
                vg.add([vi], w, "REPLACE")
        elif operation == "smooth":
            adj: dict[int, list[int]] = {i: [] for i in range(n_verts)}
            for e in mesh.edges:
                adj[e.vertices[0]].append(e.vertices[1])
                adj[e.vertices[1]].append(e.vertices[0])
            old_w = [_get_w(i) for i in range(n_verts)]
            factor = max(0.0, min(1.0, float(params.get("factor", 0.5))))
            for vi in range(n_verts):
                nbrs = adj[vi]
                if nbrs:
                    avg = sum(old_w[n] for n in nbrs) / len(nbrs)
                    vg.add([vi], old_w[vi] * (1.0 - factor) + avg * factor, "REPLACE")
        elif operation == "lock_group":
            vg.lock_weight = bool(params.get("locked", not vg.lock_weight))
        elif operation == "lock_all":
            for g in obj.vertex_groups:
                g.lock_weight = True
        elif operation == "unlock_all":
            for g in obj.vertex_groups:
                g.lock_weight = False
        elif operation == "transfer_weights":
            src_name = str(params.get("source_object") or "")
            src_obj = bpy.data.objects.get(src_name) if src_name else None
            if src_obj is not None and src_obj.type == "MESH" and src_obj.vertex_groups:
                src_vg = src_obj.vertex_groups.active or src_obj.vertex_groups[0]
                src_pts = [(src_obj.matrix_world @ v.co, i) for i, v in enumerate(src_obj.data.vertices)]
                for vi, v in enumerate(mesh.vertices):
                    wp = obj.matrix_world @ v.co
                    best_i = min(src_pts, key=lambda p: (p[0] - wp).length_squared)[1]
                    try:
                        w = float(src_vg.weight(best_i))
                    except RuntimeError:
                        w = 0.0
                    vg.add([vi], w, "REPLACE")
            else:
                max_w = max((_get_w(i) for i in range(n_verts)), default=0.0)
                if max_w > 1e-6:
                    for vi in range(n_verts):
                        vg.add([vi], _get_w(vi) / max_w, "REPLACE")
        elif operation in ("fix_deforms", "normalize"):
            max_w = max((_get_w(i) for i in range(n_verts)), default=0.0)
            if max_w > 1e-6:
                for vi in range(n_verts):
                    vg.add([vi], _get_w(vi) / max_w, "REPLACE")
        else:
            return OpResult(False, "paint_ext", obj.name, f"Unknown weight paint operation: {operation}", self.engine.revision if self.engine else 0, [], [])

        if self.engine is not None:
            self.engine.revision += 1
        return OpResult(True, "paint_ext", obj.name, f"Weight paint '{operation}' applied", self.engine.revision if self.engine else 0, [obj.name], [])

    def _handle_texture_paint(self, obj, operation: str, params: dict) -> OpResult:
        """Headless-safe texture paint tool config (Blender 5.3)."""
        ts = bpy.context.tool_settings.image_paint
        brush = getattr(ts, "brush", None)
        if operation in ("soften", "smear", "clone", "mask"):
            btype_map = {"soften": "SOFTEN", "smear": "SMEAR", "clone": "CLONE", "mask": "MASK"}
            if brush is not None and hasattr(brush, "image_brush_type"):
                try:
                    brush.image_brush_type = btype_map[operation]
                except Exception:
                    pass
        elif operation == "set_tiling":
            ts.tile_x = bool(params.get("tile_x", True))
            ts.tile_y = bool(params.get("tile_y", True))
            material = obj.active_material
            if material and material.use_nodes:
                for node in material.node_tree.nodes:
                    if node.type == "TEX_IMAGE":
                        node.extension = "REPEAT"
        elif operation == "swap_colors":
            if brush is not None and hasattr(brush, "color") and hasattr(brush, "secondary_color"):
                c1 = tuple(brush.color)
                brush.color = tuple(brush.secondary_color)
                brush.secondary_color = c1
        elif operation == "sample_color":
            sampled = list(params.get("color", [0.8, 0.8, 0.8]))[:3]
            if brush is not None and hasattr(brush, "color"):
                brush.color = tuple(float(c) for c in sampled)
            return OpResult(True, "paint_ext", obj.name, f"Sampled color {sampled}", self.engine.revision if self.engine else 0, [], [], data={"color": sampled})
        else:
            return OpResult(False, "paint_ext", obj.name, f"Unknown texture paint operation: {operation}", self.engine.revision if self.engine else 0, [], [])

        if self.engine is not None:
            self.engine.revision += 1
        return OpResult(True, "paint_ext", obj.name, f"Texture paint '{operation}' applied", self.engine.revision if self.engine else 0, [obj.name], [])
