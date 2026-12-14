"""
blender_host/viewport_image_ops.py
ViewportImageOpsHandler for SpatialBlend Batch 16
Blender 5.3 Python - Strictly typed image editor and scene/object operations
"""

import bpy
import math
import random
from typing import Any, Dict, List, Optional, Tuple, Union
from dataclasses import dataclass

@dataclass
class OpResult:
    ok: bool
    op: str
    oid: str
    msg: str
    rev: int
    dirty: bool
    data: List[Any]
    extra_events: List[Dict[str, Any]]

class ViewportImageOpsHandler:
    def __init__(self, engine):
        self.engine = engine
    
    def op_image_editor_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Handle image editor operations"""
        action = params.get("action", "")
        image_name = params.get("image_name", "")
        image = bpy.data.images.get(image_name) if image_name else None
        
        if action == "list":
            images = [{"name": img.name, "size": img.size[:], "filepath": img.filepath} 
                     for img in bpy.data.images]
            return OpResult(True, "image_list", object_id, "", 
                          self.engine.revision, False, images, [])
        
        if action == "create":
            width = int(params.get("width", 1024))
            height = int(params.get("height", 1024))
            name = str(params.get("name", "New Image"))
            img = bpy.data.images.new(name, width, height)
            return OpResult(True, action, object_id, f"Created {img.name}",
                          self.engine.revision, True, [img.name], [])

        if not image:
            return OpResult(False, action, object_id, "Image not found", 
                          self.engine.revision, False, [], [])
        
        try:
            if action == "resize":
                width = params.get("width", image.size[0])
                height = params.get("height", image.size[1])
                image.scale(width, height)
                return OpResult(True, action, object_id, f"Resized to {width}x{height}", 
                              self.engine.revision, True, [], [])
            
            elif action == "flip":
                axis = params.get("axis", "horizontal")
                if axis == "horizontal":
                    image.flip_x()
                else:
                    image.flip_y()
                return OpResult(True, action, object_id, f"Flipped {axis}", 
                              self.engine.revision, True, [], [])
            
            elif action == "invert":
                # Invert colors
                pixels = list(image.pixels)
                for i in range(0, len(pixels), 4):
                    pixels[i] = 1.0 - pixels[i]      # R
                    pixels[i+1] = 1.0 - pixels[i+1]  # G
                    pixels[i+2] = 1.0 - pixels[i+2]  # B
                image.pixels = pixels
                image.update()
                return OpResult(True, action, object_id, "Inverted colors", 
                              self.engine.revision, True, [], [])
            
            elif action == "pack":
                image.pack()
                return OpResult(True, action, object_id, "Packed image", 
                              self.engine.revision, True, [], [])
            
            elif action == "unpack":
                method = params.get("method", "USE_LOCAL")
                image.unpack(method=method)
                return OpResult(True, action, object_id, "Unpacked image", 
                              self.engine.revision, True, [], [])
            
            elif action == "reload":
                image.reload()
                return OpResult(True, action, object_id, "Reloaded image", 
                              self.engine.revision, True, [], [])
            
            elif action == "set_colorspace":
                colorspace = params.get("colorspace", "sRGB")
                image.colorspace_settings.name = colorspace
                return OpResult(True, action, object_id, f"Set colorspace to {colorspace}", 
                              self.engine.revision, True, [], [])
            
            elif action == "compute_scopes":
                # Compute RGB histogram (32 bins) and luma waveform
                pixels = image.pixels
                width, height = image.size
                
                # RGB Histogram (32 bins)
                hist_r = [0] * 32
                hist_g = [0] * 32
                hist_b = [0] * 32
                
                for i in range(0, len(pixels), 4):
                    r = pixels[i]
                    g = pixels[i+1]
                    b = pixels[i+2]
                    
                    hist_r[min(int(r * 31), 31)] += 1
                    hist_g[min(int(g * 31), 31)] += 1
                    hist_b[min(int(b * 31), 31)] += 1
                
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
                        luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
                        col_lumas.append(luma)
                    if col_lumas:
                        waveform.append(sum(col_lumas) / len(col_lumas))
                
                extra_event = {
                    "type": "image_state",
                    "image_name": image.name,
                    "histogram": {"r": hist_r, "g": hist_g, "b": hist_b},
                    "waveform": waveform,
                    "size": [width, height]
                }
                
                return OpResult(True, action, object_id, "Computed scopes", 
                              self.engine.revision, False, [], [extra_event])
            
            return OpResult(False, action, object_id, f"Unknown action: {action}", 
                          self.engine.revision, False, [], [])
            
        except Exception as e:
            return OpResult(False, action, object_id, str(e), 
                          self.engine.revision, False, [], [])
    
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
                    return OpResult(False, action, object_id, "Need at least 2 mesh objects", 
                                  self.engine.revision, False, [], [])
                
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
                
                return OpResult(True, action, object_id, f"Aligned on {axis}-axis ({mode})", 
                              self.engine.revision, True, [], [])
            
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
                
                return OpResult(True, action, object_id, "Randomized transforms", 
                              self.engine.revision, True, [], [])
            
            elif action == "clear_transform":
                selected = context.selected_objects
                for obj in selected:
                    obj.location = (0, 0, 0)
                    obj.rotation_euler = (0, 0, 0)
                    obj.scale = (1, 1, 1)
                return OpResult(True, action, object_id, "Cleared transforms", 
                              self.engine.revision, True, [], [])
            
            elif action == "convert_object":
                obj_name = params.get("object_name", "")
                target_type = params.get("target_type", "MESH")
                obj = bpy.data.objects.get(obj_name)
                
                if not obj:
                    return OpResult(False, action, object_id, "Object not found", 
                                  self.engine.revision, False, [], [])
                
                context.view_layer.objects.active = obj
                bpy.ops.object.convert(target=target_type)
                
                return OpResult(True, action, object_id, f"Converted to {target_type}", 
                              self.engine.revision, True, [], [])
            
            elif action == "link_data":
                active = context.active_object
                selected = [obj for obj in context.selected_objects if obj != active]
                
                if not active or not selected:
                    return OpResult(False, action, object_id, "Need active and selected objects", 
                                  self.engine.revision, False, [], [])
                
                data_types = params.get("data_types", ["materials", "modifiers"])
                
                for obj in selected:
                    if "materials" in data_types and active.data.materials:
                        obj.data.materials.clear()
                        for mat in active.data.materials:
                            obj.data.materials.append(mat)
                    
                    if "modifiers" in data_types:
                        # Clear existing modifiers
                        for mod in obj.modifiers:
                            obj.modifiers.remove(mod)
                        # Copy modifiers from active
                        for mod in active.modifiers:
                            new_mod = obj.modifiers.new(mod.name, mod.type)
                            # Copy properties
                            for prop in dir(mod):
                                if not prop.startswith("_") and prop not in ["rna_type", "name", "type"]:
                                    try:
                                        setattr(new_mod, prop, getattr(mod, prop))
                                    except:
                                        pass
                
                return OpResult(True, action, object_id, "Linked data", 
                              self.engine.revision, True, [], [])
            
            elif action == "make_single_user":
                selected = context.selected_objects
                for obj in selected:
                    if obj.data and obj.data.users > 1:
                        obj.data = obj.data.copy()
                return OpResult(True, action, object_id, "Made single user", 
                              self.engine.revision, True, [], [])
            
            elif action == "set_instancing":
                obj_name = params.get("object_name", "")
                inst_type = params.get("instance_type", "NONE")
                obj = bpy.data.objects.get(obj_name)
                
                if not obj:
                    return OpResult(False, action, object_id, "Object not found", 
                                  self.engine.revision, False, [], [])
                
                obj.instance_type = inst_type
                return OpResult(True, action, object_id, f"Set instancing to {inst_type}", 
                              self.engine.revision, True, [], [])
            
            elif action == "set_viewport_display":
                obj_name = params.get("object_name", "")
                display_type = params.get("display_type", "TEXTURED")
                show_wire = params.get("show_wire", False)
                show_name = params.get("show_name", False)
                show_axis = params.get("show_axis", False)
                show_in_front = params.get("show_in_front", False)
                
                obj = bpy.data.objects.get(obj_name)
                if not obj:
                    return OpResult(False, action, object_id, "Object not found", 
                                  self.engine.revision, False, [], [])
                
                obj.display_type = display_type
                obj.show_wire = show_wire
                obj.show_name = show_name
                obj.show_axis = show_axis
                obj.show_in_front = show_in_front
                
                return OpResult(True, action, object_id, "Set viewport display", 
                              self.engine.revision, True, [], [])
            
            elif action == "set_scene_units":
                scene = context.scene
                unit_settings = scene.unit_settings
                
                system = params.get("system", "METRIC")
                scale_length = params.get("scale_length", 1.0)
                length_unit = params.get("length_unit", "METERS")
                
                unit_settings.system = system
                unit_settings.scale_length = scale_length
                unit_settings.length_unit = length_unit
                
                return OpResult(True, action, object_id, f"Set units to {system}", 
                              self.engine.revision, True, [], [])
            
            return OpResult(False, action, object_id, f"Unknown action: {action}", 
                          self.engine.revision, False, [], [])
            
        except Exception as e:
            return OpResult(False, action, object_id, str(e), 
                          self.engine.revision, False, [], [])
