#!/usr/bin/env python3
"""
SpatialBlend Modifier Stack Operations Handler (Blender 5.3).

Implements modifier and ShaderFx operations for VR panel layer:
- Modifier duplication, renaming, pinning, flag toggling
- Copy modifiers to selected objects
- Apply modifier as shape key (headless-safe)
- Modifier movement (up/down/first/last)
- Grease Pencil ShaderFx operations
- Catalog queries and universal RNA property/keyframe operations
"""

from __future__ import annotations

import math
from typing import Any

try:
    import bpy
    from mathutils import Vector

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    Vector = None  # type: ignore[assignment]
    HAS_BPY = False

from mesh_ops import OpResult
import rna_introspector as ri


class ModifierStackOpsHandler:
    """Handler for modifier and ShaderFx stack operations."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine

    # ------------------------------------------------------------------
    # 1. Modifier Operations
    # ------------------------------------------------------------------

    def op_duplicate_modifier(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Duplicate a modifier preserving all writable RNA properties."""
        if not HAS_BPY:
            return OpResult(
                ok=False,
                op="duplicate_modifier",
                object_id=object_id,
                message="Blender not available",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        obj = self.engine._find_object(object_id, allow_any=True)
        if not obj:
            return OpResult(
                ok=False,
                op="duplicate_modifier",
                object_id=object_id,
                message=f"Object '{object_id}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        modifier_name = params.get("modifier_name")
        if not modifier_name:
            return OpResult(
                ok=False,
                op="duplicate_modifier",
                object_id=object_id,
                message="Missing 'modifier_name' parameter",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        # Find the modifier
        mod = obj.modifiers.get(modifier_name)
        if not mod:
            return OpResult(
                ok=False,
                op="duplicate_modifier",
                object_id=object_id,
                message=f"Modifier '{modifier_name}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        try:
            # Create new modifier of same type
            new_name = f"{mod.name}_copy"
            new_mod = obj.modifiers.new(name=new_name, type=mod.type)

            # Copy all writable RNA properties
            for prop in mod.bl_rna.properties:
                if prop.identifier in {"rna_type", "name", "type"} or prop.is_readonly:
                    continue

                try:
                    value = getattr(mod, prop.identifier)
                    setattr(new_mod, prop.identifier, value)
                except (AttributeError, TypeError):
                    continue

            # Handle Geometry Nodes sockets
            if mod.type == "NODES" and hasattr(mod, "node_group") and mod.node_group:
                for item in mod.node_group.interface.items_tree:
                    if item.item_type == "SOCKET" and item.in_out == "INPUT":
                        try:
                            new_mod[item.identifier] = mod[item.identifier]
                        except (KeyError, TypeError):
                            pass

            return OpResult(
                ok=True,
                op="duplicate_modifier",
                object_id=object_id,
                message=f"Duplicated modifier '{modifier_name}' as '{new_name}'",
                revision=self.engine.revision,
                dirty_objects=[object_id],
                removed_objects=[],
            )

        except Exception as e:
            return OpResult(
                ok=False,
                op="duplicate_modifier",
                object_id=object_id,
                message=f"Failed to duplicate modifier: {str(e)}",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

    def op_rename_modifier(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Rename a modifier."""
        if not HAS_BPY:
            return OpResult(
                ok=False,
                op="rename_modifier",
                object_id=object_id,
                message="Blender not available",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        obj = self.engine._find_object(object_id, allow_any=True)
        if not obj:
            return OpResult(
                ok=False,
                op="rename_modifier",
                object_id=object_id,
                message=f"Object '{object_id}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        modifier_name = params.get("modifier_name")
        new_name = params.get("new_name")
        if not modifier_name or not new_name:
            return OpResult(
                ok=False,
                op="rename_modifier",
                object_id=object_id,
                message="Missing 'modifier_name' or 'new_name' parameter",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        mod = obj.modifiers.get(modifier_name)
        if not mod:
            return OpResult(
                ok=False,
                op="rename_modifier",
                object_id=object_id,
                message=f"Modifier '{modifier_name}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        try:
            mod.name = new_name
            return OpResult(
                ok=True,
                op="rename_modifier",
                object_id=object_id,
                message=f"Renamed modifier to '{new_name}'",
                revision=self.engine.revision,
                dirty_objects=[object_id],
                removed_objects=[],
            )
        except Exception as e:
            return OpResult(
                ok=False,
                op="rename_modifier",
                object_id=object_id,
                message=f"Failed to rename modifier: {str(e)}",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

    def op_pin_modifier(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Toggle or set modifier's use_pin_to_last flag."""
        if not HAS_BPY:
            return OpResult(
                ok=False,
                op="pin_modifier",
                object_id=object_id,
                message="Blender not available",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        obj = self.engine._find_object(object_id, allow_any=True)
        if not obj:
            return OpResult(
                ok=False,
                op="pin_modifier",
                object_id=object_id,
                message=f"Object '{object_id}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        modifier_name = params.get("modifier_name")
        if not modifier_name:
            return OpResult(
                ok=False,
                op="pin_modifier",
                object_id=object_id,
                message="Missing 'modifier_name' parameter",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        mod = obj.modifiers.get(modifier_name)
        if not mod:
            return OpResult(
                ok=False,
                op="pin_modifier",
                object_id=object_id,
                message=f"Modifier '{modifier_name}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        try:
            if "value" in params:
                # Set to specific value
                mod.use_pin_to_last = bool(params["value"])
            else:
                # Toggle
                mod.use_pin_to_last = not mod.use_pin_to_last

            return OpResult(
                ok=True,
                op="pin_modifier",
                object_id=object_id,
                message=f"Set pin_to_last to {mod.use_pin_to_last}",
                revision=self.engine.revision,
                dirty_objects=[object_id],
                removed_objects=[],
            )
        except Exception as e:
            return OpResult(
                ok=False,
                op="pin_modifier",
                object_id=object_id,
                message=f"Failed to set pin flag: {str(e)}",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

    def op_toggle_modifier_flag(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Toggle any modifier header flag."""
        if not HAS_BPY:
            return OpResult(
                ok=False,
                op="toggle_modifier_flag",
                object_id=object_id,
                message="Blender not available",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        obj = self.engine._find_object(object_id, allow_any=True)
        if not obj:
            return OpResult(
                ok=False,
                op="toggle_modifier_flag",
                object_id=object_id,
                message=f"Object '{object_id}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        modifier_name = params.get("modifier_name")
        flag_name = params.get("flag_name")
        if not modifier_name or not flag_name:
            return OpResult(
                ok=False,
                op="toggle_modifier_flag",
                object_id=object_id,
                message="Missing 'modifier_name' or 'flag_name' parameter",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        mod = obj.modifiers.get(modifier_name)
        if not mod:
            return OpResult(
                ok=False,
                op="toggle_modifier_flag",
                object_id=object_id,
                message=f"Modifier '{modifier_name}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        valid_flags = {
            "show_viewport",
            "show_render",
            "show_in_editmode",
            "show_on_cage",
            "show_expanded",
            "use_pin_to_last",
        }

        if flag_name not in valid_flags:
            return OpResult(
                ok=False,
                op="toggle_modifier_flag",
                object_id=object_id,
                message=f"Invalid flag '{flag_name}'",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        try:
            current = getattr(mod, flag_name, False)
            setattr(mod, flag_name, not current)

            return OpResult(
                ok=True,
                op="toggle_modifier_flag",
                object_id=object_id,
                message=f"Toggled {flag_name} to {not current}",
                revision=self.engine.revision,
                dirty_objects=[object_id],
                removed_objects=[],
            )
        except Exception as e:
            return OpResult(
                ok=False,
                op="toggle_modifier_flag",
                object_id=object_id,
                message=f"Failed to toggle flag: {str(e)}",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

    def op_copy_modifier_to_selected(self, object_id: str, params: dict[str, Any]) -> OpResult:
        """Copy modifier settings to all other selected compatible objects."""
        if not HAS_BPY:
            return OpResult(
                ok=False,
                op="copy_modifier_to_selected",
                object_id=object_id,
                message="Blender not available",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        source_obj = self.engine._find_object(object_id, allow_any=True)
        if not source_obj:
            return OpResult(
                ok=False,
                op="copy_modifier_to_selected",
                object_id=object_id,
                message=f"Source object '{object_id}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        modifier_name = params.get("modifier_name")
        if not modifier_name:
            return OpResult(
                ok=False,
                op="copy_modifier_to_selected",
                object_id=object_id,
                message="Missing 'modifier_name' parameter",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        source_mod = source_obj.modifiers.get(modifier_name)
        if not source_mod:
            return OpResult(
                ok=False,
                op="copy_modifier_to_selected",
                object_id=object_id,
                message=f"Modifier '{modifier_name}' not found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        # Get selected objects (excluding source)
        selected_objs = [
            o for o in bpy.context.selected_objects
            if o != source_obj and o.type == source_obj.type
        ]

        if not selected_objs:
            return OpResult(
                ok=False,
                op="copy_modifier_to_selected",
                object_id=object_id,
                message="No compatible selected objects found",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

        dirty_objects = []
        for target_obj in selected_objs:
            try:
                # Create new modifier
                new_name = f"{source_mod.name}_copy"
                new_mod = target_obj.modifiers.new(name=new_name, type=source_mod.type)

                # Copy all writable RNA properties
                for prop in source_mod.bl_rna.properties:
                    if prop.identifier in {"rna_type", "name", "type"} or prop.is_readonly:
                        continue

                    try:
                        value = getattr(source_mod, prop.identifier)
                        setattr(new_mod, prop.identifier, value)
                    except (AttributeError, TypeError):
                        continue

                # Handle Geometry Nodes sockets
                if source_mod.type == "NODES" and hasattr(source_mod, "node_group") and source_mod.node_group:
                    for item in source_mod.node_group.interface.items_tree:
                        if item.item_type == "SOCKET" and item.in_out == "INPUT":
                            try:
                                new_mod[item.identifier] = source_mod[item.identifier]
                            except (KeyError, TypeError):
                                pass

                dirty_objects.append(target_obj.name)

            except Exception:
                continue

        if dirty_objects:
            return OpResult(
                ok=True,
                op="copy_modifier_to_selected",
                object_id=object_id,
                message=f"Copied modifier to {len(dirty_objects)} objects",
                revision=self.engine.revision,
                dirty_objects=dirty_objects,
                removed_objects=[],
            )
        else:
            return OpResult(
                ok=False,
                op="copy_modifier_to_selected",
                object_id=object_id,
                message="Failed to copy modifier to any objects",
                revision=self.engine.revision,
                dirty_objects=[],
                removed_objects=[],
            )

    def op_apply_modifier_as_shapekey(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import bpy
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'MESH':
            return OpResult.make_err(f"Object {object_id} not found or not mesh")
        mod_name = params.get("modifier_name")
        mod = obj.modifiers.get(mod_name)
        if not mod:
            return OpResult.make_err(f"Modifier {mod_name} not found")

        # Store viewport states and ALWAYS restore in finally
        viewport_states = {m.name: m.show_viewport for m in obj.modifiers}
        eval_coords: list[float] | None = None
        eval_vert_count = 0
        base_vert_count = len(obj.data.vertices)
        try:
            for m in obj.modifiers:
                m.show_viewport = (m.name == mod.name)

            bpy.context.view_layer.update()
            depsgraph = bpy.context.evaluated_depsgraph_get()
            depsgraph.update()

            eval_obj = obj.evaluated_get(depsgraph)
            eval_mesh = eval_obj.to_mesh()
            try:
                eval_vert_count = len(eval_mesh.vertices)
                if eval_vert_count == base_vert_count:
                    eval_coords = [0.0] * (eval_vert_count * 3)
                    eval_mesh.vertices.foreach_get("co", eval_coords)
            finally:
                eval_obj.to_mesh_clear()
        finally:
            for m in obj.modifiers:
                if m.name in viewport_states:
                    m.show_viewport = viewport_states[m.name]
            bpy.context.view_layer.update()

        if eval_coords is None:
            return OpResult(
                False,
                "apply_modifier_as_shapekey",
                obj.name,
                f"Cannot apply topology-changing modifier '{mod_name}' as shape key "
                f"(evaluated {eval_vert_count} verts vs base {base_vert_count} verts)",
                self.engine.revision,
                [],
                [],
            )

        # Ensure Basis shape key only AFTER vertex-count validation succeeds
        if not obj.data.shape_keys:
            obj.shape_key_add(name="Basis", from_mix=False)

        sk_name = f"SK_{mod.name}"
        sk = obj.shape_key_add(name=sk_name, from_mix=False)
        sk.data.foreach_set("co", eval_coords)

        obj.modifiers.remove(mod)
        self.engine.revision += 1

        return OpResult.make_ok(
            f"Applied {mod_name} as shape key {sk_name}",
            op="apply_modifier_as_shapekey",
            object_id=obj.name,
            revision=self.engine.revision,
            dirty=[obj.name],
        )

    def op_move_modifier_ext(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import bpy
        obj = bpy.data.objects.get(object_id)
        if not obj:
            return OpResult.make_err(f"Object {object_id} not found")
        mod_name = params.get("modifier_name")
        direction = params.get("direction")
        mod = obj.modifiers.get(mod_name)
        if not mod:
            return OpResult.make_err(f"Modifier {mod_name} not found")
        
        idx = list(obj.modifiers).index(mod)
        if direction == "up":
            target = max(0, idx - 1)
        elif direction == "down":
            target = min(len(obj.modifiers) - 1, idx + 1)
        elif direction == "first":
            target = 0
        elif direction == "last":
            target = len(obj.modifiers) - 1
        else:
            return OpResult.make_err(f"Invalid direction {direction}")
        
        obj.modifiers.move(idx, target)
        return OpResult.make_ok(f"Moved {mod_name} {direction}")

    def op_add_shader_fx(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import bpy
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'GREASEPENCIL':
            return OpResult.make_err(f"Object {object_id} not found or not grease pencil")
        fx_type = params.get("fx_type")
        if fx_type not in ["FX_BLUR", "FX_COLORIZE", "FX_FLIP", "FX_GLOW", "FX_PIXEL", "FX_RIM", "FX_SHADOW", "FX_SWIRL", "FX_WAVE"]:
            return OpResult.make_err(f"Invalid shader fx type {fx_type}")
        
        fx_name = str(params.get("name") or fx_type.replace("FX_", "").title())
        fx = obj.shader_effects.new(name=fx_name, type=fx_type)
        return OpResult.make_ok(f"Added {fx_type} shader fx '{fx.name}'", op="add_shader_fx", object_id=obj.name)

    def op_remove_shader_fx(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import bpy
        obj = bpy.data.objects.get(object_id)
        if not obj:
            return OpResult.make_err(f"Object {object_id} not found")
        fx_name = params.get("fx_name")
        fx = obj.shader_effects.get(fx_name)
        if not fx:
            return OpResult.make_err(f"Shader fx {fx_name} not found")
        
        obj.shader_effects.remove(fx)
        return OpResult.make_ok(f"Removed shader fx {fx_name}")

    def op_toggle_shader_fx(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import bpy
        obj = bpy.data.objects.get(object_id)
        if not obj:
            return OpResult.make_err(f"Object {object_id} not found")
        fx_name = params.get("fx_name")
        fx = obj.shader_effects.get(fx_name)
        if not fx:
            return OpResult.make_err(f"Shader fx {fx_name} not found")
        
        fx.show_viewport = not fx.show_viewport
        state = "on" if fx.show_viewport else "off"
        return OpResult.make_ok(f"Toggled {fx_name} viewport {state}")

    def op_move_shader_fx(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import bpy
        obj = bpy.data.objects.get(object_id)
        if not obj:
            return OpResult.make_err(f"Object {object_id} not found")
        fx_name = params.get("fx_name")
        direction = params.get("direction")
        fx = obj.shader_effects.get(fx_name)
        if not fx:
            return OpResult.make_err(f"Shader fx {fx_name} not found")
        
        idx = list(obj.shader_effects).index(fx)
        if direction == "up":
            target = max(0, idx - 1)
        elif direction == "down":
            target = min(len(obj.shader_effects) - 1, idx + 1)
        elif direction == "first":
            target = 0
        elif direction == "last":
            target = len(obj.shader_effects) - 1
        else:
            return OpResult.make_err(f"Invalid direction {direction}")
        
        if idx != target:
            with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
                bpy.ops.object.shaderfx_move_to_index(shaderfx=fx.name, index=target)
        return OpResult.make_ok(f"Moved {fx_name} {direction}")

    def op_rename_shader_fx(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import bpy
        obj = bpy.data.objects.get(object_id)
        if not obj:
            return OpResult.make_err(f"Object {object_id} not found")
        fx_name = params.get("fx_name")
        new_name = params.get("new_name")
        fx = obj.shader_effects.get(fx_name)
        if not fx:
            return OpResult.make_err(f"Shader fx {fx_name} not found")
        
        fx.name = new_name
        return OpResult.make_ok(f"Renamed {fx_name} to {new_name}")

    def op_get_modifier_catalog(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import rna_introspector as ri
        import bpy
        obj = bpy.data.objects.get(object_id)
        obj_type = obj.type if obj else params.get("obj_type", "MESH")
        catalog = ri.get_modifier_catalog(obj_type)
        return OpResult.make_ok(
            f"Modifier catalog for {obj_type}",
            extra_events=[{
                "type": "catalog_result",
                "catalog": "modifier",
                "object_id": object_id,
                "obj_type": obj_type,
                "items": catalog
            }]
        )

    def op_get_shader_fx_catalog(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import rna_introspector as ri
        catalog = ri.get_shader_fx_catalog()
        return OpResult.make_ok(
            "Shader fx catalog",
            extra_events=[{
                "type": "catalog_result",
                "catalog": "shader_fx",
                "object_id": object_id,
                "obj_type": "GREASEPENCIL",
                "items": catalog
            }]
        )

    def op_get_constraint_catalog(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import rna_introspector as ri
        is_bone = params.get("is_bone", False)
        catalog = ri.get_constraint_catalog(is_bone)
        return OpResult.make_ok(
            f"Constraint catalog (bone={is_bone})",
            extra_events=[{
                "type": "catalog_result",
                "catalog": "constraint",
                "object_id": object_id,
                "obj_type": "OBJECT",
                "items": catalog
            }]
        )

    def op_set_struct_rna_prop(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import rna_introspector as ri
        import bpy
        target_type = params.get("target")
        prop_name = params.get("prop_name") or params.get("prop")
        value = params.get("value")
        
        # Resolve target struct
        struct = None
        if target_type == "object":
            struct = bpy.data.objects.get(object_id)
        elif target_type == "modifier":
            obj = bpy.data.objects.get(object_id)
            mod_name = params.get("modifier_name")
            struct = obj.modifiers.get(mod_name) if obj else None
        elif target_type == "shader_fx":
            obj = bpy.data.objects.get(object_id)
            fx_name = params.get("fx_name")
            struct = obj.shader_effects.get(fx_name) if obj else None
        elif target_type == "constraint":
            obj = bpy.data.objects.get(object_id)
            con_name = params.get("constraint_name")
            owner = obj
            if obj and str(params.get("owner_type", "OBJECT")).upper() == "BONE":
                owner = obj.pose.bones.get(str(params.get("bone_name", ""))) if obj.pose else None
            struct = owner.constraints.get(con_name) if owner else None
        elif target_type == "data":
            obj = bpy.data.objects.get(object_id)
            struct = obj.data if obj else None
        elif target_type == "scene":
            struct = bpy.context.scene
        elif target_type == "render":
            struct = bpy.context.scene.render
        elif target_type == "eevee":
            struct = bpy.context.scene.eevee
        elif target_type == "cycles":
            struct = bpy.context.scene.cycles
        elif target_type == "world":
            struct = bpy.context.scene.world
        elif target_type == "color_management":
            struct = bpy.context.scene.view_settings
        elif target_type == "output":
            struct = bpy.context.scene.render
        elif target_type == "view_layer":
            struct = bpy.context.view_layer
        elif target_type == "rigidbody_world":
            struct = bpy.context.scene.rigidbody_world
        elif target_type == "physics_cloth":
            obj = bpy.data.objects.get(object_id)
            struct = obj.modifiers.get("Cloth") if obj else None
        elif target_type == "physics_softbody":
            obj = bpy.data.objects.get(object_id)
            struct = obj.modifiers.get("Softbody") if obj else None
        elif target_type == "physics_collision":
            obj = bpy.data.objects.get(object_id)
            struct = obj.modifiers.get("Collision") if obj else None
        elif target_type == "physics_fluid":
            obj = bpy.data.objects.get(object_id)
            struct = obj.modifiers.get("Fluid") if obj else None
        elif target_type == "physics_dynamic_paint":
            obj = bpy.data.objects.get(object_id)
            struct = obj.modifiers.get("DynamicPaint") if obj else None
        elif target_type == "particle":
            obj = bpy.data.objects.get(object_id)
            struct = obj.particle_systems.active if obj else None
        elif target_type == "freestyle_linestyle":
            scene = bpy.context.scene
            vl = getattr(bpy.context, "view_layer", None) or (
                scene.view_layers[0] if len(scene.view_layers) > 0 else None
            )
            ls = None
            if vl is not None:
                fs = getattr(vl, "freestyle_settings", None)
                if fs is not None:
                    lineset_name = params.get("lineset_name")
                    ls = fs.linesets.get(lineset_name) if lineset_name else fs.linesets.active
            struct = ls.linestyle if ls is not None else None
        elif target_type == "strip_modifier":
            se = bpy.context.scene.sequence_editor
            seq = None
            if se is not None:
                strip_name = params.get("strip_name")
                strips = getattr(se, "strips_all", None) or getattr(se, "strips", None)
                if strip_name and strips is not None:
                    seq = strips.get(strip_name)
                else:
                    seq = se.active_strip
            mod_name = params.get("modifier_name")
            struct = seq.modifiers.get(mod_name) if (seq is not None and mod_name) else None
        elif target_type == "fmodifier":
            fcurve = None
            owner_obj = bpy.data.objects.get(object_id) if object_id else None
            dp = params.get("data_path")
            if owner_obj is not None and dp:
                arr_idx = params.get("array_index")
                for fc in ri.iter_action_fcurves(owner_obj):
                    if fc.data_path != dp:
                        continue
                    if arr_idx is not None and fc.array_index != int(arr_idx):
                        continue
                    fcurve = fc
                    break
            if fcurve is None:
                fcurve = getattr(bpy.context, "active_fcurve", None)
            if fcurve is not None:
                mod_name = params.get("modifier_name")
                mod_idx = params.get("modifier_index")
                if mod_name is not None:
                    for m in fcurve.modifiers:
                        if m.name == mod_name or m.type == mod_name:
                            struct = m
                            break
                elif mod_idx is not None:
                    idx_int = int(mod_idx)
                    if 0 <= idx_int < len(fcurve.modifiers):
                        struct = fcurve.modifiers[idx_int]
        
        if not struct:
            return OpResult.make_err(f"Target struct {target_type} not found")

        def _has_non_finite(val: Any) -> bool:
            if isinstance(val, float):
                return not math.isfinite(val)
            if isinstance(val, (list, tuple)):
                return any(_has_non_finite(v) for v in val)
            if isinstance(val, dict):
                return any(_has_non_finite(v) for v in val.values())
            return False

        base_prop = str(prop_name or "").split("[", 1)[0].strip()
        rprop = struct.bl_rna.properties.get(base_prop) if hasattr(struct, "bl_rna") else None

        # Reject non-finite float writes (NaN / +/-Inf)
        if _has_non_finite(value):
            return OpResult.make_err(
                f"Non-finite value rejected for property '{prop_name}'",
                op="set_struct_rna_prop",
                object_id=object_id,
                revision=self.engine.revision if self.engine is not None else 0,
            )
        if rprop is not None and getattr(rprop, "type", "") in ("FLOAT", "INT") and isinstance(value, str):
            try:
                if not math.isfinite(float(value)):
                    return OpResult.make_err(
                        f"Non-finite value rejected for property '{prop_name}'",
                        op="set_struct_rna_prop",
                        object_id=object_id,
                        revision=self.engine.revision if self.engine is not None else 0,
                    )
            except (TypeError, ValueError, OverflowError):
                pass

        # Guard filesystem path/directory RNA properties for non-host callers
        base_low = base_prop.lower()
        is_path_prop = (
            base_low in {
                "filepath", "filepath_raw", "file_path", "directory",
                "render_output", "cache_directory", "filename",
            }
            or "filepath" in base_low
            or "file_path" in base_low
            or "directory" in base_low
            or (rprop is not None and getattr(rprop, "subtype", "") in ("FILE_PATH", "DIR_PATH"))
        )
        is_host = (
            self.engine.is_sender_host(params)
            if (self.engine is not None and hasattr(self.engine, "is_sender_host"))
            else True
        )
        if is_path_prop and not is_host:
            return OpResult.make_err(
                f"Path property '{prop_name}' is restricted to the session host",
                op="set_struct_rna_prop",
                object_id=object_id,
                revision=self.engine.revision if self.engine is not None else 0,
            )

        success, msg = ri.apply_rna_prop_value(struct, prop_name, value)
        if success:
            return OpResult.make_ok(f"Set {prop_name} = {value}")
        else:
            return OpResult.make_err(f"Failed to set property: {msg}")

    def op_toggle_rna_keyframe(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        import rna_introspector as ri
        import bpy
        owner_id = None
        data_path = params.get("data_path") or params.get("prop")
        if not data_path:
            return OpResult.make_err("Missing data_path/prop")
        
        # Resolve owner_id from object_id and target_type
        target_type = params.get("target_type") or params.get("target") or "object"
        if target_type == "object":
            owner_id = bpy.data.objects.get(object_id)
        elif target_type == "modifier":
            obj = bpy.data.objects.get(object_id)
            mod_name = params.get("modifier_name")
            if obj and mod_name:
                owner_id = obj
                data_path = f'modifiers["{mod_name}"].{data_path}'
        elif target_type == "shader_fx":
            obj = bpy.data.objects.get(object_id)
            fx_name = params.get("fx_name")
            if obj and fx_name:
                owner_id = obj
                data_path = f'shader_effects["{fx_name}"].{data_path}'
        elif target_type == "constraint":
            obj = bpy.data.objects.get(object_id)
            con_name = params.get("constraint_name")
            if obj and con_name:
                owner_id = obj
                data_path = f'constraints["{con_name}"].{data_path}'
        elif target_type == "data":
            obj = bpy.data.objects.get(object_id)
            if obj:
                owner_id = obj.data
        elif target_type == "scene":
            owner_id = bpy.context.scene
        elif target_type == "bone":
            obj = bpy.data.objects.get(object_id)
            bone_name = params.get("bone_name")
            if obj and bone_name and obj.pose and obj.pose.bones.get(bone_name) is not None:
                owner_id = obj
                if not str(data_path).startswith("pose.bones["):
                    safe_bone = str(bone_name).replace("\\", "\\\\").replace('"', '\\"')
                    data_path = f'pose.bones["{safe_bone}"].{data_path}'
        
        if not owner_id:
            return OpResult.make_err(f"Owner {target_type} not found")
        
        scene = bpy.context.scene
        success, is_keyed_after, msg = ri.toggle_rna_keyframe(owner_id, data_path, scene.frame_current)
        if success:
            state = "keyed" if is_keyed_after else "unkeyed"
            return OpResult.make_ok(f"{data_path} {state} at frame {scene.frame_current}")
        else:
            return OpResult.make_err(f"Keyframe toggle failed: {msg}")
