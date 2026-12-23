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

    # Blender 5.3 bpy.ops.sound.mixdown valid codec -> default compatible container
    MIXDOWN_CODEC_CONTAINERS = {
        "AAC": "AAC",
        "AC3": "AC3",
        "FLAC": "FLAC",
        "MP2": "MP2",
        "MP3": "MP3",
        "PCM": "WAV",
        "VORBIS": "OGG",
    }

    def __init__(self, engine=None) -> None:
        self.engine = engine
        self._rna_cache = {}
        self._active_view_layer_name: Optional[str] = None

    def _rev(self, bump: bool = False) -> int:
        if self.engine is not None and hasattr(self.engine, "revision"):
            if bump:
                self.engine.revision += 1
            return int(self.engine.revision)
        return 0

    def _get_active_view_layer(self, scene: bpy.types.Scene) -> Optional[bpy.types.ViewLayer]:
        win = getattr(bpy.context, "window", None)
        if win is not None:
            wvl = getattr(win, "view_layer", None)
            if wvl is not None and wvl.name in scene.view_layers:
                return wvl
        if self._active_view_layer_name and self._active_view_layer_name in scene.view_layers:
            return scene.view_layers[self._active_view_layer_name]
        cvl = getattr(bpy.context, "view_layer", None)
        if cvl is not None and cvl.name in scene.view_layers:
            return cvl
        return scene.view_layers[0] if len(scene.view_layers) > 0 else None
    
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
            
            return OpResult(ok=True, revision=self._rev(bump=True), data={"engine": engine})
            
        except Exception as e:
            return OpResult(ok=False, revision=self._rev(), error=f"Render engine props error: {str(e)}")
    
    def op_view_layer_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """View layer operations with passes and AOVs"""
        try:
            scene = self._get_scene(object_id)
            action = params.get("action", "list")
            layer_name = params.get("layer_name", "")
            view_layer = None
            
            if action == "list":
                active_vl = self._get_active_view_layer(scene)
                layers = [{
                    "name": layer.name,
                    "active": (layer == active_vl),
                    "passes": self._get_layer_passes(layer)
                } for layer in scene.view_layers]
                return OpResult(ok=True, revision=self._rev(), data={"layers": layers})
            
            elif action == "add":
                new_layer = scene.view_layers.new(name=layer_name or "ViewLayer")
                return OpResult(ok=True, revision=self._rev(bump=True), data={"layer": new_layer.name})
            
            elif action == "remove" and layer_name:
                if layer_name in scene.view_layers:
                    scene.view_layers.remove(scene.view_layers[layer_name])
                    if self._active_view_layer_name == layer_name:
                        self._active_view_layer_name = None
                    return OpResult(ok=True, revision=self._rev(bump=True))
                return OpResult(ok=False, revision=self._rev(), error=f"Layer '{layer_name}' not found")
            
            elif action == "set_active" and layer_name:
                if layer_name in scene.view_layers:
                    target_vl = scene.view_layers[layer_name]
                    win = getattr(bpy.context, "window", None)
                    if win is not None and getattr(win, "scene", None) == scene:
                        win.view_layer = target_vl
                    self._active_view_layer_name = target_vl.name
                    return OpResult(ok=True, revision=self._rev(bump=True), data={"active": target_vl.name})
                return OpResult(ok=False, revision=self._rev(), error=f"Layer '{layer_name}' not found")
            
            elif action in ["set_passes", "add_aov", "remove_aov", "set_override"]:
                if "layer_name" not in params:
                    return OpResult(ok=False, revision=self._rev(), error="layer_name required")
                
                view_layer = scene.view_layers.get(params["layer_name"])
                if not view_layer:
                    return OpResult(ok=False, revision=self._rev(), error=f"Layer '{params['layer_name']}' not found")
                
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
                    
                    return OpResult(ok=True, revision=self._rev(bump=True))
                
                elif action == "add_aov":
                    aov_name = params.get("aov_name", "")
                    aov_type = params.get("aov_type", "VALUE")
                    if aov_name:
                        aov = view_layer.aovs.add()
                        aov.name = aov_name
                        aov.type = aov_type
                        return OpResult(ok=True, revision=self._rev(bump=True), data={"aov": aov_name})
                
                elif action == "remove_aov":
                    aov_name = params.get("aov_name", "")
                    for i, aov in enumerate(view_layer.aovs):
                        if aov.name == aov_name:
                            view_layer.aovs.remove(aov)
                            return OpResult(ok=True, revision=self._rev(bump=True))
                    return OpResult(ok=False, revision=self._rev(), error=f"AOV '{aov_name}' not found")
                
                elif action == "set_override":
                    override = params.get("override", {})
                    for prop, value in override.items():
                        if hasattr(view_layer, prop):
                            setattr(view_layer, prop, value)
                    return OpResult(ok=True, revision=self._rev(bump=True))

            elif action == "view_layer_override":
                vl = scene.view_layers.get(layer_name) if layer_name else scene.view_layers[0]
                if "material_override" in params:
                    mname = params.get("material_override")
                    vl.material_override = bpy.data.materials.get(mname) if mname else None
                if "world_override" in params:
                    wname = params.get("world_override")
                    vl.world_override = bpy.data.worlds.get(wname) if wname else None
                if "samples" in params:
                    vl.samples = int(params["samples"])
                return OpResult(ok=True, revision=self._rev(bump=True), data={"layer": vl.name})

            elif action == "aov_add":
                vl = scene.view_layers.get(layer_name) if layer_name else scene.view_layers[0]
                aov = vl.aovs.add()
                aov.name = str(params.get("aov_name") or "AOV")
                aov_t = str(params.get("aov_type", "VALUE")).upper()
                aov.type = aov_t if aov_t in ("COLOR", "VALUE") else "VALUE"
                return OpResult(ok=True, revision=self._rev(bump=True), data={"aov": aov.name, "type": aov.type})

            elif action == "cryptomatte_setup":
                vl = scene.view_layers.get(layer_name) if layer_name else scene.view_layers[0]
                vl.use_pass_cryptomatte_object = bool(params.get("use_pass_cryptomatte_object", True))
                vl.use_pass_cryptomatte_material = bool(params.get("use_pass_cryptomatte_material", True))
                vl.use_pass_cryptomatte_asset = bool(params.get("use_pass_cryptomatte_asset", False))
                vl.pass_cryptomatte_depth = int(params.get("pass_cryptomatte_depth", 6))
                return OpResult(ok=True, revision=self._rev(bump=True), data={"layer": vl.name})

            elif action == "view_layer_passes":
                vl = scene.view_layers.get(layer_name) if layer_name else scene.view_layers[0]
                for prop in ("use_pass_z", "use_pass_normal", "use_pass_vector", "use_pass_uv", "use_pass_mist", "use_pass_ambient_occlusion", "use_pass_emit", "use_pass_shadow"):
                    if prop in params and hasattr(vl, prop):
                        setattr(vl, prop, bool(params[prop]))
                return OpResult(ok=True, revision=self._rev(bump=True), data={"layer": vl.name})

            elif action == "workbench_shading":
                shading = scene.display.shading
                for prop in ("light", "color_type", "show_cavity", "show_shadows"):
                    if prop in params and hasattr(shading, prop):
                        setattr(shading, prop, params[prop])
                return OpResult(ok=True, revision=self._rev(bump=True), data={"engine": scene.render.engine})

            elif action == "dof_depth_set":
                cam_name = str(params.get("camera_name") or object_id or (scene.camera.name if scene.camera else ""))
                cam = bpy.data.objects.get(cam_name)
                if cam is None or cam.type != "CAMERA":
                    return OpResult(ok=False, revision=self._rev(), error=f"Camera '{cam_name}' not found")
                cam.data.dof.use_dof = True
                if "focus_distance" in params:
                    cam.data.dof.focus_distance = float(params["focus_distance"])
                if "aperture_fstop" in params:
                    cam.data.dof.aperture_fstop = float(params["aperture_fstop"])
                return OpResult(ok=True, revision=self._rev(bump=True), data={"camera": cam.name, "focus_distance": cam.data.dof.focus_distance})

            elif action == "compositor_effect_add":
                tree = getattr(scene, "compositing_node_group", None) or getattr(scene, "node_tree", None)
                if tree is None:
                    if hasattr(scene, "compositing_node_group"):
                        tree = bpy.data.node_groups.new("CompositorEffects", "CompositorNodeTree")
                        scene.compositing_node_group = tree
                    else:
                        scene.use_nodes = True
                        tree = scene.node_tree
                node_type = str(params.get("node_type", "CompositorNodeGlare"))
                node = tree.nodes.new(type=node_type)
                node.location = (float(params.get("x", 0.0)), float(params.get("y", 0.0)))
                for prop, val in (params.get("props") or {}).items():
                    if hasattr(node, prop):
                        setattr(node, prop, val)
                return OpResult(ok=True, revision=self._rev(bump=True), data={"node": node.name, "type": node_type})

            elif action == "render_animation_config":
                if bool(params.get("execute", False)) and self.engine is not None and not self.engine.is_sender_host(params):
                    err_msg = "Only the session host can execute render animation"
                    return OpResult(False, "view_layer_op", object_id, err_msg, self._rev(), [], [], error=err_msg)
                if "frame_start" in params:
                    scene.frame_start = int(params["frame_start"])
                if "frame_end" in params:
                    scene.frame_end = int(params["frame_end"])
                if "filepath" in params:
                    from file_ops import RENDERS_DIR, safe_host_path
                    scene.render.filepath = safe_host_path(params["filepath"], base_dir=RENDERS_DIR, create_parent=True)
                if "file_format" in params:
                    scene.render.image_settings.file_format = str(params["file_format"])
                if bool(params.get("execute", False)):
                    bpy.ops.render.render(animation=True)
                return OpResult(ok=True, revision=self._rev(bump=True), data={"frame_start": scene.frame_start, "frame_end": scene.frame_end})

            elif action == "audio_mixdown_config":
                if bool(params.get("execute", False)) and self.engine is not None and not self.engine.is_sender_host(params):
                    err_msg = "Only the session host can execute audio mixdown"
                    return OpResult(False, "view_layer_op", object_id, err_msg, self._rev(), [], [], error=err_msg)
                codec = str(params.get("audio_codec", "AAC")).upper()
                if codec not in self.MIXDOWN_CODEC_CONTAINERS:
                    return OpResult(
                        ok=False,
                        revision=self._rev(),
                        error=f"Invalid audio_codec '{codec}'; supported: {sorted(self.MIXDOWN_CODEC_CONTAINERS)}",
                    )
                container = str(params.get("container") or self.MIXDOWN_CODEC_CONTAINERS[codec]).upper()
                scene.render.ffmpeg.audio_codec = codec
                if "audio_channels" in params:
                    scene.render.ffmpeg.audio_channels = str(params["audio_channels"])
                if "audio_bitrate" in params:
                    scene.render.ffmpeg.audio_bitrate = int(params["audio_bitrate"])
                if bool(params.get("execute", False)):
                    fp = str(params.get("filepath") or scene.render.filepath)
                    if fp:
                        from file_ops import RENDERS_DIR, safe_host_path
                        safe_fp = safe_host_path(fp, base_dir=RENDERS_DIR, create_parent=True)
                        bpy.ops.sound.mixdown(filepath=safe_fp, container=container, codec=codec)
                return OpResult(ok=True, revision=self._rev(bump=True), data={"audio_codec": codec, "container": container})

            return OpResult(ok=False, revision=self._rev(), error=f"Unknown action: {action}")
            
        except Exception as e:
            return OpResult(ok=False, revision=self._rev(), error=f"View layer op error: {str(e)}")
    
    def _get_layer_passes(self, layer: bpy.types.ViewLayer) -> Dict[str, bool]:
        """Extract pass states from view layer"""
        passes = {}
        for attr in dir(layer):
            if attr.startswith("use_pass_"):
                passes[attr] = getattr(layer, attr)
        return passes
    
    def op_light_linking_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Light linking operations for Blender 5.3 (links receiver/blocker targets onto a light emitter)."""
        try:
            action = str(params.get("action", "link_receiver"))
            emitter_name = str(params.get("emitter_name") or object_id or params.get("object_name") or "")
            target_name = str(params.get("target_object_id") or params.get("target_name") or params.get("object_name") or "")
            collection_name = str(params.get("collection_name") or "")
            link_state = str(params.get("link_type") or params.get("link_state") or "INCLUDE").upper()

            if action == "create_collection":
                if not collection_name:
                    collection_name = f"LightLink_{emitter_name or 'Coll'}"
                coll = bpy.data.collections.get(collection_name) or bpy.data.collections.new(collection_name)
                if coll.name not in bpy.context.scene.collection.children:
                    bpy.context.scene.collection.children.link(coll)
                rev = self._rev(bump=True)
                return OpResult(True, "light_linking_op", emitter_name, f"Created collection '{coll.name}'", rev, [], [], data={"collection": coll.name}, extra_events=[{"type": "light_linking_state", "emitter": emitter_name, "collection": coll.name}])

            emitter = bpy.data.objects.get(emitter_name)
            if emitter is None:
                return OpResult(False, "light_linking_op", object_id, f"Emitter object '{emitter_name}' not found", self._rev(), [], [], error=f"Emitter object '{emitter_name}' not found")

            target = bpy.data.objects.get(target_name) if target_name else None

            if action in ("link_receiver", "link_blocker"):
                is_receiver = (action == "link_receiver")
                coll = bpy.data.collections.get(collection_name) if collection_name else (emitter.light_linking.receiver_collection if is_receiver else emitter.light_linking.blocker_collection)
                if coll is None:
                    cname = collection_name or f"{emitter.name}_{'Receivers' if is_receiver else 'Blockers'}"
                    coll = bpy.data.collections.new(cname)
                    bpy.context.scene.collection.children.link(coll)
                if is_receiver:
                    emitter.light_linking.receiver_collection = coll
                else:
                    emitter.light_linking.blocker_collection = coll
                if target is not None and target.name not in coll.objects:
                    coll.objects.link(target)
                if target is not None and link_state in ("INCLUDE", "EXCLUDE") and hasattr(coll, "collection_objects"):
                    for obj_item, co in zip(coll.objects, coll.collection_objects):
                        if obj_item == target and hasattr(co, "light_linking") and hasattr(co.light_linking, "link_state"):
                            co.light_linking.link_state = link_state
                            break
                rev = self._rev(bump=True)
                return OpResult(True, "light_linking_op", emitter.name, f"Linked '{target.name if target else coll.name}' as {action}", rev, [emitter.name], [], extra_events=[{"type": "light_linking_state", "emitter": emitter.name, "action": action, "collection": coll.name, "target": target.name if target else "", "link_state": link_state}])

            elif action == "unlink":
                coll = bpy.data.collections.get(collection_name) if collection_name else None
                if coll is not None and target is not None and target.name in coll.objects:
                    coll.objects.unlink(target)
                if coll is not None:
                    if emitter.light_linking.receiver_collection == coll and target is None:
                        emitter.light_linking.receiver_collection = None
                    if emitter.light_linking.blocker_collection == coll and target is None:
                        emitter.light_linking.blocker_collection = None
                rev = self._rev(bump=True)
                return OpResult(True, "light_linking_op", emitter.name, "Unlinked light linking target", rev, [emitter.name], [])

            return OpResult(False, "light_linking_op", object_id, f"Unknown action: {action}", self._rev(), [], [], error=f"Unknown action: {action}")
        except Exception as e:
            return OpResult(False, "light_linking_op", object_id, f"Light linking error: {e}", self._rev(), [], [], error=str(e))
    
    def op_cycles_bake(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Headless-safe Cycles texture baking"""
        try:
            if self.engine is not None and not self.engine.is_sender_host(params):
                err_msg = "Only the session host can execute Cycles baking"
                return OpResult(False, "cycles_bake", object_id, err_msg, self._rev(), [], [], error=err_msg)

            scene = self._get_scene(object_id)
            bake_type = params.get("bake_type", "COMBINED")
            image_name = params.get("image_name", f"baked_{bake_type}")
            width = max(1, min(4096, int(params.get("width", 1024))))
            height = max(1, min(4096, int(params.get("height", 1024))))
            
            # Get active object
            if object_id not in bpy.data.objects:
                return OpResult(False, "cycles_bake", object_id, f"Object '{object_id}' not found", self._rev(), [], [], error=f"Object '{object_id}' not found")
            
            obj = bpy.data.objects[object_id]
            if obj.type != "MESH":
                err_msg = f"Cycles bake requires a MESH object, got '{obj.type}'"
                return OpResult(False, "cycles_bake", obj.name, err_msg, self._rev(), [], [], error=err_msg)
            
            # Ensure Cycles engine
            scene.render.engine = self.ENGINE_CYCLES
            
            # Deselect all, select target object inside temp_override
            with bpy.context.temp_override(
                scene=scene,
                object=obj,
                active_object=obj,
                selected_objects=[obj],
                selected_editable_objects=[obj],
            ):
                if bpy.ops.object.select_all.poll():
                    bpy.ops.object.select_all(action='DESELECT')
                else:
                    for o in scene.objects:
                        o.select_set(False)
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
            
            rev = self._rev(bump=True)
            bake_info = {
                "image_name": image_name,
                "bake_type": bake_type,
                "dimensions": [width, height],
            }
            return OpResult(
                True, "cycles_bake", obj.name, f"Baked {bake_type} to '{image_name}'",
                rev, [obj.name], [],
                data=bake_info,
                extra_events=[{"type": "bake_result", "object_id": obj.name, **bake_info}],
            )

        except Exception as e:
            return OpResult(False, "cycles_bake", object_id, f"Bake error: {e}", self._rev(), [], [], error=str(e))
    
    def op_freestyle_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Freestyle NPR line rendering with 39 modifiers"""
        try:
            scene = self._get_scene(object_id)
            action = params.get("action", "enable")
            
            if action == "enable":
                scene.render.use_freestyle = True
                return OpResult(ok=True, revision=self._rev(bump=True))
            
            elif action == "disable":
                scene.render.use_freestyle = False
                return OpResult(ok=True, revision=self._rev(bump=True))

            elif action == "toggle":
                scene.render.use_freestyle = bool(params["enabled"]) if "enabled" in params else (not bool(scene.render.use_freestyle))
                return OpResult(ok=True, revision=self._rev(bump=True), data={"use_freestyle": bool(scene.render.use_freestyle)})
            
            elif action == "lineset":
                layer_name = params.get("layer_name", "")
                if not layer_name:
                    return OpResult(ok=False, revision=self._rev(), error="layer_name required")
                
                view_layer = scene.view_layers.get(layer_name)
                if not view_layer:
                    return OpResult(ok=False, revision=self._rev(), error=f"Layer '{layer_name}' not found")
                
                lineset_action = params.get("lineset_action", "add")
                lineset_name = params.get("lineset_name", "")
                
                if lineset_action == "add":
                    lineset = view_layer.freestyle_settings.linesets.new(name=lineset_name)
                    return OpResult(ok=True, revision=self._rev(bump=True), data={"lineset": lineset.name})
                
                elif lineset_action == "remove":
                    for lineset in view_layer.freestyle_settings.linesets:
                        if lineset.name == lineset_name:
                            view_layer.freestyle_settings.linesets.remove(lineset)
                            return OpResult(ok=True, revision=self._rev(bump=True))
                    return OpResult(ok=False, revision=self._rev(), error=f"Lineset '{lineset_name}' not found")
                
                elif lineset_action == "set_props":
                    for lineset in view_layer.freestyle_settings.linesets:
                        if lineset.name == lineset_name:
                            props = params.get("props", {})
                            for prop, value in props.items():
                                if hasattr(lineset, prop):
                                    setattr(lineset, prop, value)
                            return OpResult(ok=True, revision=self._rev(bump=True))
                    return OpResult(ok=False, revision=self._rev(), error=f"Lineset '{lineset_name}' not found")
            
            elif action == "modifier":
                modifier_type = params.get("modifier_type", "ALPHA")  # ALPHA, COLOR, GEOMETRY, THICKNESS
                modifier_action = params.get("modifier_action", "add")
                modifier_name = params.get("modifier_name", "")
                layer_name = params.get("layer_name", "")
                lineset_name = str(params.get("lineset_name", "")).strip()
                
                if not layer_name:
                    return OpResult(ok=False, revision=self._rev(), error="layer_name required")
                
                view_layer = scene.view_layers.get(layer_name)
                if not view_layer:
                    return OpResult(ok=False, revision=self._rev(), error=f"Layer '{layer_name}' not found")
                
                linesets = view_layer.freestyle_settings.linesets
                active_ls = linesets.get(lineset_name) if lineset_name else linesets.active
                if active_ls is None or active_ls.linestyle is None:
                    return OpResult(ok=False, revision=self._rev(), error=f"No active freestyle lineset on layer '{layer_name}'")
                
                # Get appropriate modifier list
                if modifier_type == "ALPHA":
                    modifiers = active_ls.linestyle.alpha_modifiers
                elif modifier_type == "COLOR":
                    modifiers = active_ls.linestyle.color_modifiers
                elif modifier_type == "GEOMETRY":
                    modifiers = active_ls.linestyle.geometry_modifiers
                elif modifier_type == "THICKNESS":
                    modifiers = active_ls.linestyle.thickness_modifiers
                else:
                    return OpResult(ok=False, revision=self._rev(), error=f"Unknown modifier type: {modifier_type}")
                
                if modifier_action == "add":
                    mod_type = str(params.get("mod_type") or params.get("type") or modifier_name or "").upper()
                    mod_label = str(params.get("name") or modifier_name or mod_type or "Modifier")
                    if not mod_type:
                        return OpResult(ok=False, revision=self._rev(), error="modifier_name or type required")
                    modifier = modifiers.new(name=mod_label, type=mod_type)
                    return OpResult(ok=True, revision=self._rev(bump=True), data={"modifier": modifier.name})
                
                elif modifier_action == "remove":
                    for modifier in modifiers:
                        if modifier.name == modifier_name:
                            modifiers.remove(modifier)
                            return OpResult(ok=True, revision=self._rev(bump=True))
                    return OpResult(ok=False, revision=self._rev(), error=f"Modifier '{modifier_name}' not found")
                
                elif modifier_action == "update":
                    for modifier in modifiers:
                        if modifier.name == modifier_name:
                            props = params.get("props", {})
                            for prop, value in props.items():
                                if hasattr(modifier, prop):
                                    setattr(modifier, prop, value)
                            return OpResult(ok=True, revision=self._rev(bump=True))
                    return OpResult(ok=False, revision=self._rev(), error=f"Modifier '{modifier_name}' not found")
            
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
                
                return OpResult(ok=True, revision=self._rev(), data=freestyle_state)
            
            return OpResult(ok=False, revision=self._rev(), error=f"Unknown action: {action}")
            
        except Exception as e:
            return OpResult(ok=False, revision=self._rev(), error=f"Freestyle error: {str(e)}")
