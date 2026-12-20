"""
Outliner preferences, F3 search, info log and text block handler.
SpatialBlend Batch 18 - Blender 5.3 Python.
"""
import bpy
import addon_utils
import re
from typing import Dict, List, Any, Optional, Tuple
from mesh_ops import OpResult


class OutlinerPrefsF3OpsHandler:
    """Handler for outliner modes, preferences, F3 search, info log and text blocks."""
    
    def __init__(self, engine):
        self.engine = engine
        self._valid_outliner_modes = {
            "VIEW_LAYER", "SCENES", "BLENDER_FILE", 
            "DATA_API", "ORPHAN_DATA", "LIBRARY_OVERRIDES"
        }
        self._safe_pref_keys = {
            "undo_steps", "use_auto_save_temporary_files", "auto_save_time",
            "view_rotate_method", "use_undo_legacy", "use_preferences_save"
        }
    
    def op_outliner_ext(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Extended outliner operations with collection flag management."""
        mode = params.get("mode", "VIEW_LAYER")
        if mode not in self._valid_outliner_modes:
            return OpResult(
                False, "op_outliner_ext", object_id,
                f"Invalid outliner mode: {mode}", self.engine.revision
            )
        
        entries = self._build_outliner_entries(mode)
        
        # Handle collection flags if specified
        coll_name = params.get("collection")
        if coll_name and "set_collection_flags" in params:
            result = self._set_collection_flags(coll_name, params["set_collection_flags"])
            if not result[0]:
                return OpResult(
                    False, "op_outliner_ext", object_id,
                    result[1], self.engine.revision
                )
        
        return OpResult(
            True, "op_outliner_ext", object_id,
            f"Outliner mode: {mode}", self.engine.revision,
            extra_events=[{
                "type": "outliner_data",
                "mode": mode,
                "entries": entries
            }]
        )
    
    def _build_outliner_entries(self, mode: str) -> List[Dict[str, Any]]:
        """Build structured outliner hierarchy for given mode."""
        entries = []
        
        if mode == "VIEW_LAYER":
            for obj in bpy.context.view_layer.objects:
                entries.append({
                    "name": obj.name,
                    "type": obj.type,
                    "visible": obj.visible_get(),
                    "selectable": obj.hide_select is False
                })
        
        elif mode == "SCENES":
            for scene in bpy.data.scenes:
                entries.append({
                    "name": scene.name,
                    "objects": len(scene.objects),
                    "collections": len(scene.collection.children)
                })
        
        elif mode == "BLENDER_FILE":
            entries.append({
                "scenes": len(bpy.data.scenes),
                "objects": len(bpy.data.objects),
                "meshes": len(bpy.data.meshes),
                "materials": len(bpy.data.materials),
                "textures": len(bpy.data.textures)
            })
        
        elif mode == "DATA_API":
            for attr in dir(bpy.data):
                if not attr.startswith("_") and hasattr(getattr(bpy.data, attr), "__len__"):
                    entries.append({
                        "data_type": attr,
                        "count": len(getattr(bpy.data, attr))
                    })
        
        elif mode == "ORPHAN_DATA":
            # Simplified orphan detection
            for block_type in ["meshes", "materials", "textures"]:
                data = getattr(bpy.data, block_type)
                orphan_count = sum(1 for item in data if not item.users)
                if orphan_count > 0:
                    entries.append({
                        "type": block_type,
                        "count": orphan_count
                    })
        
        elif mode == "LIBRARY_OVERRIDES":
            for obj in bpy.data.objects:
                if obj.override_library:
                    entries.append({
                        "name": obj.name,
                        "type": obj.type,
                        "library": obj.override_library.reference.name
                    })
        
        return entries
    
    def _find_layer_collection(self, layer_coll, coll_name: str):
        if layer_coll.collection and layer_coll.collection.name == coll_name:
            return layer_coll
        for child in layer_coll.children:
            found = self._find_layer_collection(child, coll_name)
            if found is not None:
                return found
        return None

    def _set_collection_flags(self, coll_name: str, flags: Dict[str, Any]) -> Tuple[bool, str]:
        """Set collection visibility/render flags and view-layer LayerCollection flags."""
        coll = bpy.data.collections.get(coll_name)
        if not coll:
            return False, f"Collection not found: {coll_name}"

        coll_flags = {"hide_viewport", "hide_render", "hide_select", "color_tag"}
        layer_flags = {"exclude", "holdout", "indirect_only"}
        layer_coll = self._find_layer_collection(bpy.context.view_layer.layer_collection, coll_name)

        for flag, value in flags.items():
            if flag in coll_flags and hasattr(coll, flag):
                setattr(coll, flag, value)
            elif flag in layer_flags and layer_coll is not None and hasattr(layer_coll, flag):
                setattr(layer_coll, flag, bool(value))

        return True, f"Updated flags for {coll_name}"
    
    def op_preferences_and_addons(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Manage preferences and add-ons including Rigify operations."""
        action = params.get("action")
        
        if action == "get_prefs":
            return self._get_preferences(object_id)
        elif action == "set_pref":
            return self._set_preference(object_id, params)
        elif action == "addon_toggle":
            return self._toggle_addon(object_id, params)
        elif action == "rigify_op":
            return self._rigify_operation(object_id, params)
        else:
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                f"Unknown action: {action}", self.engine.revision
            )
    
    def _get_preferences(self, object_id: str) -> OpResult:
        """Get safe preferences snapshot."""
        prefs = bpy.context.preferences
        
        # Safe preferences extraction
        _cyc = prefs.addons.get("cycles")
        _cyc_prefs = getattr(_cyc, "preferences", None) if _cyc else None
        prefs_data = {
            "cycles_device": str(getattr(_cyc_prefs, "compute_device_type", "NONE")),
            "undo_steps": prefs.edit.undo_steps,
            "auto_save": prefs.filepaths.auto_save_time,
            "use_autosave": prefs.filepaths.use_auto_save_temporary_files,
            "view_rotate_method": prefs.inputs.view_rotate_method,
            "asset_libraries": [
                {"name": lib.name, "path": lib.path}
                for lib in prefs.filepaths.asset_libraries
            ]
        }
        
        # Add-ons list
        addons = []
        for mod in addon_utils.modules():
            addons.append({
                "name": mod.__name__,
                "enabled": addon_utils.check(mod.__name__)[1]
            })
        
        prefs_data["addons"] = addons
        
        return OpResult(
            True, "op_preferences_and_addons", object_id,
            "Preferences snapshot", self.engine.revision,
            extra_events=[{"type": "prefs_state", **prefs_data}]
        )
    
    def _set_preference(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Set safe preference values (session host only; accepts Blender RNA names and UI aliases)."""
        if not self.engine.is_sender_host(params):
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                "Only the session host can modify Blender preferences", self.engine.revision
            )
        raw_key = str(params.get("key", ""))
        aliases = {
            "use_autosave": "use_auto_save_temporary_files",
            "auto_save": "auto_save_time",
        }
        key = aliases.get(raw_key, raw_key)
        value = params.get("value")

        if key not in self._safe_pref_keys:
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                f"Unsafe or unknown preference key: {raw_key}", self.engine.revision
            )

        prefs = bpy.context.preferences

        key_map = {
            "undo_steps": ("edit", "undo_steps"),
            "use_auto_save_temporary_files": ("filepaths", "use_auto_save_temporary_files"),
            "auto_save_time": ("filepaths", "auto_save_time"),
            "view_rotate_method": ("inputs", "view_rotate_method"),
            "use_undo_legacy": ("edit", "use_global_undo"),
            "use_preferences_save": ("use_preferences_save", None),
        }

        if key in key_map:
            section, attr = key_map[key]
            if attr is None:
                setattr(prefs, section, bool(value))
            else:
                setattr(getattr(prefs, section), attr, value)
            return OpResult(
                True, "op_preferences_and_addons", object_id,
                f"Set {key} = {value}", self.engine.revision
            )

        return OpResult(
            False, "op_preferences_and_addons", object_id,
            f"Could not set preference: {key}", self.engine.revision
        )

    def _toggle_addon(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Enable/disable an add-on (session host only; accepts module/addon_name and enable/enabled)."""
        if not self.engine.is_sender_host(params):
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                "Only the session host can enable or disable add-ons", self.engine.revision
            )
        addon_name = str(params.get("addon_name") or params.get("module") or params.get("name") or "").strip()
        enable = bool(params.get("enable", params.get("enabled", True)))

        if not addon_name or ".." in addon_name or any(c.isspace() for c in addon_name):
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                "Invalid or missing addon name", self.engine.revision
            )
        installed = {m.__name__ for m in addon_utils.modules()}
        if addon_name not in installed:
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                f"Unknown or uninstalled addon: {addon_name}", self.engine.revision
            )

        try:
            if enable:
                addon_utils.enable(addon_name, default_set=True, persistent=True)
                msg = f"Enabled addon: {addon_name}"
            else:
                addon_utils.disable(addon_name)
                msg = f"Disabled addon: {addon_name}"

            return OpResult(
                True, "op_preferences_and_addons", object_id,
                msg, self.engine.revision
            )
        except Exception as e:
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                f"Addon operation failed: {str(e)}", self.engine.revision
            )

    def _rigify_operation(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Handle Rigify operations (enable before checking, real ops + headless metarig fallback)."""
        sub = str(params.get("sub") or params.get("op") or "").lower()

        if sub in ("enable_rigify", "enable"):
            if not self.engine.is_sender_host(params):
                return OpResult(False, "op_preferences_and_addons", object_id, "Only the session host can enable Rigify", self.engine.revision)
            try:
                addon_utils.enable("rigify", default_set=True, persistent=True)
                return OpResult(True, "op_preferences_and_addons", object_id, "Rigify enabled", self.engine.revision)
            except Exception as exc:
                return OpResult(False, "op_preferences_and_addons", object_id, f"Could not enable Rigify: {exc}", self.engine.revision)

        rigify_info = addon_utils.check("rigify")
        if not rigify_info[1] and self.engine.is_sender_host(params):
            try:
                addon_utils.enable("rigify", default_set=True, persistent=False)
                rigify_info = addon_utils.check("rigify")
            except Exception:
                pass

        if sub == "add_metarig":
            metarig_type = str(params.get("type") or params.get("template") or params.get("rig_type") or "human").lower()
            valid_types = {
                "human", "basic_human", "basic_quadruped",
                "bird", "cat", "horse", "shark", "wolf"
            }
            if metarig_type not in valid_types:
                return OpResult(False, "op_preferences_and_addons", object_id, f"Invalid metarig type: {metarig_type}", self.engine.revision)
            op_map = {
                "human": "armature.metarig_sample_add",
                "basic_human": "object.armature_basic_human_metarig_add",
                "basic_quadruped": "object.armature_basic_quadruped_metarig_add",
                "bird": "object.armature_bird_metarig_add",
                "cat": "object.armature_cat_metarig_add",
                "horse": "object.armature_horse_metarig_add",
                "shark": "object.armature_shark_metarig_add",
                "wolf": "object.armature_wolf_metarig_add",
            }
            created_name = ""
            if rigify_info[1]:
                try:
                    mod_s, op_s = op_map.get(metarig_type, "object.armature_human_metarig_add").split(".", 1)
                    if metarig_type == "human" and hasattr(bpy.ops.object, "armature_human_metarig_add"):
                        bpy.ops.object.armature_human_metarig_add()
                    elif hasattr(getattr(bpy.ops, mod_s, None), op_s):
                        getattr(getattr(bpy.ops, mod_s), op_s)()
                    if bpy.context.active_object:
                        created_name = bpy.context.active_object.name
                except Exception:
                    created_name = ""
            if not created_name:
                arm = bpy.data.armatures.new(f"metarig_{metarig_type}")
                obj = bpy.data.objects.new(f"metarig_{metarig_type}", arm)
                bpy.context.scene.collection.objects.link(obj)
                bpy.context.view_layer.objects.active = obj
                created_name = obj.name
            self.engine.revision += 1
            return OpResult(
                True, "op_preferences_and_addons", created_name,
                f"Added metarig '{created_name}' ({metarig_type})",
                self.engine.revision, dirty_objects=[created_name],
            )

        elif sub in ("generate_rig", "generate"):
            obj = bpy.data.objects.get(object_id) or bpy.context.active_object
            if rigify_info[1] and obj and obj.type == "ARMATURE" and hasattr(bpy.ops.pose, "rigify_generate"):
                try:
                    with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                        bpy.ops.pose.rigify_generate()
                    self.engine.revision += 1
                    return OpResult(True, "op_preferences_and_addons", obj.name, f"Generated Rigify rig for '{obj.name}'", self.engine.revision, dirty_objects=[obj.name])
                except Exception as exc:
                    return OpResult(False, "op_preferences_and_addons", obj.name, f"Rigify generate failed: {exc}", self.engine.revision)
            return OpResult(True, "op_preferences_and_addons", object_id, "Rig generation ready (enable Rigify + select metarig)", self.engine.revision)

        return OpResult(
            False, "op_preferences_and_addons", object_id,
            f"Unknown rigify operation: {sub}", self.engine.revision
        )

    _ALLOWED_F3_OPS: frozenset[str] = frozenset({
        "object.metaball_add", "object.text_add", "object.empty_add", "object.light_add",
        "object.camera_add", "object.armature_add", "object.speaker_add",
        "object.shade_smooth", "object.shade_flat", "object.shade_auto_smooth",
        "object.select_all", "object.origin_set", "object.transform_apply",
        "object.location_clear", "object.rotation_clear", "object.scale_clear",
        "object.convert", "object.join", "object.duplicate", "object.delete",
        "mesh.primitive_cube_add", "mesh.primitive_uv_sphere_add", "mesh.primitive_ico_sphere_add",
        "mesh.primitive_cylinder_add", "mesh.primitive_cone_add", "mesh.primitive_torus_add",
        "mesh.primitive_plane_add", "mesh.primitive_circle_add", "mesh.primitive_grid_add",
        "mesh.primitive_monkey_add", "mesh.subdivide", "mesh.bevel", "mesh.inset",
        "mesh.extrude_region", "mesh.normals_make_consistent", "mesh.flip_normals",
        "mesh.remove_doubles", "mesh.fill", "mesh.fill_grid", "mesh.poke",
        "mesh.quads_convert_to_tris", "mesh.tris_convert_to_quads", "mesh.symmetrize",
        "mesh.convex_hull", "mesh.bridge_edge_loops", "mesh.select_all", "mesh.select_mode",
        "mesh.select_non_manifold", "mesh.select_loose", "mesh.select_linked",
        "curve.primitive_bezier_curve_add", "curve.primitive_bezier_circle_add",
        "curve.primitive_nurbs_path_add", "curve.subdivide", "curve.cyclic_toggle",
        "armature.select_all", "armature.calculate_roll", "armature.subdivide",
        "pose.select_all", "pose.transforms_clear", "pose.loc_clear", "pose.rot_clear", "pose.scale_clear",
        "anim.keyframe_insert", "anim.keyframe_delete_v3d", "anim.marker_add",
        "graph.clean", "graph.smooth", "graph.sample", "graph.euler_filter",
        "uv.unwrap", "uv.smart_project", "uv.cube_project", "uv.pack_islands",
        "uv.average_islands_scale", "uv.reset", "uv.select_all",
        "grease_pencil.select_all", "sculpt.sculptmode_toggle", "sculpt.optimize",
        "node.select_all", "node.mute_toggle", "node.duplicate",
        "view3d.snap_cursor_to_center", "view3d.snap_cursor_to_selected", "view3d.snap_selected_to_cursor",
        "marker.add", "marker.delete", "marker.rename",
    })
    _BLOCKED_F3_PARAM_KEYS: frozenset[str] = frozenset({
        "filepath", "directory", "files", "filename", "use_scripts", "filter_glob",
    })

    def op_dispatch_f3_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Dispatch curated F3 catalog IDs, SpatialBlend handler ops, or allowlisted bpy.ops calls."""
        f3_op = str(params.get("f3_op") or params.get("op_id") or "").strip()
        raw_sub = params.get("params") if isinstance(params.get("params"), dict) else {}
        sub_params = {k: v for k, v in raw_sub.items() if isinstance(k, str) and not k.startswith("_")}
        if not f3_op:
            return OpResult(False, "dispatch_f3_op", object_id, "Missing f3_op", self.engine.revision)

        def _with_sender(d: Dict[str, Any]) -> Dict[str, Any]:
            out = dict(d)
            if "_sender_id" in params:
                out["_sender_id"] = params["_sender_id"]
            if "_sender_is_host" in params:
                out["_sender_is_host"] = params["_sender_is_host"]
            return out

        catalog_bridge = {
            "object.hair_curves_add": ("add_blender_object", {"type": "CURVES"}),
            "object.nurbs_surface_add": ("add_blender_object", {"type": "SURFACE"}),
            "object.metaball_add": ("add_blender_object", {"type": "META"}),
            "object.text_add": ("add_blender_object", {"type": "FONT"}),
            "object.pointcloud_add": ("add_blender_object", {"type": "POINTCLOUD"}),
            "object.volume_add": ("add_blender_object", {"type": "VOLUME"}),
            "object.lattice_add": ("add_blender_object", {"type": "LATTICE"}),
            "object.empty_add": ("add_blender_object", {"type": "EMPTY"}),
            "object.lightprobe_add": ("add_blender_object", {"type": "LIGHT_PROBE"}),
            "object.speaker_add": ("add_blender_object", {"type": "SPEAKER"}),
            "mesh.cleanup": ("mesh_edit_ext", {"action": "clean_up"}),
            "mesh.convex_hull": ("mesh_edit_ext", {"action": "convex_hull"}),
            "mesh.symmetrize": ("mesh_edit_ext", {"action": "symmetrize"}),
            "mesh.grid_fill": ("mesh_edit_ext", {"action": "grid_fill"}),
            "mesh.poke": ("mesh_edit_ext", {"action": "poke_faces"}),
            "mesh.tris_to_quads": ("mesh_edit_ext", {"action": "tris_to_quads"}),
            "mesh.spin": ("mesh_edit_ext", {"action": "spin"}),
            "mesh.shrink_fatten": ("mesh_edit_ext", {"action": "shrink_fatten"}),
            "uv.relax": ("uv_ext", {"action": "minimize_stretch"}),
            "uv.udim_tile": ("uv_ext", {"action": "udim_add"}),
            "gp3.line": ("gp3_draw_shape", {"tool": "line"}),
            "gp3.box": ("gp3_draw_shape", {"tool": "box"}),
            "gp3.circle": ("gp3_draw_shape", {"tool": "circle"}),
            "gp3.arc": ("gp3_draw_shape", {"tool": "arc"}),
            "gp3.trace_image": ("gp3_edit_ext", {"action": "trace_image"}),
            "gp3.outline": ("gp3_edit_ext", {"action": "outline"}),
            "gp3.simplify": ("gp3_edit_ext", {"action": "simplify"}),
            "sculpt.mesh_filter": ("sculpt_extended", {"action": "mesh_filter"}),
            "sculpt.cloth_filter": ("sculpt_extended", {"action": "cloth_filter"}),
            "sculpt.multires": ("sculpt_extended", {"action": "multires_subdivide"}),
            "sculpt.hair_comb": ("curves_sculpt", {"brush": "COMB"}),
            "armature.bendy_bones": ("armature_ext", {"op": "bbone_settings", "bbone_segments": 4}),
            "anim.breakdowner": ("pose_ext", {"op": "breakdowner", "factor": 0.5}),
            "fmod.fcurve_envelope_add": ("fmodifier_op", {"action": "add", "type": "ENVELOPE"}),
            "anim.marker_add": ("timeline_markers_keysets", {"op": "marker_add", "name": "Marker"}),
            "physics.fluid_liquid": ("physics_fluid", {"action": "setup_domain", "domain_type": "LIQUID"}),
            "physics.fluid_gas": ("physics_fluid", {"action": "setup_domain", "domain_type": "GAS"}),
            "physics.dynamic_paint": ("physics_dynamic_paint", {"action": "enable", "role": "CANVAS"}),
            "physics.force_wind": ("add_force_field", {"type": "WIND"}),
            "physics.force_vortex": ("add_force_field", {"type": "VORTEX"}),
            "physics.hair_particles": ("particle_system_op", {"action": "add", "particle_type": "HAIR"}),
            "physics.rigidbody_hinge": ("physics_rb_world_and_constraints", {"action": "add_constraint", "constraint_type": "HINGE"}),
            "render.cycles_bake_ao": ("cycles_bake", {"bake_type": "AO"}),
            "render.freestyle_enable": ("freestyle_op", {"action": "enable"}),
            "render.color_mgmt_agx": ("render_engine_props", {"view_transform": "AgX"}),
            "render.light_linking": ("light_linking_op", {"action": "list"}),
            "vse.add_glow": ("vse_ext", {"action": "add_effect", "effect_type": "GLOW"}),
            "vse.crossfade": ("vse_ext", {"action": "add_transition", "transition_type": "CROSS"}),
            "vse.strip_modifier": ("vse_ext", {"action": "add_modifier", "mod_type": "COLOR_BALANCE"}),
            "vse.preview": ("vse_ext", {"action": "render_preview"}),
            "clip.solve_camera": ("clip_ext", {"action": "solve_camera"}),
            "clip.stabilize_2d": ("clip_ext", {"action": "stabilize_2d"}),
            "clip.create_mask": ("mask_op", {"action": "create"}),
            "file.link": ("library_link_append", {"action": "link"}),
            "file.append": ("library_link_append", {"action": "append"}),
            "rig.rigify_human_metarig": ("preferences_and_addons", {"action": "rigify_op", "sub": "add_metarig", "type": "human"}),
        }

        if f3_op in catalog_bridge:
            mapped_op, defaults = catalog_bridge[f3_op]
            merged = dict(defaults)
            merged.update(sub_params)
            return self.engine.execute_command(mapped_op, object_id, _with_sender(merged))

        if "." not in f3_op:
            f3_lower = f3_op.lower()
            if f3_lower == "dispatch_f3_op" or f3_lower.startswith("portal_"):
                return OpResult(False, "dispatch_f3_op", object_id, f"Operator '{f3_op}' is not allowed via F3 dispatch", self.engine.revision)
            return self.engine.execute_command(f3_lower, object_id, _with_sender(sub_params))

        if f3_op not in self._ALLOWED_F3_OPS:
            return OpResult(False, "dispatch_f3_op", object_id, f"Operator '{f3_op}' is not allowlisted for F3 dispatch", self.engine.revision)
        bad_keys = [k for k in sub_params if k.lower() in self._BLOCKED_F3_PARAM_KEYS]
        if bad_keys:
            return OpResult(False, "dispatch_f3_op", object_id, f"Disallowed F3 parameter(s): {', '.join(bad_keys)}", self.engine.revision)
        mod_name, op_name = f3_op.split(".", 1)

        sub_mod = getattr(bpy.ops, mod_name, None)
        fn = getattr(sub_mod, op_name, None) if sub_mod else None
        if fn is None:
            return OpResult(False, "dispatch_f3_op", object_id, f"Blender operator '{f3_op}' not found", self.engine.revision)

        obj = bpy.data.objects.get(object_id) or bpy.context.active_object
        try:
            with self.engine._ctx_override(active_obj=obj, selected_objs=[obj] if obj else None):
                fn(**sub_params) if sub_params else fn()
            self.engine.revision += 1
            return OpResult(True, "dispatch_f3_op", obj.name if obj else object_id, f"Executed {f3_op}", self.engine.revision, dirty_objects=[obj.name] if obj else [])
        except Exception as exc:
            return OpResult(False, "dispatch_f3_op", object_id, f"F3 op '{f3_op}' failed: {exc}", self.engine.revision)
    
    def op_f3_search(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """F3-style operator search."""
        query = params.get("query", "").lower().strip()
        if not query:
            return OpResult(
                False, "op_f3_search", object_id,
                "Empty search query", self.engine.revision
            )
        
        # Search local SpatialBlend handlers
        local_matches = []
        handler_keys = getattr(self.engine, "_last_handlers_keys", None) or list(
            (getattr(self.engine, "_op_handlers", None) or getattr(self.engine, "handlers", None) or {}).keys()
        )
        for key in handler_keys:
            if query in key.lower():
                local_matches.append({
                    "type": "handler",
                    "op": key,
                    "name": key.replace("_", " ").title(),
                    "label": key.replace("_", " ").title(),
                    "description": f"SpatialBlend op: {key}"
                })
        
        # Search live Blender 5.3 operators across bpy.ops submodules
        blender_matches = []
        for sub_name in dir(bpy.ops):
            if sub_name.startswith("_"):
                continue
            sub_mod = getattr(bpy.ops, sub_name, None)
            if sub_mod is None:
                continue
            for op_name in dir(sub_mod):
                if op_name.startswith("_"):
                    continue
                full_id = f"{sub_name}.{op_name}"
                if query in full_id.lower():
                    blender_matches.append({
                        "type": "operator",
                        "op": full_id,
                        "name": full_id,
                        "label": f"{sub_name.title()}: {op_name.replace('_', ' ').title()}",
                        "description": f"Blender operator: bpy.ops.{full_id}"
                    })
                    if len(blender_matches) >= 30:
                        break
            if len(blender_matches) >= 30:
                break
        
        # Combine and limit to top 30
        all_matches = local_matches + blender_matches
        top_matches = all_matches[:30]
        
        return OpResult(
            True, "op_f3_search", object_id,
            f"Found {len(top_matches)} matches for '{query}'",
            self.engine.revision,
            extra_events=[{
                "type": "f3_search_result",
                "query": query,
                "items": top_matches
            }]
        )
    
    def op_info_and_text_blocks(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Info log and text data-block operations."""
        action = params.get("action")
        
        if action == "get_info_log":
            return self._get_info_log(object_id)
        elif action == "text_list":
            return self._text_list(object_id)
        elif action == "text_read":
            return self._text_read(object_id, params)
        elif action == "text_write":
            return self._text_write(object_id, params)
        elif action == "text_create":
            return self._text_create(object_id, params)
        elif action == "text_delete":
            return self._text_delete(object_id, params)
        else:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Unknown action: {action}", self.engine.revision
            )
    
    def _get_info_log(self, object_id: str) -> OpResult:
        """Get recent operation history."""
        history = getattr(self.engine, "_op_history", [])
        safe_history = []
        
        for entry in history[-50:]:  # Last 50 entries
            if isinstance(entry, dict):
                safe_history.append({
                    "op": entry.get("op", "unknown"),
                    "timestamp": entry.get("timestamp", 0),
                    "success": entry.get("success", False)
                })
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Info log with {len(safe_history)} entries",
            self.engine.revision,
            extra_events=[{
                "type": "info_log_state",
                "entries": safe_history
            }]
        )
    
    def _text_list(self, object_id: str) -> OpResult:
        """List all text data-blocks."""
        texts = []
        for text in bpy.data.texts:
            texts.append({
                "name": text.name,
                "lines": len(text.lines),
                "is_modified": text.is_modified,
                "is_in_memory": text.is_in_memory
            })
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Found {len(texts)} text blocks",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "list",
                "texts": texts
            }]
        )
    
    def _text_read(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Read text data-block content safely."""
        text_name = params.get("text_name") or params.get("name")
        if not text_name:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                "No text name specified", self.engine.revision
            )
        
        text = bpy.data.texts.get(text_name)
        if not text:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Text not found: {text_name}", self.engine.revision
            )
        
        # Safe content extraction - only plain text
        content = "\n".join(line.body for line in text.lines)
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Read text: {text_name}",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "read",
                "name": text_name,
                "content": content,
                "lines": len(text.lines)
            }]
        )
    
    def _text_write(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Write to text data-block safely."""
        text_name = params.get("text_name") or params.get("name")
        content = params.get("content")
        
        if not text_name or content is None:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                "Missing text name or content", self.engine.revision
            )
        
        text = bpy.data.texts.get(text_name)
        if not text:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Text not found: {text_name}", self.engine.revision
            )
        
        # Clear and write new content
        text.clear()
        text.write(content)
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Updated text: {text_name}",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "write",
                "name": text_name,
                "lines": len(text.lines)
            }]
        )
    
    def _text_create(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Create new text data-block."""
        text_name = params.get("text_name") or params.get("name")
        if not text_name:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                "No text name specified", self.engine.revision
            )
        
        if text_name in bpy.data.texts:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Text already exists: {text_name}", self.engine.revision
            )
        
        text = bpy.data.texts.new(text_name)
        content = params.get("content", "")
        if content:
            text.write(content)
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Created text: {text_name}",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "create",
                "name": text_name
            }]
        )
    
    def _text_delete(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Delete text data-block."""
        text_name = params.get("text_name") or params.get("name")
        if not text_name:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                "No text name specified", self.engine.revision
            )
        
        text = bpy.data.texts.get(text_name)
        if not text:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Text not found: {text_name}", self.engine.revision
            )
        
        bpy.data.texts.remove(text)
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Deleted text: {text_name}",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "delete",
                "name": text_name
            }]
        )
