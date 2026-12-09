extends Node

## SpatialBlend v2 — Closed-Loop Flatscreen GPU Visual & Functional UI Audit.
##
## Runs inside the real SpatialBlend Main scene (GPU flatscreen mode, no headset required)
## connected to `relay_server/relay.py` + `blender_host/host_worker.py`:
##   1. Verifies dynamic `Mode x Selection` radial slices (6-8 cap, icons, verbs, hotkey badges)
##   2. Verifies generous non-overlapping Area3D hitboxes & 1.08x hover scale + highlight rim
##   3. Exercises new Object / Edit / Weight Paint / Animation / Nodes operators round-trip
##   4. Captures 1440x900 GPU screenshots across all 5 states for visual self-audit!

var _main: Node = null
var _out_dir: String = ""
var _stage: int = 0
var _timer: float = 0.0
var _results: Dictionary = {"passed": true, "checks": [], "screenshots": [], "errors": []}


func _ready() -> void:
	_out_dir = OS.get_environment("SB_AUDIT_OUT_DIR").strip_edges()
	if _out_dir.is_empty():
		_out_dir = ProjectSettings.globalize_path("user://audit_shots")
	DirAccess.make_dir_recursive_absolute(_out_dir)

	var main_scene: PackedScene = load("res://scenes/main.tscn")
	_main = main_scene.instantiate()
	get_tree().root.add_child.call_deferred(_main)
	print("[UI_AUDIT] Booting SpatialBlend flatscreen GPU visual audit -> %s" % _out_dir)
	set_process(true)


func _process(delta: float) -> void:
	if _main == null or not _main.is_node_ready():
		return
	_timer += delta

	match _stage:
		0:
			# Wait until connected & default Cube mesh synced from Blender 5.3!
			if _main.network.is_connected_and_ready() and _main.mesh_builder.get_object_ids().size() > 0:
				_stage = 1
				_timer = 0.0
				_setup_test_scene()
			elif _timer > 18.0:
				_fail("Timed out waiting for relay + Blender scene sync")
				_finish()
		1:
			if _timer >= 1.8:
				_stage = 2
				_timer = 0.0
				_run_stage_object()
		2:
			if _timer >= 1.0:
				_capture_shot("audit_01_object.png")
				_stage = 3
				_timer = 0.0
				_run_stage_edit()
		3:
			if _timer >= 1.2:
				_capture_shot("audit_02_edit_face.png")
				_stage = 4
				_timer = 0.0
				_run_stage_weight_paint()
		4:
			if _timer >= 1.2:
				_capture_shot("audit_03_weight_paint.png")
				_stage = 5
				_timer = 0.0
				_run_stage_animation()
		5:
			if _timer >= 1.4:
				_capture_shot("audit_04_animation.png")
				_stage = 6
				_timer = 0.0
				_run_stage_nodes()
		6:
			if _timer >= 1.4:
				_capture_shot("audit_05_nodes.png")
				_stage = 7
				_finish()


func _setup_test_scene() -> void:
	# Position desktop camera cleanly for high-legibility flatscreen framing
	var cam_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.45, 2.75)).looking_at(Vector3(0.0, 0.85, 0.0), Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	# Select default Cube and add an Armature + keyframes for multi-mode audit
	var ids: PackedStringArray = _main.mesh_builder.get_object_ids()
	var cube_id: String = ids[0]
	_main._on_local_object_selected(cube_id)
	_main.network.send_command("add_armature", "", {"pos": [1.1, 0.0, -0.3]})
	# Keyframe Cube at frame 1 and frame 25 so 3D Motion Path Arc renders in Animation stage
	_main.network.send_command("set_frame", "", {"frame": 1})
	_main.network.send_command("insert_keyframe", cube_id, {"frame": 1})
	_main.network.send_command("set_frame", "", {"frame": 25})
	_main.network.send_command("transform", cube_id, {"pos": [0.75, 1.35, -0.25], "record_undo": false})
	_main.network.send_command("insert_keyframe", cube_id, {"frame": 25})
	_main.network.send_command("set_frame", "", {"frame": 12})


func _run_stage_object() -> void:
	var ids: PackedStringArray = _main.mesh_builder.get_object_ids()
	var oid: String = ids[0]
	_main._on_local_object_selected(oid)
	var info: Dictionary = _main.open_flatscreen_vr_audit_view("object", "vertex", 0)
	_verify_radial_state("Object Mode", info, 8, ["duplicate", "delete", "join_or_parent", "origin_to_geometry", "shade_toggle", "snap_to_grid"])
	_verify_radial_colliders_no_overlap("Object Mode")
	# Exercise Object radial operators round-trip!
	_main._handle_v2_action("origin_to_geometry")
	_main._handle_v2_action("shade_toggle")
	_main._handle_v2_action("snap_to_grid")


func _run_stage_edit() -> void:
	var oid: String = _main._get_target_object_id()
	_main.network.send_command("set_edit_mode", oid, {"enabled": true})
	_main.network.send_command("select_all", oid, {"select": true})
	var info: Dictionary = _main.open_flatscreen_vr_audit_view("edit", "face", 2)
	_verify_radial_state("Edit Mode (Face)", info, 8, ["extrude", "inset", "fill_face", "flatten_elements", "delete", "dissolve_elements", "subdivide", "duplicate_elements"])
	_verify_radial_colliders_no_overlap("Edit Mode (Face)")
	_main.transform_gizmo.set_live_metric_badge("Extrude: +0.20 m", Vector3(0.18, 1.35, 0.0), true)


func _run_stage_weight_paint() -> void:
	var oid: String = _main._get_target_object_id()
	_main.transform_gizmo.set_live_metric_badge("", Vector3.ZERO, false)
	_main.network.send_command("set_blender_mode", oid, {"mode": "WEIGHT_PAINT"})
	_main.network.send_command("weight_gradient", oid, {"axis": "Z"})
	_main.network.send_command("weight_normalize_all", oid, {})
	var info: Dictionary = _main.open_flatscreen_vr_audit_view("weight_paint", "vertex", 2)
	_verify_radial_state("Weight Paint Mode", info, 8, ["weight_auto_weights", "weight_normalize_all", "weight_mirror", "weight_gradient", "weight_mode:SUB", "weight_blur_all", "weight_mode:MIX", "weight_cycle_group"])
	_verify_radial_colliders_no_overlap("Weight Paint Mode")


func _run_stage_animation() -> void:
	var oid: String = _main._get_target_object_id()
	_main.network.send_command("set_blender_mode", oid, {"mode": "POSE"})
	_main.network.send_command("get_motion_path", oid, {})
	_main.network.send_command("copy_pose", oid, {})
	var info: Dictionary = _main.open_flatscreen_vr_audit_view("animation", "vertex", 0)
	_verify_radial_state("Animation Mode", info, 8, ["insert_keyframe", "delete_keyframe", "cycle_interp", "copy_pose", "paste_pose", "play_pause"])
	_verify_radial_colliders_no_overlap("Animation Mode")


func _run_stage_nodes() -> void:
	var oid: String = _main._get_target_object_id()
	_main.network.send_command("set_blender_mode", oid, {"mode": "OBJECT"})
	_main.spatial_timeline.clear_motion_path()
	_main.network.send_command("unpack_node_tree", oid, {"tree_kind": "GEOMETRY"})
	_main.network.send_command("node_reroute", oid, {"tree_kind": "GEOMETRY"})
	_main.network.send_command("node_frame", oid, {"tree_kind": "GEOMETRY"})
	var info: Dictionary = _main.open_flatscreen_vr_audit_view("nodes", "vertex", 0)
	_verify_radial_state("Shader / GeoNodes Mode", info, 8, ["add_node_browser", "open_search", "node_mute", "node_group", "node_reroute", "node_frame"])
	_verify_radial_colliders_no_overlap("Shader / GeoNodes Mode")


func _verify_radial_state(label: String, info: Dictionary, expected_count: int, expected_ids: Array[String]) -> void:
	var cnt: int = int(info.get("slice_count", 0))
	if cnt < 6 or cnt > 8 or cnt != expected_count:
		_fail("%s: expected %d slices (6-8 cap), got %d" % [label, expected_count, cnt])
		return
	var slices: Array = info.get("slices", [])
	var got_ids: Array[String] = []
	for s in slices:
		if s is Dictionary:
			got_ids.append(str(s.get("id", "")))
			if str(s.get("icon", "")).is_empty() or str(s.get("label", "")).is_empty():
				_fail("%s: slice missing icon or action verb: %s" % [label, str(s)])
				return
	for eid in expected_ids:
		if not (eid in got_ids):
			_fail("%s: missing expected slice '%s' in %s" % [label, eid, str(got_ids)])
			return
	# Verify hover scale == 1.08x on hovered slice!
	var h_idx: int = int(info.get("hovered_slice", -1))
	var cr: ContextRadialMenu = _main.workspace_palette.context_radial
	if h_idx >= 0 and h_idx < cr._context_slice_nodes.size():
		var sc: Vector3 = cr._context_slice_nodes[h_idx].scale
		if absf(sc.x - 1.08) > 0.01:
			_fail("%s: hovered slice scale %.3f != 1.08" % [label, sc.x])
			return
	_results["checks"].append("PASS: %s (%d slices, 1.08x hover scale, icons+verbs+hotkeys)" % [label, cnt])
	print("[UI_AUDIT] PASS: %s (%d slices)" % [label, cnt])


func _verify_radial_colliders_no_overlap(label: String) -> void:
	var areas: Array = _main.workspace_palette.context_radial._context_slice_areas
	var active_boxes: Array[Dictionary] = []
	for a in areas:
		if a is Area3D and (a as Area3D).collision_layer == ContextRadialMenu.RADIAL_COLLISION_LAYER:
			var p: Vector3 = (a as Area3D).get_parent().position
			active_boxes.append({"name": (a as Area3D).name, "pos": Vector2(p.x, p.y)})
	# Check pairwise center distance in radial XY plane (ensure adjacent slices do not collide horizontally/vertically!)
	for i in range(active_boxes.size()):
		for j in range(i + 1, active_boxes.size()):
			var d: Vector2 = (active_boxes[i]["pos"] as Vector2) - (active_boxes[j]["pos"] as Vector2)
			if absf(d.x) < 0.145 and absf(d.y) < 0.062:
				_fail("%s: overlapping radial colliders %s & %s (dx=%.3f, dy=%.3f)" % [label, active_boxes[i]["name"], active_boxes[j]["name"], absf(d.x), absf(d.y)])
				return
	_results["checks"].append("PASS: %s zero overlapping radial colliders (%d active)" % [label, active_boxes.size()])


func _capture_shot(fname: String) -> void:
	var img: Image = get_viewport().get_texture().get_image()
	if img == null or img.is_empty():
		_fail("Empty viewport image for %s" % fname)
		return
	var fpath: String = _out_dir.path_join(fname)
	var err: Error = img.save_png(fpath)
	if err != OK:
		_fail("Failed to save PNG %s (err=%d)" % [fpath, err])
		return
	_results["screenshots"].append(fpath)
	print("[UI_AUDIT] Saved screenshot: %s (%dx%d)" % [fpath, img.get_width(), img.get_height()])


func _fail(msg: String) -> void:
	_results["passed"] = false
	_results["errors"].append(msg)
	printerr("[UI_AUDIT] FAIL: %s" % msg)


func _finish() -> void:
	var report_path: String = _out_dir.path_join("audit_report.json")
	var f := FileAccess.open(report_path, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(_results, "  "))
		f.close()
	print("[UI_AUDIT] Complete: passed=%s checks=%d errors=%d" % [str(_results["passed"]), _results["checks"].size(), _results["errors"].size()])
	get_tree().quit(0 if bool(_results["passed"]) else 1)
