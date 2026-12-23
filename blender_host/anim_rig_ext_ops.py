"""
blender_host/anim_rig_ext_ops.py
Blender 5.3 Animation & Rigging Extension Operations
"""
import bpy
from mathutils import Vector, Quaternion
from mesh_ops import OpResult

class AnimRigExtOpsHandler:
    """Handler for Blender 5.3 animation and rigging operations."""

    def __init__(self, engine=None):
        self.engine = engine
        self._world_pose_clipboard = {}

    def _rev(self, bump=False):
        if self.engine is not None:
            if bump:
                self.engine.revision += 1
            return self.engine.revision
        return 0

    def _ok(self, op, object_id, msg="OK", data=None, dirty=False, extra_events=None):
        rev = self._rev(bump=dirty)
        dirty_list = [object_id] if (dirty and object_id) else []
        return OpResult(
            True, op, object_id, msg, rev,
            dirty_objects=dirty_list,
            extra_events=list(extra_events) if extra_events else [],
            data=data,
        )

    def _err(self, op, object_id, msg):
        return OpResult(False, op, object_id, msg, self._rev(bump=False), error=msg)

    @staticmethod
    def _iter_action_fcurves(action):
        fcurves = []
        if action is None:
            return fcurves
        if getattr(action, "layers", None):
            for layer in action.layers:
                for strip in getattr(layer, "strips", ()):
                    for cb in getattr(strip, "channelbags", ()):
                        fcurves.extend(list(getattr(cb, "fcurves", ())))
        elif hasattr(action, "fcurves"):
            fcurves.extend(list(action.fcurves))
        return fcurves

    def op_armature_ext(self, object_id, params):
        """Armature extension operations."""
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'ARMATURE':
            return self._err("armature_ext", object_id, f"Armature object {object_id} not found")

        arm = obj.data
        op_type = params.get("op") or params.get("action")

        if op_type == "bbone_settings":
            bname = params.get("bone_name", "")
            bone = arm.edit_bones.get(bname) if obj.mode == 'EDIT' else arm.bones.get(bname)
            if not bone:
                return self._err("armature_ext", object_id, f"Bone {bname} not found")
            for key in (
                "bbone_segments", "bbone_easein", "bbone_easeout",
                "bbone_curveinx", "bbone_curveoutx",
                "bbone_handle_type_start", "bbone_handle_type_end",
            ):
                if key in params:
                    setattr(bone, key, params[key])
            return self._ok("armature_ext", object_id, "B-bone settings updated", dirty=True)

        elif op_type == "bone_collection":
            coll_op = params.get("coll_op", "list")
            coll_name = params.get("coll_name", "")

            if coll_op == "new":
                coll = arm.collections.new(name=coll_name or "Collection")
                items = [{"name": c.name, "is_visible": bool(c.is_visible), "is_solo": bool(c.is_solo)} for c in arm.collections]
                return self._ok(
                    "armature_ext", object_id, f"Collection '{coll.name}' created",
                    data={"collection_id": coll.name, "collections": items}, dirty=True,
                    extra_events=[{"type": "bone_collections_state", "object_id": object_id, "collections": items}],
                )

            if coll_op == "list":
                items = [{"name": c.name, "is_visible": bool(c.is_visible), "is_solo": bool(c.is_solo)} for c in arm.collections]
                return self._ok(
                    "armature_ext", object_id, f"{len(items)} collections",
                    data={"collections": items},
                    extra_events=[{"type": "bone_collections_state", "object_id": object_id, "collections": items}],
                )

            coll = arm.collections.get(coll_name)
            if not coll:
                return self._err("armature_ext", object_id, f"Collection {coll_name} not found")

            bone_name = params.get("bone_name", "")
            bone = arm.bones.get(bone_name) if bone_name else None

            if coll_op == "assign":
                if not bone:
                    return self._err("armature_ext", object_id, f"Bone {bone_name} not found")
                coll.assign(bone)
                return self._ok("armature_ext", object_id, f"Assigned {bone_name} to {coll_name}", dirty=True)
            elif coll_op == "unassign":
                if not bone:
                    return self._err("armature_ext", object_id, f"Bone {bone_name} not found")
                coll.unassign(bone)
                return self._ok("armature_ext", object_id, f"Unassigned {bone_name} from {coll_name}", dirty=True)
            elif coll_op == "remove":
                arm.collections.remove(coll)
                return self._ok("armature_ext", object_id, f"Collection {coll_name} removed", dirty=True)
            elif coll_op == "set_visible":
                coll.is_visible = bool(params.get("is_visible", True))
                return self._ok("armature_ext", object_id, f"Visibility={coll.is_visible}", dirty=True)
            elif coll_op == "set_solo":
                coll.is_solo = bool(params.get("is_solo", False))
                return self._ok("armature_ext", object_id, f"Solo={coll.is_solo}", dirty=True)
            elif coll_op == "is_visible":
                return self._ok("armature_ext", object_id, "ok", data={"is_visible": bool(coll.is_visible)})
            elif coll_op == "is_solo":
                return self._ok("armature_ext", object_id, "ok", data={"is_solo": bool(coll.is_solo)})
            return self._err("armature_ext", object_id, f"Unknown collection op: {coll_op}")

        elif op_type == "bone_edit":
            vl = bpy.context.view_layer
            prev_active = vl.objects.active
            prev_mode = getattr(obj, "mode", "OBJECT")
            prev_active_mode = getattr(prev_active, "mode", "OBJECT") if prev_active is not None else "OBJECT"
            prev_selected = [o for o in bpy.context.scene.objects if o.select_get()]

            edit_op = params.get("edit_op")
            try:
                if prev_active is not None and prev_active != obj and prev_active_mode != "OBJECT":
                    try:
                        with bpy.context.temp_override(active_object=prev_active, selected_objects=[prev_active]):
                            bpy.ops.object.mode_set(mode="OBJECT")
                    except Exception:
                        pass

                vl.objects.active = obj
                obj.select_set(True)

                with bpy.context.temp_override(active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
                    if obj.mode != "EDIT":
                        bpy.ops.object.mode_set(mode="EDIT")

                    requested = []
                    if params.get("bone_name"):
                        requested.append(params["bone_name"])
                    if params.get("bone_names"):
                        requested.extend(list(params["bone_names"]))
                    requested = [n for n in requested if n]

                    if requested:
                        matched = []
                        for eb in arm.edit_bones:
                            if eb.name in requested:
                                eb.select = True
                                eb.select_head = True
                                eb.select_tail = True
                                matched.append(eb)
                            else:
                                eb.select = False
                                eb.select_head = False
                                eb.select_tail = False
                        if matched:
                            arm.edit_bones.active = matched[0]
                    elif not any(eb.select for eb in arm.edit_bones):
                        for eb in arm.edit_bones:
                            eb.select = True
                            eb.select_head = True
                            eb.select_tail = True

                    if edit_op == "fill_between_joints":
                        sel = [eb for eb in arm.edit_bones if eb.select]
                        if len(sel) >= 2:
                            new_bone = arm.edit_bones.new("FillBone")
                            new_bone.head = sel[0].tail.copy()
                            new_bone.tail = sel[1].head.copy()
                            if (new_bone.tail - new_bone.head).length < 1e-5:
                                new_bone.tail = new_bone.head + Vector((0.0, 0.0, 0.25))
                            new_bone.parent = sel[0]
                            return self._ok("armature_ext", object_id, f"Created fill bone '{new_bone.name}'", data={"bone_name": new_bone.name}, dirty=True)
                        try:
                            bpy.ops.armature.fill()
                            return self._ok("armature_ext", object_id, "Filled bone between joints", dirty=True)
                        except Exception as exc:
                            return self._err("armature_ext", object_id, f"fill_between_joints requires >=2 selected bones: {exc}")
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
                    else:
                        return self._err("armature_ext", object_id, f"Unknown edit op: {edit_op}")
            except Exception as exc:
                return self._err("armature_ext", object_id, f"bone_edit failed: {exc}")
            finally:
                try:
                    if prev_mode != "EDIT":
                        if getattr(obj, "mode", "OBJECT") != "OBJECT":
                            with bpy.context.temp_override(active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
                                bpy.ops.object.mode_set(mode="OBJECT")
                        if prev_mode == "POSE":
                            with bpy.context.temp_override(active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
                                bpy.ops.object.mode_set(mode="POSE")
                except Exception:
                    pass
                try:
                    if prev_mode != "EDIT":
                        for o in bpy.context.scene.objects:
                            try:
                                o.select_set(o in prev_selected)
                            except Exception:
                                pass
                        if prev_active is not None:
                            try:
                                vl.objects.active = prev_active
                            except Exception:
                                pass
                    vl.update()
                except Exception:
                    pass
            return self._ok("armature_ext", object_id, f"Edit op {edit_op} done", dirty=True)

        elif op_type == "bone_envelope":
            bname = params.get("bone_name", "")
            bone = arm.bones.get(bname)
            if not bone:
                return self._err("armature_ext", object_id, f"Bone {bname} not found")
            for key in ("envelope_distance", "envelope_weight", "head_radius", "tail_radius"):
                if key in params:
                    setattr(bone, key, float(params[key]))
            return self._ok("armature_ext", object_id, "Envelope updated", dirty=True)

        elif op_type == "ik_limits":
            bname = params.get("bone_name", "")
            pbone = obj.pose.bones.get(bname) if obj.pose else None
            if not pbone:
                return self._err("armature_ext", object_id, f"Pose bone {bname} not found")
            for axis in ('x', 'y', 'z'):
                for prefix in ("use_ik_limit_", "ik_min_", "ik_max_", "ik_stiffness_"):
                    key = f"{prefix}{axis}"
                    if key in params:
                        setattr(pbone, key, params[key])
            return self._ok("armature_ext", object_id, "IK limits updated", dirty=True)

        elif op_type == "custom_shape":
            bname = params.get("bone_name", "")
            pbone = obj.pose.bones.get(bname) if obj.pose else None
            if not pbone:
                return self._err("armature_ext", object_id, f"Pose bone {bname} not found")
            shape_obj = bpy.data.objects.get(params["shape_object_id"]) if params.get("shape_object_id") else None
            pbone.custom_shape = shape_obj
            if "custom_shape_scale" in params and hasattr(pbone, "custom_shape_scale_xyz"):
                val = params["custom_shape_scale"]
                pbone.custom_shape_scale_xyz = (val, val, val) if isinstance(val, (int, float)) else val
            if "custom_shape_translation" in params and hasattr(pbone, "custom_shape_translation"):
                pbone.custom_shape_translation = params["custom_shape_translation"]
            return self._ok("armature_ext", object_id, "Custom shape updated", dirty=True)

        elif op_type == "roll_recalc":
            if obj.mode != 'EDIT':
                return self._err("armature_ext", object_id, "roll_recalc requires edit mode")
            bname = params.get("bone_name", "")
            targets = [arm.edit_bones[bname]] if bname in arm.edit_bones else ([eb for eb in arm.edit_bones if eb.select] or list(arm.edit_bones))
            for eb in targets:
                eb.align_roll(Vector((0.0, 0.0, 1.0)))
            return self._ok("armature_ext", object_id, f"Recalculated roll on {len(targets)} bones", dirty=True)

        elif op_type == "bone_settings":
            bname = params.get("bone_name", "")
            if "use_connect" in params:
                if obj.mode == 'EDIT':
                    eb = arm.edit_bones.get(bname)
                    if eb is None:
                        return self._err("armature_ext", object_id, f"Bone {bname} not found")
                    eb.use_connect = bool(params["use_connect"])
                else:
                    rig_ops = getattr(self.engine, "rig_ops", None) if self.engine is not None else None
                    if rig_ops is not None and hasattr(rig_ops, "_edit_armature"):
                        with rig_ops._edit_armature(obj) as edit_bones:
                            eb = edit_bones.get(bname)
                            if eb is None:
                                return self._err("armature_ext", object_id, f"Bone {bname} not found")
                            eb.use_connect = bool(params["use_connect"])
                    else:
                        vl = bpy.context.view_layer
                        prev_active = vl.objects.active
                        prev_mode = getattr(obj, "mode", "OBJECT")
                        try:
                            if prev_active is not None and prev_active != obj and getattr(prev_active, "mode", "OBJECT") != "OBJECT":
                                try:
                                    with bpy.context.temp_override(active_object=prev_active, selected_objects=[prev_active]):
                                        bpy.ops.object.mode_set(mode="OBJECT")
                                except Exception:
                                    pass
                            vl.objects.active = obj
                            obj.select_set(True)
                            with bpy.context.temp_override(active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
                                if obj.mode != "EDIT":
                                    bpy.ops.object.mode_set(mode="EDIT")
                                eb = arm.edit_bones.get(bname)
                                if eb is None:
                                    return self._err("armature_ext", object_id, f"Bone {bname} not found")
                                eb.use_connect = bool(params["use_connect"])
                        finally:
                            try:
                                if getattr(obj, "mode", "OBJECT") != "OBJECT":
                                    with bpy.context.temp_override(active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
                                        bpy.ops.object.mode_set(mode="OBJECT")
                                if prev_mode == "POSE":
                                    with bpy.context.temp_override(active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
                                        bpy.ops.object.mode_set(mode="POSE")
                            except Exception:
                                pass
                            try:
                                if prev_active is not None:
                                    vl.objects.active = prev_active
                                vl.update()
                            except Exception:
                                pass

            bone = arm.edit_bones.get(bname) if obj.mode == 'EDIT' else arm.bones.get(bname)
            if not bone:
                return self._err("armature_ext", object_id, f"Bone {bname} not found")
            for k in ("use_deform", "use_inherit_rotation", "use_local_location", "use_envelope_multiply"):
                if k in params and hasattr(bone, k):
                    setattr(bone, k, bool(params[k]))
            return self._ok("armature_ext", object_id, f"Updated bone settings on '{bname}'", dirty=True)

        elif op_type == "set_auto_ik":
            if obj.pose and hasattr(obj.pose, "use_auto_ik"):
                obj.pose.use_auto_ik = bool(params.get("enabled", True))
                return self._ok("armature_ext", object_id, f"Auto-IK = {obj.pose.use_auto_ik}", dirty=True)
            return self._err("armature_ext", object_id, "Pose Auto-IK unavailable")

        return self._err("armature_ext", object_id, f"Unknown armature operation: {op_type}")

    def op_pose_ext(self, object_id, params):
        """Pose extension operations (headless-safe)."""
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'ARMATURE':
            return self._err("pose_ext", object_id, f"Armature object {object_id} not found")

        op_type = params.get("op") or params.get("action")
        target_bones = [pb for pb in obj.pose.bones if getattr(pb, "select", False)] or list(obj.pose.bones)

        if op_type == "create_pose_asset":
            pose_name = str(params.get("pose_name", "New Pose"))
            act = bpy.data.actions.new(name=pose_name)
            act.asset_mark()
            frame = bpy.context.scene.frame_current
            prev_ad = obj.animation_data
            prev_action = prev_ad.action if prev_ad else None
            if obj.animation_data is None:
                obj.animation_data_create()
            obj.animation_data.action = act
            for pb in target_bones:
                pb.keyframe_insert("location", frame=frame)
                if pb.rotation_mode == 'QUATERNION':
                    pb.keyframe_insert("rotation_quaternion", frame=frame)
                else:
                    pb.keyframe_insert("rotation_euler", frame=frame)
                pb.keyframe_insert("scale", frame=frame)
            obj.animation_data.action = prev_action
            return self._ok("pose_ext", object_id, f"Pose asset '{act.name}' created", data={"pose_asset": act.name}, dirty=True)

        elif op_type == "apply_pose_asset":
            pose_name = params.get("pose_name")
            pose_assets = [a for a in bpy.data.actions if getattr(a, "asset_data", None) is not None]
            act = bpy.data.actions.get(pose_name) if pose_name else (pose_assets[int(params.get("pose_index", 0))] if pose_assets else None)
            if act is None:
                return self._err("pose_ext", object_id, "Pose asset not found")
            if obj.animation_data is None:
                obj.animation_data_create()
            prev_action = obj.animation_data.action
            obj.animation_data.action = act
            bpy.context.view_layer.update()
            obj.animation_data.action = prev_action
            return self._ok("pose_ext", object_id, f"Applied pose asset '{act.name}'", dirty=True)

        elif op_type == "breakdowner":
            factor = float(params.get("factor", 0.5))
            ad = obj.animation_data
            if not ad or not ad.action:
                return self._err("pose_ext", object_id, "No active action for breakdowner")
            scene = bpy.context.scene
            cur = scene.frame_current
            prev_f = next_f = None
            for fc in self._iter_action_fcurves(ad.action):
                for kp in fc.keyframe_points:
                    f = kp.co.x
                    if f < cur and (prev_f is None or f > prev_f):
                        prev_f = f
                    if f > cur and (next_f is None or f < next_f):
                        next_f = f
            if prev_f is None or next_f is None:
                return self._err("pose_ext", object_id, "No adjacent keyframes to blend between")
            scene.frame_set(int(prev_f))
            prev_state = {pb.name: (pb.location.copy(), pb.rotation_quaternion.copy(), pb.scale.copy()) for pb in target_bones}
            scene.frame_set(int(next_f))
            next_state = {pb.name: (pb.location.copy(), pb.rotation_quaternion.copy(), pb.scale.copy()) for pb in target_bones}
            scene.frame_set(cur)
            for pb in target_bones:
                pl, pq, ps = prev_state[pb.name]
                nl, nq, ns = next_state[pb.name]
                pb.location = pl.lerp(nl, factor)
                pb.rotation_quaternion = pq.slerp(nq, factor)
                pb.scale = ps.lerp(ns, factor)
            return self._ok("pose_ext", object_id, f"Breakdowner applied ({factor:.2f})", dirty=True)

        elif op_type == "push_pose":
            factor = float(params.get("factor", 0.25))
            for pb in target_bones:
                pb.location = pb.location * (1.0 + factor)
            return self._ok("pose_ext", object_id, f"Pushed pose ({factor:.2f})", dirty=True)

        elif op_type == "relax_pose":
            factor = float(params.get("factor", 0.5))
            for pb in target_bones:
                pb.location = pb.location.lerp(Vector((0.0, 0.0, 0.0)), factor)
                pb.rotation_quaternion = pb.rotation_quaternion.slerp(Quaternion((1.0, 0.0, 0.0, 0.0)), factor)
                pb.scale = pb.scale.lerp(Vector((1.0, 1.0, 1.0)), factor)
            return self._ok("pose_ext", object_id, f"Relaxed pose ({factor:.2f})", dirty=True)

        elif op_type == "blend_with_rest":
            factor = float(params.get("factor", 0.5))
            for pb in target_bones:
                pb.location = pb.location.lerp(Vector((0.0, 0.0, 0.0)), factor)
                pb.rotation_quaternion = pb.rotation_quaternion.slerp(Quaternion((1.0, 0.0, 0.0, 0.0)), factor)
                pb.scale = pb.scale.lerp(Vector((1.0, 1.0, 1.0)), factor)
            return self._ok("pose_ext", object_id, f"Blended with rest ({factor:.2f})", dirty=True)

        elif op_type == "blend_to_neighbor":
            factor = float(params.get("factor", 0.5))
            return self.op_pose_ext(object_id, {"op": "breakdowner", "factor": factor})

        elif op_type == "propagate_pose":
            ad = obj.animation_data
            if ad and ad.action:
                cur = bpy.context.scene.frame_current
                for pb in target_bones:
                    pb.keyframe_insert("location", frame=cur)
                    pb.keyframe_insert("rotation_quaternion", frame=cur)
                    pb.keyframe_insert("scale", frame=cur)
            return self._ok("pose_ext", object_id, "Pose propagated", dirty=True)

        elif op_type == "flip_quats":
            for pb in target_bones:
                pb.rotation_quaternion = -pb.rotation_quaternion
            return self._ok("pose_ext", object_id, "Quaternions flipped", dirty=True)

        elif op_type == "bake_action":
            frame_start = int(params.get("frame_start", 1))
            frame_end = int(params.get("frame_end", 250))
            step = max(1, int(params.get("step", 1)))
            scene = bpy.context.scene
            cur = scene.frame_current
            for f in range(frame_start, frame_end + 1, step):
                scene.frame_set(f)
                for pb in target_bones:
                    pb.keyframe_insert("location", frame=f)
                    pb.keyframe_insert("rotation_quaternion", frame=f)
                    pb.keyframe_insert("scale", frame=f)
            scene.frame_set(cur)
            return self._ok("pose_ext", object_id, f"Action baked ({frame_start}-{frame_end})", dirty=True)

        elif op_type == "copy_world_transform":
            self._world_pose_clipboard = {
                pb.name: (obj.matrix_world @ pb.matrix).copy() for pb in target_bones
            }
            return self._ok("pose_ext", object_id, f"Copied world transform for {len(self._world_pose_clipboard)} bones", data={"count": len(self._world_pose_clipboard)})

        elif op_type == "paste_world_transform":
            if not self._world_pose_clipboard:
                return self._err("pose_ext", object_id, "World pose clipboard is empty")
            inv_obj = obj.matrix_world.inverted_safe()
            applied = 0
            for pb in target_bones:
                mat = self._world_pose_clipboard.get(pb.name)
                if mat is not None:
                    pb.matrix = inv_obj @ mat
                    applied += 1
            bpy.context.view_layer.update()
            return self._ok("pose_ext", object_id, f"Pasted world transform for {applied} bones", data={"count": applied}, dirty=True)

        elif op_type == "add_ik_constraint":
            pb = obj.pose.bones.get(params.get("bone_name", "")) if params.get("bone_name") else (target_bones[0] if target_bones else None)
            if pb is None:
                return self._err("pose_ext", object_id, "No pose bone for IK constraint")
            con = pb.constraints.new(type="IK")
            con.chain_count = int(params.get("chain_count", 2))
            if params.get("target_object"):
                con.target = bpy.data.objects.get(str(params["target_object"]))
            return self._ok("pose_ext", object_id, f"Added IK constraint to '{pb.name}'", dirty=True)

        elif op_type == "list_pose_assets":
            assets = [{"name": a.name} for a in bpy.data.actions if getattr(a, "asset_data", None) is not None]
            return self._ok(
                "pose_ext", object_id, f"{len(assets)} pose assets",
                data={"pose_assets": assets},
                extra_events=[{"type": "pose_assets_state", "object_id": object_id, "pose_assets": assets}],
            )

        return self._err("pose_ext", object_id, f"Unknown pose operation: {op_type}")
    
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
            ks_all = list(getattr(scene, "keying_sets_all", scene.keying_sets))
            sets = [{"name": getattr(ks, "bl_label", "") or getattr(ks, "bl_idname", ""), "id": getattr(ks, "bl_idname", "")} for ks in ks_all]
            active_ks = getattr(scene.keying_sets_all, "active", None) if hasattr(scene, "keying_sets_all") else scene.keying_sets.active
            active_name = (getattr(active_ks, "bl_label", "") or getattr(active_ks, "bl_idname", "")) if active_ks else ""
            return self._ok(
                "timeline_markers_keysets", object_id, f"{len(sets)} keying sets",
                data={"keying_sets": sets, "active": active_name},
                extra_events=[{"type": "keying_sets_state", "keying_sets": sets, "active": active_name}],
            )
        
        elif op_type == "keyingset_set_active":
            target = str(params.get("keyingset_name", ""))
            ks_all = getattr(scene, "keying_sets_all", None)
            ks = None
            if ks_all is not None:
                ks = ks_all.get(target) or next((k for k in ks_all if getattr(k, "bl_idname", "") == target or getattr(k, "bl_label", "") == target), None)
                if ks is not None:
                    ks_all.active = ks
            if ks is None:
                ks = scene.keying_sets.get(target)
                if ks is not None:
                    scene.keying_sets.active = ks
            if not ks:
                return self._err("timeline_markers_keysets", object_id, f"Keying set {target} not found")
            label = getattr(ks, "bl_label", "") or getattr(ks, "bl_idname", "")
            return self._ok("timeline_markers_keysets", object_id, f"Active keying set: {label}", data={"active": label}, dirty=True)
        
        elif op_type == "keyingset_add_custom":
            kname = str(params.get("name") or "KeyingSet")
            kid = str(params.get("idname") or kname)
            ks = scene.keying_sets.new(idname=kid, name=kname)
            label = getattr(ks, "bl_label", "") or getattr(ks, "bl_idname", kname)
            return self._ok("timeline_markers_keysets", object_id, f"Keying set '{label}' added", data={"keyingset_name": label}, dirty=True)

        elif op_type == "preview_range_set":
            scene.use_preview_range = bool(params.get("use_preview_range", True))
            if "frame_preview_start" in params:
                scene.frame_preview_start = int(params["frame_preview_start"])
            if "frame_preview_end" in params:
                scene.frame_preview_end = int(params["frame_preview_end"])
            return self._ok("timeline_markers_keysets", object_id, f"Preview range {scene.frame_preview_start}-{scene.frame_preview_end}", dirty=True)

        elif op_type == "preview_range_clear":
            scene.use_preview_range = False
            return self._ok("timeline_markers_keysets", object_id, "Preview range cleared", dirty=True)

        elif op_type == "jump_keyframe":
            direction = str(params.get("direction", "next")).lower()
            cur = float(scene.frame_current)
            frames = set()
            for o in bpy.data.objects:
                ad = getattr(o, "animation_data", None)
                if ad and ad.action:
                    for fc in self._iter_action_fcurves(ad.action):
                        for kp in fc.keyframe_points:
                            frames.add(kp.co.x)
            cands = sorted(f for f in frames if (f > cur if direction == "next" else f < cur))
            if not cands:
                return self._ok("timeline_markers_keysets", object_id, f"No {direction} keyframe", data={"frame": int(cur)})
            target_f = int(round(cands[0] if direction == "next" else cands[-1]))
            scene.frame_set(target_f)
            return self._ok("timeline_markers_keysets", object_id, f"Jumped to frame {target_f}", data={"frame": target_f})

        return OpResult(False, "timeline_markers_keysets", object_id, f"Unknown timeline/keyingset operation: {op_type}")

    _BUILTIN_KEYING_SETS = (
        "Location", "Rotation", "Scale", "LocRot", "LocRotScale", "LocScale",
        "RotScale", "Available", "Whole Character",
        "Whole Character (Selected Bones Only)",
        "Delta Location", "Delta Rotation", "Delta Scale",
    )

    def _resolve_keying_set(self, scene, params):
        requested = params.get("keying_set")
        if not requested:
            ks_all = getattr(scene, "keying_sets_all", None)
            active = getattr(ks_all, "active", None) if ks_all is not None else None
            if active is not None:
                requested = getattr(active, "bl_label", "") or getattr(active, "name", "")
            if not requested:
                requested = "LocRotScale"
        requested = str(requested)
        custom = scene.keying_sets.get(requested)
        if custom is not None:
            return custom, False, ""
        ks_all = getattr(scene, "keying_sets_all", None)
        if ks_all is not None:
            for ks in ks_all:
                lbl = getattr(ks, "bl_label", "") or getattr(ks, "name", "")
                idn = getattr(ks, "bl_idname", "") or ""
                if requested in (lbl, idn, getattr(ks, "name", "")):
                    return ks, True, ""
        if requested in self._BUILTIN_KEYING_SETS:
            return requested, True, ""
        return None, False, f"Keying set '{requested}' not found"

    @staticmethod
    def _try_kf_insert(id_block, data_path, frame, group=None):
        if id_block is None:
            return False
        try:
            if group:
                id_block.keyframe_insert(data_path=data_path, frame=frame, group=group)
            else:
                id_block.keyframe_insert(data_path=data_path, frame=frame)
            return True
        except Exception:
            return False

    def op_insert_keyframe_keyingset(self, object_id, params):
        """Blender K — Insert Keyframe with Keying Set (Object Mode, Pose Mode, and VSE Strip)."""
        scene = bpy.context.scene
        frame = int(params.get("frame", scene.frame_current))
        ks, is_builtin, ks_err = self._resolve_keying_set(scene, params)
        if ks is None:
            return self._err("insert_keyframe_keyingset", object_id, ks_err)

        ks_name = (getattr(ks, "bl_label", "") or getattr(ks, "name", "")) if not isinstance(ks, str) else ks
        inserted = 0

        strip_name = params.get("strip_name")
        if strip_name:
            seq_ed = getattr(scene, "sequence_editor", None)
            strips = getattr(seq_ed, "strips", None) if seq_ed is not None else None
            strip = strips.get(strip_name) if strips is not None else None
            if strip is None:
                return self._err("insert_keyframe_keyingset", object_id, f"VSE strip '{strip_name}' not found")
            for spath in ("blend_alpha", "volume", "transform.offset_x", "transform.offset_y", "transform.scale_x", "transform.scale_y", "transform.rotation"):
                if self._try_kf_insert(strip, spath, frame):
                    inserted += 1
            return self._ok(
                "insert_keyframe_keyingset", object_id,
                f"Inserted {inserted} keyframes on strip '{strip_name}' ({ks_name})",
                data={"keying_set": ks_name, "frame": frame, "inserted": inserted, "strip_name": strip_name},
                dirty=True,
                extra_events=[{"type": "keying_sets_state", "active": ks_name, "frame": frame, "inserted": inserted}],
            )

        obj = bpy.data.objects.get(object_id) or bpy.context.active_object
        if obj is None:
            return self._err("insert_keyframe_keyingset", object_id, f"Object '{object_id}' not found")

        if not is_builtin and hasattr(ks, "paths"):
            for p in ks.paths:
                if getattr(p, "data_path", ""):
                    if self._try_kf_insert(getattr(p, "id", None) or obj, p.data_path, frame, group=getattr(p, "group", "") or None):
                        inserted += 1
            return self._ok(
                "insert_keyframe_keyingset", obj.name,
                f"Inserted {inserted} keyframes via custom keying set '{ks_name}'",
                data={"keying_set": ks_name, "frame": frame, "inserted": inserted},
                dirty=True,
                extra_events=[{"type": "keying_sets_state", "active": ks_name, "frame": frame, "inserted": inserted}],
            )

        kl = ks_name.lower()
        want_loc = ("loc" in kl) or ("whole" in kl) or ("available" in kl)
        want_rot = ("rot" in kl) or ("whole" in kl) or ("available" in kl)
        want_scale = ("scale" in kl) or ("whole" in kl) or ("available" in kl)
        is_delta = "delta" in kl

        bone_name = params.get("bone_name")
        if obj.type == "ARMATURE" and obj.pose is not None and (bone_name or obj.mode == "POSE" or "Whole Character" in ks_name):
            pbones = [obj.pose.bones[bone_name]] if (bone_name and bone_name in obj.pose.bones) else ([pb for pb in obj.pose.bones if getattr(pb, "select", False)] or list(obj.pose.bones))
            for pb in pbones:
                if want_loc and self._try_kf_insert(pb, "location", frame):
                    inserted += 1
                if want_rot:
                    rp = "rotation_quaternion" if pb.rotation_mode == "QUATERNION" else "rotation_euler"
                    if self._try_kf_insert(pb, rp, frame):
                        inserted += 1
                if want_scale and self._try_kf_insert(pb, "scale", frame):
                    inserted += 1
        else:
            if want_loc and self._try_kf_insert(obj, "delta_location" if is_delta else "location", frame):
                inserted += 1
            if want_rot:
                rp = "delta_rotation_euler" if is_delta else ("rotation_quaternion" if obj.rotation_mode == "QUATERNION" else "rotation_euler")
                if self._try_kf_insert(obj, rp, frame):
                    inserted += 1
            if want_scale and self._try_kf_insert(obj, "delta_scale" if is_delta else "scale", frame):
                inserted += 1

        return self._ok(
            "insert_keyframe_keyingset", obj.name,
            f"Inserted {inserted} keyframes ({ks_name}) at frame {frame}",
            data={"keying_set": ks_name, "frame": frame, "inserted": inserted},
            dirty=True,
            extra_events=[{"type": "keying_sets_state", "active": ks_name, "frame": frame, "inserted": inserted}],
        )

    def op_clear_keyframes(self, object_id, params):
        """Blender Shift+Alt+I — Clear all keyframes on an object, pose bone, or VSE strip."""
        scene = bpy.context.scene
        strip_name = params.get("strip_name")
        if strip_name:
            ad = getattr(scene, "animation_data", None)
            cleared = 0
            if ad and ad.action:
                for layer in getattr(ad.action, "layers", ()) or ():
                    for st in getattr(layer, "strips", ()) or ():
                        for cb in getattr(st, "channelbags", ()) or ():
                            for fc in [f for f in cb.fcurves if f'"{strip_name}"' in f.data_path]:
                                cb.fcurves.remove(fc)
                                cleared += 1
            return self._ok("clear_keyframes", object_id, f"Cleared {cleared} F-curves on strip '{strip_name}'", data={"cleared": cleared}, dirty=True)

        obj = bpy.data.objects.get(object_id) or bpy.context.active_object
        if obj is None:
            return self._err("clear_keyframes", object_id, f"Object '{object_id}' not found")
        ad = getattr(obj, "animation_data", None)
        if ad and ad.action:
            bone_name = params.get("bone_name")
            if bone_name:
                prefix = f'pose.bones["{bone_name}"].'
                cleared = 0
                for layer in getattr(ad.action, "layers", ()) or ():
                    for st in getattr(layer, "strips", ()) or ():
                        for cb in getattr(st, "channelbags", ()) or ():
                            for fc in [f for f in cb.fcurves if f.data_path.startswith(prefix)]:
                                cb.fcurves.remove(fc)
                                cleared += 1
                return self._ok("clear_keyframes", obj.name, f"Cleared {cleared} F-curves on bone '{bone_name}'", data={"cleared": cleared}, dirty=True)
            ad.action = None
        return self._ok("clear_keyframes", obj.name, f"Cleared all keyframes on '{obj.name}'", dirty=True)
    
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
        """F-curve channel operations (headless-safe for Blender 5.3 Slotted Actions)."""
        action, fcurve, err = self._resolve_action_and_fcurve(object_id, params)
        if err or fcurve is None:
            return self._err("fcurve_channel_op", object_id, err or "F-curve not found")

        op_type = params.get("op") or params.get("action")

        if op_type == "extrapolation":
            extrap_type = str(params.get("extrapolation", "")).upper()
            if extrap_type in ("CONSTANT", "LINEAR"):
                fcurve.extrapolation = extrap_type
                return self._ok("fcurve_channel_op", object_id, f"Extrapolation set to {extrap_type}", dirty=True)
            if extrap_type == "MAKE_CYCLIC":
                if not any(m.type == "CYCLES" for m in fcurve.modifiers):
                    fcurve.modifiers.new(type="CYCLES")
                return self._ok("fcurve_channel_op", object_id, "Added CYCLES F-modifier", dirty=True)
            if extrap_type == "CLEAR_CYCLIC":
                for m in [m for m in fcurve.modifiers if m.type == "CYCLES"]:
                    fcurve.modifiers.remove(m)
                return self._ok("fcurve_channel_op", object_id, "Cleared CYCLES F-modifiers", dirty=True)
            return self._err("fcurve_channel_op", object_id, f"Invalid extrapolation type: {extrap_type}")

        elif op_type == "bake":
            frame_start = int(params.get("frame_start", 1))
            frame_end = int(params.get("frame_end", 250))
            step = max(1, int(params.get("step", 1)))
            samples = [(float(f), float(fcurve.evaluate(f))) for f in range(frame_start, frame_end + 1, step)]
            fcurve.keyframe_points.clear()
            for f, val in samples:
                fcurve.keyframe_points.insert(f, val, options={'FAST'})
            fcurve.update()
            return self._ok("fcurve_channel_op", object_id, f"Baked {len(samples)} keyframes", data={"count": len(samples)}, dirty=True)

        elif op_type == "sample":
            kps = fcurve.keyframe_points
            if len(kps) < 2:
                return self._ok("fcurve_channel_op", object_id, "Nothing to sample (<2 keys)")
            f0 = int(round(kps[0].co.x))
            f1 = int(round(kps[-1].co.x))
            vals = [(float(f), float(fcurve.evaluate(f))) for f in range(f0, f1 + 1)]
            for f, val in vals:
                kps.insert(f, val, options={'FAST'})
            fcurve.update()
            return self._ok("fcurve_channel_op", object_id, f"Sampled frames {f0}..{f1}", dirty=True)

        elif op_type == "smooth":
            kps = fcurve.keyframe_points
            if len(kps) >= 3:
                orig = [kp.co.y for kp in kps]
                for i in range(1, len(kps) - 1):
                    kps[i].co.y = (orig[i - 1] + 2.0 * orig[i] + orig[i + 1]) * 0.25
                fcurve.update()
            return self._ok("fcurve_channel_op", object_id, "Smoothed F-curve", dirty=True)

        elif op_type == "clean":
            threshold = float(params.get("threshold", 0.001))
            kps = fcurve.keyframe_points
            to_remove = []
            for i in range(1, len(kps) - 1):
                if abs(kps[i].co.y - kps[i - 1].co.y) <= threshold and abs(kps[i].co.y - kps[i + 1].co.y) <= threshold:
                    to_remove.append(i)
            for idx in reversed(to_remove):
                kps.remove(kps[idx], fast=True)
            fcurve.update()
            return self._ok("fcurve_channel_op", object_id, f"Cleaned {len(to_remove)} redundant keys", data={"removed": len(to_remove)}, dirty=True)

        elif op_type == "handle_type":
            handle_type = str(params.get("handle_type", "")).upper()
            if handle_type in ("FREE", "ALIGNED", "VECTOR", "AUTO", "AUTO_CLAMPED"):
                for kp in fcurve.keyframe_points:
                    kp.handle_left_type = handle_type
                    kp.handle_right_type = handle_type
                fcurve.update()
                return self._ok("fcurve_channel_op", object_id, f"Handle type set to {handle_type}", dirty=True)
            return self._err("fcurve_channel_op", object_id, f"Invalid handle type: {handle_type}")

        elif op_type == "mute":
            fcurve.mute = bool(params.get("mute", True))
            return self._ok("fcurve_channel_op", object_id, f"Mute={fcurve.mute}", dirty=True)

        elif op_type == "interpolation":
            interp = str(params.get("interpolation", "BEZIER")).upper()
            valid = ("CONSTANT", "LINEAR", "BEZIER", "SINE", "QUAD", "CUBIC", "QUART", "QUINT", "EXPO", "CIRC", "BACK", "BOUNCE", "ELASTIC")
            if interp not in valid:
                return self._err("fcurve_channel_op", object_id, f"Invalid interpolation: {interp}")
            for kp in fcurve.keyframe_points:
                kp.interpolation = interp
            fcurve.update()
            return self._ok("fcurve_channel_op", object_id, f"Interpolation -> {interp}", dirty=True)

        elif op_type == "easing":
            ease = str(params.get("easing", "AUTO")).upper()
            if ease not in ("AUTO", "EASE_IN", "EASE_OUT", "EASE_IN_OUT"):
                return self._err("fcurve_channel_op", object_id, f"Invalid easing: {ease}")
            for kp in fcurve.keyframe_points:
                kp.easing = ease
            fcurve.update()
            return self._ok("fcurve_channel_op", object_id, f"Easing -> {ease}", dirty=True)

        elif op_type == "euler_filter":
            import math as _m
            kps = fcurve.keyframe_points
            for i in range(1, len(kps)):
                diff = kps[i].co.y - kps[i - 1].co.y
                while diff > _m.pi:
                    kps[i].co.y -= 2.0 * _m.pi
                    diff -= 2.0 * _m.pi
                while diff < -_m.pi:
                    kps[i].co.y += 2.0 * _m.pi
                    diff += 2.0 * _m.pi
            fcurve.update()
            return self._ok("fcurve_channel_op", object_id, "Applied Euler discontinuity filter", dirty=True)

        elif op_type == "blend_to_default":
            factor = float(params.get("factor", 0.5))
            default_v = float(params.get("default_value", 0.0))
            for kp in fcurve.keyframe_points:
                kp.co.y = kp.co.y + (default_v - kp.co.y) * factor
            fcurve.update()
            return self._ok("fcurve_channel_op", object_id, f"Blended F-curve toward default ({factor:.2f})", dirty=True)

        return self._err("fcurve_channel_op", object_id, f"Unknown fcurve operation: {op_type}")

    def op_driver_variables_op(self, object_id, params):
        """Driver variables operations (looks up existing driver before creating)."""
        obj = bpy.data.objects.get(object_id)
        if not obj:
            return self._err("driver_variables_op", object_id, f"Object {object_id} not found")

        op_type = params.get("op") or params.get("action")
        data_path = params.get("data_path")
        index = int(params.get("index", -1))

        if not data_path:
            return self._err("driver_variables_op", object_id, "data_path parameter required")

        fcu = None
        if obj.animation_data and obj.animation_data.drivers:
            for d_fcu in obj.animation_data.drivers:
                if d_fcu.data_path == data_path and (index < 0 or d_fcu.array_index == index):
                    fcu = d_fcu
                    break

        if fcu is None:
            if op_type in ("get_state", "remove_var", "update_var", "set_type", "update_dependencies"):
                return self._err("driver_variables_op", object_id, f"No driver found at {data_path}[{index}]")
            added = obj.driver_add(data_path, index) if index >= 0 else obj.driver_add(data_path)
            fcu = added[0] if isinstance(added, list) else added

        driver = fcu.driver
        if not driver:
            return self._err("driver_variables_op", object_id, f"No driver found at {data_path}[{index}]")

        if op_type == "add_var":
            var_name = str(params.get("var_name", "var"))
            var_type = str(params.get("var_type", "SINGLE_PROP")).upper()
            var = driver.variables.new()
            var.name = var_name
            var.type = var_type
            return self._ok("driver_variables_op", object_id, f"Added variable '{var.name}'", data={"variable_name": var.name}, dirty=True)

        elif op_type == "update_var":
            var_name = params.get("var_name")
            var = driver.variables.get(var_name)
            if not var:
                return self._err("driver_variables_op", object_id, f"Variable {var_name} not found")
            t_idx = int(params.get("target_index", 0))
            if "target_id" in params and t_idx < len(var.targets):
                var.targets[t_idx].id = bpy.data.objects.get(params["target_id"])
            if "target_data_path" in params and t_idx < len(var.targets):
                var.targets[t_idx].data_path = params["target_data_path"]
            elif "var_data_path" in params and t_idx < len(var.targets):
                var.targets[t_idx].data_path = params["var_data_path"]
            if "transform_type" in params and var.type == "TRANSFORMS" and t_idx < len(var.targets):
                var.targets[t_idx].transform_type = params["transform_type"]
            if "expression" in params:
                driver.expression = str(params["expression"])
            return self._ok("driver_variables_op", object_id, f"Updated variable '{var_name}'", dirty=True)

        elif op_type == "remove_var":
            var_name = params.get("var_name")
            var = driver.variables.get(var_name)
            if not var:
                return self._err("driver_variables_op", object_id, f"Variable {var_name} not found")
            driver.variables.remove(var)
            return self._ok("driver_variables_op", object_id, f"Removed variable '{var_name}'", dirty=True)

        elif op_type == "set_type":
            var_name = params.get("var_name")
            var = driver.variables.get(var_name)
            if not var:
                return self._err("driver_variables_op", object_id, f"Variable {var_name} not found")
            var_type = str(params.get("var_type", "")).upper()
            if var_type in ("SINGLE_PROP", "TRANSFORMS", "ROTATION_DIFF", "LOC_DIFF"):
                var.type = var_type
                return self._ok("driver_variables_op", object_id, f"Set variable type {var_type}", dirty=True)
            return self._err("driver_variables_op", object_id, f"Invalid variable type: {var_type}")

        elif op_type == "update_dependencies":
            driver.expression = driver.expression
            obj.update_tag()
            bpy.context.evaluated_depsgraph_get().update()
            return self._ok("driver_variables_op", object_id, "Driver dependencies refreshed", dirty=True)

        elif op_type == "get_state":
            variables = []
            for var in driver.variables:
                var_data = {"name": var.name, "type": var.type, "targets": []}
                for target in var.targets:
                    var_data["targets"].append({
                        "id": target.id.name if target.id else None,
                        "data_path": target.data_path,
                        "transform_type": target.transform_type if var.type == "TRANSFORMS" else None,
                    })
                variables.append(var_data)
            return self._ok(
                "driver_variables_op", object_id, f"{len(variables)} variables",
                data={"driver_state": {"expression": driver.expression, "variables": variables}},
            )

        return self._err("driver_variables_op", object_id, f"Unknown driver operation: {op_type}")
