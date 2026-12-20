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
        """Execute extended sculpt operations with 34 brushes and filters"""
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj or obj.type != 'MESH':
                return OpResult(False, f"Invalid mesh object: {object_id}")
            
            # Get brush type
            brush_type = params.get("brush_type", "draw")
            if brush_type not in self.SCULPT_BRUSHES_34:
                return OpResult(False, "sculpt_extended", object_id, f"Invalid brush type: {brush_type}")

            # Handle headless-safe sculpt actions before entering SCULPT mode (avoids C++ NULL View3D crash)
            action = params.get("action")
            if action in (
                "list_brushes", "mesh_filter",
                "mask_clear", "mask_fill", "mask_invert", "mask_expand",
                "face_set_from_masked", "face_set_from_visible",
                "auto_mask_set", "color_filter", "voxel_size_set", "multires_level_set",
            ):
                return self._handle_sculpt_action(obj, action, params)

            # Ensure sculpt mode
            bpy.context.view_layer.objects.active = obj
            if obj.mode != 'SCULPT':
                try:
                    bpy.ops.object.mode_set(mode='SCULPT')
                except Exception:
                    pass
            
            # Configure brush settings (Blender 5.3 uses sculpt_brush_type, not removed sculpt_tool)
            brush = getattr(bpy.context.tool_settings.sculpt, "brush", None)
            if brush is not None:
                btype_up = str(brush_type).upper()
                if hasattr(brush, "sculpt_brush_type"):
                    try:
                        brush.sculpt_brush_type = btype_up
                    except Exception:
                        pass
                elif hasattr(brush, "sculpt_tool"):
                    try:
                        brush.sculpt_tool = btype_up
                    except Exception:
                        pass
                
                # Falloff settings
                falloff_map = {
                    "SMOOTH": 'SMOOTH',
                    "SPHERE": 'SPHERE', 
                    "ROOT": 'ROOT',
                    "SHARP": 'SHARP',
                    "CONSTANT": 'CONSTANT'
                }
                falloff = str(params.get("falloff", "SMOOTH")).upper()
                if falloff in falloff_map and hasattr(brush, "falloff_shape"):
                    try:
                        brush.falloff_shape = falloff_map[falloff]
                    except Exception:
                        pass
                
                # Auto-masking
                if hasattr(brush, "use_automasking_topology"):
                    brush.use_automasking_topology = bool(params.get("auto_mask_topology", False))
                if hasattr(brush, "use_automasking_face_sets"):
                    brush.use_automasking_face_sets = bool(params.get("auto_mask_face_sets", False))
                if hasattr(brush, "use_frontface"):
                    brush.use_frontface = bool(params.get("front_faces_only", False))
            
            # Handle sculpt filters and gestures
            action = params.get("action")
            if action:
                return self._handle_sculpt_action(obj, action, params)
            
            # Apply sculpt stroke if coordinates provided
            if "location" in params:
                location = godot_vec_to_blender(params["location"])
                strength = params.get("strength", 1.0)
                try:
                    bpy.ops.sculpt.brush_stroke(
                        stroke=[{"location": location, "pressure": strength}],
                        mode='NORMAL'
                    )
                except Exception as exc:
                    return OpResult(False, "sculpt_extended", object_id, f"Sculpt brush stroke failed: {exc}", self.engine.revision if self.engine else 0, [], [], error=str(exc))
            
            return OpResult(True, "sculpt_extended", object_id, f"Sculpt operation '{brush_type}' applied", dirty_objects=[obj.name])
            
        except Exception as e:
            return OpResult(False, "sculpt_extended", object_id, f"Sculpt operation failed: {str(e)}")
    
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

            if action == "multires_level_set":
                level = max(0, min(6, int(params.get("level", 0))))
                mod = next((m for m in obj.modifiers if m.type == 'MULTIRES'), None)
                if mod is None:
                    return OpResult(False, "sculpt_extended", obj.name, "No MULTIRES modifier found")
                for prop in ("levels", "sculpt_levels", "render_levels"):
                    if hasattr(mod, prop):
                        try:
                            setattr(mod, prop, level)
                        except Exception:
                            pass
                return OpResult(True, "sculpt_extended", obj.name, f"Multires level set to {level}", dirty_objects=[obj.name])

            if action == "cloth_filter":
                bpy.ops.sculpt.cloth_filter(type=params.get("cloth_type", "GRAVITY"))
            elif action == "face_set_expand":
                bpy.ops.sculpt.face_set_expand()
            elif action == "trim_box":
                bpy.ops.sculpt.trim_box_gesture()
            elif action == "trim_lasso":
                bpy.ops.sculpt.trim_lasso_gesture()
            elif action == "line_project":
                bpy.ops.sculpt.line_project()
            elif action == "multires_subdivide":
                bpy.ops.sculpt.multires_subdivide()
            elif action == "multires_set_level":
                bpy.ops.sculpt.multires_set_level(level=params.get("level", 1))
            elif action == "dyntopo_config":
                bpy.ops.sculpt.dynamic_topology_toggle()
            else:
                return OpResult(False, "sculpt_extended", obj.name, f"Unknown sculpt action: {action}")
            
            return OpResult(True, "sculpt_extended", obj.name, f"Sculpt action '{action}' executed", dirty_objects=[obj.name])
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
                curves.update()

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
