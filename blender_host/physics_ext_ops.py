"""Blender 5.3 Physics Extension Operations Handler."""

from __future__ import annotations

from typing import Any
import bpy
from mesh_ops import OpResult


class _NullCtx:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *_args: Any) -> bool:
        return False


class PhysicsExtOpsHandler:
    """Blender 5.3 Physics Extension Operations Handler."""

    def __init__(self, engine: Any = None) -> None:
        self.engine = engine

    def _revision(self) -> int:
        return int(getattr(self.engine, "revision", 0))

    def _bump(self) -> int:
        if self.engine is not None and hasattr(self.engine, "revision"):
            self.engine.revision += 1
        return self._revision()

    def _ok(self, op_name: str, object_id: str, msg: str, dirty: list[str] | None = None, extra_events: list[dict[str, Any]] | None = None) -> OpResult:
        return OpResult(
            True,
            op_name,
            object_id,
            msg,
            self._revision(),
            dirty_objects=list(dirty or []),
            extra_events=list(extra_events or []),
        )

    def _fail(self, op_name: str, object_id: str, msg: str) -> OpResult:
        return OpResult(False, op_name, object_id, msg, self._revision(), dirty_objects=[])

    def _ctx(self, active_obj: Any = None, selected: list[Any] | None = None) -> Any:
        if self.engine is not None and hasattr(self.engine, "_ctx_override"):
            return self.engine._ctx_override(active_obj=active_obj, selected_objs=selected)
        return _NullCtx()

    def op_physics_rb_world_and_constraints(self, object_id: str, params: dict[str, Any]) -> OpResult:
        op_name = "physics_rb_world_and_constraints"
        try:
            scene = bpy.context.scene
            obj = bpy.data.objects.get(object_id) if object_id else None
            dirty: list[str] = []

            if scene.rigidbody_world is None:
                with self._ctx():
                    bpy.ops.rigidbody.world_add()

            rbw = scene.rigidbody_world
            if rbw is not None:
                if "substeps_per_frame" in params:
                    rbw.substeps_per_frame = int(params["substeps_per_frame"])
                if "solver_iterations" in params:
                    rbw.solver_iterations = int(params["solver_iterations"])
                if "time_scale" in params:
                    rbw.time_scale = float(params["time_scale"])
                if "use_split_impulse" in params:
                    rbw.use_split_impulse = bool(params["use_split_impulse"])
                if isinstance(params.get("point_cache"), dict):
                    pc = params["point_cache"]
                    rbw.point_cache.frame_start = int(pc.get("frame_start", 1))
                    rbw.point_cache.frame_end = int(pc.get("frame_end", 250))

            action = str(params.get("action", "")).lower()

            if action == "connect":
                obj1 = bpy.data.objects.get(str(params.get("object1", "")))
                obj2 = bpy.data.objects.get(str(params.get("object2", "")))
                if obj1 is None or obj2 is None:
                    return self._fail(op_name, object_id, "connect requires valid object1 and object2")
                ctype = str(params.get("constraint_type") or "FIXED").upper()
                if ctype not in ("FIXED", "POINT", "HINGE", "SLIDER", "PISTON", "GENERIC", "GENERIC_SPRING", "MOTOR"):
                    ctype = "FIXED"
                host = obj1
                if host.rigid_body_constraint is None:
                    with self._ctx(active_obj=host, selected=[host]):
                        bpy.ops.rigidbody.constraint_add(type=ctype)
                constraint = host.rigid_body_constraint
                if constraint is None:
                    return self._fail(op_name, object_id, "Failed to create rigid body constraint")
                constraint.type = ctype
                constraint.object1 = obj1
                constraint.object2 = obj2
                if "use_breaking" in params:
                    constraint.use_breaking = bool(params["use_breaking"])
                if "breaking_threshold" in params:
                    constraint.breaking_threshold = float(params["breaking_threshold"])
                self._bump()
                return self._ok(op_name, object_id, f"Connected '{obj1.name}' <-> '{obj2.name}' ({ctype})", [obj1.name, obj2.name])

            if action == "calculate_mass":
                if obj is None:
                    return self._fail(op_name, object_id, "calculate_mass requires target object")
                if obj.rigid_body is None:
                    with self._ctx(active_obj=obj, selected=[obj]):
                        bpy.ops.rigidbody.object_add(type="ACTIVE")
                rb = obj.rigid_body
                if rb is None:
                    return self._fail(op_name, object_id, "Rigid body unavailable on target")
                if "density" in params:
                    rb.mass = max(0.001, float(params["density"]))
                elif "material_preset" in params:
                    try:
                        with self._ctx(active_obj=obj, selected=[obj]):
                            bpy.ops.rigidbody.mass_calculate(material=str(params["material_preset"]))
                    except Exception:
                        rb.mass = max(0.001, float(params.get("fallback_mass", 1.0)))
                self._bump()
                return self._ok(op_name, obj.name, f"Rigid body mass={rb.mass:.3f}", [obj.name])

            if action == "bake_to_keyframes":
                if obj is None:
                    return self._fail(op_name, object_id, "bake_to_keyframes requires target object")
                if obj.rigid_body is None:
                    with self._ctx(active_obj=obj, selected=[obj]):
                        bpy.ops.rigidbody.object_add(type="ACTIVE")
                frame_start = int(params.get("frame_start", scene.frame_start))
                frame_end = int(params.get("frame_end", min(scene.frame_start + 5, scene.frame_end)))
                try:
                    with self._ctx(active_obj=obj, selected=[obj]):
                        bpy.ops.rigidbody.bake_to_keyframes(frame_start=frame_start, frame_end=frame_end)
                except Exception:
                    for f in range(frame_start, frame_end + 1):
                        scene.frame_set(f)
                        obj.keyframe_insert("location", frame=f)
                        obj.keyframe_insert("rotation_euler", frame=f)
                self._bump()
                return self._ok(op_name, obj.name, f"Rigid body baked [{frame_start}..{frame_end}]", [obj.name])

            if action == "free_bake":
                try:
                    with self._ctx():
                        bpy.ops.ptcache.free_bake_all()
                except Exception:
                    pass
                self._bump()
                return self._ok(op_name, object_id, "Physics caches freed", dirty)

            cons_list: list[dict[str, Any]] = []
            if action == "add_constraint":
                cons_list.append(params)
            if isinstance(params.get("constraints"), list):
                cons_list.extend(params["constraints"])

            if obj is not None and cons_list:
                for cons_data in cons_list:
                    self._apply_rb_constraint(obj, cons_data)
                dirty.append(obj.name)

            self._bump()
            return self._ok(op_name, object_id, "Rigid body world and constraints configured", dirty)
        except Exception as exc:
            return self._fail(op_name, object_id, f"Rigid body constraint error: {exc}")

    def _apply_rb_constraint(self, obj: Any, cons_data: dict[str, Any]) -> None:
        cons_type = str(cons_data.get("constraint_type") or cons_data.get("type") or "FIXED").upper()
        constraint = obj.rigid_body_constraint
        if constraint is None:
            with self._ctx(active_obj=obj, selected=[obj]):
                bpy.ops.rigidbody.constraint_add(type=cons_type)
            constraint = obj.rigid_body_constraint
        if constraint is None:
            return

        constraint.type = cons_type
        if "object1" in cons_data:
            constraint.object1 = bpy.data.objects.get(str(cons_data["object1"]))
        if "object2" in cons_data:
            constraint.object2 = bpy.data.objects.get(str(cons_data["object2"]))
        if "use_breaking" in cons_data:
            constraint.use_breaking = bool(cons_data["use_breaking"])
        if "breaking_threshold" in cons_data:
            constraint.breaking_threshold = float(cons_data["breaking_threshold"])

        for key in (
            "use_limit_lin_x", "use_limit_lin_y", "use_limit_lin_z",
            "limit_lin_x_lower", "limit_lin_x_upper", "limit_lin_y_lower", "limit_lin_y_upper",
            "limit_lin_z_lower", "limit_lin_z_upper",
            "use_limit_ang_x", "use_limit_ang_y", "use_limit_ang_z",
            "limit_ang_x_lower", "limit_ang_x_upper", "limit_ang_y_lower", "limit_ang_y_upper",
            "limit_ang_z_lower", "limit_ang_z_upper",
            "use_spring_x", "use_spring_y", "use_spring_z",
            "spring_stiffness_x", "spring_stiffness_y", "spring_stiffness_z",
            "spring_damping_x", "spring_damping_y", "spring_damping_z",
            "use_motor_lin", "use_motor_ang",
            "motor_lin_target_velocity", "motor_ang_target_velocity",
            "motor_lin_max_impulse", "motor_ang_max_impulse",
        ):
            if key in cons_data and hasattr(constraint, key):
                setattr(constraint, key, cons_data[key])

    def op_physics_fluid(self, object_id: str, params: dict[str, Any]) -> OpResult:
        op_name = "physics_fluid"
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj:
                return self._fail(op_name, object_id, "Object not found")

            action = str(params.get("action", "")).lower()
            if action == "quick_effect":
                effect = str(params.get("effect", "QUICK_LIQUID")).upper()
                scene = bpy.context.scene
                created: list[str] = []
                if effect in ("QUICK_LIQUID", "QUICK_SMOKE"):
                    domain_mod = next((m for m in obj.modifiers if m.type == "FLUID"), None) or obj.modifiers.new(name="Fluid", type="FLUID")
                    domain_mod.fluid_type = "DOMAIN"
                    if domain_mod.domain_settings is not None:
                        domain_mod.domain_settings.domain_type = "LIQUID" if effect == "QUICK_LIQUID" else "GAS"
                    created.append(obj.name)
                    flow_name = str(params.get("flow_object") or f"{obj.name}_Flow")
                    flow_obj = bpy.data.objects.get(flow_name)
                    if flow_obj is None:
                        flow_obj = bpy.data.objects.new(flow_name, bpy.data.meshes.new(flow_name))
                        scene.collection.objects.link(flow_obj)
                    flow_mod = next((m for m in flow_obj.modifiers if m.type == "FLUID"), None) or flow_obj.modifiers.new(name="Fluid", type="FLUID")
                    flow_mod.fluid_type = "FLOW"
                    if flow_mod.flow_settings is not None:
                        flow_mod.flow_settings.flow_type = "LIQUID" if effect == "QUICK_LIQUID" else "SMOKE"
                        flow_mod.flow_settings.flow_behavior = "GEOMETRY"
                    created.append(flow_obj.name)
                elif effect == "QUICK_FUR":
                    hair_name = str(params.get("hair_object") or f"{obj.name}_Hair")
                    hair_obj = bpy.data.objects.get(hair_name)
                    if hair_obj is None:
                        hair_obj = bpy.data.objects.new(hair_name, bpy.data.meshes.new(hair_name))
                        scene.collection.objects.link(hair_obj)
                    if not any(m.type == "NODES" for m in hair_obj.modifiers):
                        hair_obj.modifiers.new(name="Hair", type="NODES")
                    created.append(hair_obj.name)
                elif effect == "QUICK_EXPLODE":
                    ps_mod = next((m for m in obj.modifiers if m.type == "PARTICLE_SYSTEM"), None) or obj.modifiers.new(name="ExplodeParticles", type="PARTICLE_SYSTEM")
                    ps = ps_mod.particle_system.settings
                    ps.type = "EMITTER"
                    ps.count = int(params.get("count", 100))
                    ps.frame_start = int(params.get("frame_start", scene.frame_start))
                    ps.frame_end = int(params.get("frame_end", scene.frame_start + 10))
                    if not any(m.type == "EXPLODE" for m in obj.modifiers):
                        obj.modifiers.new(name="Explode", type="EXPLODE")
                    created.append(obj.name)
                else:
                    return self._fail(op_name, object_id, f"Unknown quick_effect: {effect}")
                self._bump()
                return self._ok(op_name, object_id, f"Quick effect '{effect}' created", created)

            fluid_mod = next((m for m in obj.modifiers if m.type == "FLUID"), None)
            if fluid_mod is None:
                fluid_mod = obj.modifiers.new(name="Fluid", type="FLUID")

            fluid_mod.fluid_type = str(params.get("fluid_type", "DOMAIN")).upper()
            if fluid_mod.fluid_type == "DOMAIN" and fluid_mod.domain_settings:
                domain = fluid_mod.domain_settings
                domain.domain_type = str(params.get("domain_type", "GAS")).upper()
                if "resolution_max" in params:
                    domain.resolution_max = int(params["resolution_max"])
                if "use_adaptive_domain" in params:
                    domain.use_adaptive_domain = bool(params["use_adaptive_domain"])
                if "use_noise" in params:
                    domain.use_noise = bool(params["use_noise"])
                if "use_mesh" in params:
                    domain.use_mesh = bool(params["use_mesh"])
            elif fluid_mod.fluid_type == "FLOW" and fluid_mod.flow_settings:
                flow = fluid_mod.flow_settings
                flow.flow_type = str(params.get("flow_type", "SMOKE")).upper()
                flow.flow_behavior = str(params.get("flow_behavior", "GEOMETRY")).upper()
            elif fluid_mod.fluid_type == "EFFECTOR" and fluid_mod.effector_settings:
                effector = fluid_mod.effector_settings
                effector.effector_type = str(params.get("effector_type", "COLLISION")).upper()

            self._bump()
            return self._ok(op_name, object_id, "Fluid simulation configured", [obj.name])
        except Exception as exc:
            return self._fail(op_name, object_id, f"Fluid configuration error: {exc}")

    def op_physics_dynamic_paint(self, object_id: str, params: dict[str, Any]) -> OpResult:
        op_name = "physics_dynamic_paint"
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj:
                return self._fail(op_name, object_id, "Object not found")

            dp_mod = next((m for m in obj.modifiers if m.type == "DYNAMIC_PAINT"), None)
            if dp_mod is None:
                dp_mod = obj.modifiers.new(name="DynamicPaint", type="DYNAMIC_PAINT")

            role = str(params.get("ui_type") or params.get("role") or "CANVAS").upper()
            if role not in ("CANVAS", "BRUSH"):
                role = "CANVAS"
            dp_mod.ui_type = role

            if role == "CANVAS" and dp_mod.canvas_settings is None:
                with self._ctx(active_obj=obj, selected=[obj]):
                    bpy.ops.dpaint.type_toggle(type="CANVAS")
            elif role == "BRUSH" and dp_mod.brush_settings is None:
                with self._ctx(active_obj=obj, selected=[obj]):
                    bpy.ops.dpaint.type_toggle(type="BRUSH")

            if role == "CANVAS":
                if dp_mod.canvas_settings is None:
                    return self._fail(op_name, object_id, "Failed to initialize Dynamic Paint canvas settings")
                canvas = params.get("canvas_settings") or {}
                surfaces = dp_mod.canvas_settings.canvas_surfaces
                if len(surfaces) == 0:
                    try:
                        with self._ctx(active_obj=obj, selected=[obj]):
                            bpy.ops.dpaint.surface_slot_add()
                    except Exception:
                        pass
                    surfaces = dp_mod.canvas_settings.canvas_surfaces
                if len(surfaces) > 0:
                    surface = surfaces[0]
                    if "surface_type" in canvas:
                        stype = str(canvas["surface_type"]).upper()
                        if stype == "WAVES":
                            stype = "WAVE"
                        surface.surface_type = stype
                    if "surface_format" in canvas:
                        surface.surface_format = str(canvas["surface_format"]).upper()
            elif role == "BRUSH":
                if dp_mod.brush_settings is None:
                    return self._fail(op_name, object_id, "Failed to initialize Dynamic Paint brush settings")
                brush = params.get("brush_settings") or {}
                if "color" in brush:
                    dp_mod.brush_settings.paint_color = tuple(brush["color"])[:3]
                if "alpha" in brush:
                    dp_mod.brush_settings.paint_alpha = float(brush["alpha"])
                if "source" in brush:
                    dp_mod.brush_settings.paint_source = str(brush["source"]).upper()

            self._bump()
            return self._ok(op_name, object_id, "Dynamic paint configured", [obj.name])
        except Exception as exc:
            return self._fail(op_name, object_id, f"Dynamic paint error: {exc}")

    def op_add_force_field(self, object_id: str, params: dict[str, Any]) -> OpResult:
        op_name = "add_force_field"
        try:
            scene = bpy.context.scene
            if "gravity" in params:
                scene.gravity = tuple(params["gravity"])[:3]

            raw_ftype = str(params.get("field_type") or params.get("type") or "FORCE").upper()
            effector_type = "FLUID" if raw_ftype in ("FLUID", "FLUID_FLOW") else raw_ftype
            field_type = "FLUID_FLOW" if raw_ftype in ("FLUID", "FLUID_FLOW") else raw_ftype
            obj = bpy.data.objects.get(object_id) if object_id else None
            if obj is None:
                with self._ctx():
                    bpy.ops.object.effector_add(type=effector_type)
                obj = bpy.context.active_object
                if object_id and obj is not None:
                    obj.name = object_id
            elif obj.field is None or obj.field.type == "NONE":
                with self._ctx(active_obj=obj, selected=[obj]):
                    bpy.ops.object.forcefield_toggle()

            if obj is None or obj.field is None:
                return self._fail(op_name, object_id, "Force field object unavailable")

            field = obj.field
            field.type = field_type
            for key in (
                "strength", "flow", "noise", "falloff_type", "falloff_power",
                "use_min_distance", "distance_min", "use_max_distance", "distance_max",
                "shape", "seed", "radial_factor", "inflow",
            ):
                if key in params and hasattr(field, key):
                    setattr(field, key, params[key])

            self._bump()
            return self._ok(op_name, obj.name, f"Force field '{field_type}' configured", [obj.name])
        except Exception as exc:
            return self._fail(op_name, object_id, f"Force field error: {exc}")

    def op_particle_system_op(self, object_id: str, params: dict[str, Any]) -> OpResult:
        op_name = "particle_system_op"
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj:
                return self._fail(op_name, object_id, "Object not found")

            action = str(params.get("action", "add")).lower()
            ps_name = str(params.get("name", "ParticleSystem"))

            if action == "remove":
                for mod in list(obj.modifiers):
                    if mod.type == "PARTICLE_SYSTEM" and (not ps_name or mod.name == ps_name):
                        obj.modifiers.remove(mod)
                        self._bump()
                        return self._ok(op_name, object_id, "Particle system removed", [obj.name])
                return self._fail(op_name, object_id, "Particle system not found")

            ps_mod = next((m for m in obj.modifiers if m.type == "PARTICLE_SYSTEM" and m.name == ps_name), None)
            if ps_mod is None:
                ps_mod = obj.modifiers.new(name=ps_name, type="PARTICLE_SYSTEM")

            ps = ps_mod.particle_system.settings
            if action == "boids_setup":
                ps.type = "EMITTER"
                ps.physics_type = "BOIDS"
                if getattr(ps, "boids", None) is not None:
                    boids = ps.boids
                    for k in ("use_flight", "use_land", "use_climb", "air_speed_max", "land_speed_max"):
                        if k in params and hasattr(boids, k):
                            setattr(boids, k, params[k])
                self._bump()
                return self._ok(op_name, object_id, f"Boids particle system '{ps_mod.name}' configured", [obj.name])

            if action == "particle_edit_stroke":
                tool = str(params.get("tool", "COMB")).upper()
                pe = getattr(bpy.context.tool_settings, "particle_edit", None)
                if pe is not None and hasattr(pe, "tool") and tool in ("NONE", "COMB", "SMOOTH", "ADD", "LENGTH", "PUFF", "CUT", "WEIGHT"):
                    pe.tool = tool
                if tool == "LENGTH" and "factor" in params:
                    ps.hair_length = max(0.01, float(ps.hair_length) * float(params["factor"]))
                elif tool == "CUT":
                    ps.hair_length = max(0.01, float(ps.hair_length) * float(params.get("cut_factor", 0.7)))
                self._bump()
                return self._ok(op_name, object_id, f"Particle edit '{tool}' applied", [obj.name])

            ptype = str(params.get("particle_type") or params.get("type") or "").upper()
            if ptype in ("HAIR", "EMITTER"):
                ps.type = ptype

            for key in (
                "count", "hair_length", "hair_step", "frame_start", "frame_end",
                "lifetime", "physics_type", "child_type", "use_hair_dynamics", "render_type",
            ):
                if key in params and hasattr(ps, key):
                    setattr(ps, key, params[key])

            self._bump()
            return self._ok(op_name, object_id, f"Particle system '{ps_mod.name}' ({ps.type}) configured", [obj.name])
        except Exception as exc:
            return self._fail(op_name, object_id, f"Particle system error: {exc}")

    def op_physics_toggle(self, object_id: str, params: dict[str, Any]) -> OpResult:
        op_name = "physics_toggle"
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj:
                return self._fail(op_name, object_id, "Object not found")

            kind = str(params.get("kind") or params.get("physics_type") or params.get("type") or "").upper()
            if not kind:
                return self._fail(op_name, object_id, "Missing physics kind")

            enable_arg = params.get("enabled")
            dirty = [obj.name]

            if kind in ("COLLISION", "CLOTH", "SOFT_BODY", "FLUID", "DYNAMIC_PAINT"):
                existing = [m for m in obj.modifiers if m.type == kind]
                should_enable = (not existing) if enable_arg is None else bool(enable_arg)
                if should_enable and not existing:
                    obj.modifiers.new(name=kind.title().replace("_", ""), type=kind)
                elif not should_enable and existing:
                    for mod in existing:
                        obj.modifiers.remove(mod)
            elif kind == "RIGID_BODY":
                should_enable = (obj.rigid_body is None) if enable_arg is None else bool(enable_arg)
                with self._ctx(active_obj=obj, selected=[obj]):
                    if should_enable and obj.rigid_body is None:
                        bpy.ops.rigidbody.object_add(type=str(params.get("rb_type", "ACTIVE")).upper())
                    elif not should_enable and obj.rigid_body is not None:
                        bpy.ops.rigidbody.object_remove()
            elif kind == "RIGID_BODY_CONSTRAINT":
                should_enable = (obj.rigid_body_constraint is None) if enable_arg is None else bool(enable_arg)
                with self._ctx(active_obj=obj, selected=[obj]):
                    if should_enable and obj.rigid_body_constraint is None:
                        bpy.ops.rigidbody.constraint_add(type=str(params.get("constraint_type", "FIXED")).upper())
                    elif not should_enable and obj.rigid_body_constraint is not None:
                        bpy.ops.rigidbody.constraint_remove()
            elif kind == "FORCE_FIELD":
                has_ff = obj.field is not None and obj.field.type != "NONE"
                should_enable = (not has_ff) if enable_arg is None else bool(enable_arg)
                with self._ctx(active_obj=obj, selected=[obj]):
                    if should_enable and not has_ff:
                        bpy.ops.object.forcefield_toggle()
                    elif not should_enable and has_ff:
                        bpy.ops.object.forcefield_toggle()
            else:
                return self._fail(op_name, object_id, f"Unknown physics kind: {kind}")

            self._bump()
            return self._ok(op_name, obj.name, f"Toggled physics '{kind}'", dirty)
        except Exception as exc:
            return self._fail(op_name, object_id, f"Physics toggle error: {exc}")
