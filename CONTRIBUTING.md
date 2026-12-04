# Contributing to SpatialBlend

Thanks for contributing to **SpatialBlend**! Because SpatialBlend spans three decoupled tiers (`relay_server`, `blender_host`, and `spatial_client`), keeping boundaries clean makes features easy to build and test independently.

---

## Code Style & Engineering Standards

### Python (`relay_server/` & `blender_host/`)
- **Zero third-party dependencies in `relay_server/` and `host_worker.py`:** Use only Python 3.10+ standard library (`asyncio`, `struct`, `json`, etc.). `mesh_ops.py` may use `numpy`, `bpy`, `bmesh`, and `mathutils` (all bundled inside Blender).
- **Strict type annotations:** Use `from __future__ import annotations` and explicit parameter/return types everywhere.
- **Blender Main-Thread Discipline:** Never read or mutate `bpy` or `bmesh` objects from background threads. Always pass commands across the thread-safe `queue.Queue` in `host_worker.py`.
- **Vectorized Serialization:** Extract mesh buffers with Blender's `foreach_get` into NumPy arrays rather than Python `for v in mesh.vertices` loops.

### GDScript (`spatial_client/`)
- **Strict Static Typing:** Every variable, parameter, and function return type must be explicitly typed (`var speed: float = 2.0`, `func foo(x: int) -> void:`).
- **Programmatic Scene Graph:** Keep `scenes/main.tscn` minimal (root `Node3D` only). Construct new 3D nodes, UI panels, and gizmos programmatically in GDScript `_ready()` or helper methods.
- **Never Block the Render Thread:** Avoid synchronous I/O or per-vertex GDScript byte-unpacking loops on `_process()`. Use `PackedByteArray.to_vector3_array()` / `to_int32_array()` and cap per-frame packet drains.

---

## How to Add a New Modeling Tool

Suppose you want to add a **`inset`** (Inset Faces) modeling tool. Here is the exact 4-step checklist across the codebase:

### Step 1: Implement the BMesh Operator in `blender_host/mesh_ops.py`

1. Register `"inset": self._op_inset` in `BlenderMeshEngine.execute_command()`.
2. Implement `_op_inset(self, object_id: str, params: dict[str, Any]) -> OpResult`:

```python
def _op_inset(self, object_id: str, params: dict[str, Any]) -> OpResult:
    obj = self._find_object(object_id)
    if obj is None:
        return OpResult(False, "inset", object_id, f"Object '{object_id}' not found", self.revision, [], [])

    thickness = max(0.005, min(1.0, float(params.get("thickness", 0.08))))
    depth = max(-1.0, min(1.0, float(params.get("depth", 0.0))))

    self._push_undo()
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        target_faces = self._select_target_faces(obj, bm, params)
        if not target_faces:
            return OpResult(False, "inset", object_id, "No faces to inset", self.revision, [], [])
        bmesh.ops.inset_individual(bm, faces=target_faces, thickness=thickness, depth=depth)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        obj.data.update()
    finally:
        bm.free()

    self.revision += 1
    return OpResult(
        ok=True,
        op="inset",
        object_id=obj.name,
        message=f"Inset {len(target_faces)} face(s) on '{obj.name}'",
        revision=self.revision,
        dirty_objects=[obj.name],
        removed_objects=[],
    )
```

Notice that calling `self._push_undo()` automatically gives your new tool deterministic headless Undo/Redo support, and returning `dirty_objects=[obj.name]` automatically triggers `host_worker.py` to serialize and stream the updated `SBMS` binary mesh to every guest!

### Step 2: Guard Object Leases in `relay_server/relay.py`

If your new operator mutates a specific `object_id`, add `"inset"` to `LEASE_GUARDED_OPS` in `relay_server/relay.py` so two collaborators cannot clobber the same mesh simultaneously.

### Step 3: Expose the Tool in `spatial_client/`

1. **`spatial_client/scripts/spatial_palette.gd`**:
   - Add `["inset", "Inset"]` to `tool_defs` in `_build_subviewport_ui()` (and optionally `RADIAL_TOOLS`).
   - Add an `"inset"` branch to `get_tool_mapped_amount()` and `_update_param_labels()` so the physical 3D slider tunes `thickness`.
2. **`spatial_client/scripts/vr_rig_controller.gd` & `desktop_controller.gd`**:
   - Include `"inset"` in the list of face-click ops (`if _active_tool in ["extrude", "bevel", "subdivide", "smooth", "delete", "inset"]:`).
   - Optionally add a slice to `RadialPieOverlay.slices` in `desktop_controller.gd`.
3. **`spatial_client/scripts/main.gd`**:
   - Add an `"inset"` toolbar button in `_build_hud_overlay()`.
   - Add an `"inset"` case in `_on_tool_applied()` to populate `params["thickness"]`, `params["hit_point"]`, and `params["hit_normal"]`.

### Step 4: Document & Verify

1. Add the new `op` schema to [`docs/PROTOCOL.md`](docs/PROTOCOL.md).
2. Run the verification test suite (relay integration, `SBMS` round-trip, coordinate math) before opening a pull request.

---

## Pull Request Checklist

- [ ] No `TODO` placeholders or debug print spam.
- [ ] Zero external dependencies added to `relay_server/relay.py` or `blender_host/host_worker.py`.
- [ ] All GDScript files remain strictly typed and construct nodes programmatically.
- [ ] Cross-platform clean: no hardcoded Windows/OS-specific file paths or local launcher scripts.
- [ ] First-party naming only: no third-party VR/DCC product or game brand names in docs, UI strings, node names, or comments (only Blender / Godot / OpenXR where directly used).
- [ ] Updated `docs/PROTOCOL.md` if any wire message or `op` changed.
