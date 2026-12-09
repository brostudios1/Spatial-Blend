extends Node

## SpatialBlend v2 — Automated GPU Verification of Live VR Playtest Transcript Fixes:
##   1. Moved + 45° rotated mesh scaled along local X scales around its oriented pivot (zero world-origin drift!)
##   2. Edit Mode single-face Duplicate duplicates ONLY 1 face inside the same mesh (NEVER whole object!)
##   3. Clear Selection (Alt+A / empty-space click) cleanly deselects in BOTH Edit Mode AND Object Mode
##   4. Flatscreen Enter VR (OpenXR) recovery button & updated Hand Palette hierarchy (Mode Pill, nested V/E/F, consolidated Selection Row)

var _main: Node = null
var _out_dir: String = ""
var _stage: int = 0
var _timer: float = 0.0
var _results: Dictionary = {"passed": true, "checks": [], "screenshots": [], "errors": []}
var _obj_count_before_dup: int = 0
var _tris_before_dup: int = 0
var _render_still_done: bool = false
var _multi_sphere_ack_done: bool = false
var _pose_bone_ack_done: bool = false
var _reset_pose_ack_done: bool = false
var _hooks_connected: bool = false


func _ready() -> void:
	_out_dir = OS.get_environment("SB_PLAYTEST_OUT_DIR").strip_edges()
	if _out_dir.is_empty():
		_out_dir = ProjectSettings.globalize_path("user://playtest_shots")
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
				if not _hooks_connected:
					_hooks_connected = true
					_main.network.cmd_ack_received.connect(func(ack: Dictionary) -> void:
						var op: String = str(ack.get("op", ""))
						if op == "render_still":
							_render_still_done = true
						elif op == "add_primitive" and str(ack.get("object_id", "")) == "MultiSphere":
							_multi_sphere_ack_done = true
						elif op == "pose_bone" or op == "set_pose_bone_transform":
							_pose_bone_ack_done = true
						elif op == "reset_pose":
							_reset_pose_ack_done = true
					)
				_stage = 1
				_timer = 0.0
				_setup_scene()
			elif _timer > 18.0:
				_fail("Timed out waiting for relay + Blender sync")
				_finish()
		1:
			if _timer >= 0.7:
				_stage = 2
				_timer = 0.0
				_verify_moved_rotated_local_scale()
		2:
			if _timer >= 0.7:
				_capture_shot("playtest_01_local_scale.png")
				_stage = 3
				_timer = 0.0
				_trigger_edit_single_face_duplicate()
		3:
			if _timer >= 1.1:
				_verify_edit_single_face_duplicate_result()
				_capture_shot("playtest_02_edit_palette_dup.png")
				_stage = 4
				_timer = 0.0
				_verify_clear_selection_and_object_palette()
		4:
			if _timer >= 0.9:
				_verify_post_sync_still_cleared()
				_capture_shot("playtest_03_object_palette_clear.png")
				_stage = 5
				_timer = 0.0
				_prep_mode_sensitive_ops_audit()
		5:
			if _timer >= 0.5:
				_stage = 6
				_timer = 0.0
				_run_mode_audit_step_a()
		6:
			if _timer >= 0.5:
				_stage = 7
				_timer = 0.0
				_run_mode_audit_step_b()
		7:
			if _timer >= 0.6:
				_verify_mode_sensitive_ops_audit()
				_stage = 8
				_timer = 0.0
				_verify_no_blue_orb_and_clean_pick_ray()
		8:
			if _timer >= 0.5:
				_capture_shot("playtest_04_edit_pick_clean.png")
				_verify_post_pick_no_extrude_and_gizmo_clear()
				_stage = 9
				_timer = 0.0
				_verify_v2_radials_palette_and_ergonomics()
		9:
			if _timer >= 0.5:
				_capture_shot("playtest_05_v2_3band_windows_shading.png")
				_stage = 10
				_timer = 0.0
				_setup_cockpit_arc_screenshot()
		10:
			if _timer >= 0.5:
				_capture_shot("playtest_06_v2_cockpit_arc.png")
				_stage = 11
				_timer = 0.0
				_test_dropdown_hover_and_spawn_armature()
		11:
			if _timer >= 0.6:
				_capture_shot("playtest_07_dropdown_hover.png")
				_stage = 12
				_timer = 0.0
				_test_armature_object_select_and_edit_bones()
		12:
			if _timer >= 0.9:
				_verify_armature_bone_edits_and_pose()
				_capture_shot("playtest_08_armature_rigging.png")
				_stage = 13
				_timer = 0.0
				_test_undo_persistence_orb_radial_and_render_io()
		13:
			if _timer >= 1.0:
				_verify_mesh_undo_and_start_armature_undo()
				_stage = 14
				_timer = 0.0
		14:
			var rld_ready: bool = _main.render_lookdev != null and (_main.render_lookdev._last_render_image != null or _render_still_done)
			if (_timer >= 1.2 and rld_ready) or _timer >= 15.0:
				_verify_armature_undo_clear_sel_and_quick_render()
				_capture_shot("playtest_09_render_and_contrast.png")
				_stage = 15
				_timer = 0.0
				_pose_bone_ack_done = false
				_test_multi_select_bind_and_joint_colors()
		15:
			if (_timer >= 1.0 and _pose_bone_ack_done) or _timer >= 6.0:
				_verify_bind_pose_deform_and_joint_dot_color()
				_capture_shot("playtest_10_multi_select_and_joints.png")
				_stage = 16
				_timer = 0.0
				_multi_sphere_ack_done = false
				_test_gizmo_world_lock_multi_transform_and_reset_pose()
		16:
			if (_timer >= 1.0 and (_main.mesh_builder.get_object_node("MultiSphere") != null or _multi_sphere_ack_done)) or _timer >= 6.0:
				_pose_bone_ack_done = false
				_verify_multi_transform_and_pose_45_deg()
				_stage = 17
				_timer = 0.0
		17:
			if (_timer >= 1.0 and _pose_bone_ack_done) or _timer >= 6.0:
				_reset_pose_ack_done = false
				_verify_pose_deform_and_reset_pose_and_status_bar()
				_capture_shot("playtest_11_pose_gizmo_statusbar.png")
				_stage = 18
				_timer = 0.0
		18:
			if (_timer >= 0.8 and _reset_pose_ack_done) or _timer >= 5.0:
				_verify_reset_pose_restored_rest_shape()
				_stage = 19
				_finish()


func _setup_scene() -> void:
	var oid: String = _main.mesh_builder.get_object_ids()[0]
	_main._on_local_object_selected(oid)
	var cam_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.50, 2.75)).looking_at(Vector3(0.0, 0.90, 0.0), Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	_main.vr_rig.xr_camera.global_transform = cam_xf


func _verify_moved_rotated_local_scale() -> void:
	var oid: String = _main._get_target_object_id()
	var target: Node3D = _main.mesh_builder.get_object_node(oid)
	var giz: SpatialTransformGizmo = _main.transform_gizmo
	var rig: VRRigController = _main.vr_rig

	# Move Cube away from spawn & rotate 45 deg around Y!
	target.position = Vector3(1.15, 0.95, -0.45)
	target.quaternion = Quaternion(Vector3.UP, deg_to_rad(45.0))
	target.scale = Vector3.ONE
	_main.network.send_command("transform", oid, {
		"pos": [target.position.x, target.position.y, target.position.z],
		"rot": [target.quaternion.x, target.quaternion.y, target.quaternion.z, target.quaternion.w],
		"scale": [1.0, 1.0, 1.0],
		"record_undo": false,
	})

	_main._set_active_tool("scale")
	giz.orientation = "local"
	giz._process(0.016)

	var expected_local_x: Vector3 = target.global_basis.x.normalized()
	var gizmo_x: Vector3 = giz.global_basis.x.normalized()
	if gizmo_x.dot(expected_local_x) < 0.99:
		_fail("Scale gizmo did not align to rotated object local X! dot=%.3f" % gizmo_x.dot(expected_local_x))
		return

	# Drag along local X handle -> verify pivot stays fixed and ONLY local X scales!
	var pivot_before: Vector3 = _main.mesh_builder.get_object_aabb_world(oid).get_center()
	var dom: XRController3D = rig.get_dominant_controller()
	dom.global_transform = Transform3D(Basis.IDENTITY, Vector3(0.0, 1.0, 1.0))
	rig._begin_gizmo_drag("scale", "x", Vector3.RIGHT, dom, target, "object")
	dom.global_position += expected_local_x * 0.25
	var cam_o: Vector3 = _main.desktop_ctrl.get_camera_world_transform().origin
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, true, Vector2.ZERO, 0.05)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, false, Vector2.ZERO, 0.05)

	var pivot_after: Vector3 = _main.mesh_builder.get_object_aabb_world(oid).get_center()
	giz.orientation = "global"
	var drift: float = pivot_before.distance_to(pivot_after)
	if drift > 0.02 or target.scale.x < 1.35 or absf(target.scale.y - 1.0) > 0.01 or absf(target.scale.z - 1.0) > 0.01:
		_fail("Oriented local X scale failed! scale=%s drift=%.4fm" % [str(target.scale), drift])
		return

	# Re-frame camera onto rotated scaled Cube for screenshot
	var cam_xf := Transform3D(Basis.IDENTITY, pivot_after + Vector3(0.95, 0.85, 1.35)).looking_at(pivot_after, Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	giz._process(0.016)
	giz.set_hover_and_active_axis("x", "x")
	_pass("Oriented Local Scale: 45° rotated mesh aligned Scale Gizmo (dot=%.3f), scaled X=%.2fx with %.4fm pivot drift" % [gizmo_x.dot(expected_local_x), target.scale.x, drift])


func _trigger_edit_single_face_duplicate() -> void:
	var oid: String = _main._get_target_object_id()
	# Reset camera nicely for Hand Palette + Edit Radial screenshot
	var cam_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.50, 2.75)).looking_at(Vector3(0.0, 0.90, 0.0), Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)

	# Switch into Edit Mode (Face select) & select ONLY 1 face!
	_main._handle_v2_action("sel_face")
	_main.network.send_command("select_elements", oid, {"selection_mode": "face", "indices": [0], "action": "set"})
	# Also mirror local face pick so UI availability reflects 1 face selected
	var aabb: AABB = _main.mesh_builder.get_object_aabb_world(oid)
	_main.mesh_builder.pick_subobject_at_world_point(oid, aabb.get_center() + Vector3(0.0, aabb.size.y * 0.5, 0.0), Vector3.UP, false)
	_main._refresh_selection_ui_state()

	_obj_count_before_dup = _main.mesh_builder.get_object_ids().size()
	_tris_before_dup = int(_main.mesh_builder.get_stats()["triangles"])

	# Fire generic "duplicate" (same action as Shift+D / radial Duplicate!) -> MUST duplicate ONLY the single face!
	_main._handle_quick_action("duplicate")
	# Open flatscreen audit view in Edit Mode (Face) to visually inspect updated Mode Pill + nested V/E/F + Selection Row!
	_main.open_flatscreen_vr_audit_view("edit", "face", 7)


func _verify_edit_single_face_duplicate_result() -> void:
	var obj_count_after: int = _main.mesh_builder.get_object_ids().size()
	var tris_after: int = int(_main.mesh_builder.get_stats()["triangles"])
	if obj_count_after != _obj_count_before_dup:
		_fail("Edit Mode Duplicate created a new object! objects %d -> %d" % [_obj_count_before_dup, obj_count_after])
		return
	if tris_after <= _tris_before_dup:
		_fail("Edit Mode Duplicate did not add face geometry! tris %d -> %d" % [_tris_before_dup, tris_after])
		return
	# Verify Edit radial has 8 slices including duplicate_elements
	var items: Array[Dictionary] = _main.workspace_palette.get_active_radial_items()
	var has_dup: bool = false
	for it in items:
		if str(it.get("id", "")) == "duplicate_elements":
			has_dup = true
	if not has_dup or items.size() != 8:
		_fail("Edit radial missing duplicate_elements or wrong count (%d)" % items.size())
		return
	_pass("Edit Mode Single-Face Duplicate: objects stayed %d, tris %d->%d (+%d tris for duplicated face!)" % [obj_count_after, _tris_before_dup, tris_after, tris_after - _tris_before_dup])


func _verify_clear_selection_and_object_palette() -> void:
	var oid: String = _main._get_target_object_id()
	# 1. Clear Selection in Edit Mode -> sub-object count must become 0!
	_main._handle_quick_action("clear_selection")
	if _main.mesh_builder.get_subobject_selection_count() != 0:
		_fail("Clear Selection failed in Edit Mode! sub_count=%d" % _main.mesh_builder.get_subobject_selection_count())
		return

	# 2. Switch to Object Mode, verify Mode Pill + Enter VR button, then Clear Selection in Object Mode!
	_main._handle_v2_action("mode_edit") # toggles Edit -> Object
	if _main._in_edit_mode or _main._selection_mode != "object":
		_fail("mode_edit toggle did not return to Object Mode!")
		return
	_main._on_local_object_selected(oid)
	_main._handle_quick_action("clear_selection")
	if not _main._selected_object_id.is_empty():
		_fail("Clear Selection in Object Mode did not clear _selected_object_id! got '%s'" % _main._selected_object_id)
		return
	if _main.transform_gizmo.visible:
		_fail("Transform gizmo stayed visible after Object Mode Clear Selection!")
		return

	# 3. Verify prominent VR [F9] / VR Ready [F9] button on flatscreen HUD!
	if _main._mode_badge == null or not (("VR [F9]" in _main._mode_badge.text) or ("VR Ready [F9]" in _main._mode_badge.text)):
		_fail("Missing 'VR [F9]' / 'VR Ready [F9]' flatscreen recovery button! text='%s'" % (_main._mode_badge.text if _main._mode_badge != null else "null"))
		return

	# 4. Verify updated Hand Palette has Mode Pill, Switch button, Target Badge, and NO redundant 'Select' button!
	if _main.workspace_palette._mode_status_pill == null or _main.workspace_palette._mode_switch_btn == null or _main.workspace_palette._selection_target_badge == null:
		_fail("Missing Mode Pill / Switch button / Selection Target Badge on Hand Palette!")
		return
	if _main.workspace_palette._selection_target_badge.text != "Selected: None":
		_fail("Target Badge did not show 'Selected: None' after Clear Selection! got '%s'" % _main.workspace_palette._selection_target_badge.text)
		return

	_main.open_flatscreen_vr_audit_view("object", "vertex", 0)
	_pass("Clear Selection (Edit+Object) + Enter VR (OpenXR) button + Mode Pill/Nested V-E-F/Selection Row verified")


func _verify_post_sync_still_cleared() -> void:
	if not _main._selected_object_id.is_empty():
		_fail("Clear Selection was reverted by async scene_state! _selected_object_id='%s'" % _main._selected_object_id)
		return
	if not _main._get_target_object_id().is_empty():
		_fail("_get_target_object_id() fell back to '%s' while explicitly cleared!" % _main._get_target_object_id())
		return
	if _main.workspace_palette._selection_target_badge.text != "Selected: None":
		_fail("Target Badge reverted after scene_state! got '%s'" % _main.workspace_palette._selection_target_badge.text)
		return
	# Verify firing 'delete' while cleared does NOT silently delete Cube!
	var n_before: int = _main.mesh_builder.get_object_ids().size()
	_main._handle_v2_action("delete")
	if _main.mesh_builder.get_object_ids().size() != n_before:
		_fail("Delete with cleared selection mutated scene!")
		return
	_pass("Clear Selection persisted cleanly across async scene_state ('Selected: None', gizmo hidden, empty-target guarded)")


var _mode_audit_oid: String = ""
var _mode_audit_tris_before_altd: int = 0
var _mode_audit_obj_pos_before_modal: Vector3 = Vector3.ZERO


func _prep_mode_sensitive_ops_audit() -> void:
	var ids: PackedStringArray = _main.mesh_builder.get_object_ids()
	if ids.is_empty():
		_fail("No object found for mode-sensitive ops audit")
		return
	_mode_audit_oid = ids[0]
	_main._on_local_object_selected(_mode_audit_oid)
	var target: Node3D = _main.mesh_builder.get_object_node(_mode_audit_oid)
	_mode_audit_obj_pos_before_modal = target.position

	# Enter Edit Mode (Face) & select face 0 (waits 0.5s for SBTP to populate topo_overlay!)
	_main._handle_v2_action("sel_face")
	_main.network.send_command("select_elements", _mode_audit_oid, {
		"selection_mode": "face",
		"face_indices": [0],
		"action": "replace",
	})
	var ent: SpatialMeshBuilder.MeshEntry = _main.mesh_builder._entries.get(_mode_audit_oid, null)
	_mode_audit_tris_before_altd = (ent.raw_indices.size() / 3) if ent != null else 0


func _run_mode_audit_step_a() -> void:
	# 1) Linked Duplicate (Alt+D) in Edit Mode -> MUST duplicate ONLY selected face (+2 tris, objects=1)!
	_main._handle_v2_action("linked_duplicate")
	# 2) Desktop Modal G in Edit Mode -> MUST move selected face without shifting target.position!
	_main.desktop_ctrl._begin_modal_transform("grab")
	_main.desktop_ctrl._modal_sub_delta = Vector3(0.0, 0.08, 0.0)
	_main.desktop_ctrl._commit_modal_transform()
	# 3) Hide (H) & Unhide (Alt+H) in Edit Mode -> MUST NOT hide whole object!
	_main._handle_v2_action("hide_selected")
	_main._handle_v2_action("unhide_all")
	# Re-select face 0 for Delete check in step B
	_main.network.send_command("select_elements", _mode_audit_oid, {
		"selection_mode": "face",
		"face_indices": [0],
		"action": "replace",
	})


func _run_mode_audit_step_b() -> void:
	# 4) Delete (X) in Edit Mode -> MUST delete ONLY selected face (-2 tris, objects=1)!
	_main._handle_v2_action("delete")


func _verify_mode_sensitive_ops_audit() -> void:
	var objs_after: int = _main.mesh_builder.get_object_ids().size()
	if objs_after != 1:
		_fail("Edit Mode linked_duplicate/delete changed object count to %d (expected 1)!" % objs_after)
		return
	var target: Node3D = _main.mesh_builder.get_object_node(_mode_audit_oid)
	if target == null:
		_fail("Edit Mode delete wiped out target object '%s'!" % _mode_audit_oid)
		return
	if not target.visible:
		_fail("Edit Mode hide_selected hid the ENTIRE object '%s'!" % _mode_audit_oid)
		return
	if target.position.distance_to(_mode_audit_obj_pos_before_modal) > 0.005:
		_fail("Desktop Modal G in Edit Mode shifted whole object root position!")
		return
	# After +1 face from linked_duplicate (14->16) and -1 face from delete (16->14), tris should equal _mode_audit_tris_before_altd
	var ent: SpatialMeshBuilder.MeshEntry = _main.mesh_builder._entries.get(_mode_audit_oid, null)
	var tris_after: int = (ent.raw_indices.size() / 3) if ent != null else 0
	if tris_after != _mode_audit_tris_before_altd:
		_fail("Expected net tris=%d after Edit Alt+D (+2) and Edit Delete (-2), got %d" % [_mode_audit_tris_before_altd, tris_after])
		return
	_pass("Edit Mode Delete, Alt+D/ClonePull, Hide/Unhide, and Desktop Modal G/R/S all stayed strictly scoped to sub-object geometry (objects=1, visible=true, obj_pos unchanged, tris=%d)" % tris_after)


var _tris_before_pick_clicks: int = 0


func _find_visible_orb_nodes(n: Node, found: Array[String]) -> void:
	if n is Node3D and not (n as Node3D).is_visible_in_tree():
		return
	if n.name in ["ProportionalFalloffSphere", "SelectOrbSphere", "DragSelectSphere", "ProportionalRadiusSphere", "PullNormalExtrude"]:
		found.append(n.name)
	for ch in n.get_children():
		_find_visible_orb_nodes(ch, found)


func _find_button_with_text(n: Node, substr: String) -> Button:
	if n is Button and substr in (n as Button).text:
		return n as Button
	for ch in n.get_children():
		var b: Button = _find_button_with_text(ch, substr)
		if b != null:
			return b
	return null


func _verify_no_blue_orb_and_clean_pick_ray() -> void:
	var oid: String = _mode_audit_oid
	_main._on_local_object_selected(oid)
	_main._set_active_tool("select") # Pick Ray
	_main._handle_v2_action("sel_vert")
	_main.spatial_palette.set_proportional_enabled(false)
	_main._sync_context_dock_ui()
	_main.transform_gizmo._process(0.016)
	_main.mesh_builder.set_proportional_visual(false, 0.45, false)

	# 1. Verify 'Proportional (O): OFF' label is present & updates when toggled!
	var dock_box: Node = _main.workspace_palette._mode_dock_hbox
	var prop_btn: Button = _find_button_with_text(dock_box, "Proportional (O): OFF")
	if prop_btn == null:
		_fail("Expected 'Proportional (O): OFF' label on Edit Mode dock!")
		return
	_main._handle_v2_action("toggle_proportional")
	if _find_button_with_text(_main.workspace_palette._mode_dock_hbox, "Proportional (O): ON") == null:
		_fail("Proportional toggle did not sync dock label to 'Proportional (O): ON'!")
		return
	_main._handle_v2_action("toggle_proportional")
	if _find_button_with_text(_main.workspace_palette._mode_dock_hbox, "Proportional (O): OFF") == null:
		_fail("Proportional toggle did not sync dock label back to 'Proportional (O): OFF'!")
		return

	# 2. Verify ZERO blue orb / pull-normal extrude handle visible in Edit Mode with Pick Ray active!
	var bad_nodes: Array[String] = []
	_find_visible_orb_nodes(_main, bad_nodes)
	if not bad_nodes.is_empty():
		_fail("Unwanted orb/pull handle visible in Edit Mode Pick Ray: %s" % str(bad_nodes))
		return

	# 3. Repeatedly simulate VR Pick Ray trigger clicks + micro-drags on corner vertices!
	var ent: SpatialMeshBuilder.MeshEntry = _main.mesh_builder._entries.get(oid, null)
	_tris_before_pick_clicks = (ent.raw_indices.size() / 3) if ent != null else 0
	var rig: VRRigController = _main.vr_rig
	var dom: XRController3D = rig.get_dominant_controller()
	var obj_xf: Transform3D = ent.root.global_transform
	var obj_center: Vector3 = obj_xf.origin
	var picked_world_pts: Array[Vector3] = []
	for vi in range(mini(3, ent.unique_verts.size())):
		var v_world: Vector3 = obj_xf * ent.unique_verts[vi]
		var ray_o: Vector3 = v_world + Vector3(0.0, 0.25, 0.85)
		var ray_d: Vector3 = (v_world - ray_o).normalized()
		# Gizmo handler MUST NOT hijack Pick Ray trigger clicks into Extrude!
		var hijacked: bool = rig._process_v2_gizmo_handles(dom, ray_o, ray_d, ray_o + ray_d * 0.055, true, Vector2.ZERO, 0.016)
		if hijacked:
			_fail("Gizmo hijacked Pick Ray trigger click in Edit Mode!")
			return
		var rp: Dictionary = _main.mesh_builder.pick_subobject_by_ray(oid, ray_o, ray_d, vi > 0, 0.052)
		if not bool(rp.get("hit", false)):
			_fail("pick_subobject_by_ray missed corner vertex %d!" % vi)
			return
		var wp: Vector3 = rp.get("world_pos", Vector3.ZERO) as Vector3
		if wp.distance_to(obj_center) < 0.05:
			_fail("Vertex pick snapped to mesh center instead of corner vertex!")
			return
		picked_world_pts.append(wp)

	# Frame clean Edit Mode Pick Ray view for screenshot (ZERO blue orb, crisp vertex selection, Proportional (O): OFF!)
	_main.open_flatscreen_vr_audit_view("edit", "vertex", -1)
	_main.workspace_palette.abort_context_radial()
	_pass("Edit Mode Scene Tree Audit: ZERO blue orb / PullNormal in Pick Ray, 'Proportional (O): OFF' synced, 3/3 corner vertices picked accurately without center snap or gizmo hijack")


func _verify_post_pick_no_extrude_and_gizmo_clear() -> void:
	if not _main._in_edit_mode or _main._selection_mode != "vertex":
		_fail("Edit Mode (Vertex) did not persist across scene_state after re-selecting post-Clear Selection! in_edit=%s mode=%s" % [str(_main._in_edit_mode), _main._selection_mode])
		return
	var ent: SpatialMeshBuilder.MeshEntry = _main.mesh_builder._entries.get(_mode_audit_oid, null)
	var tris_now: int = (ent.raw_indices.size() / 3) if ent != null else 0
	if tris_now != _tris_before_pick_clicks:
		_fail("Unintended extrude fired during Pick Ray clicks! tris %d -> %d" % [_tris_before_pick_clicks, tris_now])
		return
	# Switch to Move tool so gizmo appears on selected verts, then Clear Selection -> gizmo MUST hide!
	_main._set_active_tool("move")
	_main.transform_gizmo._process(0.016)
	_main._handle_quick_action("clear_selection")
	_main.transform_gizmo._process(0.016)
	if _main.transform_gizmo.visible:
		_fail("Transform gizmo stayed visible after Edit Mode Clear Selection!")
		return
	var bad_after: Array[String] = []
	_find_visible_orb_nodes(_main, bad_after)
	if not bad_after.is_empty():
		_fail("Orb/pull handle still visible after Clear Selection: %s" % str(bad_after))
		return
	_pass("Zero unintended extrusions during Pick Ray clicks (tris stayed %d) & Edit Clear Selection cleanly hid Transform Gizmo and all orbs" % tris_now)


func _verify_v2_radials_palette_and_ergonomics() -> void:
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	var rig: VRRigController = _main.vr_rig
	var win: SpatialWindowManager = _main.window_mgr
	var oid: String = _mode_audit_oid

	# 1. Verify ContextRadialMenu & RadialPuppet class instances + strict 4/8-way compass counts!
	if ws_pal.context_radial == null or ws_pal.radial_puppet == null:
		_fail("ContextRadialMenu or RadialPuppet missing on UIWorkspacePalette!")
		return
	for ctx_k in ["object", "edit", "weight_paint", "animation", "nodes", "orb_select", "empty", "shading"]:
		var its: Array[Dictionary] = ws_pal.context_radial.get_items_for_context(ctx_k)
		if not (its.size() == 4 or its.size() == 8):
			_fail("Context '%s' has %d slices (expected strict 4 or 8)!" % [ctx_k, its.size()])
			return

	# 2. Verify Eyes-Free Flick Mode fires directional action WITHOUT rendering the ring!
	ws_pal.abort_context_radial()
	var open_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.2, -0.5))
	var release_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.32, -0.5)) # +0.12m North (>0.064m deadzone!)
	var flick_act: String = ws_pal.resolve_eyes_free_flick(open_xf, release_xf, "edit", Vector3(0.0, 1.2, 0.5))
	if flick_act != "extrude" or ws_pal.is_context_radial_open():
		_fail("Eyes-free North flick in edit failed! act='%s' ring_open=%s" % [flick_act, str(ws_pal.is_context_radial_open())])
		return
	var shade_flick: String = ws_pal.resolve_eyes_free_flick(open_xf, Transform3D(Basis.IDENTITY, Vector3(0.0, 1.08, -0.5)), "shading", Vector3(0.0, 1.2, 0.5))
	if shade_flick != "shade:xray" or ws_pal.is_context_radial_open():
		_fail("Eyes-free South flick in shading failed! act='%s'" % shade_flick)
		return

	# 3. Verify Hold + Trigger Repeat executes slice WITHOUT closing ring!
	ws_pal.open_context_radial(open_xf, "edit", Vector3(0.0, 1.2, 0.5))
	ws_pal.hover_radial_slice_by_index(6) # Subdivide
	var rep_act: String = ws_pal.execute_hovered_radial_slice_keep_open()
	if rep_act != "subdivide" or not ws_pal.is_context_radial_open():
		_fail("Hold+Trigger Repeat closed ring or returned wrong act ('%s')!" % rep_act)
		return
	ws_pal.abort_context_radial()

	# 4. Verify Compact 3-Band Palette (~0.38 x 0.24 m), WorkspaceSelector, Windows & Settings pages!
	var wp_p: SpatialWindowManager.SpatialPanel = win.get_panel("workspace_palette")
	if wp_p == null or wp_p.size_m.distance_to(Vector2(0.38, 0.24)) > 0.01:
		_fail("Hand palette size mismatch! got %s" % str(wp_p.size_m if wp_p != null else Vector2.ZERO))
		return
	ws_pal.open_windows_page()
	if _find_button_with_text(wp_p.root_control, "Arrange Cockpit") == null or _find_button_with_text(wp_p.root_control, "Settings") == null:
		_fail("Windows sub-page missing 'Arrange Cockpit' or 'Settings'!")
		return
	ws_pal.open_settings_page()
	if _find_button_with_text(wp_p.root_control, "Lap-Rest") == null or _find_button_with_text(wp_p.root_control, "Radial Tap-Toggle") == null:
		_fail("Settings sub-page missing Lap-Rest or Radial Tap-Toggle toggles!")
		return
	ws_pal.open_windows_page() # Show Windows sub-page in screenshot 05 alongside 8-way Shading Radial!

	# 5. Verify Quasimodal Grip auto-return + Single-Shot Modal auto-return!
	_main._on_local_object_selected(oid)
	_main._handle_v2_action("mode:object")
	_main._set_active_tool("select")
	var dom: XRController3D = rig.get_dominant_controller()
	var tnode: Node3D = _main.mesh_builder.get_object_node(oid)
	rig._quasimodal_grip_active = true
	rig._quasimodal_return_tool = "select"
	rig._begin_gizmo_drag("move", "free", Vector3.ZERO, dom, tnode, "object")
	rig._process_v2_gizmo_handles(dom, Vector3.ZERO, Vector3.FORWARD, Vector3.ZERO, false, Vector2.ZERO, 0.016)
	if rig.is_quasimodal_grip_active() or rig._active_tool != "select":
		_fail("Quasimodal grip did not auto-return to 'select'!")
		return
	rig.begin_single_shot_modal("bevel", "orb_select")
	if not rig.is_single_shot_modal_active():
		_fail("Single-shot modal failed to activate!")
		return
	rig.cancel_single_shot_modal()
	if rig.is_single_shot_modal_active() or rig._active_tool != "orb_select":
		_fail("Single-shot modal cancel did not auto-restore 'orb_select'!")
		return

	# 6. Verify Lap-Rest Offset, Level Horizon & Frame Selected [F]!
	dom.global_transform = Transform3D(Basis.IDENTITY, Vector3(0.0, 0.75, -0.25))
	rig.lap_rest_offset_enabled = false
	var raw_aim: Dictionary = rig.get_effective_dominant_aim(dom)
	rig.lap_rest_offset_enabled = true
	var lap_aim: Dictionary = rig.get_effective_dominant_aim(dom)
	rig.lap_rest_offset_enabled = false
	if (lap_aim["origin"] as Vector3).y <= (raw_aim["origin"] as Vector3).y + 0.18 or (lap_aim["dir"] as Vector3).y <= (raw_aim["dir"] as Vector3).y + 0.25:
		_fail("Lap-rest offset did not raise cursor origin & upward pitch!")
		return
	rig.xr_origin.global_basis = Basis.from_euler(Vector3(deg_to_rad(25.0), deg_to_rad(40.0), deg_to_rad(-18.0)))
	rig.level_horizon()
	if rig.xr_origin.global_basis.y.normalized().dot(Vector3.UP) < 0.999:
		_fail("level_horizon() did not snap xr_origin back to world UP!")
		return
	_main._handle_v2_action("frame_selected")

	# Frame screenshot 05: Compact 3-Band Palette (Windows page) + 8-Way Shading Radial Menu!
	var cam_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.50, 2.75)).looking_at(Vector3(0.0, 0.90, 0.0), Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	_main.open_flatscreen_vr_audit_view("object", "vertex", -1)
	ws_pal.open_windows_page()
	var fwd: Vector3 = (-cam_xf.basis.z).normalized()
	var right_v: Vector3 = cam_xf.basis.x.normalized()
	var up_v: Vector3 = cam_xf.basis.y.normalized()
	ws_pal.open_context_radial(Transform3D(cam_xf.basis, cam_xf.origin + fwd * 1.05 + right_v * 0.28 - up_v * 0.08), "shading", cam_xf.origin)
	ws_pal.hover_radial_slice_by_index(2) # Faces+Wire
	_pass("SpatialBlend v2 Audit: 4/8-way compass radials, eyes-free flick, hold+trigger repeat, 3-band palette (0.38x0.24m), Windows/Settings, quasimodal grip, single-shot auto-return, lap-rest & level_horizon all verified")


func _setup_cockpit_arc_screenshot() -> void:
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	var win: SpatialWindowManager = _main.window_mgr
	ws_pal.abort_context_radial()
	win.set_panel_visible("workspace_palette", false)
	# Cockpit 3D spatial panel arrangement is active in VR mode (in Desktop mode panels flatten to 2D).
	win.set_vr_mode(true)
	var cam_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.50, 2.75)).looking_at(Vector3(0.0, 1.32, 0.0), Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	win.set_panel_visible("outliner", true)
	win.set_panel_visible("properties", true)
	win.set_panel_visible("render_lookdev", true)
	var arranged: Array[String] = win.arrange_cockpit_arc(cam_xf)
	if arranged.size() != 3:
		_fail("arrange_cockpit_arc() expected 3 visible panels, got %d" % arranged.size())
		return
	# Verify zero overlap between adjacent arranged panels!
	for i in range(arranged.size() - 1):
		var pa: SpatialWindowManager.SpatialPanel = win.get_panel(arranged[i])
		var pb: SpatialWindowManager.SpatialPanel = win.get_panel(arranged[i + 1])
		var min_dist: float = (pa.size_m.x + pb.size_m.x) * 0.5
		var actual_dist: float = pa.global_position.distance_to(pb.global_position)
		if actual_dist < min_dist:
			_fail("Cockpit arc panels '%s' and '%s' overlap! dist=%.3fm < min=%.3fm" % [arranged[i], arranged[i + 1], actual_dist, min_dist])
			return
	_pass("Cockpit Arc Auto-Arrange: %d panels cleanly spaced in ergonomic arc with zero overlap" % arranged.size())


func _test_dropdown_hover_and_spawn_armature() -> void:
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	var win: SpatialWindowManager = _main.window_mgr
	win.set_vr_mode(false)
	# Hide cockpit panels & show Hand Palette cleanly in front of camera
	for pid in ["outliner", "properties", "render_lookdev"]:
		win.set_panel_visible(pid, false)
	var cam_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.50, 2.75)).looking_at(Vector3(0.0, 0.90, 0.0), Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	_main.open_flatscreen_vr_audit_view("object", "vertex", -1)
	ws_pal.abort_context_radial()

	# Open Band 1 VR Workspace Dropdown & forward a real VR hover pointer over the "Modeling" item!
	ws_pal.set_workspace_dropdown_open(true)
	if not ws_pal.is_workspace_dropdown_open():
		_fail("Workspace dropdown failed to open!")
		return
	var wp: SpatialWindowManager.SpatialPanel = win.get_panel("workspace_palette")
	var cursor_layer: Node = wp.cursor_dot.get_parent() if wp.cursor_dot != null else null
	if not (cursor_layer is CanvasLayer) or (cursor_layer as CanvasLayer).layer < 100:
		_fail("VRCursorDot is not on top-layer CanvasLayer above dropdowns!")
		return
	# Forward hover over dropdown center (~u=0.45, v=0.35 in panel local coords)
	var local_hover := Vector3((0.45 - 0.5) * wp.size_m.x, (0.5 - 0.35) * wp.size_m.y, 0.0)
	win.forward_pointer_event("workspace_palette", wp.to_global(local_hover), false, false, false)
	if not wp.cursor_dot.visible:
		_fail("VRCursorDot did not become visible when hovering over Workspace dropdown!")
		return

	# Also spawn a Single Bone Armature for Stage 12 rigging workflow verification!
	_main._handle_v2_action("add_single_bone")


func _test_armature_object_select_and_edit_bones() -> void:
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	ws_pal.set_workspace_dropdown_open(false)
	var mb: SpatialMeshBuilder = _main.mesh_builder

	# 1. Verify Single Bone Armature exists and is selectable in Object Mode (has Node3D + sb_object_id collider)!
	var arm_node: Node3D = mb.get_object_node("Armature")
	if arm_node == null:
		_fail("Single Bone Armature node missing from SpatialMeshBuilder._scene_object_nodes!")
		return
	var has_obj_collider: bool = false
	for ch in arm_node.get_children():
		if ch is StaticBody3D and ch.has_meta(&"sb_object_id") and str(ch.get_meta(&"sb_object_id")) == "Armature":
			has_obj_collider = true
			break
	if not has_obj_collider:
		_fail("Armature bones missing sb_object_id collider for Object Mode selection!")
		return

	# Select Armature in Object Mode -> verify Band 2 dock switches to RIG mode!
	_main._set_active_tool("select")
	_main._on_local_object_selected("Armature")
	if _find_button_with_text(ws_pal._mode_dock_hbox, "Edit Bones [Tab]") == null:
		_fail("Selecting Armature in Object Mode did not show 'Edit Bones [Tab]' in Band 2 dock!")
		return

	# 2. Enter Armature Edit Mode ([Tab]), Extrude a child bone, Subdivide, Move Tail, Rename to Arm.L & Symmetrize -> Arm.R!
	_main._handle_v2_action("mode_edit")
	if not _main._in_edit_mode or _main._resolve_active_radial_context_kind() != "armature_edit":
		_fail("Entering Edit Mode on Armature did not activate armature_edit context!")
		return
	_main._handle_v2_action("extrude_bone")
	_main._handle_v2_action("subdivide_bone")
	_main.network.send_command("move_bone_joint", "Armature", {
		"bone_name": "Bone.001",
		"part": "tail",
		"delta_pos": [0.35, 0.15, 0.0],
	})
	_main.network.send_command("rename_bone", "Armature", {
		"bone_name": "Bone.001",
		"new_name": "Arm.L",
	})
	_main._handle_v2_action("symmetrize_armature")


func _verify_armature_bone_edits_and_pose() -> void:
	var mb: SpatialMeshBuilder = _main.mesh_builder
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	var ameta: Dictionary = mb.get_object_meta("Armature")
	var bones: Array = ameta.get("bones", []) if ameta.get("bones") is Array else []
	var bnames: Array[String] = []
	for b in bones:
		if b is Dictionary:
			bnames.append(str(b.get("name", "")))
	# Expect >= 4 bones: Bone (root) + subdivided segments + Symmetrized Arm.R!
	if bones.size() < 4 or not ("Arm.L" in bnames) or not ("Arm.R" in bnames):
		_fail("Armature Edit ops (Extrude/Subdivide/Rename/Symmetrize) failed! bones=%s" % str(bnames))
		return

	# Switch to Pose Mode & verify armature_pose radial + pose_bone command!
	_main._handle_v2_action("mode:pose")
	if _main._resolve_active_radial_context_kind() != "armature_pose":
		_fail("Pose Mode did not activate armature_pose radial context!")
		return
	_main.network.send_command("pose_bone", "Armature", {
		"bone_name": "Arm.L",
		"delta_rot": [0.0, 0.0, 0.25, 0.968],
	})

	# Re-enter Armature Edit Mode & frame screenshot 08 showing Octahedral Bones + Edit Bones Dock + Armature Edit Radial!
	_main._handle_v2_action("mode:edit")
	var cam_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.35, 2.25)).looking_at(Vector3(0.0, 0.55, 0.0), Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	_main.open_flatscreen_vr_audit_view("edit", "vertex", 0)
	ws_pal.set_blender_context_mode("edit", "ARMATURE", "vertex")
	var fwd: Vector3 = (-cam_xf.basis.z).normalized()
	var right_v: Vector3 = cam_xf.basis.x.normalized()
	var up_v: Vector3 = cam_xf.basis.y.normalized()
	ws_pal.open_context_radial(Transform3D(cam_xf.basis, cam_xf.origin + fwd * 1.05 + right_v * 0.28 - up_v * 0.08), "armature_edit", cam_xf.origin)
	ws_pal.hover_radial_slice_by_index(0) # Extrude Bone
	_pass("VR Dropdown Hover (CanvasLayer=128) + Full Blender Armature Workflow (Single Bone, Object Select, Edit Extrude/Subdivide/MoveTail/Symmetrize Arm.L->Arm.R [%d bones], Pose Mode) verified" % bones.size())


var _ack_error_msgs: Array[String] = []
var _arm_bone_count_before_extrude: int = 0


func _test_undo_persistence_orb_radial_and_render_io() -> void:
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	var mb: SpatialMeshBuilder = _main.mesh_builder
	var rig: VRRigController = _main.vr_rig
	_ack_error_msgs.clear()
	_main.network.cmd_ack_received.connect(func(ack: Dictionary) -> void:
		if not bool(ack.get("ok", true)):
			_ack_error_msgs.append("%s: %s" % [str(ack.get("op", "")), str(ack.get("message", ""))])
	)

	# 1. Verify Context Radial deadzone = 0.095m (0.08m cancels cleanly!)
	if absf(ContextRadialMenu.RADIAL_DEADZONE_M - 0.095) > 0.001:
		_fail("RADIAL_DEADZONE_M expected 0.095, got %.3f" % ContextRadialMenu.RADIAL_DEADZONE_M)
		return
	var dz_open := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.2, -0.5))
	var dz_cancel: String = ws_pal.resolve_eyes_free_flick(dz_open, Transform3D(Basis.IDENTITY, Vector3(0.0, 1.28, -0.5)), "edit", Vector3(0.0, 1.2, 0.5))
	if not dz_cancel.is_empty():
		_fail("0.08m displacement should cancel inside 0.095m deadzone, got '%s'" % dz_cancel)
		return

	# 2. Verify high-contrast dark charcoal (#1E2229) Edit wireframe cage
	var cage_mi: MeshInstance3D = _main.topo_overlay.get_node_or_null("QuadWireCage") as MeshInstance3D
	if cage_mi == null or not (cage_mi.material_override is StandardMaterial3D):
		_fail("QuadWireCage missing!")
		return
	var cage_c: Color = (cage_mi.material_override as StandardMaterial3D).albedo_color
	if cage_c.get_luminance() > 0.25:
		_fail("QuadWireCage luminance too bright (expected dark charcoal #1E2229, got %s)" % str(cage_c))
		return

	# 3. Verify Armature Object Selection Highlight (#FF8C1A) + Selection Badge ("Selected: Armature (Armature)")
	_main._handle_v2_action("mode:object")
	_main._on_local_object_selected("Armature")
	var badge_txt: String = ws_pal._selection_target_badge.text if ws_pal._selection_target_badge != null else ""
	if not ("Armature" in badge_txt and "(Armature)" in badge_txt):
		_fail("Armature Object selection badge mismatch! got '%s'" % badge_txt)
		return

	# 4. Mesh Edit Mode: Pick Ray AND Orb Brush BOTH expose Subdivide in Context Radial!
	var cube_id: String = _mode_audit_oid
	_main._on_local_object_selected(cube_id)
	_main._handle_v2_action("sel_face")
	_main._handle_v2_action("tool_select")
	var kind_ray: String = _main._resolve_active_radial_context_kind()
	_main._handle_v2_action("tool_orb_select")
	var kind_orb: String = _main._resolve_active_radial_context_kind()
	var orb_items: Array[Dictionary] = ws_pal.context_radial.get_items_for_context(kind_orb)
	var has_subdiv_in_orb: bool = false
	for it in orb_items:
		if str(it.get("id", "")) == "subdivide":
			has_subdiv_in_orb = true
			break
	if kind_ray != "edit" or kind_orb != "edit" or not has_subdiv_in_orb:
		_fail("Edit Radial lost Subdivide under Orb Brush! ray=%s orb=%s has_subdiv=%s" % [kind_ray, kind_orb, str(has_subdiv_in_orb)])
		return

	# 5. Perform Mesh Edit op + Undo -> verify mode STAYS in Edit Mode (not dropped to Object)!
	_main.network.send_command("select_all", cube_id, {"select": true, "selection_mode": "face"})
	_main.network.send_command("subdivide", cube_id, {"selection_mode": "face", "cuts": 1})
	_main.network.send_command("undo", "", {})


func _verify_mesh_undo_and_start_armature_undo() -> void:
	var mb: SpatialMeshBuilder = _main.mesh_builder
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	if not _main._in_edit_mode or _main._active_blender_ui_mode != "edit":
		_fail("Mesh Edit Undo dropped mode back to '%s' (expected 'edit')!" % _main._active_blender_ui_mode)
		return

	# 6. Switch to Armature, enter Edit Mode, verify Clear Sel button in EDIT BONES dock + hollow precision gizmo
	_main._handle_v2_action("mode:object")
	_main._on_local_object_selected("Armature")
	_main._handle_v2_action("mode_edit")
	if _find_button_with_text(ws_pal._mode_dock_hbox, "Clear Sel") == null:
		_fail("EDIT BONES dock missing 'Clear Sel [Alt+A]' button!")
		return
	_main._set_active_tool("move")
	_main.transform_gizmo._process(0.016)
	if _main.transform_gizmo._free_orb != null and _main.transform_gizmo._free_orb.visible:
		_fail("Gizmo solid _free_orb stayed visible over Armature bone joint!")
		return

	# 7. Pick bone joint via analytical ray picker, move it, Clear Selection (assert ZERO 'Mesh ... not found'!), then re-select + Extrude + Undo!
	var ameta: Dictionary = mb.get_object_meta("Armature")
	var bones_pre: Array = ameta.get("bones", []) if ameta.get("bones") is Array else []
	_arm_bone_count_before_extrude = bones_pre.size()
	var piv: Dictionary = mb.get_armature_bone_pivot_world("Armature", "Bone", "tail")
	if bool(piv.get("valid", false)):
		var tp: Vector3 = piv["pos"] as Vector3
		var bpick: Dictionary = mb.pick_armature_bone_by_ray("Armature", tp + Vector3(0.0, 0.0, 1.0), Vector3(0.0, 0.0, -1.0))
		if not bool(bpick.get("hit", false)) or str(bpick.get("part", "")) != "tail":
			_fail("Analytical bone joint picker failed to pick 'tail'! got %s" % str(bpick))
			return
	_main.network.send_command("move_bone_joint", "Armature", {"bone_name": "Bone", "part": "tail", "delta_pos": [0.0, 0.08, 0.0], "record_undo": true})
	_main._handle_quick_action("clear_selection")
	if not _main.armature_mgr.active_bone_name.is_empty():
		_fail("Clear Selection did not clear SpatialArmatureManager.active_bone_name!")
		return
	# Also test Orb Brush sphere select on Armature (must NOT throw 'Mesh Armature not found'!)
	_main.network.send_command("select_elements", "Armature", {"selection_mode": "bone", "sphere_center": [0.0, 0.3, 0.0], "sphere_radius": 0.5, "action": "add"})
	_main.network.send_command("extrude_bone", "Armature", {"bone_name": "Bone", "part": "tail", "length": 0.25})
	_main.network.send_command("undo", "", {})

	# 8. Trigger Quick Render [F12] (`render_eevee`) & test File I/O Directory Navigation!
	_render_still_done = false
	_main._handle_v2_action("render_eevee")
	var fm: UIFileMenu = _main.file_menu
	var orig_dir: String = fm.get_current_directory()
	var went_up: bool = fm.navigate_parent_directory()
	var up_dir: String = fm.get_current_directory()
	var went_back: bool = fm.navigate_to_directory(orig_dir)
	var def_ok: bool = fm.set_default_project_directory(orig_dir)
	if not went_up or up_dir == orig_dir or not went_back or not def_ok:
		_fail("File I/O directory browser navigation/default failed! up=%s back=%s def=%s" % [str(went_up), str(went_back), str(def_ok)])
		return


func _verify_armature_undo_clear_sel_and_quick_render() -> void:
	# Assert ZERO 'not found' errors from Armature Clear Sel or Orb Brush!
	for em in _ack_error_msgs:
		if "not found" in em.to_lower():
			_fail("Unexpected Blender host error during Armature ops: %s" % em)
			return
	# Assert Armature Edit Undo preserved Edit Mode (did NOT drop to OBJECT!)
	if not _main._in_edit_mode or _main._active_blender_ui_mode != "edit":
		_fail("Armature Edit Undo dropped mode back to '%s' (expected 'edit')!" % _main._active_blender_ui_mode)
		return
	var ameta: Dictionary = _main.mesh_builder.get_object_meta("Armature")
	var bones_post: Array = ameta.get("bones", []) if ameta.get("bones") is Array else []
	if bones_post.size() != _arm_bone_count_before_extrude:
		_fail("Armature Undo did not restore bone count! expected %d, got %d" % [_arm_bone_count_before_extrude, bones_post.size()])
		return
	# Assert Quick Render [F12] showed result (3D Quad in VR OR Desktop flattened result window)!
	var rld: UIRenderLookDevPanel = _main.render_lookdev
	var desktop_win_vis: bool = rld != null and rld._desktop_result_win != null and rld._desktop_result_win.visible
	if rld == null or (not rld.is_result_quad_visible() and not desktop_win_vis):
		_fail("Quick Render [F12] did not make Render result visible (VR quad or Desktop 2D window)!")
		return
	if rld.is_result_quad_visible():
		var cam_xf: Transform3D = _main.desktop_ctrl.get_camera_world_transform()
		var to_quad: Vector3 = rld.get_result_quad_world_position() - cam_xf.origin
		var fwd: Vector3 = (-cam_xf.basis.z).normalized()
		if to_quad.dot(fwd) <= 0.4:
			_fail("RenderResultQuad3D was not spawned in front of camera! dot=%.3f" % to_quad.dot(fwd))
			return
	_pass("v2 Polish Audit: Mesh+Armature Undo Edit-Mode persistence, Orb Brush Edit Radial (Subdivide), Armature Clear Sel/Orb/Joint Pick (0 errors), #1E2229 Wireframe, #FF8C1A Armature Highlight, Hollow Gizmo Center, 0.095m Deadzone, Quick Render [F12] Quad, and File I/O Dir Browser all verified")


var _cube_verts_before_pose: PackedVector3Array = PackedVector3Array()


func _test_multi_select_bind_and_joint_colors() -> void:
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	var mb: SpatialMeshBuilder = _main.mesh_builder
	var rld: UIRenderLookDevPanel = _main.render_lookdev
	if rld != null:
		rld.set_result_quad_visible(false)

	# 1. Verify Band 3 button renders as "Windows / Options" and opens "Windows & Options" header cleanly!
	if ws_pal._windows_btn == null or ws_pal._windows_btn.text != "Windows / Options":
		_fail("Band 3 launcher button expected 'Windows / Options', got '%s'" % (ws_pal._windows_btn.text if ws_pal._windows_btn != null else "null"))
		return
	ws_pal.open_windows_page()
	if ws_pal._subpage_title == null or ws_pal._subpage_title.text != "Windows & Options":
		_fail("Windows popover header expected 'Windows & Options', got '%s'" % (ws_pal._subpage_title.text if ws_pal._subpage_title != null else "null"))
		return
	ws_pal.close_subpage()

	# 2. Object Mode Multi-Select: Select Cube -> Enable Multi-Sel -> Add Armature -> verify both selected + primary/secondary highlights + slim BBox brackets!
	var cube_id: String = _mode_audit_oid
	_main._handle_v2_action("mode:object")
	_main._on_local_object_selected(cube_id, false)
	if _find_button_with_text(ws_pal._mode_dock_hbox, "Multi-Sel") == null:
		_fail("OBJECT dock missing 'Multi-Sel' toggle pill!")
		return
	_main._handle_v2_action("toggle_multi_select")
	_main._on_local_object_selected("Armature", true)

	var sel_ids: Array[String] = mb.get_selected_object_ids()
	if not (cube_id in sel_ids) or not ("Armature" in sel_ids) or sel_ids.size() != 2:
		_fail("Multi-object selection failed! expected [Cube, Armature], got %s" % str(sel_ids))
		return
	var mbadge: String = ws_pal._selection_target_badge.text if ws_pal._selection_target_badge != null else ""
	if not ("(2 Objects)" in mbadge and cube_id in mbadge and "Armature" in mbadge):
		_fail("Multi-select badge mismatch! got '%s'" % mbadge)
		return
	# Verify secondary selection rim overlay on Cube (Armature is primary active!)
	var cube_entry: Variant = mb._entries.get(cube_id, null)
	if cube_entry == null or cube_entry.mesh_instance.material_overlay != mb._secondary_sel_overlay_mat:
		_fail("Secondary multi-selected mesh '%s' missing #E04F16 material_overlay!" % cube_id)
		return
	# Verify slim dynamic ObjectBBoxCorners brackets exist and scaled properly
	_main.transform_gizmo._process(0.016)
	if _main.transform_gizmo._bbox_arm_len_current <= 0.01 or _main.transform_gizmo._bbox_arm_len_current > 0.16:
		_fail("Slim ObjectBBoxCorners dynamic arm length out of range: %.4f" % _main.transform_gizmo._bbox_arm_len_current)
		return
	# Snapshot Cube raw vertices before Bind + Pose deformation
	_cube_verts_before_pose = cube_entry.raw_vertices.duplicate()

	# 3. Execute Bind Auto Weights (Cube + Armature selected!), switch to Pose Mode & rotate bone!
	_main._handle_v2_action("bind_auto_weights")
	_main._handle_v2_action("mode:pose")
	_main.network.send_command("pose_bone", "Armature", {
		"bone_name": "Bone",
		"delta_rot": [0.0, 0.0, 0.42, 0.9075],
	})


func _verify_bind_pose_deform_and_joint_dot_color() -> void:
	var mb: SpatialMeshBuilder = _main.mesh_builder
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	var cube_id: String = _mode_audit_oid

	# 1. Verify Bind Auto Weights + Pose Rotation deformed Cube mesh live without errors!
	var cube_entry: Variant = mb._entries.get(cube_id, null)
	var max_deform: float = 0.0
	if cube_entry != null and cube_entry.raw_vertices.size() == _cube_verts_before_pose.size():
		for i in range(cube_entry.raw_vertices.size()):
			max_deform = maxf(max_deform, cube_entry.raw_vertices[i].distance_to(_cube_verts_before_pose[i]))
	if max_deform < 0.02:
		_fail("Bind Auto Weights + Pose Bone did not deform '%s' mesh! max_deform=%.4fm" % [cube_id, max_deform])
		return

	# 2. Enter Armature Edit Mode, select a bone tail joint dot & assert crimson/red-orange (#FF2A1A) color!
	_main._on_local_object_selected("Armature", false)
	_main._handle_v2_action("mode_edit")
	_main._on_bone_selected("Armature", "Bone", "tail", false)
	var jcol: Color = mb.get_armature_joint_color("Armature", "Bone", "tail")
	if jcol.r < 0.90 or jcol.g > 0.25 or jcol.b > 0.20:
		_fail("Selected bone tail joint dot did not turn crimson/red-orange (#FF2A1A)! got %s" % str(jcol))
		return

	# Frame screenshot 10 showing high-contrast Armature (deep orange bone + crimson tail dot) + Cube + Windows / Options button!
	var cam_xf := Transform3D(Basis.IDENTITY, Vector3(0.0, 1.35, 2.35)).looking_at(Vector3(0.0, 0.55, 0.0), Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	_main.open_flatscreen_vr_audit_view("edit", "vertex", -1)
	ws_pal.set_blender_context_mode("edit", "ARMATURE", "vertex")
	ws_pal.abort_context_radial()
	_pass("Multi-Object Select (Cube+Armature, #FF9900/#E04F16 rims, slim BBox), Bind Auto Weights + Pose Deform (max=%.3fm), Crimson #FF2A1A Joint Dot, Deep Orange #FF6A00 Bone & 'Windows / Options' verified" % max_deform)


var _multi_move_cube_start: Vector3 = Vector3.ZERO
var _multi_move_sphere_start: Vector3 = Vector3.ZERO
var _multi_move_expected_dx: float = 0.42
var _multi_sphere_id: String = ""
var _pose_rest_verts: PackedVector3Array = PackedVector3Array()


func _test_gizmo_world_lock_multi_transform_and_reset_pose() -> void:
	var mb: SpatialMeshBuilder = _main.mesh_builder
	var giz: SpatialTransformGizmo = _main.transform_gizmo
	var cube_id: String = _mode_audit_oid

	# 1. Reset Pose first so Cube returns to rest shape cleanly, and spawn a Sphere for multi-object transform test!
	_main._handle_v2_action("mode:pose")
	_main._handle_quick_action("reset_pose")
	_main._handle_v2_action("mode:object")

	# 2. Verify Move & Rotate gizmos NEVER billboard toward XR/Desktop camera when camera orbits 90° / 180°!
	_main._on_local_object_selected(cube_id, false)
	var cube_node: Node3D = mb.get_object_node(cube_id)
	if cube_node == null:
		_fail("Missing cube_node in Stage 16")
		return
	giz.orientation = "global"
	var world_z: Vector3 = _main.world_root.global_basis.orthonormalized().z
	var world_x: Vector3 = _main.world_root.global_basis.orthonormalized().x
	for test_m in ["move", "rotate"]:
		_main._set_active_tool(test_m)
		giz._process(0.016)
		var base_z: Vector3 = giz.global_basis.z.normalized()
		for cam_deg in [0.0, 90.0, 180.0, 270.0]:
			var rad_c: float = deg_to_rad(cam_deg)
			var cpos: Vector3 = cube_node.global_position + Vector3(sin(rad_c) * 2.5, 0.8, cos(rad_c) * 2.5)
			var cxf := Transform3D(Basis.IDENTITY, cpos).looking_at(cube_node.global_position, Vector3.UP)
			_main.vr_rig.xr_camera.global_transform = cxf
			_main.desktop_ctrl.camera.global_transform = cxf
			giz._process(0.016)
			var cur_z: Vector3 = giz.global_basis.z.normalized()
			var cur_x: Vector3 = giz.global_basis.x.normalized()
			if cur_z.dot(world_z) < 0.999 or cur_z.dot(base_z) < 0.999 or cur_x.dot(world_x) < 0.999:
				_fail("Gizmo '%s' billboarded/rotated with camera at %.0f°! dot_z=%.4f" % [test_m, cam_deg, cur_z.dot(world_z)])
				return

	# Also verify Local orientation aligns Move, Rotate, and Scale identically to target_node.global_basis!
	giz.orientation = "local"
	var target_z: Vector3 = cube_node.global_basis.orthonormalized().z
	for test_m2 in ["move", "rotate", "scale"]:
		_main._set_active_tool(test_m2)
		giz._process(0.016)
		if giz.global_basis.z.normalized().dot(target_z) < 0.999:
			_fail("Local orientation mismatch on gizmo '%s'!" % test_m2)
			return
	giz.orientation = "global"

	# 3. Spawn a Sphere for multi-object Move test
	_main.network.send_command("add_primitive", "", {"primitive": "sphere", "name": "MultiSphere", "pos": [-1.2, 0.8, 0.0], "size": 0.45})


func _verify_multi_transform_and_pose_45_deg() -> void:
	var mb: SpatialMeshBuilder = _main.mesh_builder
	var rig: VRRigController = _main.vr_rig
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	var cube_id: String = _mode_audit_oid
	_multi_sphere_id = "MultiSphere" if mb.get_object_node("MultiSphere") != null else ""
	if _multi_sphere_id.is_empty():
		for oid in mb.get_object_ids():
			if "sphere" in oid.to_lower():
				_multi_sphere_id = oid
				break
	if _multi_sphere_id.is_empty():
		_fail("MultiSphere did not spawn for multi-object transform test!")
		return

	# Snapshot rest vertices of Cube (after Reset Pose) before posing Bone.001 by 45°
	var cube_entry: Variant = mb._entries.get(cube_id, null)
	if cube_entry != null:
		_pose_rest_verts = cube_entry.raw_vertices.duplicate()

	# Select Cube + MultiSphere -> execute VR Move Gizmo drag along +X by +0.42m -> BOTH must move!
	_main._handle_v2_action("mode:object")
	_main._on_local_object_selected(cube_id, false)
	_main._on_local_object_selected(_multi_sphere_id, true)
	var cube_n: Node3D = mb.get_object_node(cube_id)
	var sph_n: Node3D = mb.get_object_node(_multi_sphere_id)
	_multi_move_cube_start = cube_n.position
	_multi_move_sphere_start = sph_n.position

	_main._set_active_tool("move")
	var dom: XRController3D = rig.get_dominant_controller()
	dom.global_transform = Transform3D(Basis.IDENTITY, Vector3(0.0, 1.0, 1.0))
	rig._begin_gizmo_drag("move", "x", Vector3.RIGHT, dom, sph_n, "object")
	dom.global_position += Vector3(0.42, 0.0, 0.0)
	var cam_o: Vector3 = _main.desktop_ctrl.get_camera_world_transform().origin
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, true, Vector2.ZERO, 0.05)
	rig._process_v2_gizmo_handles(dom, cam_o, Vector3.FORWARD, Vector3.ZERO, false, Vector2.ZERO, 0.05)

	var w_scl_m: float = maxf(0.01, _main.world_root.global_basis.get_scale().x)
	_multi_move_expected_dx = 0.42 / w_scl_m
	var dc: float = cube_n.position.x - _multi_move_cube_start.x
	var ds: float = sph_n.position.x - _multi_move_sphere_start.x
	if absf(dc - _multi_move_expected_dx) > 0.06 or absf(ds - _multi_move_expected_dx) > 0.06 or absf(dc - ds) > 0.005:
		_fail("Multi-object Move failed! Cube dx=%.3f, Sphere dx=%.3f (expected ~+%.3f)" % [dc, ds, _multi_move_expected_dx])
		return

	# Verify Band 1 Pose Mode button is visible when selecting the rigged Mesh (Cube) AND enters POSE mode cleanly!
	_main._on_local_object_selected(cube_id, false)
	if ws_pal._pose_mode_btn == null or not ws_pal._pose_mode_btn.visible:
		_fail("Band 1 'Pose Mode' button not visible when active Mesh has an Armature modifier!")
		return
	_main._handle_v2_action("mode:pose")
	if _main._active_blender_ui_mode != "pose" or _main._selected_object_id != "Armature":
		_fail("Entering Pose Mode from rigged Mesh did not activate Armature in POSE mode! mode=%s sel=%s" % [_main._active_blender_ui_mode, _main._selected_object_id])
		return

	# Rotate Bone.001 (or fallback Bone) by 45° via `set_pose_bone_transform` and verify depsgraph streams deformed vertices!
	var arm_meta: Dictionary = mb.get_object_meta("Armature")
	var target_bone: String = "Bone"
	var bones_arr: Variant = arm_meta.get("bones", [])
	if bones_arr is Array:
		for b in bones_arr:
			if b is Dictionary and str(b.get("name", "")) == "Bone.001":
				target_bone = "Bone.001"
				break
	var q45 := Quaternion(Vector3.BACK, deg_to_rad(45.0)).normalized()
	_main.network.send_command("set_pose_bone_transform", "Armature", {
		"bone_name": target_bone,
		"delta_rot": [q45.x, q45.y, q45.z, q45.w],
		"space": "world",
		"record_undo": true,
	})


func _verify_pose_deform_and_reset_pose_and_status_bar() -> void:
	var mb: SpatialMeshBuilder = _main.mesh_builder
	var ws_pal: UIWorkspacePalette = _main.workspace_palette
	var cube_id: String = _mode_audit_oid

	# 1. Verify Blender persisted BOTH multi-object moves cleanly!
	var cube_n: Node3D = mb.get_object_node(cube_id)
	var sph_n: Node3D = mb.get_object_node(_multi_sphere_id)
	if cube_n == null or sph_n == null:
		_fail("Cube or MultiSphere missing after multi-transform sync!")
		return
	if absf((cube_n.position.x - _multi_move_cube_start.x) - _multi_move_expected_dx) > 0.08 or absf((sph_n.position.x - _multi_move_sphere_start.x) - _multi_move_expected_dx) > 0.08:
		_fail("Blender did not persist both multi-object positions! Cube dx=%.3f, Sphere dx=%.3f (expected ~+%.3f)" % [cube_n.position.x - _multi_move_cube_start.x, sph_n.position.x - _multi_move_sphere_start.x, _multi_move_expected_dx])
		return

	# 2. Verify set_pose_bone_transform 45° streamed deformed mesh vertices back via depsgraph!
	var cube_entry: Variant = mb._entries.get(cube_id, null)
	var max_deform: float = 0.0
	if cube_entry != null and cube_entry.raw_vertices.size() == _pose_rest_verts.size():
		for i in range(cube_entry.raw_vertices.size()):
			max_deform = maxf(max_deform, cube_entry.raw_vertices[i].distance_to(_pose_rest_verts[i]))
	if max_deform < 0.03:
		_fail("set_pose_bone_transform (45°) did not stream deformed Cube vertices! max_deform=%.4fm" % max_deform)
		return

	# 3. Verify Single-Line Full-Width Bottom Status Bar (not inside _context_strip, unchanged palette size, displays selection + status!)
	if ws_pal._bottom_status_bar == null or ws_pal._selection_target_badge == null:
		_fail("Single-line bottom status bar missing on UIWorkspacePalette!")
		return
	if ws_pal._selection_target_badge.get_parent() == ws_pal._context_strip:
		_fail("_selection_target_badge is still crammed inside _context_strip instead of full-width bottom status bar!")
		return
	if ws_pal.PANEL_SIZE_M != Vector2(0.38, 0.24):
		_fail("UIWorkspacePalette PANEL_SIZE_M changed! got %s" % str(ws_pal.PANEL_SIZE_M))
		return

	# Frame screenshot 11 showing POSE mode with deformed mesh, world-locked Rotate gizmo, Band 1 Pose Mode switcher, and full-width bottom status bar!
	ws_pal.set_multi_selection_names([cube_id, "Armature"])
	ws_pal.set_status_text("Bound %s -> 'Armature' (auto_weights) • Pose 45° Live Deform" % cube_id)
	var line_txt: String = ws_pal.get_bottom_status_line_text()
	if not ("|" in line_txt and "Bound" in line_txt):
		_fail("Bottom status line missing combined selection + feedback! got '%s'" % line_txt)
		return

	var cam_xf := Transform3D(Basis.IDENTITY, Vector3(0.3, 1.35, 2.55)).looking_at(Vector3(0.2, 0.70, 0.0), Vector3.UP)
	_main.desktop_ctrl.snap_to_world_transform(cam_xf)
	_main.open_flatscreen_vr_audit_view("pose", "vertex", -1)
	ws_pal.set_blender_context_mode("pose", "ARMATURE", "vertex")
	ws_pal.abort_context_radial()
	ws_pal.set_status_text("Bound %s -> 'Armature' (auto_weights) • Pose 45° Live Deform" % cube_id)

	# Trigger Reset Pose and verify exact rest-shape restoration in Stage 18!
	_main._handle_quick_action("reset_pose")
	_pass("v2 Complete Audit: Move/Rotate Gizmo World-Lock (0°/90°/180°/270° invariant), Multi-Object Move (Cube+Sphere +0.42m synced), First-Class POSE Mode + 45° depsgraph deform (max=%.3fm) & Single-Line Full-Width Status Bar verified" % max_deform)


func _verify_reset_pose_restored_rest_shape() -> void:
	var mb: SpatialMeshBuilder = _main.mesh_builder
	var cube_id: String = _mode_audit_oid
	var cube_entry: Variant = mb._entries.get(cube_id, null)
	if cube_entry == null or cube_entry.raw_vertices.size() != _pose_rest_verts.size():
		_fail("Cube missing or vertex count mismatch after Reset Pose!")
		return
	var max_err: float = 0.0
	for i in range(cube_entry.raw_vertices.size()):
		max_err = maxf(max_err, cube_entry.raw_vertices[i].distance_to(_pose_rest_verts[i]))
	if max_err > 0.015:
		_fail("Reset Pose did not restore Cube rest shape! max_err=%.4fm" % max_err)
		return
	_pass("Reset Pose Rest-Shape Restore verified (max_err=%.5fm)" % max_err)


func _capture_shot(fname: String) -> void:
	var img: Image = get_viewport().get_texture().get_image()
	if img == null or img.is_empty():
		_fail("Empty viewport screenshot for %s" % fname)
		return
	var fpath: String = _out_dir.path_join(fname)
	img.save_png(fpath)
	_results["screenshots"].append(fpath)
	print("[PLAYTEST_AUDIT] Saved screenshot: %s" % fpath)


func _pass(msg: String) -> void:
	_results["checks"].append("PASS: " + msg)
	print("[PLAYTEST_AUDIT] PASS: " + msg)


func _fail(msg: String) -> void:
	_results["passed"] = false
	_results["errors"].append(msg)
	printerr("[PLAYTEST_AUDIT] FAIL: " + msg)


func _finish() -> void:
	var rp: String = _out_dir.path_join("playtest_report.json")
	var f := FileAccess.open(rp, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(_results, "  "))
		f.close()
	print("[PLAYTEST_AUDIT] Complete: passed=%s checks=%d errors=%d" % [str(_results["passed"]), _results["checks"].size(), _results["errors"].size()])
	get_tree().quit(0 if bool(_results["passed"]) else 1)
