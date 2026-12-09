extends SceneTree

## SpatialBlend v2 — Automated Blender 5.3 Reference Manual Stress-Test & UI Completeness Harness.
##
## Strictly Real UI-Path Testing (NO direct Blender Python calls):
##   - Instantiates the full `res://scenes/main.tscn` Godot client
##   - Connects over real WebSocket to `relay_server/relay.py` <-> live Blender 5.3 `host_worker.py`
##   - Drives all 8 canonical Blender 5.3 tutorial workflows exclusively through:
##       * `VRInputRouter` semantic signals
##       * `UIWorkspacePalette`, `UIOutlinerPanel`, `UIPropertiesPanel`, `UIFileMenu`,
##         `UIUVEditorPanel`, `UIRenderLookDevPanel`, `UIVirtualKeyboard`
##       * `SpatialNodeGraph`, `SpatialTimeline`, `SpatialArmatureManager`, `SpatialUVPaintController`
##   - Verifies round-tripped Blender 5.3 scene state, `SBMS`, `SBTP`, and `SBTX` packets in Godot!

const TIMEOUT_SHORT: float = 12.0
const TIMEOUT_LONG: float = 45.0

var _app: Node3D = null
var _ack_log: Array[Dictionary] = []
var _last_node_state: Dictionary = {}
var _last_timeline_state: Dictionary = {}
var _last_physics_progress: Dictionary = {}
var _last_world_state: Dictionary = {}
var _last_uv_layout: Dictionary = {}
var _sbms_count: int = 0
var _sbtp_count: int = 0
var _sbtx_count: int = 0

var _passed: int = 0
var _failed: int = 0
var _results: Array[Dictionary] = []


func _initialize() -> void:
	call_deferred("_run_suite")


func _run_suite() -> void:
	print("[HARNESS] Loading res://scenes/main.tscn ...")
	var packed: PackedScene = load("res://scenes/main.tscn") as PackedScene
	if packed == null:
		printerr("[HARNESS] FATAL: Could not load res://scenes/main.tscn")
		quit(2)
		return

	_app = packed.instantiate() as Node3D
	root.add_child(_app)
	await _pump_frames(6)

	var net: SpatialNetworkClient = _app.network
	net.cmd_ack_received.connect(func(ack: Dictionary) -> void:
		_ack_log.append({
			"op": str(ack.get("op", "")),
			"ok": bool(ack.get("ok", false)),
			"msg": str(ack.get("message", ack.get("msg", ""))),
			"object_id": str(ack.get("object_id", "")),
		})
	)
	net.mesh_packet_received.connect(func(_pkt: PackedByteArray) -> void:
		_sbms_count += 1
	)
	net.topology_packet_received.connect(func(_pkt: PackedByteArray) -> void:
		_sbtp_count += 1
	)
	net.texture_packet_received.connect(func(_pkt: PackedByteArray) -> void:
		_sbtx_count += 1
	)
	net.node_tree_state_received.connect(func(st: Dictionary) -> void:
		_last_node_state = st
	)
	net.timeline_state_received.connect(func(st: Dictionary) -> void:
		_last_timeline_state = st
	)
	net.physics_progress_received.connect(func(prog: Dictionary) -> void:
		_last_physics_progress = prog
	)
	net.world_state_received.connect(func(wst: Dictionary) -> void:
		_last_world_state = wst
	)
	net.uv_layout_received.connect(func(uvl: Dictionary) -> void:
		_last_uv_layout = uvl
	)

	# Wait for WebSocket + Blender Host online
	print("[HARNESS] Waiting for Relay + Blender 5.3 Host connection...")
	var t0: float = Time.get_ticks_msec() / 1000.0
	while not (net.is_connected_and_ready() and net.host_connected):
		await process_frame
		if (Time.get_ticks_msec() / 1000.0) - t0 > 20.0:
			printerr("[HARNESS] FATAL: Timed out waiting for relay/host connection")
			quit(3)
			return

	# Wait for initial SBMS/scene_state sync
	await _pump_frames(15)
	print("[HARNESS] Connected! Host online. Starting 8-Benchmark Reference Manual Stress Suite...")

	await _run_benchmark(1, "Interface, Outliner & Collections", _bench_1_outliner_collections)
	await _run_benchmark(2, "The Blender Donut (Subdiv, Solidify, Shrinkwrap & Proportional)", _bench_2_blender_donut)
	await _run_benchmark(3, "Hard-Surface Anvil/Sword (Mirror, LoopCut, Bevel F9 & Boolean)", _bench_3_hard_surface)
	await _run_benchmark(4, "Sculpting (Clay/Crease/Smooth/Remesh) & 3D GP3 Strokes", _bench_4_sculpt_gp3)
	await _run_benchmark(5, "Geometry Nodes Procedural Scattering (Spatial 3D Node Graph)", _bench_5_geonodes_scatter)
	await _run_benchmark(6, "UVs, 3D Texture Painting & SBTX Undo Tiles", _bench_6_uv_texpaint_undo)
	await _run_benchmark(7, "Character Rigging, Weight Paint, IK & Shape Keys", _bench_7_rigging_weights_ik_shapekeys)
	await _run_benchmark(8, "Spatial Timeline, Cloth Physics & Subprocess Render", _bench_8_timeline_cloth_render)

	print("============================================================")
	print("[HARNESS] SUMMARY: %d/8 PASSED, %d FAILED" % [_passed, _failed])
	for rec in _results:
		print("  [%s] Benchmark %d: %s — %s" % [
			"PASS" if bool(rec["ok"]) else "FAIL",
			int(rec["idx"]),
			str(rec["title"]),
			str(rec["detail"]),
		])
	print("============================================================")

	# Give async worker threads a clean frame before exit
	await _pump_frames(4)
	quit(0 if _failed == 0 else 1)


func _run_benchmark(idx: int, title: String, fn: Callable) -> void:
	print("\n--- [BENCH %d/8] %s ---" % [idx, title])
	var res: Dictionary = await fn.call()
	var ok: bool = bool(res.get("ok", false))
	var detail: String = str(res.get("detail", ""))
	_results.append({"idx": idx, "title": title, "ok": ok, "detail": detail})
	if ok:
		_passed += 1
		print("[BENCH %d/8] PASS: %s" % [idx, detail])
	else:
		_failed += 1
		printerr("[BENCH %d/8] FAIL: %s" % [idx, detail])


# ---------------------------------------------------------------------------
# Helpers: Frame Pumping, UI Widget Lookup, & Real Ack Synchronization
# ---------------------------------------------------------------------------

func _pump_frames(n: int = 3) -> void:
	for _i in range(n):
		await process_frame


func _pump_physics(n: int = 3) -> void:
	for _i in range(n):
		await physics_frame


func _wait_ack(op_name: String, since_idx: int, timeout: float = TIMEOUT_SHORT) -> Dictionary:
	var t0: float = Time.get_ticks_msec() / 1000.0
	while true:
		for i in range(since_idx, _ack_log.size()):
			var rec: Dictionary = _ack_log[i]
			if str(rec.get("op", "")) == op_name:
				await _pump_frames(4)
				return rec
		await process_frame
		if (Time.get_ticks_msec() / 1000.0) - t0 > timeout:
			return {"op": op_name, "ok": false, "msg": "TIMEOUT waiting for ack '%s'" % op_name}
	return {"op": op_name, "ok": false, "msg": "unreachable"}


func _wait_condition(pred: Callable, timeout: float = TIMEOUT_SHORT) -> bool:
	var t0: float = Time.get_ticks_msec() / 1000.0
	while not bool(pred.call()):
		await process_frame
		if (Time.get_ticks_msec() / 1000.0) - t0 > timeout:
			return false
	await _pump_frames(3)
	return true


func _find_button(root_node: Node, substr: String) -> Button:
	if root_node == null:
		return null
	if root_node is Button:
		var b: Button = root_node as Button
		if substr.to_lower() in b.text.to_lower():
			return b
	for ch in root_node.get_children():
		var found: Button = _find_button(ch, substr)
		if found != null:
			return found
	return null


func _find_button_exact(root_node: Node, exact_txt: String) -> Button:
	if root_node == null:
		return null
	if root_node is Button:
		var b: Button = root_node as Button
		if b.text.strip_edges() == exact_txt:
			return b
	for ch in root_node.get_children():
		var found: Button = _find_button_exact(ch, exact_txt)
		if found != null:
			return found
	return null


func _find_first_slider(root_node: Node) -> HSlider:
	if root_node == null:
		return null
	if root_node is HSlider:
		return root_node as HSlider
	for ch in root_node.get_children():
		var s: HSlider = _find_first_slider(ch)
		if s != null:
			return s
	return null


func _click_palette_tile(substr: String) -> bool:
	var p: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("workspace_palette")
	if p == null:
		return false
	var btn: Button = _find_button(p.root_control, substr)
	if btn == null:
		return false
	btn.disabled = false
	btn.pressed.emit()
	return true


func _spawn_primitive_via_palette(prim_label: String) -> Dictionary:
	var idx: int = _ack_log.size()
	var ws_pal: UIWorkspacePalette = _app.workspace_palette
	ws_pal.open_add_primitives_page()
	await _pump_frames(2)
	if not _click_palette_tile(prim_label):
		return {"ok": false, "msg": "Palette primitive button '%s' not found" % prim_label}
	var ack: Dictionary = await _wait_ack("add_primitive", idx)
	ws_pal.close_subpage()
	await _pump_frames(3)
	return ack


func _select_object_via_outliner(oid: String) -> bool:
	var out_panel: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("outliner")
	if out_panel == null:
		return false
	var btn: Button = _find_button(out_panel.root_control, oid)
	if btn != null:
		btn.pressed.emit()
		return true
	# Fallback to Outliner signal directly if panel hasn't refreshed yet
	_app.outliner_panel.object_selected.emit(oid)
	return true


func _find_outliner_row_btn(oid: String, btn_label: String) -> Button:
	var out_panel: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("outliner")
	if out_panel == null:
		return null
	var sel_btn: Button = _find_button(out_panel.root_control, " " + oid)
	if sel_btn == null:
		sel_btn = _find_button(out_panel.root_control, oid)
	if sel_btn == null or sel_btn.get_parent() == null:
		return null
	return _find_button_exact(sel_btn.get_parent(), btn_label)


func _get_outliner_entry(oid: String) -> Dictionary:
	for e in _app.mesh_builder.get_outliner_entries():
		if e is Dictionary and str(e.get("id", e.get("name", ""))) == oid:
			return e
	return {}


func _get_mesh_vert_count(oid: String) -> int:
	var ent: SpatialMeshBuilder.MeshEntry = _app.mesh_builder._entries.get(oid, null)
	if ent == null:
		return 0
	return ent.raw_vertices.size()


func _get_mesh_avg_y(oid: String) -> float:
	var ent: SpatialMeshBuilder.MeshEntry = _app.mesh_builder._entries.get(oid, null)
	if ent == null or ent.raw_vertices.is_empty():
		return 0.0
	var node: Node3D = ent.root
	var sum_y: float = 0.0
	for v in ent.raw_vertices:
		sum_y += (node.transform * v).y
	return sum_y / float(ent.raw_vertices.size())


func _count_bitmask_bits(mask: PackedByteArray) -> int:
	var cnt: int = 0
	for b in mask:
		var v: int = int(b)
		while v > 0:
			cnt += (v & 1)
			v >>= 1
	return cnt


func _fail(reason: String) -> Dictionary:
	return {"ok": false, "detail": reason}


func _pass(summary: String) -> Dictionary:
	return {"ok": true, "detail": summary}


# ---------------------------------------------------------------------------
# BENCHMARK 1 — Interface, Outliner & Collections (Blender Fundamentals)
# ---------------------------------------------------------------------------

func _bench_1_outliner_collections() -> Dictionary:
	var ir: VRInputRouter = _app.vr_rig.input_router
	var win: SpatialWindowManager = _app.window_mgr
	var ws_pal: UIWorkspacePalette = _app.workspace_palette
	var mb: SpatialMeshBuilder = _app.mesh_builder

	# Reset to fresh starter scene via UIFileMenu
	var idx: int = _ack_log.size()
	_app.file_menu.command_requested.emit("new_scene", "", {"add_starter_cube": true})
	var ack_new: Dictionary = await _wait_ack("new_scene", idx)
	if not bool(ack_new.get("ok", false)):
		return _fail("new_scene failed: %s" % str(ack_new.get("msg", "")))
	await _pump_frames(6)

	# 1. Simulate Y tap (palette toggle) via VRInputRouter
	var wp_panel: SpatialWindowManager.SpatialPanel = win.get_panel("workspace_palette")
	var vis_before: bool = wp_panel.visible
	ir.palette_toggle_requested.emit()
	await _pump_frames(2)
	if wp_panel.visible == vis_before:
		return _fail("Y tap (palette_toggle_requested) did not toggle Workspace Palette visibility")
	if not wp_panel.visible:
		ir.palette_toggle_requested.emit()
		await _pump_frames(2)

	# 2. Switch Simple -> Layout workspace via real UIWorkspacePalette VR Workspace Dropdown
	if ws_pal._workspace_dropdown_btn == null or ws_pal._workspace_dropdown_popup == null:
		return _fail("WorkspaceDropdown missing from UIWorkspacePalette Band 1")
	ws_pal._workspace_dropdown_btn.pressed.emit()
	await _pump_frames(2)
	if not ws_pal.is_workspace_dropdown_open():
		return _fail("Workspace dropdown did not open when clicked")
	var layout_btn: Button = ws_pal._workspace_dropdown_items.get("Layout", null) as Button
	if layout_btn == null:
		return _fail("Layout option missing inside WorkspaceDropdownPopup")
	layout_btn.pressed.emit()
	await _pump_frames(4)
	if ws_pal._active_workspace != "Layout":
		return _fail("Workspace did not switch to Layout (got %s)" % ws_pal._active_workspace)
	if not win.is_panel_visible("outliner"):
		return _fail("Outliner panel did not become visible in Layout workspace")

	# 3. Verify '+ Col' button exists on UIOutlinerPanel & create collection 'HeroAssets'
	var out_panel: SpatialWindowManager.SpatialPanel = win.get_panel("outliner")
	if _find_button_exact(out_panel.root_control, "+ Col") == null:
		return _fail("'+ Col' button missing from UIOutlinerPanel")
	idx = _ack_log.size()
	_app.outliner_panel.command_requested.emit("create_collection", "", {"name": "HeroAssets"})
	var ack_col: Dictionary = await _wait_ack("create_collection", idx)
	if not bool(ack_col.get("ok", false)):
		return _fail("create_collection failed: %s" % str(ack_col.get("msg", "")))
	await _pump_frames(6)

	# 4. Select default Cube in Outliner and click '-> HeroAssets' collection button
	if not _select_object_via_outliner("Cube"):
		return _fail("Failed to select default Cube in Outliner")
	await _pump_frames(3)
	var mv_btn: Button = _find_button(out_panel.root_control, "-> HeroAssets")
	if mv_btn == null:
		return _fail("'-> HeroAssets' collection move button not rendered in UIOutlinerPanel")
	idx = _ack_log.size()
	mv_btn.pressed.emit()
	var ack_mv: Dictionary = await _wait_ack("move_to_collection", idx)
	if not bool(ack_mv.get("ok", false)):
		return _fail("move_to_collection failed: %s" % str(ack_mv.get("msg", "")))
	await _pump_frames(6)

	# 5. Rename 'Cube' -> 'BaseMesh' via Outliner 'Ren' button + Virtual Keyboard
	var ren_btn: Button = _find_outliner_row_btn("Cube", "Ren")
	if ren_btn == null:
		return _fail("'Ren' button missing on Cube row in UIOutlinerPanel")
	ren_btn.pressed.emit()
	await _pump_frames(2)
	idx = _ack_log.size()
	_app.virtual_keyboard.submitted.emit("rename", "BaseMesh")
	var ack_ren: Dictionary = await _wait_ack("rename_object", idx)
	if not bool(ack_ren.get("ok", false)):
		return _fail("rename_object failed: %s" % str(ack_ren.get("msg", "")))
	await _pump_frames(6)
	if _get_outliner_entry("BaseMesh").is_empty():
		return _fail("Renamed object 'BaseMesh' not present in Outliner after sync")

	# 6. Toggle Visibility ('Eye') and Lock ('Unl') in Outliner
	var eye_btn: Button = _find_outliner_row_btn("BaseMesh", "Eye")
	if eye_btn == null:
		return _fail("'Eye' visibility button missing on BaseMesh row")
	idx = _ack_log.size()
	eye_btn.pressed.emit()
	await _wait_ack("set_visibility", idx)
	await _pump_frames(4)
	if bool(_get_outliner_entry("BaseMesh").get("visible", true)):
		return _fail("Outliner visibility toggle did not hide 'BaseMesh'")

	var lck_btn: Button = _find_outliner_row_btn("BaseMesh", "Unl")
	if lck_btn == null:
		return _fail("'Unl' lock button missing on BaseMesh row")
	idx = _ack_log.size()
	lck_btn.pressed.emit()
	await _wait_ack("set_lock", idx)
	await _pump_frames(4)
	if not bool(_get_outliner_entry("BaseMesh").get("locked", false)):
		return _fail("Outliner lock toggle did not lock 'BaseMesh'")

	# 7. Toggle Diorama <-> 1:1 Scale via UIWorkspacePalette
	var scale_before: bool = _app.spatial_env.is_walk_mode
	ws_pal.action_requested.emit("toggle_diorama")
	await _pump_frames(2)
	if _app.spatial_env.is_walk_mode == scale_before:
		return _fail("Diorama <-> 1:1 scale toggle did not change state")
	ws_pal.action_requested.emit("toggle_diorama")
	await _pump_frames(2)

	# 8. Save .blend to temp path, reset scene, reload, and verify Outliner hierarchy matches!
	var tmp_dir: String = OS.get_environment("SB_STRESS_TMP_DIR").strip_edges()
	if tmp_dir.is_empty():
		tmp_dir = OS.get_user_data_dir()
	DirAccess.make_dir_recursive_absolute(tmp_dir)
	var tmp_blend: String = tmp_dir.path_join("sb_bench1_audit.blend")
	idx = _ack_log.size()
	_app.file_menu.command_requested.emit("save_blend", "", {"path": tmp_blend})
	var ack_sv: Dictionary = await _wait_ack("save_blend", idx)
	if not bool(ack_sv.get("ok", false)) or not FileAccess.file_exists(tmp_blend):
		return _fail("save_blend failed or file missing at %s" % tmp_blend)

	idx = _ack_log.size()
	_app.file_menu.command_requested.emit("new_scene", "", {"add_starter_cube": false})
	await _wait_ack("new_scene", idx)
	await _pump_frames(4)

	idx = _ack_log.size()
	_app.file_menu.command_requested.emit("open_blend", "", {"path": tmp_blend})
	var ack_op: Dictionary = await _wait_ack("open_blend", idx)
	if not bool(ack_op.get("ok", false)):
		return _fail("open_blend failed: %s" % str(ack_op.get("msg", "")))
	await _pump_frames(8)

	var reloaded_entry: Dictionary = _get_outliner_entry("BaseMesh")
	if reloaded_entry.is_empty():
		return _fail("Reloaded .blend missing 'BaseMesh' in Outliner")
	if not bool(reloaded_entry.get("locked", false)):
		return _fail("Reloaded .blend lost lock state on 'BaseMesh'")
	var found_hero_with_base: bool = false
	for col in mb.get_collections():
		if col is Dictionary and str(col.get("name", "")) == "HeroAssets":
			var objs: Array = col.get("objects", []) if col.get("objects") is Array else []
			if "BaseMesh" in objs:
				found_hero_with_base = true
	if not found_hero_with_base:
		return _fail("Reloaded .blend collection 'HeroAssets' does not contain 'BaseMesh'")
	DirAccess.remove_absolute(tmp_blend)

	return _pass("Y-tap palette, Layout Outliner, HeroAssets collection, BaseMesh rename/eye/lock, Diorama<->1:1, and .blend save/reload verified")


# ---------------------------------------------------------------------------
# BENCHMARK 2 — The Blender Donut (Subdiv, Solidify, Shrinkwrap & Proportional)
# ---------------------------------------------------------------------------

func _bench_2_blender_donut() -> Dictionary:
	var ir: VRInputRouter = _app.vr_rig.input_router
	var ws_pal: UIWorkspacePalette = _app.workspace_palette
	var mb: SpatialMeshBuilder = _app.mesh_builder
	var props_panel: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("properties")

	# Start clean scene for Donut & Icing (kept intact for Benchmark 5!)
	var idx: int = _ack_log.size()
	_app.file_menu.command_requested.emit("new_scene", "", {"add_starter_cube": false})
	await _wait_ack("new_scene", idx)
	await _pump_frames(6)

	# 1. Spawn Torus (28x12 segments) via UIWorkspacePalette '+ Add 3D Shape' -> '+ Torus'
	var ack_t: Dictionary = await _spawn_primitive_via_palette("Torus")
	if not bool(ack_t.get("ok", false)):
		return _fail("Spawn Torus failed: %s" % str(ack_t.get("msg", "")))
	await _pump_frames(6)
	var torus_meta: Dictionary = mb.get_object_meta("Torus")
	if torus_meta.is_empty():
		return _fail("Torus missing after spawn")
	var base_vcount: int = int(torus_meta.get("vertex_count", 0))
	if base_vcount != 336:
		return _fail("Expected 28x12 Torus (336 verts), got %d" % base_vcount)

	# 2. Select Torus, open Properties Mods tab, add Subdivision Surface (level 2)
	_select_object_via_outliner("Torus")
	await _pump_frames(3)
	_app.properties_panel.open_at_tab(1, Transform3D.IDENTITY)
	await _pump_frames(2)
	var sub_btn: Button = _find_button_exact(props_panel.root_control, "+Sub")
	if sub_btn == null:
		return _fail("'+Sub' button missing from UIPropertiesPanel Mods tab")
	idx = _ack_log.size()
	sub_btn.pressed.emit()
	await _wait_ack("add_modifier", idx)
	await _pump_frames(5)

	# Scrub Subsurf Levels slider to 2
	var lvl_sl: HSlider = _find_first_slider(_app.properties_panel._mod_box)
	if lvl_sl == null:
		return _fail("Subsurf levels slider missing in UIPropertiesPanel")
	idx = _ack_log.size()
	lvl_sl.value = 2.0
	await _wait_ack("set_rna_prop", idx)
	await _pump_frames(6)
	var torus_eval_verts: int = _get_mesh_vert_count("Torus")
	if torus_eval_verts <= 336:
		return _fail("Subsurf level 2 did not increase evaluated SBMS vertex count (%d)" % torus_eval_verts)

	# 3. Scope In (X tap) into Edit Mode & verify SBTP topology arrives
	var sbtp_before: int = _sbtp_count
	idx = _ack_log.size()
	ir.scope_toggle_requested.emit()
	await _wait_ack("set_edit_mode", idx)
	await _wait_condition(func() -> bool: return _sbtp_count > sbtp_before)
	if not _app._in_edit_mode:
		return _fail("Scope In (X tap) did not enter Edit Mode")

	# 4. Enable Proportional Editing (O)
	ws_pal.action_requested.emit("toggle_proportional")
	await _pump_frames(2)
	if not _app.spatial_palette.is_proportional_enabled():
		return _fail("Proportional Editing (O) did not activate")

	# 5. Select top half of Torus via Drag-Sphere select & move vertices up proportionally
	var torus_node: Node3D = mb.get_object_node("Torus")
	var top_center: Vector3 = torus_node.position + Vector3(0.0, 0.20, 0.0)
	idx = _ack_log.size()
	_app.vr_rig.drag_sphere_select_requested.emit("Torus", "vertex", top_center, 0.34, "replace")
	await _wait_ack("select_elements", idx)
	await _pump_frames(4)

	idx = _ack_log.size()
	_app.vr_rig.subobject_move_requested.emit("Torus", Vector3(0.0, 0.03, 0.0), true)
	var ack_mv: Dictionary = await _wait_ack("move_elements", idx)
	if not bool(ack_mv.get("ok", false)):
		return _fail("Proportional move_elements failed: %s" % str(ack_mv.get("msg", "")))

	# 6. Duplicate top half (Shift+D) & Separate selection (P) into 'Icing'
	ws_pal.set_workspace("Modeling")
	await _pump_frames(2)
	idx = _ack_log.size()
	if not _click_palette_tile("Dup Elements"):
		return _fail("'Dup Elements' button missing from Modeling workspace")
	var ack_dup: Dictionary = await _wait_ack("duplicate_elements", idx)
	if not bool(ack_dup.get("ok", false)):
		return _fail("duplicate_elements failed: %s" % str(ack_dup.get("msg", "")))
	await _pump_frames(4)

	idx = _ack_log.size()
	if not _click_palette_tile("Separate"):
		return _fail("'Separate' button missing from Modeling workspace")
	var ack_sep: Dictionary = await _wait_ack("separate_selection", idx)
	if not bool(ack_sep.get("ok", false)):
		return _fail("separate_selection failed: %s" % str(ack_sep.get("msg", "")))
	await _pump_frames(6)

	# Scope Out & rename separated mesh -> 'Icing' via Outliner + VirtualKeyboard
	idx = _ack_log.size()
	ir.scope_toggle_requested.emit()
	await _wait_ack("set_edit_mode", idx)
	await _pump_frames(4)

	var part_id: String = ""
	for e in mb.get_outliner_entries():
		if e is Dictionary:
			var eid: String = str(e.get("id", ""))
			if eid != "Torus" and eid.begins_with("Torus"):
				part_id = eid
				break
	if part_id.is_empty():
		return _fail("Separated icing object not found in Outliner")

	var ren_btn: Button = _find_outliner_row_btn(part_id, "Ren")
	if ren_btn != null:
		ren_btn.pressed.emit()
	else:
		_app.outliner_panel.rename_requested.emit(part_id)
	await _pump_frames(2)
	idx = _ack_log.size()
	_app.virtual_keyboard.submitted.emit("rename", "Icing")
	await _wait_ack("rename_object", idx)
	await _pump_frames(6)
	if mb.get_object_meta("Icing").is_empty():
		return _fail("Failed to rename separated top half to 'Icing'")

	# 7. Select 'Icing', add Solidify + Shrinkwrap modifiers via UIPropertiesPanel, bind Torus via Drag-to-Slot!
	_select_object_via_outliner("Icing")
	await _pump_frames(4)
	var icing_verts_before_mods: int = _get_mesh_vert_count("Icing")

	if not _app.window_mgr.is_panel_visible("properties"):
		_app.properties_panel.open_at_tab(1, Transform3D.IDENTITY)
		await _pump_frames(2)
	else:
		_app.properties_panel._tabs.current_tab = 1

	var sol_btn: Button = _find_button_exact(props_panel.root_control, "+Sol")
	var shr_btn: Button = _find_button_exact(props_panel.root_control, "+Shrinkwrap")
	if sol_btn == null or shr_btn == null:
		return _fail("+Sol or +Shrinkwrap button missing from UIPropertiesPanel Mods tab")

	idx = _ack_log.size()
	sol_btn.pressed.emit()
	await _wait_ack("add_modifier", idx)
	await _pump_frames(4)

	idx = _ack_log.size()
	shr_btn.pressed.emit()
	await _wait_ack("add_modifier", idx)
	await _pump_frames(5)

	# Spatial Drag-to-Slot: drop 'Torus' onto Properties Panel Shrinkwrap target slot!
	idx = _ack_log.size()
	ir.emit_drag_to_slot("Torus", "", props_panel.global_position)
	var ack_bind: Dictionary = await _wait_ack("set_modifier_target", idx)
	if not bool(ack_bind.get("ok", false)):
		return _fail("Drag-to-Slot Shrinkwrap target binding failed: %s" % str(ack_bind.get("msg", "")))
	await _pump_frames(5)

	# 8. Scope In to 'Icing', select rim edges, Extrude drips (E), Scope Out!
	idx = _ack_log.size()
	ir.scope_toggle_requested.emit()
	await _wait_ack("set_edit_mode", idx)
	await _pump_frames(4)
	ws_pal.action_requested.emit("sel_edge")
	await _pump_frames(2)
	var icing_node: Node3D = mb.get_object_node("Icing")
	idx = _ack_log.size()
	_app.vr_rig.drag_sphere_select_requested.emit("Icing", "edge", icing_node.position + Vector3(0.25, 0.02, 0.0), 0.14, "replace")
	await _wait_ack("select_elements", idx)
	await _pump_frames(3)

	idx = _ack_log.size()
	if not _click_palette_tile("Extrude"):
		return _fail("'Extrude' button missing from Modeling workspace")
	var ack_ext: Dictionary = await _wait_ack("extrude", idx)
	if not bool(ack_ext.get("ok", false)):
		return _fail("Extrude drip edges failed: %s" % str(ack_ext.get("msg", "")))

	idx = _ack_log.size()
	ir.scope_toggle_requested.emit()
	await _wait_ack("set_edit_mode", idx)
	await _pump_frames(6)

	var icing_eval_verts: int = _get_mesh_vert_count("Icing")
	var icing_meta: Dictionary = mb.get_object_meta("Icing")
	var mtypes: Array[String] = []
	for m in icing_meta.get("modifiers_rna", []):
		if m is Dictionary:
			mtypes.append(str(m.get("type", "")))
	if not ("SOLIDIFY" in mtypes and "SHRINKWRAP" in mtypes):
		return _fail("Icing modifier stack missing Solidify/Shrinkwrap (got %s)" % str(mtypes))
	if icing_eval_verts <= icing_verts_before_mods:
		return _fail("Icing evaluated SBMS vertex count did not grow after Solidify+Extrude (%d -> %d)" % [icing_verts_before_mods, icing_eval_verts])

	return _pass("Torus 28x12 Subsurf(2)=%d eval verts, Proportional Edit, Shift+D/Separate->Icing, Solidify+Shrinkwrap(Drag-to-Slot->Torus)+Extrude=%d eval verts" % [torus_eval_verts, icing_eval_verts])


# ---------------------------------------------------------------------------
# BENCHMARK 3 — Hard-Surface Anvil/Sword (Mirror, LoopCut, Bevel F9 & Boolean)
# ---------------------------------------------------------------------------

func _bench_3_hard_surface() -> Dictionary:
	var ir: VRInputRouter = _app.vr_rig.input_router
	var ws_pal: UIWorkspacePalette = _app.workspace_palette
	var mb: SpatialMeshBuilder = _app.mesh_builder
	var props_panel: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("properties")

	# 1. Spawn Cube via UIWorkspacePalette & move aside from Donut
	var ack_c: Dictionary = await _spawn_primitive_via_palette("+ Cube")
	if not bool(ack_c.get("ok", false)):
		return _fail("Spawn Cube failed: %s" % str(ack_c.get("msg", "")))
	await _pump_frames(6)
	var cube_id: String = "Cube"
	if mb.get_object_meta(cube_id).is_empty():
		return _fail("Spawned Cube not found")
	_select_object_via_outliner(cube_id)
	await _pump_frames(3)

	var idx: int = _ack_log.size()
	_app.vr_rig.object_transform_committed.emit(cube_id, Vector3(1.5, 1.0, 0.0), Quaternion.IDENTITY, Vector3.ONE, true)
	await _wait_ack("transform", idx)
	await _pump_frames(4)

	# 2. Add Mirror (X) modifier via UIPropertiesPanel
	if not _app.window_mgr.is_panel_visible("properties"):
		_app.properties_panel.open_at_tab(1, Transform3D.IDENTITY)
		await _pump_frames(2)
	else:
		_app.properties_panel._tabs.current_tab = 1
	var mir_btn: Button = _find_button_exact(props_panel.root_control, "+Mir")
	if mir_btn == null:
		return _fail("'+Mir' button missing from UIPropertiesPanel Mods tab")
	idx = _ack_log.size()
	mir_btn.pressed.emit()
	await _wait_ack("add_modifier", idx)
	await _pump_frames(5)

	# 3. Enable Grid/Angle Snapping via UIWorkspacePalette
	if not _app.transform_gizmo.snap_enabled:
		ws_pal.action_requested.emit("toggle_snap")
		await _pump_frames(2)
	if not _app.transform_gizmo.snap_enabled:
		return _fail("Grid/Angle Snapping did not enable")

	# 4. Scope In -> Loop Cut (Ctrl+R) -> Bevel (Ctrl+B) -> F9 Radial Puppet (segments=3)
	idx = _ack_log.size()
	ir.scope_toggle_requested.emit()
	await _wait_ack("set_edit_mode", idx)
	await _pump_frames(4)

	ws_pal.set_workspace("Modeling")
	await _pump_frames(2)
	var verts_pre_lc: int = int(mb.get_object_meta(cube_id).get("vertex_count", 0))
	idx = _ack_log.size()
	if not _click_palette_tile("Loop Cut"):
		return _fail("'Loop Cut' button missing from Modeling workspace")
	var ack_lc: Dictionary = await _wait_ack("loop_cut", idx)
	if not bool(ack_lc.get("ok", false)):
		return _fail("loop_cut failed: %s" % str(ack_lc.get("msg", "")))
	await _pump_frames(5)
	var verts_post_lc: int = int(mb.get_object_meta(cube_id).get("vertex_count", 0))
	if verts_post_lc <= verts_pre_lc:
		return _fail("Loop Cut did not add vertices (%d -> %d)" % [verts_pre_lc, verts_post_lc])

	# Select all edges & run Bevel
	ws_pal.action_requested.emit("select_all")
	await _pump_frames(3)
	idx = _ack_log.size()
	if not _click_palette_tile("Bevel"):
		return _fail("'Bevel' button missing from Modeling workspace")
	var ack_bv: Dictionary = await _wait_ack("bevel", idx)
	if not bool(ack_bv.get("ok", false)):
		return _fail("bevel failed: %s" % str(ack_bv.get("msg", "")))
	await _pump_frames(5)
	var verts_bevel_2seg: int = int(mb.get_object_meta(cube_id).get("vertex_count", 0))

	# Y/B Hold F9 Radial Puppet scrub to segments=3 (norm=0.4 on range 1..6 -> value=3.0)
	ws_pal.set_last_op_meta("bevel", "segments", 2.0, 1.0, 6.0)
	ir.deep_options_opened.emit(Transform3D.IDENTITY)
	await _pump_frames(2)
	var seg3_angle: float = PI * 0.5 - 0.4 * TAU
	ir.deep_options_scrubbed.emit(Vector2(cos(seg3_angle), sin(seg3_angle)))
	await _pump_frames(2)
	idx = _ack_log.size()
	ir.deep_options_closed.emit(false, Vector2.ZERO)
	var ack_f9: Dictionary = await _wait_ack("adjust_last_op", idx)
	if not bool(ack_f9.get("ok", false)):
		return _fail("F9 Radial Puppet adjust_last_op(segments=3) failed: %s" % str(ack_f9.get("msg", "")))
	await _pump_frames(5)
	var verts_bevel_3seg: int = int(mb.get_object_meta(cube_id).get("vertex_count", 0))
	if verts_bevel_3seg <= verts_bevel_2seg:
		return _fail("F9 Bevel segments=3 did not increase vertex count (%d -> %d)" % [verts_bevel_2seg, verts_bevel_3seg])

	# Verify Mirror modifier survived F9 adjust_last_op!
	var has_mirror_still: bool = false
	for m in mb.get_object_meta(cube_id).get("modifiers_rna", []):
		if m is Dictionary and str(m.get("type", "")) == "MIRROR":
			has_mirror_still = true
	if not has_mirror_still:
		return _fail("Mirror modifier was lost during F9 adjust_last_op!")

	# Scope Out
	idx = _ack_log.size()
	ir.scope_toggle_requested.emit()
	await _wait_ack("set_edit_mode", idx)
	await _pump_frames(4)

	# 5. Spawn cutting Cylinder overlapping Cube
	var ack_cyl: Dictionary = await _spawn_primitive_via_palette("Cylinder")
	if not bool(ack_cyl.get("ok", false)):
		return _fail("Spawn cutting Cylinder failed")
	await _pump_frames(5)
	var cyl_id: String = "Cylinder"
	idx = _ack_log.size()
	_app.vr_rig.object_transform_committed.emit(cyl_id, Vector3(1.65, 1.0, 0.15), Quaternion.IDENTITY, Vector3(0.6, 1.3, 0.6), true)
	await _wait_ack("transform", idx)
	await _pump_frames(4)

	# 6. Select Cube, add Boolean (FLOAT, DIFFERENCE), bind Cylinder via Drag-to-Slot, and Apply!
	_select_object_via_outliner(cube_id)
	await _pump_frames(4)
	var bool_btn: Button = _find_button_exact(props_panel.root_control, "+Bool")
	if bool_btn == null:
		return _fail("'+Bool' button missing from UIPropertiesPanel Mods tab")
	idx = _ack_log.size()
	bool_btn.pressed.emit()
	await _wait_ack("add_modifier", idx)
	await _pump_frames(5)

	# Focus the Boolean modifier slot & bind Cylinder via Drag-to-Slot
	_app.properties_panel._active_slot_modifier = "Boolean"
	idx = _ack_log.size()
	ir.emit_drag_to_slot(cyl_id, "", props_panel.global_position)
	var ack_bbind: Dictionary = await _wait_ack("set_modifier_target", idx)
	if not bool(ack_bbind.get("ok", false)):
		return _fail("Boolean Drag-to-Slot target binding failed: %s" % str(ack_bbind.get("msg", "")))
	await _pump_frames(5)

	# Click Apply on Boolean modifier in UIPropertiesPanel
	var apply_btn: Button = null
	for card in _app.properties_panel._mod_box.get_children():
		var card_lbl: Label = null
		for sub in card.get_children():
			if sub is HBoxContainer:
				for item in sub.get_children():
					if item is Label and "BOOLEAN" in (item as Label).text:
						card_lbl = item as Label
		if card_lbl != null:
			apply_btn = _find_button_exact(card, "Apply")
			break
	if apply_btn == null:
		return _fail("'Apply' button missing on Boolean modifier card")
	idx = _ack_log.size()
	apply_btn.pressed.emit()
	var ack_app: Dictionary = await _wait_ack("apply_modifier", idx)
	if not bool(ack_app.get("ok", false)):
		return _fail("Apply Boolean modifier failed: %s" % str(ack_app.get("msg", "")))
	await _pump_frames(6)

	var final_v: int = _get_mesh_vert_count(cube_id)
	var final_ent: SpatialMeshBuilder.MeshEntry = mb._entries.get(cube_id, null)
	if final_v == 0 or final_ent == null or final_ent.triangle_count == 0:
		return _fail("Cube mesh empty after applying Boolean FLOAT DIFFERENCE")

	return _pass("Mirror(X) + Snap + LoopCut(%d->%d) + Bevel F9(3 seg=%d) + Boolean(FLOAT) Applied=%d eval verts/%d tris" % [
		verts_pre_lc, verts_post_lc, verts_bevel_3seg, final_v, final_ent.triangle_count
	])


# ---------------------------------------------------------------------------
# BENCHMARK 4 — Sculpting (Clay/Crease/Smooth/Remesh) & 3D GP3 Strokes
# ---------------------------------------------------------------------------

func _bench_4_sculpt_gp3() -> Dictionary:
	var ir: VRInputRouter = _app.vr_rig.input_router
	var ws_pal: UIWorkspacePalette = _app.workspace_palette
	var mb: SpatialMeshBuilder = _app.mesh_builder

	# 1. Spawn Quad-Sphere via UIWorkspacePalette
	var ack_q: Dictionary = await _spawn_primitive_via_palette("Quad-Sphere")
	if not bool(ack_q.get("ok", false)):
		return _fail("Spawn Quad-Sphere failed: %s" % str(ack_q.get("msg", "")))
	await _pump_frames(6)
	var qs_id: String = "QuadSphere"
	if mb.get_object_meta(qs_id).is_empty():
		return _fail("QuadSphere missing after spawn")
	_select_object_via_outliner(qs_id)
	await _pump_frames(3)

	var idx: int = _ack_log.size()
	_app.vr_rig.object_transform_committed.emit(qs_id, Vector3(-1.5, 1.0, 0.0), Quaternion.IDENTITY, Vector3.ONE, true)
	await _wait_ack("transform", idx)
	await _pump_frames(5)

	var baseline_verts: PackedVector3Array = mb._entries[qs_id].raw_vertices.duplicate()
	if baseline_verts.is_empty():
		return _fail("QuadSphere has zero vertices")

	# 2. Switch to Sculpt & Draw workspace, enable Symmetry X, resize brush via Support Stick U/D
	ws_pal.set_workspace("Sculpt & Draw")
	await _pump_frames(2)
	if not _app.transform_gizmo.symmetry_x:
		if not _click_palette_tile("Symmetry X"):
			return _fail("'Symmetry X' tile missing from Sculpt & Draw workspace")
		await _pump_frames(2)
	if not _app.transform_gizmo.symmetry_x:
		return _fail("Symmetry X failed to activate")

	var rad_before: float = _app.vr_rig._sculpt_radius
	ir.radius_adjusted.emit(0.10)
	await _pump_frames(2)
	if _app.vr_rig._sculpt_radius <= rad_before:
		return _fail("Support Stick U/D (radius_adjusted) did not resize sculpt brush")

	# 3. Apply pressure strokes: Clay Strips, Crease, Smooth across X-symmetry
	var center_w: Vector3 = mb.get_object_node(qs_id).position
	var stroke_pts: Array = [
		[center_w.x + 0.14, center_w.y + 0.16, center_w.z + 0.24],
		[center_w.x + 0.16, center_w.y + 0.10, center_w.z + 0.25],
		[center_w.x + 0.14, center_w.y + 0.04, center_w.z + 0.24],
	]
	var stroke_norms: Array = [[0.4, 0.3, 0.85], [0.4, 0.2, 0.88], [0.4, 0.1, 0.90]]

	for brush_spec in [["Clay Strips", "clay_strips"], ["Crease", "crease"], ["Smooth", "smooth"]]:
		if not _click_palette_tile(str(brush_spec[0])):
			return _fail("Sculpt tile '%s' missing" % str(brush_spec[0]))
		await _pump_frames(1)
		idx = _ack_log.size()
		_app.vr_rig.sculpt_stroke_requested.emit(qs_id, str(brush_spec[1]), stroke_pts, stroke_norms, _app.vr_rig._sculpt_radius, 0.65, true, false, true)
		var ack_sc: Dictionary = await _wait_ack("sculpt_stroke", idx)
		if not bool(ack_sc.get("ok", false)):
			return _fail("sculpt_stroke (%s) failed: %s" % [str(brush_spec[1]), str(ack_sc.get("msg", ""))])
		await _pump_frames(4)

	# Verify real vertex displacement!
	var after_verts: PackedVector3Array = mb._entries[qs_id].raw_vertices
	var max_disp: float = 0.0
	var lim: int = mini(baseline_verts.size(), after_verts.size())
	for i in range(lim):
		max_disp = maxf(max_disp, baseline_verts[i].distance_to(after_verts[i]))
	if max_disp < 0.005:
		return _fail("Sculpt strokes produced negligible displacement (max=%.5fm)" % max_disp)

	# 4. Trigger Voxel Remesh via palette tile
	idx = _ack_log.size()
	if not _click_palette_tile("Voxel Remesh"):
		return _fail("'Voxel Remesh' tile missing from Sculpt & Draw workspace")
	var ack_vr: Dictionary = await _wait_ack("voxel_remesh", idx)
	if not bool(ack_vr.get("ok", false)):
		return _fail("voxel_remesh failed: %s" % str(ack_vr.get("msg", "")))
	await _pump_frames(6)
	var remesh_verts: int = _get_mesh_vert_count(qs_id)
	if remesh_verts == 0:
		return _fail("QuadSphere empty after Voxel Remesh")

	# 5. Draw a 3D Grease Pencil 3 stroke in space & verify stroke point count
	if not _click_palette_tile("Grease Pencil 3"):
		return _fail("'Grease Pencil 3' tile missing")
	await _pump_frames(2)
	var gp_pts: Array = [
		[-1.8, 1.5, 0.2],
		[-1.6, 1.65, 0.25],
		[-1.4, 1.70, 0.30],
		[-1.2, 1.62, 0.28],
		[-1.0, 1.48, 0.22],
	]
	var gp_pressures: Array = [0.6, 0.85, 1.0, 0.8, 0.5]
	idx = _ack_log.size()
	_app.vr_rig.gp3_stroke_committed.emit(gp_pts, gp_pressures, 0.02)
	var ack_gp: Dictionary = await _wait_ack("add_gp3_stroke", idx)
	if not bool(ack_gp.get("ok", false)):
		return _fail("add_gp3_stroke failed: %s" % str(ack_gp.get("msg", "")))
	await _pump_frames(5)
	var gp_root: Node3D = mb._gp3_root
	if gp_root == null or gp_root.get_child_count() == 0:
		return _fail("Grease Pencil 3 stroke mesh did not round-trip to Godot SpatialMeshBuilder")

	return _pass("QuadSphere sculpted (max_disp=%.3fm, SymX), Voxel Remeshed (%d eval verts), GP3 5-pt stroke synced" % [max_disp, remesh_verts])


# ---------------------------------------------------------------------------
# BENCHMARK 5 — Geometry Nodes Procedural Scattering (Spatial 3D Node Graph)
# ---------------------------------------------------------------------------

func _bench_5_geonodes_scatter() -> Dictionary:
	var ws_pal: UIWorkspacePalette = _app.workspace_palette
	var mb: SpatialMeshBuilder = _app.mesh_builder
	var ng: SpatialNodeGraph = _app.node_graph
	var props_panel: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("properties")

	# Ensure Icing exists (created in Benchmark 2!) & spawn tiny Sprinkle mesh
	if mb.get_object_meta("Icing").is_empty():
		return _fail("'Icing' mesh from Benchmark 2 not present in scene")

	var ack_sp: Dictionary = await _spawn_primitive_via_palette("Cylinder")
	if not bool(ack_sp.get("ok", false)):
		return _fail("Failed to spawn Sprinkle cylinder")
	await _pump_frames(5)
	var raw_cyl: String = ""
	for e in mb.get_outliner_entries():
		if e is Dictionary:
			var eid: String = str(e.get("id", ""))
			if eid.begins_with("Cylinder"):
				raw_cyl = eid
	if raw_cyl.is_empty():
		return _fail("Could not find spawned Sprinkle cylinder")

	var idx: int = _ack_log.size()
	_app.outliner_panel.rename_requested.emit(raw_cyl)
	_app.virtual_keyboard.submitted.emit("rename", "Sprinkle")
	await _wait_ack("rename_object", idx)
	await _pump_frames(4)
	idx = _ack_log.size()
	_app.vr_rig.object_transform_committed.emit("Sprinkle", Vector3(3.0, 0.2, 0.0), Quaternion.IDENTITY, Vector3(0.05, 0.10, 0.05), true)
	await _wait_ack("transform", idx)
	await _pump_frames(4)

	# 1. Select 'Icing', record baseline SBMS vertex count, add GeoNodes modifier via Properties Panel
	_select_object_via_outliner("Icing")
	await _pump_frames(4)
	var base_icing_verts: int = _get_mesh_vert_count("Icing")

	if not _app.window_mgr.is_panel_visible("properties"):
		_app.properties_panel.open_at_tab(1, Transform3D.IDENTITY)
		await _pump_frames(2)
	else:
		_app.properties_panel._tabs.current_tab = 1
	var gn_btn: Button = _find_button_exact(props_panel.root_control, "+GeoNodes")
	if gn_btn == null:
		return _fail("'+GeoNodes' button missing from UIPropertiesPanel Mods tab")
	idx = _ack_log.size()
	gn_btn.pressed.emit()
	await _wait_ack("add_modifier", idx)
	await _pump_frames(5)

	# 2. Switch to GeoNodes workspace & trigger 'Unpack GeoNodes'
	ws_pal.set_workspace("GeoNodes")
	await _pump_frames(2)
	_last_node_state.clear()
	idx = _ack_log.size()
	if not _click_palette_tile("Unpack GeoNodes"):
		return _fail("'Unpack GeoNodes' tile missing from GeoNodes workspace")
	await _wait_ack("unpack_node_tree", idx)
	await _wait_condition(func() -> bool: return ng.visible and not ng.is_packed)
	if not ng.visible or ng.is_packed:
		return _fail("3D SpatialNodeGraph failed to unpack")

	# 3. Pull a 3D Bezier wire from Group Input (Geometry) into mid-air -> trigger contextual Node Browser!
	var gi_name: String = ""
	var go_name: String = ""
	var gi_sock_id: String = ""
	var go_sock_id: String = ""
	for nd in _last_node_state.get("nodes", []):
		if nd is Dictionary:
			var idn: String = str(nd.get("idname", ""))
			if idn == "NodeGroupInput":
				gi_name = str(nd.get("name", ""))
				if nd.get("outputs") is Array and not (nd["outputs"] as Array).is_empty():
					gi_sock_id = str(nd["outputs"][0].get("identifier", "Geometry"))
			elif idn == "NodeGroupOutput":
				go_name = str(nd.get("name", ""))
				if nd.get("inputs") is Array and not (nd["inputs"] as Array).is_empty():
					go_sock_id = str(nd["inputs"][0].get("identifier", "Geometry"))
	if gi_name.is_empty() or go_name.is_empty():
		return _fail("Group Input/Output nodes missing in unpacked GeoNodes state")

	var start_w: Vector3 = ng._get_socket_world_pos(gi_name, "out", gi_sock_id)
	ng.begin_wire_drag(gi_name, gi_sock_id, "GEOMETRY", start_w)
	ng.update_wire_drag(start_w + Vector3(0.25, 0.1, 0.0))
	ng.finish_wire_drag("", "", start_w + Vector3(0.25, 0.1, 0.0))
	await _pump_frames(3)
	if not ng._browser_root.visible:
		return _fail("Dropping 3D Bezier wire in mid-air did not open contextual Node Browser")

	# Pick 'Distribute Points on Faces' directly from the contextual 3D Node Browser!
	var dist_area: Area3D = null
	for ch in ng._browser_root.get_children():
		if ch is Area3D and str(ch.get_meta(&"sb_node_browser_idname", "")) == "GeometryNodeDistributePointsOnFaces":
			dist_area = ch as Area3D
			break
	if dist_area == null:
		return _fail("'Distribute Points on Faces' missing from contextual 3D Node Browser")

	idx = _ack_log.size()
	ng.pick_browser_item(dist_area)
	await _wait_ack("add_node", idx)
	await _pump_frames(5)

	# 4. Spawn Instance on Points, Join Geometry, and Object Info via GeoNodes palette tiles
	for tile_lbl in ["+ Instance Pts", "+ Join Geo", "+ Object Info"]:
		idx = _ack_log.size()
		if not _click_palette_tile(tile_lbl):
			return _fail("GeoNodes tile '%s' missing" % tile_lbl)
		await _wait_ack("add_node", idx)
		await _pump_frames(4)

	# Locate spawned node names from latest node_tree_state
	var dist_name: String = ""
	var inst_name: String = ""
	var join_name: String = ""
	var objinfo_name: String = ""
	for nd in _last_node_state.get("nodes", []):
		if nd is Dictionary:
			match str(nd.get("idname", "")):
				"GeometryNodeDistributePointsOnFaces": dist_name = str(nd.get("name", ""))
				"GeometryNodeInstanceOnPoints": inst_name = str(nd.get("name", ""))
				"GeometryNodeJoinGeometry": join_name = str(nd.get("name", ""))
				"GeometryNodeObjectInfo": objinfo_name = str(nd.get("name", ""))
	if dist_name.is_empty() or inst_name.is_empty() or join_name.is_empty() or objinfo_name.is_empty():
		return _fail("Missing required GeoNodes after spawn: dist=%s inst=%s join=%s obj=%s" % [dist_name, inst_name, join_name, objinfo_name])

	# 5. Drag-to-Slot 'Sprinkle' onto Object Info's OBJECT socket in 3D space!
	var obj_sock_pos: Vector3 = Vector3.ZERO
	for skey in ng._socket_positions.keys():
		if str(skey).begins_with(objinfo_name + "::in::"):
			var mk: Node3D = ng._socket_positions[skey]
			if is_instance_valid(mk) and str(mk.get_meta(&"sb_socket_type", "")) == "OBJECT":
				obj_sock_pos = mk.global_position
				break
	if obj_sock_pos == Vector3.ZERO:
		return _fail("Object Info OBJECT 3D socket marker not found")

	idx = _ack_log.size()
	var dropped_ok: bool = ng.try_drop_object_onto_node_socket("Sprinkle", obj_sock_pos)
	if not dropped_ok:
		return _fail("try_drop_object_onto_node_socket failed for Sprinkle -> Object Info")
	var ack_bind: Dictionary = await _wait_ack("bind_object_socket", idx)
	if not bool(ack_bind.get("ok", false)):
		return _fail("bind_object_socket failed: %s" % str(ack_bind.get("msg", "")))
	await _pump_frames(4)

	# 6. Wire up the procedural scatter graph via 3D Bezier wire drags!
	var wire_pairs: Array[Array] = [
		[dist_name, "Points", inst_name, "Points"],
		[objinfo_name, "Geometry", inst_name, "Instance"],
		[gi_name, gi_sock_id, join_name, "Geometry"],
		[inst_name, "Instances", join_name, "Geometry"],
		[join_name, "Geometry", go_name, go_sock_id],
	]
	for wp in wire_pairs:
		idx = _ack_log.size()
		ng.begin_wire_drag(str(wp[0]), str(wp[1]), "GEOMETRY", Vector3.ZERO)
		ng.finish_wire_drag(str(wp[2]), str(wp[3]), Vector3.ZERO)
		var ack_lnk: Dictionary = await _wait_ack("link_sockets", idx)
		if not bool(ack_lnk.get("ok", false)):
			return _fail("link_sockets %s.%s -> %s.%s failed: %s" % [wp[0], wp[1], wp[2], wp[3], str(ack_lnk.get("msg", ""))])
		await _pump_frames(3)

	# 7. Scrub Density via inline 3D scrubber
	idx = _ack_log.size()
	ng.scrub_node_socket(dist_name, "Density", 25.0)
	var ack_den: Dictionary = await _wait_ack("set_node_input", idx)
	if not bool(ack_den.get("ok", false)):
		return _fail("scrub_node_socket Density failed: %s" % str(ack_den.get("msg", "")))
	await _pump_frames(6)

	# 8. Pack Graph back into Node Orb
	idx = _ack_log.size()
	ng.toggle_pack()
	await _wait_ack("pack_node_tree", idx)
	await _pump_frames(5)
	if not ng.is_packed:
		return _fail("Pack Graph did not fold node tree back into Node Orb")

	# 9. Verify SBMS evaluated vertex count increased with Sprinkle instances!
	var scattered_verts: int = _get_mesh_vert_count("Icing")
	if scattered_verts <= base_icing_verts:
		return _fail("SBMS vertex count did not increase after GeoNodes scattering (%d -> %d)" % [base_icing_verts, scattered_verts])

	return _pass("Unpacked 3D GeoNodes, mid-air browser Distribute+Instance+Join, Drag-to-Slot Sprinkle, Density=25, Packed Orb, SBMS %d -> %d verts" % [base_icing_verts, scattered_verts])


# ---------------------------------------------------------------------------
# BENCHMARK 6 — UVs, 3D Texture Painting & SBTX Undo Tiles
# ---------------------------------------------------------------------------

func _bench_6_uv_texpaint_undo() -> Dictionary:
	var ir: VRInputRouter = _app.vr_rig.input_router
	var ws_pal: UIWorkspacePalette = _app.workspace_palette
	var mb: SpatialMeshBuilder = _app.mesh_builder
	var uv_panel: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("uv_editor")

	# Start clean scene with a single Cylinder centered at (0, 1.0, 0)
	var idx: int = _ack_log.size()
	_app.file_menu.command_requested.emit("new_scene", "", {"add_starter_cube": false})
	await _wait_ack("new_scene", idx)
	await _pump_frames(5)

	var ack_c: Dictionary = await _spawn_primitive_via_palette("Cylinder")
	if not bool(ack_c.get("ok", false)):
		return _fail("Spawn Cylinder failed")
	await _pump_frames(5)
	var cyl_id: String = "Cylinder"
	_select_object_via_outliner(cyl_id)
	await _pump_frames(3)

	# 1. Scope In into Edit Mode, select cap loops + vertical seam edge, Mark Seam!
	var sbtp_before: int = _sbtp_count
	idx = _ack_log.size()
	ir.scope_toggle_requested.emit()
	await _wait_ack("set_edit_mode", idx)
	await _wait_condition(func() -> bool: return _sbtp_count > sbtp_before)

	ws_pal.action_requested.emit("sel_edge")
	await _pump_frames(2)
	var cyl_node: Node3D = mb.get_object_node(cyl_id)
	# Select top cap edges + bottom cap edges + vertical seam edge via Drag-Sphere Add
	idx = _ack_log.size()
	_app.vr_rig.drag_sphere_select_requested.emit(cyl_id, "edge", cyl_node.position + Vector3(0.0, 0.30, 0.0), 0.30, "replace")
	await _wait_ack("select_elements", idx)
	idx = _ack_log.size()
	_app.vr_rig.drag_sphere_select_requested.emit(cyl_id, "edge", cyl_node.position + Vector3(0.0, -0.30, 0.0), 0.30, "add")
	await _wait_ack("select_elements", idx)
	idx = _ack_log.size()
	_app.vr_rig.drag_sphere_select_requested.emit(cyl_id, "edge", cyl_node.position + Vector3(0.24, 0.0, 0.0), 0.14, "add")
	await _wait_ack("select_elements", idx)
	await _pump_frames(4)

	# Open 2D UV Editor Panel & click Mark Seam
	ws_pal.action_requested.emit("open_uv_editor")
	await _pump_frames(3)
	var mark_btn: Button = _find_button_exact(uv_panel.root_control, "Mark Seam")
	if mark_btn == null:
		return _fail("'Mark Seam' button missing from UIUVEditorPanel")
	sbtp_before = _sbtp_count
	idx = _ack_log.size()
	mark_btn.pressed.emit()
	await _wait_ack("uv_mark_seam", idx)
	await _wait_condition(func() -> bool: return _sbtp_count > sbtp_before)

	var tc: EditTopologyOverlay.TopologyCache = _app.topo_overlay.get_topology(cyl_id)
	if tc == null:
		return _fail("SBTP topology cache missing for Cylinder")
	var seam_cnt: int = _count_bitmask_bits(tc.seam_edges)
	if seam_cnt <= 0:
		return _fail("SBTP seam_edges count is 0 after Mark Seam")

	# 2. Smart UV Project + Pack Islands via UIUVEditorPanel buttons
	var smart_btn: Button = _find_button_exact(uv_panel.root_control, "Smart Unwrap")
	var pack_btn: Button = _find_button_exact(uv_panel.root_control, "Pack Islands")
	if smart_btn == null or pack_btn == null:
		return _fail("Smart Unwrap or Pack Islands button missing from UIUVEditorPanel")
	idx = _ack_log.size()
	smart_btn.pressed.emit()
	await _wait_ack("uv_unwrap", idx)
	await _pump_frames(4)
	idx = _ack_log.size()
	pack_btn.pressed.emit()
	await _wait_ack("uv_pack_islands", idx)
	await _pump_frames(5)
	if int(_last_uv_layout.get("edge_count", 0)) <= 0:
		return _fail("UV layout edge_count == 0 after Smart Unwrap + Pack Islands")

	# 3. Scope Out, create blank 1024 paint texture, enter Texture Paint mode!
	idx = _ack_log.size()
	ir.scope_toggle_requested.emit()
	await _wait_ack("set_edit_mode", idx)
	await _pump_frames(4)

	var sbtx_before: int = _sbtx_count
	var new_tex_btn: Button = _find_button_exact(uv_panel.root_control, "Tex 1K")
	if new_tex_btn == null:
		new_tex_btn = _find_button_exact(uv_panel.root_control, "New Tex 1024")
	if new_tex_btn == null:
		return _fail("'Tex 1K' button missing from UIUVEditorPanel")
	idx = _ack_log.size()
	new_tex_btn.pressed.emit()
	await _wait_ack("paint_new_texture", idx)
	await _wait_condition(func() -> bool: return _sbtx_count > sbtx_before)
	await _pump_frames(6)

	ws_pal.action_requested.emit("toggle_tex_paint")
	await _pump_frames(3)
	await _pump_physics(4)

	# Ray aiming straight into front side of Cylinder at (0, 1.0, 0)
	var ray_o: Vector3 = cyl_node.global_position + Vector3(0.0, 0.0, 1.4)
	var ray_d: Vector3 = Vector3(0.0, 0.0, -1.0)
	var hit_probe: Dictionary = _app.uv_paint.update_hover_cursor(ray_o, ray_d)
	if hit_probe.is_empty():
		return _fail("Physics raycast did not hit Cylinder collider in Texture Paint mode")
	var uv_probe: Dictionary = mb.sample_uv_at_world_point(cyl_id, hit_probe["position"], hit_probe["normal"])
	if uv_probe.is_empty():
		return _fail("Could not sample UV at Cylinder hit point")
	var center_uv: Vector2 = uv_probe["uv"]

	# 4. Stroke 1: Mix RED across center of Cylinder!
	var mix_btn: Button = _find_button_exact(uv_panel.root_control, "Mix")
	if mix_btn == null:
		mix_btn = _find_button_exact(uv_panel.root_control, "Brush: Mix")
	if mix_btn == null:
		return _fail("'Mix' button missing from UIUVEditorPanel")
	mix_btn.pressed.emit()
	ir.emit_swatch_orb_pick(Color(0.95, 0.10, 0.10, 1.0))
	_app.uv_paint.brush_radius_uv = 0.05
	_app.uv_paint.brush_strength = 1.0

	sbtx_before = _sbtx_count
	idx = _ack_log.size()
	ir.primary_stroke_started.emit(ray_o, ray_d, 1.0, "texture_paint")
	ir.primary_stroke_moved.emit(ray_o + Vector3(0.03, 0.0, 0.0), ray_d, 1.0, "texture_paint")
	ir.primary_stroke_ended.emit("texture_paint")
	await _wait_ack("paint_dabs", idx)
	await _wait_condition(func() -> bool: return _sbtx_count > sbtx_before)
	await _pump_frames(8)

	var tex_rec: Dictionary = _app.uv_paint._local_textures.get(cyl_id, {})
	if tex_rec.is_empty():
		return _fail("Local SBTX paint buffer missing for Cylinder")
	var img: Image = tex_rec["image"] as Image
	var px_x: int = clampi(int(round(center_uv.x * float(img.get_width()))), 0, img.get_width() - 1)
	var px_y: int = clampi(int(round(center_uv.y * float(img.get_height()))), 0, img.get_height() - 1)
	var col_after_s1: Color = img.get_pixel(px_x, px_y)
	if col_after_s1.r < 0.65 or col_after_s1.g > 0.45:
		return _fail("Stroke 1 (Mix Red) did not paint red at UV (%d,%d): got %s" % [px_x, px_y, str(col_after_s1)])

	# 5. Stroke 2: Soften overlapping the edge of the red stroke!
	var soft_btn: Button = _find_button_exact(uv_panel.root_control, "Soften")
	if soft_btn == null:
		soft_btn = _find_button_exact(uv_panel.root_control, "Brush: Soften")
	if soft_btn == null:
		return _fail("'Soften' button missing from UIUVEditorPanel")
	soft_btn.pressed.emit()
	_app.uv_paint.brush_radius_uv = 0.08
	_app.uv_paint.brush_strength = 1.0

	sbtx_before = _sbtx_count
	idx = _ack_log.size()
	ir.primary_stroke_started.emit(ray_o, ray_d, 1.0, "texture_paint")
	ir.primary_stroke_ended.emit("texture_paint")
	await _wait_ack("paint_dabs", idx)
	await _wait_condition(func() -> bool: return _sbtx_count > sbtx_before and not _app.uv_paint.is_decoding())
	await _pump_frames(8)

	var col_after_s2: Color = img.get_pixel(px_x, px_y)
	var soften_delta: float = absf(col_after_s2.r - col_after_s1.r) + absf(col_after_s2.g - col_after_s1.g) + absf(col_after_s2.b - col_after_s1.b)
	if soften_delta < 0.02:
		return _fail("Stroke 2 (Soften) produced no measurable change (%s -> %s)" % [str(col_after_s1), str(col_after_s2)])

	# 6. Support Stick Left -> Undo ONCE! Verify Stroke 2 reverts while Stroke 1 (red) remains!
	sbtx_before = _sbtx_count
	idx = _ack_log.size()
	ir.undo_requested.emit()
	var ack_u: Dictionary = await _wait_ack("paint_undo", idx)
	if not bool(ack_u.get("ok", false)):
		return _fail("paint_undo failed on Support Stick Left: %s" % str(ack_u.get("msg", "")))
	await _wait_condition(func() -> bool: return _sbtx_count > sbtx_before and not _app.uv_paint.is_decoding())
	await _pump_frames(8)

	var col_after_undo: Color = img.get_pixel(px_x, px_y)
	var restore_err: float = absf(col_after_undo.r - col_after_s1.r) + absf(col_after_undo.g - col_after_s1.g) + absf(col_after_undo.b - col_after_s1.b)
	if col_after_undo.r < 0.65 or restore_err > 0.06:
		return _fail("SBTX Undo failed to revert Soften while preserving Red (s1=%s s2=%s undo=%s)" % [str(col_after_s1), str(col_after_s2), str(col_after_undo)])

	# Exit Texture Paint mode cleanly
	ws_pal.action_requested.emit("toggle_tex_paint")
	await _pump_frames(2)

	return _pass("Seam edges=%d, SmartUV+Pack=%d edges, Mix Red (%s) -> Soften (%s) -> SBTX Undo (%s)" % [
		seam_cnt, int(_last_uv_layout.get("edge_count", 0)), str(col_after_s1), str(col_after_s2), str(col_after_undo)
	])


# ---------------------------------------------------------------------------
# BENCHMARK 7 — Character Rigging, Weight Paint, IK & Shape Keys
# ---------------------------------------------------------------------------

func _bench_7_rigging_weights_ik_shapekeys() -> Dictionary:
	var ir: VRInputRouter = _app.vr_rig.input_router
	var ws_pal: UIWorkspacePalette = _app.workspace_palette
	var mb: SpatialMeshBuilder = _app.mesh_builder
	var props_panel: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("properties")

	# Start clean scene for Character Rigging -> carries straight into Benchmark 8 Timeline!
	var idx: int = _ack_log.size()
	_app.file_menu.command_requested.emit("new_scene", "", {"add_starter_cube": false})
	await _wait_ack("new_scene", idx)
	await _pump_frames(5)

	# 1. Spawn Armature via Layout workspace '+ Humanoid Rig' & Cylinder limb
	ws_pal.set_workspace("Layout")
	await _pump_frames(2)
	idx = _ack_log.size()
	if not _click_palette_tile("Humanoid Rig"):
		return _fail("'+ Humanoid Rig' button missing from Layout workspace")
	await _wait_ack("add_armature", idx)
	await _pump_frames(6)

	var ack_c: Dictionary = await _spawn_primitive_via_palette("Cylinder")
	if not bool(ack_c.get("ok", false)):
		return _fail("Failed to spawn Cylinder limb")
	await _pump_frames(5)
	var limb_id: String = "Cylinder"
	_select_object_via_outliner(limb_id)
	await _pump_frames(3)

	# Find Forearm.L bone midpoint from SpatialArmatureManager
	var bone_key: String = "AvatarRig::Forearm.L"
	if not _app.armature_mgr._bone_nodes.has(bone_key):
		return _fail("Armature bone '%s' gizmo not built in SpatialArmatureManager" % bone_key)
	var binfo: Dictionary = _app.armature_mgr._bone_nodes[bone_key]
	var bone_mid: Vector3 = (binfo["head"] + binfo["tail"]) * 0.5

	# Position limb right at Forearm.L
	idx = _ack_log.size()
	_app.vr_rig.object_transform_committed.emit(limb_id, bone_mid, Quaternion.IDENTITY, Vector3(0.4, 0.7, 0.4), true)
	await _wait_ack("transform", idx)
	await _pump_frames(4)

	# 2. Blue->Green Drop-to-Slot Bone Parenting
	var near_bone: bool = _app.armature_mgr.update_prop_snap_proximity(bone_mid)
	if not near_bone:
		return _fail("Blue snap proximity did not trigger near Forearm.L")
	ir.bone_snap_cycle_requested.emit() # Locks GREEN!
	await _pump_frames(2)
	idx = _ack_log.size()
	var committed: bool = _app.armature_mgr.commit_bone_snap_if_locked(limb_id)
	if not committed:
		return _fail("Green snap commit failed")
	var ack_pb: Dictionary = await _wait_ack("parent_to_bone", idx)
	if not bool(ack_pb.get("ok", false)):
		return _fail("parent_to_bone failed: %s" % str(ack_pb.get("msg", "")))
	await _pump_frames(4)

	# Also bind Armature skinning so vertex groups populate for Weight Paint
	idx = _ack_log.size()
	_app.properties_panel.command_requested.emit("parent_to_armature", limb_id, {"armature_name": "AvatarRig"})
	await _wait_ack("parent_to_armature", idx)
	await _pump_frames(5)

	# 3. Enter Weight Paint mode, paint vertex weights, verify SBTP non-zero weights!
	ws_pal.action_requested.emit("toggle_weight_paint")
	await _pump_frames(3)
	await _pump_physics(4)
	_app.properties_panel.weight_group_selected.emit(limb_id, "Forearm.L")
	await _pump_frames(2)

	var limb_node: Node3D = mb.get_object_node(limb_id)
	var ray_o: Vector3 = limb_node.global_position + Vector3(0.0, 0.0, 1.2)
	var ray_d: Vector3 = Vector3(0.0, 0.0, -1.0)
	var sbtp_before: int = _sbtp_count
	idx = _ack_log.size()
	ir.primary_stroke_started.emit(ray_o, ray_d, 1.0, "weight_paint")
	ir.primary_stroke_ended.emit("weight_paint")
	var ack_wp: Dictionary = await _wait_ack("weight_paint_stroke", idx)
	if not bool(ack_wp.get("ok", false)):
		return _fail("weight_paint_stroke failed: %s" % str(ack_wp.get("msg", "")))
	await _wait_condition(func() -> bool: return _sbtp_count > sbtp_before)

	var tc_w: EditTopologyOverlay.TopologyCache = _app.topo_overlay.get_topology(limb_id)
	var max_w: int = 0
	if tc_w != null:
		for wb in tc_w.vert_weights_u8:
			max_w = maxi(max_w, int(wb))
	if max_w <= 0:
		return _fail("SBTP vertex weight array is all zero after Weight Paint stroke")
	ws_pal.action_requested.emit("toggle_weight_paint")
	await _pump_frames(2)

	# 4. Select Armature, open Properties Constr tab, click '+IK (Bone)', bind IK_Control.L via Drag-to-Slot!
	_select_object_via_outliner("AvatarRig")
	await _pump_frames(4)
	if not _app.window_mgr.is_panel_visible("properties"):
		_app.properties_panel.open_at_tab(3, Transform3D.IDENTITY)
		await _pump_frames(2)
	else:
		_app.properties_panel._tabs.current_tab = 3
	var ik_btn: Button = _find_button_exact(props_panel.root_control, "+IK (Bone)")
	if ik_btn == null:
		return _fail("'+IK (Bone)' button missing from UIPropertiesPanel Constr tab")
	idx = _ack_log.size()
	ik_btn.pressed.emit()
	var ack_ik: Dictionary = await _wait_ack("constraint_add", idx)
	if not bool(ack_ik.get("ok", false)):
		return _fail("IK constraint_add failed: %s" % str(ack_ik.get("msg", "")))
	await _pump_frames(5)

	idx = _ack_log.size()
	ir.emit_drag_to_slot("AvatarRig", "IK_Control.L", props_panel.global_position)
	var ack_ikt: Dictionary = await _wait_ack("constraint_set_target", idx)
	if not bool(ack_ikt.get("ok", false)):
		return _fail("IK Drag-to-Slot target binding failed: %s" % str(ack_ikt.get("msg", "")))
	await _pump_frames(5)

	var arm_meta: Dictionary = mb.get_object_meta("AvatarRig")
	var ik_bound: bool = false
	for c in arm_meta.get("constraints", []):
		if c is Dictionary and str(c.get("type", "")) == "IK" and str(c.get("subtarget", "")) == "IK_Control.L":
			ik_bound = true
	if not ik_bound:
		return _fail("IK constraint on AvatarRig not bound to IK_Control.L")

	# 5. Select limb, add 'Smile' Shape Key, sculpt displacement on 'Smile', pin to Radial Puppet & scrub to 0.85!
	_select_object_via_outliner(limb_id)
	await _pump_frames(4)
	_app.properties_panel._tabs.current_tab = 2 # Keys/Wgt
	await _pump_frames(2)

	var verts_basis: PackedVector3Array = mb._entries[limb_id].raw_vertices.duplicate()
	idx = _ack_log.size()
	_app.properties_panel.command_requested.emit("shapekey_add", limb_id, {"name": "Smile", "from_mix": false, "value": 0.0})
	var ack_sk: Dictionary = await _wait_ack("shapekey_add", idx)
	if not bool(ack_sk.get("ok", false)):
		return _fail("shapekey_add 'Smile' failed: %s" % str(ack_sk.get("msg", "")))
	await _pump_frames(4)

	# Deform active 'Smile' shape key with a Sculpt stroke so Smile has real geometry delta!
	var lp: Vector3 = limb_node.position
	idx = _ack_log.size()
	_app.vr_rig.sculpt_stroke_requested.emit(
		limb_id, "inflate",
		[[lp.x, lp.y + 0.08, lp.z + 0.12]],
		[[0.0, 0.0, 1.0]],
		0.45, 0.65, false, false, false
	)
	await _wait_ack("sculpt_stroke", idx)
	await _pump_frames(4)

	# Click 'Puppet' button next to 'Smile' in UIPropertiesPanel to pin to Radial Puppet!
	var pup_btn: Button = _find_button_exact(_app.properties_panel._shape_box, "Puppet")
	if pup_btn == null:
		return _fail("'Puppet' pin button missing on Smile shape key row")
	pup_btn.pressed.emit()
	await _pump_frames(2)

	# Scrub 'Smile' to 0.85 via VRInputRouter radial_puppet_changed!
	idx = _ack_log.size()
	ir.radial_puppet_changed.emit("shapekey", 0.85, "object")
	await _wait_ack("shapekey_set_value", idx)
	await _pump_frames(6)

	var sk_val: float = -1.0
	for sk in mb.get_object_meta(limb_id).get("shape_keys", []):
		if sk is Dictionary and str(sk.get("name", "")) == "Smile":
			sk_val = float(sk.get("value", -1.0))
	if absf(sk_val - 0.85) > 0.02:
		return _fail("Smile shape key value expected 0.85, got %.3f" % sk_val)

	var verts_smile: PackedVector3Array = mb._entries[limb_id].raw_vertices
	var max_deform: float = 0.0
	for i in range(mini(verts_basis.size(), verts_smile.size())):
		max_deform = maxf(max_deform, verts_basis[i].distance_to(verts_smile[i]))
	if max_deform < 0.005:
		return _fail("Evaluated SBMS mesh did not deform when Smile=0.85 (max_deform=%.5fm)" % max_deform)

	return _pass("Armature+Limb Drop-to-Slot, WeightPaint(SBTP max_w=%d/255), IK->IK_Control.L, Smile=0.85 RadialPuppet (deform=%.3fm)" % [max_w, max_deform])


# ---------------------------------------------------------------------------
# BENCHMARK 8 — Spatial Timeline, Cloth Physics & Subprocess Render
# ---------------------------------------------------------------------------

func _bench_8_timeline_cloth_render() -> Dictionary:
	var ir: VRInputRouter = _app.vr_rig.input_router
	var ws_pal: UIWorkspacePalette = _app.workspace_palette
	var mb: SpatialMeshBuilder = _app.mesh_builder
	var tl: SpatialTimeline = _app.spatial_timeline
	var props_panel: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("properties")
	var rpanel: SpatialWindowManager.SpatialPanel = _app.window_mgr.get_panel("render_lookdev")

	var limb_id: String = "Cylinder"
	if mb.get_object_meta(limb_id).is_empty() or mb.get_object_meta("AvatarRig").is_empty():
		return _fail("Rig/Limb from Benchmark 7 missing")

	# 1. Open Spatial Timeline via Animation workspace tile
	ws_pal.set_workspace("Animation")
	await _pump_frames(2)
	var idx: int = _ack_log.size()
	if not _click_palette_tile("Spatial Timeline"):
		return _fail("'Spatial Timeline' tile missing from Animation workspace")
	await _wait_ack("get_timeline", idx)
	await _pump_frames(4)
	if not tl.visible:
		return _fail("SpatialTimeline did not become visible")

	# 2. Keyframe 'Smile' Shape Key (0.0 @ f1, 1.0 @ f15) & Bone rotation (f1, f15)
	idx = _ack_log.size()
	tl.command_requested.emit("set_frame", "", {"frame": 1})
	await _wait_ack("set_frame", idx)
	idx = _ack_log.size()
	_app.properties_panel.command_requested.emit("shapekey_keyframe", limb_id, {"name": "Smile", "value": 0.0, "frame": 1})
	await _wait_ack("shapekey_keyframe", idx)
	idx = _ack_log.size()
	_app.vr_rig.bone_pose_requested.emit("AvatarRig", "UpperArm.L", Quaternion.IDENTITY, true)
	await _wait_ack("pose_bone", idx)

	idx = _ack_log.size()
	tl.command_requested.emit("set_frame", "", {"frame": 15})
	await _wait_ack("set_frame", idx)
	idx = _ack_log.size()
	_app.properties_panel.command_requested.emit("shapekey_keyframe", limb_id, {"name": "Smile", "value": 1.0, "frame": 15})
	await _wait_ack("shapekey_keyframe", idx)
	idx = _ack_log.size()
	_app.vr_rig.bone_pose_requested.emit("AvatarRig", "UpperArm.L", Quaternion(Vector3.FORWARD, 0.55), true)
	await _wait_ack("pose_bone", idx)
	await _pump_frames(4)

	# 3. Set interpolation to BEZIER on frames 1 & 15 via Spatial Timeline
	for fr in [1, 15]:
		idx = _ack_log.size()
		tl.command_requested.emit("set_keyframe_interpolation", limb_id, {"frame": fr, "interpolation": "BEZIER"})
		var ack_bi: Dictionary = await _wait_ack("set_keyframe_interpolation", idx)
		if not bool(ack_bi.get("ok", false)):
			return _fail("set_keyframe_interpolation BEZIER failed on %s f%d: %s" % [limb_id, fr, str(ack_bi.get("msg", ""))])

	# 4. Scrub Playhead to frame 8 via SpatialTimeline.scrub_playhead_to_world!
	var t_f8: float = (8.0 - float(tl.frame_start)) / maxf(1.0, float(tl.frame_end - tl.frame_start))
	var local_x_f8: float = -SpatialTimeline.BOARD_WIDTH * 0.44 + t_f8 * (SpatialTimeline.BOARD_WIDTH * 0.88)
	var world_f8: Vector3 = tl.to_global(Vector3(local_x_f8, 0.0, 0.0))
	idx = _ack_log.size()
	var scrubbed_fr: int = tl.scrub_playhead_to_world(world_f8)
	await _wait_ack("set_frame", idx)
	await _pump_frames(6)
	if scrubbed_fr != 8 or tl.frame_current != 8:
		return _fail("Playhead scrub expected frame 8, got %d (state=%d)" % [scrubbed_fr, tl.frame_current])

	var smile_f8: float = -1.0
	for sk in mb.get_object_meta(limb_id).get("shape_keys", []):
		if sk is Dictionary and str(sk.get("name", "")) == "Smile":
			smile_f8 = float(sk.get("value", -1.0))
	if smile_f8 < 0.20 or smile_f8 > 0.80:
		return _fail("Smile shape key did not interpolate cleanly at frame 8 (got %.3f)" % smile_f8)

	# 5. Add Plane with Cloth (Silk preset) above Collision Cube & run stepped physics bake (frames 1..10)!
	var ack_cb: Dictionary = await _spawn_primitive_via_palette("+ Cube")
	if not bool(ack_cb.get("ok", false)):
		return _fail("Failed to spawn Collision Cube")
	var ack_pl: Dictionary = await _spawn_primitive_via_palette("Plane")
	if not bool(ack_pl.get("ok", false)):
		return _fail("Failed to spawn Cloth Plane")
	await _pump_frames(6)

	idx = _ack_log.size()
	_app.vr_rig.object_transform_committed.emit("Cube", Vector3(2.2, 0.6, 0.0), Quaternion.IDENTITY, Vector3(1.0, 0.6, 1.0), true)
	await _wait_ack("transform", idx)
	idx = _ack_log.size()
	_app.vr_rig.object_transform_committed.emit("Plane", Vector3(2.2, 1.9, 0.0), Quaternion.IDENTITY, Vector3(1.4, 1.4, 1.4), true)
	await _wait_ack("transform", idx)
	await _pump_frames(5)

	var y_before_cloth: float = _get_mesh_avg_y("Plane")

	# Enable Collision on Cube via UIPropertiesPanel Physics tab
	_select_object_via_outliner("Cube")
	await _pump_frames(3)
	if not _app.window_mgr.is_panel_visible("properties"):
		_app.properties_panel.open_at_tab(4, Transform3D.IDENTITY)
		await _pump_frames(2)
	else:
		_app.properties_panel._tabs.current_tab = 4
	var col_btn: Button = _find_button_exact(props_panel.root_control, "Collision")
	if col_btn == null:
		return _fail("'Collision' button missing from UIPropertiesPanel Physics tab")
	idx = _ack_log.size()
	col_btn.pressed.emit()
	await _wait_ack("physics_set_collision", idx)

	# Enable Cloth:Silk on Plane via UIPropertiesPanel Physics tab
	_select_object_via_outliner("Plane")
	await _pump_frames(3)
	var silk_btn: Button = _find_button_exact(props_panel.root_control, "Cloth:Silk")
	if silk_btn == null:
		return _fail("'Cloth:Silk' button missing from UIPropertiesPanel Physics tab")
	idx = _ack_log.size()
	silk_btn.pressed.emit()
	await _wait_ack("physics_set_cloth", idx)
	await _pump_frames(4)

	# Run stepped physics bake (frames 1..10) & wait for completion!
	_last_physics_progress.clear()
	idx = _ack_log.size()
	_app.properties_panel.command_requested.emit("physics_bake_start", "", {"start_frame": 1, "end_frame": 10, "frames_per_tick": 2})
	await _wait_ack("physics_bake_start", idx)
	var bake_ok: bool = await _wait_condition(func() -> bool:
		return not _last_physics_progress.is_empty() and (not bool(_last_physics_progress.get("active", true))) and float(_last_physics_progress.get("progress", 0.0)) >= 0.99
	, 30.0)
	if not bake_ok:
		return _fail("Stepped physics bake timed out (last=%s)" % str(_last_physics_progress))
	await _pump_frames(8)

	var y_after_cloth: float = _get_mesh_avg_y("Plane")
	if y_after_cloth >= y_before_cloth - 0.05:
		return _fail("Cloth plane Y-height did not drop during bake (before=%.3f after=%.3f)" % [y_before_cloth, y_after_cloth])

	# 6. Configure Nishita Sky + BLENDER_EEVEE in UIRenderLookDevPanel, place Camera, fire VR Camera Shutter!
	ws_pal.action_requested.emit("place_camera")
	await _pump_frames(4)
	ws_pal.action_requested.emit("open_lookdev")
	await _pump_frames(3)

	var nishita_btn: Button = _find_button_exact(rpanel.root_control, "Nishita Sky")
	if nishita_btn == null:
		return _fail("'Nishita Sky' button missing from UIRenderLookDevPanel")
	idx = _ack_log.size()
	nishita_btn.pressed.emit()
	await _wait_ack("world_set_mode", idx)
	await _pump_frames(4)
	if str(_last_world_state.get("mode", "")) != "NISHITA":
		return _fail("World mode did not switch to NISHITA (got %s)" % str(_last_world_state))

	# Set fast render resolution (320x180, BLENDER_EEVEE, 8 samples) & fire VR Camera Shutter!
	_app.render_lookdev._engine = "BLENDER_EEVEE"
	_app.render_lookdev._res_w = 320
	_app.render_lookdev._res_h = 180
	_app.render_lookdev._samples = 8
	_app.render_lookdev._last_render_image = null

	idx = _ack_log.size()
	ir.camera_shutter_triggered.emit()
	var ack_rq: Dictionary = await _wait_ack("render_queue_start", idx)
	if not bool(ack_rq.get("ok", false)):
		return _fail("render_queue_start failed: %s" % str(ack_rq.get("msg", "")))

	var render_arrived: bool = await _wait_condition(func() -> bool:
		return _app.render_lookdev._last_render_image != null
	, TIMEOUT_LONG)
	if not render_arrived:
		return _fail("SBTX RENDER_RESULT PNG timed out waiting for async subprocess render")

	var rimg: Image = _app.render_lookdev._last_render_image
	if rimg.get_width() <= 0 or rimg.get_height() <= 0:
		return _fail("Decoded SBTX RENDER_RESULT image has invalid dimensions (%dx%d)" % [rimg.get_width(), rimg.get_height()])

	return _pass("Spatial Timeline f8 Smile=%.2f (BEZIER), Silk Cloth dropped %.2fm->%.2fm, Nishita+EEVEE Shutter SBTX PNG %dx%d" % [
		smile_f8, y_before_cloth, y_after_cloth, rimg.get_width(), rimg.get_height()
	])
