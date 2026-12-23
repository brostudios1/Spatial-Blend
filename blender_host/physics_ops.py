#!/usr/bin/env python3
"""
SpatialBlend v2 — Phase 5 Stepped Physics Simulation & Cache Baking (Blender 5.3).

Features:
  - Rigid Body (`ACTIVE` / `PASSIVE`, mass, friction, restitution, collision shapes + auto rigidbody_world)
  - Cloth (`Cotton`, `Silk`, `Leather`, `Rubber` presets, quality, `pin_vertex_group`, self-collision)
  - Soft Body & Collision surfaces
  - Cooperative Non-Blocking Timer Baker (`physics_bake_start` / `physics_bake_cancel` / `tick_bake_step`)
    advancing 1-2 frames per `bpy.app.timers` tick while streaming live evaluated `SBMS` deformations
    and `physics_progress` events (strict `try/finally: eval_obj.to_mesh_clear()` hygiene!)
  - Free All Bakes / Reset to Frame 1 (`bpy.ops.ptcache.free_bake_all`)
"""

from __future__ import annotations

import logging
import math
from typing import Any

logger = logging.getLogger("spatialblend.physics_ops")

try:
    import bpy

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    HAS_BPY = False


CLOTH_PRESETS: dict[str, dict[str, float]] = {
    "cotton": {"mass": 0.30, "tension_stiffness": 15.0, "compression_stiffness": 15.0, "bending_stiffness": 0.5, "air_damping": 1.0},
    "silk": {"mass": 0.15, "tension_stiffness": 5.0, "compression_stiffness": 5.0, "bending_stiffness": 0.05, "air_damping": 1.0},
    "leather": {"mass": 0.40, "tension_stiffness": 80.0, "compression_stiffness": 80.0, "bending_stiffness": 15.0, "air_damping": 1.0},
    "rubber": {"mass": 3.00, "tension_stiffness": 15.0, "compression_stiffness": 15.0, "bending_stiffness": 25.0, "air_damping": 1.0},
}


class PhysicsOpsHandler:
    """Manages Rigid Body, Cloth, Soft Body, Collision & cooperative stepped baking."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self._baking: bool = False
        self._bake_start: int = 1
        self._bake_end: int = 120
        self._bake_cursor: int = 1
        self._frames_per_tick: int = 2

    def is_baking(self) -> bool:
        return self._baking

    def _ensure_rigidbody_world(self) -> tuple[bool, str]:
        scene = self.engine._scene()
        if scene.rigidbody_world is None:
            try:
                with self.engine._ctx_override():
                    bpy.ops.rigidbody.world_add()
            except Exception as exc:
                logger.warning("rigidbody.world_add failed: %s", exc)
                return False, str(exc)
            if scene.rigidbody_world is None:
                logger.warning("rigidbody.world_add completed without creating rigidbody_world")
                return False, "rigidbody_world not created"
        return True, ""

    def _find_physics_objects(self) -> list[Any]:
        scene = self.engine._scene()
        out: list[Any] = []
        for obj in scene.objects:
            if obj.type != "MESH":
                continue
            if obj.rigid_body is not None or any(m.type in ("CLOTH", "SOFT_BODY", "COLLISION") for m in obj.modifiers):
                out.append(obj)
        return out

    # ------------------------------------------------------------------
    # Rigid Body, Cloth, Soft Body & Collision Setup
    # ------------------------------------------------------------------

    def op_physics_set_rigidbody(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "physics_set_rigidbody", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])

        enabled = bool(params.get("enabled", True))
        scene = self.engine._scene()

        if not enabled:
            remove_err = ""
            if obj.rigid_body is not None:
                try:
                    with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                        bpy.ops.rigidbody.object_remove()
                except Exception as exc:
                    remove_err = str(exc)
            if obj.rigid_body is not None:
                return OpResult(
                    False,
                    "physics_set_rigidbody",
                    obj.name,
                    f"Failed to remove Rigid Body from '{obj.name}': {remove_err or 'poll/context failed'}",
                    self.engine.revision,
                    [],
                    [],
                )
            if scene.rigidbody_world is not None and scene.rigidbody_world.collection is not None:
                if obj.name in scene.rigidbody_world.collection.objects:
                    scene.rigidbody_world.collection.objects.unlink(obj)
            self.engine.revision += 1
            return OpResult(True, "physics_set_rigidbody", obj.name, f"Removed Rigid Body from '{obj.name}'", self.engine.revision, [obj.name], [])

        world_ok, world_err = self._ensure_rigidbody_world()
        if not world_ok:
            return OpResult(
                False,
                "physics_set_rigidbody",
                obj.name,
                f"Failed to initialize Rigid Body World for '{obj.name}': {world_err}",
                self.engine.revision,
                [],
                [],
                error=world_err,
            )
        rbw = scene.rigidbody_world
        if rbw is not None:
            if rbw.collection is None:
                rbw.collection = bpy.data.collections.new("RigidBodyWorld")
            if obj.name not in rbw.collection.objects:
                rbw.collection.objects.link(obj)
        rb_type = str(params.get("rb_type", "ACTIVE")).upper()
        if rb_type not in ("ACTIVE", "PASSIVE"):
            rb_type = "ACTIVE"
        add_err = ""
        if obj.rigid_body is None:
            try:
                with self.engine._ctx_override(active_obj=obj, selected_objs=[obj]):
                    bpy.ops.rigidbody.object_add(type=rb_type)
            except Exception as exc:
                add_err = str(exc)
        if obj.rigid_body is None:
            return OpResult(
                False,
                "physics_set_rigidbody",
                obj.name,
                f"Failed to add Rigid Body to '{obj.name}': {add_err or 'poll/context failed'}",
                self.engine.revision,
                [],
                [],
            )

        rb = obj.rigid_body
        rb.type = rb_type
        if "mass" in params:
            try:
                m_val = float(params["mass"])
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "physics_set_rigidbody", obj.name, "Invalid mass parameter", self.engine.revision, [], [])
            if not math.isfinite(m_val):
                return OpResult(False, "physics_set_rigidbody", obj.name, "Non-finite mass parameter", self.engine.revision, [], [])
            rb.mass = max(0.01, m_val)
        if "friction" in params:
            try:
                f_val = float(params["friction"])
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "physics_set_rigidbody", obj.name, "Invalid friction parameter", self.engine.revision, [], [])
            if not math.isfinite(f_val):
                return OpResult(False, "physics_set_rigidbody", obj.name, "Non-finite friction parameter", self.engine.revision, [], [])
            rb.friction = max(0.0, min(1.0, f_val))
        if "restitution" in params:
            try:
                r_val = float(params["restitution"])
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "physics_set_rigidbody", obj.name, "Invalid restitution parameter", self.engine.revision, [], [])
            if not math.isfinite(r_val):
                return OpResult(False, "physics_set_rigidbody", obj.name, "Non-finite restitution parameter", self.engine.revision, [], [])
            rb.restitution = max(0.0, min(1.0, r_val))
        shape = str(params.get("collision_shape", "")).upper()
        if shape in ("CONVEX_HULL", "MESH", "BOX", "SPHERE", "CAPSULE", "CYLINDER", "CONE"):
            rb.collision_shape = shape

        self.engine.revision += 1
        return OpResult(True, "physics_set_rigidbody", obj.name, f"Configured Rigid Body on '{obj.name}'", self.engine.revision, [], [])

    def op_physics_set_cloth(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "physics_set_cloth", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])

        enabled = bool(params.get("enabled", True))
        mod = next((m for m in obj.modifiers if m.type == "CLOTH"), None)
        if not enabled:
            if mod is not None:
                obj.modifiers.remove(mod)
            self.engine.revision += 1
            return OpResult(True, "physics_set_cloth", obj.name, f"Removed Cloth from '{obj.name}'", self.engine.revision, [obj.name], [])

        if mod is None:
            mod = obj.modifiers.new(name="Cloth", type="CLOTH")

        preset_key = str(params.get("preset", "")).lower()
        if preset_key in CLOTH_PRESETS:
            spec = CLOTH_PRESETS[preset_key]
            for attr, val in spec.items():
                if hasattr(mod.settings, attr):
                    setattr(mod.settings, attr, val)
        if "quality" in params:
            try:
                q_raw = float(params["quality"])
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "physics_set_cloth", obj.name, "Invalid cloth quality", self.engine.revision, [], [])
            if not math.isfinite(q_raw):
                return OpResult(False, "physics_set_cloth", obj.name, "Non-finite cloth quality", self.engine.revision, [], [])
            mod.settings.quality = max(1, min(20, int(round(q_raw))))
        if "pin_vertex_group" in params:
            mod.settings.vertex_group_mass = str(params["pin_vertex_group"])
        if "use_self_collision" in params:
            mod.collision_settings.use_self_collision = bool(params["use_self_collision"])

        self.engine.revision += 1
        return OpResult(True, "physics_set_cloth", obj.name, f"Configured Cloth on '{obj.name}'", self.engine.revision, [], [])

    def op_physics_set_softbody(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "physics_set_softbody", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        enabled = bool(params.get("enabled", True))
        mod = next((m for m in obj.modifiers if m.type == "SOFT_BODY"), None)
        if not enabled:
            if mod is not None:
                obj.modifiers.remove(mod)
            self.engine.revision += 1
            return OpResult(True, "physics_set_softbody", obj.name, f"Removed Soft Body from '{obj.name}'", self.engine.revision, [obj.name], [])
        if mod is None:
            mod = obj.modifiers.new(name="Softbody", type="SOFT_BODY")
        if "mass" in params and hasattr(mod.settings, "mass"):
            try:
                sm_val = float(params["mass"])
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "physics_set_softbody", obj.name, "Invalid softbody mass", self.engine.revision, [], [])
            if not math.isfinite(sm_val):
                return OpResult(False, "physics_set_softbody", obj.name, "Non-finite softbody mass", self.engine.revision, [], [])
            mod.settings.mass = max(0.01, sm_val)
        if "use_goal" in params and hasattr(mod.settings, "use_goal"):
            mod.settings.use_goal = bool(params["use_goal"])
        self.engine.revision += 1
        return OpResult(True, "physics_set_softbody", obj.name, f"Configured Soft Body on '{obj.name}'", self.engine.revision, [], [])

    def op_physics_set_collision(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        obj = self.engine._find_object(object_id)
        if obj is None or obj.type != "MESH":
            return OpResult(False, "physics_set_collision", object_id, f"Mesh '{object_id}' not found", self.engine.revision, [], [])
        enabled = bool(params.get("enabled", True))
        mod = next((m for m in obj.modifiers if m.type == "COLLISION"), None)
        if not enabled:
            if mod is not None:
                obj.modifiers.remove(mod)
            self.engine.revision += 1
            return OpResult(True, "physics_set_collision", obj.name, f"Removed Collision from '{obj.name}'", self.engine.revision, [], [])
        if mod is None:
            obj.modifiers.new(name="Collision", type="COLLISION")
        self.engine.revision += 1
        return OpResult(True, "physics_set_collision", obj.name, f"Enabled Collision surface on '{obj.name}'", self.engine.revision, [], [])

    # ------------------------------------------------------------------
    # Cooperative Non-Blocking Stepped Bake & Free All Bakes
    # ------------------------------------------------------------------

    def op_physics_bake_start(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        scene = self.engine._scene()
        try:
            b_start = max(1, int(params.get("start_frame", scene.frame_start)))
            b_end = max(b_start + 1, int(params.get("end_frame", scene.frame_end)))
            fpt = max(1, min(4, int(params.get("frames_per_tick", 2))))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "physics_bake_start", "", "Invalid physics bake frame parameters", self.engine.revision, [], [])
        self._bake_start = b_start
        self._bake_end = b_end
        self._bake_cursor = self._bake_start
        self._frames_per_tick = fpt
        self._baking = True
        scene.frame_set(self._bake_start)
        return OpResult(
            True,
            "physics_bake_start",
            "",
            f"Started stepped physics bake [{self._bake_start}..{self._bake_end}]",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "physics_progress",
                "active": True,
                "frame": self._bake_start,
                "start_frame": self._bake_start,
                "end_frame": self._bake_end,
                "progress": 0.0,
                "status": "Baking physics...",
            }],
        )

    def op_physics_bake_cancel(self, _object_id: str, _params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        self._baking = False
        return OpResult(
            True,
            "physics_bake_cancel",
            "",
            "Cancelled physics bake",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "physics_progress",
                "active": False,
                "frame": self._bake_cursor,
                "start_frame": self._bake_start,
                "end_frame": self._bake_end,
                "progress": 0.0,
                "status": "Bake cancelled",
            }],
        )

    def op_physics_free_bake(self, _object_id: str, _params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        self._baking = False
        scene = self.engine._scene()
        try:
            with self.engine._ctx_override():
                bpy.ops.ptcache.free_bake_all()
        except Exception as exc:
            logger.warning("ptcache.free_bake_all failed: %s", exc)
            return OpResult(
                False,
                "physics_free_bake",
                "",
                f"Failed to free physics bakes: {exc}",
                self.engine.revision,
                [],
                [],
                error=str(exc),
            )
        scene.frame_set(scene.frame_start)
        dirty = [o.name for o in self._find_physics_objects()]
        self.engine.revision += 1
        return OpResult(
            True,
            "physics_free_bake",
            "",
            f"Freed all physics bakes & reset to frame {scene.frame_start}",
            self.engine.revision,
            dirty,
            [],
            extra_events=[
                self.engine.anim_ops.build_timeline_state(),
                {"type": "physics_progress", "active": False, "frame": scene.frame_start, "progress": 0.0, "status": "Caches cleared"},
            ],
        )

    def tick_bake_step(self) -> tuple[list[str], dict[str, Any] | None]:
        """
        Called cooperatively by host_worker's main-thread timer.
        Advances 1-2 frames, evaluates physics depsgraph cleanly with strict to_mesh_clear() hygiene,
        and returns (dirty_object_names, physics_progress_event).
        """
        if not self._baking:
            return [], None

        scene = self.engine._scene()
        step_end = min(self._bake_end, self._bake_cursor + self._frames_per_tick - 1)
        for fr in range(self._bake_cursor, step_end + 1):
            scene.frame_set(fr)

        # Explicitly evaluate physics objects with strict try/finally memory cleanup
        phys_objs = self._find_physics_objects()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        dirty: list[str] = []
        for obj in phys_objs:
            eval_obj = obj.evaluated_get(depsgraph)
            try:
                _tmp_me = eval_obj.to_mesh()
                if _tmp_me is not None:
                    dirty.append(obj.name)
            finally:
                eval_obj.to_mesh_clear()

        self._bake_cursor = step_end + 1
        done = self._bake_cursor > self._bake_end
        if done:
            self._baking = False

        span = max(1, self._bake_end - self._bake_start)
        pct = 1.0 if done else min(0.99, float(step_end - self._bake_start) / float(span))
        evt = {
            "type": "physics_progress",
            "active": not done,
            "frame": step_end,
            "start_frame": self._bake_start,
            "end_frame": self._bake_end,
            "progress": round(pct, 3),
            "status": "Physics bake complete" if done else f"Simulating frame {step_end}/{self._bake_end}",
        }
        return dirty, evt

    @staticmethod
    def serialize_physics_meta(obj: Any) -> dict[str, Any]:
        cloth = next((m for m in obj.modifiers if m.type == "CLOTH"), None)
        soft = next((m for m in obj.modifiers if m.type == "SOFT_BODY"), None)
        coll = next((m for m in obj.modifiers if m.type == "COLLISION"), None)
        rb = getattr(obj, "rigid_body", None)
        return {
            "rigid_body": (
                {
                    "enabled": True,
                    "rb_type": str(rb.type),
                    "mass": round(float(rb.mass), 3),
                    "friction": round(float(rb.friction), 3),
                    "restitution": round(float(rb.restitution), 3),
                    "collision_shape": str(rb.collision_shape),
                }
                if rb is not None
                else {"enabled": False}
            ),
            "cloth": (
                {
                    "enabled": True,
                    "quality": int(cloth.settings.quality),
                    "pin_vertex_group": str(cloth.settings.vertex_group_mass),
                    "use_self_collision": bool(cloth.collision_settings.use_self_collision),
                }
                if cloth is not None
                else {"enabled": False}
            ),
            "soft_body": {"enabled": soft is not None},
            "collision": {"enabled": coll is not None},
        }
