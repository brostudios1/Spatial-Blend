"""
blender_host/anim_rig_ext_ops.py
Blender 5.3 Animation & Rigging Extension Operations
"""
import bpy
from mathutils import Vector, Quaternion
from mesh_ops import OpResult

class AnimRigExtOpsHandler:
    def __init__(self, engine=None):
        self.engine = engine

    """Handler for Blender 5.3 animation and rigging operations"""
    
    def op_armature_ext(self, object_id, params):
        """Armature extension operations"""
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'ARMATURE':
            return OpResult.error(f"Armature object {object_id} not found")
        
        arm = obj.data
        op_type = params.get("op")
        
        if op_type == "bbone_settings":
            bone = arm.edit_bones.get(params["bone_name"]) if obj.mode == 'EDIT' else arm.bones.get(params["bone_name"])
            if not bone:
                return OpResult.error(f"Bone {params['bone_name']} not found")
            
            if "bbone_segments" in params:
                bone.bbone_segments = params["bbone_segments"]
            if "bbone_easein" in params:
                bone.bbone_easein = params["bbone_easein"]
            if "bbone_easeout" in params:
                bone.bbone_easeout = params["bbone_easeout"]
            if "bbone_curveinx" in params:
                bone.bbone_curveinx = params["bbone_curveinx"]
            if "bbone_curveoutx" in params:
                bone.bbone_curveoutx = params["bbone_curveoutx"]
            if "bbone_handle_type_start" in params:
                bone.bbone_handle_type_start = params["bbone_handle_type_start"]
            if "bbone_handle_type_end" in params:
                bone.bbone_handle_type_end = params["bbone_handle_type_end"]
            return OpResult.success()
        
        elif op_type == "bone_collection":
            coll_op = params.get("coll_op")
            coll_name = params.get("coll_name")
            
            if coll_op == "new":
                coll = arm.collections.new(name=coll_name)
                return OpResult.success(data={"collection_id": coll.name})
            
            coll = arm.collections.get(coll_name)
            if not coll:
                return OpResult.error(f"Collection {coll_name} not found")
            
            bone_name = params.get("bone_name")
            bone = arm.bones.get(bone_name)
            
            if coll_op == "assign":
                if bone:
                    coll.assign(bone)
                    return OpResult.success()
            elif coll_op == "unassign":
                if bone:
                    coll.unassign(bone)
                    return OpResult.success()
            elif coll_op == "is_visible":
                return OpResult.success(data={"is_visible": coll.is_visible})
            elif coll_op == "is_solo":
                return OpResult.success(data={"is_solo": coll.is_solo})
            
        elif op_type == "bone_edit":
            if obj.mode != 'EDIT':
                return OpResult.error("Must be in edit mode")
            
            edit_op = params.get("edit_op")
            if edit_op == "fill_between_joints":
                bpy.ops.armature.fill_between_joints()
            elif edit_op == "switch_direction":
                bpy.ops.armature.switch_direction()
            elif edit_op == "split_bones":
                bpy.ops.armature.split()
            elif edit_op == "separate_bones":
                bpy.ops.armature.separate()
            elif edit_op == "auto_name_lr":
                bpy.ops.armature.autoside_names(type='XAXIS')
            elif edit_op == "flip_names":
                bpy.ops.armature.flip_names()
            return OpResult.success()
        
        elif op_type == "bone_envelope":
            bone = arm.bones.get(params["bone_name"])
            if not bone:
                return OpResult.error(f"Bone {params['bone_name']} not found")
            
            if "envelope_distance" in params:
                bone.envelope_distance = params["envelope_distance"]
            if "envelope_weight" in params:
                bone.envelope_weight = params["envelope_weight"]
            if "head_radius" in params:
                bone.head_radius = params["head_radius"]
            if "tail_radius" in params:
                bone.tail_radius = params["tail_radius"]
            return OpResult.success()
        
        elif op_type == "ik_limits":
            bone = arm.bones.get(params["bone_name"])
            if not bone:
                return OpResult.error(f"Bone {params['bone_name']} not found")
            
            for axis in ['x', 'y', 'z']:
                use_key = f"use_ik_limit_{axis}"
                if use_key in params:
                    setattr(bone, use_key, params[use_key])
                
                min_key = f"ik_min_{axis}"
                max_key = f"ik_max_{axis}"
                stiffness_key = f"ik_stiffness_{axis}"
                
                if min_key in params:
                    setattr(bone, min_key, params[min_key])
                if max_key in params:
                    setattr(bone, max_key, params[max_key])
                if stiffness_key in params:
                    setattr(bone, stiffness_key, params[stiffness_key])
            return OpResult.success()
        
        elif op_type == "custom_shape":
            bone = arm.bones.get(params["bone_name"])
            if not bone:
                return OpResult.error(f"Bone {params['bone_name']} not found")
            
            shape_obj = bpy.data.objects.get(params["shape_object_id"]) if params.get("shape_object_id") else None
            bone.custom_shape = shape_obj
            return OpResult.success()
        
        return OpResult.error(f"Unknown armature operation: {op_type}")
    
    def op_pose_ext(self, object_id, params):
        """Pose extension operations"""
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'ARMATURE':
            return OpResult.error(f"Armature object {object_id} not found")
        
        op_type = params.get("op")
        
        if op_type == "create_pose_asset":
            pose_name = params.get("pose_name", "New Pose")
            bpy.ops.poselib.create_pose_asset(pose_name=pose_name)
            return OpResult.success()
        
        elif op_type == "apply_pose_asset":
            pose_index = params.get("pose_index", 0)
            bpy.ops.poselib.apply_pose_asset(pose_index=pose_index)
            return OpResult.success()
        
        elif op_type == "breakdowner":
            factor = params.get("factor", 0.5)
            bpy.ops.pose.breakdown(factor=factor)
            return OpResult.success()
        
        elif op_type == "push_pose":
            bpy.ops.pose.push()
            return OpResult.success()
        
        elif op_type == "relax_pose":
            bpy.ops.pose.relax()
            return OpResult.success()
        
        elif op_type == "blend_to_neighbor":
            factor = params.get("factor", 0.5)
            bpy.ops.pose.blend_to_neighbor(factor=factor)
            return OpResult.success()
        
        elif op_type == "propagate_pose":
            bpy.ops.pose.propagate()
            return OpResult.success()
        
        elif op_type == "flip_quats":
            bpy.ops.pose.quaternions_flip()
            return OpResult.success()
        
        elif op_type == "bake_action":
            frame_start = params.get("frame_start", 1)
            frame_end = params.get("frame_end", 250)
            bpy.ops.nla.bake(frame_start=frame_start, frame_end=frame_end, only_selected=False)
            return OpResult.success()
        
        elif op_type == "copy_world_transform":
            bpy.ops.pose.copy_world_transform()
            return OpResult.success()
        
        elif op_type == "paste_world_transform":
            bpy.ops.pose.paste_world_transform()
            return OpResult.success()
        
        return OpResult.error(f"Unknown pose operation: {op_type}")
    
    def op_timeline_markers_keysets(self, object_id, params):
        """Timeline markers and keying sets operations"""
        scene = bpy.context.scene
        raw_op = params.get("op") or params.get("action") or ""
        alias = {
            "add": "marker_add",
            "rename": "marker_rename",
            "delete": "marker_delete",
            "remove": "marker_delete",
            "move": "marker_move",
            "bind_camera": "marker_bind_camera",
            "list": "keyingset_list",
        }
        op_type = alias.get(raw_op, raw_op)
        
        if op_type == "marker_add":
            frame = int(params.get("frame", scene.frame_current))
            name = str(params.get("name", "Marker"))
            marker = scene.timeline_markers.new(name=name, frame=frame)
            return OpResult(True, "timeline_markers_keysets", object_id, f"Marker '{marker.name}' added at {frame}", data={"marker_name": marker.name})
        
        elif op_type == "marker_rename":
            marker = scene.timeline_markers.get(params.get("marker_name", ""))
            if not marker:
                return OpResult(False, "timeline_markers_keysets", object_id, f"Marker {params.get('marker_name')} not found")
            marker.name = params.get("new_name", marker.name)
            return OpResult(True, "timeline_markers_keysets", object_id, f"Marker renamed to '{marker.name}'")
        
        elif op_type == "marker_delete":
            marker = scene.timeline_markers.get(params.get("marker_name", ""))
            if not marker:
                return OpResult(False, "timeline_markers_keysets", object_id, f"Marker {params.get('marker_name')} not found")
            scene.timeline_markers.remove(marker)
            return OpResult(True, "timeline_markers_keysets", object_id, "Marker deleted")
        
        elif op_type == "marker_move":
            marker = scene.timeline_markers.get(params.get("marker_name", ""))
            if not marker:
                return OpResult(False, "timeline_markers_keysets", object_id, f"Marker {params.get('marker_name')} not found")
            marker.frame = int(params.get("frame", marker.frame))
            return OpResult(True, "timeline_markers_keysets", object_id, f"Marker moved to {marker.frame}")
        
        elif op_type == "marker_bind_camera":
            marker = scene.timeline_markers.get(params.get("marker_name", ""))
            camera = bpy.data.objects.get(params.get("camera_id", ""))
            if not marker:
                return OpResult(False, "timeline_markers_keysets", object_id, f"Marker {params.get('marker_name')} not found")
            if not camera or camera.type != 'CAMERA':
                return OpResult(False, "timeline_markers_keysets", object_id, f"Camera {params.get('camera_id')} not found")
            marker.camera = camera
            return OpResult(True, "timeline_markers_keysets", object_id, f"Marker bound to {camera.name}")
        
        elif op_type == "keyingset_list":
            sets = [{"name": ks.name, "id": ks.name} for ks in scene.keying_sets]
            return OpResult(True, "timeline_markers_keysets", object_id, f"{len(sets)} keying sets", data={"keying_sets": sets})
        
        elif op_type == "keyingset_set_active":
            ks = scene.keying_sets.get(params.get("keyingset_name", ""))
            if not ks:
                return OpResult(False, "timeline_markers_keysets", object_id, f"Keying set {params.get('keyingset_name')} not found")
            scene.keying_sets.active = ks
            return OpResult(True, "timeline_markers_keysets", object_id, f"Active keying set: {ks.name}")
        
        elif op_type == "keyingset_add_custom":
            ks = scene.keying_sets.new(name=params.get("name", "KeyingSet"), idname=params.get("idname", ""))
            return OpResult(True, "timeline_markers_keysets", object_id, f"Keying set '{ks.name}' added", data={"keyingset_name": ks.name})
        
        return OpResult(False, "timeline_markers_keysets", object_id, f"Unknown timeline/keyingset operation: {op_type}")
    
    def _resolve_action_and_fcurve(self, object_id, params):
        """Resolve an Action (by action name OR object name) and matching FCurve in Blender 5.3 Slotted Actions."""
        action = bpy.data.actions.get(object_id)
        if not action:
            obj = bpy.data.objects.get(object_id)
            if obj and getattr(obj, "animation_data", None) and obj.animation_data.action:
                action = obj.animation_data.action
        if not action:
            return None, None, f"Action or animated object '{object_id}' not found"
        fcurves = []
        if getattr(action, "layers", None):
            for layer in action.layers:
                for strip in getattr(layer, "strips", ()):
                    for cb in getattr(strip, "channelbags", ()):
                        fcurves.extend(list(getattr(cb, "fcurves", ())))
        elif hasattr(action, "fcurves"):
            fcurves = list(action.fcurves)
        if not fcurves:
            return action, None, "No F-curves in action"
        data_path = params.get("data_path")
        array_index = params.get("array_index")
        if data_path is not None:
            for fc in fcurves:
                if fc.data_path == data_path and (array_index is None or int(fc.array_index) == int(array_index)):
                    return action, fc, ""
            return action, None, f"F-curve '{data_path}[{array_index}]' not found"
        fcurve_index = int(params.get("fcurve_index", 0))
        if 0 <= fcurve_index < len(fcurves):
            return action, fcurves[fcurve_index], ""
        return action, None, f"F-curve index {fcurve_index} out of range"

    def op_fmodifier_op(self, object_id, params):
        """F-curve modifier operations (supports all 8 FModifiers incl. ENVELOPE)."""
        action, fcurve, err = self._resolve_action_and_fcurve(object_id, params)
        if err or fcurve is None:
            return OpResult(False, "fmodifier_op", object_id, err or "F-curve not found")
        
        op_type = params.get("action") or params.get("op") or "list"
        
        if op_type == "list":
            modifiers = []
            for mod in fcurve.modifiers:
                mod_data = {"type": mod.type, "name": getattr(mod, "name", mod.type), "mute": bool(mod.mute)}
                if mod.type == 'ENVELOPE':
                    mod_data.update({
                        "reference_value": float(mod.reference_value),
                        "default_min": float(mod.default_min),
                        "default_max": float(mod.default_max),
                        "points": [(float(p.frame), float(p.min), float(p.max)) for p in mod.control_points] if hasattr(mod, "control_points") else [],
                    })
                modifiers.append(mod_data)
            return OpResult(True, "fmodifier_op", object_id, f"{len(modifiers)} F-modifiers", data={"modifiers": modifiers})
        
        elif op_type == "add":
            mod_type = str(params.get("type") or params.get("mod_type") or "").upper()
            if mod_type not in ('GENERATOR', 'FNGENERATOR', 'ENVELOPE', 'CYCLES', 'NOISE', 'LIMITS', 'STEPPED', 'SMOOTH'):
                return OpResult(False, "fmodifier_op", object_id, f"Invalid modifier type: {mod_type}")
            
            mod = fcurve.modifiers.new(type=mod_type)
            return OpResult(True, "fmodifier_op", object_id, f"Added F-modifier {mod_type}", data={"modifier_type": mod.type})
        
        elif op_type == "remove":
            mod_idx = params.get("modifier_index")
            mod_type = params.get("type") or params.get("mod_type")
            mod = None
            if mod_idx is not None and 0 <= int(mod_idx) < len(fcurve.modifiers):
                mod = fcurve.modifiers[int(mod_idx)]
            elif mod_type:
                mod = next((m for m in fcurve.modifiers if m.type == str(mod_type).upper()), None)
            elif len(fcurve.modifiers) > 0:
                mod = fcurve.modifiers[-1]
            if not mod:
                return OpResult(False, "fmodifier_op", object_id, "Modifier not found")
            fcurve.modifiers.remove(mod)
            return OpResult(True, "fmodifier_op", object_id, "F-modifier removed")
        
        elif op_type == "update":
            mod_idx = params.get("modifier_index")
            mod = fcurve.modifiers[int(mod_idx)] if (mod_idx is not None and 0 <= int(mod_idx) < len(fcurve.modifiers)) else (fcurve.modifiers[-1] if len(fcurve.modifiers) else None)
            if not mod:
                return OpResult(False, "fmodifier_op", object_id, "Modifier not found")
            if mod.type == 'ENVELOPE':
                if "reference_value" in params:
                    mod.reference_value = float(params["reference_value"])
                if "default_min" in params:
                    mod.default_min = float(params["default_min"])
                if "default_max" in params:
                    mod.default_max = float(params["default_max"])
            return OpResult(True, "fmodifier_op", object_id, f"Updated F-modifier {mod.type}")
        
        elif op_type == "add_envelope_point":
            mod = next((m for m in fcurve.modifiers if m.type == 'ENVELOPE'), None)
            if not mod:
                return OpResult(False, "fmodifier_op", object_id, "ENVELOPE modifier not found on F-curve")
            frame = float(params.get("frame", 0.0))
            min_val = float(params.get("min", -1.0))
            max_val = float(params.get("max", 1.0))
            pts = getattr(mod, "control_points", None)
            if pts is None:
                pts = getattr(mod, "points", None)
            point = pts.add(frame)
            point.min = min_val
            point.max = max_val
            return OpResult(True, "fmodifier_op", object_id, f"Envelope point added at frame {frame}")
        
        elif op_type == "remove_envelope_point":
            mod = next((m for m in fcurve.modifiers if m.type == 'ENVELOPE'), None)
            if not mod:
                return OpResult(False, "fmodifier_op", object_id, "ENVELOPE modifier not found")
            pts = getattr(mod, "control_points", None) or getattr(mod, "points", None)
            index = int(params.get("point_index", 0))
            if 0 <= index < len(pts):
                pts.remove(pts[index])
                return OpResult(True, "fmodifier_op", object_id, "Envelope point removed")
            return OpResult(False, "fmodifier_op", object_id, f"Point index {index} out of range")
        
        return OpResult(False, "fmodifier_op", object_id, f"Unknown fmodifier operation: {op_type}")
    
    def op_fcurve_channel_op(self, object_id, params):
        """F-curve channel operations"""
        action = bpy.data.actions.get(object_id)
        if not action:
            return OpResult.error(f"Action {object_id} not found")
        
        op_type = params.get("op")
        fcurve_index = params.get("fcurve_index", 0)
        
        if action.layers:
            strips = action.layers[0].strips
            if strips:
                channelbags = strips[0].channelbags
                if channelbags and fcurve_index < len(channelbags[0].fcurves):
                    fcurve = channelbags[0].fcurves[fcurve_index]
                else:
                    return OpResult.error("F-curve not found")
            else:
                return OpResult.error("No strips in action layer")
        else:
            return OpResult.error("No layers in action")
        
        if op_type == "extrapolation":
            extrap_type = params.get("extrapolation")
            if extrap_type in ['CONSTANT', 'LINEAR', 'MAKE_CYCLIC', 'CLEAR_CYCLIC']:
                fcurve.extrapolation = extrap_type
                return OpResult.success()
            return OpResult.error(f"Invalid extrapolation type: {extrap_type}")
        
        elif op_type == "bake":
            frame_start = params.get("frame_start", 1)
            frame_end = params.get("frame_end", 250)
            step = params.get("step", 1)
            bpy.ops.graph.bake(fcurve=fcurve, frame_start=frame_start, frame_end=frame_end, step=step)
            return OpResult.success()
        
        elif op_type == "sample":
            bpy.ops.graph.sample(fcurve=fcurve)
            return OpResult.success()
        
        elif op_type == "smooth":
            bpy.ops.graph.smooth(fcurve=fcurve)
            return OpResult.success()
        
        elif op_type == "clean":
            threshold = params.get("threshold", 0.001)
            bpy.ops.graph.clean(fcurve=fcurve, threshold=threshold)
            return OpResult.success()
        
        elif op_type == "handle_type":
            handle_type = params.get("handle_type")
            if handle_type in ['FREE', 'ALIGNED', 'VECTOR', 'AUTO', 'AUTO_CLAMPED']:
                bpy.ops.graph.handle_type(fcurve=fcurve, type=handle_type)
                return OpResult.success()
            return OpResult.error(f"Invalid handle type: {handle_type}")
        
        elif op_type == "mute":
            fcurve.mute = params.get("mute", True)
            return OpResult.success()
        
        return OpResult.error(f"Unknown fcurve operation: {op_type}")
    
    def op_driver_variables_op(self, object_id, params):
        """Driver variables operations"""
        obj = bpy.data.objects.get(object_id)
        if not obj:
            return OpResult.error(f"Object {object_id} not found")
        
        op_type = params.get("op")
        data_path = params.get("data_path")
        index = params.get("index", -1)
        
        if not data_path:
            return OpResult.error("data_path parameter required")
        
        driver = obj.driver_add(data_path, index).driver
        if not driver:
            return OpResult.error(f"No driver found at {data_path}[{index}]")
        
        if op_type == "add_var":
            var_name = params.get("var_name", "var")
            var_type = params.get("var_type", "SINGLE_PROP")
            var = driver.variables.new()
            var.name = var_name
            var.type = var_type
            return OpResult.success(data={"variable_name": var.name})
        
        elif op_type == "update_var":
            var_name = params.get("var_name")
            var = driver.variables.get(var_name)
            if not var:
                return OpResult.error(f"Variable {var_name} not found")
            
            if "target_id" in params:
                var.targets[0].id = bpy.data.objects.get(params["target_id"])
            if "data_path" in params:
                var.targets[0].data_path = params["data_path"]
            if "transform_type" in params and var.type == 'TRANSFORMS':
                var.targets[0].transform_type = params["transform_type"]
            return OpResult.success()
        
        elif op_type == "remove_var":
            var_name = params.get("var_name")
            var = driver.variables.get(var_name)
            if not var:
                return OpResult.error(f"Variable {var_name} not found")
            driver.variables.remove(var)
            return OpResult.success()
        
        elif op_type == "set_type":
            var_name = params.get("var_name")
            var = driver.variables.get(var_name)
            if not var:
                return OpResult.error(f"Variable {var_name} not found")
            
            var_type = params.get("var_type")
            if var_type in ['SINGLE_PROP', 'TRANSFORMS', 'ROTATION_DIFF', 'LOC_DIFF']:
                var.type = var_type
                return OpResult.success()
            return OpResult.error(f"Invalid variable type: {var_type}")
        
        elif op_type == "update_dependencies":
            bpy.ops.driver.update_dependencies()
            return OpResult.success()
        
        elif op_type == "get_state":
            variables = []
            for var in driver.variables:
                var_data = {
                    "name": var.name,
                    "type": var.type,
                    "targets": []
                }
                for target in var.targets:
                    target_data = {
                        "id": target.id.name if target.id else None,
                        "data_path": target.data_path,
                        "transform_type": target.transform_type if var.type == 'TRANSFORMS' else None
                    }
                    var_data["targets"].append(target_data)
                variables.append(var_data)
            
            return OpResult.success(data={
                "driver_state": {
                    "expression": driver.expression,
                    "variables": variables
                }
            })
        
        return OpResult.error(f"Unknown driver operation: {op_type}")
