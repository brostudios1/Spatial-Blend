# Changelog

All notable changes to **SpatialBlend** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH-alpha.N` while in alpha).

## [0.1.0-alpha.15] — 2026-12-23

> **Platform Note:** Standalone packages are built for **Windows (x64)**, **Linux (x64)**, **Meta Quest (ARM64 Android APK, Client-Only)**, and **Steam Frame (Linux ARM64, Untested, Client-Only)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **Expanded Whole-Scene Undo/Redo Snapshot Engine (`mesh_ops.py`):**
  - Extended `_SceneSnapshot` to capture and restore object parenting (`parent_type`, `parent_bone`, `matrix_parent_inverse`), object and pose-bone constraints, Shader/Geometry/Compositor node trees (including nested `NodeGroup` datablocks and non-Mesh Geometry Nodes), full Light datablocks, and Blender 5.3 Slotted Actions (channelbags, F-Curves, handles, F-Modifiers, NLA tracks/strips, and Drivers) with zero orphan datablock leaks.
  - Emitted relay-allowlisted secondary-editor refresh events (`timeline_state`, `node_tree_state`, `fcurve_state`, `nla_state`, `driver_state`) on Undo/Redo so Godot editors refresh immediately.
- **Analytical `MeshBuilder.raycast_meshes()`, Cross-Platform Packaging Tests & CI (`mesh_builder.gd`, `tests/test_build_release.py`, `.gitattributes`, `.github/workflows/ci.yml`):**
  - Added analytical triangle + AABB raycasting on `MeshBuilder` powering the VR 3D Cursor Snap chord (`Sup X + Sup Trigger`) with `world_root`-local coordinate conversion and `TransformGizmo.set_3d_cursor()` synchronization.
  - Added `.gitattributes` (`*.sh text eol=lf`), monotonic Android `versionCode` / `export_presets.cfg` version syncing in `scripts/build_release.py`, `.godot/extension_list.cfg` stale Android extension pruning, and the permanent `tests/test_build_release.py` verification suite wired into CI.
  - Expanded automated regression suites to **95** Blender 5.3 workflow tests, **522** Godot 4.7 headless assertions (exiting cleanly with code `0`), **13** async Relay auth/security test groups, and **5** build/release packaging test suites.

### Changed
- **Relay Security, Transport Heartbeats & Process Lifecycle (`relay.py`, `Dockerfile`, `host_worker.py`, `local_stack_manager.gd`, `network_client.gd`, `render_ops.py`):**
  - Redacted room enumeration from public `/health`, added `trust_proxy`-gated client IP extraction, per-IP connection caps, auth backoff/lockout, atomic capacity checks, pre-host peer eviction/promotion when a host registers `room_password`/`host_token`, LRU-capped `texture_cache` pruning, split control/lossy send queues (`2048`/`256`), and `exec python` PID 1 handling in `relay_server/Dockerfile` for graceful `SIGTERM` shutdown.
  - Added non-spinning WebSocket idle ping/pong timeouts and TCP keepalive across Relay, Blender Host, and Godot Client; guarded Windows adopted-PID tracking with cached strict-CSV `tasklist` fallback and non-blocking render subprocess cancellation/cleanup across Windows, Linux, and Flatpak.
  - Separated Desktop **`F8`** (`Toggle VR <-> Desktop Mode`) from **`F9`** (`Adjust Last Operation` Redo panel) across `project.godot`, `main.gd`, `desktop_controller.gd`, UI badges, and `README.md`, and aligned all 5 previously missing `apply_*` panel sync handlers plus 11 host extension signals and `gui_handoff_ready`.

### Fixed
- **Critical Crashes, Security Bypasses & Data-Loss Fixes (`P0-01` – `P0-20`):**
  - Preserved original `.blend` filepaths across `F7` GUI handoff (`save_blend`, `save_incremental`, `revert`) so `Ctrl+S` never saves into deleted `.handoff/` files.
  - Closed `dispatch_f3_op`, `repeat_last`, `blend_data_ops`, `view_layer_op`, and `cycles_bake` guest lease and host-privilege bypasses; guarded `host_worker.py` GUI `_timer_callback` against uncaught exceptions; rolled back partial mutations on unhandled command exceptions.
  - Fixed 2048x2048 `SBTX` disconnect loops via PNG `SBTX` packing, 33 MiB client WS buffer, `paint_undo` full-texture refresh, and strict `SBTX` 64-bit integer overflow / OOM / `DIRTY_TILE` bounds validation in both `spatial_uv_paint.gd` and `ui_render_lookdev.gd`.
  - Fixed VR floating `F9` window input deadlock and `F9UndoBtn` dispatch, `F9` `adjust_last_op` canonical parameter keys (`offset`/`amount`/`iterations`) + multi-material/seam preservation + `_push_undo` guard, Weight Paint `record_undo` drag coalescing & active vertex group preservation, Compositor editing with empty `owner_object_id`, Blender 5.3 `Bone.select` removal in `convert_rotation_mode`, targetless constraint serialization, `apply_modifier_as_shapekey` depsgraph evaluation & `try/finally` visibility restore, and all zero-scale `.matrix_world.inverted_safe()` crash sites.
- **Blender 5.3 API, Headless Safety, VR Core & Packaging Fixes (`P1-01` – `P1-56`):**
  - Fixed Blender 5.3 RNA/Modifier/Constraint/BMesh/Sculpt/Hair Curves/Rigging/GP3/VSE/MovieClip/Freestyle/Light Linking/Audio Mixdown/PointCloud/LightProbe/DynamicPaint/NodeGroup/F3 catalog/Inspector `rna_path` write-back bugs, posed evaluated geometry in Weight Paint, and empty commit markers in `op_sculpt_stroke`.
  - Fixed VR object-grab reachability (`_try_begin_object_grab`), `_laser_beam` hiding, VR Input Router priority collisions, secondary eyes-free radial flicks, `OpenXRCompositionLayerQuad` hole-punch depth ordering, `OpenXRInterface` lifecycle & tracking-loss/`is_finite()` pose guards, VR/Desktop subobject coordinate spaces, `align_camera_to_view`, `SBTP` multi-user overlay isolation, `Edit`/`Paint`/`GP3` mode validation & exit cleanup, Texture Paint erase (`erase_alpha`), Node Graph socket validation, Timeline playback/target/Onion-Skin `world_root` alignment, and standalone exported `saves/`/`renders/` paths + LF executable `start_host.sh`.

## [0.1.0-alpha.14] — 2026-12-20

> **Platform Note:** Standalone packages are built for **Windows (x64)**, **Linux (x64)**, **Meta Quest (ARM64 Android APK, Client-Only)**, and **Steam Frame (Linux ARM64, Untested, Client-Only)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **Headless Blender Default & On-Demand `F7` GUI Hot-Swap (`local_stack_manager.gd`, `session_hud_controller.gd`, `file_ops.py`, `host_worker.py`, `relay.py`):**
  - Defaulted Local Studio and Cloud Host launches to headless Blender (`--background`) to eliminate duplicate GPU/VRAM viewport load on heavy scenes.
  - Added host-only `prepare_gui_handoff` command, temporary `.handoff/` `.blend` transfer with automatic startup cleanup (`--handoff-cleanup`), and `LocalStackManager.swap_blender_gui_mode(...)` to hot-swap Blender between Headless and Desktop GUI while keeping the relay and connected room peers alive.
  - Bound **`F7`** (preserving plain `F` Fill Face / Frame Selected), added a `GUI [F7]` / `Hide [F7]` Desktop top-bar button, `Panels` menu entry, and VR Hand Palette controls, plus automatic GUI hot-swap when opening the Live Blender Window Portal from headless mode.
- **Modular Godot Client Refactor (`action_dispatcher.gd`, `menu_catalog.gd`, `panel_sync_bridge.gd`, `session_hud_controller.gd`):**
  - Extracted action dispatch, context radial/menu catalogs, panel signal sync, and session/network HUD lifecycle out of `main.gd` into dedicated, statically typed `RefCounted` modules.
- **Continuous Integration & Contract Regression Suites (`.github/workflows/ci.yml`, `test_blender_workflows.py`, `test_relay_auth_tls.py`, `test_godot_headless.gd`):**
  - Added a cached Blender 5.3.0 `blender-workflows` CI job in `.github/workflows/ci.yml`.
  - Added automated AST payload-contract, radial-menu coverage, duplicate-arm, undo/security/lease, and `F7` handoff regression tests (**61** Blender 5.3 workflow checks, **448** Godot 4.7 headless checks, and full Relay auth/lease/handoff tests passing).

### Changed
- **Hardened Host Sandboxing & Relay Authorization (`file_ops.py`, `panel_introspector.py`, `outliner_prefs_f3_ops.py`, `relay.py`, `host_worker.py`):**
  - Routed host file, asset, media, HDRI, volume, speaker, and render paths through `safe_host_path()` / `SPATIALBLEND_ALLOWED_ROOTS` and allowlisted `SAFE_IO_OPTIONS`.
  - Enforced trusted server-stamped `sender_is_host` checks across Relay and Host, gated preferences/add-ons/Rigify/host-file ops (`open_blend`, `new_scene`, `revert`, `prepare_gui_handoff`) to the session host, blocked `prefs.*` writes in `set_panel_rna_prop`, and replaced the F3 module allowlist with explicit safe operator allowlisting.
  - Expanded Relay `LEASE_GUARDED_OPS`, added atomic foreign-lease checks for multi-object mutators (`MULTI_OBJECT_LEASE_OPS`) and room history ops (`undo`, `redo`, `adjust_last_op`), and omitted plaintext `room_password` in `hello` over non-loopback `ws://`.
- **Whole-Datablock Undo Engine & Native Rotation Preservation (`mesh_ops.py`, `rig_ops.py`, `anim_ops.py`, `node_ops.py`, `file_ops.py`):**
  - Preserved native Blender `rotation_mode` and rotation values across snapshots and transforms, cloned whole datablocks safely with `is_runtime_data = True` (including `shape_keys`), restored all 14 object types without spurious materials, and centralized undo category handling.

### Fixed
- **Client-to-Host Parity, Selection, VSE & Blender 5.3 API Fixes:**
  - Wired all 22 previously unhandled radial menu actions (`parent_set`, `knife_cut`, `move_collection`, `pose_motion_paths`, UV ops, NLA ops, and Image Editor ops), fixed Blender 5.3 `PointCloud.resize()`/`update_tag()`, pixel-buffer image flipping, `Strip.split(frame=..., split_method=...)`, explicit VSE strip selection without `strips[0]` fallback, VR selection syncing in `mesh_edit_ext`, and all 9 payload mismatches.
  - Fixed `OpResult.failure` vs. `OpResult.error` shadowing, `cmd_ack` `data`/`error` passthrough, `timeline_markers`/`reload_strips` broadcast routing, `full_sync=True` on import/revert/library ops, signed negative-scale preservation and wire-only rendering in `mesh_builder.gd`, duplicate weight-arm shadowing in `action_dispatcher.gd`, and unauthenticated `role="host"` room-password ordering in `relay.py`.

## [0.1.0-alpha.13] — 2026-12-15

> **Platform Note:** Standalone packages are built for **Windows (x64)**, **Linux (x64)**, **Meta Quest (ARM64 Android APK, Client-Only)**, and **Steam Frame (Linux ARM64, Untested, Client-Only)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **100% Host-to-VR Operator Wiring Parity (`293 / 293` Registered Blender 5.3 Ops Reachable from VR):**
  - **Add All 11 Blender 5.3 Object Types (`ui_workspace_palette.gd`, `main.gd`):** Wired `+ Bezier Curve`, `+ Hair Curves`, `+ NURBS Surf`, `+ 3D Text`, `+ Metaball`, `+ Point Cloud`, `+ Lattice`, `+ Volume`, `+ Empty`, `+ Light Probe`, and `+ Speaker` (`add_blender_object`) into the VR Hand Palette Primitives page.
  - **Modeling, Non-Mesh Editing, Data Layers & GP3 Paint (`ui_workspace_palette.gd`, `main.gd`):** Wired `mesh_select_ext` (`Non-Manifold`, `Checker Desel`), `mesh_data_layers` (`+ UV Map`, `+ Color Attr`), `delete_elements`, `edit_text_object`, `edit_lattice`, `edit_metaball`, `edit_point_cloud`, `move_curve_point`, `gp3_paint`, and `add_ribbon_stroke`.
  - **Nodes, Render Engines, Passes & Light Linking (`ui_workspace_palette.gd`, `main.gd`):** Wired `node_wrangler_op` (`Tex Setup [Ctrl+T]`, `Swap Links [Alt+S]`, `Del+Reconn [Ctrl+X]`, `Group Wrap [Ctrl+G]`, `Frame Nodes [Ctrl+J]`), `node_group_nav` (`Enter Group [Tab]`), `texture_node_tree`, `render_engine_props` (`Workbench`), `cycles_bake`, `freestyle_op`, `light_linking_op`, `view_layer_op` (`Cryptomatte/AOV`), and live catalog refreshes (`get_full_node_catalog`, `get_node_catalog`, `get_constraint_catalog`, `get_shader_fx_catalog`, `set_struct_rna_prop`).
  - **Animation, Rigging, Shape Keys, Drivers & NLA (`ui_workspace_palette.gd`, `main.gd`):** Wired `insert_keyframe_keyingset` (`Key w/ Set [K]`), `armature_ext` (`Auto-IK`), `roll_bone`, `rename_bone`, `pose_bone`, `shapekey_set_props`/`shapekey_rename`/`shapekey_transfer`, `driver_variables_op`, and `slide_clip` into the VR Hand Palette Animation page.

## [0.1.0-alpha.12] — 2026-12-15

> **Platform Note:** Standalone packages are built for **Windows (x64)**, **Linux (x64)**, **Meta Quest (ARM64 Android APK, Client-Only)**, and **Steam Frame (Linux ARM64, Untested, Client-Only)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **Blender 5.30 Reference Manual Full Feature, Interaction & Control Schema Parity (24 Batches / 6 Waves):**
  - **Insert Keyframe with Keying Set (`K`) & Animation/Rigging Parity (`anim_rig_ext_ops.py`):** Added `insert_keyframe_keyingset` (`K` across Object Mode, Pose Mode, and VSE Strip with built-in and custom `scene.keying_sets`), `clear_keyframes` (`Shift+Alt+I`), Preview Range (`P`/`Alt+P`), headless `jump_keyframe`, Armature `roll_recalc`/`bone_settings`/`set_auto_ik`, Pose `add_ik_constraint`/`list_pose_assets`, and Graph Editor all 13 Blender 5.3 interpolations, easing, Euler discontinuity filter, and blend-to-default.
  - **Unified Conflict-Free VR & Desktop Control Schema (`vr_input_router.gd`, `context_radial_menu.gd`, `desktop_controller.gd`, `main.gd`):** Added secondary radial trigger (`Sup Trigger + Dom A`), precision `1/10x` and shift/invert modifiers, modal step delta, `Shift+R` Repeat Last (`repeat_last`), `Q` Quick Favorites, `Lock Object Modes`, VR Hand Palette "Editors & Windows" launcher, 19 new 8-slice secondary/editor radial rings, and 6 Desktop pie menus (`Shift+S` Snap, `,` Orientation, `.` Pivot, `Shift+O` Proportional, `` ` `` View, `Shift+Space` Toolbar) with dynamic context center labels.
  - **3D Viewport, Outliner, Widgets, Modeling & UV Parity (`viewport_image_ops.py`, `mesh_extra_ops.py`, `object_types_ops.py`, `ui_outliner.gd`, `ui_blender_widgets.gd`):** Added `viewport_action_op`, 6 Outliner Display Modes, `BlenderNumberSlider` `Backspace` reset / `Minus` negate / `#expr` driver entry, expanded Mesh Edit specials & deforms (`bisect`, `spin`, `screw`, `shrink_fatten`, `push_pull`, `shear`, `to_sphere`, `bend`, `vertex_slide`/`edge_slide`, `connect_vertex_path`, `hook_to_new_object`), UV projections/weld/align/minimize-stretch/live-unwrap, Curve `extrude_point`/`draw_curve_stroke`/`set_spline_type`, and 3D Text formatting.
  - **Node Wrangler, Spreadsheet, Image Slots, Sculpt/Paint/GP3 & Physics (`node_registry_ext.py`, `sculpt_paint_ext_ops.py`, `gp3_ext_ops.py`, `physics_ext_ops.py`):** Added Node Wrangler `texture_setup` (`Ctrl+T`), `swap_links`, `delete_reconnect`, `frame_selected`, `detach_from_frame`, `add_reroute`, and `group_wrap`; Spreadsheet row filters; Image Editor `resize`, `sample_pixel`, `render_slot_set`/`cycle`, and `extract_palette`; 34-brush `SCULPT_BRUSH_CATALOG`, `.sculpt_mask` & `.sculpt_face_set` ops, `auto_mask_set`, `color_filter`, `voxel_size_set`, `multires_level_set`, Vertex/Weight/Texture Paint ops; GP3 `erase_gp3_stroke`, `blank_frame`, `duplicate_frame`, `delete_frame`, `multiframe_toggle`, `onion_skin_set`, `layer_group_add`; Physics `connect`, `calculate_mass`, `bake_to_keyframes`, `free_bake`, all 4 `quick_effect` modes, `boids_setup`, and `particle_edit_stroke`.
  - **VSE, Movie Clip/Mask, Render/AOVs/Compositor & Projects/Assets (`vse_clip_ext_ops.py`, `render_ext_ops.py`, `files_assets_ops.py`):** Added VSE `slip`, `gap_insert`/`remove`, `sync_markers`, `reload_strips`, `lock_toggle`, `meta_make`, `retiming_add`, `strip_transform`/`crop`, `text_edit`, `delete_strip`, `add_fade`; Movie Clip marker/track copy-paste, plane track, 2D stabilize, and camera solve; Mask handle/feather/cyclic/direction ops; View Layer overrides/AOVs/passes, Cryptomatte, Workbench shading, Camera DoF depth, Compositor effects, Animation & Audio Mixdown config, and Project settings, Collection export listing, Library Overrides, Auto-Save list, Asset Catalogs, Copy Attributes, and System Info.
  - **Expanded Automated Regression Coverage:** Expanded `tests/test_blender_workflows.py` to **58** passing checks (+8) and `spatial_client/tests/test_godot_headless.gd` to **424** passing checks (+17), with `tests/test_relay_auth_tls.py` passing all checks.

### Changed
- **Host Command & Relay Lease Parity (`mesh_ops.py`, `relay_server/relay.py`):** Registered `physics_toggle`, `repeat_last`, `viewport_action_op`, `insert_keyframe_keyingset`, and `clear_keyframes` across both the Blender host command dispatcher and Relay `LEASE_GUARDED_OPS`.
- **Desktop Pie Overlay Polish (`desktop_controller.gd`):** Raised `RadialPieOverlay` `z_index` to `100`, widened `OUTER_RADIUS` to `166.0`, and wired dynamic context center labels (`SNAP`, `ORIENTATION`, `PIVOT`, etc.).

### Fixed
- **Blender 5.30 RNA & API Compatibility Fixes:** Unified canonical `OpResult` across all extended host modules; replaced truthiness checks on `scene.sequence_editor.strips` with `is not None` (`_strips_of`); fixed `GreasePencilFrames.remove(frame_number: int)` and `KeyingSet.bl_label`/`bl_idname` lookups; guarded 2D Matrix properties (`HOOK.matrix_inverse`) in modifier undo snapshot capture; fixed `ui_f3_search.gd` `items` + `dispatch_f3_op` bridge, recursive `LayerCollection` flags, `ui_image_editor.gd` nested histogram scopes, `ui_preferences.gd` `use_autosave` / Rigify enablement, and `vr_input_router.gd` tooltips.

## [0.1.0-alpha.11] — 2026-12-14

> **Platform Note:** Standalone packages are built for **Windows (x64)**, **Linux (x64)**, **Meta Quest (ARM64 Android APK, Client-Only)**, and **Steam Frame (Linux ARM64, Untested, Client-Only)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **Standalone VR Client Builds (Meta Quest APK & Steam Frame ARM64):** Added automated CI packaging in `.github/workflows/release.yml`, `scripts/build_release.py`, and `spatial_client/export_presets.cfg` for client-only **Meta Quest (Android ARM64 APK)** and **Steam Frame (Linux ARM64, marked untested)** builds with local Host/TLS/Stack controls stripped on standalone VR feature tags.
- **Full Blender 5.30 Reference Manual Feature Parity (18 Batches):**
  - **Live RNA Stack Introspection & Native Blender Widget Kit (`rna_introspector.py`, `modifier_stack_ops.py`, `ui_blender_widgets.gd`, `ui_properties_stacks.gd`):** Dynamic Blender 5.30 modifier, Grease Pencil 3 modifier (including Envelope, Noise, Build, Offset, Mirror, Array, Subdivide, Outline, Line Art, Shrinkwrap, and all 23 GP3 modifiers), Shader FX (Blur, Colorize, Flip, Glow, Pixelate, Rim, Shadow, Swirl, Wave), and Object/Bone Constraint (all 29 types) stack cards with Blender-native blue `FACTOR` sliders, `ColorRamp` editors, `CurveMapping` editors, 40%/54%/6% split rows, and collapsible subpanels.
  - **Full Blender 5.30 Window, Popover, Sidebar & Editor Inspector Suite (`panel_introspector.py`, `viewport_inspector_ops.py`, `ui_properties_contexts.gd`, `ui_viewport_popovers.gd`, `ui_viewport_sidebar.gd`, `ui_adjust_last_op.gd`, `ui_editor_inspector.gd`):**
    - 17-icon vertical Blender Properties Editor rail covering Tool, Render, Output, View Layer, Scene, World, Collection, Object, Modifiers, Shader FX, Particles, Physics (8-toggle Add Grid + Cloth, Fluid, Rigid Body, Collision, Soft Body, Dynamic Paint, Force Field), Constraints, Bone Constraints, Object Data (all 16 object types), Bone, Material, and Texture contexts.
    - All 8 3D Viewport Header Popovers (Transform Orientations, Pivot Point, Snapping, Proportional Editing, Viewport Overlays, Viewport Shading, Viewport Gizmos, and Object Type Visibility for all 16 types).
    - 3D Viewport `N`-Panel Sidebar (`Item`, `Tool`, `View`), dynamic `F9` Adjust Last Operation redo window, and Secondary Editor Inspector (Graph Editor F-Modifiers including F-Curve `Envelope`, NLA Strip/Modifiers, VSE Strip + 20 Strip Modifiers, Movie Clip Camera/Masks, Outliner Filters, Asset/I/O, and 14-category Preferences).
  - **Expanded Blender Editors & Tools (`ui_spreadsheet.gd`, `ui_image_editor.gd`, `ui_asset_browser.gd`, `ui_preferences.gd`, `ui_f3_search.gd`, `ui_vse_editor.gd`, `ui_motion_track.gd`):** Added Geometry Spreadsheet, Image Editor with RGB Histogram/Waveform scopes, Asset Browser, 14-category Preferences window, `F3` Operator Search, Video Sequence Editor, and Motion Tracking editor, backed by 17 new `blender_host/` modules (`object_types_ops.py`, `mesh_extra_ops.py`, `gp3_ext_ops.py`, `sculpt_paint_ext_ops.py`, `anim_rig_ext_ops.py`, `physics_ext_ops.py`, `render_ext_ops.py`, `vse_clip_ops.py`, `vse_clip_ext_ops.py`, `viewport_image_ops.py`, `files_assets_ops.py`, `outliner_prefs_f3_ops.py`, `node_registry_ext.py`, and allowlisted `set_panel_rna_prop` RNA updates).
  - **Relay Security & Lease Coverage (`relay_server/relay.py`):** Registered all 66 new mutating operations in `LEASE_GUARDED_OPS` and all 23 new host broadcast events in `HOST_BROADCAST_EVENTS`.
  - **Expanded Automated Regression Coverage:** Expanded `spatial_client/tests/test_godot_headless.gd` to **407** passing checks (+32) and `tests/test_blender_workflows.py` to **50** passing checks (+8), alongside full `tests/test_relay_auth_tls.py` pass.

### Changed
- **Safer Dominant-Hand Hold-B VR Action (`vr_input_router.gd`, `ui_adjust_last_op.gd`):** Replaced the non-undoable dominant-hand Hold-B flick gesture with a safe floating `Adjust Last Operation` (`F9`) window with explicit Cancel/Revert and Apply controls.
- **Generic Paint Swatch Labels (`ui_workspace_palette.gd`):** Renamed paint color swatches to generic labels (`Swatch 1`, `Swatch 2`, ...) so custom HSV Color Wheel / `#Hex` edits never display stale color names.

### Fixed
- **Cloud Relay Switching from Local Host (`network_client.gd`, `local_stack_manager.gd`, `ui_network_panel.gd`):** Fixed joining a Cloud Relay room (`wss://spatialblend-relay.fly.dev`) so standalone VR and PC clients reliably connect to the PC Host instance without stale local `ws://` session routing.
- **Blender 5.30 RNA & Headless Stability:** Fixed Blender 5.30 Slotted Actions F-Curve resolution, SequenceEditor `.strips` access, `Brush.sculpt_brush_type` lookup, headless-safe `bmesh` sculpt mesh filtering, evaluated depsgraph Grease Pencil 3 stroke streaming, and added `blender_manual_*/` to `.gitignore`.

## [0.1.0-alpha.10] — 2026-12-12

> **Platform Note:** Standalone packages are built for **Windows (x64)** and **Linux (x64)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **Official Blender 5.3 SVG Iconography (`blender_icons.gd`, `assets/blender_icons/`):** Added 117 official Blender 5.3 SVG icons (rasterized at exact UI pixel sizes) across Properties tabs, Outliner rows/collections/visibility controls, Timeline transport & keying bar, UV Editor, File Browser, Camera Monitor, 3D Node Graph, Workspace Hand Palette, and 3D Context Radial slices.
- **Blender-Parity Right-Side `N`-Panels (`ui_uv_editor.gd`, `ui_node_sidebar.gd`):**
  - **UV Editor Sidebar (`Image` / `Tool` / `View`):** Added a collapsible `[N]` right sidebar with `UV Vertex` X/Y readouts, `Image` properties (`Source`, `X`/`Y`, `Float Buffer`, `Blank` / `UV Grid` / `Color Grid`, `Color Space`, `View as Render`, `Metadata`), `Tool` unwrap/seam/texture-paint actions, and `View` display controls wired to `uv_set_image_props`.
  - **3D Node Editor Sidebar (`Item` / `Tool` / `View` / `Options`):** Added `UINodeSidebarPanel` auto-docked beside the unpacked 3D Node Graph (`[N] SIDEBAR`), exposing active node selection, custom `Label`/`Color`/`Mute`/`Delete`, live Blender `enum_props` dropdowns, and full scrollable input `Properties` wired to `set_node_props` and `set_node_input`.
- **Expanded Modeling, Sculpting, GP3 & VR Studio QoL Tools (`vr_qol_tools.gd`, `mesh_ops.py`, `sculpt_draw_ops.py`):**
  - Added Edit Mode `Separate (P)` & `Rip (V)`, Sculpt Masking (`M`/`Alt+M` with live charcoal `SBMS` vertex shading) & Dyntopo (`Ctrl+D`), and Grease Pencil 3 `+Layer` & Onion-Skinning controls.
  - Added 17 VR comfort & precision tools in Settings: Viewpoint Bookmarks, `1:1` Scale & Level-Horizon haptic detents, Eye Recenter, `30°/45°` Comfort Snap-Turn, Live Puppeteer Keyframing, Looping GP3 Stroke Recording, Touch Eyedropper, Projected Surface Brush Ring, Turntable Inspect, Live Scene Budget telemetry, Translucent Mirror Plane + centerline clip, Mid-Grab Axis Guide + Stamp Copy, Lockable Reference Boards, 1-Click Curve Spin/Loft, and Floor Bounds Snap.
- **Expanded Automated Regression Coverage:** Expanded `spatial_client/tests/test_godot_headless.gd` to **375** passing checks (+47) and `tests/test_blender_workflows.py` to **42** passing checks (+3).

### Changed
- **Full Expanded 3D Shader/Geometry Nodes (`spatial_node_graph.gd`, `node_ops.py`):** Upgraded 3D Node Cards to render Blender's top-to-bottom layout with color-coded header bars, active-node cyan rim, inline `enum_props` dropdown pills (`Multiscatter GGX`, `Random Walk`, `All`), `RGBA` color swatches, `0..1` factor fill bars, and all 34 live `Principled BSDF` inputs.
- **Camera Monitor & Timeline Ergonomics (`ui_camera_monitor.gd`, `spatial_timeline.gd`):** Added Blender Focal Length (`lens` mm), DOF (`use_dof` / `focus_distance`), Passepartout/Rule-of-Thirds/Safe Area guides, `View [0]`, `Active`, and `Render [F12]` controls alongside the multi-camera dropdown; added Timeline track scrolling, L-bracket corner resize, and draggable keyframe diamonds.
- **VR Pointing Laser, Sound Effects & Haptics (`vr_input_router.gd`, `vr_rig_controller.gd`, `ui_workspace_palette.gd`):** Added a visible 3D `CylinderMesh` menu pointing laser with smooth hover, plus toggles for UI Sound Effects and Controller Vibration (Haptics); reassigned dominant `B`/`Y` tap to Deselect.

### Fixed
- **Live Camera Monitor, Texture Paint & Boolean Undo:** Moved `CameraMonitor` `_feed_viewport` to a standalone `SubViewport` for live VR spawning, wired Texture Paint trigger aim + Band 2 color swatches, fixed Boolean Cutter Undo persistence and high-contrast dropdown hover, and removed duplicate `×` close button text across UV Editor, File Menu, and Camera Monitor.

## [0.1.0-alpha.9] — 2026-12-10

> **Platform Note:** Standalone packages are built for **Windows (x64)** and **Linux (x64)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **Live 2D Camera Monitor (`ui_camera_monitor.gd`):** Added a resizable (`S`/`M`/`L`) 2D camera monitor window with a multi-camera dropdown, live Timeline motion updates, Blender focal-length FOV sync, and camera proxy layer exclusion.
- **VR-First Point-and-Click & Modifier Controls:** Added a Boolean modifier `OBJECT` target dropdown with live `FLOAT` cut status, 1-click `+Bool Cutter` in Properties, `[ACTIVE]` / `[SELECTED]` / `[CUTTER]` multi-selection role badges, VR Virtual Keyboard (`KB`) buttons on File/LookDev path fields, and VR Workspace Palette shortcuts for Grid Snap, Tape Measure, 3D Curve Tube, Weight Paint, and Command Search.
- **Expanded Automated Regression Coverage:** Expanded `spatial_client/tests/test_godot_headless.gd` to **328** passing checks (+35) and `tests/test_blender_workflows.py` to **39** passing checks (+1).

### Changed
- **Blender 5.3 Material Preview ↔ Godot 4.7 Workspace Parity:**
  - Cached Blender's bundled `forest.exr` Material Preview HDRI once to a native Radiance `.hdr` file (`spatialblend_studio_hdri.hdr` in OS temp) so Godot renders real HDRI reflections on Chrome, Gold, and PBR materials while keeping `BG_COLOR` for SpatialBlend's unified bluish backdrop and grid.
  - Tuned `TONE_MAPPER_AGX` (`exposure = 1.02`, `adjustment_saturation = 0.96`), disabled default workspace bloom (`glow_enabled = false`), and re-enabled soft directional ground shadows (`shadow_opacity = 0.34`, `shadow_blur = 3.2`).
- **3D Grease Pencil 3 Stroke Tubes:** Upgraded `rebuild_gp3_strokes()` in `mesh_builder.gd` from 1px `PRIMITIVE_LINES` to 6-sided 3D cylindrical tubes (`PRIMITIVE_TRIANGLES`) honoring per-point radii.
- **Frame-Grid Timeline & Gizmo Ergonomics:** Upgraded `SpatialTimeline` with a frame-grid canvas, zoom/pan controls, and `S`/`M`/`L` window resizing; scaled the XYZ transform gizmo to 50% size/width (30% idle opacity) and Edit Mode vertex dots to 50% size.

### Fixed
- **VR Radial & Menu Audits:** Cleared stale `_sculpt_brush_override` on workspace tile switches, exposed `Paste Mirrored` (`paste_pose_mirror`) in VR Pose radial, fixed `bridge_edge_loops` / `parent_selected` / `join_or_parent` prerequisite prompts, fixed `uv_checker_toggle` ON/OFF state, and replaced raw `Alt+H` with a clear `Unhide All` button in Outliner.

## [0.1.0-alpha.8] — 2026-12-09

> **Platform Note:** Standalone packages are built for **Windows (x64)** and **Linux (x64)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **Official Cloud Relay (`wss://spatialblend-relay.fly.dev`):** Built-in cloud relay mode hosted on Fly.io (with auto-stop/auto-start, room codes, `Share Invite` copy/paste, and `docs/CLOUD_RELAY_FLYIO.md`) so hosts and guests can collaborate over encrypted `wss://` without opening router ports or sharing home IP addresses.
- **Alpha Discord Community & Onboarding:** Added the SpatialBlend Alpha Discord invite (`https://discord.gg/GaXM9ApbU`), community guidelines, and onboarding rules setup in `README.md`, release notes, and `scripts/setup_discord.py`.
- **Expanded Automated Regression Coverage:** Added 58 new automated regression tests (+47 in `spatial_client/tests/test_godot_headless.gd` to 293 total; +11 in `tests/test_blender_workflows.py` to 38 total) plus relay multi-room, atomic lease, `SBVA`, and fuzz-sanitization coverage in `tests/test_relay_auth_tls.py`.

### Changed
- **Desktop 720p–1080p & VR UI Ergonomics:** Compacted `DesktopTopBar` to fit `1280x720` cleanly without clipping, wrapped `Outliner`, `Properties`, and `UV Editor` inside full-rect margin/flow layouts, clamped floating desktop panels to viewport bounds, widened the setup card, and reserved a dedicated left track-label gutter in `SpatialTimeline` so track names never overlap the playhead needle or loop brackets.
- **Clean Desktop Startup:** Gated `OpenXRCompositionLayerQuad` creation on initialized OpenXR with lazy creation upon VR entry, eliminating desktop/headless `!is_inside_tree()` startup errors.

### Fixed
- **Disconnect, Invite Parsing & Cloud TLS Security:** Fixed the Disconnect button and connecting-state cancel race (`_local_stack_launch_seq`), prevented non-local (`wss://`) connections from bypassing TLS certificate verification when self-signed LAN mode was previously toggled, and hardened `Share Invite` text parsing against markdown backticks, line breaks, and `https://` links.
- **Relay Protocol Fuzzing & Atomic Leases:** Hardened `relay_server/relay.py` against malformed `hello` frames (clean `1002` close), enforced `allow_nan=False` outbound JSON serialization, validated finite camera/ping/pointer fields, reconstructed `presence.cursor` strictly from validated pointer coordinates, and prevented partial object-lease leaks on rejected `transform_multi` commands using two-phase lease pre-checks.
- **Blender Host Safety, Poly Caps & Zero Orphan Leaks:** Added `math.isfinite()`/type/index bounds checks before `_push_undo()` across Blender host ops, capped armatures at `MAX_ARMATURE_BONES = 256` and voxel remesh / subdivision / generative modifiers against runaway polygon counts, fixed singular-scale `inverted_safe()` crashes, hid Boolean cutters from EEVEE/Cycles renders (`hide_render = True`), added pure-Python NumPy fallback for paint soften brushes, replaced render-queue temp filenames/cancel flags with monotonic job IDs and per-job `threading.Event`s, hardened file-path traversal guards (`..` rejection + `use_scripts=False`), fixed ShapeKey rename/clear and empty-selection Edit Mode Undo/Redo pollution, and implemented `_purge_orphan_datablocks()` to eliminate `bpy.data` orphan leaks.
- **Client Input, Avatar & Binary Decoder Guards:** Fixed RMB-fly modal hotkey bleed and clockwise `RadialPuppet` needle angle math, restored Diorama `world_root` scale cleanly when exiting VR to Desktop, and guarded avatar transforms/scaling, `pack_voice_packet`, and `SBMS`/`SBTP` decoders against `NaN`/`Inf` and out-of-bounds indices.

## [0.1.0-alpha.7] — 2026-12-08

> **Platform Note:** Standalone packages are built for **Windows (x64)** and **Linux (x64)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **Lightweight Multiplayer Avatars & Modular `AvatarProvider` Interface:** Added `AvatarProvider` and procedural `RemotePeerAvatar` nodes featuring stylized capsule heads with forward visors/eye indicators, proportionally scaled billboard nameplates (`[HOST]` / `[VR|PC]` / scale badge), smooth `lerp`/`slerp` transform interpolation, dual-hand/dual-ray pointers in **VR** mode, and single pointer beams in **Desktop** mode (updating live on `F9` mode toggles).
- **User-Adjustable Avatar Scale (`0.1x`–`10.0x`):** Added an Avatar Scale slider, quick presets (`0.25x`, `0.5x`, `1.0x`, `2.0x`, `5.0x`), and Reset button synced across the OpenXR VR rig, Desktop Setup card, VR Network panel, and live multiplayer presence packets.
- **Authoritative Host Kick Moderation:** Added session-host token authentication (`--host-token` / `SPATIALBLEND_HOST_TOKEN`), host-only Kick controls (with 1-click confirmation guard), server-side `kick_peer` authorization rejecting non-hosts (`kick_denied`), client `KICKED` teardown/banner/dialog, immediate object-lease release, and Blender host `peer_kicked` drag-op reset.
- **Alpha Discord Server Provisioning Helper:** Added an idempotent Official Discord Bot REST API (`v10`) provisioning script (`scripts/setup_discord.py`) and `.env` gitignore rule for alpha testing coordination.

### Fixed
- **Post-Kick Frame Teardown:** Halted incoming binary/JSON presence frame processing in `relay_server/relay.py` immediately once `peer.kicked` is set so kicked peers cannot trigger trailing broadcasts during socket close.
- **Pre-Mesh Lease Caching:** Cached pre-existing object leases received in `welcome` until initial `SBMS` mesh packets populate `SpatialMeshBuilder._entries`, and added `clear_all_leases()` on disconnect/kick.
- **Desktop Collaboration Panel Fit:** Wrapped the Desktop Setup card body in a scrollable container (`DesktopSetupScroll`) so Avatar Scale and Connected Peers fit cleanly inside 720p viewports.

## [0.1.0-alpha.6] — 2026-12-08

> **Platform Note:** Standalone packages are built for **Windows (x64)** and **Linux (x64)**. A **macOS** release will be done on request since this project is still small and early (macOS users can also run from source — see `README.md`).

### Added
- **Multiplayer Voice Chat & Peer Roster Controls:** Added built-in low-latency binary voice chat (`VoiceChatManager`, 16 kHz mono PCM16 `SBVA` frames with RMS voice-activity detection) plus per-peer mute, per-peer UI visibility toggles, and logged-in user roster controls across the Network and Desktop panels.
- **VR Context Radial Menus for Texture Paint & Sculpt:** Added dedicated 8-slice **Texture Paint (`TEXTURE PAINT • 3D UV`)** and **Sculpt** radial rings in `ContextRadialMenu`, alongside vertex/edge/face specialization in Edit Mode.
- **Expanded Modeling, Weight Paint, Rigging & Desktop Gizmo Tools:** Added `flatten_elements`, `space_edge_loops`, `quad_sphere` (`EVEN_ANGLE`), `merge_verts` (`BY_DISTANCE`), `erase_gp3_stroke`, `weight_clean`, `weight_limit_total`, `convert_rotation_mode`, `paste_pose(mirror=True)`, and Desktop 3D Transform Gizmo drag with World/Local axis locking.

### Changed
- **VR Radial Spacing & Feedback:** Widened `ContextRadialMenu` ring radius (`0.268` → `0.308 m`) to eliminate collider overlap across all 8 slices while preserving `1.08x` hover feedback.
- **Desktop UI Ergonomics:** Flattened `Outliner` and `Virtual Keyboard` panels without duplicate inner headers, improved `Shift+A` Add Pie LMB/RMB/`Esc` handling, normalized `F3` command-search aliases with auto-focus, guarded material sliders during drags, and unified the `Esc` dismissal stack.
- **First-Party UI/Doc Naming:** Renamed the VR volume-select label from "Orb Brush" to **Orb Select** in documentation and UI.

### Fixed
- **Linked Duplicates (`Alt+D`) & Edit Mode Visibility:** Propagated live shared mesh data across linked instances, preserved UV/selection state across `F9` Adjust Last Op, and fixed Edit Mode `H`/`Alt+H`/`L`/`A` visibility guards with Undo/Redo snapshot persistence.
- **Edit Transform Symmetry & 3D Curves:** Fixed X/Y/Z mirrored quaternion rotation in `rotate_elements`, added full 3D Curve/Ribbon Undo/Redo (`_CurveSnapshot` + `move_curve_point` undo), and fixed a cross-mode Undo/Redo crash (`'Curve' object has no attribute 'uv_layers'`) when Curves coexist with Armatures or non-mesh active objects.
- **Outliner, Selection Lock & Solo Mode:** Enforced selection lock (`hide_select`) on both host mutations and client ray-picking/gizmos with Undo/Redo, preserved active selection across `rename_object`, and preserved pre-solo hidden objects on Solo (`/`) exit.
- **Camera View (`Numpad 0`):** Aligned `snap_to_camera` to the active camera's `-Z` optical axis and hid the active camera wireframe proxy/label during look-through so it no longer self-occludes the viewport.
- **Physics, Textures & Multiplayer Resync:** Streamed evaluated depsgraph transforms for Rigid Body/constrained objects, fixed physics bake completion state payloads, auto-packed dirty/generated textures on `.blend` save and render queue start, force-loaded packed textures in background mode on `.blend` reopen, fixed render-cancel race conditions, stopped remote peer `blender_context` events from hijacking local mode, and cached stroke-end `SBTX` textures on the relay for clean reconnect parity.

## [0.1.0-alpha.5] — 2026-12-04

### Added
- **Seamless Runtime OpenXR VR ↔ Desktop Toggle (`F9` + UI Header Buttons):**
  - Added an always-accessible **Enter VR (OpenXR) [F9]** / **Exit VR -> Flat [F9]** toggle button in both the Desktop HUD and the VR hand palette header (`Flat [F9]` / `VR [F9]`), alongside global `F9` / `Ctrl+Shift+V` input handling.
  - Added non-blocking Desktop startup (`openxr/startup_alert=false`) and one-shot **VR Hot-Relaunch Handoff** when booted without OpenXR attached, preserving live Relay + Blender processes, session credentials, and camera pose when switching into VR.
  - Hardened VR → Desktop teardown (`content_scale_factor = 1.0`, `RenderingServer.viewport_set_use_xr(..., false)`, native window size restoration) and Desktop → VR re-entry (`XRCamera3D` / `XROrigin3D` / `XRController3D` tracker restoration).
- **Spatial VR Network & Session Security Panel (`Session` Button):**
  - Added `UINetworkPanel` in VR (`0.68×0.54 m` @ `1440×1140` logical `720×570` with `LINEAR_WITH_MIPMAPS` filtering) accessible from the VR hand palette's **Session** button and the empty-air radial menu (`Network/Host`), complete with **X (Close)** buttons in both VR and Desktop setup cards.
- **Subdivide in Modeling Workspace Menu:**
  - Surfaced **Subdivide** (`[Sub]`) in the Modeling workspace menu alongside the Edit radial wheel.

### Fixed
- **Multi-Object Scaling for Armature + Bound Mesh:**
  - Fixed Object Mode multi-selection scaling when an `Armature` and its deformed/child `Mesh` objects are selected together, preventing unintended bone-pose hijacking, avoiding scale overwrite during active grabs, and streaming evaluated transforms via `SBTP`.

### Removed
- Removed the legacy `F8` Blender window-focus hotkey and host window-focus relay handler.

## [0.1.0-alpha.4] — 2026-12-04

### Changed
- **Top-Left `Network Config` Menu Button:** Moved the connection settings toggle out of the far-right overflow of the top bar and placed **Network Config ▾** directly next to the **SPATIALBLEND** title at the top-left, opening/closing the **Server & Client Setup** dropdown right underneath it.

## [0.1.0-alpha.3] — 2026-12-04

### Changed
- **Persistent Server & Client Setup Panel:**
  - The startup **Server & Client Setup** panel now stays open until you explicitly click **OK** (never auto-hides when the local relay connects).
  - Renamed the top-bar button to **Server / Client...** so you can reopen or hide the panel anytime.
  - Added an explicit **Role** selector (**Host Server (This PC runs Blender)** vs **Client (Join Remote Host)**), a **Use Locally Only (127.0.0.1, Single-User)** checkbox, and a **Share URL** row with **Copy URL** when hosting for LAN collaborators.

## [0.1.0-alpha.2] — 2026-12-04

### Added
- **Host Password Authentication (HMAC-SHA256 Challenge-Response):**
  - `relay_server/relay.py` supports `--password` / `SPATIALBLEND_PASSWORD` with per-session random nonces (`auth_required` → `auth`), preventing plaintext password transmission and rejecting unauthenticated hosts/guests (`4001` close code).
  - `blender_host/host_worker.py` (`--password` / `SPATIALBLEND_PASSWORD`) and `SpatialNetworkClient` authenticate automatically via HMAC-SHA256.
  - Added **Host Password** input, **Show/Hide**, **Generate** (16-char CSPRNG password), and **Copy** controls to the Studio connection panel, plus automatic random password generation for standalone local sessions.
- **Encrypted Traffic (`wss://` TLS):**
  - `relay_server/relay.py` supports `--tls-cert` and `--tls-key` (TLS 1.2+) to encrypt all WebSocket JSON and binary (`SBMS`/`SBTP`/`SBTX`/`SBVP`) traffic.
  - `LocalStackManager` automatically generates a local 2048-bit RSA key & X.509 certificate (`user://tls/server.crt` & `server.key`) and enables `wss://` encryption by default for local studios, with pinned certificate verification in both `host_worker.py` and `SpatialNetworkClient`.

## [0.1.0-alpha.1] — 2026-12-04

### Added
- **Standalone Windows & Linux Releases:** Self-contained `.zip` (Windows x64) and `.tar.gz` (Linux x64) packages bundling the exported Godot 4.7 client alongside `relay_server/` and `blender_host/`.
- **In-Client Local Studio Manager (`LocalStackManager`):**
  - Automatically discovers Blender 5.3+ across Windows, Linux (native, Snap, Flatpak), and macOS.
  - Uses Blender's bundled Python automatically when system Python is not installed — zero separate Python or Godot installation required.
  - One-click **Start Local Studio (Relay + Blender)** from inside SpatialBlend, with automatic startup on standalone builds and clean child-process teardown on exit.
  - Guided **Install Blender** and **Locate...** dependency prompt if Blender is missing.
- **Core SpatialBlend Studio Features:**
  - 3-tier decoupled architecture (`blender_host` ↔ `relay_server` ↔ `spatial_client`) with binary mesh (`SBMS`), BMesh topology (`SBTP`), texture/render (`SBTX`), and window portal (`SBVP`) streaming.
  - OpenXR VR & full Desktop Blender hotkey parity (`G/R/S` modal transforms with World/Local axis locks, `Tab`, `Ctrl+Tab` Mode Pie, `Z` Shading Pie, `F8` Blender flip, `F9` VR/Flat toggle, `F12` Quick Render).
  - Context-bound 3-band Workspace Palette, Hold-Flick Context Radial Menu, Radial Puppet (`F9` Adjust Last Op), and World/Local Transform Gizmos.
  - Object, Edit Mesh (Vertex/Edge/Face), Sculpt, Grease Pencil 3, Armature Edit & Pose Mode with `Bind Auto Weights` and live evaluated depsgraph deformation, Weight Paint, UV Editor, 3D Texture Paint, 3D Geometry/Shader Node Editor, Slotted Actions Spatial Timeline, Shape Keys, Constraints, Physics, and Look-Dev/Compositor/Render Queue.
- **Automated CI & Release Workflows:** GitHub Actions headless E2E verification (`.github/workflows/ci.yml`) and tagged release packaging (`.github/workflows/release.yml`).
