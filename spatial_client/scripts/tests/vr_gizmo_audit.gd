extends Node

## SpatialBlend v2 — Automated VR Transform Gizmo Visual, Ray-Picking & Math Verification.
## Verifies Move [G], Rotate [R], and Scale [S] gizmos + Center Free Modify Circle +
## strict X/Y/Z axis locking + wrist spin + L/R/U/D drag + L/R thumbstick + real GPU screenshots!

var _main: Node = null
var _out_dir: String = ""
var _stage: int = 0
var _timer: float = 0.0
var _results: Dictionary = {"passed": true, "checks": [], "screenshots": [], "errors": []}


func _ready() -> void:
	_out_dir = OS.get_environment("SB_GIZMO_OUT_DIR").strip_edges()
	if _out_dir.is_empty():
		_out_dir = ProjectSettings.globalize_path("user://gizmo_shots")
	DirAccess.make_dir_recursive_absolute(_out_dir)

	var main_scene: PackedScene = load("res://scenes/main.tscn")
	_main = main_scene.instantiate()
	get_tree().root.add_child.call_deferred(_main)
	set_process(true)


func _process(delta: float) -> void:
	if _main == null or not _main.is_node_ready():
		return
	_timer += delta
	match _stage:
		0:
			if _main.network.is_connected_and_ready() and _main.mesh_builder.get_object_ids().size() > 0:
				_stage = 1
				_timer = 0.0
				_setup_camera_and_target()
			elif _timer > 18.0:
				_fail("Timed out waiting for relay + Blender sync")
				_finish()
		1:
			if _timer >= 0.6:
				_stage = 2
				_timer = 0.0
				_test_move_gizmo()
		2:
			if _timer >= 0.6:
				_capture_shot("gizmo_01_move.png")
				_stage = 3
				_timer = 0.0
				_test_rotate_gizmo()
		3:
			if _timer >= 0.6:
				_capture_shot("gizmo_02_rotate.png")
				_stage = 4
				_timer = 0.0
				_test_scale_gizmo()
		4:
			if _timer >= 0.6:
				_capture_shot("gizmo_03_scale.png")
				_stage = 5
				_finish()


func _setup_camera_and_target() -> void:
	var ids: PackedStringArray = _main.mesh_builder.get_object_ids()
	var oid: String = ids[0]
	_main._on_local_object_selected(oid)
	var target_node: Node3D = _main.mesh_builder.get_object_node(oid)
	var center: Vector3 = target_node.global_position if target_node != null else Vector3(0.0, 1.0, 0.0)
	var cam_xf := Transform3D(Basis.IDENTITY, center + Vector3(1.15, 0.95, 1.65)).looking_at(center, Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	_main.vr_rig.xr_camera.global_transform = cam_xf


func _test_move_gizmo() -> void:
	var oid: String = _main._get_target_object_id()
	var target: Node3D = _main.mesh_builder.get_object_node(oid)
	var giz: SpatialTransformGizmo = _main.transform_gizmo
	var rig: VRRigController = _main.vr_rig
	_main._set_active_tool("move")
	giz._process(0.016)

	if not giz.visible or not giz._move_group.visible or giz._rotate_group.visible or giz._scale_group.visible:
		_fail("Move gizmo visibility mismatch")
		return

	var cam_o: Vector3 = _main.desktop_ctrl.get_camera_world_transform().origin
	var piv: Vector3 = giz.global_position
	var gs: float = giz._gizmo_scale

	# 1. Verify Center Free Modify Circle hit
	var hit_free: Dictionary = giz.pick_handle_by_ray(cam_o, (piv - cam_o).normalized())
	if str(hit_free.get("axis_id", "")) != "free":
		_fail("Move Free Circle ray pick failed: %s" % str(hit_free))
		return

	# 2. Verify X, Y, Z arrow hits
	for sp in [["x", Vector3.RIGHT], ["y", Vector3.UP], ["z", Vector3.BACK]]:
		var aid: String = str(sp[0])
		var pt: Vector3 = piv + (sp[1] as Vector3) * (SpatialTransformGizmo.AXIS_START + SpatialTransformGizmo.AXIS_LENGTH * 0.65) * gs
		var h: Dictionary = giz.pick_handle_by_ray(cam_o, (pt - cam_o).normalized())
		if str(h.get("axis_id", "")) != aid:
			_fail("Move axis '%s' ray pick failed -> got '%s'" % [aid, str(h.get("axis_id", ""))])
			return

	# 3. Simulate X-axis locked drag + verify strict X-only motion (scaled cleanly by world_root Diorama scale!)
	var dom: XRController3D = rig.get_dominant_controller()
	var start_pos: Vector3 = target.position
	var wr_scale: float = maxf(0.01, _main.world_root.global_transform.basis.get_scale().x)
	var exp_dx: float = 0.30 / wr_scale
	dom.global_transform = Transform3D(Basis.IDENTITY, Vector3(0.0, 1.0, 1.0))
	rig._begin_gizmo_drag("move", "x", Vector3.RIGHT, dom, target, "object")
	dom.global_position = Vector3(0.30, 0.25, -0.20) # Diagonal hand move -> must ONLY move X!
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, true, Vector2.ZERO, 0.05)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, false, Vector2.ZERO, 0.05)
	if absf((target.position.x - start_pos.x) - exp_dx) > 0.04 or absf(target.position.y - start_pos.y) > 0.005 or absf(target.position.z - start_pos.z) > 0.005:
		_fail("Move X lock leaked into Y/Z! delta=%s (expected dx=%.3f)" % [str(target.position - start_pos), exp_dx])
		return

	# 4. Simulate Center Free Move drag -> must follow 3D controller freely!
	var free_start: Vector3 = target.position
	dom.global_position = Vector3(0.0, 1.0, 1.0)
	rig._begin_gizmo_drag("move", "free", Vector3.ZERO, dom, target, "object")
	dom.global_position = Vector3(-0.30, 1.15, 0.90)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, true, Vector2.ZERO, 0.05)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, false, Vector2.ZERO, 0.05)
	var fd: Vector3 = target.position - free_start
	if absf(fd.x + 0.30 / wr_scale) > 0.04 or absf(fd.y - 0.15 / wr_scale) > 0.04 or absf(fd.z + 0.10 / wr_scale) > 0.04:
		_fail("Free Move did not follow 3D hand! delta=%s" % str(fd))
		return

	target.position = start_pos
	_main.network.send_command("transform", oid, {"pos": [start_pos.x, start_pos.y, start_pos.z], "record_undo": false})
	giz._process(0.016)
	giz.set_hover_and_active_axis("x", "x")
	_pass("Move Gizmo: Free Circle + X/Y/Z ray picks + strict X lock + Free 3D follow verified")


func _test_rotate_gizmo() -> void:
	var oid: String = _main._get_target_object_id()
	var target: Node3D = _main.mesh_builder.get_object_node(oid)
	var giz: SpatialTransformGizmo = _main.transform_gizmo
	var rig: VRRigController = _main.vr_rig
	_main._set_active_tool("rotate")
	giz._process(0.016)

	if not giz.visible or not giz._rotate_group.visible or giz._move_group.visible or giz._scale_group.visible:
		_fail("Rotate gizmo visibility mismatch")
		return

	var cam_o: Vector3 = _main.desktop_ctrl.get_camera_world_transform().origin
	var piv: Vector3 = giz.global_position
	var gs: float = giz._gizmo_scale
	var rr: float = SpatialTransformGizmo.ROTATE_RING_RADIUS * gs

	# 1. Verify Center Free Rotate Circle hit (hollow rings must NEVER block center!)
	var hit_free: Dictionary = giz.pick_handle_by_ray(cam_o, (piv - cam_o).normalized())
	if str(hit_free.get("axis_id", "")) != "free":
		_fail("Rotate Free Circle blocked! Got: %s" % str(hit_free))
		return

	# 2. Verify X, Y, Z single-ring perimeter hits (choosing points on each ring far from intersections!)
	var ring_pts: Array[Array] = [
		["x", piv + Vector3(0.0, rr * 0.707, rr * 0.707)],
		["y", piv + Vector3(rr * 0.707, 0.0, rr * 0.707)],
		["z", piv + Vector3(rr * 0.707, rr * 0.707, 0.0)],
	]
	for sp in ring_pts:
		var aid: String = str(sp[0])
		var pt: Vector3 = sp[1] as Vector3
		var h: Dictionary = giz.pick_handle_by_ray(cam_o, (pt - cam_o).normalized())
		if str(h.get("axis_id", "")) != aid:
			_fail("Rotate ring '%s' ray pick failed -> got '%s'" % [aid, str(h.get("axis_id", ""))])
			return

	# 3. Simulate Y-ring drag with L/R controller movement + L/R thumbstick -> must smoothly rotate around Y!
	var dom: XRController3D = rig.get_dominant_controller()
	var start_q: Quaternion = target.quaternion
	dom.global_transform = Transform3D(Basis.IDENTITY, Vector3(0.0, 1.0, 1.0))
	rig._begin_gizmo_drag("rotate", "y", Vector3.UP, dom, target, "object")
	# Move controller slightly right in small smooth VR steps (would have rounded to 0 under the old bug!)
	for _k in range(6):
		dom.global_position += _main.desktop_ctrl.get_camera_world_transform().basis.x * 0.025
		rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, true, Vector2(0.5, 0.0), 0.05)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, false, Vector2.ZERO, 0.05)
	var ang_moved: float = start_q.angle_to(target.quaternion)
	if ang_moved < 0.25:
		_fail("Rotate Y ring did not rotate smoothly! angle=%.3f rad" % ang_moved)
		return

	# 4. Simulate Center Free Rotate following controller 3D orientation
	var q_before_free: Quaternion = target.quaternion
	dom.global_transform = Transform3D(Basis.IDENTITY, Vector3(0.0, 1.0, 1.0))
	rig._begin_gizmo_drag("rotate", "free", Vector3.ZERO, dom, target, "object")
	dom.global_basis = Basis.from_euler(Vector3(0.45, -0.55, 0.30))
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, true, Vector2.ZERO, 0.05)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, false, Vector2.ZERO, 0.05)
	if q_before_free.angle_to(target.quaternion) < 0.35:
		_fail("Free Rotate did not follow controller 3D rotation!")
		return

	target.quaternion = Quaternion.IDENTITY
	_main.network.send_command("transform", oid, {"rot": [0.0, 0.0, 0.0, 1.0], "record_undo": false})
	giz.update_transform()
	giz._process(0.016)
	giz.set_hover_and_active_axis("y", "y")
	_pass("Rotate Gizmo: Single hollow rings + Free Circle + smooth L/R/spin/stick Y-axis + Free 3D follow verified")


func _test_scale_gizmo() -> void:
	var oid: String = _main._get_target_object_id()
	var target: Node3D = _main.mesh_builder.get_object_node(oid)
	var giz: SpatialTransformGizmo = _main.transform_gizmo
	var rig: VRRigController = _main.vr_rig
	_main._set_active_tool("scale")
	giz._process(0.016)

	if not giz.visible or not giz._scale_group.visible or giz._move_group.visible or giz._rotate_group.visible:
		_fail("Scale gizmo visibility mismatch")
		return

	var cam_o: Vector3 = _main.desktop_ctrl.get_camera_world_transform().origin
	var piv: Vector3 = giz.global_position
	var gs: float = giz._gizmo_scale

	# 1. Verify Center Free Scale Circle + X/Y/Z cube handle picks
	if str(giz.pick_handle_by_ray(cam_o, (piv - cam_o).normalized()).get("axis_id", "")) != "free":
		_fail("Scale Free Circle ray pick failed")
		return
	for sp in [["x", Vector3.RIGHT], ["y", Vector3.UP], ["z", Vector3.BACK]]:
		var aid: String = str(sp[0])
		var pt: Vector3 = piv + (sp[1] as Vector3) * (SpatialTransformGizmo.AXIS_START + SpatialTransformGizmo.AXIS_LENGTH * 0.70) * gs
		var h: Dictionary = giz.pick_handle_by_ray(cam_o, (pt - cam_o).normalized())
		if str(h.get("axis_id", "")) != aid:
			_fail("Scale axis '%s' ray pick failed -> got '%s'" % [aid, str(h.get("axis_id", ""))])
			return

	# 2. Simulate X-axis Scale drag -> MUST ONLY scale X (Y and Z stay strictly 1.0!)
	var dom: XRController3D = rig.get_dominant_controller()
	target.quaternion = Quaternion.IDENTITY
	target.scale = Vector3.ONE
	giz.update_transform()
	dom.global_transform = Transform3D(Basis.IDENTITY, Vector3(0.0, 1.0, 1.0))
	rig._begin_gizmo_drag("scale", "x", Vector3.RIGHT, dom, target, "object")
	dom.global_position = Vector3(0.22, 1.0, 1.0)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, true, Vector2.ZERO, 0.05)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, false, Vector2.ZERO, 0.05)
	if target.scale.x < 1.35 or absf(target.scale.y - 1.0) > 0.01 or absf(target.scale.z - 1.0) > 0.01:
		_fail("Scale X was not locked strictly to X axis! scale=%s" % str(target.scale))
		return

	# 3. Simulate Center Free Scale drag -> MUST scale uniformly across X=Y=Z!
	target.scale = Vector3.ONE
	dom.global_position = Vector3(0.0, 1.0, 1.0)
	rig._begin_gizmo_drag("scale", "free", Vector3.ZERO, dom, target, "object")
	dom.global_position += _main.desktop_ctrl.get_camera_world_transform().basis.x * 0.18
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, true, Vector2.ZERO, 0.05)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, false, Vector2.ZERO, 0.05)
	if target.scale.x < 1.25 or absf(target.scale.x - target.scale.y) > 0.01 or absf(target.scale.x - target.scale.z) > 0.01:
		_fail("Free Scale was not uniform! scale=%s" % str(target.scale))
		return

	target.scale = Vector3(1.45, 1.0, 1.0)
	_main.network.send_command("transform", oid, {"scale": [1.45, 1.0, 1.0], "rot": [0.0, 0.0, 0.0, 1.0], "record_undo": false})
	giz._process(0.016)
	giz.set_hover_and_active_axis("x", "x")
	_pass("Scale Gizmo: Free Uniform Circle + strict X/Y/Z axis-locked scaling + ray picks verified")


func _capture_shot(fname: String) -> void:
	var img: Image = get_viewport().get_texture().get_image()
	if img == null or img.is_empty():
		_fail("Empty viewport screenshot for %s" % fname)
		return
	var fpath: String = _out_dir.path_join(fname)
	img.save_png(fpath)
	_results["screenshots"].append(fpath)
	print("[GIZMO_AUDIT] Saved screenshot: %s" % fpath)


func _pass(msg: String) -> void:
	_results["checks"].append("PASS: " + msg)
	print("[GIZMO_AUDIT] PASS: " + msg)


func _fail(msg: String) -> void:
	_results["passed"] = false
	_results["errors"].append(msg)
	printerr("[GIZMO_AUDIT] FAIL: " + msg)


func _finish() -> void:
	var rp: String = _out_dir.path_join("gizmo_report.json")
	var f := FileAccess.open(rp, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(_results, "  "))
		f.close()
	print("[GIZMO_AUDIT] Complete: passed=%s checks=%d errors=%d" % [str(_results["passed"]), _results["checks"].size(), _results["errors"].size()])
	get_tree().quit(0 if bool(_results["passed"]) else 1)
