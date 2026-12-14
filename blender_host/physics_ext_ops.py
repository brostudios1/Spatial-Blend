import bpy
from mesh_ops import OpResult

class PhysicsExtOpsHandler:
    def __init__(self, engine=None):
        self.engine = engine

    """Blender 5.3 Physics Extension Operations Handler"""
    
    def op_physics_rb_world_and_constraints(self, object_id: str, params: dict) -> OpResult:
        """Configure rigid body world and all 8 constraint types"""
        try:
            scene = bpy.context.scene
            obj = bpy.data.objects.get(object_id)
            
            # Configure rigid body world
            if not scene.rigidbody_world:
                scene.rigidbody_world_create()
            
            rbw = scene.rigidbody_world
            if 'substeps_per_frame' in params:
                rbw.substeps_per_frame = params['substeps_per_frame']
            if 'solver_iterations' in params:
                rbw.solver_iterations = params['solver_iterations']
            if 'time_scale' in params:
                rbw.time_scale = params['time_scale']
            if 'use_split_impulse' in params:
                rbw.use_split_impulse = params['use_split_impulse']
            if 'point_cache' in params:
                pc = params['point_cache']
                rbw.point_cache.frame_start = pc.get('frame_start', 1)
                rbw.point_cache.frame_end = pc.get('frame_end', 250)
            
            # Handle constraints
            if obj and 'constraints' in params:
                for cons_data in params['constraints']:
                    cons_type = cons_data.get('type', 'FIXED')
                    cons_name = cons_data.get('name', f'rb_constraint_{cons_type}')
                    
                    # Find or create constraint
                    constraint = None
                    for cons in obj.rigid_body_constraint:
                        if cons.name == cons_name:
                            constraint = cons
                            break
                    
                    if not constraint:
                        constraint = obj.rigid_body_constraint.new()
                        constraint.name = cons_name
                    
                    # Set constraint type
                    constraint.type = cons_type
                    
                    # Set connected objects
                    if 'object1' in cons_data:
                        constraint.object1 = bpy.data.objects.get(cons_data['object1'])
                    if 'object2' in cons_data:
                        constraint.object2 = bpy.data.objects.get(cons_data['object2'])
                    
                    # Set limits based on type
                    if cons_type in ['HINGE', 'SLIDER', 'PISTON', 'GENERIC', 'GENERIC_SPRING']:
                        if 'limit_lin_x' in cons_data:
                            constraint.limit_lin_x = cons_data['limit_lin_x']
                        if 'limit_lin_y' in cons_data:
                            constraint.limit_lin_y = cons_data['limit_lin_y']
                        if 'limit_lin_z' in cons_data:
                            constraint.limit_lin_z = cons_data['limit_lin_z']
                        if 'limit_ang_x' in cons_data:
                            constraint.limit_ang_x = cons_data['limit_ang_x']
                        if 'limit_ang_y' in cons_data:
                            constraint.limit_ang_y = cons_data['limit_ang_y']
                        if 'limit_ang_z' in cons_data:
                            constraint.limit_ang_z = cons_data['limit_ang_z']
                    
                    # Spring settings
                    if cons_type == 'GENERIC_SPRING':
                        if 'spring_stiffness_x' in cons_data:
                            constraint.spring_stiffness_x = cons_data['spring_stiffness_x']
                        if 'spring_stiffness_y' in cons_data:
                            constraint.spring_stiffness_y = cons_data['spring_stiffness_y']
                        if 'spring_stiffness_z' in cons_data:
                            constraint.spring_stiffness_z = cons_data['spring_stiffness_z']
                        if 'spring_damping_x' in cons_data:
                            constraint.spring_damping_x = cons_data['spring_damping_x']
                        if 'spring_damping_y' in cons_data:
                            constraint.spring_damping_y = cons_data['spring_damping_y']
                        if 'spring_damping_z' in cons_data:
                            constraint.spring_damping_z = cons_data['spring_damping_z']
                    
                    # Motor settings
                    if cons_type == 'MOTOR':
                        if 'motor_lin_target_velocity' in cons_data:
                            constraint.motor_lin_target_velocity = cons_data['motor_lin_target_velocity']
                        if 'motor_ang_target_velocity' in cons_data:
                            constraint.motor_ang_target_velocity = cons_data['motor_ang_target_velocity']
                        if 'use_motor_lin' in cons_data:
                            constraint.use_motor_lin = cons_data['use_motor_lin']
                        if 'use_motor_ang' in cons_data:
                            constraint.use_motor_ang = cons_data['use_motor_ang']
            
            return OpResult(ok=True, message="Rigid body world and constraints configured")
            
        except Exception as e:
            return OpResult(ok=False, message=f"Rigid body constraint error: {str(e)}")
    
    def op_physics_fluid(self, object_id: str, params: dict) -> OpResult:
        """Configure Mantaflow fluid simulation"""
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj:
                return OpResult(ok=False, message="Object not found")
            
            # Find or create fluid modifier
            fluid_mod = None
            for mod in obj.modifiers:
                if mod.type == 'FLUID':
                    fluid_mod = mod
                    break
            
            if not fluid_mod:
                fluid_mod = obj.modifiers.new(name="Fluid", type='FLUID')
            
            # Set fluid type and basic properties
            fluid_mod.fluid_type = params.get('fluid_type', 'DOMAIN')
            
            if fluid_mod.fluid_type == 'DOMAIN':
                domain = fluid_mod.domain_settings
                domain.domain_type = params.get('domain_type', 'GAS')
                if 'resolution_max' in params:
                    domain.resolution_max = params['resolution_max']
                if 'use_adaptive_domain' in params:
                    domain.use_adaptive_domain = params['use_adaptive_domain']
                if 'use_noise' in params:
                    domain.use_noise = params['use_noise']
                if 'use_mesh' in params:
                    domain.use_mesh = params['use_mesh']
                    
            elif fluid_mod.fluid_type == 'FLOW':
                flow = fluid_mod.flow_settings
                flow.flow_type = params.get('flow_type', 'SMOKE')
                flow.flow_behavior = params.get('flow_behavior', 'GEOMETRY')
                
            elif fluid_mod.fluid_type == 'EFFECTOR':
                effector = fluid_mod.effector_settings
                effector.effector_type = params.get('effector_type', 'COLLISION')
            
            return OpResult(ok=True, message="Fluid simulation configured")
            
        except Exception as e:
            return OpResult(ok=False, message=f"Fluid configuration error: {str(e)}")
    
    def op_physics_dynamic_paint(self, object_id: str, params: dict) -> OpResult:
        """Configure dynamic paint modifier"""
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj:
                return OpResult(ok=False, message="Object not found")
            
            # Find or create dynamic paint modifier
            dp_mod = None
            for mod in obj.modifiers:
                if mod.type == 'DYNAMIC_PAINT':
                    dp_mod = mod
                    break
            
            if not dp_mod:
                dp_mod = obj.modifiers.new(name="DynamicPaint", type='DYNAMIC_PAINT')
            
            # Set UI type
            dp_mod.ui_type = params.get('ui_type', 'CANVAS')
            
            if dp_mod.ui_type == 'CANVAS':
                # Configure canvas
                if 'canvas_settings' in params:
                    canvas = params['canvas_settings']
                    if 'surface_type' in canvas:
                        # Create surface
                        if not dp_mod.canvas_settings.canvas_surfaces:
                            dp_mod.canvas_settings.canvas_surfaces.new()
                        surface = dp_mod.canvas_settings.canvas_surfaces[0]
                        surface.surface_type = canvas['surface_type']
                        if 'surface_format' in canvas:
                            surface.surface_format = canvas['surface_format']
                            
            elif dp_mod.ui_type == 'BRUSH':
                # Configure brush
                if 'brush_settings' in params:
                    brush = params['brush_settings']
                    if 'color' in brush:
                        dp_mod.brush_settings.color = brush['color']
                    if 'alpha' in brush:
                        dp_mod.brush_settings.alpha = brush['alpha']
                    if 'source' in brush:
                        dp_mod.brush_settings.paint_source = brush['source']
            
            return OpResult(ok=True, message="Dynamic paint configured")
            
        except Exception as e:
            return OpResult(ok=False, message=f"Dynamic paint error: {str(e)}")
    
    def op_add_force_field(self, object_id: str, params: dict) -> OpResult:
        """Create or configure force field"""
        try:
            scene = bpy.context.scene
            
            # Set scene gravity
            if 'gravity' in params:
                scene.gravity = params['gravity']
            
            # Handle force field object
            ftype = str(params.get('field_type') or params.get('type') or 'FORCE').upper()
            obj = bpy.data.objects.get(object_id) if object_id else None
            if not obj:
                with self.engine._ctx_override():
                    bpy.ops.object.effector_add(type=ftype)
                obj = bpy.context.active_object
                if object_id and obj is not None:
                    obj.name = object_id
            elif not obj.field:
                with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                    bpy.ops.object.forcefield_toggle()

            field = obj.field
            field.type = ftype
            
            # Configure field properties based on type
            if 'strength' in params:
                field.strength = params['strength']
            if 'falloff_power' in params:
                field.falloff_power = params['falloff_power']
            if 'use_max_distance' in params:
                field.use_max_distance = params['use_max_distance']
            if 'distance_max' in params:
                field.distance_max = params['distance_max']
            
            # Type-specific configurations
            if field.type == 'WIND':
                if 'flow' in params:
                    field.flow = params['flow']
                if 'noise' in params:
                    field.noise = params['noise']
                    
            elif field.type == 'VORTEX':
                if 'rotation' in params:
                    field.rotation = params['rotation']
                    
            elif field.type == 'MAGNET':
                if 'use_power_falloff' in params:
                    field.use_power_falloff = params['use_power_falloff']
                    
            elif field.type == 'HARMONIC':
                if 'harmonic_damping' in params:
                    field.harmonic_damping = params['harmonic_damping']
                    
            elif field.type == 'TEXTURE':
                if 'texture' in params:
                    tex_name = params['texture']
                    if tex_name in bpy.data.textures:
                        field.texture = bpy.data.textures[tex_name]
                        
            elif field.type == 'GUIDE':
                if 'guide_clump_amount' in params:
                    field.guide_clump_amount = params['guide_clump_amount']
                    
            elif field.type == 'BOID':
                if 'boid_rule' in params:
                    field.boid_rule = params['boid_rule']
                    
            elif field.type == 'TURBULENCE':
                if 'turbulence' in params:
                    field.turbulence = params['turbulence']
                    
            elif field.type == 'DRAG':
                if 'linear_drag' in params:
                    field.linear_drag = params['linear_drag']
                    
            elif field.type == 'FLUID_FLOW':
                if 'flow' in params:
                    field.flow = params['flow']
            
            return OpResult(ok=True, message="Force field configured")
            
        except Exception as e:
            return OpResult(ok=False, message=f"Force field error: {str(e)}")
    
    def op_particle_system_op(self, object_id: str, params: dict) -> OpResult:
        """Handle particle system operations"""
        try:
            obj = bpy.data.objects.get(object_id)
            if not obj:
                return OpResult(ok=False, message="Object not found")
            
            action = params.get('action', 'add')
            ps_name = params.get('name', 'ParticleSystem')
            
            if action == 'remove':
                # Remove particle system
                for mod in obj.modifiers:
                    if mod.type == 'PARTICLE_SYSTEM' and mod.name == ps_name:
                        obj.modifiers.remove(mod)
                        return OpResult(ok=True, message="Particle system removed")
                return OpResult(ok=False, message="Particle system not found")
            
            # Find or create particle system
            ps_mod = None
            for mod in obj.modifiers:
                if mod.type == 'PARTICLE_SYSTEM' and mod.name == ps_name:
                    ps_mod = mod
                    break
            
            if not ps_mod:
                ps_mod = obj.modifiers.new(name=ps_name, type='PARTICLE_SYSTEM')
            
            ps = ps_mod.particle_system.settings
            
            # Configure particle system
            if 'count' in params:
                ps.count = params['count']
            if 'hair_length' in params:
                ps.hair_length = params['hair_length']
            if 'hair_step' in params:
                ps.hair_step = params['hair_step']
            if 'frame_start' in params:
                ps.frame_start = params['frame_start']
            if 'frame_end' in params:
                ps.frame_end = params['frame_end']
            if 'lifetime' in params:
                ps.lifetime = params['lifetime']
            if 'physics_type' in params:
                ps.physics_type = params['physics_type']
            if 'child_type' in params:
                ps.child_type = params['child_type']
            if 'use_hair_dynamics' in params:
                ps.use_hair_dynamics = params['use_hair_dynamics']
            if 'render_type' in params:
                ps.render_type = params['render_type']
            
            return OpResult(ok=True, message="Particle system configured")
            
        except Exception as e:
            return OpResult(ok=False, message=f"Particle system error: {str(e)}")
