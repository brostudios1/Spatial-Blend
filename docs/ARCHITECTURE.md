# SpatialBlend v2 — System Architecture

SpatialBlend v2 follows **"The Splittening"** 3-tier architecture so Godot maintains a rock-solid 90–120Hz OpenXR render loop while Blender 5.3 remains the authoritative source of truth for geometry, shaders, nodes, rigs, and animation.

```
┌────────────────────────────────┐        ┌──────────────────────────┐        ┌──────────────────────────────────┐
│   Tier 1: Blender 5.3 Host     │  WS    │   Tier 2: Relay Server   │  WS    │   Tier 3: Godot 4.7+ Client      │
│   blender_host/                │◄──────►│   relay_server/relay.py  │◄──────►│   spatial_client/ (VR + Desktop) │
│                                │ JSON + │                          │ JSON + │                                  │
│ • mesh_ops.py (BMesh/SBMS/SBTP)│ Binary │ • Multi-room routing     │ Binary │ • vr_input_router.gd             │
│ • file_ops.py (.blend/GLB/USD) │        │ • SBMS + SBTP cache      │        │ • spatial_window_manager.gd      │
│ • scene_tree.py (Outliner/5.3) │        │ • Soft object & node     │        │ • ui_workspace_palette.gd        │
│ • sculpt_draw_ops.py (Sculpt/  │        │   tree leases (15s TTL)  │        │ • transform_gizmo.gd             │
│   Ribbons/Grease Pencil 3)     │        │ • Ephemeral presence     │        │ • spatial_environment.gd         │
│ • node_ops.py (Geo/Shader/Comp)│        │   (cursor + frustum)     │        │ • edit_topology_overlay.gd       │
│ • anim_ops.py (Slotted Actions)│        │                          │        │ • spatial_node_graph.gd          │
│ • rig_ops.py (Pose/Bone Parent)│        │                          │        │ • spatial_timeline.gd            │
│ • host_worker.py (Main-thread  │        │                          │        │ • spatial_armature.gd            │
│   bpy.app.timers bridge)       │        │                          │        │ • desktop_controller.gd          │
└────────────────────────────────┘        └──────────────────────────┘        └──────────────────────────────────┘
```

---

## 1. Blender 5.3 API Compliance & Thread Safety

- **Main-Thread Execution:** `host_worker.py` runs its stdlib `asyncio` WebSocket client on a daemon thread and queues incoming commands into a thread-safe `queue.Queue`. All `bpy` and `bmesh` mutations execute strictly on Blender's main thread via `bpy.app.timers` (GUI mode) or the main loop (`--background` mode).
- **Strict Blender 5.3 Compliance:**
  - Uses `BLENDER_EEVEE` exclusively (never removed `BLENDER_EEVEE_NEXT`).
  - Uses Boolean solver `'FLOAT'` (never removed `'FAST'`).
  - Uses Blender 5.x **Slotted Actions** (`action.layers` + `bpy_extras.anim_utils.action_ensure_channelbag_for_slot`, never legacy `action.fcurves`).
  - Uses `scene.compositing_node_group` + `NodeGroupOutput` for Compositor node trees (never legacy `scene.node_tree` or removed `CompositorNodeComposite`).
  - Zero fragile viewport-context paint ops (`bpy.ops.paint.*`): Texture Paint mutates `bpy.data.images` pixels via NumPy (`foreach_get`/`foreach_set`) and Weight Paint mutates `obj.vertex_groups` directly.
  - Non-blocking physics baking (1–2 frames per `bpy.app.timers` tick with strict `try/finally: eval_obj.to_mesh_clear()`) and non-blocking Cycles/EEVEE rendering via `subprocess.Popen`.
  - Zero usage of `bgl` or `Image.bindcode`.

## 2b. Phase 5 Strict Router Governance & Async Texture Decoding

- **Zero Raw Input Polling in Tool Scripts:** All Phase 5 tools (`spatial_uv_paint.gd`, `ui_uv_editor.gd`, `ui_render_lookdev.gd`, `ui_properties.gd`) register mode handlers with `vr_input_router.gd` and consume exclusively high-level semantic signals (`primary_stroke_started/moved/ended`, `secondary_context_triggered`, `radial_puppet_changed`, `drag_to_slot_dropped`, `radius_adjusted`, `undo_requested`, `redo_requested`, `scope_toggled`, `camera_shutter_triggered`, `swatch_orb_picked`).
- **Async `SBTX` Decoding:** Incoming binary `SBTX` packets (`FULL_TEXTURE`, `DIRTY_TILE`, `RENDER_RESULT` PNG, `HDRI_PREVIEW` RAW_RGBA8) are decoded off the main thread on dedicated worker `Thread`s and uploaded via `call_deferred`, protecting locked 90–120Hz VR frame pacing.
  - Leverages Blender 5.3 native `bpy.ops.mesh.primitive_quad_sphere_add`, built-in LoopTools relaxation/curving, Grease Pencil 3 (`bpy.data.grease_pencils`), Outliner ordering, and 3D Gaussian Splat bounding proxies.

---

## 2. Godot 4.7+ OpenXR & Spatial UI Standards

- **Programmatic Scene Graph:** `scenes/main.tscn` holds only the root `Node3D` (`scripts/main.gd`). Every spatial panel, gizmo, overlay, and controller is built cleanly in strictly typed GDScript.
- **Razor-Sharp VR UI Panels (`SpatialWindowManager`):**
  - Uses `OpenXRCompositionLayerQuad` (`alpha_blend = true`, `enable_hole_punch = false`, `SubViewport.disable_3d = true`, `MSAA_DISABLED`, 2x virtual `size_2d_override`) in VR for crisp text without Vulkan/Virtual Desktop compute-shader conflicts.
  - Automatically falls back to `MeshInstance3D` + `Area3D` for Desktop and spectator views.
  - Maps 3D ray/touch hit UVs directly to physical `SubViewport.size` `InputEventMouseMotion` and `InputEventMouseButton` events.
- **Strict Pointer Priority:**
  1. `Direct Touch (<0.16m)` against floating panels
  2. `UI Panel Raycast` (Layer `16`) + Top Handle Bar detach/pin
  3. `3D Gizmo Handle` (Layer `32`) — Move / Rotate (Dual-Ring Angle Snap) / Scale
  4. `3D Spatial Node Graph` (Layer `128`), `Spatial Timeline` (Layer `256`), `Armature Bones` (Layer `64`)
  5. `3D Modeling Laser` (Layers `1 | 2`)
- **Optimistic 90–120Hz Feel:** Object grabs and gizmo transforms apply immediately on Godot's local scene graph every frame while streaming throttled `25Hz` (`0.04s`) updates to Blender and reconciling authoritatively on release.
- **Godot 4.7 Native Visuals:**
  - `AreaLight3D` for Blender Area Lights (`area_size`, `area_range`, `light_color`, `light_energy`).
  - `GradientTexture2D.FILL_CONIC` for the VRChat-style Radial Puppet / `F9` Adjust Last Op dial.
  - `XRCamera3D`-parented floating status/error toast HUD.
  - `MultiMeshInstance3D` for GPU-instanced Edit-Mode BMesh vertices and face handles.

---

## 3. Coordinate Space Convention

Blender uses **Z-up Right-Handed** coordinates; Godot uses **Y-up Right-Handed** coordinates with **CW** front-face triangle winding. SpatialBlend applies a rigid $-90^\circ$ rotation around X:

- Position / Normal: `(bx, by, bz)` $\leftrightarrow$ `(gx, gy, gz) = (bx, bz, -by)`
- Scale: `(sx, sy, sz)` $\leftrightarrow$ `(sx, sz, sy)`
- Quaternion: `(w, x, y, z)` $\leftrightarrow$ `[x, z, -y, w]`
- Triangle Winding: `(i0, i1, i2)` $\leftrightarrow$ `(i0, i2, i1)`
