# SpatialBlend v2 — Wire Protocol Specification

SpatialBlend communicates over standard RFC-6455 WebSockets (`ws://` or TLS-encrypted `wss://`), combining **JSON text frames** for state/commands/presence with **4-byte-aligned binary frames** for high-throughput geometry, topology, and window streaming.

When a host password is configured (`--password` / `SPATIALBLEND_PASSWORD`), the relay issues `{"type": "auth_required", "nonce": "..."}` after `hello` and verifies `{"type": "auth", "proof": "<hmac_sha256(password, nonce:room:role)>"}` before admitting the peer or returning `welcome`.

---

## 1. Binary Packet Formats (Host → Relay → Clients)

### 1.1 `SBMS` v1 — Evaluated Mesh Buffer (80-byte Header)

Used for rendered/evaluated meshes (including live Modifiers, Geometry Nodes, and skinned Armature deformation).

| Offset | Size | Type | Field |
| :--- | :--- | :--- | :--- |
| `0` | 4 | `char[4]` | Magic `"SBMS"` |
| `4` | 2 | `uint16` | Version (`1`) |
| `6` | 2 | `uint16` | `name_len` (UTF-8 bytes of `object_id`) |
| `8` | 4 | `uint32` | `revision` |
| `12` | 4 | `uint32` | `vertex_count` |
| `16` | 4 | `uint32` | `index_count` (CW triangle indices) |
| `20` | 4 | `uint32` | `flags` (`0x01` normals, `0x02` UVs, `0x04` colors, `0x08` edges) |
| `24` | 12 | `float32[3]` | Object `pos` (Godot Y-up) |
| `36` | 16 | `float32[4]` | Object `rot` quaternion `(x, y, z, w)` |
| `52` | 12 | `float32[3]` | Object `scale` |
| `64` | 16 | `float32[4]` | Base `color` RGBA |

Followed by 4-byte-padded `object_id`, `positions`, optional `normals`, `uvs`, `colors`, `indices`, and optional `edge_indices`.

### 1.2 `SBTP` v1 — Real Edit-Mode Topology Buffer (48-byte Header)

Streams raw Blender **BMesh** topology for Edit Mode so Godot renders clean **quad/n-gon wireframes** (zero triangulation diagonals), GPU-instanced `MultiMeshInstance3D` vertices, face centers, and authoritative selection bitmasks.

| Offset | Size | Type | Field |
| :--- | :--- | :--- | :--- |
| `0` | 4 | `char[4]` | Magic `"SBTP"` |
| `4` | 2 | `uint16` | Version (`1`) |
| `6` | 2 | `uint16` | `name_len` (UTF-8 bytes of `object_id`) |
| `8` | 4 | `uint32` | `revision` |
| `12` | 4 | `uint32` | `vert_count` (raw BMesh verts) |
| `16` | 4 | `uint32` | `edge_count` (clean quad/n-gon edges) |
| `20` | 4 | `uint32` | `face_count` (raw BMesh polygons) |
| `24` | 4 | `uint32` | `sel_vert_bytes` (4-byte padded bitmask) |
| `28` | 4 | `uint32` | `sel_edge_bytes` (4-byte padded bitmask) |
| `32` | 4 | `uint32` | `sel_face_bytes` (4-byte padded bitmask) |
| `36` | 4 | `uint32` | `flags` (`0x01 = SBTP_HAS_SEAMS`, `0x02 = SBTP_HAS_WEIGHTS`, `0x04 = SBTP_EDIT_ACTIVE`) |
| `40` | 4 | `uint32` | `seam_edge_bytes` (4-byte padded bitmask, present when `flags & 0x01`) |
| `44` | 4 | `uint32` | `weight_bytes` (4-byte padded `uint8[vert_count]` normalized `0–255` weights, present when `flags & 0x02`) |

Payload sections in order:
1. `object_id` UTF-8 bytes padded to 4-byte alignment
2. `vert_positions`: `vert_count * 3` `float32` (Godot local Y-up)
3. `edge_indices`: `edge_count * 2` `uint32` `(v0, v1)`
4. `face_centers`: `face_count * 3` `float32`
5. `face_normals`: `face_count * 3` `float32`
6. `sel_vert_mask`, `sel_edge_mask`, `sel_face_mask` (bit `i` = element `i` selected)
7. Optional `seam_edge_mask` (`seam_edge_bytes`, bit `i` = edge `i` is a marked UV seam)
8. Optional `vert_weights_u8` (`weight_bytes`, byte `i` = `uint8(round(weight * 255))` for active vertex group)

### 1.3 `SBTX` v1 — Binary Texture, Dirty Paint Tile, Render & HDRI Frame (32-Byte Header)

Routed transparently by `relay_server/relay.py` (`FULL_TEXTURE` and `HDRI_PREVIEW` cached by `asset_hash` alongside `sbtx_meta` JSON headers for instant peer join).

| Offset | Size | Type | Field |
| :--- | :--- | :--- | :--- |
| `0` | 4 | `char[4]` | Magic `"SBTX"` |
| `4` | 2 | `uint16` | `flags` (`0x01 = FULL_TEXTURE`, `0x02 = DIRTY_TILE`, `0x04 = RENDER_RESULT`, `0x08 = HDRI_PREVIEW`) |
| `6` | 2 | `uint16` | `encoding` (`0 = RAW_RGBA8`, `1 = PNG`, `2 = RGBE_HDR`) |
| `8` | 8 | `uint64` | `asset_hash` (64-bit FNV-1a hash of object/image name) |
| `16` | 4 | `uint32` | `rect_x` (pixel X offset; `0` for full images) |
| `20` | 4 | `uint32` | `rect_y` (pixel Y offset; `0` for full images) |
| `24` | 4 | `uint32` | `rect_w` (pixel width) |
| `28` | 4 | `uint32` | `rect_h` (pixel height) |

Immediately followed by raw encoded pixel/image bytes.

### 1.4 `SBVP` v1 — Live Blender Window Portal Frame

Magic `"SBVP"` + width/height/format + compressed image payload for optional Win32 live Blender window mirroring inside VR.

---

## 2. JSON Envelope & Core Commands

Every command sent from Client → Relay → Host uses:

```json
{
  "type": "cmd",
  "req_id": "c_0042",
  "op": "extrude",
  "object_id": "Cube",
  "params": { "selection_mode": "face", "amount": 0.35 }
}
```

### Phase 1 — File Lifecycle, Outliner, Primitives, Swatches & Camera Preview
- `new_scene`, `open_blend`, `save_blend`, `save_as`, `import_asset`, `export_asset`, `list_files`, `load_reference_image`
- `add_primitive` (`cube`, `quad_sphere`, `sphere`, `cylinder`, `cone`, `torus`, `plane`, `monkey`, `gaussian_splat`)
- `add_light` (`POINT`, `SPOT`, `SUN`, `AREA`), `place_camera`, `camera_preview`, `render_still`
- `set_visibility`, `set_lock`, `rename_object`, `parent_object`, `reorder_outliner`, `create_collection`, `move_to_collection`
- `add_modifier`, `remove_modifier`, `apply_modifier`, `toggle_modifier`, `move_modifier`, `set_modifier_target`, `set_rna_prop`, `apply_swatch`, `set_material`
- `clone_pull` (`linked: false` = `Shift+D`, `linked: true` = `Alt+D`), `adjust_last_op` (`F9`), `undo`, `redo`, `sync_all`

### Phase 2 — Real Edit-Mode Topology, Sculpt & Grease Pencil 3
- `set_edit_mode`, `select_elements` (point / multi / `sphere_center` + `sphere_radius`), `select_all`, `select_linked`, `select_edge_loop`, `hide_elements`, `unhide_elements`
- `move_elements`, `scale_elements`, `rotate_elements`, `extrude`, `inset`, `bevel`, `loop_cut`, `subdivide`, `knife_bisect`, `merge_verts`, `fill_face`, `bridge_edge_loops`, `smooth`, `relax_edge_loops`, `curve_edge_loops`, `dissolve_elements`, `delete_elements`
- `sculpt_stroke` (`draw`, `clay_strips`, `inflate`, `grab`, `smooth`, `crease`, `pinch` + `pressure` + `symmetry_x/y/z`), `voxel_remesh`
- `add_ribbon_stroke`, `move_curve_point`, `add_gp3_stroke`

### Phase 3 — 3D Spatial Node Editor (Geometry / Shader / Compositor)
- `unpack_node_tree`, `pack_node_tree`, `add_node`, `remove_node`, `move_node`, `link_sockets`, `unlink_sockets`, `set_node_input`, `bind_object_socket`, `get_node_catalog`
- Host broadcasts `node_tree_state` & `node_catalog_result` events.

### Phase 4 — Spatial Timeline (Slotted Actions) & Armature Rigging
- `get_timeline`, `set_frame`, `set_frame_range`, `insert_keyframe`, `move_keyframe`, `duplicate_keyframe`, `delete_keyframe`, `set_keyframe_interpolation`, `slide_clip`, `get_onion_skin`
- `add_armature`, `parent_to_armature`, `parent_to_bone` (`Ctrl+P` Bone Parent keeping transform), `pose_bone`, `reset_pose`, `add_shape_key`, `set_shape_key`
- Host broadcasts `timeline_state` & `onion_skin_state` events.

### Phase 5 — UV Mapping, 3D Texture/Weight Paint, Shape Keys, Constraints, Physics & Look-Dev Render
- **UV & Texture/Weight Paint:** `uv_mark_seam`, `uv_unwrap`, `uv_pack_islands`, `uv_checker_toggle`, `uv_get_layout`, `paint_new_texture`, `paint_dabs`, `paint_flood_fill`, `paint_undo`, `paint_redo`, `weight_paint_stroke`, `weight_set_active_group`
- **Shape Keys & Constraints:** `shapekey_add`, `shapekey_remove`, `shapekey_rename`, `shapekey_set_active`, `shapekey_set_value`, `shapekey_keyframe`, `constraint_add`, `constraint_update`, `constraint_remove`, `constraint_reorder`, `constraint_set_target`
- **Physics Simulation:** `physics_set_rigidbody`, `physics_set_cloth`, `physics_set_softbody`, `physics_set_collision`, `physics_bake_start`, `physics_bake_cancel`, `physics_free_bake`
- **World, Compositor 5.3 & Render Queue:** `world_set_mode`, `compositor_update`, `render_queue_start`, `render_cancel`
- Host broadcasts `sbtx_meta`, `uv_layout_result`, `physics_progress`, `render_progress`, `world_state`, and `compositor_state` events alongside binary `SBTX` frames.

---

## 3. Soft Object & Node-Tree Leases

The relay server enforces 15-second soft leases (`lease_acquire`, `lease_release`, `lease_update`, `lease_denied`) on all mutating object, topology, node-tree, rig, and keyframe commands (`LEASE_GUARDED_OPS`). Leases auto-expire on TTL or immediately on peer disconnect.
