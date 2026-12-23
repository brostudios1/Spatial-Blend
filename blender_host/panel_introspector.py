"""
SpatialBlend Universal Blender 5.30 RNA Panel Introspector & Allowlisted Writer.

Covers all 16 Blender 5.30 Properties Editor contexts:
  tool, render, output, view_layer, scene, world, collection, object,
  modifier, shaderfx, particle, physics, constraint, bone_constraint,
  data (context-bound across all 16 object types), bone, material, texture.
"""

from __future__ import annotations

import math
from typing import Any

import bpy
from mesh_ops import OpResult
import rna_introspector as ri


def _json_safe(val: Any) -> Any:
    if val is None or isinstance(val, (bool, int, str)):
        return val
    if isinstance(val, float):
        return val if math.isfinite(val) else 0.0
    if isinstance(val, (set, frozenset)):
        return sorted(str(x) for x in val)
    if hasattr(val, "name") and isinstance(val, bpy.types.ID):
        return str(val.name)
    if hasattr(val, "__len__") and not isinstance(val, (bytes, bytearray)):
        try:
            return [_json_safe(x) for x in list(val)]
        except Exception:
            return str(val)
    return str(val)


def introspect_struct_props(
    struct: Any,
    prop_ids: list[str] | tuple[str, ...] | None = None,
    *,
    max_props: int = 24,
    skip: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Safely introspect RNA properties of any Blender 5.3 bpy_struct."""
    if struct is None or not hasattr(struct, "bl_rna"):
        return []
    rna_props = struct.bl_rna.properties
    skip_set = skip or {"rna_type", "name", "name_full"}
    keys = list(prop_ids) if prop_ids is not None else [k for k in rna_props.keys() if k not in skip_set]
    out: list[dict[str, Any]] = []
    for pid in keys:
        if len(out) >= max_props:
            break
        if pid.startswith("_") or pid not in rna_props or not hasattr(struct, pid):
            continue
        p = rna_props[pid]
        if getattr(p, "is_hidden", False):
            continue
        ptype = p.type
        subtype = str(getattr(p, "subtype", "NONE") or "NONE")
        arr_len = int(getattr(p, "array_length", 0) or 0)
        try:
            raw_val = getattr(struct, pid)
        except Exception:
            continue
        val = _json_safe(raw_val)

        if ptype == "FLOAT":
            if arr_len in (3, 4) and subtype in ("COLOR", "COLOR_GAMMA"):
                kind = "COLOR"
            elif arr_len == 3:
                kind = "VEC3"
            elif arr_len > 0:
                continue
            else:
                kind = "FLOAT"
        elif ptype == "INT":
            if arr_len > 0:
                continue
            kind = "INT"
        elif ptype == "BOOLEAN":
            if arr_len > 0:
                continue
            kind = "BOOL"
        elif ptype == "ENUM":
            if getattr(p, "is_enum_flag", False):
                kind = "ENUM_FLAG"
            else:
                kind = "ENUM"
        elif ptype == "STRING":
            kind = "STRING"
        elif ptype == "POINTER":
            kind = "STRING"
            val = str(getattr(raw_val, "name", "") or "")
        else:
            continue

        rec: dict[str, Any] = {
            "prop": pid,
            "label": str(p.name or pid.replace("_", " ").title()),
            "kind": kind,
            "subtype": subtype,
            "value": val,
            "animatable": bool(getattr(p, "is_animatable", False)),
            "readonly": bool(getattr(p, "is_readonly", False)),
        }
        if kind in ("FLOAT", "INT"):
            smin = getattr(p, "soft_min", getattr(p, "hard_min", 0))
            smax = getattr(p, "soft_max", getattr(p, "hard_max", 1))
            if kind == "FLOAT":
                rec["soft_min"] = _json_safe(float(smin))
                rec["soft_max"] = _json_safe(float(smax))
            else:
                rec["soft_min"] = int(max(-1000000, min(1000000, smin)))
                rec["soft_max"] = int(max(-1000000, min(1000000, smax)))
        if kind in ("ENUM", "ENUM_FLAG"):
            try:
                items = list(p.enum_items)
            except Exception:
                items = []
            rec["options"] = [it.identifier for it in items]
            rec["option_labels"] = [it.name for it in items]
        out.append(rec)
    return out


def _panel(
    pid: str,
    label: str,
    rna_path: str,
    props: list[dict[str, Any]],
    *,
    icon: str = "",
    expanded: bool = True,
    card_style: str = "panel",
    subpanels: list[dict[str, Any]] | None = None,
    actions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": pid,
        "label": label,
        "icon": icon,
        "expanded": expanded,
        "card_style": card_style,
        "rna_path": rna_path,
        "props": props,
        "subpanels": subpanels or [],
        "actions": actions or [],
    }


PHYSICS_TOGGLE_DEFS = (
    ("FORCE_FIELD", "Force Field", "force_wind"),
    ("COLLISION", "Collision", "mod_physics"),
    ("CLOTH", "Cloth", "mod_cloth"),
    ("DYNAMIC_PAINT", "Dynamic Paint", "mod_dynamicpaint"),
    ("SOFT_BODY", "Soft Body", "mod_soft"),
    ("FLUID", "Fluid", "mod_fluid"),
    ("RIGID_BODY", "Rigid Body", "rigid_body"),
    ("RIGID_BODY_CONSTRAINT", "Rigid Body Constraint", "rigid_body_constraint"),
)


class PanelIntrospectorHandler:
    """Universal Blender 5.30 Properties Editor & RNA Panel Introspector."""

    def __init__(self, engine: Any = None) -> None:
        self.engine = engine

    def _rev(self) -> int:
        return int(getattr(self.engine, "revision", 0)) if self.engine else 0

    def _resolve_obj(self, object_id: str) -> Any:
        if object_id:
            o = bpy.data.objects.get(object_id)
            if o is not None:
                return o
        return getattr(bpy.context.view_layer.objects, "active", None) or (
            bpy.data.objects[0] if len(bpy.data.objects) else None
        )

    def op_get_properties_context(self, object_id: str, params: dict[str, Any]) -> OpResult:
        ctx = str(params.get("context") or params.get("tab") or "object").lower()
        obj = self._resolve_obj(object_id)
        oid = obj.name if obj is not None else str(object_id or "")
        scene = bpy.context.scene
        header_toggles: list[dict[str, Any]] = []
        panels: list[dict[str, Any]] = []

        titles = {
            "tool": "Active Tool & Workspace",
            "render": "Render Properties",
            "output": "Output Properties",
            "view_layer": "View Layer Properties",
            "scene": "Scene Properties",
            "world": "World Properties",
            "collection": "Collection Properties",
            "object": "Object Properties",
            "modifier": "Modifier Properties",
            "shaderfx": "Visual Effects (ShaderFX)",
            "particle": "Particle Properties",
            "physics": "Physics Properties",
            "constraint": "Object Constraint Properties",
            "bone_constraint": "Bone Constraint Properties",
            "data": f"Object Data ({obj.type.title() if obj else 'None'})",
            "bone": "Bone Properties",
            "material": "Material Properties",
            "texture": "Texture Properties",
        }
        if ctx not in titles:
            return OpResult(False, "get_properties_context", oid, f"Unknown Properties context: {ctx}", self._rev())

        if ctx == "tool":
            panels = self._build_tool_panels(scene)
        elif ctx == "render":
            panels = self._build_render_panels(scene)
        elif ctx == "output":
            panels = self._build_output_panels(scene)
        elif ctx == "view_layer":
            panels = self._build_view_layer_panels()
        elif ctx == "scene":
            panels = self._build_scene_panels(scene)
        elif ctx == "world":
            panels = self._build_world_panels(scene)
        elif ctx == "collection":
            panels = self._build_collection_panels(obj, scene)
        elif ctx == "object":
            panels = self._build_object_panels(obj)
        elif ctx == "modifier":
            panels = [ri.introspect_modifier_card(obj, m) for m in obj.modifiers] if obj else []
        elif ctx == "shaderfx":
            panels = [ri.introspect_shader_fx_card(obj, fx) for fx in getattr(obj, "shader_effects", ())] if obj else []
        elif ctx == "particle":
            header_toggles = [
                {"id": "add_emitter", "label": "+ Emitter", "icon": "particles", "active": False, "op": "particle_system_op", "params": {"action": "add", "particle_type": "EMITTER"}},
                {"id": "add_hair", "label": "+ Hair", "icon": "curves", "active": False, "op": "particle_system_op", "params": {"action": "add", "particle_type": "HAIR"}},
            ]
            panels = self._build_particle_panels(obj)
        elif ctx == "physics":
            header_toggles, panels = self._build_physics_panels(obj)
        elif ctx in ("constraint", "bone_constraint"):
            panels = self._build_constraint_panels(obj, ctx == "bone_constraint")
        elif ctx == "data":
            panels = self._build_data_panels(obj)
        elif ctx == "bone":
            panels = self._build_bone_panels(obj)
        elif ctx == "material":
            panels = self._build_material_panels(obj)
        elif ctx == "texture":
            panels = self._build_texture_panels()

        return OpResult(
            True,
            "get_properties_context",
            oid,
            f"Properties '{ctx}' ({len(panels)} panels)",
            self._rev(),
            extra_events=[{
                "type": "properties_context_state",
                "context": ctx,
                "object_id": oid,
                "obj_type": obj.type if obj else "",
                "title": titles[ctx],
                "header_toggles": header_toggles,
                "panels": panels,
            }],
        )

    # ------------------------------------------------------------------
    # Per-context panel builders (100% Blender 5.3 RNA grounded)
    # ------------------------------------------------------------------

    def _build_tool_panels(self, scene: Any) -> list[dict[str, Any]]:
        ts = scene.tool_settings
        panels = [
            _panel("tool_options", "Options", "scene.tool_settings", introspect_struct_props(
                ts, ["use_mesh_automerge", "double_threshold", "use_transform_correct_face_attributes",
                     "use_transform_data_origin", "use_transform_pivot_point_align", "proportional_size",
                     "proportional_edit_falloff", "transform_pivot_point"]
            ), icon="tool_settings"),
        ]
        sculpt = getattr(ts, "sculpt", None)
        if sculpt is not None:
            panels.append(_panel("tool_sculpt", "Sculpt Symmetry & Dyntopo", "scene.tool_settings.sculpt", introspect_struct_props(
                sculpt, ["use_symmetry_x", "use_symmetry_y", "use_symmetry_z", "radial_symmetry",
                         "detail_size", "detail_type_method", "gravity"]
            ), icon="sculptmode_hlt", expanded=False))
        return panels

    def _build_render_panels(self, scene: Any) -> list[dict[str, Any]]:
        r = scene.render
        panels = [
            _panel("render_engine", "Render Engine", "scene.render",
                   introspect_struct_props(r, ["engine"]), icon="scene"),
        ]
        if r.engine == "BLENDER_EEVEE" and hasattr(scene, "eevee"):
            ee = scene.eevee
            panels.append(_panel("eevee_sampling", "Sampling", "scene.eevee", introspect_struct_props(
                ee, ["taa_render_samples", "taa_samples", "use_taa_reprojection", "use_raytracing", "use_shadows"]
            ), icon="render_result"))
            panels.append(_panel("eevee_volumetrics", "Volumes & Clamping", "scene.eevee", introspect_struct_props(
                ee, ["volumetric_start", "volumetric_end", "volumetric_tile_size", "volumetric_samples",
                     "clamp_surface_direct", "clamp_surface_indirect"]
            ), expanded=False))
        elif r.engine == "CYCLES" and hasattr(scene, "cycles"):
            cy = scene.cycles
            panels.append(_panel("cycles_sampling", "Sampling", "scene.cycles", introspect_struct_props(
                cy, ["device", "samples", "preview_samples", "use_adaptive_sampling", "adaptive_threshold", "use_denoising"]
            ), icon="render_result"))
            panels.append(_panel("cycles_light_paths", "Light Paths", "scene.cycles", introspect_struct_props(
                cy, ["max_bounces", "diffuse_bounces", "glossy_bounces", "transmission_bounces",
                     "volume_bounces", "transparent_max_bounces", "caustics_reflective", "caustics_refractive"]
            ), expanded=False))
        panels.append(_panel("render_film", "Film & Motion Blur", "scene.render", introspect_struct_props(
            r, ["film_transparent", "filter_size", "use_motion_blur", "motion_blur_shutter"]
        ), expanded=False))
        panels.append(_panel("render_simplify", "Simplify & Freestyle", "scene.render", introspect_struct_props(
            r, ["use_simplify", "simplify_subdivision", "simplify_subdivision_render", "use_freestyle", "line_thickness"]
        ), expanded=False))
        panels.append(_panel("color_management", "Color Management", "scene.view_settings", introspect_struct_props(
            scene.view_settings, ["view_transform", "look", "exposure", "gamma", "use_curve_mapping"]
        ), icon="color"))
        return panels

    def _build_output_panels(self, scene: Any) -> list[dict[str, Any]]:
        r = scene.render
        return [
            _panel("output_format", "Format", "scene.render", introspect_struct_props(
                r, ["resolution_x", "resolution_y", "resolution_percentage", "pixel_aspect_x", "pixel_aspect_y", "fps", "fps_base"]
            ), icon="output"),
            _panel("output_frame_range", "Frame Range", "scene", introspect_struct_props(
                scene, ["frame_start", "frame_end", "frame_step", "frame_current"]
            )),
            _panel("output_file", "Output", "scene.render", introspect_struct_props(
                r, ["filepath", "use_file_extension", "use_overwrite", "use_compositing", "use_sequencer", "use_multiview"]
            ), subpanels=[
                _panel("output_img_fmt", "Image Settings", "scene.render.image_settings", introspect_struct_props(
                    r.image_settings, ["file_format", "color_mode", "color_depth", "compression", "quality"]
                ), expanded=True)
            ]),
        ]

    def _build_view_layer_panels(self) -> list[dict[str, Any]]:
        vl = bpy.context.view_layer
        panels = [
            _panel("vl_layer", "View Layer", "view_layer", introspect_struct_props(
                vl, ["use", "use_sky", "use_solid", "use_volumes", "use_grease_pencil", "use_freestyle", "samples"]
            ), icon="renderlayers"),
            _panel("vl_passes", "Passes", "view_layer", introspect_struct_props(
                vl, ["use_pass_combined", "use_pass_z", "use_pass_mist", "use_pass_normal",
                     "use_pass_ambient_occlusion", "use_pass_diffuse_direct", "use_pass_glossy_direct",
                     "use_pass_emit", "use_pass_environment", "use_pass_cryptomatte_object", "use_pass_cryptomatte_material"]
            )),
        ]
        if hasattr(vl, "freestyle_settings"):
            panels.append(_panel("vl_freestyle", "Freestyle", "view_layer.freestyle_settings", introspect_struct_props(
                vl.freestyle_settings, ["mode", "crease_angle", "use_culling", "use_smoothness", "sphere_radius"]
            ), expanded=False))
        return panels

    def _build_scene_panels(self, scene: Any) -> list[dict[str, Any]]:
        panels = [
            _panel("scene_main", "Scene", "scene", introspect_struct_props(
                scene, ["camera", "world", "use_gravity", "gravity", "audio_volume", "use_audio"]
            ), icon="scene_data"),
            _panel("scene_units", "Units", "scene.unit_settings", introspect_struct_props(
                scene.unit_settings, ["system", "scale_length", "use_separate", "system_rotation", "length_unit", "mass_unit", "time_unit"]
            )),
        ]
        if getattr(scene, "rigidbody_world", None) is not None:
            panels.append(_panel("scene_rbw", "Rigid Body World", "scene.rigidbody_world", introspect_struct_props(
                scene.rigidbody_world, ["enabled", "time_scale", "substeps_per_frame", "solver_iterations", "use_split_impulse"]
            )))
        return panels

    def _build_world_panels(self, scene: Any) -> list[dict[str, Any]]:
        world = scene.world
        if world is None:
            return []
        panels = [
            _panel("world_surface", "Surface & Viewport Display", "world", introspect_struct_props(
                world, ["use_nodes", "color"]
            ), icon="world"),
        ]
        if hasattr(world, "mist_settings"):
            panels.append(_panel("world_mist", "Mist Pass", "world.mist_settings", introspect_struct_props(
                world.mist_settings, ["use_mist", "start", "depth", "falloff"]
            ), expanded=False))
        return panels

    def _build_collection_panels(self, obj: Any, scene: Any) -> list[dict[str, Any]]:
        colls = [c for c in bpy.data.collections if obj and obj.name in c.objects]
        if not colls:
            colls = [scene.collection]
        return [
            _panel(f"coll_{c.name}", f"Collection: {c.name}", f"collection:{c.name}", introspect_struct_props(
                c, ["hide_select", "hide_viewport", "hide_render", "instance_offset", "color_tag"]
            ), icon="outliner_collection")
            for c in colls[:6]
        ]

    def _build_object_panels(self, obj: Any) -> list[dict[str, Any]]:
        if obj is None:
            return []
        tf_props = introspect_struct_props(obj, ["location", "rotation_euler", "scale", "dimensions"])
        # Attach lock states for Blender's per-axis padlocks
        lock_map = {"location": "lock_location", "rotation_euler": "lock_rotation", "scale": "lock_scale"}
        for p in tf_props:
            lp = lock_map.get(p["prop"])
            if lp and hasattr(obj, lp):
                p["lock_prop"] = lp
                p["locks"] = [bool(x) for x in getattr(obj, lp)]
        return [
            _panel("obj_transform", "Transform", "object", tf_props, icon="object_data"),
            _panel("obj_delta", "Delta Transform", "object", introspect_struct_props(
                obj, ["delta_location", "delta_rotation_euler", "delta_scale"]
            ), expanded=False),
            _panel("obj_relations", "Relations", "object", introspect_struct_props(
                obj, ["parent", "parent_type", "pass_index", "track_axis", "up_axis"]
            ), expanded=False),
            _panel("obj_visibility", "Visibility", "object", introspect_struct_props(
                obj, ["hide_select", "hide_viewport", "hide_render", "is_holdout", "is_shadow_catcher"]
            )),
            _panel("obj_display", "Viewport Display", "object", introspect_struct_props(
                obj, ["display_type", "show_name", "show_axis", "show_wire", "show_all_edges",
                      "show_texture_space", "show_bounds", "show_in_front", "color"]
            )),
        ]

    def _build_particle_panels(self, obj: Any) -> list[dict[str, Any]]:
        if obj is None or not getattr(obj, "particle_systems", None):
            return []
        panels = []
        for ps in obj.particle_systems:
            st = ps.settings
            rpath = f"particle:{ps.name}"
            panels.append(_panel(f"ps_{ps.name}", f"{ps.name} ({st.type})", rpath, introspect_struct_props(
                st, ["type", "count", "frame_start", "frame_end", "lifetime", "emit_from",
                     "hair_length", "hair_step", "physics_type", "mass", "particle_size", "render_type"]
            ), icon="particles"))
        return panels

    def _build_physics_panels(self, obj: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        active_set: set[str] = set()
        panels: list[dict[str, Any]] = []
        if obj is not None:
            if getattr(obj, "field", None) and getattr(obj.field, "type", "NONE") != "NONE":
                active_set.add("FORCE_FIELD")
                panels.append(_panel("phys_field", f"Force Field ({obj.field.type})", "object.field", introspect_struct_props(
                    obj.field, ["type", "shape", "strength", "flow", "noise", "falloff_type", "falloff_power", "use_max_distance", "distance_max"]
                ), icon="force_wind"))
            if getattr(obj, "collision", None) and getattr(obj.collision, "use", False):
                active_set.add("COLLISION")
                panels.append(_panel("phys_collision", "Collision", "object.collision", introspect_struct_props(
                    obj.collision, ["damping_factor", "damping_random", "friction_factor", "friction_random",
                                    "thickness_outer", "thickness_inner", "cloth_friction", "stickiness"]
                ), icon="mod_physics"))
            if getattr(obj, "rigid_body", None) is not None:
                active_set.add("RIGID_BODY")
                panels.append(_panel("phys_rb", "Rigid Body", "object.rigid_body", introspect_struct_props(
                    obj.rigid_body, ["type", "mass", "enabled", "kinematic", "collision_shape",
                                     "friction", "restitution", "use_margin", "collision_margin",
                                     "linear_damping", "angular_damping"]
                ), icon="rigid_body"))
            if getattr(obj, "rigid_body_constraint", None) is not None:
                active_set.add("RIGID_BODY_CONSTRAINT")
                panels.append(_panel("phys_rbc", "Rigid Body Constraint", "object.rigid_body_constraint", introspect_struct_props(
                    obj.rigid_body_constraint, ["type", "enabled", "disable_collisions", "use_breaking", "breaking_threshold",
                                                "use_limit_lin_x", "use_limit_ang_z", "use_spring_x"]
                ), icon="rigid_body_constraint"))
            for mod in getattr(obj, "modifiers", ()):
                if mod.type == "CLOTH" and getattr(mod, "settings", None):
                    active_set.add("CLOTH")
                    subs = []
                    if getattr(mod, "collision_settings", None):
                        subs.append(_panel(f"cloth_col_{mod.name}", "Collisions", f"modifier:{mod.name}.collision_settings", introspect_struct_props(
                            mod.collision_settings, ["use_collision", "distance_min", "friction", "use_self_collision", "self_distance_min", "self_friction"]
                        ), expanded=True))
                    panels.append(_panel(f"phys_cloth_{mod.name}", "Cloth", f"modifier:{mod.name}.settings", introspect_struct_props(
                        mod.settings, ["quality", "time_scale", "mass", "air_damping", "tension_stiffness",
                                       "compression_stiffness", "shear_stiffness", "bending_stiffness",
                                       "tension_damping", "bending_damping", "use_pressure", "uniform_pressure_force"]
                    ), icon="mod_cloth", subpanels=subs))
                elif mod.type == "FLUID":
                    active_set.add("FLUID")
                    ftype = getattr(mod, "fluid_type", "NONE")
                    fprops = introspect_struct_props(mod, ["fluid_type"])
                    subs = []
                    if ftype == "DOMAIN" and getattr(mod, "domain_settings", None):
                        subs.append(_panel(f"fluid_dom_{mod.name}", "Domain Settings", f"modifier:{mod.name}.domain_settings", introspect_struct_props(
                            mod.domain_settings, ["domain_type", "resolution_max", "time_scale", "cfl_condition", "use_adaptive_domain", "use_mesh"]
                        )))
                    elif ftype == "FLOW" and getattr(mod, "flow_settings", None):
                        subs.append(_panel(f"fluid_flow_{mod.name}", "Flow Settings", f"modifier:{mod.name}.flow_settings", introspect_struct_props(
                            mod.flow_settings, ["flow_type", "flow_behavior", "use_inflow", "surface_distance", "temperature", "density"]
                        )))
                    elif ftype == "EFFECTOR" and getattr(mod, "effector_settings", None):
                        subs.append(_panel(f"fluid_eff_{mod.name}", "Effector Settings", f"modifier:{mod.name}.effector_settings", introspect_struct_props(
                            mod.effector_settings, ["effector_type", "surface_distance", "subframes", "use_plane_init"]
                        )))
                    panels.append(_panel(f"phys_fluid_{mod.name}", f"Fluid ({ftype})", f"modifier:{mod.name}", fprops, icon="mod_fluid", subpanels=subs))
                elif mod.type == "SOFT_BODY" and getattr(mod, "settings", None):
                    active_set.add("SOFT_BODY")
                    panels.append(_panel(f"phys_sb_{mod.name}", "Soft Body", f"modifier:{mod.name}.settings", introspect_struct_props(
                        mod.settings, ["friction", "mass", "speed", "use_goal", "goal_default", "use_edges", "pull", "push", "bend"]
                    ), icon="mod_soft"))
                elif mod.type == "DYNAMIC_PAINT":
                    active_set.add("DYNAMIC_PAINT")
                    panels.append(_panel(f"phys_dp_{mod.name}", "Dynamic Paint", f"modifier:{mod.name}", introspect_struct_props(
                        mod, ["ui_type"]
                    ), icon="mod_dynamicpaint"))

        toggles = [
            {
                "id": tid,
                "label": lbl,
                "icon": ic,
                "active": tid in active_set,
                "op": "physics_toggle" if tid not in ("FLUID", "FORCE_FIELD", "DYNAMIC_PAINT") else (
                    "physics_fluid" if tid == "FLUID" else ("add_force_field" if tid == "FORCE_FIELD" else "physics_dynamic_paint")
                ),
                "params": {"kind": tid, "field_type": "WIND", "fluid_type": "FLOW", "role": "CANVAS"},
            }
            for tid, lbl, ic in PHYSICS_TOGGLE_DEFS
        ]
        return toggles, panels

    def _build_constraint_panels(self, obj: Any, is_bone: bool) -> list[dict[str, Any]]:
        if obj is None:
            return []
        owner = obj
        ccoll = None
        if is_bone and obj.type == "ARMATURE" and obj.pose and obj.data.bones.active:
            pb = obj.pose.bones.get(obj.data.bones.active.name)
            if pb:
                owner = pb
                ccoll = pb.constraints
        else:
            ccoll = obj.constraints
        if not ccoll:
            return []
        return [ri.introspect_constraint_card(owner, c, is_bone=is_bone) for c in ccoll]

    def _build_data_panels(self, obj: Any) -> list[dict[str, Any]]:
        if obj is None:
            return []
        d = obj.data
        ot = obj.type
        if ot == "MESH" and d is not None:
            return [
                _panel("mesh_remesh", "Remesh", "object.data", introspect_struct_props(
                    d, ["remesh_mode", "remesh_voxel_size", "remesh_voxel_adaptivity", "use_remesh_fix_poles",
                        "use_remesh_preserve_volume", "use_remesh_preserve_attributes"]
                ), icon="mesh_data"),
                _panel("mesh_layers", "Geometry Data & Layers", "object.data", [
                    {"prop": "_verts", "label": "Vertices", "kind": "INT", "value": len(d.vertices), "readonly": True},
                    {"prop": "_edges", "label": "Edges", "kind": "INT", "value": len(d.edges), "readonly": True},
                    {"prop": "_faces", "label": "Faces", "kind": "INT", "value": len(d.polygons), "readonly": True},
                    {"prop": "_uvs", "label": "UV Maps", "kind": "INT", "value": len(getattr(d, "uv_layers", ())), "readonly": True},
                    {"prop": "_vgroups", "label": "Vertex Groups", "kind": "INT", "value": len(obj.vertex_groups), "readonly": True},
                    {"prop": "_skeys", "label": "Shape Keys", "kind": "INT", "value": len(d.shape_keys.key_blocks) if d.shape_keys else 0, "readonly": True},
                ]),
            ]
        if ot == "CAMERA" and d is not None:
            return [
                _panel("cam_lens", "Lens", "object.data", introspect_struct_props(
                    d, ["type", "lens", "ortho_scale", "shift_x", "shift_y", "clip_start", "clip_end", "sensor_width"]
                ), icon="camera_data"),
                _panel("cam_dof", "Depth of Field", "object.data.dof", introspect_struct_props(
                    d.dof, ["use_dof", "focus_object", "focus_distance", "aperture_fstop", "aperture_blades", "aperture_rotation"]
                )),
                _panel("cam_disp", "Viewport Display", "object.data", introspect_struct_props(
                    d, ["display_size", "show_limits", "show_mist", "show_sensor", "show_name", "show_passepartout", "passepartout_alpha"]
                ), expanded=False),
            ]
        if ot == "LIGHT" and d is not None:
            return [
                _panel("light_main", "Light", "object.data", introspect_struct_props(
                    d, ["type", "color", "energy", "use_shadow", "shadow_soft_size", "spot_size", "spot_blend", "shape", "size"]
                ), icon="light_data"),
            ]
        if ot == "ARMATURE" and d is not None:
            return [
                _panel("arm_disp", "Viewport Display & Skeleton", "object.data", introspect_struct_props(
                    d, ["pose_position", "display_type", "show_names", "show_axes", "show_bone_custom_shapes", "show_bone_colors"]
                ), icon="armature_data"),
            ]
        if ot in ("CURVE", "SURFACE") and d is not None:
            return [
                _panel("curve_shape", "Shape", "object.data", introspect_struct_props(
                    d, ["dimensions", "resolution_u", "render_resolution_u", "twist_mode", "fill_mode"]
                ), icon="curve_data"),
                _panel("curve_geo", "Geometry", "object.data", introspect_struct_props(
                    d, ["offset", "extrude", "bevel_mode", "bevel_depth", "bevel_resolution", "use_fill_caps"]
                )),
            ]
        if ot == "FONT" and d is not None:
            return [
                _panel("font_shape", "Font & Geometry", "object.data", introspect_struct_props(
                    d, ["size", "shear", "extrude", "bevel_depth", "bevel_resolution", "align_x", "align_y",
                        "space_character", "space_word", "space_line"]
                ), icon="font_data"),
            ]
        if ot == "GREASEPENCIL" and d is not None:
            return [
                _panel("gp3_data", "Grease Pencil Data", "object.data", introspect_struct_props(
                    d, ["stroke_depth_order", "use_autolock_layers", "onion_mode", "ghost_before_range", "ghost_after_range", "onion_factor"]
                ), icon="outliner_ob_greasepencil"),
            ]
        if ot == "EMPTY":
            return [
                _panel("empty_disp", "Empty", "object", introspect_struct_props(
                    obj, ["empty_display_type", "empty_display_size"]
                ), icon="empty_data"),
            ]
        if d is not None:
            return [_panel("obj_data_generic", f"{ot.title()} Data", "object.data", introspect_struct_props(d, max_props=16))]
        return []

    def _build_bone_panels(self, obj: Any) -> list[dict[str, Any]]:
        if obj is None or obj.type != "ARMATURE" or obj.data is None:
            return []
        bone = obj.data.bones.active or (obj.data.bones[0] if len(obj.data.bones) else None)
        if bone is None:
            return []
        pb = obj.pose.bones.get(bone.name) if obj.pose else None
        panels = []
        if pb is not None:
            panels.append(_panel("bone_tf", f"Transform ({bone.name})", f"pose_bone:{bone.name}", introspect_struct_props(
                pb, ["location", "rotation_euler", "scale", "rotation_mode"]
            ), icon="bone_data"))
            panels.append(_panel("bone_ik", "Inverse Kinematics", f"pose_bone:{bone.name}", introspect_struct_props(
                pb, ["ik_stretch", "lock_ik_x", "lock_ik_y", "lock_ik_z", "use_ik_limit_x", "use_ik_limit_y", "use_ik_limit_z"]
            ), expanded=False))
        panels.append(_panel("bone_bbone", "Bendy Bones", f"bone:{bone.name}", introspect_struct_props(
            bone, ["bbone_segments", "bbone_x", "bbone_z", "bbone_easein", "bbone_easeout",
                   "bbone_curveinx", "bbone_curveoutx", "use_deform", "envelope_distance", "envelope_weight"]
        )))
        return panels

    def _build_material_panels(self, obj: Any) -> list[dict[str, Any]]:
        mat = obj.active_material if obj else (bpy.data.materials[0] if len(bpy.data.materials) else None)
        if mat is None:
            return []
        panels = [
            _panel("mat_main", f"Material: {mat.name}", "material", introspect_struct_props(
                mat, ["use_nodes", "diffuse_color", "metallic", "roughness", "use_backface_culling", "pass_index"]
            ), icon="material"),
        ]
        if mat.use_nodes and mat.node_tree:
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is not None:
                bprops = []
                for inp in bsdf.inputs:
                    if inp.is_linked or inp.type not in ("VALUE", "RGBA"):
                        continue
                    if inp.type == "VALUE":
                        bprops.append({
                            "prop": f"bsdf:{inp.name}",
                            "label": inp.name,
                            "kind": "FLOAT",
                            "subtype": "FACTOR" if inp.name in ("Metallic", "Roughness", "Alpha", "Transmission Weight", "Coat Weight", "Specular IOR Level") else "NONE",
                            "value": _json_safe(float(inp.default_value)),
                            "soft_min": 0.0,
                            "soft_max": 1.0 if inp.name != "IOR" else 3.0,
                            "animatable": True,
                        })
                    elif inp.type == "RGBA" and inp.name in ("Base Color", "Emission Color", "Specular Tint"):
                        bprops.append({
                            "prop": f"bsdf:{inp.name}",
                            "label": inp.name,
                            "kind": "COLOR",
                            "subtype": "COLOR",
                            "value": [float(c) for c in inp.default_value],
                            "animatable": True,
                        })
                if bprops:
                    panels.append(_panel("mat_bsdf", "Surface — Principled BSDF", "material_bsdf", bprops[:18], icon="node_material"))
        return panels

    def _build_texture_panels(self) -> list[dict[str, Any]]:
        tex = bpy.data.textures[0] if len(bpy.data.textures) else None
        if tex is None:
            return []
        return [
            _panel("tex_main", f"Texture: {tex.name}", f"texture:{tex.name}", introspect_struct_props(
                tex, ["type", "noise_scale", "noise_depth", "intensity", "contrast", "saturation", "use_color_ramp"]
            ), icon="texture"),
        ]

    # ------------------------------------------------------------------
    # Universal Safe Allowlisted RNA Writer
    # ------------------------------------------------------------------

    def _resolve_rna_target(self, obj: Any, rna_path: str) -> Any:
        scene = bpy.context.scene
        if not rna_path or "__" in rna_path:
            return None
        if rna_path == "scene":
            return scene
        if rna_path == "scene.render":
            return scene.render
        if rna_path == "scene.render.image_settings":
            return scene.render.image_settings
        if rna_path == "scene.eevee":
            return getattr(scene, "eevee", None)
        if rna_path == "scene.cycles":
            return getattr(scene, "cycles", None)
        if rna_path == "scene.view_settings":
            return scene.view_settings
        if rna_path == "scene.unit_settings":
            return scene.unit_settings
        if rna_path == "scene.tool_settings":
            return scene.tool_settings
        if rna_path == "scene.tool_settings.sculpt":
            return getattr(scene.tool_settings, "sculpt", None)
        if rna_path == "scene.cursor":
            return scene.cursor
        if rna_path == "scene.rigidbody_world":
            return getattr(scene, "rigidbody_world", None)
        if rna_path == "view_layer":
            return bpy.context.view_layer
        if rna_path == "view_layer.freestyle_settings":
            return getattr(bpy.context.view_layer, "freestyle_settings", None)
        if rna_path == "world":
            return scene.world
        if rna_path == "world.mist_settings":
            return getattr(scene.world, "mist_settings", None) if scene.world else None
        if rna_path.startswith("collection:"):
            return bpy.data.collections.get(rna_path.split(":", 1)[1])
        if rna_path == "object":
            return obj
        if rna_path == "object.data":
            return obj.data if obj else None
        if rna_path == "object.data.dof":
            return getattr(obj.data, "dof", None) if obj and obj.data else None
        if rna_path == "object.rigid_body":
            return getattr(obj, "rigid_body", None) if obj else None
        if rna_path == "object.rigid_body_constraint":
            return getattr(obj, "rigid_body_constraint", None) if obj else None
        if rna_path == "object.collision":
            return getattr(obj, "collision", None) if obj else None
        if rna_path == "object.field":
            return getattr(obj, "field", None) if obj else None
        if rna_path == "material":
            return obj.active_material if obj else (bpy.data.materials[0] if len(bpy.data.materials) else None)
        if rna_path == "material_bsdf":
            mat = obj.active_material if obj else None
            if mat and mat.use_nodes and mat.node_tree:
                return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            return None
        if rna_path.startswith("texture:"):
            return bpy.data.textures.get(rna_path.split(":", 1)[1])
        if rna_path.startswith("modifier:") and obj is not None:
            rest = rna_path.split(":", 1)[1]
            sub = ""
            if rest.endswith((".settings", ".collision_settings", ".domain_settings", ".flow_settings", ".effector_settings")):
                mname, sub = rest.rsplit(".", 1)
            else:
                mname = rest
            mod = obj.modifiers.get(mname)
            if mod is None:
                return None
            if not sub:
                return mod
            return getattr(mod, sub, None)
        if rna_path.startswith("particle:") and obj is not None:
            ps = obj.particle_systems.get(rna_path.split(":", 1)[1])
            return ps.settings if ps else None
        if rna_path.startswith("bone:") and obj is not None and obj.type == "ARMATURE":
            return obj.data.bones.get(rna_path.split(":", 1)[1])
        if rna_path.startswith("pose_bone:") and obj is not None and obj.type == "ARMATURE" and obj.pose:
            return obj.pose.bones.get(rna_path.split(":", 1)[1])
        if rna_path.startswith("vse_strip:"):
            sed = scene.sequence_editor
            if not sed:
                return None
            rest = rna_path.split(":", 1)[1]
            if rest.endswith((".transform", ".crop")):
                sname, sub = rest.rsplit(".", 1)
            else:
                sname, sub = rest, ""
            strips = getattr(sed, "strips", None) or getattr(sed, "sequences", None)
            st = strips.get(sname) if strips else None
            if st is None:
                return None
            if not sub:
                return st
            return getattr(st, sub, None)
        if rna_path.startswith("vse_mod:"):
            parts = rna_path.split(":", 2)
            sed = scene.sequence_editor
            if len(parts) == 3 and sed:
                strips = getattr(sed, "strips", None) or getattr(sed, "sequences", None)
                st = strips.get(parts[1]) if strips else None
                return st.modifiers.get(parts[2]) if st else None
        if rna_path.startswith("clip_camera:"):
            cl = bpy.data.movieclips.get(rna_path.split(":", 1)[1])
            return cl.tracking.camera if (cl is not None and getattr(cl, "tracking", None) is not None) else None
        if rna_path.startswith("clip:"):
            return bpy.data.movieclips.get(rna_path.split(":", 1)[1])
        if rna_path.startswith("mask:"):
            return bpy.data.masks.get(rna_path.split(":", 1)[1])
        if rna_path.startswith("fmodifier:"):
            tail = rna_path.split(":", 1)[1]
            rparts = tail.rsplit(":", 2)
            if len(rparts) == 3:
                owner_key, fc_s, mod_s = rparts
                owner = bpy.data.actions.get(owner_key) or bpy.data.objects.get(owner_key) or obj
                action = owner if (owner is not None and (hasattr(owner, "layers") or hasattr(owner, "fcurves"))) else (owner.animation_data.action if (owner and getattr(owner, "animation_data", None)) else None)
                if action is not None:
                    fcurves = []
                    for layer in getattr(action, "layers", ()) or ():
                        for strip in getattr(layer, "strips", ()) or ():
                            for cb in getattr(strip, "channelbags", ()) or ():
                                fcurves.extend(list(getattr(cb, "fcurves", ()) or ()))
                    if not fcurves and hasattr(action, "fcurves"):
                        fcurves = list(action.fcurves)
                    try:
                        fc_i, mod_i = int(fc_s), int(mod_s)
                        if 0 <= fc_i < len(fcurves) and 0 <= mod_i < len(fcurves[fc_i].modifiers):
                            return fcurves[fc_i].modifiers[mod_i]
                    except ValueError:
                        return None
            return None
        if rna_path.startswith("nla_strip:"):
            tail = rna_path.split(":", 1)[1]
            rparts = tail.rsplit(":", 2)
            if len(rparts) == 3:
                owner_key, ti_s, si_s = rparts
                t_obj = bpy.data.objects.get(owner_key) or obj
                ad = getattr(t_obj, "animation_data", None)
                tracks = list(getattr(ad, "nla_tracks", ()) or ()) if ad else []
                try:
                    ti, si = int(ti_s), int(si_s)
                    if 0 <= ti < len(tracks) and 0 <= si < len(tracks[ti].strips):
                        return tracks[ti].strips[si]
                except ValueError:
                    return None
            return None
        if rna_path == "outliner_filter":
            return bpy.context.view_layer or (scene.view_layers[0] if len(scene.view_layers) else None)
        if rna_path.startswith("asset_meta:"):
            parts = rna_path.split(":", 2)
            if len(parts) == 3:
                _asset_col_map = {
                    "mesh": "meshes",
                    "object": "objects",
                    "material": "materials",
                    "collection": "collections",
                    "action": "actions",
                    "node_group": "node_groups",
                    "world": "worlds",
                    "image": "images",
                    "armature": "armatures",
                    "curve": "curves",
                    "light": "lights",
                    "camera": "cameras",
                }
                key_l = parts[1].lower()
                col_name = _asset_col_map.get(key_l, key_l)
                coll = getattr(bpy.data, col_name, None)
                blk = coll.get(parts[2]) if coll is not None and hasattr(coll, "get") else None
                return getattr(blk, "asset_data", None) if blk is not None else None
            return None
        if rna_path.startswith("prefs."):
            sub = rna_path.split(".", 1)[1].lower()
            pref_aliases = {
                "interface": "view", "viewport": "view", "lights": "view", "view": "view",
                "themes": "themes",
                "editing": "edit", "animation": "edit", "edit": "edit",
                "input": "inputs", "navigation": "inputs", "inputs": "inputs",
                "keymap": "keymap", "system": "system",
                "save_load": "filepaths", "file_paths": "filepaths", "filepaths": "filepaths",
                "experimental": "experimental", "extensions": "extensions", "apps": "apps",
            }
            attr = pref_aliases.get(sub)
            if attr:
                return getattr(bpy.context.preferences, attr, None)
        if rna_path == "orientation_slot":
            slots = getattr(scene, "transform_orientation_slots", None)
            return slots[0] if slots else None
        return None

    _ALLOWED_STATIC_RNA_PATHS: frozenset[str] = frozenset({
        "scene", "scene.render", "scene.render.image_settings", "scene.eevee", "scene.cycles",
        "scene.view_settings", "scene.unit_settings", "scene.tool_settings",
        "scene.tool_settings.sculpt", "scene.cursor", "scene.rigidbody_world",
        "view_layer", "view_layer.freestyle_settings", "world", "world.mist_settings",
        "object", "object.data", "object.data.dof", "object.rigid_body",
        "object.rigid_body_constraint", "object.collision", "object.field",
        "material", "outliner_filter", "orientation_slot",
    })
    _ALLOWED_DYNAMIC_RNA_PREFIXES: tuple[str, ...] = (
        "collection:", "texture:", "modifier:", "particle:", "bone:", "pose_bone:",
        "vse_strip:", "vse_mod:", "clip_camera:", "clip:", "mask:", "fmodifier:", "nla_strip:", "asset_meta:",
    )
    _ALLOWED_STATIC_PROPS: frozenset[str] = frozenset({
        "adaptive_threshold", "air_damping", "align_x", "align_y", "angular_damping",
        "aperture_blades", "aperture_fstop", "aperture_rotation", "audio_volume",
        "author", "bevel_depth", "bevel_mode", "bevel_resolution", "blend_alpha", "blend_type",
        "breaking_threshold", "caustics_reflective", "caustics_refractive", "cfl_condition",
        "channel", "clamp_surface_direct", "clamp_surface_indirect", "clip_end", "clip_start",
        "cloth_friction", "collision_margin", "collision_shape", "color", "color_depth",
        "color_mode", "color_multiply", "color_saturation", "color_tag", "compression",
        "compression_stiffness", "contrast", "copyright", "count", "crease_angle",
        "damping_factor", "damping_random", "delta_location", "delta_rotation_euler",
        "delta_scale", "density", "depth", "description", "detail_size", "detail_type_method",
        "device", "diffuse_bounces", "diffuse_color", "dimensions", "disable_collisions",
        "display_size", "display_type", "distance_max", "distance_min", "domain_type",
        "double_threshold", "effector_type", "emit_from", "empty_display_size",
        "empty_display_type", "enabled", "energy", "engine", "envelope_distance",
        "envelope_weight", "exposure", "extrude", "falloff", "falloff_power", "falloff_type",
        "file_format", "fill_mode", "film_transparent", "filter", "filter_size", "flow",
        "flow_behavior", "flow_type", "fluid_type", "focal_length", "focus_distance", "fps",
        "fps_base", "frame_current", "frame_end", "frame_final_duration", "frame_start",
        "frame_step", "friction", "friction_factor", "friction_random", "gamma",
        "ghost_after_range", "ghost_before_range", "glossy_bounces", "goal_default", "gravity",
        "hair_length", "hair_step", "hide_render", "hide_select", "hide_viewport", "influence",
        "instance_offset", "intensity", "is_holdout", "is_shadow_catcher", "k1", "k2", "k3",
        "kinematic", "length_unit", "lens", "license", "lifetime", "line_thickness",
        "linear_damping", "location", "look", "mass", "mass_unit", "max_bounces", "metallic",
        "mode", "motion_blur_shutter", "mute", "name", "noise", "noise_depth", "noise_scale",
        "offset", "offset_x", "offset_y", "onion_factor", "onion_mode", "ortho_scale",
        "parent_type", "particle_size", "pass_index", "passepartout_alpha", "physics_type",
        "pixel_aspect_x", "pixel_aspect_y", "pose_position", "preview_samples",
        "proportional_edit_falloff", "proportional_size", "pull", "push", "quality",
        "radial_symmetry", "remesh_mode", "remesh_voxel_adaptivity", "remesh_voxel_size",
        "render_resolution_u", "render_type", "repeat", "resolution_max",
        "resolution_percentage", "resolution_u", "resolution_x", "resolution_y", "restitution",
        "rotation", "rotation_euler", "rotation_mode", "roughness", "samples", "saturation",
        "scale", "scale_length", "scale_x", "scale_y", "self_distance_min", "self_friction",
        "sensor_width", "shadow_soft_size", "shape", "shear", "shear_stiffness", "shift_x",
        "shift_y", "show_all_edges", "show_axes", "show_axis", "show_bone_colors",
        "show_bone_custom_shapes", "show_bounds", "show_in_front", "show_limits", "show_mist",
        "show_name", "show_names", "show_passepartout", "show_sensor", "show_texture_space",
        "show_wire", "simplify_subdivision", "simplify_subdivision_render", "size",
        "snap_elements_base", "snap_target", "solver_iterations", "space_character",
        "space_line", "space_word", "speed", "sphere_radius", "spot_blend", "spot_size",
        "start", "stickiness", "strength", "stroke_depth_order", "subframes",
        "substeps_per_frame", "surface_distance", "system", "system_rotation",
        "taa_render_samples", "taa_samples", "temperature", "tension_damping",
        "tension_stiffness", "thickness_inner", "thickness_outer", "time_scale", "time_unit",
        "track_axis", "transform_pivot_point", "transmission_bounces",
        "transparent_max_bounces", "twist_mode", "type", "ui_type", "uniform_pressure_force",
        "up_axis", "use", "use_adaptive_domain", "use_adaptive_sampling", "use_audio",
        "use_autolock_layers", "use_backface_culling", "use_breaking", "use_collision",
        "use_color_ramp", "use_compositing", "use_culling", "use_curve_mapping", "use_deform",
        "use_denoising", "use_dof", "use_edges", "use_file_extension", "use_fill_caps",
        "use_freestyle", "use_goal", "use_gravity", "use_grease_pencil", "use_inflow",
        "use_limit_ang_z", "use_limit_lin_x", "use_margin", "use_max_distance", "use_mesh",
        "use_mesh_automerge", "use_mist", "use_motion_blur", "use_multiview",
        "use_negative_frames", "use_nodes", "use_overwrite", "use_pass_ambient_occlusion",
        "use_pass_combined", "use_pass_cryptomatte_material", "use_pass_cryptomatte_object",
        "use_pass_diffuse_direct", "use_pass_emit", "use_pass_environment",
        "use_pass_glossy_direct", "use_pass_mist", "use_pass_normal", "use_pass_z",
        "use_plane_init", "use_pressure", "use_proportional_connected",
        "use_proportional_edit", "use_proportional_projected", "use_raytracing",
        "use_remesh_fix_poles", "use_remesh_preserve_attributes",
        "use_remesh_preserve_volume", "use_self_collision", "use_separate", "use_sequencer",
        "use_shadow", "use_shadows", "use_simplify", "use_sky", "use_smoothness", "use_snap",
        "use_snap_align_rotation", "use_snap_backface_culling", "use_snap_peel_object",
        "use_snap_rotate", "use_snap_scale", "use_snap_translate", "use_solid",
        "use_split_impulse", "use_spring_x", "use_symmetry_x", "use_symmetry_y",
        "use_symmetry_z", "use_taa_reprojection", "use_transform_correct_face_attributes",
        "use_transform_data_origin", "use_transform_pivot_point_align", "use_volumes",
        "view_transform", "volume_bounces", "volumetric_end", "volumetric_samples",
        "volumetric_start", "volumetric_tile_size", "lock_object_mode",
    })
    _BLOCKED_RNA_PROPS: frozenset[str] = frozenset({
        "filepath", "filepath_raw", "directory", "render_output", "cache_directory",
        "filename", "expression", "script", "use_scripts_auto_execute", "library",
        "override_library", "text", "command",
    })
    _SAFE_RNA_SCALAR_TYPES: frozenset[str] = frozenset({"BOOLEAN", "INT", "FLOAT", "ENUM", "STRING"})
    _BLOCKED_RNA_SUBTYPES: frozenset[str] = frozenset({"FILE_PATH", "DIR_PATH"})

    def op_set_panel_rna_prop(self, object_id: str, params: dict[str, Any]) -> OpResult:
        rna_path = str(params.get("rna_path") or "").strip()
        prop = str(params.get("prop") or "").strip()
        value = params.get("value")
        obj = self._resolve_obj(object_id)
        oid = obj.name if obj is not None else str(object_id or "")

        if not rna_path or not prop or prop.startswith("_") or "__" in rna_path or ".." in rna_path:
            return OpResult(False, "set_panel_rna_prop", oid, "Missing or invalid rna_path/prop", self._rev())
        if rna_path.startswith("prefs."):
            return OpResult(False, "set_panel_rna_prop", oid, "Writing preferences via set_panel_rna_prop is disabled; use preferences_and_addons", self._rev())

        is_static = rna_path in self._ALLOWED_STATIC_RNA_PATHS
        is_dynamic = rna_path.startswith(self._ALLOWED_DYNAMIC_RNA_PREFIXES)
        if not is_static and not is_dynamic and rna_path != "material_bsdf":
            return OpResult(False, "set_panel_rna_prop", oid, f"RNA path '{rna_path}' is not allowlisted for writing", self._rev())

        # Dedicated Outliner filter state store + live SpaceOutliner sync (BPY-21 / P1-30)
        if rna_path == "outliner_filter":
            valid_display_modes = {
                "VIEW_LAYER", "SCENES", "BLENDER_FILE", "LIBRARIES",
                "DATA_API", "ORPHAN_DATA", "LIBRARY_OVERRIDES", "SEQUENCE",
            }
            bool_filter_map = {
                "show_restrict_select": "show_restrict_column_select",
                "show_restrict_viewport": "show_restrict_column_viewport",
                "show_restrict_render": "show_restrict_column_render",
                "show_restrict_holdout": "show_restrict_column_holdout",
                "show_restrict_indirect": "show_restrict_column_indirect_only",
            }
            if self.engine is not None:
                of_state = getattr(self.engine, "_outliner_filter_state", None)
                if not isinstance(of_state, dict):
                    of_state = {
                        "display_mode": "VIEW_LAYER",
                        "show_restrict_select": True,
                        "show_restrict_viewport": True,
                        "show_restrict_render": True,
                        "show_restrict_holdout": False,
                        "show_restrict_indirect": False,
                    }
                    setattr(self.engine, "_outliner_filter_state", of_state)
            else:
                of_state = {}
            if prop == "display_mode":
                mode_val = str(value).strip().upper()
                if mode_val not in valid_display_modes:
                    return OpResult(False, "set_panel_rna_prop", oid, f"Invalid outliner display_mode: {value}", self._rev())
                of_state["display_mode"] = mode_val
                space_mode = "LIBRARIES" if mode_val == "BLENDER_FILE" else mode_val
                for scr in getattr(bpy.data, "screens", ()):
                    for area in getattr(scr, "areas", ()):
                        if area.type == "OUTLINER" and area.spaces:
                            try:
                                area.spaces[0].display_mode = space_mode
                            except Exception:
                                pass
                return OpResult(True, "set_panel_rna_prop", oid, f"Set outliner_filter.display_mode = {mode_val}", self._rev(), [])
            if prop in bool_filter_map:
                bval = bool(value)
                of_state[prop] = bval
                space_attr = bool_filter_map[prop]
                for scr in getattr(bpy.data, "screens", ()):
                    for area in getattr(scr, "areas", ()):
                        if area.type == "OUTLINER" and area.spaces:
                            try:
                                setattr(area.spaces[0], space_attr, bval)
                            except Exception:
                                pass
                return OpResult(True, "set_panel_rna_prop", oid, f"Set outliner_filter.{prop} = {bval}", self._rev(), [])
            return OpResult(False, "set_panel_rna_prop", oid, f"Unknown outliner_filter property: {prop}", self._rev())

        target = self._resolve_rna_target(obj, rna_path)
        if target is None:
            return OpResult(False, "set_panel_rna_prop", oid, f"Unresolved RNA path: {rna_path}", self._rev())

        # Special handling for Principled BSDF socket defaults
        if rna_path == "material_bsdf" and prop.startswith("bsdf:"):
            sname = prop.split(":", 1)[1]
            inp = target.inputs.get(sname)
            if inp is None:
                return OpResult(False, "set_panel_rna_prop", oid, f"BSDF input not found: {sname}", self._rev())
            try:
                if inp.type == "RGBA" and isinstance(value, (list, tuple)):
                    vals = [float(x) for x in value]
                    while len(vals) < 4:
                        vals.append(1.0)
                    inp.default_value = tuple(vals[:4])
                else:
                    inp.default_value = float(value)
                return OpResult(True, "set_panel_rna_prop", oid, f"Set {sname}", self._rev(), [oid] if oid else [])
            except Exception as exc:
                return OpResult(False, "set_panel_rna_prop", oid, f"BSDF write failed: {exc}", self._rev())
        if rna_path == "material_bsdf":
            return OpResult(False, "set_panel_rna_prop", oid, "material_bsdf requires a 'bsdf:' socket prefix", self._rev())

        prop_low = prop.lower()
        if prop_low in self._BLOCKED_RNA_PROPS or "script" in prop_low or "filepath" in prop_low:
            return OpResult(False, "set_panel_rna_prop", oid, f"Property '{prop}' is blocked from remote writing", self._rev())
        if is_static and prop not in self._ALLOWED_STATIC_PROPS:
            return OpResult(False, "set_panel_rna_prop", oid, f"Property '{rna_path}.{prop}' is not allowlisted for writing", self._rev())

        if not hasattr(target, prop):
            return OpResult(False, "set_panel_rna_prop", oid, f"Property '{prop}' not found on {rna_path}", self._rev())

        pdef = target.bl_rna.properties.get(prop) if hasattr(target, "bl_rna") else None
        if pdef is None or getattr(pdef, "is_readonly", False) or pdef.type not in self._SAFE_RNA_SCALAR_TYPES:
            return OpResult(False, "set_panel_rna_prop", oid, f"Property '{rna_path}.{prop}' is not a writable scalar RNA property", self._rev())
        if getattr(pdef, "subtype", "NONE") in self._BLOCKED_RNA_SUBTYPES:
            return OpResult(False, "set_panel_rna_prop", oid, f"File/directory path property '{rna_path}.{prop}' is blocked", self._rev())

        try:
            pt = pdef.type
            if pt == "BOOLEAN":
                if getattr(pdef, "array_length", 0) > 0 and isinstance(value, (list, tuple)):
                    setattr(target, prop, tuple(bool(x) for x in value))
                else:
                    setattr(target, prop, bool(value))
            elif pt == "INT":
                iv = float(value)
                if not math.isfinite(iv):
                    return OpResult(False, "set_panel_rna_prop", oid, f"Non-finite value for {rna_path}.{prop}", self._rev())
                setattr(target, prop, int(round(iv)))
            elif pt == "FLOAT":
                if getattr(pdef, "array_length", 0) > 0 and isinstance(value, (list, tuple)):
                    fvals = tuple(float(x) for x in value)
                    if not all(math.isfinite(x) for x in fvals):
                        return OpResult(False, "set_panel_rna_prop", oid, f"Non-finite array value for {rna_path}.{prop}", self._rev())
                    setattr(target, prop, fvals)
                else:
                    fv = float(value)
                    if not math.isfinite(fv):
                        return OpResult(False, "set_panel_rna_prop", oid, f"Non-finite value for {rna_path}.{prop}", self._rev())
                    setattr(target, prop, fv)
            elif pt == "ENUM":
                if getattr(pdef, "is_enum_flag", False) and isinstance(value, (list, tuple, set)):
                    setattr(target, prop, set(str(x) for x in value))
                else:
                    setattr(target, prop, str(value))
            elif pt == "STRING":
                setattr(target, prop, str(value))
        except Exception as exc:
            return OpResult(False, "set_panel_rna_prop", oid, f"Failed writing {rna_path}.{prop}: {exc}", self._rev())

        dirty = [oid] if (oid and rna_path.startswith(("object", "modifier:", "particle:", "material", "bone:", "pose_bone:"))) else []
        return OpResult(True, "set_panel_rna_prop", oid, f"Set {rna_path}.{prop}", self._rev(), dirty)
