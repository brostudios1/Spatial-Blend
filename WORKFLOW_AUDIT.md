# SpatialBlend v2 — Full Blender Workflow Parity Matrix & Defect Audit

Generated via full static audit of `spatial_client/scripts/*.gd`, `relay_server/relay.py`, and `blender_host/*.py` against Blender 5.3 and Godot 4.7.

---

## Summary Matrix (Workflows 1–11)

| # | Workflow | Client Entry Points | Host Handlers | Initial Status | Target Status |
|---|---|---|---|---|---|
| 1 | Object & Scene Management | `ui_workspace_palette.gd`, `context_radial_menu.gd`, `ui_outliner.gd`, `vr_input_router.gd`, `desktop_controller.gd`, `main.gd` | `mesh_ops.py`, `scene_tree.py` | DEFECTS FOUND | FIXED |
| 2 | Edit Mesh & Topology (`SBTP`) | `ui_workspace_palette.gd`, `context_radial_menu.gd`, `vr_rig_controller.gd`, `desktop_controller.gd`, `main.gd` | `mesh_ops.py`, `protocol.py` | DEFECTS FOUND | FIXED |
| 3 | Sculpt & Grease Pencil (`GP3`) | `ui_workspace_palette.gd`, `context_radial_menu.gd`, `vr_rig_controller.gd`, `main.gd` | `sculpt_draw_ops.py`, `mesh_ops.py` | DEFECTS FOUND | FIXED |
| 4 | Rigging, Auto-Weights & Pose Mode | `spatial_armature.gd`, `ui_workspace_palette.gd`, `context_radial_menu.gd`, `desktop_controller.gd`, `vr_rig_controller.gd`, `main.gd` | `rig_ops.py`, `mesh_ops.py`, `anim_ops.py` | DEFECTS FOUND | FIXED |
| 5 | Weight Painting | `ui_properties.gd`, `ui_workspace_palette.gd`, `context_radial_menu.gd`, `spatial_uv_paint.gd`, `main.gd` | `uv_paint_ops.py` | DEFECTS FOUND | FIXED |
| 6 | Materials, Shading & Viewport Modes (`[Z]`) | `ui_properties.gd`, `ui_workspace_palette.gd`, `context_radial_menu.gd`, `main.gd` | `mesh_ops.py`, `scene_tree.py` | DEFECTS FOUND | FIXED |
| 7 | UV Editing & Texture Painting | `ui_uv_editor.gd`, `spatial_uv_paint.gd`, `ui_workspace_palette.gd`, `main.gd` | `uv_paint_ops.py`, `protocol.py` | DEFECTS FOUND | FIXED |
| 8 | Shader & Geometry Nodes (`SpatialNodeGraph`) | `spatial_node_graph.gd`, `vr_rig_controller.gd`, `context_radial_menu.gd`, `main.gd` | `node_ops.py` | DEFECTS FOUND | FIXED |
| 9 | Animation & Timeline (`SpatialTimeline`) | `spatial_timeline.gd`, `vr_rig_controller.gd`, `ui_workspace_palette.gd`, `main.gd` | `anim_ops.py`, `mesh_ops.py` | DEFECTS FOUND | FIXED |
| 10 | Modifiers, Constraints, Shape Keys & Physics | `ui_properties.gd`, `main.gd`, `radial_puppet.gd` | `mesh_ops.py`, `deform_ops.py`, `physics_ops.py`, `host_worker.py` | DEFECTS FOUND | FIXED |
| 11 | LookDev, Quick Render (`[F12]`) & File I/O | `ui_render_lookdev.gd`, `ui_file_menu.gd`, `network_client.gd`, `main.gd` | `render_ops.py`, `file_ops.py`, `mesh_ops.py`, `host_worker.py` | DEFECTS FOUND | FIXED |

---

## Detailed Defect Breakdown

### 1. Object & Scene Management
- `[FIXED]` `blender_host/mesh_ops.py:1931, 1952, 2001` — `add_primitive` misses aliases `"suzanne"`, `"uv_sphere"`, `"quad-sphere"` (falls through to Cube) and does not set `view_layer.objects.active = obj` / `select_set(True)`.
- `[FIXED]` `blender_host/mesh_ops.py:1064, 1262` (+ `rig_ops.py:99, 122, 922`, `anim_ops.py:123, 166, 572, 580`) — Unconditionally sets `rotation_mode = "QUATERNION"` without converting existing Euler rotation first, zeroing rotations on imported assets and opened `.blend` files.
- `[FIXED]` `spatial_client/scripts/main.gd:1734, 1804` — `join_objects` and `join_or_parent` omit `"source_ids": _selected_object_ids`; `join_or_parent` does not parent when non-mesh objects are selected.
- `[FIXED]` `blender_host/mesh_ops.py:3026, 3041` — `_op_join_objects` fallback includes `CURVE` objects, causing `bm.from_mesh` `TypeError`.
- `[FIXED]` `blender_host/mesh_ops.py:3129-3130` — `_op_origin_to_geometry` adds world-space delta directly to parent-local `obj.location` when `obj.parent` is set.
- `[FIXED]` `blender_host/scene_tree.py:143` — `op_rename_object` does not migrate `old_name -> new_name` in `_edit_mode_objects`, `_selection_store`, `rig_ops._bone_sel`, `uv_paint._active_weight_group`, or `_solo_active`.
- `[FIXED]` `spatial_client/scripts/desktop_controller.gd:567-573, 606-607` vs `main.gd:192-205` — `KEY_1/2/3` and `KEY_F9` collide because `desktop_controller` does not call `get_viewport().set_input_as_handled()`.
- `[FIXED]` `spatial_client/scripts/main.gd:1650-1653, 1816-1822` — `toggle_properties` spawns at `(0,0,0)` without camera placement; `toggle_outliner` calls `apply_workspace_layout("Layout", cam_xf)` which clobbers open panels.
- `[FIXED]` `spatial_client/scripts/ui_outliner.gd:119-133` — Outliner has `Unparent` but no `Parent` action for multi-selected objects (`parent_object`).

### 2. Edit Mesh & Topology (`SBTP`)
- `[FIXED]` `blender_host/mesh_ops.py:3285-3286` (+ BMesh ops) — In Blender GUI mode, entering real `EDIT` mode causes `bm.to_mesh(obj.data)` to raise `RuntimeError: Mesh is in editmode`. Must safely guard/toggle `OBJECT` around `bm.to_mesh` and restore active mode.
- `[FIXED]` `blender_host/mesh_ops.py:4318-4325` — `_op_set_edit_mode(enabled=False)` does not clear `_explicit_mode_override` when `"EDIT"`.
- `[FIXED]` `blender_host/mesh_ops.py:2368-2396` — `_op_select_edge_loop` does not update `_selection_store[obj.name]` or emit `topology_objects`.
- `[FIXED]` `blender_host/mesh_ops.py:2405, 2612, 2635, 2664, 4700, 4745` — `loop_cut`, `inset`, `bevel`, `subdivide`, `knife_bisect`, `bridge_edge_loops` leave stale indices in `_selection_store[obj.name]`.
- `[FIXED]` `blender_host/mesh_ops.py:815-987` — `_capture_snapshot` / `_restore_snapshot` destroys modifiers, vertex groups, UVs, and parenting on Undo/Redo by recreating objects from scratch instead of restoring geometry in-place and preserving metadata.
- `[FIXED]` `spatial_client/scripts/vr_rig_controller.gd:2002-2003` — `extrude_pull` ignores `_gizmo_drag_total_move` (uses fixed distance).
- `[FIXED]` `spatial_client/scripts/desktop_controller.gd:581-582` — `KEY_I` always emits `"inset"` even in Object/Pose/Animation mode (should emit `"insert_keyframe"` outside Mesh Edit Mode).

### 3. Sculpt & Grease Pencil (`GP3`)
- `[FIXED]` `blender_host/sculpt_draw_ops.py:54, 71, 104, 114` — `op_sculpt_stroke` compares world `radius` directly to local-space verts without dividing by `avg_scale`, uses `inv_rot` instead of inverse-transpose for normals, and defaults `record_undo=False`.
- `[FIXED]` `blender_host/sculpt_draw_ops.py:297-375, 413` — `op_add_gp3_stroke` ignores `symmetry_x/y/z` and drops pure black `[0, 0, 0, 1]` stroke colors.
- `[FIXED]` `spatial_client/scripts/vr_rig_controller.gd:1071-1072` — `_handle_gp3_drawing` adjusts `_sculpt_radius` instead of `_gp3_stroke_radius` on thumbstick Y.
- `[FIXED]` `spatial_client/scripts/main.gd:1380-1385` + `ui_workspace_palette.gd` — `mode:sculpt` / `mode:draw` do not sync `set_blender_mode` or switch Band 2 dock (`sculpt` / `gp3_draw` docks missing).
- `[FIXED]` `blender_host/mesh_ops.py:2679, 4204` — `set_edit_mode` and `smooth` fail on `CURVE` objects referenced by the `EDIT CURVE` dock.

### 4. Rigging, Auto-Weights & Pose Mode
- `[FIXED]` `blender_host/rig_ops.py:200-202, 263-264, 280-282` — **Blender 5.3 Breaking:** Uses removed `Bone.select`; must use `PoseBone.select` (`arm.pose.bones[i].select`) in Pose Mode.
- `[FIXED]` `blender_host/mesh_ops.py:1708-1710, 2739-2741, 2798-2800, 4883` — `_is_object_in_edit_mode()` returns `False` for `ARMATURE`, causing `delete`/`duplicate`/`clone_pull` in Armature Edit Mode to delete/duplicate the entire Armature object.
- `[FIXED]` `spatial_client/scripts/main.gd:1620-1622, 1792-1794` + `blender_host/anim_ops.py:313-317` — `insert_keyframe` and `keyframe_pose` omit `"bone_name"` when Armature is in Pose Mode, keying the Armature object instead of the active PoseBone.
- `[FIXED]` `spatial_client/scripts/desktop_controller.gd:688-807` — `G`/`R`/`S` on an Armature in Edit/Pose Mode transforms the whole Armature object instead of bone joint / pose bone.
- `[FIXED]` `spatial_client/scripts/desktop_controller.gd:484-486` — `Ctrl+P` emits `"parent_bone"` (VR prop snap) instead of `parent_bone_edit` (Edit Armature) or `bind_auto_weights` (Object Mode).
- `[FIXED]` `blender_host/mesh_ops.py:4516-4520` — `select_all(select=False, selection_mode="object")` does not clear `_explicit_mode_override`.
- `[FIXED]` `blender_host/mesh_ops.py:4133-4136` — Auto-weight inverse-distance fallback includes non-deform helper bones (`use_deform == False`).
- `[FIXED]` `blender_host/rig_ops.py:952, 1000-1030` — `op_set_pose_bone_transform` does not scale world `delta_pos` by armature scale; `op_reset_pose` lacks `_push_undo()`.

### 5. Weight Painting
- `[FIXED]` `spatial_client/scripts/context_radial_menu.gd:100` — `weight_paint` slice 7 `"Bone Select [Ctrl+LMB]"` emits `"parent_bone"` instead of cycling/selecting deform bone vertex group.
- `[FIXED]` `blender_host/uv_paint_ops.py:975, 1130, 1176, 1214, 1250, 1271` — Weight-mutating ops return `dirty_objects=[]`, preventing live deformed `SBMS` mesh updates when an `ARMATURE` modifier is active.
- `[FIXED]` `spatial_client/scripts/main.gd:1773-1787` + `spatial_uv_paint.gd:46` — `uv_paint.symmetry_axes` is never synced with `transform_gizmo.symmetry_x/y/z`.
- `[FIXED]` `blender_host/uv_paint_ops.py:1139, 1185-1209, 1223, 1259` — `weight_mirror`, `weight_blur_all`, `weight_gradient` ignore `group_name` / `_active_weight_group`; `weight_auto_weights` misses unparented `ARMATURE` modifiers.
- `[FIXED]` `spatial_client/scripts/main.gd:1201-1204` + `ui_properties.gd:449-452` — `weight_mode_selected` does not call `_sync_context_dock_ui()`; `ui_properties.gd` double-sends `weight_set_active_group`.

### 6. Materials, Shading & Viewport Modes (`[Z]`)
- `[FIXED]` `blender_host/mesh_ops.py:797-804` — `texture_type="noise"` / `"voronoi"` crashes on `ShaderNodeMix` (`data_type="RGBA"`) because `"A"`/`"B"`/`"Result"` resolve to hidden FLOAT sockets instead of RGBA sockets.
- `[FIXED]` `blender_host/mesh_ops.py:761-766` — `_apply_material_props` deletes all links into `Base Color` on every `set_material`, wiping 3D painted `ShaderNodeTexImage` links when tweaking metallic/roughness.
- `[FIXED]` `blender_host/mesh_ops.py:680` — Cached `mat["sb_base_color"]` overrides live BSDF `Base Color` and ignores live `Emission Strength`.
- `[FIXED]` `blender_host/scene_tree.py:45` — `"glass"` preset omits `"transmission": 0.92`.
- `[FIXED]` `blender_host/mesh_ops.py` + `ui_properties.gd` — Missing multi-material slot ops (`add_material_slot`, `remove_material_slot`, `assign_material_slot`, `set_active_material_slot`), `material_slots` state metadata, and slot UI controls.

### 7. UV Editing & Texture Painting
- `[FIXED]` `blender_host/uv_paint_ops.py:155-185, 278-279` — Vertical Y-flip mismatch between Godot top-down `Image` and Blender bottom-up `img.pixels` in `PaintCanvasBuffer`.
- `[FIXED]` `spatial_client/scripts/ui_uv_editor.gd:91-94, 145-146` — `Mark Seam` / `Clear Seam` omit `mesh_builder.get_selection_params()`; `set_active_object()` does not refresh `uv_get_layout` when visible.
- `[FIXED]` `blender_host/uv_paint_ops.py:598-602, 724, 752-787` — `op_paint_dabs` auto-creating a canvas omits initial `FULL_TEXTURE`, packs `img.pack()` on every dab instead of `is_end`, and doesn't bump `engine.revision`; `paint_flood_fill` only reads `rgba` (not `color`); `uv_checker_toggle(enabled=False)` leaves checker attached when `prev_img is None`.

### 8. Shader & Geometry Nodes (`SpatialNodeGraph`)
- `[FIXED]` `spatial_client/scripts/vr_rig_controller.gd:1781-1819` — Wire drag freezes/sticks when crossing a NodeCard because `if not nhit.is_empty(): ... return true` executes before `update_wire_drag` / `finish_wire_drag`.
- `[FIXED]` `spatial_client/scripts/main.gd:1850-1868` — `add_node_browser` only calls `unpack_node_tree`; `node_cat_shader` hardcodes `"SHADER"` even in Geometry Nodes; `remove_node` is unwired.
- `[FIXED]` `blender_host/node_ops.py:265-272, 464-469, 545, 556-567, 686-691` — Socket resolution picks hidden sockets (`ShaderNodeMix`), `serialize_node_tree` omits `mute`, `set_node_input` does not sync `mat["sb_base_color"]`, and `op_node_group` needs `CompositorNodeGroup` guard.

### 9. Animation & Timeline (`SpatialTimeline`)
- `[FIXED]` `spatial_client/scripts/vr_rig_controller.gd:1839-1848` — Keyframe drag release (`_kf_drag_area != null`) is trapped inside `if tcol.has_meta(&"sb_kf_obj"):`, preventing drag-to-retime/duplicate commits.
- `[FIXED]` `blender_host/anim_ops.py:599-610` — `op_paste_pose` omits `vl.update()` + `depsgraph.update()` and returns `dirty_objects=[]` instead of `_find_skinned_children(obj)`.
- `[FIXED]` `blender_host/mesh_ops.py:2022, 2056` — `_op_transform` and `_op_transform_multi` ignore `self.anim_ops.auto_key`.
- `[FIXED]` `blender_host/anim_ops.py:313-317` — `op_insert_keyframe` on an `ARMATURE` without explicit `bone_name` should key active/selected PoseBone(s) when in Pose Mode.

### 10. Modifiers, Constraints, Shape Keys & Physics
- `[FIXED]` `spatial_client/scripts/ui_properties.gd:282, 323, 350, 409, 461` — `refresh_for_object` destroys active sliders mid-drag via `queue_free()` on incoming `scene_state`.
- `[FIXED]` `spatial_client/scripts/main.gd:1146-1151, 1188-1195, 1236-1240` — Shape Key RadialPuppet double-sends `shapekey_set_value` and lacks unpin toggle.
- `[FIXED]` `spatial_client/scripts/ui_properties.gd:377, 382` — Modifiers cap at 3 props, drop `BOOL`/`ENUM` props, and lack `^`/`v` `move_modifier` reorder buttons.
- `[FIXED]` `blender_host/mesh_ops.py:3481-3486` — `_op_apply_modifier` omits `vl.update()` + `depsgraph.update()` and `preserve_all_data_layers=True`.
- `[FIXED]` `blender_host/deform_ops.py:150-161, 177-195, 244-274` — `op_shapekey_keyframe` returns `dirty_objects=[]`; `op_constraint_add` crashes if `ctype="IK"` falls back to object constraints; `op_constraint_remove` / `op_constraint_reorder` omit skinned children and `vl.update()`.
- `[FIXED]` `blender_host/physics_ops.py:82-108, 136-140, 169-173` + `host_worker.py:451-459` + `ui_properties.gd` — `physics_set_rigidbody(enabled=False)` fails to remove `obj.rigid_body`; `object_add()` runs without clearing selection; disabling Cloth/SoftBody returns `dirty_objects=[]`; `tick_bake_step` does not bump `engine.revision`; Physics UI lacks Off toggles and active state indicators.

### 11. LookDev, Quick Render (`[F12]`) & File I/O
- `[FIXED]` `blender_host/mesh_ops.py:4110-4121` — `_op_render_still` calls `pack_sbtx_packet` with wrong kwargs (`rx/ry/rw/rh` + `revision` instead of `rect_x/rect_y/rect_w/rect_h`), silently raising `TypeError`.
- `[FIXED]` `blender_host/render_ops.py:335-343` — `_link_first(denoise, cb)` links Image into `CompositorNodeColorBalance.inputs[0]` (`"Fac"` Float) instead of `"Image"`.
- `[FIXED]` `blender_host/host_worker.py:729-750` + `file_ops.py:96-153` — `_on_depsgraph_update` missing `@bpy.app.handlers.persistent`; `new_scene`/`open_blend` fail to reset engine caches (`_edit_mode_objects`, `_selection_store`, `_explicit_mode_override`, `rig_ops._bone_sel`, `uv_paint._canvases`, `uv_paint._checker_backup`).
- `[FIXED]` `blender_host/file_ops.py:297-375` — `op_list_files` and `op_load_reference_image` ignore `params.get("directory")`.
- `[FIXED]` `blender_host/render_ops.py:144, 162, 195` — `op_world_set_mode` clears World nodes before validating `os.path.isfile(hdri_path)`.
- `[FIXED]` `spatial_client/scripts/network_client.gd:224-321` — Drops `file_saved` / `file_exported` events instead of updating `ui_file_menu.gd`.
