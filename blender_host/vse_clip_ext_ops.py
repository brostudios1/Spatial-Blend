import bpy
import base64
import tempfile
from mesh_ops import OpResult

class VSEClipExtOpsHandler:
    def __init__(self, engine):
        self.engine = engine
        
    def _get_strip(self, strip_name):
        """Helper to get strip by name from active sequence editor (Blender 5.3 strips + 4.x fallback)."""
        sed = bpy.context.scene.sequence_editor
        if not sed:
            return None
        strips = getattr(sed, "strips", None) or getattr(sed, "sequences", None)
        if not strips:
            return None
        if strip_name:
            return strips.get(strip_name)
        return strips[0] if len(strips) else None
    
    def op_vse_ext(self, object_id, params):
        op = params.get("action") or params.get("op") or ""
        dirty = False
        extra_events = []
        
        try:
            if op == "add_strip_full":
                strip_type = params.get("type", "IMAGE")
                filepath = params.get("filepath", "")
                channel = params.get("channel", 1)
                frame_start = params.get("frame_start", 1)
                length = params.get("length", 25)
                
                if not bpy.context.scene.sequence_editor:
                    bpy.context.scene.sequence_editor_create()
                
                seq_editor = bpy.context.scene.sequence_editor
                
                if strip_type == "SOUND":
                    strip = seq_editor.sequences.new_sound(
                        name="SoundStrip",
                        filepath=filepath,
                        channel=channel,
                        frame_start=frame_start
                    )
                elif strip_type in ["CROSS", "GAMMA_CROSS", "WIPE"]:
                    strip1 = self._get_strip(params.get("strip1", ""))
                    strip2 = self._get_strip(params.get("strip2", ""))
                    if strip1 and strip2:
                        strip = seq_editor.sequences.new_effect(
                            name=f"{strip_type}Transition",
                            type=strip_type,
                            channel=channel,
                            frame_start=frame_start,
                            frame_end=frame_start + length,
                            seq1=strip1,
                            seq2=strip2
                        )
                elif strip_type in ["GAUSSIAN_BLUR", "COLORMIX", "GLOW"]:
                    strip = seq_editor.sequences.new_effect(
                        name=f"{strip_type}Effect",
                        type=strip_type,
                        channel=channel,
                        frame_start=frame_start,
                        frame_end=frame_start + length
                    )
                else:  # IMAGE, SCENE, etc.
                    strip = seq_editor.sequences.new_scene(
                        name="SceneStrip",
                        scene=bpy.data.scenes[0],
                        channel=channel,
                        frame_start=frame_start
                    )
                
                dirty = True
                
            elif op == "blade_split":
                strip = self._get_strip(params.get("strip_name", ""))
                frame = params.get("frame", 1)
                if strip:
                    bpy.ops.sequencer.split(
                        frame=frame,
                        channel=strip.channel,
                        type='SOFT'
                    )
                    dirty = True
                    
            elif op == "set_strip_props":
                strip = self._get_strip(params.get("strip_name", ""))
                if strip:
                    if "opacity" in params:
                        strip.blend_alpha = params["opacity"]
                    if "blend_type" in params:
                        strip.blend_type = params["blend_type"]
                    if "mute" in params:
                        strip.mute = params["mute"]
                    if "volume" in params and hasattr(strip, "volume"):
                        strip.volume = params["volume"]
                    dirty = True
                    
            elif op.startswith("add_strip_modifier"):
                strip = self._get_strip(params.get("strip_name", ""))
                mod_type = str(params.get("mod_type") or params.get("modifier_type") or "COLOR_BALANCE").upper()
                if strip:
                    strip.modifiers.new(name=mod_type, type=mod_type)
                    dirty = True
                    
            elif op == "render_vse_preview":
                frame = params.get("frame", bpy.context.scene.frame_current)
                bpy.context.scene.frame_set(frame)
                
                with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
                    bpy.ops.render.render()
                    bpy.data.images["Render Result"].save_render(tmp.name)
                    
                    with open(tmp.name, "rb") as f:
                        jpeg_data = base64.b64encode(f.read()).decode('utf-8')
                
                extra_events.append({
                    "type": "vse_preview",
                    "frame": frame,
                    "jpeg_base64": jpeg_data
                })
                
            return OpResult(
                ok=True,
                op=op,
                object_id=object_id,
                message=f"VSE op {op} completed",
                revision=self.engine.revision,
                dirty_objects=[],
                extra_events=extra_events
            )
            
        except Exception as e:
            return OpResult(
                ok=False,
                op=op,
                object_id=object_id,
                message=str(e),
                revision=self.engine.revision,
                dirty_objects=False
            )
    
    def op_clip_ext(self, object_id, params):
        op = params.get("op", "")
        
        try:
            if op == "get_clip_frame":
                clip_name = params.get("clip_name", "")
                frame = params.get("frame", 1)
                
                clip = bpy.data.movieclips.get(clip_name)
                if clip:
                    with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
                        bpy.context.scene.frame_set(frame)
                        clip.save_frame(tmp.name, frame)
                        
                        with open(tmp.name, "rb") as f:
                            jpeg_data = base64.b64encode(f.read()).decode('utf-8')
                    
                    return OpResult(
                        ok=True,
                        op=op,
                        object_id=object_id,
                        message="Clip frame rendered",
                        revision=self.engine.revision,
                        dirty_objects=False,
                        extra_events=[{
                            "type": "clip_preview",
                            "clip": clip_name,
                            "frame": frame,
                            "jpeg_base64": jpeg_data
                        }]
                    )
                    
            elif op == "set_camera_intrinsics":
                clip = bpy.data.movieclips.get(params.get("clip_name", ""))
                if clip:
                    clip.tracking.camera.focal_length = params.get("focal_length", 35.0)
                    clip.tracking.camera.sensor_width = params.get("sensor_width", 36.0)
                    return OpResult(
                        ok=True,
                        op=op,
                        object_id=object_id,
                        message="Camera intrinsics set",
                        revision=self.engine.revision,
                        dirty_objects=True
                    )
                    
            elif op == "track_markers":
                clip = bpy.data.movieclips.get(params.get("clip_name", ""))
                if clip:
                    bpy.context.area.type = 'CLIP_EDITOR'
                    bpy.ops.clip.track_markers(forward=True)
                    return OpResult(
                        ok=True,
                        op=op,
                        object_id=object_id,
                        message="Markers tracked",
                        revision=self.engine.revision,
                        dirty_objects=True
                    )
                    
            return OpResult(
                ok=False,
                op=op,
                object_id=object_id,
                message=f"Unsupported clip op: {op}",
                revision=self.engine.revision,
                dirty_objects=False
            )
            
        except Exception as e:
            return OpResult(
                ok=False,
                op=op,
                object_id=object_id,
                message=str(e),
                revision=self.engine.revision,
                dirty_objects=False
            )
    
    def op_mask_op(self, object_id, params):
        op = str(params.get("action") or params.get("op") or "")
        
        try:
            if op == "create_mask":
                mask_name = str(params.get("mask_name") or params.get("name") or "NewMask")
                mask = bpy.data.masks.new(name=mask_name)
                return OpResult(
                    ok=True,
                    op=op,
                    object_id=object_id,
                    message=f"Mask {mask.name} created",
                    revision=self.engine.revision,
                    dirty_objects=[],
                )
                
            elif op == "list_masks":
                masks = [{"name": m.name} for m in bpy.data.masks]
                return OpResult(
                    ok=True,
                    op=op,
                    object_id=object_id,
                    message=f"Found {len(masks)} masks",
                    revision=self.engine.revision,
                    dirty_objects=[],
                    extra_events=[{
                        "type": "mask_list",
                        "masks": masks
                    }]
                )
                
            elif op == "add_shape":
                mask = bpy.data.masks.get(str(params.get("mask_name") or params.get("name") or ""))
                shape_type = str(params.get("shape") or params.get("shape_type") or "CIRCLE").upper()
                if mask:
                    layer = mask.layers[0] if len(mask.layers) > 0 else mask.layers.new(name="Layer")
                    sp = layer.splines.new()
                    sp.use_cyclic = True
                    coords = [(0.3, 0.3), (0.7, 0.3), (0.7, 0.7), (0.3, 0.7)] if shape_type == "SQUARE" else [(0.5, 0.75), (0.75, 0.5), (0.5, 0.25), (0.25, 0.5)]
                    sp.points.add(len(coords) - len(sp.points))
                    for i, (cx, cy) in enumerate(coords):
                        sp.points[i].co = (cx, cy)
                        if shape_type == "CIRCLE":
                            sp.points[i].handle_type = 'AUTO'
                    return OpResult(
                        ok=True,
                        op=op,
                        object_id=object_id,
                        message=f"{shape_type} shape added to {mask.name}",
                        revision=self.engine.revision,
                        dirty_objects=[],
                    )
                    
            return OpResult(
                ok=False,
                op=op,
                object_id=object_id,
                message=f"Unsupported mask op: {op}",
                revision=self.engine.revision,
                dirty_objects=False
            )
            
        except Exception as e:
            return OpResult(
                ok=False,
                op=op,
                object_id=object_id,
                message=str(e),
                revision=self.engine.revision,
                dirty_objects=False
            )
