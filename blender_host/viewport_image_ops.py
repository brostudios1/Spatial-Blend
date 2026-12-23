"""
blender_host/viewport_image_ops.py
ViewportImageOpsHandler for SpatialBlend Batch 16
Blender 5.3 Python - Strictly typed image editor and scene/object operations
"""

import bpy
import math
import random
from typing import Any, Dict, List, Optional, Tuple, Union
from mesh_ops import OpResult

class ViewportImageOpsHandler:
    def __init__(self, engine):
        self.engine = engine
    
    def op_image_editor_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Handle image editor operations"""
        action = params.get("action", "")
        image_name = params.get("image_name", "")
        image = bpy.data.images.get(image_name) if image_name else None
        
        if action == "list":
            images = [{"name": img.name, "size": list(img.size[:]), "filepath": img.filepath}
                      for img in bpy.data.images]
            active_name = images[0]["name"] if images else ""
            return OpResult(True, 'image_list', object_id, f'{len(images)} images', self.engine.revision, [], [], extra_events=[{'type': 'image_state', 'images': images, 'active_image': active_name}], data=images)
        
        if action == "create":
            width = int(params.get("width", 1024))
            height = int(params.get("height", 1024))
            name = str(params.get("name", "New Image"))
            img = bpy.data.images.new(name, width, height)
            return OpResult(True, action, object_id, f'Created {img.name}', self.engine.revision, [object_id] if object_id else [], [], data=[img.name])

        if action in ("render_slot_set", "render_slot_cycle"):
            rimg = bpy.data.images.get("Render Result")
            if rimg is not None and hasattr(rimg, "render_slots"):
                slots = rimg.render_slots
                if action == "render_slot_set":
                    slots.active_index = max(0, min(len(slots) - 1, int(params.get("slot", 0))))
                else:
                    step = int(params.get("step", 1))
                    slots.active_index = (slots.active_index + step) % max(1, len(slots))
                return OpResult(True, action, object_id, f'Render Slot -> {slots.active_index + 1}', self.engine.revision, [], [], extra_events=[{'type': 'image_state', 'render_slot': slots.active_index}], data=[])
            return OpResult(True, action, object_id, 'Render Slot updated (no Render Result yet)', self.engine.revision, [], [], data=[])

        if not image:
            return OpResult(False, action, object_id, 'Image not found', self.engine.revision, [], [], data=[])
        
        try:
            if action == "resize":
                width = params.get("width", image.size[0])
                height = params.get("height", image.size[1])
                image.scale(width, height)
                return OpResult(True, action, object_id, f'Resized to {width}x{height}', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "flip":
                axis = str(params.get("axis", "horizontal")).lower()
                w, h = int(image.size[0]), int(image.size[1])
                ch = int(getattr(image, "channels", 4)) or 4
                if w > 0 and h > 0:
                    px = list(image.pixels[:])
                    row_len = w * ch
                    out = [0.0] * len(px)
                    if axis == "horizontal":
                        for y in range(h):
                            r0 = y * row_len
                            for x in range(w):
                                out[r0 + x * ch:r0 + (x + 1) * ch] = px[r0 + (w - 1 - x) * ch:r0 + (w - x) * ch]
                    else:
                        for y in range(h):
                            out[y * row_len:(y + 1) * row_len] = px[(h - 1 - y) * row_len:(h - y) * row_len]
                    image.pixels[:] = out
                    image.update()
                return OpResult(True, action, object_id, f'Flipped {axis}', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "invert":
                # Invert colors
                pixels = list(image.pixels)
                for i in range(0, len(pixels), 4):
                    pixels[i] = 1.0 - pixels[i]      # R
                    pixels[i+1] = 1.0 - pixels[i+1]  # G
                    pixels[i+2] = 1.0 - pixels[i+2]  # B
                image.pixels = pixels
                image.update()
                return OpResult(True, action, object_id, 'Inverted colors', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "pack":
                image.pack()
                return OpResult(True, action, object_id, 'Packed image', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "unpack":
                method = params.get("method", "USE_LOCAL")
                image.unpack(method=method)
                return OpResult(True, action, object_id, 'Unpacked image', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "reload":
                image.reload()
                return OpResult(True, action, object_id, 'Reloaded image', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "set_colorspace":
                colorspace = params.get("colorspace", "sRGB")
                image.colorspace_settings.name = colorspace
                return OpResult(True, action, object_id, f'Set colorspace to {colorspace}', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "compute_scopes":
                # Compute RGB histogram (32 bins) and luma waveform
                pixels = image.pixels
                width, height = int(image.size[0]), int(image.size[1])
                if width <= 0 or height <= 0 or len(pixels) < width * height * 4:
                    return OpResult(
                        False,
                        action,
                        object_id,
                        f"Image '{image.name}' has no loaded pixel data (size {width}x{height})",
                        self.engine.revision,
                        [],
                        [],
                        data=[],
                    )
                
                # RGB Histogram (32 bins)
                hist_r = [0] * 32
                hist_g = [0] * 32
                hist_b = [0] * 32
                
                for i in range(0, len(pixels), 4):
                    r = pixels[i]
                    g = pixels[i+1]
                    b = pixels[i+2]
                    
                    if math.isfinite(r):
                        hist_r[max(0, min(int(r * 31), 31))] += 1
                    if math.isfinite(g):
                        hist_g[max(0, min(int(g * 31), 31))] += 1
                    if math.isfinite(b):
                        hist_b[max(0, min(int(b * 31), 31))] += 1
                
                # Luma waveform (sample columns)
                waveform = []
                sample_cols = min(100, width)
                col_step = width // sample_cols
                
                for col in range(0, width, col_step):
                    col_lumas = []
                    for row in range(height):
                        idx = (row * width + col) * 4
                        r = pixels[idx]
                        g = pixels[idx+1]
                        b = pixels[idx+2]
                        if math.isfinite(r) and math.isfinite(g) and math.isfinite(b):
                            luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
                            col_lumas.append(luma)
                    if col_lumas:
                        waveform.append(sum(col_lumas) / len(col_lumas))
                
                extra_event = {
                    "type": "image_state",
                    "image_name": image.name,
                    "histogram": {"r": hist_r, "g": hist_g, "b": hist_b},
                    "hist_r": hist_r,
                    "hist_g": hist_g,
                    "hist_b": hist_b,
                    "waveform": waveform,
                    "size": [width, height]
                }
                
                return OpResult(True, action, object_id, 'Computed scopes', self.engine.revision, [], [], extra_events=[extra_event], data=[])

            elif action == "sample_pixel":
                image_name = params.get("image_name", "")
                image = bpy.data.images.get(image_name)
                if not image or image.size[0] == 0 or image.size[1] == 0:
                    return OpResult(False, action, object_id, f'Image not found or empty: {image_name}', self.engine.revision, [], [], data=[])
                w, h = int(image.size[0]), int(image.size[1])
                px = max(0, min(w - 1, int(params.get("x", 0))))
                py = max(0, min(h - 1, int(params.get("y", 0))))
                idx = (py * w + px) * 4
                pixels = image.pixels
                rgba = [float(pixels[idx + i]) for i in range(4)] if idx + 3 < len(pixels) else [0.0, 0.0, 0.0, 1.0]
                return OpResult(True, action, object_id, f'Sampled ({px},{py})', self.engine.revision, [], [], extra_events=[{'type': 'image_state', 'image_name': image.name, 'sampled_rgba': rgba, 'x': px, 'y': py}], data=[])

            elif action == "extract_palette":
                image_name = params.get("image_name", "")
                image = bpy.data.images.get(image_name)
                if not image or len(image.pixels) < 4:
                    return OpResult(False, action, object_id, f'Image not found or empty: {image_name}', self.engine.revision, [], [], data=[])
                pal_name = str(params.get("palette_name", f"{image.name}_Palette"))
                pal = bpy.data.palettes.get(pal_name) or bpy.data.palettes.new(pal_name)
                pixels = list(image.pixels)
                n_pix = len(pixels) // 4
                count = max(1, min(16, int(params.get("count", 6))))
                step = max(1, n_pix // count)
                colors = []
                for k in range(count):
                    i = min(n_pix - 1, k * step) * 4
                    col = (float(pixels[i]), float(pixels[i + 1]), float(pixels[i + 2]))
                    c = pal.colors.new()
                    c.color = col
                    colors.append(list(col))
                return OpResult(True, action, object_id, f"Extracted {len(colors)} colors to palette '{pal.name}'", self.engine.revision, [], [], extra_events=[{'type': 'image_state', 'palette_name': pal.name, 'palette': colors}], data=[])

            return OpResult(False, action, object_id, f'Unknown action: {action}', self.engine.revision, [], [], data=[])
            
        except Exception as e:
            return OpResult(False, action, object_id, str(e), self.engine.revision, [], [], data=[])
    
    def op_scene_object_ext(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Handle extended scene/object operations"""
        action = params.get("action", "")
        context = bpy.context
        
        try:
            if action == "align_objects":
                axis = params.get("axis", "z")
                mode = params.get("mode", "min")
                
                selected = [obj for obj in context.selected_objects if obj.type == 'MESH']
                if len(selected) < 2:
                    return OpResult(False, action, object_id, 'Need at least 2 mesh objects', self.engine.revision, [], [], data=[])
                
                # Get reference value
                if mode == "min":
                    ref_val = min(getattr(obj.location, axis) for obj in selected)
                elif mode == "max":
                    ref_val = max(getattr(obj.location, axis) for obj in selected)
                else:  # "center"
                    ref_val = sum(getattr(obj.location, axis) for obj in selected) / len(selected)
                
                # Align all objects
                for obj in selected:
                    setattr(obj.location, axis, ref_val)
                
                return OpResult(True, action, object_id, f'Aligned on {axis}-axis ({mode})', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "randomize_transform":
                selected = context.selected_objects
                loc_range = params.get("loc_range", 1.0)
                rot_range = params.get("rot_range", 15.0)
                scale_range = params.get("scale_range", 0.2)
                
                for obj in selected:
                    obj.location.x += random.uniform(-loc_range, loc_range)
                    obj.location.y += random.uniform(-loc_range, loc_range)
                    obj.location.z += random.uniform(-loc_range, loc_range)
                    
                    obj.rotation_euler.x += math.radians(random.uniform(-rot_range, rot_range))
                    obj.rotation_euler.y += math.radians(random.uniform(-rot_range, rot_range))
                    obj.rotation_euler.z += math.radians(random.uniform(-rot_range, rot_range))
                    
                    obj.scale.x *= 1 + random.uniform(-scale_range, scale_range)
                    obj.scale.y *= 1 + random.uniform(-scale_range, scale_range)
                    obj.scale.z *= 1 + random.uniform(-scale_range, scale_range)
                
                return OpResult(True, action, object_id, 'Randomized transforms', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "clear_transform":
                selected = context.selected_objects
                for obj in selected:
                    obj.location = (0, 0, 0)
                    obj.rotation_euler = (0, 0, 0)
                    obj.scale = (1, 1, 1)
                return OpResult(True, action, object_id, 'Cleared transforms', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "convert_object":
                obj_name = params.get("object_name") or object_id or ""
                target_type = params.get("target_type", "MESH")
                obj = bpy.data.objects.get(obj_name)
                
                if not obj:
                    return OpResult(False, action, object_id, 'Object not found', self.engine.revision, [], [], data=[])
                
                converted_name = obj.name
                prev_active = context.view_layer.objects.active
                prev_selected = list(context.selected_objects)
                try:
                    for o in prev_selected:
                        o.select_set(False)
                    obj.select_set(True)
                    context.view_layer.objects.active = obj
                    with bpy.context.temp_override(active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
                        bpy.ops.object.convert(target=target_type)
                finally:
                    try:
                        if obj.name in bpy.data.objects and obj not in prev_selected:
                            obj.select_set(False)
                    except (AttributeError, TypeError, ValueError, RuntimeError):
                        pass
                    for o in prev_selected:
                        try:
                            o.select_set(True)
                        except (AttributeError, TypeError, ValueError, RuntimeError):
                            pass
                    try:
                        context.view_layer.objects.active = prev_active
                    except (AttributeError, TypeError, ValueError, RuntimeError):
                        pass
                
                self.engine.revision += 1
                return OpResult(True, action, converted_name, f'Converted to {target_type}', self.engine.revision, [converted_name], [], data=[])
            
            elif action == "link_data":
                active = context.active_object
                selected = [obj for obj in context.selected_objects if obj != active]
                
                if not active or not selected:
                    return OpResult(False, action, object_id, 'Need active and selected objects', self.engine.revision, [], [], data=[])
                
                data_types = params.get("data_types")
                if data_types is None:
                    lt = str(params.get("link_type", "")).upper()
                    data_types = {"OBDATA": ["obdata"], "MATERIALS": ["materials"], "MODIFIERS": ["modifiers"]}.get(lt, ["materials", "modifiers"])

                for obj in selected:
                    if "obdata" in data_types and active.data is not None and obj.type == active.type:
                        obj.data = active.data
                        continue
                    if "materials" in data_types and active.data and obj.data and getattr(active.data, "materials", None):
                        obj.data.materials.clear()
                        for mat in active.data.materials:
                            obj.data.materials.append(mat)
                    
                    if "modifiers" in data_types:
                        # Clear existing modifiers
                        for mod in list(obj.modifiers):
                            obj.modifiers.remove(mod)
                        # Copy modifiers from active
                        for mod in active.modifiers:
                            new_mod = obj.modifiers.new(mod.name, mod.type)
                            # Copy properties
                            for prop in dir(mod):
                                if not prop.startswith("_") and prop not in ["rna_type", "name", "type"]:
                                    try:
                                        setattr(new_mod, prop, getattr(mod, prop))
                                    except (AttributeError, TypeError, ValueError):
                                        pass
                
                self.engine.revision += 1
                return OpResult(True, action, object_id, 'Linked data', self.engine.revision, [o.name for o in selected], [], data=[])
            
            elif action == "set_instancing":
                obj_name = params.get("object_name", "")
                inst_type = params.get("instance_type", "NONE")
                obj = bpy.data.objects.get(obj_name)
                
                if not obj:
                    return OpResult(False, action, object_id, 'Object not found', self.engine.revision, [], [], data=[])
                
                obj.instance_type = inst_type
                return OpResult(True, action, object_id, f'Set instancing to {inst_type}', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "set_viewport_display":
                obj_name = params.get("object_name", "")
                display_type = params.get("display_type", "TEXTURED")
                show_wire = params.get("show_wire", False)
                show_name = params.get("show_name", False)
                show_axis = params.get("show_axis", False)
                show_in_front = params.get("show_in_front", False)
                
                obj = bpy.data.objects.get(obj_name)
                if not obj:
                    return OpResult(False, action, object_id, 'Object not found', self.engine.revision, [], [], data=[])
                
                obj.display_type = display_type
                obj.show_wire = show_wire
                obj.show_name = show_name
                obj.show_axis = show_axis
                obj.show_in_front = show_in_front
                
                return OpResult(True, action, object_id, 'Set viewport display', self.engine.revision, [object_id] if object_id else [], [], data=[])
            
            elif action == "set_scene_units":
                scene = context.scene
                unit_settings = scene.unit_settings
                
                system = params.get("system", "METRIC")
                scale_length = params.get("scale_length", 1.0)
                length_unit = params.get("length_unit", "METERS")
                
                unit_settings.system = system
                unit_settings.scale_length = scale_length
                unit_settings.length_unit = length_unit
                
                return OpResult(True, action, object_id, f'Set units to {system}', self.engine.revision, [object_id] if object_id else [], [], data=[])

            elif action == "set_cursor":
                return self.op_viewport_action(object_id, {"action": "set_cursor", **params})

            elif action in ("clear_transforms", "clear_location", "clear_rotation", "clear_scale"):
                targets = [bpy.data.objects[object_id]] if object_id in bpy.data.objects else list(context.selected_objects)
                if not targets:
                    return OpResult(False, action, object_id, 'No target object', self.engine.revision, [], [], data=[])
                which = str(params.get("which", action)).lower()
                for t in targets:
                    if which in ("clear_transforms", "all", "clear_location", "location"):
                        t.location = (0.0, 0.0, 0.0)
                    if which in ("clear_transforms", "all", "clear_rotation", "rotation"):
                        t.rotation_euler = (0.0, 0.0, 0.0)
                        t.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
                    if which in ("clear_transforms", "all", "clear_scale", "scale"):
                        t.scale = (1.0, 1.0, 1.0)
                self.engine.revision += 1
                return OpResult(True, action, object_id, f'Cleared transforms ({which})', self.engine.revision, [object_id] if object_id else [], [], data=[])

            elif action == "set_origin":
                obj = bpy.data.objects.get(object_id) or context.active_object
                if obj is None:
                    return OpResult(False, action, object_id, 'Object not found', self.engine.revision, [], [], data=[])
                origin_type = str(params.get("type", "ORIGIN_GEOMETRY")).upper()
                with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                    bpy.ops.object.origin_set(type=origin_type)
                self.engine.revision += 1
                return OpResult(True, action, obj.name, f'Origin set ({origin_type})', self.engine.revision, [obj.name] if obj.name else [], [], data=[])

            elif action == "parent_set":
                child = bpy.data.objects.get(object_id) or context.active_object
                parent = bpy.data.objects.get(str(params.get("parent_id", "")))
                if child is None or parent is None or child == parent:
                    return OpResult(False, action, object_id, 'Child and distinct parent required', self.engine.revision, [], [], data=[])
                keep = bool(params.get("keep_transform", True))
                child.parent = parent
                if keep:
                    child.matrix_parent_inverse = parent.matrix_world.inverted_safe()
                self.engine.revision += 1
                return OpResult(True, action, child.name, f"Parented '{child.name}' to '{parent.name}'", self.engine.revision, [child.name] if child.name else [], [], data=[])

            elif action in ("parent_clear", "unparent"):
                child = bpy.data.objects.get(object_id) or context.active_object
                if child is None:
                    return OpResult(False, action, object_id, 'Object not found', self.engine.revision, [], [], data=[])
                mw = child.matrix_world.copy()
                child.parent = None
                if str(params.get("type", "CLEAR_KEEP_TRANSFORM")).upper() == "CLEAR_KEEP_TRANSFORM":
                    child.matrix_world = mw
                self.engine.revision += 1
                return OpResult(True, action, child.name, f"Cleared parent on '{child.name}'", self.engine.revision, [child.name] if child.name else [], [], data=[])

            elif action == "make_single_user":
                obj = bpy.data.objects.get(object_id) or context.active_object
                if obj is None or obj.data is None:
                    return OpResult(False, action, object_id, 'Object/data not found', self.engine.revision, [], [], data=[])
                if obj.data.users > 1:
                    obj.data = obj.data.copy()
                self.engine.revision += 1
                return OpResult(True, action, obj.name, f"Made '{obj.name}' single-user", self.engine.revision, [obj.name] if obj.name else [], [], data=[])

            elif action in ("move_to_collection", "link_to_collection", "unlink_from_collection"):
                obj = bpy.data.objects.get(object_id) or context.active_object
                cname = str(params.get("collection", "")).strip()
                if obj is None or not cname:
                    return OpResult(False, action, object_id, 'Object and collection name required', self.engine.revision, [], [], data=[])
                coll = bpy.data.collections.get(cname)
                if coll is None and action != "unlink_from_collection":
                    coll = bpy.data.collections.new(cname)
                    context.scene.collection.children.link(coll)
                if coll is None:
                    return OpResult(False, action, object_id, f"Collection '{cname}' not found", self.engine.revision, [], [], data=[])
                if action == "move_to_collection":
                    for uc in list(obj.users_collection):
                        uc.objects.unlink(obj)
                    if obj.name not in coll.objects:
                        coll.objects.link(obj)
                elif action == "link_to_collection":
                    if obj.name not in coll.objects:
                        coll.objects.link(obj)
                else:
                    if obj.name in coll.objects:
                        coll.objects.unlink(obj)
                self.engine.revision += 1
                return OpResult(True, action, obj.name, f"{action}: '{obj.name}' -> '{cname}'", self.engine.revision, [obj.name] if obj.name else [], [], data=[])

            elif action == "delete_global":
                obj = bpy.data.objects.get(object_id) or context.active_object
                if obj is None:
                    return OpResult(False, action, object_id, 'Object not found', self.engine.revision, [], [], data=[])
                oname = obj.name
                bpy.data.objects.remove(obj, do_unlink=True)
                self.engine.revision += 1
                return OpResult(True, action, oname, f"Deleted '{oname}' globally", self.engine.revision, [], [oname] if oname else [], data=[])

            elif action == "mirror":
                obj = bpy.data.objects.get(object_id) or context.active_object
                if obj is None:
                    return OpResult(False, action, object_id, 'Object not found', self.engine.revision, [], [], data=[])
                axis = str(params.get("axis", "X")).upper()
                idx = {"X": 0, "Y": 1, "Z": 2}.get(axis, 0)
                obj.scale[idx] = -obj.scale[idx]
                self.engine.revision += 1
                return OpResult(True, action, obj.name, f"Mirrored '{obj.name}' along {axis}", self.engine.revision, [obj.name] if obj.name else [], [], data=[])

            elif action == "select_invert":
                for o in context.view_layer.objects:
                    o.select_set(not o.select_get())
                return OpResult(True, action, object_id, 'Inverted object selection', self.engine.revision, [], [], data=[])

            elif action == "select_grouped":
                ref = bpy.data.objects.get(object_id) or context.active_object
                if ref is None:
                    return OpResult(False, action, object_id, 'No active object', self.engine.revision, [], [], data=[])
                gtype = str(params.get("type", "TYPE")).upper()
                count = 0
                for o in context.view_layer.objects:
                    match = (
                        (gtype == "TYPE" and o.type == ref.type)
                        or (gtype == "COLLECTION" and bool(set(o.users_collection) & set(ref.users_collection)))
                        or (gtype == "PARENT" and o.parent == ref.parent and ref.parent is not None)
                        or (gtype == "CHILDREN" and o.parent == ref)
                    )
                    if match:
                        o.select_set(True)
                        count += 1
                return OpResult(True, action, ref.name, f'Selected {count} grouped ({gtype})', self.engine.revision, [], [], data=[])

            elif action == "select_linked":
                ref = bpy.data.objects.get(object_id) or context.active_object
                if ref is None:
                    return OpResult(False, action, object_id, 'No active object', self.engine.revision, [], [], data=[])
                ltype = str(params.get("type", "OBDATA")).upper()
                count = 0
                for o in context.view_layer.objects:
                    match = (
                        (ltype == "OBDATA" and o.data is not None and o.data == ref.data)
                        or (ltype == "MATERIAL" and getattr(o, "active_material", None) == getattr(ref, "active_material", None) and getattr(ref, "active_material", None) is not None)
                    )
                    if match:
                        o.select_set(True)
                        count += 1
                return OpResult(True, action, ref.name, f'Selected {count} linked ({ltype})', self.engine.revision, [], [], data=[])

            elif action == "add_collection_instance":
                cname = str(params.get("collection", "")).strip()
                coll = bpy.data.collections.get(cname)
                if coll is None:
                    return OpResult(False, action, object_id, f"Collection '{cname}' not found", self.engine.revision, [], [], data=[])
                inst = bpy.data.objects.new(f"{cname}_Instance", None)
                inst.instance_type = "COLLECTION"
                inst.instance_collection = coll
                context.scene.collection.objects.link(inst)
                self.engine.revision += 1
                return OpResult(True, action, inst.name, f"Added collection instance '{inst.name}'", self.engine.revision, [inst.name] if inst.name else [], [], data=[])

            elif action == "add_mesh_extra":
                prim = str(params.get("primitive", "icosphere")).lower()
                name = str(params.get("name", prim.title()))
                import bmesh
                bm = bmesh.new()
                if prim == "circle":
                    bmesh.ops.create_circle(bm, cap_ends=bool(params.get("fill", False)), radius=float(params.get("radius", 0.5)), segments=int(params.get("segments", 32)))
                elif prim == "grid":
                    bmesh.ops.create_grid(bm, x_segments=int(params.get("x_subdivisions", 8)), y_segments=int(params.get("y_subdivisions", 8)), size=float(params.get("size", 0.5)))
                else:
                    bmesh.ops.create_icosphere(bm, subdivisions=int(params.get("subdivisions", 2)), radius=float(params.get("radius", 0.5)))
                me = bpy.data.meshes.new(name)
                bm.to_mesh(me)
                bm.free()
                obj = bpy.data.objects.new(name, me)
                context.scene.collection.objects.link(obj)
                self.engine.revision += 1
                return OpResult(True, action, obj.name, f"Added {prim} '{obj.name}'", self.engine.revision, [obj.name] if obj.name else [], [], data=[])

            elif action == "annotation_stroke":
                pts = params.get("points", [])
                if not pts or len(pts) < 2:
                    return OpResult(False, action, object_id, 'Need >=2 annotation points', self.engine.revision, [], [], data=[])
                gp_coll = getattr(bpy.data, "grease_pencils_v3", None) or bpy.data.grease_pencils
                ann = gp_coll.get("Annotations") or gp_coll.new("Annotations")
                ann_obj = bpy.data.objects.get("Annotations")
                if ann_obj is None:
                    ann_obj = bpy.data.objects.new("Annotations", ann)
                    context.scene.collection.objects.link(ann_obj)
                layer = ann.layers.get("Note") or ann.layers.new("Note")
                fnum = int(context.scene.frame_current)
                fr = next((f for f in layer.frames if f.frame_number == fnum), None) or layer.frames.new(fnum)
                dr = fr.drawing
                dr.add_strokes([len(pts)])
                st = dr.strokes[-1]
                for i, p in enumerate(pts):
                    st.points[i].position = (float(p[0]), float(p[1]), float(p[2]))
                    st.points[i].radius = float(params.get("radius", 0.015))
                self.engine.revision += 1
                return OpResult(True, action, ann_obj.name, f'Added 3D annotation stroke ({len(pts)} pts)', self.engine.revision, [ann_obj.name] if ann_obj.name else [], [], data=[])

            return OpResult(False, action, object_id, f'Unknown action: {action}', self.engine.revision, [], [], data=[])

        except Exception as e:
            return OpResult(False, action, object_id, str(e), self.engine.revision, [], [], data=[])

    def op_viewport_action(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Headless-safe Blender 5.3 viewport, 3D cursor, snap, orientation, pivot, proportional & render-region ops."""
        action = str(params.get("action", "")).lower()
        context = bpy.context
        scene = context.scene

        def _targets() -> List[Any]:
            if object_id and object_id in bpy.data.objects:
                return [bpy.data.objects[object_id]]
            return list(context.selected_objects)

        def _snap(v: float, step: float) -> float:
            return round(v / step) * step if step > 0.0 else v

        def _take_direct_snap() -> Any:
            if getattr(self.engine, "_in_adjust_last_op", False):
                return None
            pending = getattr(self.engine, "_pending_central_snap", None)
            if pending is not None:
                self.engine._pending_central_snap = None
                self.engine._handler_pushed_undo = True
                return pending
            if hasattr(self.engine, "_capture_snapshot"):
                return self.engine._capture_snapshot()
            return None

        def _commit_snap(snap: Any) -> None:
            if snap is not None and hasattr(self.engine, "_commit_undo_snapshot"):
                self.engine._handler_pushed_undo = True
                self.engine._commit_undo_snapshot(snap)

        def _rollback_snap(snap: Any) -> None:
            if snap is None:
                return
            try:
                if hasattr(self.engine, "_restore_snapshot"):
                    self.engine._restore_snapshot(snap)
            finally:
                if hasattr(self.engine, "_free_snapshot"):
                    self.engine._free_snapshot(snap)

        try:
            if action == "cursor_to_world_origin":
                scene.cursor.location = (0.0, 0.0, 0.0)
                scene.cursor.rotation_euler = (0.0, 0.0, 0.0)
                self.engine.revision += 1
                return OpResult(True, 'viewport_action_op', object_id, 'Cursor -> World Origin', self.engine.revision, [], [], data=[])

            if action == "cursor_to_selected":
                tgts = _targets()
                if not tgts:
                    return OpResult(False, 'viewport_action_op', object_id, 'No selected objects', self.engine.revision, [], [], data=[])
                n = float(len(tgts))
                scene.cursor.location = (
                    sum(o.matrix_world.translation.x for o in tgts) / n,
                    sum(o.matrix_world.translation.y for o in tgts) / n,
                    sum(o.matrix_world.translation.z for o in tgts) / n,
                )
                self.engine.revision += 1
                return OpResult(True, 'viewport_action_op', object_id, 'Cursor -> Selected', self.engine.revision, [], [], data=[])

            if action == "cursor_to_active":
                obj = bpy.data.objects.get(object_id) or context.active_object
                if obj is None:
                    return OpResult(False, 'viewport_action_op', object_id, 'No active object', self.engine.revision, [], [], data=[])
                scene.cursor.location = obj.matrix_world.translation.copy()
                self.engine.revision += 1
                return OpResult(True, 'viewport_action_op', obj.name, 'Cursor -> Active', self.engine.revision, [], [], data=[])

            if action == "cursor_to_grid":
                step = float(params.get("grid_step", 1.0))
                loc = scene.cursor.location
                scene.cursor.location = (_snap(loc.x, step), _snap(loc.y, step), _snap(loc.z, step))
                self.engine.revision += 1
                return OpResult(True, 'viewport_action_op', object_id, f'Cursor -> Grid ({step})', self.engine.revision, [], [], data=[])

            if action == "set_cursor":
                loc = params.get("location")
                if not isinstance(loc, (list, tuple)) or len(loc) != 3:
                    return OpResult(False, 'viewport_action_op', object_id, 'location [x,y,z] required', self.engine.revision, [], [], data=[])
                scene.cursor.location = (float(loc[0]), float(loc[1]), float(loc[2]))
                rot = params.get("rotation_euler")
                if isinstance(rot, (list, tuple)) and len(rot) == 3:
                    scene.cursor.rotation_euler = (float(rot[0]), float(rot[1]), float(rot[2]))
                self.engine.revision += 1
                return OpResult(True, 'viewport_action_op', object_id, '3D Cursor updated', self.engine.revision, [], [], data=[])

            if action == "selection_to_cursor":
                tgts = _targets()
                if not tgts:
                    return OpResult(False, 'viewport_action_op', object_id, 'No selected objects', self.engine.revision, [], [], data=[])
                snap = _take_direct_snap()
                try:
                    cloc = scene.cursor.location.copy()
                    if bool(params.get("keep_offset", False)):
                        n = float(len(tgts))
                        cx = sum(o.location.x for o in tgts) / n
                        cy = sum(o.location.y for o in tgts) / n
                        cz = sum(o.location.z for o in tgts) / n
                        for o in tgts:
                            o.location = (o.location.x + cloc.x - cx, o.location.y + cloc.y - cy, o.location.z + cloc.z - cz)
                    else:
                        for o in tgts:
                            o.location = cloc.copy()
                except Exception as exc:
                    _rollback_snap(snap)
                    return OpResult(False, 'viewport_action_op', object_id, str(exc), self.engine.revision, [], [], data=[])
                _commit_snap(snap)
                self.engine.revision += 1
                dirty = [o.name for o in tgts]
                return OpResult(True, 'viewport_action_op', object_id, 'Selection -> Cursor', self.engine.revision, dirty, [], data=[])

            if action == "selection_to_grid":
                tgts = _targets()
                if not tgts:
                    return OpResult(False, 'viewport_action_op', object_id, 'No selected objects', self.engine.revision, [], [], data=[])
                step = float(params.get("grid_step", 1.0))
                snap = _take_direct_snap()
                try:
                    for o in tgts:
                        o.location = (_snap(o.location.x, step), _snap(o.location.y, step), _snap(o.location.z, step))
                except Exception as exc:
                    _rollback_snap(snap)
                    return OpResult(False, 'viewport_action_op', object_id, str(exc), self.engine.revision, [], [], data=[])
                _commit_snap(snap)
                self.engine.revision += 1
                dirty = [o.name for o in tgts]
                return OpResult(True, 'viewport_action_op', object_id, f'Selection -> Grid ({step})', self.engine.revision, dirty, [], data=[])

            if action == "selection_to_active":
                act = bpy.data.objects.get(object_id) or context.active_object
                if act is None:
                    return OpResult(False, 'viewport_action_op', object_id, 'No active object', self.engine.revision, [], [], data=[])
                moved = [o for o in context.selected_objects if o != act]
                snap = _take_direct_snap() if moved else None
                try:
                    for o in moved:
                        o.location = act.location.copy()
                except Exception as exc:
                    _rollback_snap(snap)
                    return OpResult(False, 'viewport_action_op', object_id, str(exc), self.engine.revision, [], [], data=[])
                _commit_snap(snap)
                self.engine.revision += 1
                dirty = [o.name for o in moved] or ([act.name] if act.name else [])
                return OpResult(True, 'viewport_action_op', act.name, 'Selection -> Active', self.engine.revision, dirty, [], data=[])

            if action == "set_transform_orientation":
                orient = str(params.get("orientation", "GLOBAL")).upper()
                slots = getattr(scene, "transform_orientation_slots", None)
                if not slots:
                    return OpResult(False, 'viewport_action_op', object_id, 'No transform orientation slots', self.engine.revision, [], [], data=[])
                if orient in ("GLOBAL", "LOCAL", "NORMAL", "GIMBAL", "VIEW", "CURSOR"):
                    slots[0].type = orient
                    self.engine.revision += 1
                    return OpResult(True, 'viewport_action_op', object_id, f'Orientation = {orient}', self.engine.revision, [], [], data=[])
                return OpResult(False, 'viewport_action_op', object_id, f'Invalid orientation: {orient}', self.engine.revision, [], [], data=[])

            if action == "set_pivot_point":
                pivot = str(params.get("pivot", "MEDIAN_POINT")).upper()
                if pivot not in ("BOUNDING_BOX_CENTER", "CURSOR", "INDIVIDUAL_ORIGINS", "MEDIAN_POINT", "ACTIVE_ELEMENT"):
                    return OpResult(False, 'viewport_action_op', object_id, f'Invalid pivot: {pivot}', self.engine.revision, [], [], data=[])
                scene.tool_settings.transform_pivot_point = pivot
                self.engine.revision += 1
                return OpResult(True, 'viewport_action_op', object_id, f'Pivot = {pivot}', self.engine.revision, [], [], data=[])

            if action == "set_proportional":
                ts = scene.tool_settings
                if "enabled" in params:
                    ts.use_proportional_edit = bool(params["enabled"])
                if "falloff" in params:
                    ts.proportional_edit_falloff = str(params["falloff"]).upper()
                if "size" in params:
                    ts.proportional_size = float(params["size"])
                self.engine.revision += 1
                return OpResult(True, 'viewport_action_op', object_id, 'Proportional editing updated', self.engine.revision, [], [], data=[])

            if action == "set_render_region":
                r = scene.render
                r.use_border = bool(params.get("use_border", True))
                for k in ("min_x", "max_x", "min_y", "max_y"):
                    if k in params:
                        setattr(r, f"border_{k}", float(params[k]))
                if "use_crop_to_border" in params:
                    r.use_crop_to_border = bool(params["use_crop_to_border"])
                self.engine.revision += 1
                return OpResult(True, 'viewport_action_op', object_id, f'Render Region border={r.use_border}', self.engine.revision, [], [], data=[])

            if action == "transfer_mode":
                target = bpy.data.objects.get(str(params.get("target_object_id", "")))
                if target is None:
                    return OpResult(False, 'viewport_action_op', object_id, 'Target object not found', self.engine.revision, [], [], data=[])
                cur_mode = getattr(context.active_object, "mode", "OBJECT") if context.active_object else "OBJECT"
                return self.engine.execute_command("set_blender_mode", target.name, {"mode": cur_mode})

            return OpResult(False, 'viewport_action_op', object_id, f'Unknown viewport action: {action}', self.engine.revision, [], [], data=[])
        except Exception as exc:
            return OpResult(False, 'viewport_action_op', object_id, str(exc), self.engine.revision, [], [], data=[])
