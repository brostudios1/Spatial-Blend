"""
blender_host/render_ext_ops.py
SpatialBlend Batch 13 Render Extension Operations Handler
Blender 5.3 Python API - Complete RNA Property Management
"""

import bpy
from typing import Dict, Any, List, Optional, Tuple
from mesh_ops import OpResult

class RenderExtOpsHandler:
    """Handler for advanced rendering operations in Blender 5.3"""
    
    # Engine constants
    ENGINE_EEVEE = "BLENDER_EEVEE"
    ENGINE_CYCLES = "CYCLES"
    ENGINE_WORKBENCH = "BLENDER_WORKBENCH"
    
    # Color management view transforms
    VIEW_TRANSFORMS = ["AgX", "Filmic", "PBR Neutral", "Standard"]
    
    def __init__(self, engine=None) -> None:
        self.engine = engine
        self._rna_cache = {}
    
    def _get_scene(self, object_id: str) -> Optional[bpy.types.Scene]:
        """Retrieve scene by object ID"""
        if object_id in bpy.data.objects:
            obj = bpy.data.objects[object_id]
            return obj.users_scene[0] if obj.users_scene else bpy.context.scene
        return bpy.context.scene
    
    def op_render_engine_props(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Set render engine and comprehensive RNA properties"""
        try:
            scene = self._get_scene(object_id)
            engine = params.get("engine", self.ENGINE_EEVEE)
            
            # Set render engine
            scene.render.engine = engine
            
            # Scene render properties
            render_props = params.get("render", {})
            for prop, value in render_props.items():
                if hasattr(scene.render, prop):
                    setattr(scene.render, prop, value)
            
            # Engine-specific properties
            if engine == self.ENGINE_EEVEE:
                eevee_props = params.get("eevee", {})
                for prop, value in eevee_props.items():
                    if hasattr(scene.eevee, prop):
                        setattr(scene.eevee, prop, value)
            
            elif engine == self.ENGINE_CYCLES:
                cycles_props = params.get("cycles", {})
                for prop, value in cycles_props.items():
                    if hasattr(scene.cycles, prop):
                        setattr(scene.cycles, prop, value)
            
            elif engine == self.ENGINE_WORKBENCH:
                shading_props = params.get("shading", {})
                for prop, value in shading_props.items():
                    if hasattr(scene.display.shading, prop):
                        setattr(scene.display.shading, prop, value)
            
            # Color management
            color_props = params.get("color_management", {})
            if "display_device" in color_props:
                scene.display_settings.display_device = color_props["display_device"]
            if "view_transform" in color_props:
                scene.view_settings.view_transform = color_props["view_transform"]
            if "look" in color_props:
                scene.view_settings.look = color_props["look"]
            if "exposure" in color_props:
                scene.view_settings.exposure = color_props["exposure"]
            if "gamma" in color_props:
                scene.view_settings.gamma = color_props["gamma"]
            if "use_curve_mapping" in color_props:
                scene.view_settings.use_curve_mapping = color_props["use_curve_mapping"]
            if "use_white_balance" in color_props:
                scene.view_settings.use_white_balance = color_props["use_white_balance"]
            
            # Image settings
            image_props = params.get("image_settings", {})
            for prop, value in image_props.items():
                if hasattr(scene.render.image_settings, prop):
                    setattr(scene.render.image_settings, prop, value)
            
            # Stereoscopy
            stereo_props = params.get("stereoscopy", {})
            if stereo_props:
                scene.render.use_multiview = stereo_props.get("use_multiview", False)
                if "views_format" in stereo_props:
                    scene.render.views_format = stereo_props["views_format"]
            
            # Audio
            audio_props = params.get("audio", {})
            if audio_props:
                scene.render.ffmpeg.audio_codec = audio_props.get("audio_codec", "AAC")
                scene.render.ffmpeg.audio_channels = audio_props.get("audio_channels", "STEREO")
                scene.render.ffmpeg.audio_bitrate = audio_props.get("audio_bitrate", 128)
            
            return OpResult(ok=True, data={"engine": engine})
            
        except Exception as e:
            return OpResult(ok=False, error=f"Render engine props error: {str(e)}")
    
    def op_view_layer_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """View layer operations with passes and AOVs"""
        try:
            scene = self._get_scene(object_id)
            action = params.get("action", "list")
            layer_name = params.get("layer_name", "")
            view_layer = None
            
            if action == "list":
                layers = [{
                    "name": layer.name,
                    "active": layer == scene.view_layers.active,
                    "passes": self._get_layer_passes(layer)
                } for layer in scene.view_layers]
                return OpResult(ok=True, data={"layers": layers})
            
            elif action == "add":
                new_layer = scene.view_layers.new(name=layer_name or "ViewLayer")
                return OpResult(ok=True, data={"layer": new_layer.name})
            
            elif action == "remove" and layer_name:
                if layer_name in scene.view_layers:
                    scene.view_layers.remove(scene.view_layers[layer_name])
                    return OpResult(ok=True)
                return OpResult(ok=False, error=f"Layer '{layer_name}' not found")
            
            elif action == "set_active" and layer_name:
                if layer_name in scene.view_layers:
                    scene.view_layers.active = scene.view_layers[layer_name]
                    return OpResult(ok=True)
                return OpResult(ok=False, error=f"Layer '{layer_name}' not found")
            
            elif action in ["set_passes", "add_aov", "remove_aov", "set_override"]:
                if "layer_name" not in params:
                    return OpResult(ok=False, error="layer_name required")
                
                view_layer = scene.view_layers.get(params["layer_name"])
                if not view_layer:
                    return OpResult(ok=False, error=f"Layer '{params['layer_name']}' not found")
                
                if action == "set_passes":
                    passes_config = params.get("passes", {})
                    for pass_type, enabled in passes_config.items():
                        if hasattr(view_layer, pass_type):
                            setattr(view_layer, pass_type, enabled)
                    
                    # Special passes
                    if "use_pass_z" in passes_config:
                        view_layer.use_pass_z = passes_config["use_pass_z"]
                    if "use_pass_mist" in passes_config:
                        view_layer.use_pass_mist = passes_config["use_pass_mist"]
                    if "use_pass_normal" in passes_config:
                        view_layer.use_pass_normal = passes_config["use_pass_normal"]
                    if "use_pass_vector" in passes_config:
                        view_layer.use_pass_vector = passes_config["use_pass_vector"]
                    if "use_pass_uv" in passes_config:
                        view_layer.use_pass_uv = passes_config["use_pass_uv"]
                    
                    return OpResult(ok=True)
                
                elif action == "add_aov":
                    aov_name = params.get("aov_name", "")
                    aov_type = params.get("aov_type", "VALUE")
                    if aov_name:
                        aov = view_layer.aovs.add()
                        aov.name = aov_name
                        aov.type = aov_type
                        return OpResult(ok=True, data={"aov": aov_name})
                
                elif action == "remove_aov":
                    aov_name = params.get("aov_name", "")
                    for i, aov in enumerate(view_layer.aovs):
                        if aov.name == aov_name:
                            view_layer.aovs.remove(aov)
                            return OpResult(ok=True)
                    return OpResult(ok=False, error=f"AOV '{aov_name}' not found")
                
                elif action == "set_override":
                    override = params.get("override", {})
                    for prop, value in override.items():
                        if hasattr(view_layer, prop):
                            setattr(view_layer, prop, value)
                    return OpResult(ok=True)
            
            return OpResult(ok=False, error=f"Unknown action: {action}")
            
        except Exception as e:
            return OpResult(ok=False, error=f"View layer op error: {str(e)}")
    
    def _get_layer_passes(self, layer: bpy.types.ViewLayer) -> Dict[str, bool]:
        """Extract pass states from view layer"""
        passes = {}
        for attr in dir(layer):
            if attr.startswith("use_pass_"):
                passes[attr] = getattr(layer, attr)
        return passes
    
    def op_light_linking_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Light linking operations for Blender 5.3"""
        try:
            action = params.get("action", "link")
            obj_name = params.get("object_name", "")
            collection_name = params.get("collection_name", "")
            link_type = params.get("link_type", "INCLUDE")
            
            if obj_name not in bpy.data.objects:
                return OpResult(ok=False, error=f"Object '{obj_name}' not found")
            
            obj = bpy.data.objects[obj_name]
            
            if action == "create_collection":
                if collection_name in bpy.data.collections:
                    return OpResult(ok=False, error=f"Collection '{collection_name}' already exists")
                coll = bpy.data.collections.new(collection_name)
                bpy.context.scene.collection.children.link(coll)
                return OpResult(ok=True, data={"collection": collection_name})
            
            elif action == "link_receiver":
                if collection_name not in bpy.data.collections:
                    return OpResult(ok=False, error=f"Collection '{collection_name}' not found")
                
                coll = bpy.data.collections[collection_name]
                if obj_name not in coll.objects:
                    coll.objects.link(obj)
                
                obj.light_linking.receiver_collection = coll
                return OpResult(ok=True)
            
            elif action == "link_blocker":
                if collection_name not in bpy.data.collections:
                    return OpResult(ok=False, error=f"Collection '{collection_name}' not found")
                
                coll = bpy.data.collections[collection_name]
                if obj_name not in coll.objects:
                    coll.objects.link(obj)
                
                obj.light_linking.blocker_collection = coll
                return OpResult(ok=True)
            
            elif action == "unlink":
                if collection_name not in bpy.data.collections:
                    return OpResult(ok=False, error=f"Collection '{collection_name}' not found")
                
                coll = bpy.data.collections[collection_name]
                if obj_name in coll.objects:
                    coll.objects.unlink(obj)
                
                if obj.light_linking.receiver_collection == coll:
                    obj.light_linking.receiver_collection = None
                if obj.light_linking.blocker_collection == coll:
                    obj.light_linking.blocker_collection = None
                
                return OpResult(ok=True)
            
            return OpResult(ok=False, error=f"Unknown action: {action}")
            
        except Exception as e:
            return OpResult(ok=False, error=f"Light linking error: {str(e)}")
    
    def op_cycles_bake(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Headless-safe Cycles texture baking"""
        try:
            scene = self._get_scene(object_id)
            bake_type = params.get("bake_type", "COMBINED")
            image_name = params.get("image_name", f"baked_{bake_type}")
            width = params.get("width", 1024)
            height = params.get("height", 1024)
            
            # Ensure Cycles engine
            scene.render.engine = self.ENGINE_CYCLES
            
            # Get active object
            if object_id not in bpy.data.objects:
                return OpResult(ok=False, error=f"Object '{object_id}' not found")
            
            obj = bpy.data.objects[object_id]
            
            # Deselect all, select target object
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            
            # Ensure object has material
            if not obj.data.materials:
                mat = bpy.data.materials.new(name="BakeMaterial")
                obj.data.materials.append(mat)
            
            active_mat = obj.data.materials[0]
            active_mat.use_nodes = True
            
            # Create or get image texture node
            nodes = active_mat.node_tree.nodes
            image_node = None
            
            for node in nodes:
                if node.type == 'TEX_IMAGE':
                    image_node = node
                    break
            
            if not image_node:
                image_node = nodes.new(type='ShaderNodeTexImage')
                image_node.location = (0, 0)
            
            # Create or get image
            if image_name in bpy.data.images:
                image = bpy.data.images[image_name]
            else:
                image = bpy.data.images.new(
                    name=image_name,
                    width=width,
                    height=height,
                    alpha=True,
                    float_buffer=True
                )
            
            image_node.image = image
            
            # Select the image node for baking
            nodes.active = image_node
            
            # Bake with temporary context override
            with bpy.context.temp_override(
                scene=scene,
                object=obj,
                active_object=obj,
                selected_objects=[obj],
                selected_editable_objects=[obj]
            ):
                bpy.ops.object.bake(
                    type=bake_type,
                    use_selected_to_active=False,
                    margin=params.get("margin", 16),
                    use_clear=params.get("use_clear", True)
                )
            
            return OpResult(
                success=True,
                data={
                    "image_name": image_name,
                    "bake_type": bake_type,
                    "dimensions": (width, height)
                }
            )
            
        except Exception as e:
            return OpResult(ok=False, error=f"Bake error: {str(e)}")
    
    def op_freestyle_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Freestyle NPR line rendering with 39 modifiers"""
        try:
            scene = self._get_scene(object_id)
            action = params.get("action", "enable")
            
            if action == "enable":
                scene.render.use_freestyle = True
                return OpResult(ok=True)
            
            elif action == "disable":
                scene.render.use_freestyle = False
                return OpResult(ok=True)
            
            elif action == "lineset":
                layer_name = params.get("layer_name", "")
                if not layer_name:
                    return OpResult(ok=False, error="layer_name required")
                
                view_layer = scene.view_layers.get(layer_name)
                if not view_layer:
                    return OpResult(ok=False, error=f"Layer '{layer_name}' not found")
                
                lineset_action = params.get("lineset_action", "add")
                lineset_name = params.get("lineset_name", "")
                
                if lineset_action == "add":
                    lineset = view_layer.freestyle_settings.linesets.new(name=lineset_name)
                    return OpResult(ok=True, data={"lineset": lineset_name})
                
                elif lineset_action == "remove":
                    for lineset in view_layer.freestyle_settings.linesets:
                        if lineset.name == lineset_name:
                            view_layer.freestyle_settings.linesets.remove(lineset)
                            return OpResult(ok=True)
                    return OpResult(ok=False, error=f"Lineset '{lineset_name}' not found")
                
                elif lineset_action == "set_props":
                    for lineset in view_layer.freestyle_settings.linesets:
                        if lineset.name == lineset_name:
                            props = params.get("props", {})
                            for prop, value in props.items():
                                if hasattr(lineset, prop):
                                    setattr(lineset, prop, value)
                            return OpResult(ok=True)
                    return OpResult(ok=False, error=f"Lineset '{lineset_name}' not found")
            
            elif action == "modifier":
                modifier_type = params.get("modifier_type", "ALPHA")  # ALPHA, COLOR, GEOMETRY, THICKNESS
                modifier_action = params.get("modifier_action", "add")
                modifier_name = params.get("modifier_name", "")
                layer_name = params.get("layer_name", "")
                
                if not layer_name:
                    return OpResult(ok=False, error="layer_name required")
                
                view_layer = scene.view_layers.get(layer_name)
                if not view_layer:
                    return OpResult(ok=False, error=f"Layer '{layer_name}' not found")
                
                # Get appropriate modifier list
                if modifier_type == "ALPHA":
                    modifiers = view_layer.freestyle_settings.linesets.active.linestyle.alpha_modifiers
                elif modifier_type == "COLOR":
                    modifiers = view_layer.freestyle_settings.linesets.active.linestyle.color_modifiers
                elif modifier_type == "GEOMETRY":
                    modifiers = view_layer.freestyle_settings.linesets.active.linestyle.geometry_modifiers
                elif modifier_type == "THICKNESS":
                    modifiers = view_layer.freestyle_settings.linesets.active.linestyle.thickness_modifiers
                else:
                    return OpResult(ok=False, error=f"Unknown modifier type: {modifier_type}")
                
                if modifier_action == "add":
                    modifier = modifiers.new(type=modifier_name)
                    return OpResult(ok=True, data={"modifier": modifier.name})
                
                elif modifier_action == "remove":
                    for modifier in modifiers:
                        if modifier.name == modifier_name:
                            modifiers.remove(modifier)
                            return OpResult(ok=True)
                    return OpResult(ok=False, error=f"Modifier '{modifier_name}' not found")
                
                elif modifier_action == "update":
                    for modifier in modifiers:
                        if modifier.name == modifier_name:
                            props = params.get("props", {})
                            for prop, value in props.items():
                                if hasattr(modifier, prop):
                                    setattr(modifier, prop, value)
                            return OpResult(ok=True)
                    return OpResult(ok=False, error=f"Modifier '{modifier_name}' not found")
            
            elif action == "get_state":
                freestyle_state = {
                    "enabled": scene.render.use_freestyle,
                    "view_layers": []
                }
                
                for layer in scene.view_layers:
                    layer_state = {
                        "name": layer.name,
                        "linesets": []
                    }
                    
                    for lineset in layer.freestyle_settings.linesets:
                        lineset_state = {
                            "name": lineset.name,
                            "linestyle": {
                                "alpha_modifiers": [m.name for m in lineset.linestyle.alpha_modifiers],
                                "color_modifiers": [m.name for m in lineset.linestyle.color_modifiers],
                                "geometry_modifiers": [m.name for m in lineset.linestyle.geometry_modifiers],
                                "thickness_modifiers": [m.name for m in lineset.linestyle.thickness_modifiers]
                            }
                        }
                        layer_state["linesets"].append(lineset_state)
                    
                    freestyle_state["view_layers"].append(layer_state)
                
                return OpResult(ok=True, data=freestyle_state)
            
            return OpResult(ok=False, error=f"Unknown action: {action}")
            
        except Exception as e:
            return OpResult(ok=False, error=f"Freestyle error: {str(e)}")
