class_name VRRigController
extends Node3D

## SpatialBlend v2 — OpenXR VR Rig Controller.
##
## Covers all spatial workflows:
##   - Swappable Left/Right Handedness & Open/Close 3-Band Hand Palette
##   - Object / Vertex / Edge / Face selection + Quasimodal Grip Free Transform
##   - Single-Shot Modal Auto-Return for Extrude / Inset / Bevel from ContextRadialMenu
##   - Lap-Rest Controller Aim Offset, Level Horizon & Frame Selected [F]
##   - Proportional Editing 3D falloff sphere (resized via thumbstick)
##   - 3D Mid-Air Curve/Tube drawing (`curve_draw`) with live 3D ribbon preview
##   - 6-DoF Volumetric Sculpting (`sculpt`) with live 3D brush sphere preview
##   - 6-DoF Avatar Bone Posing (`pose` or gripping any bone handle on AvatarRig)
##   - Floating Live Blender Window Portal laser & scroll forwarding
##   - Context-aware thumbsticks (push/pull grabbed objects or points, scale points apart/together,
##     dial tool strength, snap-turn 30 deg, and vertical fly)

signal object_selected(object_id: String)
signal object_multi_selected(object_id: String, additive: bool)
signal selection_mode_cycle_requested()
signal subobject_picked(object_id: String, mode: String, count: int)
signal tool_applied(op: String, object_id: String, hit_point_local: Vector3, hit_normal_local: Vector3)
signal object_transform_committed(object_id: String, local_pos: Vector3, local_rot: Quaternion, local_scale: Vector3, record_undo: bool)
signal objects_transform_committed(transforms: Array, record_undo: bool)
signal subobject_move_requested(object_id: String, delta_world_root: Vector3, record_undo: bool)
signal subobject_scale_requested(object_id: String, scale_factor: float, record_undo: bool)
signal subobject_scale_vec_requested(object_id: String, scale_vec: Vector3, record_undo: bool)
signal subobject_rotate_requested(object_id: String, delta_rot: Quaternion, record_undo: bool)
signal curve_stroke_committed(points_world_root: Array, radius: float)
signal sculpt_stroke_requested(object_id: String, brush: String, points_world_root: Array, normals_world_root: Array, radius: float, strength: float, symmetry_x: bool, invert: bool, record_undo: bool)
signal bone_pose_requested(armature_name: String, bone_name: String, delta_rot: Quaternion, insert_keyframe: bool)
signal bone_pose_transform_requested(armature_name: String, bone_name: String, delta_pos: Vector3, delta_rot: Quaternion, delta_scale: Vector3, insert_keyframe: bool, record_undo: bool)
signal bone_selected(armature_id: String, bone_name: String, part: String, additive: bool)
signal bone_joint_moved(armature_id: String, bone_name: String, part: String, delta_world_root: Vector3, record_undo: bool)
signal proportional_radius_changed(radius: float)
signal stamp_duplicate_requested(object_id: String)
signal object_lease_requested(object_id: String)
signal object_lease_released(object_id: String)
signal peer_frustum_clicked(peer_id: String)
signal quick_action_requested(action_name: String)
signal clone_pull_requested(object_id: String, linked: bool, local_pos: Vector3)
signal drag_sphere_select_requested(object_id: String, mode: String, center_world_root: Vector3, radius_world_root: float, select_action: String)
signal gp3_stroke_committed(points_world_root: Array, pressures: Array, radius: float)
signal single_shot_modal_committed(op_name: String, object_id: String, amount: float)
signal single_shot_modal_cancelled(op_name: String)
signal extrude_pull_committed(object_id: String, amount: float)
signal tool_auto_restored(tool_name: String)

const RAY_LENGTH: float = 12.0
const PROXIMITY_SWITCH_DIST: float = 0.16
const GRIP_THRESHOLD: float = 0.65
const TRIGGER_THRESHOLD: float = 0.65
const WORLD_MIN_SCALE: float = 0.08
const WORLD_MAX_SCALE: float = 12.0

var xr_origin: XROrigin3D
var xr_camera: XRCamera3D
var left_controller: XRController3D
var right_controller: XRController3D

var _world_root: Node3D
var _mesh_builder: SpatialMeshBuilder
var _palette: SpatialPalette
var _portal: BlenderWindowPortal = null
var input_router: VRInputRouter = null
var _win_mgr: SpatialWindowManager = null
var _v2_palette: UIWorkspacePalette = null
var _gizmo: SpatialTransformGizmo = null
var _topo_overlay: EditTopologyOverlay = null
var _node_graph: SpatialNodeGraph = null
var _timeline: SpatialTimeline = null
var _armature_mgr: SpatialArmatureManager = null
var _props_panel: UIPropertiesPanel = null
var _uv_paint: SpatialUVPaintController = null

# v2 Panel Handle Drag / Ref Board / Gizmo / Wire Drag / Timeline Scrub / Drag-Sphere / GP3 / Measure State
var _grabbed_panel_id: String = ""
var _grabbed_panel_offset: Transform3D = Transform3D.IDENTITY
var _grabbed_ref_board: Node3D = null
var _grabbed_ref_offset: Transform3D = Transform3D.IDENTITY
var _grabbed_timeline: bool = false
var _grabbed_timeline_offset: Transform3D = Transform3D.IDENTITY
var _grabbed_node_card: String = ""
var _gizmo_dragging: bool = false
var _gizmo_drag_mode: String = ""
var _gizmo_drag_axis_id: String = "" # "x" | "y" | "z" | "free" | "n"
var _gizmo_selected_axis_id: String = "" # Tap-locked axis for L/R thumbstick & visual feedback!
var _gizmo_hovered_axis_id: String = ""
var _gizmo_drag_axis_world: Vector3 = Vector3.RIGHT
var _gizmo_drag_last_pos: Vector3 = Vector3.ZERO
var _gizmo_drag_last_rot: Quaternion = Quaternion.IDENTITY
var _gizmo_drag_start_obj_pos: Vector3 = Vector3.ZERO
var _gizmo_drag_start_obj_rot: Quaternion = Quaternion.IDENTITY
var _gizmo_drag_start_obj_scale: Vector3 = Vector3.ONE
var _gizmo_drag_start_pivot_world: Vector3 = Vector3.ZERO
var _gizmo_drag_start_pivot_wr: Vector3 = Vector3.ZERO
var _gizmo_drag_start_basis_wr: Basis = Basis.IDENTITY
var _gizmo_multi_start: Dictionary = {} # oid -> {node, pos, rot, scale}
var _gizmo_drag_total_angle: float = 0.0
var _gizmo_drag_total_scale: float = 1.0
var _gizmo_drag_total_move: float = 0.0
var _gizmo_drag_accum_delta: Vector3 = Vector3.ZERO
var _gizmo_drag_accum_rot: Quaternion = Quaternion.IDENTITY
var _gizmo_drag_accum_scale_vec: Vector3 = Vector3.ONE
var _gizmo_drag_stream_accum: float = 0.0
var _gizmo_drag_streamed: bool = false
var _last_subobj_transform_meta: Dictionary = {"space": "world"}
var _clone_pull_dispatched_this_grip: bool = false
var _grab_streamed: bool = false
var _sculpt_streamed: bool = false
var _subobj_streamed: bool = false
var _sculpt_radius: float = 0.18
var _sculpt_strength: float = 0.50
var _ui_smooth_panel_id: String = ""
var _ui_smooth_hit: Vector3 = Vector3.ZERO
var _laser_beam: MeshInstance3D = null
var _measuring: bool = false
var _measure_start_world: Vector3 = Vector3.ZERO
var _drag_sphere_radius: float = 0.14
var _drag_sphere_accum: float = 0.0
var _orb_select_remove_mode: bool = false
var _multi_select_mode: bool = false


func set_multi_select_mode(enabled: bool) -> void:
	_multi_select_mode = enabled


func is_multi_select_mode() -> bool:
	return _multi_select_mode
var _select_orb_sphere: MeshInstance3D = null
var _select_orb_label: Label3D = null
var _grab_reel_offset: float = 0.0
var _gp3_points_world: PackedVector3Array = PackedVector3Array()
var _gp3_pressures: Array = []
var _drawing_gp3: bool = false
var _gp3_color: Color = Color(1.0, 0.85, 0.25, 1.0)
var _gp3_stroke_radius: float = 0.018
var _sculpt_brush_override: String = ""
var _kf_drag_area: Area3D = null
var _kf_drag_start_world: Vector3 = Vector3.ZERO
var _last_hovered_kind: String = "empty"

var _active: bool = false
var _active_tool: String = "select"
var _selected_object_id: String = ""
var _palette_on_right: bool = false
var _proportional_radius: float = 0.45

# Visual feedback nodes
var _laser_mesh: MeshInstance3D
var _laser_immediate: ImmediateMesh
var _laser_hit_dot: MeshInstance3D
var _proximity_tip: MeshInstance3D
var _two_hand_tether: MeshInstance3D
var _two_hand_immediate: ImmediateMesh
var _scale_badge: Label3D
var _curve_preview_mesh: MeshInstance3D
var _curve_preview_imm: ImmediateMesh
var _sculpt_brush_sphere: MeshInstance3D

# Two-hand world grab
var _is_two_hand_grabbing: bool = false
var _grab_start_midpoint: Vector3 = Vector3.ZERO
var _grab_start_dist: float = 0.3
var _grab_start_yaw: float = 0.0
var _grab_start_world_xform: Transform3D = Transform3D.IDENTITY
var _prev_two_hand_scale: float = 1.0

# Single-hand Object grab (with multi-object support, reel-in snap-to-hand wrist twisting + thumbstick L/R scale)
var _grabbed_object_id: String = ""
var _grabbed_node: Node3D = null
var _grab_hand_inv_start: Transform3D = Transform3D.IDENTITY
var _grab_obj_global_start: Transform3D = Transform3D.IDENTITY
var _grab_multi_rel: Dictionary = {} # oid -> {node, rel_xform: Transform3D, start_scale: Vector3}
var _grab_primary_start_scale: Vector3 = Vector3.ONE
var _grab_distance: float = 1.0
var _grab_hand_locked: bool = false
var _grab_locked_rot_offset: Quaternion = Quaternion.IDENTITY
var _grab_stream_accum: float = 0.0

# Single-hand Sub-Object grab
var _subobj_grabbing: bool = false
var _subobj_last_hand_pos: Vector3 = Vector3.ZERO
var _subobj_accum_delta: Vector3 = Vector3.ZERO
var _subobj_stream_accum: float = 0.0

# 3D Curve drawing & 6-DoF Sculpt & 6-DoF Bone Pose state
var _drawing_curve: bool = false
var _curve_points_world: PackedVector3Array = PackedVector3Array()
var _sculpting: bool = false
var _sculpt_target_id: String = ""
var _sculpt_pts_local: Array = []
var _sculpt_norms_local: Array = []
var _sculpt_stream_accum: float = 0.0

var _posing_bone: bool = false
var _pose_armature: String = ""
var _pose_bone_name: String = ""
var _pose_last_hand_pos: Vector3 = Vector3.ZERO
var _pose_last_hand_rot: Quaternion = Quaternion.IDENTITY
var _pose_accum_pos: Vector3 = Vector3.ZERO
var _qol_tools: VRQoLTools = null


func bind_qol_tools(qol: VRQoLTools) -> void:
	_qol_tools = qol
var _pose_accum_rot: Quaternion = Quaternion.IDENTITY
var _pose_stream_accum: float = 0.0

var _stick_move_active: bool = false
var _stick_move_accum: float = 0.0
var _stick_move_pending: Vector3 = Vector3.ZERO
var _stick_scale_active: bool = false
var _stick_scale_accum: float = 0.0
var _stick_scale_pending: Vector3 = Vector3.ONE
var _stick_rot_active: bool = false
var _stick_rot_accum: float = 0.0
var _stick_rot_pending: Quaternion = Quaternion.IDENTITY
var _stick_leased_ids: Array[String] = []
var _snap_turn_ready: bool = true

var _prev_dom_trigger: bool = false
var _prev_pal_ax: bool = false
var _prev_pal_by: bool = false
var _prev_dom_by: bool = false
var _in_proximity_mode: bool = false
var _last_cursor_world: Vector3 = Vector3.ZERO
var _last_ray_origin_world: Vector3 = Vector3.ZERO
var _last_ray_dir_world: Vector3 = Vector3.FORWARD
var _last_cursor_active: bool = false

# SpatialBlend v2: Quasimodal Grip Transform, Single-Shot Modal Auto-Return & Lap-Rest Ergonomics
var _quasimodal_grip_active: bool = false
var _quasimodal_return_tool: String = "select"

var _single_shot_op: String = "" # "extrude" | "inset" | "bevel" | ""
var _single_shot_prev_tool: String = "select"
var _single_shot_start_hand: Vector3 = Vector3.ZERO
var _single_shot_pivot_world: Vector3 = Vector3.ZERO
var _single_shot_pull_dir: Vector3 = Vector3.UP
var _single_shot_amount: float = 0.0
var _single_shot_wait_trig_release: bool = false

var lap_rest_offset_enabled: bool = false
var lap_rest_pitch_deg: float = 22.0
var lap_rest_height_m: float = 0.24
var lap_rest_forward_m: float = 0.16


func _ready() -> void:
	_build_xr_rig()
	if not XRServer.is_connected(&"tracker_removed", _on_xr_tracker_removed):
		XRServer.tracker_removed.connect(_on_xr_tracker_removed)


func _exit_tree() -> void:
	if XRServer.is_connected(&"tracker_removed", _on_xr_tracker_removed):
		XRServer.tracker_removed.disconnect(_on_xr_tracker_removed)


func _is_controller_pose_valid(ctrl: XRController3D) -> bool:
	if ctrl == null or not is_instance_valid(ctrl):
		return false
	if not ctrl.get_has_tracking_data():
		return false
	var xf: Transform3D = ctrl.global_transform
	if not xf.is_finite():
		return false
	if absf(xf.basis.determinant()) < 1e-6:
		return false
	return true


func _on_xr_tracker_removed(tracker_name: StringName, _type: int) -> void:
	var left_match: bool = (left_controller != null and left_controller.tracker == tracker_name) or tracker_name == &"left_hand"
	var right_match: bool = (right_controller != null and right_controller.tracker == tracker_name) or tracker_name == &"right_hand"
	if not (left_match or right_match):
		return
	if _is_two_hand_grabbing:
		_is_two_hand_grabbing = false
		if _two_hand_tether != null:
			_two_hand_tether.visible = false
		if _scale_badge != null:
			_scale_badge.visible = false
	var dom: XRController3D = get_dominant_controller()
	var is_dom_removed: bool = (dom != null and dom.tracker == tracker_name)
	if is_dom_removed or _gizmo_dragging or not _grabbed_object_id.is_empty() or _sculpting or _posing_bone:
		cancel_active_interaction(false)
	if _v2_palette != null and _v2_palette.is_context_radial_open():
		_v2_palette.abort_context_radial()
	if input_router != null:
		input_router.notify_radial_closed()
		input_router.on_tracker_removed(tracker_name)


func _hide_laser_visuals() -> void:
	if _laser_beam != null:
		_laser_beam.visible = false
	if _laser_mesh != null:
		_laser_mesh.visible = false
	if _laser_hit_dot != null:
		_laser_hit_dot.visible = false


func get_last_subobject_transform_meta() -> Dictionary:
	return _last_subobj_transform_meta


func _prepare_vr_subobj_scale_meta(axis_id: String, use_gizmo_start_basis: bool = true) -> void:
	var orient: String = _gizmo.orientation.to_lower() if _gizmo != null else "global"
	if orient == "global" or axis_id == "free" or axis_id.is_empty():
		_last_subobj_transform_meta = {"space": "world"}
	elif orient == "local":
		_last_subobj_transform_meta = {"space": "local"}
	else:
		var b_wr: Basis = _gizmo_drag_start_basis_wr
		if not use_gizmo_start_basis and _gizmo != null and _world_root != null:
			b_wr = _world_root.global_transform.basis.inverse() * _gizmo.global_basis
		var bq: Quaternion = b_wr.orthonormalized().get_rotation_quaternion()
		_last_subobj_transform_meta = {
			"space": "world",
			"basis_rot": [bq.x, bq.y, bq.z, bq.w],
		}


func _prepare_vr_subobj_rotate_quat(dq_wr: Quaternion, axis_id: String, obj_rot_wr: Quaternion) -> Quaternion:
	var orient: String = _gizmo.orientation.to_lower() if _gizmo != null else "global"
	if orient == "local" and axis_id in ["x", "y", "z"]:
		_last_subobj_transform_meta = {"space": "local"}
		var r_n: Quaternion = obj_rot_wr.normalized()
		return (r_n.inverse() * dq_wr.normalized() * r_n).normalized()
	_last_subobj_transform_meta = {"space": "world"}
	return dq_wr.normalized()


func setup(
	world_root: Node3D,
	mesh_builder: SpatialMeshBuilder,
	palette: SpatialPalette,
	portal: BlenderWindowPortal = null
) -> void:
	_world_root = world_root
	_mesh_builder = mesh_builder
	_palette = palette
	_portal = portal
	input_router = VRInputRouter.new()
	input_router.name = "VRInputRouter"
	add_child(input_router)
	input_router.setup(left_controller, right_controller, xr_camera)
	_apply_handedness()


func setup_v2_systems(
	win_mgr: SpatialWindowManager,
	v2_pal: UIWorkspacePalette,
	gizmo: SpatialTransformGizmo,
	topo: EditTopologyOverlay,
	node_graph: SpatialNodeGraph,
	timeline: SpatialTimeline,
	arm_mgr: SpatialArmatureManager,
	props_panel: UIPropertiesPanel
) -> void:
	_win_mgr = win_mgr
	_v2_palette = v2_pal
	_gizmo = gizmo
	_topo_overlay = topo
	_node_graph = node_graph
	_timeline = timeline
	_armature_mgr = arm_mgr
	_props_panel = props_panel
	if _win_mgr != null:
		_win_mgr.set_dock_hand(get_palette_controller(), _palette_on_right)


func set_uv_paint_controller(uvp: SpatialUVPaintController) -> void:
	_uv_paint = uvp


func set_gp3_color(col: Color) -> void:
	_gp3_color = col
	if _curve_preview_mesh != null and _curve_preview_mesh.material_override is StandardMaterial3D:
		(_curve_preview_mesh.material_override as StandardMaterial3D).albedo_color = col


func set_gp3_radius(rad: float) -> void:
	_gp3_stroke_radius = clampf(rad, 0.004, 0.08)


func set_sculpt_brush(brush_name: String) -> void:
	_sculpt_brush_override = brush_name.to_lower().strip_edges()


func get_hovered_context_kind() -> String:
	if _active_tool == "orb_select":
		return "orb_select"
	if _last_hovered_kind == "node" and (_node_graph == null or not _node_graph.visible):
		return "empty"
	return _last_hovered_kind


func set_orb_select_remove_mode(remove_mode: bool) -> void:
	_orb_select_remove_mode = remove_mode


func is_orb_select_remove_mode() -> bool:
	return _orb_select_remove_mode


func adjust_active_radius(delta_r: float) -> void:
	_drag_sphere_radius = clampf(_drag_sphere_radius + delta_r, 0.03, 0.65)
	_sculpt_radius = clampf(_sculpt_radius + delta_r, 0.04, 0.75)
	_proportional_radius = clampf(_proportional_radius + delta_r, 0.08, 2.5)
	proportional_radius_changed.emit(_proportional_radius)


func cancel_active_grab() -> void:
	_finish_or_cancel_gizmo_drag(false)
	_end_object_grab(false)
	_end_subobject_grab(false)
	_finish_stick_transforms(false)


## Comprehensive clean cancellation of ALL active VR interactions:
## releases all active leases, clears active_grab_ids, flushes paint/sculpt/GP3/wire drags,
## closes Blender open drag-undo transactions, hides badges/previews/laser.
func cancel_active_interaction(commit_transforms: bool = false, explicit_user_cancel: bool = false) -> void:
	_finish_or_cancel_gizmo_drag(commit_transforms, explicit_user_cancel)
	_end_object_grab(commit_transforms)
	_end_subobject_grab(commit_transforms, explicit_user_cancel)
	_finish_stick_transforms(commit_transforms)
	_end_sculpt_stroke(commit_transforms)
	_end_bone_pose(false)
	if not _single_shot_op.is_empty():
		cancel_single_shot_modal()
	if _drawing_curve:
		_drawing_curve = false
		_curve_points_world = PackedVector3Array()
		if _curve_preview_imm != null:
			_curve_preview_imm.clear_surfaces()
		if _curve_preview_mesh != null:
			_curve_preview_mesh.visible = false
	if _drawing_gp3:
		_drawing_gp3 = false
		_gp3_points_world = PackedVector3Array()
		_gp3_pressures.clear()
		if _curve_preview_imm != null:
			_curve_preview_imm.clear_surfaces()
		if _curve_preview_mesh != null:
			_curve_preview_mesh.visible = false
	if _measuring:
		_measuring = false
		if _gizmo != null:
			_gizmo.set_tape_measure(Vector3.ZERO, Vector3.ZERO, false)
	if _is_two_hand_grabbing:
		_is_two_hand_grabbing = false
		if _two_hand_tether != null:
			_two_hand_tether.visible = false
		if _scale_badge != null:
			_scale_badge.visible = false
	if _node_graph != null:
		if _node_graph.has_method(&"cancel_active_wire_drag"):
			_node_graph.call(&"cancel_active_wire_drag")
		elif _node_graph._dragging_wire:
			_node_graph.finish_wire_drag("", "", Vector3.ZERO)
	if _v2_palette != null and _v2_palette.is_context_radial_open():
		_v2_palette.abort_context_radial()
	if input_router != null:
		input_router.notify_radial_closed()
		input_router.flush_active_stroke()
	_grabbed_panel_id = ""
	_grabbed_ref_board = null
	_grabbed_timeline = false
	_grabbed_node_card = ""
	_kf_drag_area = null
	_clone_pull_dispatched_this_grip = false
	if _gizmo != null:
		_gizmo.set_live_metric_badge("", Vector3.ZERO, false)
		_gizmo.set_single_shot_preview(false)
	if _mesh_builder != null:
		_mesh_builder.set_active_grab_id("")
	_hide_laser_visuals()
	hide_orb_select_visual()
	if _sculpt_brush_sphere != null:
		_sculpt_brush_sphere.visible = false


func swap_hands() -> void:
	_end_object_grab(true)
	_end_subobject_grab(true)
	_palette_on_right = not _palette_on_right
	_apply_handedness()


func is_palette_on_right() -> bool:
	return _palette_on_right


func get_palette_controller() -> XRController3D:
	return right_controller if _palette_on_right else left_controller


func get_dominant_controller() -> XRController3D:
	return left_controller if _palette_on_right else right_controller


func get_proportional_radius() -> float:
	return _proportional_radius


## Lap-Rest Controller Aim Offset: raises and pitches dominant virtual ray upward/forward
## so users can rest their forearms in their lap during precision Edit or SpatialNodeGraph work.
func get_effective_dominant_aim(dom_ctrl: XRController3D) -> Dictionary:
	if not _is_controller_pose_valid(dom_ctrl):
		return {
			"origin": Vector3.ZERO,
			"dir": Vector3.FORWARD,
			"tip": Vector3.FORWARD * 0.055,
			"valid": false,
		}
	var hand_xform: Transform3D = dom_ctrl.global_transform
	var base_origin: Vector3 = hand_xform.origin
	var base_dir: Vector3 = (-hand_xform.basis.z).normalized()
	if not (base_origin.is_finite() and base_dir.is_finite() and base_dir.length_squared() > 1e-8):
		return {
			"origin": Vector3.ZERO,
			"dir": Vector3.FORWARD,
			"tip": Vector3.FORWARD * 0.055,
			"valid": false,
		}
	if not lap_rest_offset_enabled:
		return {
			"origin": base_origin,
			"dir": base_dir,
			"tip": base_origin + base_dir * 0.055,
			"valid": true,
		}
	var horiz_fwd := Vector3(base_dir.x, 0.0, base_dir.z)
	if horiz_fwd.length_squared() < 1e-5:
		horiz_fwd = Vector3.FORWARD
	else:
		horiz_fwd = horiz_fwd.normalized()
	var eff_origin: Vector3 = base_origin + Vector3.UP * lap_rest_height_m + horiz_fwd * lap_rest_forward_m
	var pitch_axis: Vector3 = hand_xform.basis.x.normalized()
	var eff_dir: Vector3 = (Basis(pitch_axis, deg_to_rad(lap_rest_pitch_deg)) * base_dir).normalized()
	if not (eff_origin.is_finite() and eff_dir.is_finite() and eff_dir.length_squared() > 1e-8):
		return {
			"origin": Vector3.ZERO,
			"dir": Vector3.FORWARD,
			"tip": Vector3.FORWARD * 0.055,
			"valid": false,
		}
	return {
		"origin": eff_origin,
		"dir": eff_dir,
		"tip": eff_origin + eff_dir * 0.055,
		"valid": true,
	}


## Level Horizon Recovery: snaps xr_origin pitch/roll cleanly back to world UP while preserving
## current yaw, world position, and scale.
func level_horizon() -> void:
	if xr_origin == null:
		return
	var cur_pos: Vector3 = xr_origin.global_position
	var cur_scale: Vector3 = xr_origin.global_basis.get_scale()
	var cur_fwd: Vector3 = -xr_origin.global_basis.orthonormalized().z
	cur_fwd.y = 0.0
	var yaw: float = atan2(-cur_fwd.x, -cur_fwd.z) if cur_fwd.length_squared() > 1e-5 else 0.0
	xr_origin.global_basis = Basis(Vector3.UP, yaw) * Basis.from_scale(cur_scale)
	xr_origin.global_position = cur_pos


## Frame Selected [F]: centers and scales _world_root so target_aabb sits comfortably
## within arm's reach (~0.78m in front of the active headset camera).
func frame_selected(target_aabb: AABB) -> void:
	if _world_root == null:
		return
	var cam_xf: Transform3D = get_camera_world_transform()
	var fwd: Vector3 = -cam_xf.basis.z
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length_squared() > 1e-5 else Vector3.FORWARD
	var desired_center: Vector3 = cam_xf.origin + fwd * 0.78 - Vector3(0.0, 0.14, 0.0)
	var cur_center: Vector3 = target_aabb.get_center()
	var cur_diag: float = maxf(0.08, target_aabb.size.length())
	var target_diag: float = 0.52
	var scale_mul: float = clampf(target_diag / cur_diag, 0.25, 4.0)
	var old_scale: float = _world_root.global_basis.get_scale().x
	var new_scale: float = clampf(old_scale * scale_mul, WORLD_MIN_SCALE, WORLD_MAX_SCALE)
	var eff_ratio: float = new_scale / maxf(old_scale, 0.0001)
	var new_basis: Basis = Basis.from_scale(Vector3.ONE * eff_ratio) * _world_root.global_basis
	var new_origin: Vector3 = desired_center + (Basis.from_scale(Vector3.ONE * eff_ratio) * (_world_root.global_position - cur_center))
	_world_root.global_transform = Transform3D(new_basis, new_origin)


## Single-Shot Modal Auto-Return (Extrude / Inset / Bevel triggered from ContextRadialMenu).
func begin_single_shot_modal(op_name: String, prev_tool: String = "") -> void:
	var op: String = op_name.to_lower().strip_edges()
	if not (op in ["extrude", "inset", "bevel"]):
		return
	var dom_ctrl: XRController3D = get_dominant_controller()
	_single_shot_op = op
	_single_shot_prev_tool = prev_tool if not prev_tool.is_empty() else _active_tool
	_single_shot_start_hand = dom_ctrl.global_position if dom_ctrl != null else Vector3.ZERO
	_single_shot_amount = 0.08 if op != "extrude" else 0.15
	_single_shot_wait_trig_release = (dom_ctrl != null and _is_trigger_held(dom_ctrl))
	_single_shot_pivot_world = _gizmo._resolve_selection_pivot_world() if _gizmo != null else Vector3.ZERO
	_single_shot_pull_dir = Vector3.UP
	if _mesh_builder != null and not _selected_object_id.is_empty():
		var tnode: Node3D = _mesh_builder.get_object_node(_selected_object_id)
		if tnode != null:
			_single_shot_pull_dir = tnode.global_basis.y.normalized()
	if _gizmo != null:
		var badge: String = "%s: %+.2f m (Trig=Confirm • B=Cancel)" % [op.capitalize(), _single_shot_amount]
		_gizmo.set_single_shot_preview(true, _single_shot_pivot_world, _single_shot_pull_dir, _single_shot_amount, badge, _single_shot_start_hand)


func is_single_shot_modal_active() -> bool:
	return not _single_shot_op.is_empty()


func confirm_single_shot_modal() -> void:
	if _single_shot_op.is_empty():
		return
	var op: String = _single_shot_op
	var amt: float = _single_shot_amount
	var restore_t: String = _single_shot_prev_tool
	_single_shot_op = ""
	if _gizmo != null:
		_gizmo.set_single_shot_preview(false)
	single_shot_modal_committed.emit(op, _selected_object_id, amt)
	set_active_tool(restore_t)
	tool_auto_restored.emit(restore_t)
	if input_router != null:
		input_router.trigger_haptic(true, 260.0, 0.38, 0.025)


func cancel_single_shot_modal() -> void:
	if _single_shot_op.is_empty():
		return
	var op: String = _single_shot_op
	var restore_t: String = _single_shot_prev_tool
	_single_shot_op = ""
	if _gizmo != null:
		_gizmo.set_single_shot_preview(false)
	if input_router != null:
		input_router.consume_dominant_b_press()
	single_shot_modal_cancelled.emit(op)
	set_active_tool(restore_t)
	tool_auto_restored.emit(restore_t)
	if input_router != null:
		input_router.trigger_haptic(true, 140.0, 0.22, 0.02)


func is_quasimodal_grip_active() -> bool:
	return _quasimodal_grip_active


func _apply_handedness() -> void:
	var dom: XRController3D = get_dominant_controller()
	var pal: XRController3D = get_palette_controller()
	if _proximity_tip != null and dom != null:
		if _proximity_tip.get_parent() != dom:
			if _proximity_tip.get_parent() != null:
				_proximity_tip.get_parent().remove_child(_proximity_tip)
			dom.add_child(_proximity_tip)
		_proximity_tip.position = Vector3(0.0, 0.0, -0.055)
	if _palette != null and pal != null:
		_palette.attach_to_hand(pal, _palette_on_right)


func set_active(enabled: bool) -> void:
	_active = enabled
	visible = enabled
	set_process(enabled)
	if xr_origin != null:
		if xr_origin.get_parent() != self:
			if xr_origin.get_parent() != null:
				xr_origin.get_parent().remove_child(xr_origin)
			add_child(xr_origin)
		xr_origin.visible = enabled
		xr_origin.current = enabled
	if xr_camera != null:
		xr_camera.current = enabled
		if enabled:
			xr_camera.make_current()
	for ctrl_pair in [[left_controller, &"left_hand"], [right_controller, &"right_hand"]]:
		var ctrl: XRController3D = ctrl_pair[0] as XRController3D
		var tracker_name: StringName = ctrl_pair[1] as StringName
		if ctrl != null:
			ctrl.visible = enabled
			ctrl.set_process(enabled)
			if enabled:
				ctrl.tracker = tracker_name
				ctrl.pose = &"aim"
	if not enabled:
		cancel_active_interaction(false)

	if input_router != null:
		input_router.set_active(enabled)

	_prev_dom_trigger = false
	_prev_pal_ax = false
	_prev_pal_by = false
	_prev_dom_by = false

	if enabled:
		_apply_handedness()
	else:
		_hide_laser_visuals()
		if _proximity_tip != null:
			_proximity_tip.visible = false
		if _two_hand_tether != null:
			_two_hand_tether.visible = false
		if _scale_badge != null:
			_scale_badge.visible = false
		if _sculpt_brush_sphere != null:
			_sculpt_brush_sphere.visible = false
		if _select_orb_sphere != null:
			_select_orb_sphere.visible = false
		if _select_orb_label != null:
			_select_orb_label.visible = false


func is_active() -> bool:
	return _active


func set_active_tool(tool_name: String) -> void:
	var prev_tool: String = _active_tool
	_active_tool = tool_name
	var is_sculpt_t: bool = (tool_name == "sculpt" or tool_name.begins_with("sculpt_"))
	if tool_name.begins_with("sculpt_"):
		_sculpt_brush_override = ""
	if _sculpt_brush_sphere != null and not is_sculpt_t:
		_sculpt_brush_sphere.visible = false
	if _select_orb_sphere != null and tool_name != "orb_select":
		_select_orb_sphere.visible = false
	if _select_orb_label != null and tool_name != "orb_select":
		_select_orb_label.visible = false
	if _gizmo != null:
		var is_xfm: bool = tool_name in ["move", "rotate", "scale"]
		_gizmo_selected_axis_id = ""
		_gizmo_hovered_axis_id = ""
		_gizmo.set_handles_enabled(is_xfm)
		if is_xfm:
			_gizmo.set_mode(tool_name)
			_gizmo.set_hover_and_active_axis("", "")
		if tool_name != "measure":
			_measuring = false
			_gizmo.set_tape_measure(Vector3.ZERO, Vector3.ZERO, false)
	if prev_tool != tool_name:
		if not is_sculpt_t and _sculpting:
			_end_sculpt_stroke(true)
		if tool_name != "curve_draw" and _drawing_curve:
			_commit_curve_stroke()
		if tool_name != "gp3_draw" and _drawing_gp3:
			_commit_gp3_stroke()
		if not _single_shot_op.is_empty():
			cancel_single_shot_modal()
		if _stick_move_active or _stick_rot_active or _stick_scale_active:
			_finish_stick_transforms(true)
	if not (tool_name in ["move", "rotate", "scale", "pose"]):
		_finish_or_cancel_gizmo_drag(false)
		_end_object_grab(false)
		_end_subobject_grab(false)
		_end_bone_pose(false)


func set_selected_object(object_id: String) -> void:
	_selected_object_id = object_id


func get_camera_world_transform() -> Transform3D:
	if xr_camera != null:
		return xr_camera.global_transform
	return global_transform


func align_rig_to_camera_transform(target_world_xform: Transform3D) -> void:
	if xr_origin == null or xr_camera == null:
		return
	var head_local: Transform3D = xr_camera.transform
	var target_forward: Vector3 = -target_world_xform.basis.z
	target_forward.y = 0.0
	var target_yaw: float = atan2(-target_forward.x, -target_forward.z) if target_forward.length_squared() > 0.001 else 0.0
	var head_forward: Vector3 = -head_local.basis.z
	head_forward.y = 0.0
	var head_yaw: float = atan2(-head_forward.x, -head_forward.z) if head_forward.length_squared() > 0.001 else 0.0

	var yaw_basis := Basis(Vector3.UP, target_yaw - head_yaw)
	var rotated_head_xz: Vector3 = yaw_basis * Vector3(head_local.origin.x, 0.0, head_local.origin.z)
	xr_origin.global_basis = yaw_basis
	var measured_eye_h: float = clampf(head_local.origin.y, 0.0, 2.2)
	xr_origin.global_position = Vector3(
		target_world_xform.origin.x - rotated_head_xz.x,
		clampf(target_world_xform.origin.y - measured_eye_h, -0.5, 3.0),
		target_world_xform.origin.z - rotated_head_xz.z
	)


func reset_to_studio_spawn() -> void:
	if xr_origin == null:
		return
	var eye_local_y: float = clampf(xr_camera.transform.origin.y, 0.0, 2.2) if xr_camera != null else 0.0
	var target_eye_y: float = 1.38
	var origin_y: float = clampf(target_eye_y - eye_local_y, 0.0, 1.45)
	xr_origin.global_basis = Basis.IDENTITY
	xr_origin.global_position = Vector3(0.0, origin_y, 2.35)


func set_avatar_scale(new_scale: float) -> float:
	var safe_scale: float = new_scale if is_finite(new_scale) else 1.0
	var clamped: float = clampf(safe_scale, 0.1, 10.0)
	if _world_root != null:
		# Smaller world_root makes the user feel proportionally larger in avatar space.
		var target_world_scale: float = clampf(1.0 / clamped, WORLD_MIN_SCALE, WORLD_MAX_SCALE)
		var pivot_world: Vector3 = xr_camera.global_position if xr_camera != null else _world_root.global_position
		var raw_s: float = _world_root.global_transform.basis.get_scale().x
		var cur_scale: float = maxf(raw_s if is_finite(raw_s) else 1.0, 0.0001)
		var ratio: float = target_world_scale / cur_scale
		var delta_basis: Basis = Basis.from_scale(Vector3.ONE * ratio)
		_world_root.global_transform = Transform3D(
			delta_basis * _world_root.global_transform.basis,
			pivot_world + delta_basis * (_world_root.global_transform.origin - pivot_world)
		)
	return clamped


func get_avatar_scale() -> float:
	if _world_root == null:
		return 1.0
	var raw_s: float = _world_root.global_transform.basis.get_scale().x
	if not is_finite(raw_s):
		return 1.0
	var ws: float = maxf(raw_s, 0.01)
	return clampf(1.0 / ws, 0.1, 10.0)


func _pointer_dict_for_controller(ctrl: XRController3D, inv_world: Transform3D, is_dominant: bool) -> Dictionary:
	if not _is_controller_pose_valid(ctrl):
		return {
			"active": false,
			"origin": [0.0, 0.0, 0.0],
			"end_point": [0.0, 0.0, 0.0],
			"is_interacting": false,
		}
	var xf: Transform3D = ctrl.global_transform
	var orig_w: Vector3 = xf.origin
	var dir_w: Vector3 = (-xf.basis.z).normalized()
	var end_w: Vector3 = orig_w + dir_w * 2.5
	if is_dominant and _last_cursor_active and _last_ray_origin_world.is_finite() and _last_cursor_world.is_finite():
		orig_w = _last_ray_origin_world
		end_w = _last_cursor_world
	var orig_l: Vector3 = inv_world * orig_w
	var end_l: Vector3 = inv_world * end_w
	if not orig_l.is_finite() or not end_l.is_finite():
		return {
			"active": false,
			"origin": [0.0, 0.0, 0.0],
			"end_point": [0.0, 0.0, 0.0],
			"is_interacting": false,
		}
	var interacting: bool = _is_trigger_held(ctrl) or _is_grip_held(ctrl)
	return {
		"active": true,
		"origin": [orig_l.x, orig_l.y, orig_l.z],
		"end_point": [end_l.x, end_l.y, end_l.z],
		"is_interacting": interacting,
	}


func get_presence_snapshot(world_root: Node3D) -> Dictionary:
	var inv_world: Transform3D = world_root.global_transform.affine_inverse() if (world_root != null and world_root.global_transform.is_finite()) else Transform3D.IDENTITY
	var cam_w: Transform3D = get_camera_world_transform()
	if not cam_w.is_finite() or absf(cam_w.basis.determinant()) < 1e-6:
		cam_w = Transform3D.IDENTITY
	var cam_xform: Transform3D = inv_world * cam_w
	var cam_pos: Vector3 = cam_xform.origin if cam_xform.origin.is_finite() else Vector3.ZERO
	var cam_rot: Quaternion = Quaternion.IDENTITY
	if cam_xform.basis.is_finite() and absf(cam_xform.basis.determinant()) >= 1e-6:
		var q_cand: Quaternion = cam_xform.basis.orthonormalized().get_rotation_quaternion()
		if q_cand.is_finite() and q_cand.length_squared() > 1e-6:
			cam_rot = q_cand.normalized()
	var dom_ctrl: XRController3D = get_dominant_controller()
	var right_is_dom: bool = (right_controller == dom_ctrl)
	var left_is_dom: bool = (left_controller == dom_ctrl)
	var c_pos: Vector3 = (inv_world * _last_cursor_world) if _last_cursor_world.is_finite() else Vector3.ZERO
	var r_orig: Vector3 = (inv_world * _last_ray_origin_world) if _last_ray_origin_world.is_finite() else Vector3.ZERO
	var r_dir_raw: Vector3 = (inv_world.basis * _last_ray_dir_world) if _last_ray_dir_world.is_finite() else Vector3.FORWARD
	var r_dir: Vector3 = r_dir_raw.normalized() if (r_dir_raw.is_finite() and r_dir_raw.length_squared() > 1e-8) else Vector3.FORWARD
	return {
		"cam_pos": cam_pos,
		"cam_rot": cam_rot,
		"fov": 95.0,
		"aspect": 1.0,
		"cursor_pos": c_pos if c_pos.is_finite() else Vector3.ZERO,
		"ray_origin": r_orig if r_orig.is_finite() else Vector3.ZERO,
		"ray_dir": r_dir if r_dir.is_finite() else Vector3.FORWARD,
		"cursor_active": _last_cursor_active,
		"primary_pointer": _pointer_dict_for_controller(right_controller, inv_world, right_is_dom),
		"secondary_pointer": _pointer_dict_for_controller(left_controller, inv_world, left_is_dom),
	}


func _is_pointing_at_ui_now(ray_origin: Vector3, ray_dir: Vector3, tip_pos: Vector3, radial_open_now: bool, puppet_open_now: bool) -> bool:
	if radial_open_now or puppet_open_now:
		return true
	if not _grabbed_panel_id.is_empty() or (_grabbed_ref_board != null and is_instance_valid(_grabbed_ref_board)):
		return true
	if _win_mgr != null:
		if not _win_mgr.find_direct_touch_panel(tip_pos, PROXIMITY_SWITCH_DIST).is_empty():
			return true
		var ui_space: PhysicsDirectSpaceState3D = get_world_3d().direct_space_state
		if ui_space != null and ray_origin.is_finite() and ray_dir.is_finite():
			var uq := PhysicsRayQueryParameters3D.create(ray_origin, ray_origin + ray_dir * 6.0, 16)
			uq.collide_with_areas = true
			uq.collide_with_bodies = true
			if not ui_space.intersect_ray(uq).is_empty():
				return true
			if not _cast_volumetric_layer_hit(ray_origin, ray_dir, 6.0, 16, 0.015, 1.5).is_empty():
				return true
	return false


func _process(delta: float) -> void:
	if not _active or _world_root == null:
		return

	var pal_ctrl: XRController3D = get_palette_controller()
	var dom_ctrl: XRController3D = get_dominant_controller()

	var pal_grip: bool = _is_grip_held(pal_ctrl)
	var dom_grip: bool = _is_grip_held(dom_ctrl)
	var dom_trigger: bool = _is_trigger_held(dom_ctrl)
	var dom_stick: Vector2 = dom_ctrl.get_vector2("primary")
	var pal_stick: Vector2 = pal_ctrl.get_vector2("primary")
	var dom_trig_just_pressed: bool = dom_trigger and not _prev_dom_trigger
	var dom_trig_just_released: bool = (not dom_trigger) and _prev_dom_trigger

	var eff_aim_pre: Dictionary = get_effective_dominant_aim(dom_ctrl)
	var pre_pose_ok: bool = bool(eff_aim_pre.get("valid", false))
	var pre_ray_o: Vector3 = eff_aim_pre["origin"]
	var pre_ray_d: Vector3 = eff_aim_pre["dir"]
	var pre_tip: Vector3 = eff_aim_pre["tip"]
	var radial_open_pre: bool = _v2_palette != null and _v2_palette.is_context_radial_open()
	var actual_puppet_open_pre: bool = _v2_palette != null and _v2_palette.radial_puppet != null and _v2_palette.radial_puppet.is_open()
	var single_shot_pre: bool = not _single_shot_op.is_empty()

	# Run conflict-free SpatialBlend v2 VRInputRouter with SAME-FRAME UI/Radial/Single-Shot guards!
	if input_router != null:
		input_router.set_left_handed(_palette_on_right)
		var near_arm: bool = (not _grabbed_object_id.is_empty()) and (_armature_mgr != null and _armature_mgr.is_prop_near_bone())
		var holding_cam: bool = (not _grabbed_object_id.is_empty()) and (
			("cam" in _grabbed_object_id.to_lower())
			or (_mesh_builder != null and str(_mesh_builder.get_object_meta(_grabbed_object_id).get("obj_type", "")).to_upper() == "CAMERA")
		)
		if pre_pose_ok:
			input_router.set_dominant_aim_ray(pre_ray_o, pre_ray_d)
		var ui_blocked_pre: bool = (not pre_pose_ok) or _is_pointing_at_ui_now(pre_ray_o, pre_ray_d, pre_tip, radial_open_pre, actual_puppet_open_pre)
		input_router.set_ui_pointer_blocked(ui_blocked_pre)
		input_router.process_frame(delta, near_arm, holding_cam, radial_open_pre, single_shot_pre)
		if _v2_palette != null:
			if _v2_palette.is_context_radial_open():
				# Priority #0: ContextRadialMenu short-circuits above everything!
				# Uses Dominant stick (NOT Support pal_stick which is Undo/Redo/Radius!)
				var rad_hit: Dictionary = _cast_volumetric_layer_hit(pre_ray_o, pre_ray_d, 2.5, UIWorkspacePalette.RADIAL_COLLISION_LAYER, 0.045, 7.5) if pre_pose_ok else {}
				if not rad_hit.is_empty():
					var rcol: Object = rad_hit.get("collider", null)
					if rcol != null and rcol.has_meta(&"sb_radial_slice_idx"):
						_v2_palette.hover_radial_slice_by_index(int(rcol.get_meta(&"sb_radial_slice_idx")))
				elif pre_pose_ok:
					_v2_palette.update_context_radial_hand(dom_ctrl.global_transform, dom_stick)

				if pal_ctrl.is_button_pressed("ax_button"):
					_v2_palette.abort_context_radial()
					input_router.notify_radial_closed()
					input_router.trigger_haptic(true, 140.0, 0.22, 0.02)
				elif dom_trig_just_pressed:
					if input_router.is_context_radial_spring_held():
						# Hold + Trigger Repeat: fire slice immediately WITHOUT closing the ring!
						var rep_act: String = _v2_palette.execute_hovered_radial_slice_keep_open()
						if not rep_act.is_empty():
							input_router.trigger_haptic(true, 250.0, 0.36, 0.022)
					else:
						# Tap-Toggle mode: Trigger activates hovered wedge and closes, syncing InputRouter!
						var act_f: String = _v2_palette.activate_hovered_radial_slice()
						input_router.notify_radial_closed()
						if not act_f.is_empty():
							input_router.trigger_haptic(true, 240.0, 0.36, 0.024)
						else:
							input_router.trigger_haptic(true, 140.0, 0.22, 0.02)
				_hide_laser_visuals()
				_prev_dom_trigger = dom_trigger
				return
			# Only block SpatialWindowManager raycast/touch when the actual 3D modal radial_puppet is open —
			# NEVER when floating F9 Adjust Last Op window (`f9_adjust_panel`) is open!
			var actual_puppet_open: bool = _v2_palette.radial_puppet != null and _v2_palette.radial_puppet.is_open()
			if actual_puppet_open:
				if pre_pose_ok:
					var pnorm: float = _v2_palette.update_radial_puppet_hand(dom_ctrl.global_transform, dom_stick)
					if pnorm >= 0.0:
						var pkey: String = input_router._puppet_param_override if not input_router._puppet_param_override.is_empty() else ("weight" if input_router.active_interaction_mode == "weight_paint" else "strength")
						if pkey != "shapekey":
							input_router.radial_puppet_changed.emit(pkey, pnorm, input_router.active_interaction_mode)
				_hide_laser_visuals()
				_prev_dom_trigger = dom_trigger
				return

	var multi_select_held: bool = (input_router != null and input_router.is_modifier_held()) or dom_ctrl.is_button_pressed("ax_button")

	# Support Trigger Wire Slicing in 3D Node Graph
	if input_router != null and input_router.is_axis_lock_held() and _node_graph != null and _node_graph.visible and _is_controller_pose_valid(pal_ctrl):
		var sup_tip: Vector3 = pal_ctrl.global_position - pal_ctrl.global_transform.basis.z * 0.14
		if _node_graph.try_slice_wire_near(sup_tip, 0.09):
			input_router.trigger_haptic(false, 260.0, 0.50, 0.03)

	# Always default Orb Select sphere hidden unless _handle_orb_select explicitly renders it this frame!
	if _select_orb_sphere != null:
		_select_orb_sphere.visible = false
	if _select_orb_label != null:
		_select_orb_label.visible = false

	# Update Proportional Editing 3D Falloff Sphere visual (STRICTLY when Proportional ON + Transform tool active + sub-selection exists!)
	if _mesh_builder != null and _palette != null:
		var has_sub_for_prop: bool = _mesh_builder.get_subobject_selection_count() > 0 or (_topo_overlay != null and _topo_overlay.get_selected_count(_selected_object_id, _mesh_builder.get_selection_mode()) > 0)
		var show_prop: bool = _palette.is_proportional_enabled() and (_active_tool in ["move", "rotate", "scale"]) and has_sub_for_prop
		_mesh_builder.set_proportional_visual(show_prop, _proportional_radius, has_sub_for_prop)

	# 1. Two-Hand World Grab / Rotate / Pinch-Scale (short-circuits strictly above Direct Touch & Quasimodal Grip!)
	if pal_grip and dom_grip:
		if _gizmo_dragging:
			_finish_or_cancel_gizmo_drag(true)
		_end_object_grab(true)
		_end_subobject_grab(true)
		_finish_stick_transforms(true)
		_end_sculpt_stroke(true)
		_end_bone_pose(false)
		if not _single_shot_op.is_empty():
			cancel_single_shot_modal()
		_update_two_hand_world_grab()
		_hide_laser_visuals()
		_sculpt_brush_sphere.visible = false
		_last_cursor_active = false
		_prev_dom_trigger = dom_trigger
		return
	elif _is_two_hand_grabbing:
		_is_two_hand_grabbing = false
		_two_hand_tether.visible = false
		_scale_badge.visible = false

	# 1b. Single-Shot Modal Auto-Return (transient hand-drag for Extrude / Inset / Bevel from ContextRadialMenu)
	if not _single_shot_op.is_empty():
		_hide_laser_visuals()
		if _is_controller_pose_valid(dom_ctrl):
			var cur_h: Vector3 = dom_ctrl.global_position
			var cam_r: Vector3 = xr_camera.global_transform.basis.x.normalized() if (xr_camera != null and xr_camera.global_transform.is_finite()) else Vector3.RIGHT
			var w_scale_ss: float = maxf(_world_root.global_basis.get_scale().x, 0.001)
			var hand_disp: Vector3 = cur_h - _single_shot_start_hand
			var signed_d: float = (hand_disp.dot(_single_shot_pull_dir) + hand_disp.dot(cam_r) * 0.55) / w_scale_ss
			if _single_shot_op == "extrude":
				_single_shot_amount = clampf(0.15 + signed_d * 1.4, -1.20, 1.50)
			elif _single_shot_op == "inset":
				_single_shot_amount = clampf(0.06 + signed_d * 0.65, 0.005, 0.45)
			else:
				_single_shot_amount = clampf(0.05 + signed_d * 0.55, 0.005, 0.35)
			if _gizmo != null:
				var badge_ss: String = "%s: %+.2f m • Trig=Confirm • B/SupTrig=Cancel" % [_single_shot_op.capitalize(), _single_shot_amount]
				_gizmo.set_single_shot_preview(true, _single_shot_pivot_world, _single_shot_pull_dir, _single_shot_amount, badge_ss, cur_h)
		if _single_shot_wait_trig_release:
			if not dom_trigger:
				_single_shot_wait_trig_release = false
		else:
			var sup_trig_cancel: bool = _is_trigger_held(pal_ctrl)
			var b_cancel: bool = dom_ctrl.is_button_pressed("by_button") and not _prev_dom_by
			if sup_trig_cancel or b_cancel:
				cancel_single_shot_modal()
			elif dom_trig_just_pressed:
				confirm_single_shot_modal()
		_prev_dom_by = dom_ctrl.is_button_pressed("by_button")
		_prev_dom_trigger = dom_trigger
		return
	_prev_dom_by = dom_ctrl.is_button_pressed("by_button")

	var eff_aim: Dictionary = get_effective_dominant_aim(dom_ctrl)
	var dom_pose_ok: bool = bool(eff_aim.get("valid", false))
	var ray_origin: Vector3 = eff_aim["origin"]
	var ray_dir: Vector3 = eff_aim["dir"]
	var tip_pos: Vector3 = eff_aim["tip"]
	if not dom_pose_ok:
		if not dom_grip:
			_grabbed_ref_board = null
			_grabbed_panel_id = ""
			_grabbed_timeline = false
			_grabbed_node_card = ""
		_hide_laser_visuals()
		_last_cursor_active = false
		_prev_dom_trigger = dom_trigger
		return
	_last_ray_origin_world = ray_origin
	_last_ray_dir_world = ray_dir

	# 2. Strict Pointer Priority #1 & #2: SpatialWindowManager Direct Touch (<0.16m) & UI Panel Raycast + Handle Bar Detach
	if input_router != null:
		input_router.set_ui_pointer_blocked(false)
	if _win_mgr != null:
		_win_mgr.hide_all_cursors()
		if _grabbed_ref_board != null and is_instance_valid(_grabbed_ref_board):
			if dom_grip:
				if input_router != null:
					input_router.set_ui_pointer_blocked(true)
				var ref_xf: Transform3D = dom_ctrl.global_transform * _grabbed_ref_offset
				if ref_xf.is_finite():
					_grabbed_ref_board.global_transform = ref_xf
				_prev_dom_trigger = dom_trigger
				return
			else:
				_grabbed_ref_board = null

		if not _grabbed_panel_id.is_empty():
			if dom_grip:
				if input_router != null:
					input_router.set_ui_pointer_blocked(true)
				var panel_xf: Transform3D = dom_ctrl.global_transform * _grabbed_panel_offset
				if panel_xf.is_finite():
					_win_mgr.pin_panel_in_world(_grabbed_panel_id, panel_xf)
				_prev_dom_trigger = dom_trigger
				return
			else:
				_grabbed_panel_id = ""

		var dtouch: Dictionary = _win_mgr.find_direct_touch_panel(tip_pos, PROXIMITY_SWITCH_DIST) if tip_pos.is_finite() else {}
		if not dtouch.is_empty():
			if input_router != null:
				input_router.set_ui_pointer_blocked(true)
			var dpid: String = str(dtouch["panel_id"])
			var dhit: Vector3 = dtouch["world_hit"]
			_win_mgr.forward_pointer_event(dpid, dhit, dom_trigger, dom_trig_just_pressed, dom_trig_just_released)
			_in_proximity_mode = true
			_update_pointer_visuals(ray_origin, dhit, true, Color(0.28, 0.94, 1.0))
			_last_cursor_world = dhit
			_last_cursor_active = true
			_prev_dom_trigger = dom_trigger
			return

		# Layer 5 (mask 16) UI Panel hit: EXACT raycast FIRST (eliminates erratic volumetric cone snapping!),
		# with a tiny 1.5cm edge fallback and smooth per-panel hit interpolation.
		var ui_hit: Dictionary = {}
		var ui_space: PhysicsDirectSpaceState3D = get_world_3d().direct_space_state
		if ui_space != null and ray_origin.is_finite() and ray_dir.is_finite() and ray_dir.length_squared() > 1e-8:
			var uq := PhysicsRayQueryParameters3D.create(ray_origin, ray_origin + ray_dir * 6.0, 16)
			uq.collide_with_areas = true
			uq.collide_with_bodies = true
			ui_hit = ui_space.intersect_ray(uq)
		if ui_hit.is_empty() and ray_origin.is_finite() and ray_dir.is_finite() and ray_dir.length_squared() > 1e-8:
			ui_hit = _cast_volumetric_layer_hit(ray_origin, ray_dir, 6.0, 16, 0.015, 1.5)
		if not ui_hit.is_empty():
			if input_router != null:
				input_router.set_ui_pointer_blocked(true)
			var ucol: Object = ui_hit.get("collider", null)
			var uhit_p: Vector3 = ui_hit.get("position", tip_pos)
			if ucol != null and ucol.has_meta(&"sb_render_hide_btn"):
				_ui_smooth_panel_id = ""
				_update_pointer_visuals(ray_origin, uhit_p, true, Color(1.0, 0.42, 0.36))
				if dom_trig_just_pressed:
					var rpanel: Object = ucol.get_meta(&"sb_render_hide_btn")
					if rpanel != null and rpanel.has_method(&"set_result_quad_visible"):
						rpanel.call(&"set_result_quad_visible", false)
					if input_router != null:
						input_router.trigger_haptic(true, 180.0, 0.30, 0.025)
				_prev_dom_trigger = dom_trigger
				return
			if ucol != null and ucol.has_meta(&"sb_ref_board") and ucol is Node3D:
				_ui_smooth_panel_id = ""
				_update_pointer_visuals(ray_origin, uhit_p, true, Color(0.32, 0.94, 0.80))
				if dom_grip:
					_grabbed_ref_board = ucol as Node3D
					_grabbed_ref_offset = dom_ctrl.global_transform.affine_inverse() * _grabbed_ref_board.global_transform
				_prev_dom_trigger = dom_trigger
				return
			if ucol != null and ucol.has_meta(&"sb_panel_handle_id") and dom_grip:
				_ui_smooth_panel_id = ""
				var hpid: String = str(ucol.get_meta(&"sb_panel_handle_id"))
				var hp := _win_mgr.get_panel(hpid)
				if hp != null:
					_grabbed_panel_id = hpid
					_grabbed_panel_offset = dom_ctrl.global_transform.affine_inverse() * hp.global_transform
					if input_router != null:
						input_router.trigger_haptic(true, 180.0, 0.30, 0.025)
					_prev_dom_trigger = dom_trigger
					return
			if ucol != null and ucol.has_meta(&"sb_panel_id"):
				var pid: String = str(ucol.get_meta(&"sb_panel_id"))
				if pid == _ui_smooth_panel_id and _ui_smooth_hit.distance_to(uhit_p) <= 0.12:
					_ui_smooth_hit = _ui_smooth_hit.lerp(uhit_p, 0.45)
				else:
					_ui_smooth_hit = uhit_p
				_ui_smooth_panel_id = pid
				uhit_p = _ui_smooth_hit
				if dom_trig_just_pressed:
					_win_mgr.bring_panel_to_front(pid)
				_win_mgr.forward_pointer_event(pid, uhit_p, dom_trigger, dom_trig_just_pressed, dom_trig_just_released)
				_in_proximity_mode = false
				_update_pointer_visuals(ray_origin, uhit_p, true, Color(0.28, 0.88, 1.0))
				_last_cursor_world = uhit_p
				_last_cursor_active = true
				_prev_dom_trigger = dom_trigger
				return
		else:
			_ui_smooth_panel_id = ""

	# 2b. Spatial Node Graph (Layer 128) & Spatial Timeline (Layer 256) Interactions
	if _process_v2_node_and_timeline(dom_ctrl, ray_origin, ray_dir, tip_pos, dom_grip, dom_trigger, dom_trig_just_pressed, dom_trig_just_released, multi_select_held):
		_prev_dom_trigger = dom_trigger
		return

	# 2c. Strict Pointer Priority #3: Unified 3D Transform Gizmo (blocked during Weight Paint or active direct Object Grab!)
	var wp_transform_locked: bool = (_active_tool == "weight_paint") or (_uv_paint != null and _uv_paint.active_mode == "weight_paint")
	var gizmo_interact: bool = dom_grip if _quasimodal_grip_active else (dom_grip or dom_trigger)
	if not wp_transform_locked and _grabbed_object_id.is_empty() and _process_v2_gizmo_handles(dom_ctrl, ray_origin, ray_dir, tip_pos, gizmo_interact, dom_stick, delta):
		_prev_dom_trigger = dom_trigger
		return

	# 2c-bis. Spring-Loaded Quasimodal Grip:
	# While in `select` or `orb_select` with a valid object, bone, or sub-element selection,
	# holding Dominant Grip (off-gizmo, off-UI) immediately initiates Free Move (or Free Pose Rotate in POSE mode) and auto-returns on release!
	var sel_mode_qm: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
	if dom_grip and not pal_grip and (_active_tool in ["select", "orb_select"]) and not _selected_object_id.is_empty():
		var tnode_qm: Node3D = _mesh_builder.get_object_node(_selected_object_id) if _mesh_builder != null else null
		var arm_edit_qm: bool = _is_editing_armature_bones()
		var arm_pose_qm: bool = _is_posing_armature()
		var arm_has_bone_qm: bool = (not (arm_edit_qm or arm_pose_qm)) or (_armature_mgr != null and not _armature_mgr.active_bone_name.is_empty())
		var has_sub_qm: bool = (_mesh_builder != null and _mesh_builder.get_subobject_selection_count() > 0) or (_topo_overlay != null and _topo_overlay.get_selected_count(_selected_object_id, sel_mode_qm) > 0)
		if tnode_qm != null and arm_has_bone_qm and (sel_mode_qm == "object" or has_sub_qm):
			_quasimodal_grip_active = true
			_quasimodal_return_tool = _active_tool
			_begin_gizmo_drag("rotate" if arm_pose_qm else "move", "free", Vector3.ZERO, dom_ctrl, tnode_qm, sel_mode_qm)
			_prev_dom_trigger = dom_trigger
			return

	# 2d. Legacy Hand Palette interaction (when visible)
	if _palette != null and _palette.visible and _palette.is_menu_open:
		var pal_hit: Dictionary = _palette.process_pointer_ray(ray_origin, ray_dir, dom_trigger, dom_grip)
		if bool(pal_hit.get("hit", false)):
			var hit_p: Vector3 = pal_hit.get("hit_pos", tip_pos)
			_in_proximity_mode = tip_pos.distance_to(hit_p) < PROXIMITY_SWITCH_DIST
			_update_pointer_visuals(ray_origin, hit_p, true, Color(0.28, 0.86, 1.0))
			_last_cursor_world = hit_p
			_last_cursor_active = true
			_prev_dom_trigger = dom_trigger
			return

	# 3. Milestone 4: Floating Live Blender Window Portal interaction
	if _portal != null and _portal.visible and _portal.is_portal_open:
		var port_hit: Dictionary = _portal.process_pointer_ray(ray_origin, ray_dir, dom_trigger, multi_select_held, dom_stick.y)
		if bool(port_hit.get("hit", false)):
			var phit: Vector3 = port_hit.get("hit_pos", tip_pos)
			_in_proximity_mode = false
			_update_pointer_visuals(ray_origin, phit, true, Color(1.0, 0.72, 0.22))
			_last_cursor_world = phit
			_last_cursor_active = true
			_prev_dom_trigger = dom_trigger
			return

	# 4. Milestone 3: 3D Mid-Air Curve/Tube Drawing Mode (`curve_draw`)
	if _active_tool == "curve_draw":
		_handle_3d_curve_drawing(tip_pos, dom_trigger, dom_stick, delta)
		_prev_dom_trigger = dom_trigger
		return
	elif _drawing_curve:
		_commit_curve_stroke()

	# 4a. Blender 5.3 Grease Pencil 3 Drawing (`gp3_draw`)
	if _active_tool == "gp3_draw":
		_handle_gp3_drawing(tip_pos, dom_trigger, dom_stick, delta)
		_prev_dom_trigger = dom_trigger
		return
	elif _drawing_gp3:
		_commit_gp3_stroke()

	# 4a2. 3D Tape Measure (`measure`)
	if _active_tool == "measure":
		_handle_tape_measure(ray_origin, ray_dir, tip_pos, dom_trigger, dom_trig_just_pressed)
		_prev_dom_trigger = dom_trigger
		return

	# 4a3. Phase 5 3D Texture Paint & Weight Paint (strictly router-driven; never triggers selection!)
	if _active_tool in ["texture_paint", "weight_paint"]:
		var phit_d: Dictionary = _uv_paint.update_hover_cursor(ray_origin, ray_dir) if _uv_paint != null else {}
		var has_p: bool = not phit_d.is_empty()
		var p_pt: Vector3 = phit_d.get("position", ray_origin + ray_dir * 2.0) if has_p else (ray_origin + ray_dir * 2.0)
		var p_col: Color = Color(1.0, 0.62, 0.16) if _active_tool == "weight_paint" else Color(0.28, 0.96, 0.78)
		_in_proximity_mode = false
		_update_pointer_visuals(ray_origin, p_pt, has_p, p_col)
		_last_cursor_world = p_pt
		_last_cursor_active = true
		_prev_dom_trigger = dom_trigger
		return

	# 4b. Resizable 3D Orb Select (`orb_select`): Trigger adds or removes, Stick U/D resizes, A Radial switches Add/Remove/Clear!
	if _active_tool == "orb_select":
		_handle_orb_select(dom_ctrl, tip_pos, ray_origin, ray_dir, dom_trigger, dom_trig_just_pressed, dom_stick, delta)
		_prev_dom_trigger = dom_trigger
		return
	elif _select_orb_sphere != null:
		_select_orb_sphere.visible = false
		if _select_orb_label != null:
			_select_orb_label.visible = false

	# 5. Discreet Transform Mode (`move`/`rotate`/`scale`/`pose`):
	#    In Object Mode `move`, off-handle direct grip enters `_try_begin_object_grab()` (enabling Clone-Pull,
	#    Stamp Duplicate, Hand-Lock wrist rotation, Stick Reel, Drag-to-Slot, Bone Snap & Camera Shutter),
	#    while gizmo handle hits already entered `_begin_gizmo_drag()` in Priority #3 above!
	var sel_mode: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
	var transform_tool_active: bool = _active_tool in ["move", "rotate", "scale", "pose"]
	if dom_grip and not pal_grip and transform_tool_active:
		var arm_edit_grip: bool = _is_editing_armature_bones()
		var arm_pose_grip: bool = _is_posing_armature() or (_active_tool == "pose")
		if _posing_bone and not arm_edit_grip:
			_update_bone_pose(dom_ctrl, multi_select_held, delta)
		elif arm_pose_grip and (not arm_edit_grip) and _try_begin_bone_pose(dom_ctrl, ray_origin, ray_dir):
			pass
		elif sel_mode == "object" and _active_tool == "move" and not arm_edit_grip and not arm_pose_grip:
			if _grabbed_object_id.is_empty():
				if not _clone_pull_dispatched_this_grip:
					_try_begin_object_grab(dom_ctrl, ray_origin, ray_dir, tip_pos)
			else:
				_update_object_grab(dom_ctrl, ray_dir, dom_stick, delta)
				if dom_trigger and not _prev_dom_trigger:
					stamp_duplicate_requested.emit(_grabbed_object_id)
					if input_router != null:
						input_router.trigger_haptic(true, 220.0, 0.45, 0.03)
				_hide_laser_visuals()
				_prev_dom_trigger = dom_trigger
				return
		elif _active_tool in ["move", "rotate", "scale"] and not _selected_object_id.is_empty():
			# Off-handle Grip initiates clean FREE transform for Rotate/Scale or Edit/Armature modes!
			var tnode: Node3D = _mesh_builder.get_object_node(_selected_object_id) if _mesh_builder != null else null
			var arm_bone_ok: bool = (not arm_edit_grip) or (_armature_mgr != null and not _armature_mgr.active_bone_name.is_empty())
			var has_sub_sel: bool = _mesh_builder.get_subobject_selection_count() > 0 or (_topo_overlay != null and _topo_overlay.get_selected_count(_selected_object_id, sel_mode) > 0)
			if tnode != null and arm_bone_ok and (sel_mode == "object" or has_sub_sel):
				_begin_gizmo_drag(_active_tool, "free", Vector3.ZERO, dom_ctrl, tnode, sel_mode)
				_prev_dom_trigger = dom_trigger
				return
	else:
		_clone_pull_dispatched_this_grip = false
		if _posing_bone:
			_end_bone_pose(multi_select_held)
		if not _grabbed_object_id.is_empty():
			_end_object_grab(true)
		if _subobj_grabbing:
			_end_subobject_grab(true)
		_process_dominant_thumbstick_tools(dom_stick, delta)

	# 6. Scene Raycast & Proximity Pointer Switching
	var hit: Dictionary = _cast_scene_ray(ray_origin, ray_dir, RAY_LENGTH)
	var hit_point: Vector3 = ray_origin + ray_dir * 2.5
	var hit_normal: Vector3 = Vector3.UP
	var has_hit: bool = not hit.is_empty()
	if has_hit:
		hit_point = hit.get("position", hit_point)
		hit_normal = hit.get("normal", Vector3.UP)

	# 7. Milestone 3 & Phase 2: 6-DoF Volumetric Sculpt Brushes (`sculpt`, `sculpt_draw`, `sculpt_clay`, `sculpt_inflate`, `sculpt_grab`, `sculpt_smooth`, `sculpt_crease`)
	if _active_tool == "sculpt" or _active_tool.begins_with("sculpt_"):
		_handle_sculpt_brush(hit, has_hit, hit_point, hit_normal, dom_trigger, dom_stick, delta)
		_update_pointer_visuals(ray_origin, hit_point, has_hit, Color(0.96, 0.42, 0.68))
		_last_cursor_world = hit_point
		_last_cursor_active = true
		_prev_dom_trigger = dom_trigger
		return
	elif _sculpting:
		_end_sculpt_stroke(true)
	if _qol_tools != null:
		_qol_tools.update_surface_brush_ring(false, Vector3.ZERO, Vector3.UP, 0.1)

	var dist_to_surface: float = tip_pos.distance_to(hit_point) if has_hit else RAY_LENGTH
	_in_proximity_mode = has_hit and dist_to_surface < PROXIMITY_SWITCH_DIST
	var ray_color: Color = Color(1.0, 0.72, 0.22) if _active_tool != "select" else Color(0.45, 0.88, 1.0)
	_update_pointer_visuals(ray_origin, hit_point, has_hit, ray_color)
	_last_cursor_world = tip_pos if _in_proximity_mode else hit_point
	_last_cursor_active = true

	# 8. Live Armature Joint Hover Highlight + Trigger Execution (STRICTLY Select tool only!)
	if (_is_editing_armature_bones() or _is_posing_armature()) and not _selected_object_id.is_empty() and _mesh_builder != null:
		var hover_bp: Dictionary = _mesh_builder.pick_armature_bone_by_ray(_selected_object_id, ray_origin, ray_dir)
		if bool(hover_bp.get("hit", false)):
			_mesh_builder.set_hovered_bone_joint(_selected_object_id, str(hover_bp.get("bone_name", "")), str(hover_bp.get("part", "body")))
		else:
			_mesh_builder.set_hovered_bone_joint("", "", "")
	elif _mesh_builder != null:
		_mesh_builder.set_hovered_bone_joint("", "", "")

	# In Armature Edit / Pose Mode, allow Trigger off-gizmo to pick bones even when Move/Rotate/Scale tool is active!
	if (_is_editing_armature_bones() or _is_posing_armature()) and (_active_tool in ["select", "move", "rotate", "scale", "pose"]) and dom_trigger and not _prev_dom_trigger and not _selected_object_id.is_empty() and _mesh_builder != null:
		var additive_b: bool = multi_select_held or _multi_select_mode or (_palette != null and _palette.is_multi_select_enabled())
		var bpick_any: Dictionary = _mesh_builder.pick_armature_bone_by_ray(_selected_object_id, ray_origin, ray_dir)
		if bool(bpick_any.get("hit", false)):
			bone_selected.emit(_selected_object_id, str(bpick_any.get("bone_name", "")), str(bpick_any.get("part", "body")), additive_b)
			if input_router != null:
				input_router.trigger_haptic(true, 220.0, 0.26, 0.018)
			_prev_dom_trigger = dom_trigger
			return

	if _active_tool == "select" and dom_trigger and not _prev_dom_trigger:
		var additive: bool = multi_select_held or _multi_select_mode or (_palette != null and _palette.is_multi_select_enabled())
		# In Armature Edit / Pose Mode, check analytical ray-to-bone joint picker FIRST so Head/Tail spheres never get occluded by Body capsules!
		if (_is_editing_armature_bones() or _is_posing_armature()) and not _selected_object_id.is_empty() and _mesh_builder != null:
			var bpick: Dictionary = _mesh_builder.pick_armature_bone_by_ray(_selected_object_id, ray_origin, ray_dir)
			if bool(bpick.get("hit", false)):
				bone_selected.emit(_selected_object_id, str(bpick.get("bone_name", "")), str(bpick.get("part", "body")), additive)
				if input_router != null:
					input_router.trigger_haptic(true, 220.0, 0.26, 0.018)
				_prev_dom_trigger = dom_trigger
				return
		# In Edit Mode Vertex/Edge select, check direct world-space ray-to-vertex/edge hit FIRST so corner vertices never miss!
		if sel_mode in ["vertex", "edge"] and not _selected_object_id.is_empty() and _mesh_builder != null:
			var rpick: Dictionary = _mesh_builder.pick_subobject_by_ray(_selected_object_id, ray_origin, ray_dir, additive, 0.052)
			if bool(rpick.get("hit", false)):
				subobject_picked.emit(_selected_object_id, sel_mode, _mesh_builder.get_subobject_selection_count())
				if input_router != null:
					input_router.trigger_haptic(true, 210.0, 0.24, 0.016)
				_prev_dom_trigger = dom_trigger
				return
		# Object Mode: use piercing raycast + analytical armature check so enclosed armatures & nested shapes can always be clicked or Shift-selected!
		if sel_mode == "object" and not _is_editing_armature_bones() and not _is_posing_armature() and _mesh_builder != null:
			var picked_vr: Dictionary = _mesh_builder.pick_object_by_piercing_ray(
				ray_origin,
				ray_dir,
				RAY_LENGTH,
				get_world_3d().direct_space_state,
				_selected_object_id,
				_mesh_builder.get_selected_object_ids(),
				additive,
				1 | 2
			)
			if picked_vr.is_empty():
				if not additive:
					quick_action_requested.emit("clear_selection")
			elif bool(picked_vr.get("is_peer_frustum", false)):
				peer_frustum_clicked.emit(str(picked_vr.get("peer_frustum_id", "")))
			else:
				var oid_vr: String = str(picked_vr.get("oid", ""))
				if not oid_vr.is_empty():
					_selected_object_id = oid_vr
					if additive:
						object_multi_selected.emit(oid_vr, true)
					else:
						object_selected.emit(oid_vr)
			_prev_dom_trigger = dom_trigger
			return

		if not has_hit:
			if not additive:
				quick_action_requested.emit("clear_selection")
		else:
			var collider: Object = hit.get("collider", null)
			if collider != null and collider.has_meta(&"sb_peer_frustum_id"):
				peer_frustum_clicked.emit(str(collider.get_meta(&"sb_peer_frustum_id")))
			elif collider != null and collider.has_meta(&"sb_object_id"):
				var oid: String = str(collider.get_meta(&"sb_object_id"))
				var in_arm_mode: bool = _is_editing_armature_bones() or _is_posing_armature()
				var is_bone_hit: bool = collider.has_meta(&"sb_bone_name")
				# In Armature Pose/Edit Bones mode, never let a stray ray hit on a skinned child mesh drop out of Pose/Edit!
				if in_arm_mode and not is_bone_hit and oid != _selected_object_id:
					if _mesh_builder != null and _mesh_builder.get_bound_armature_id(oid) == _selected_object_id:
						_prev_dom_trigger = dom_trigger
						return
				if sel_mode == "object" and not in_arm_mode:
					_selected_object_id = oid
					if additive:
						object_multi_selected.emit(oid, true)
					else:
						object_selected.emit(oid)
				elif oid != _selected_object_id and not in_arm_mode:
					_selected_object_id = oid
					object_selected.emit(oid)

				if is_bone_hit and in_arm_mode:
					var bname: String = str(collider.get_meta(&"sb_bone_name"))
					var bpart: String = str(collider.get_meta(&"sb_bone_part", "body"))
					bone_selected.emit(oid, bname, bpart, additive)
					if input_router != null:
						input_router.trigger_haptic(true, 220.0, 0.26, 0.018)
				elif sel_mode != "object":
					var picked_ok: bool = _mesh_builder.pick_subobject_at_world_point(oid, hit_point, hit_normal, additive)
					if picked_ok:
						subobject_picked.emit(oid, sel_mode, _mesh_builder.get_subobject_selection_count())
						if input_router != null:
							input_router.trigger_haptic(true, 210.0, 0.24, 0.016)

	_prev_dom_trigger = dom_trigger


# ---------------------------------------------------------------------------
# Milestone 3: 3D Mid-Air Curves, 6-DoF Sculpting, & 6-DoF Bone Posing
# ---------------------------------------------------------------------------

func _handle_3d_curve_drawing(tip_pos: Vector3, trigger: bool, dom_stick: Vector2, delta: float) -> void:
	_in_proximity_mode = true
	_proximity_tip.visible = true
	_hide_laser_visuals()
	_last_cursor_world = tip_pos
	_last_cursor_active = true

	if _palette != null and absf(dom_stick.y) > 0.22:
		_palette.set_parameter_value(_palette.get_parameter_value() + dom_stick.y * 0.55 * delta)

	if trigger:
		if not _drawing_curve:
			_drawing_curve = true
			_curve_points_world = PackedVector3Array([tip_pos])
		elif _curve_points_world.is_empty() or _curve_points_world[_curve_points_world.size() - 1].distance_to(tip_pos) >= 0.035:
			_curve_points_world.append(tip_pos)
			_redraw_curve_preview()
	elif _drawing_curve:
		_commit_curve_stroke()


func _redraw_curve_preview() -> void:
	_curve_preview_imm.clear_surfaces()
	if _curve_points_world.size() < 2:
		return
	_curve_preview_imm.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
	for p in _curve_points_world:
		_curve_preview_imm.surface_add_vertex(p)
	_curve_preview_imm.surface_end()
	_curve_preview_mesh.visible = true


func _commit_curve_stroke() -> void:
	_drawing_curve = false
	_curve_preview_imm.clear_surfaces()
	_curve_preview_mesh.visible = false
	if _curve_points_world.size() < 2:
		return
	var inv_w: Transform3D = _world_root.global_transform.affine_inverse()
	var pts_local: Array = []
	for p in _curve_points_world:
		var lp: Vector3 = inv_w * p
		pts_local.append([lp.x, lp.y, lp.z])
	var rad: float = _palette.get_tool_mapped_amount() if _palette != null else 0.035
	curve_stroke_committed.emit(pts_local, rad)
	_curve_points_world = PackedVector3Array()


func _handle_gp3_drawing(tip_pos: Vector3, trigger: bool, dom_stick: Vector2, delta: float) -> void:
	_in_proximity_mode = true
	_proximity_tip.visible = true
	_hide_laser_visuals()
	_last_cursor_world = tip_pos
	_last_cursor_active = true

	if absf(dom_stick.y) > 0.22:
		_gp3_stroke_radius = clampf(_gp3_stroke_radius + dom_stick.y * 0.08 * delta, 0.004, 0.25)

	var pressure: float = input_router.get_dominant_trigger_pressure() if input_router != null else (1.0 if trigger else 0.0)
	if trigger or pressure > 0.14:
		if not _drawing_gp3:
			_drawing_gp3 = true
			_gp3_points_world = PackedVector3Array([tip_pos])
			_gp3_pressures = [clampf(pressure, 0.2, 1.0)]
		elif _gp3_points_world.is_empty() or _gp3_points_world[_gp3_points_world.size() - 1].distance_to(tip_pos) >= 0.024:
			_gp3_points_world.append(tip_pos)
			_gp3_pressures.append(clampf(pressure, 0.2, 1.0))
			_curve_preview_imm.clear_surfaces()
			if _gp3_points_world.size() >= 2:
				_curve_preview_imm.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
				for p in _gp3_points_world:
					_curve_preview_imm.surface_add_vertex(p)
				_curve_preview_imm.surface_end()
				_curve_preview_mesh.visible = true
	elif _drawing_gp3:
		_commit_gp3_stroke()


func _commit_gp3_stroke() -> void:
	_drawing_gp3 = false
	_curve_preview_imm.clear_surfaces()
	_curve_preview_mesh.visible = false
	if _gp3_points_world.size() < 2:
		_gp3_points_world = PackedVector3Array()
		_gp3_pressures.clear()
		return
	var inv_w: Transform3D = _world_root.global_transform.affine_inverse()
	var pts_local: Array = []
	for p in _gp3_points_world:
		var lp: Vector3 = inv_w * p
		pts_local.append([lp.x, lp.y, lp.z])
	gp3_stroke_committed.emit(pts_local, _gp3_pressures.duplicate(), _gp3_stroke_radius)
	_gp3_points_world = PackedVector3Array()
	_gp3_pressures.clear()


func _handle_tape_measure(ray_origin: Vector3, ray_dir: Vector3, tip_pos: Vector3, trigger: bool, just_pressed: bool) -> void:
	var hit: Dictionary = _cast_scene_ray(ray_origin, ray_dir, RAY_LENGTH)
	var has_hit: bool = not hit.is_empty()
	var pt: Vector3 = (hit.get("position", tip_pos) as Vector3) if has_hit else tip_pos
	_in_proximity_mode = not has_hit
	_update_pointer_visuals(ray_origin, pt, has_hit, Color(1.0, 0.90, 0.24))
	_last_cursor_world = pt
	_last_cursor_active = true
	if just_pressed:
		_measuring = true
		_measure_start_world = pt
	if _measuring and trigger and _gizmo != null:
		_gizmo.set_tape_measure(_measure_start_world, pt, true)


func _active_sculpt_brush_name() -> String:
	if not _sculpt_brush_override.is_empty():
		return "clay_strips" if _sculpt_brush_override == "clay" else _sculpt_brush_override
	if _active_tool.begins_with("sculpt_"):
		var b: String = _active_tool.substr(7)
		return "clay_strips" if b == "clay" else b
	var pb: String = _palette.get_sculpt_brush() if _palette != null else "clay_strips"
	return "clay_strips" if pb == "clay" else pb


func _handle_sculpt_brush(hit: Dictionary, has_hit: bool, hit_point: Vector3, hit_normal: Vector3, trigger: bool, dom_stick: Vector2, delta: float) -> void:
	if absf(dom_stick.y) > 0.22:
		_sculpt_radius = clampf(_sculpt_radius + dom_stick.y * 0.35 * delta, 0.04, 0.75)
	if absf(dom_stick.x) > 0.22:
		_sculpt_strength = clampf(_sculpt_strength + dom_stick.x * 0.75 * delta, 0.05, 1.50)

	var radius: float = _sculpt_radius
	var pressure: float = input_router.get_dominant_trigger_pressure() if input_router != null else (1.0 if trigger else 0.0)
	var strength: float = _sculpt_strength * (0.25 + 0.75 * clampf(pressure, 0.0, 1.0))
	var invert: bool = (input_router != null and input_router.is_modifier_held()) or (_palette != null and _palette.is_sculpt_invert_enabled())
	_sculpt_brush_sphere.visible = has_hit
	if has_hit:
		_sculpt_brush_sphere.global_position = hit_point
		_sculpt_brush_sphere.global_basis = Basis.from_scale(Vector3.ONE * radius)
		var sbmat: StandardMaterial3D = _sculpt_brush_sphere.material_override as StandardMaterial3D
		if sbmat != null:
			var base_c: Color = Color(0.28, 0.72, 1.0) if invert else Color(0.96, 0.38, 0.65)
			sbmat.albedo_color = Color(base_c.r, base_c.g, base_c.b, lerpf(0.14, 0.48, clampf(_sculpt_strength / 1.5, 0.0, 1.0)))
	if _qol_tools != null:
		var hit_norm: Vector3 = hit.get("normal", Vector3.UP) as Vector3 if has_hit else Vector3.UP
		var ring_c: Color = Color(0.28, 0.72, 1.0, 0.90) if invert else Color(0.98, 0.42, 0.72, 0.92)
		_qol_tools.update_surface_brush_ring(has_hit, hit_point, hit_norm, radius, ring_c)

	if (trigger or pressure > 0.14) and has_hit:
		var col: Object = hit.get("collider", null)
		if col != null and col.has_meta(&"sb_object_id"):
			var oid: String = str(col.get_meta(&"sb_object_id"))
			if not _sculpting:
				_sculpting = true
				_sculpt_target_id = oid
				_sculpt_pts_local.clear()
				_sculpt_norms_local.clear()
				_sculpt_stream_accum = 0.0
				_sculpt_streamed = false
				object_selected.emit(oid)
				object_lease_requested.emit(oid)

			var inv_w: Transform3D = _world_root.global_transform.affine_inverse()
			var lp: Vector3 = inv_w * hit_point
			var ln: Vector3 = (inv_w.basis * hit_normal).normalized()
			_sculpt_pts_local.append([lp.x, lp.y, lp.z])
			_sculpt_norms_local.append([ln.x, ln.y, ln.z])

			_sculpt_stream_accum += delta
			if _sculpt_stream_accum >= 0.08 and not _sculpt_pts_local.is_empty():
				_sculpt_stream_accum = 0.0
				_sculpt_streamed = true
				_flush_sculpt_stroke(false, strength, invert)
	elif _sculpting:
		_end_sculpt_stroke(true, strength, invert)


func _end_sculpt_stroke(commit: bool, eff_strength: float = -1.0, invert_override: bool = false) -> void:
	if not _sculpting:
		return
	var target_oid: String = _sculpt_target_id
	if commit and not _sculpt_pts_local.is_empty():
		_flush_sculpt_stroke(true, eff_strength, invert_override)
	elif _sculpt_streamed and not target_oid.is_empty():
		# Close Blender open drag-undo transaction with an empty final marker when prior packets streamed
		var brush: String = _active_sculpt_brush_name()
		var w_scale: float = maxf(0.01, _world_root.global_basis.get_scale().x) if _world_root != null else 1.0
		var sym_x: bool = (_gizmo != null and _gizmo.symmetry_x) or (_palette != null and _palette.is_symmetry_x_enabled())
		sculpt_stroke_requested.emit(target_oid, brush, [], [], _sculpt_radius / w_scale, _sculpt_strength, sym_x, invert_override, true)
	if not target_oid.is_empty():
		object_lease_released.emit(target_oid)
	_sculpting = false
	_sculpt_target_id = ""
	_sculpt_streamed = false
	_sculpt_pts_local.clear()
	_sculpt_norms_local.clear()
	if _sculpt_brush_sphere != null:
		_sculpt_brush_sphere.visible = false


func _flush_sculpt_stroke(record_undo: bool, eff_strength: float = -1.0, invert_override: bool = false) -> void:
	if _sculpt_target_id.is_empty() or _sculpt_pts_local.is_empty():
		return
	var brush: String = _active_sculpt_brush_name()
	var w_scale: float = maxf(0.01, _world_root.global_basis.get_scale().x)
	var radius: float = _sculpt_radius / w_scale
	var strength: float = eff_strength if eff_strength > 0.0 else _sculpt_strength
	var sym_x: bool = (_gizmo != null and _gizmo.symmetry_x) or (_palette != null and _palette.is_symmetry_x_enabled())
	var inv: bool = invert_override or (_palette != null and _palette.is_sculpt_invert_enabled())
	sculpt_stroke_requested.emit(
		_sculpt_target_id, brush, _sculpt_pts_local.duplicate(), _sculpt_norms_local.duplicate(),
		radius, strength, sym_x, inv, record_undo
	)
	_sculpt_pts_local.clear()
	_sculpt_norms_local.clear()


func _try_begin_bone_pose(dom_ctrl: XRController3D, ray_origin: Vector3, ray_dir: Vector3) -> bool:
	# Strictly require Pose Mode or Pose tool — never hijack Object Mode Move/Rotate/Scale (especially Armature + Mesh multi-select)!
	if not (_is_posing_armature() or _active_tool == "pose"):
		return false
	# In Pose Mode, check analytical bone picker first (works even with Move/Rotate tool or directly on active bone!)
	if _is_posing_armature() and not _selected_object_id.is_empty() and _mesh_builder != null:
		var bpick: Dictionary = _mesh_builder.pick_armature_bone_by_ray(_selected_object_id, ray_origin, ray_dir)
		var bname: String = str(bpick.get("bone_name", "")) if bool(bpick.get("hit", false)) else (_armature_mgr.active_bone_name if _armature_mgr != null else "")
		if not bname.is_empty():
			if bool(bpick.get("hit", false)) and _armature_mgr != null and bname != _armature_mgr.active_bone_name:
				bone_selected.emit(_selected_object_id, bname, "body", false)
			_posing_bone = true
			_pose_armature = _selected_object_id
			_pose_bone_name = bname
			_pose_last_hand_pos = dom_ctrl.global_position
			_pose_last_hand_rot = dom_ctrl.global_transform.basis.orthonormalized().get_rotation_quaternion()
			_pose_accum_pos = Vector3.ZERO
			_pose_accum_rot = Quaternion.IDENTITY
			_pose_stream_accum = 0.0
			return true
	var hit: Dictionary = _cast_layer_ray(ray_origin, ray_dir, 4.0, 1 | 2 | SpatialArmatureManager.BONE_COLLISION_LAYER)
	if hit.is_empty():
		return false
	var col: Object = hit.get("collider", null)
	if col == null or not col.has_meta(&"sb_bone_name"):
		return false
	_posing_bone = true
	_pose_armature = str(col.get_meta(&"sb_bone_armature", col.get_meta(&"sb_armature_id", "")))
	_pose_bone_name = str(col.get_meta(&"sb_bone_name"))
	_pose_last_hand_pos = dom_ctrl.global_position
	_pose_last_hand_rot = dom_ctrl.global_transform.basis.orthonormalized().get_rotation_quaternion()
	_pose_accum_pos = Vector3.ZERO
	_pose_accum_rot = Quaternion.IDENTITY
	_pose_stream_accum = 0.0
	return true


func _update_bone_pose(dom_ctrl: XRController3D, keyframe_btn: bool, delta: float) -> void:
	if not _is_controller_pose_valid(dom_ctrl):
		return
	var cur_pos: Vector3 = dom_ctrl.global_position
	var cur_rot: Quaternion = dom_ctrl.global_transform.basis.orthonormalized().get_rotation_quaternion()
	var inv_w_basis: Basis = _world_root.global_transform.basis.inverse()
	var world_rot_q: Quaternion = inv_w_basis.orthonormalized().get_rotation_quaternion()
	var hand_dq_w: Quaternion = (cur_rot * _pose_last_hand_rot.inverse()).normalized()
	var dq_wr: Quaternion = (world_rot_q * hand_dq_w * world_rot_q.inverse()).normalized()
	var dp_wr: Vector3 = inv_w_basis * (cur_pos - _pose_last_hand_pos)
	_pose_last_hand_pos = cur_pos
	_pose_last_hand_rot = cur_rot
	_pose_accum_rot = (dq_wr * _pose_accum_rot).normalized()
	if _active_tool == "move":
		_pose_accum_pos += dp_wr
	_pose_stream_accum += delta
	# Live ~33 Hz streaming during active drag!
	if _pose_stream_accum >= 0.03 and (absf(_pose_accum_rot.get_angle()) > 0.004 or _pose_accum_pos.length_squared() > 1e-6):
		_pose_stream_accum = 0.0
		bone_pose_transform_requested.emit(_pose_armature, _pose_bone_name, _pose_accum_pos, _pose_accum_rot, Vector3.ONE, keyframe_btn, false)
		_pose_accum_pos = Vector3.ZERO
		_pose_accum_rot = Quaternion.IDENTITY


func _end_bone_pose(keyframe_btn: bool) -> void:
	if not _posing_bone:
		return
	_posing_bone = false
	if not _pose_armature.is_empty() and not _pose_bone_name.is_empty():
		bone_pose_transform_requested.emit(_pose_armature, _pose_bone_name, _pose_accum_pos, _pose_accum_rot, Vector3.ONE, keyframe_btn, true)
	_pose_accum_pos = Vector3.ZERO
	_pose_accum_rot = Quaternion.IDENTITY


# ---------------------------------------------------------------------------
# Context-Aware Dominant Thumbstick, Sub-Object Grab, Object Grab, World Scale
# ---------------------------------------------------------------------------

func _acquire_stick_leases(ids: Array[String]) -> void:
	for id in ids:
		if not id.is_empty() and not (id in _stick_leased_ids):
			_stick_leased_ids.append(id)
			object_lease_requested.emit(id)
	if _mesh_builder != null and _mesh_builder.get_selection_mode() == "object" and not _is_editing_armature_bones() and not _is_posing_armature():
		_mesh_builder.set_active_grab_ids(ids)


func _release_stick_leases() -> void:
	for id in _stick_leased_ids:
		if not id.is_empty():
			object_lease_released.emit(id)
	_stick_leased_ids.clear()
	if _mesh_builder != null and not _gizmo_dragging and _grabbed_object_id.is_empty():
		_mesh_builder.set_active_grab_id("")


func _finish_stick_transforms(commit: bool) -> void:
	var had_any: bool = _stick_move_active or _stick_rot_active or _stick_scale_active or not _stick_leased_ids.is_empty()
	if not had_any:
		return
	var sel_m: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
	if _stick_move_active:
		_stick_move_active = false
		if commit and not _selected_object_id.is_empty():
			if _is_editing_armature_bones():
				var bn_st: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				var bp_st: String = _armature_mgr.active_bone_part if _armature_mgr != null else "body"
				if not bn_st.is_empty():
					bone_joint_moved.emit(_selected_object_id, bn_st, bp_st, _stick_move_pending, true)
			elif _is_posing_armature():
				var bn_pm: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				if not bn_pm.is_empty():
					bone_pose_transform_requested.emit(_selected_object_id, bn_pm, _stick_move_pending, Quaternion.IDENTITY, Vector3.ONE, false, true)
			elif sel_m == "object":
				_emit_current_selected_objects_transforms(true)
			else:
				subobject_move_requested.emit(_selected_object_id, _stick_move_pending, true)
		_stick_move_pending = Vector3.ZERO
		_stick_move_accum = 0.0

	if _stick_rot_active:
		_stick_rot_active = false
		if commit and not _selected_object_id.is_empty():
			if _is_posing_armature():
				var bn_pr2: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				if not bn_pr2.is_empty():
					bone_pose_transform_requested.emit(_selected_object_id, bn_pr2, Vector3.ZERO, _stick_rot_pending, Vector3.ONE, false, true)
			elif _is_editing_armature_bones():
				pass
			elif sel_m == "object":
				_emit_current_selected_objects_transforms(true)
			else:
				var locked_rf: String = _gizmo_selected_axis_id if _gizmo_selected_axis_id in ["x", "y", "z"] else ""
				var tn_rf: Node3D = _mesh_builder.get_object_node(_selected_object_id) if _mesh_builder != null else null
				var obj_rq: Quaternion = tn_rf.quaternion if tn_rf != null else Quaternion.IDENTITY
				var dq_rf: Quaternion = _prepare_vr_subobj_rotate_quat(_stick_rot_pending, locked_rf, obj_rq)
				subobject_rotate_requested.emit(_selected_object_id, dq_rf, true)
		_stick_rot_pending = Quaternion.IDENTITY
		_stick_rot_accum = 0.0

	if _stick_scale_active:
		_stick_scale_active = false
		if commit and not _selected_object_id.is_empty():
			if _is_posing_armature():
				var bn_ps2: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				if not bn_ps2.is_empty():
					bone_pose_transform_requested.emit(_selected_object_id, bn_ps2, Vector3.ZERO, Quaternion.IDENTITY, _stick_scale_pending, false, true)
			elif _is_editing_armature_bones():
				pass
			elif sel_m == "object":
				_emit_current_selected_objects_transforms(true)
			else:
				var locked_sf: String = _gizmo_selected_axis_id if _gizmo_selected_axis_id in ["x", "y", "z"] else ""
				_prepare_vr_subobj_scale_meta(locked_sf, false)
				subobject_scale_vec_requested.emit(_selected_object_id, _stick_scale_pending, true)
		_stick_scale_pending = Vector3.ONE
		_stick_scale_accum = 0.0

	_release_stick_leases()


func _process_dominant_thumbstick_tools(stick: Vector2, delta: float) -> void:
	# Proportional editing active -> Thumbstick Y resizes 3D falloff sphere live!
	if _palette != null and _palette.is_proportional_enabled() and _mesh_builder != null and _mesh_builder.get_selection_mode() != "object":
		if absf(stick.y) > 0.22:
			_proportional_radius = clampf(_proportional_radius + stick.y * 0.9 * delta, 0.08, 2.5)
			proportional_radius_changed.emit(_proportional_radius)
		_handle_snap_turn(stick.x, delta)
		return

	if _active_tool == "move" and not _selected_object_id.is_empty():
		var locked_m: String = _gizmo_selected_axis_id if _gizmo_selected_axis_id in ["x", "y", "z"] else ""
		if absf(stick.x) > 0.20:
			var sel_m: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
			var is_arm_edit_m: bool = _is_editing_armature_bones()
			var is_arm_pose_m: bool = _is_posing_armature()
			if not _stick_move_active:
				_stick_move_active = true
				_stick_move_accum = 0.0
				_stick_move_pending = Vector3.ZERO
				var m_ids: Array[String] = _get_active_object_selection_ids() if (sel_m == "object" and not is_arm_edit_m and not is_arm_pose_m) else [_selected_object_id]
				_acquire_stick_leases(m_ids)
			var ax_w: Vector3 = _gizmo.get_axis_world_direction(locked_m) if (not locked_m.is_empty() and _gizmo != null) else xr_camera.global_transform.basis.x.normalized()
			var d_wr: Vector3 = (_world_root.global_transform.basis.inverse() * (ax_w * stick.x * 1.15 * delta))
			_stick_move_pending += d_wr
			if sel_m == "object" and not is_arm_edit_m and not is_arm_pose_m and _mesh_builder != null:
				for mid in _get_active_object_selection_ids():
					var obj_n: Node3D = _mesh_builder.get_object_node(mid)
					if obj_n != null:
						obj_n.position += d_wr
			_stick_move_accum += delta
			var min_dt_m: float = 0.04 if sel_m == "object" else 0.08
			if _stick_move_accum >= min_dt_m:
				_stick_move_accum = 0.0
				if is_arm_edit_m:
					var bn_st: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
					var bp_st: String = _armature_mgr.active_bone_part if _armature_mgr != null else "body"
					if not bn_st.is_empty() and _stick_move_pending.length_squared() > 1e-8:
						bone_joint_moved.emit(_selected_object_id, bn_st, bp_st, _stick_move_pending, false)
					_stick_move_pending = Vector3.ZERO
				elif is_arm_pose_m:
					var bn_pm: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
					if not bn_pm.is_empty() and _stick_move_pending.length_squared() > 1e-8:
						bone_pose_transform_requested.emit(_selected_object_id, bn_pm, _stick_move_pending, Quaternion.IDENTITY, Vector3.ONE, false, false)
					_stick_move_pending = Vector3.ZERO
				elif sel_m == "object":
					_emit_current_selected_objects_transforms(false)
					_stick_move_pending = Vector3.ZERO
				else:
					if _stick_move_pending.length_squared() > 1e-8:
						subobject_move_requested.emit(_selected_object_id, _stick_move_pending, false)
					_stick_move_pending = Vector3.ZERO
		elif _stick_move_active:
			_finish_stick_transforms(true)
		return

	if _active_tool == "rotate" and not _selected_object_id.is_empty():
		var locked_r: String = _gizmo_selected_axis_id if _gizmo_selected_axis_id in ["x", "y", "z"] else ""
		if stick.length() > 0.20:
			var is_pose_r: bool = _is_posing_armature()
			var is_edit_arm_r: bool = _is_editing_armature_bones()
			var sel_r: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
			if not _stick_rot_active:
				_stick_rot_active = true
				_stick_rot_accum = 0.0
				_stick_rot_pending = Quaternion.IDENTITY
				var r_ids: Array[String] = _get_active_object_selection_ids() if (sel_r == "object" and not is_pose_r and not is_edit_arm_r) else [_selected_object_id]
				_acquire_stick_leases(r_ids)
			var frame_dq: Quaternion = Quaternion.IDENTITY
			if not locked_r.is_empty() and _gizmo != null:
				# Locked X/Y/Z axis -> Left/Right thumbstick spins cleanly around that selected axis!
				var ax_w: Vector3 = _gizmo.get_axis_world_direction(locked_r)
				var ax_wr: Vector3 = (_world_root.global_transform.basis.inverse() * ax_w).normalized()
				frame_dq = Quaternion(ax_wr, stick.x * 2.4 * delta).normalized()
			else:
				var yaw_q := Quaternion(Vector3.UP, stick.x * 2.2 * delta)
				var cam_right: Vector3 = xr_camera.global_transform.basis.x
				cam_right.y = 0.0
				cam_right = cam_right.normalized() if cam_right.length_squared() > 0.001 else Vector3.RIGHT
				var local_right: Vector3 = (_world_root.global_transform.basis.inverse() * cam_right).normalized()
				var pitch_q := Quaternion(local_right, -stick.y * 2.2 * delta)
				frame_dq = (yaw_q * pitch_q).normalized()
			_stick_rot_pending = (frame_dq * _stick_rot_pending).normalized()

			# Instant 90Hz local preview when rotating Object(s)!
			if not is_pose_r and not is_edit_arm_r and _mesh_builder != null and sel_r == "object":
				var rot_ids: Array[String] = _get_active_object_selection_ids()
				var piv_wr_r: Vector3 = _compute_selection_pivot_wr(rot_ids)
				for rid in rot_ids:
					var obj_n: Node3D = _mesh_builder.get_object_node(rid)
					if obj_n != null:
						if rot_ids.size() > 1:
							obj_n.position = piv_wr_r + (frame_dq * (obj_n.position - piv_wr_r))
						obj_n.quaternion = (frame_dq * obj_n.quaternion).normalized()

			_stick_rot_accum += delta
			var min_dt_r: float = 0.04 if sel_r == "object" else 0.08
			if _stick_rot_accum >= min_dt_r:
				_stick_rot_accum = 0.0
				if is_pose_r:
					var bn_pr: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
					if not bn_pr.is_empty():
						bone_pose_transform_requested.emit(_selected_object_id, bn_pr, Vector3.ZERO, _stick_rot_pending, Vector3.ONE, false, false)
				elif is_edit_arm_r:
					pass
				elif sel_r == "object":
					_emit_current_selected_objects_transforms(false)
				else:
					var tn_rs: Node3D = _mesh_builder.get_object_node(_selected_object_id) if _mesh_builder != null else null
					var obj_rq_s: Quaternion = tn_rs.quaternion if tn_rs != null else Quaternion.IDENTITY
					var dq_rs: Quaternion = _prepare_vr_subobj_rotate_quat(_stick_rot_pending, locked_r, obj_rq_s)
					subobject_rotate_requested.emit(_selected_object_id, dq_rs, false)
				_stick_rot_pending = Quaternion.IDENTITY
		elif _stick_rot_active:
			_finish_stick_transforms(true)
		return

	if _active_tool == "scale" and not _selected_object_id.is_empty():
		var locked_s: String = _gizmo_selected_axis_id if _gizmo_selected_axis_id in ["x", "y", "z"] else ""
		var axis_val: float = stick.x if absf(stick.x) >= absf(stick.y) else stick.y
		if absf(axis_val) > 0.20:
			var is_pose_s: bool = _is_posing_armature()
			var is_edit_arm_s: bool = _is_editing_armature_bones()
			var sel_s: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
			if not _stick_scale_active:
				_stick_scale_active = true
				_stick_scale_accum = 0.0
				_stick_scale_pending = Vector3.ONE
				var s_ids: Array[String] = _get_active_object_selection_ids() if (sel_s == "object" and not is_pose_s and not is_edit_arm_s) else [_selected_object_id]
				_acquire_stick_leases(s_ids)
			var sf_step: float = clampf(1.0 + axis_val * 1.45 * delta, 0.70, 1.40)
			var sv: Vector3 = _axis_scale_vector(locked_s, sf_step)
			if is_pose_s:
				_stick_scale_pending = Vector3(_stick_scale_pending.x * sv.x, _stick_scale_pending.y * sv.y, _stick_scale_pending.z * sv.z)
				_stick_scale_accum += delta
				if _stick_scale_accum >= 0.04:
					_stick_scale_accum = 0.0
					var bn_ps: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
					if not bn_ps.is_empty():
						bone_pose_transform_requested.emit(_selected_object_id, bn_ps, Vector3.ZERO, Quaternion.IDENTITY, _stick_scale_pending, false, false)
					_stick_scale_pending = Vector3.ONE
			elif is_edit_arm_s:
				pass
			elif _mesh_builder != null and sel_s == "object":
				var scl_ids: Array[String] = _get_active_object_selection_ids()
				var piv_wr_s: Vector3 = _compute_selection_pivot_wr(scl_ids)
				var axis_wr_ts: Vector3 = Vector3.ZERO if (locked_s.is_empty() or _gizmo == null) else (_world_root.global_transform.basis.inverse() * _gizmo.get_axis_world_direction(locked_s)).normalized()
				for sid in scl_ids:
					var obj_s: Node3D = _mesh_builder.get_object_node(sid)
					if obj_s != null:
						var local_sv_ts: Vector3 = SpatialTransformGizmo.project_axis_scale_to_local(obj_s.quaternion, axis_wr_ts, sf_step)
						obj_s.scale = Vector3(
							clampf(obj_s.scale.x * local_sv_ts.x, 0.05, 15.0),
							clampf(obj_s.scale.y * local_sv_ts.y, 0.05, 15.0),
							clampf(obj_s.scale.z * local_sv_ts.z, 0.05, 15.0)
						)
						if scl_ids.size() > 1:
							var rel_s: Vector3 = obj_s.position - piv_wr_s
							obj_s.position = piv_wr_s + Vector3(rel_s.x * sv.x, rel_s.y * sv.y, rel_s.z * sv.z)
				_stick_scale_accum += delta
				if _stick_scale_accum >= 0.05:
					_stick_scale_accum = 0.0
					_emit_current_selected_objects_transforms(false)
			else:
				_stick_scale_pending = Vector3(_stick_scale_pending.x * sv.x, _stick_scale_pending.y * sv.y, _stick_scale_pending.z * sv.z)
				_stick_scale_accum += delta
				if _stick_scale_accum >= 0.08:
					_stick_scale_accum = 0.0
					_prepare_vr_subobj_scale_meta(locked_s, false)
					subobject_scale_vec_requested.emit(_selected_object_id, _stick_scale_pending, false)
					_stick_scale_pending = Vector3.ONE
		elif _stick_scale_active:
			_finish_stick_transforms(true)
		return

	if _active_tool == "sculpt" and _palette != null:
		if absf(stick.y) > 0.22:
			_palette.set_sculpt_radius(_palette.get_sculpt_radius() + stick.y * 0.45 * delta)
		if absf(stick.x) > 0.22:
			_palette.set_sculpt_strength(_palette.get_sculpt_strength() + stick.x * 0.85 * delta)
		return

	if _active_tool in ["extrude", "inset", "bevel", "smooth", "subdivide", "loop_cut"] and _palette != null:
		if absf(stick.y) > 0.22:
			_palette.set_parameter_value(_palette.get_parameter_value() + stick.y * 0.65 * delta)
		return


func hide_orb_select_visual() -> void:
	if _select_orb_sphere != null:
		_select_orb_sphere.visible = false
	if _select_orb_label != null:
		_select_orb_label.visible = false


func _handle_orb_select(
	_dom_ctrl: XRController3D,
	tip_pos: Vector3,
	_ray_origin: Vector3,
	_ray_dir: Vector3,
	dom_trigger: bool,
	just_pressed: bool,
	dom_stick: Vector2,
	delta: float
) -> void:
	if absf(dom_stick.y) > 0.22:
		_drag_sphere_radius = clampf(_drag_sphere_radius + dom_stick.y * 0.28 * delta, 0.03, 0.35)
	var orb_center: Vector3 = tip_pos + _ray_dir * (_drag_sphere_radius * 0.5)
	var near_any_mesh: bool = false
	if _mesh_builder != null:
		for check_oid in _mesh_builder.get_object_ids():
			var maabb: AABB = _mesh_builder.get_object_aabb_world(check_oid)
			if maabb.grow(_drag_sphere_radius + 0.18).has_point(orb_center):
				near_any_mesh = true
				break
	var effective_remove: bool = _orb_select_remove_mode != (input_router != null and input_router.is_modifier_held())
	var show_orb: bool = dom_trigger or near_any_mesh or absf(dom_stick.y) > 0.22
	if _select_orb_sphere != null:
		_select_orb_sphere.visible = show_orb
		if show_orb:
			_select_orb_sphere.global_position = orb_center
			_select_orb_sphere.global_basis = Basis.from_scale(Vector3.ONE * _drag_sphere_radius)
			var omat: StandardMaterial3D = _select_orb_sphere.material_override as StandardMaterial3D
			if omat != null:
				omat.albedo_color = Color(1.0, 0.30, 0.25, 0.22) if effective_remove else Color(0.24, 0.88, 1.0, 0.18)
	if _select_orb_label != null:
		_select_orb_label.visible = show_orb
		if show_orb:
			_select_orb_label.global_position = orb_center + Vector3(0.0, _drag_sphere_radius + 0.04, 0.0)
			_select_orb_label.text = "%s (%.2fm)" % ["REMOVE (-)" if effective_remove else "ADD (+)", _drag_sphere_radius]
			_select_orb_label.modulate = Color(1.0, 0.45, 0.38) if effective_remove else Color(0.32, 0.94, 1.0)
	_hide_laser_visuals()
	_proximity_tip.visible = true
	_last_cursor_world = orb_center
	_last_cursor_active = true

	if not dom_trigger:
		_drag_sphere_accum = 0.0
		return

	# Armature Edit / Pose Mode: Orb Select picks or deselects bone joints inside sphere radius cleanly!
	if (_is_editing_armature_bones() or _is_posing_armature()) and not _selected_object_id.is_empty():
		_drag_sphere_accum += delta
		if just_pressed or _drag_sphere_accum >= 0.08:
			_drag_sphere_accum = 0.0
			var inv_wa: Transform3D = _world_root.global_transform.affine_inverse()
			var center_wra: Vector3 = inv_wa * orb_center
			var w_scale_a: float = maxf(0.01, _world_root.global_basis.get_scale().x)
			var rad_wra: float = _drag_sphere_radius / w_scale_a
			drag_sphere_select_requested.emit(
				_selected_object_id,
				"bone",
				center_wra,
				rad_wra,
				"remove" if effective_remove else "add"
			)
		return

	var sel_mode: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
	if sel_mode == "object":
		_drag_sphere_accum += delta
		if (just_pressed or _drag_sphere_accum >= 0.08) and _mesh_builder != null:
			_drag_sphere_accum = 0.0
			var in_arm_orb: bool = _is_editing_armature_bones() or _is_posing_armature()
			var cur_sel_ids: Array[String] = _mesh_builder.get_selected_object_ids()
			var orb_hits: Array[Dictionary] = []
			for oid in _mesh_builder.get_all_selectable_object_ids():
				var oids: String = str(oid)
				if in_arm_orb and oids != _selected_object_id and _mesh_builder.get_bound_armature_id(oids) == _selected_object_id:
					continue
				var node_o: Node3D = _mesh_builder.get_object_node(oids)
				if node_o == null or not node_o.visible:
					continue
				var in_sel: bool = oids in cur_sel_ids
				if effective_remove and not in_sel:
					continue
				if (not effective_remove) and in_sel:
					continue
				var aabb: AABB = _mesh_builder.get_object_aabb_world(oids)
				if aabb.grow(_drag_sphere_radius).has_point(orb_center):
					var vol: float = maxf(1e-7, aabb.size.x * aabb.size.y * aabb.size.z)
					orb_hits.append({
						"oid": oids,
						"is_armature": _mesh_builder.is_armature_object(oids),
						"vol": vol,
					})
			if not orb_hits.is_empty():
				orb_hits.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
					var aa: bool = bool(a.get("is_armature", false))
					var bb: bool = bool(b.get("is_armature", false))
					if aa != bb:
						return aa
					return float(a.get("vol", 1e9)) < float(b.get("vol", 1e9))
				)
				var chosen_oid: String = str(orb_hits[0].get("oid", ""))
				if not chosen_oid.is_empty():
					if effective_remove:
						# Always remove strictly selected objects; update _selected_object_id cleanly.
						object_multi_selected.emit(chosen_oid, true)
					elif cur_sel_ids.is_empty():
						_selected_object_id = chosen_oid
						object_selected.emit(chosen_oid)
					else:
						_selected_object_id = chosen_oid
						object_multi_selected.emit(chosen_oid, true)
		return

	if _selected_object_id.is_empty() or _mesh_builder == null:
		return

	var local_changed: int = _mesh_builder.select_subobjects_in_sphere(_selected_object_id, orb_center, _drag_sphere_radius, effective_remove)
	if local_changed > 0:
		subobject_picked.emit(_selected_object_id, sel_mode, _mesh_builder.get_subobject_selection_count())

	_drag_sphere_accum += delta
	if just_pressed or _drag_sphere_accum >= 0.08:
		_drag_sphere_accum = 0.0
		var inv_w: Transform3D = _world_root.global_transform.affine_inverse()
		var center_wr: Vector3 = inv_w * orb_center
		var w_scale: float = maxf(0.01, _world_root.global_basis.get_scale().x)
		var rad_wr: float = _drag_sphere_radius / w_scale
		drag_sphere_select_requested.emit(
			_selected_object_id,
			sel_mode,
			center_wr,
			rad_wr,
			"remove" if effective_remove else "add"
		)


func _handle_snap_turn(stick_x: float, delta: float = 0.016) -> void:
	var step_deg: int = _qol_tools.snap_turn_deg if _qol_tools != null else 30
	if step_deg <= 0:
		# Smooth comfort turn when Snap-Turn is OFF
		if absf(stick_x) > 0.20:
			var smooth_ang: float = -stick_x * 1.45 * delta
			var head_p: Vector3 = xr_camera.global_position
			var rb_s := Basis(Vector3.UP, smooth_ang)
			xr_origin.global_basis = rb_s * xr_origin.global_basis
			xr_origin.global_position = head_p + rb_s * (xr_origin.global_position - head_p)
		return
	if absf(stick_x) > 0.65 and _snap_turn_ready:
		_snap_turn_ready = false
		var angle: float = deg_to_rad(-float(step_deg) if stick_x > 0.0 else float(step_deg))
		var head_pos: Vector3 = xr_camera.global_position
		var rot_b := Basis(Vector3.UP, angle)
		xr_origin.global_basis = rot_b * xr_origin.global_basis
		xr_origin.global_position = head_pos + rot_b * (xr_origin.global_position - head_pos)
		if input_router != null:
			input_router.trigger_haptic(true, 180.0, 0.28, 0.025)
	elif absf(stick_x) < 0.30:
		_snap_turn_ready = true


func _begin_subobject_grab(dom_ctrl: XRController3D) -> void:
	if not _is_controller_pose_valid(dom_ctrl):
		return
	_subobj_grabbing = true
	_subobj_last_hand_pos = dom_ctrl.global_position
	_subobj_accum_delta = Vector3.ZERO
	_subobj_stream_accum = 0.0
	_subobj_streamed = false
	object_lease_requested.emit(_selected_object_id)


func _update_subobject_grab(dom_ctrl: XRController3D, ray_dir: Vector3, dom_stick: Vector2, delta: float) -> void:
	if not _is_controller_pose_valid(dom_ctrl):
		return
	var cur_pos: Vector3 = dom_ctrl.global_position
	var world_delta: Vector3 = cur_pos - _subobj_last_hand_pos
	_subobj_last_hand_pos = cur_pos

	if absf(dom_stick.y) > 0.22:
		world_delta += ray_dir * (dom_stick.y * 1.4 * delta)

	_subobj_accum_delta += _world_root.global_transform.basis.inverse() * world_delta
	_subobj_stream_accum += delta
	if _subobj_stream_accum >= 0.09:
		_subobj_stream_accum = 0.0
		if _subobj_accum_delta.length_squared() > 0.00001:
			_subobj_streamed = true
			subobject_move_requested.emit(_selected_object_id, _subobj_accum_delta, false)
			_subobj_accum_delta = Vector3.ZERO
		if absf(dom_stick.x) > 0.25:
			_subobj_streamed = true
			subobject_scale_requested.emit(_selected_object_id, clampf(1.0 + dom_stick.x * 0.14, 0.72, 1.35), false)


func _end_subobject_grab(commit: bool, explicit_user_cancel: bool = false) -> void:
	if not _subobj_grabbing:
		return
	_subobj_grabbing = false
	if not _selected_object_id.is_empty():
		if commit:
			subobject_move_requested.emit(_selected_object_id, _subobj_accum_delta, true)
		elif _subobj_streamed:
			subobject_move_requested.emit(_selected_object_id, Vector3.ZERO, true)
			if explicit_user_cancel and input_router != null:
				input_router.undo_requested.emit()
		object_lease_released.emit(_selected_object_id)
	_subobj_accum_delta = Vector3.ZERO
	_subobj_streamed = false


func _try_begin_object_grab(dom_ctrl: XRController3D, _ray_origin: Vector3, _ray_dir: Vector3, _tip_pos: Vector3) -> void:
	# STRICT DISCREET SELECT vs TRANSFORM:
	# Only transform the ALREADY-SELECTED object (including Mesh, Light, or Camera).
	# Never raycast to silently select or steal another object behind it!
	var oid: String = _selected_object_id
	if oid.is_empty():
		if _v2_palette != null:
			_v2_palette.set_status_text("Nothing selected — switch to Select and click an object/light/camera first")
		return
	var node: Node3D = _mesh_builder.get_object_node(oid)
	if node == null:
		return

	# Spatial Clone-Pull: Support X (Hold/Chord) + Dominant Grip duplicates/instances the selected object
	if input_router != null and (input_router.is_modifier_held() or input_router.is_x_pressed_or_held()):
		_clone_pull_dispatched_this_grip = true
		input_router.consume_x_as_modifier()
		input_router.trigger_haptic(true, 240.0, 0.45, 0.035)
		clone_pull_requested.emit(oid, input_router.is_axis_lock_held(), node.position + Vector3(0.18, 0.0, 0.0))
		return

	if not _is_controller_pose_valid(dom_ctrl):
		return

	_grabbed_object_id = oid
	_grabbed_node = node
	_grab_primary_start_scale = node.scale
	_grab_streamed = false
	_grab_multi_rel.clear()
	var grab_ids: Array[String] = _get_active_object_selection_ids()
	var primary_inv: Transform3D = node.transform.affine_inverse()
	for gid in grab_ids:
		if gid == oid:
			continue
		var gn: Node3D = _mesh_builder.get_object_node(gid)
		if gn != null:
			_grab_multi_rel[gid] = {
				"node": gn,
				"rel_xform": primary_inv * gn.transform,
				"start_scale": gn.scale,
				"start_pos": gn.position,
				"start_rot": gn.quaternion,
			}
	_mesh_builder.set_active_grab_ids(grab_ids)
	_grab_hand_inv_start = dom_ctrl.global_transform.affine_inverse()
	_grab_obj_global_start = node.global_transform
	_grab_reel_offset = 0.0
	_grab_distance = maxf(0.14, dom_ctrl.global_position.distance_to(node.global_position))
	_grab_hand_locked = (_grab_distance <= 0.24)
	if _grab_hand_locked:
		var h_rot: Quaternion = dom_ctrl.global_transform.basis.orthonormalized().get_rotation_quaternion()
		var o_rot: Quaternion = node.global_transform.basis.orthonormalized().get_rotation_quaternion()
		_grab_locked_rot_offset = (h_rot.inverse() * o_rot).normalized()
		if _v2_palette != null:
			_v2_palette.set_status_text("Locked to hand — twist wrist to rotate • Stick L/R scale • Release grip to drop")
	_grab_stream_accum = 0.0
	for gid_l in grab_ids:
		object_lease_requested.emit(gid_l)


func _update_object_grab(dom_ctrl: XRController3D, ray_dir: Vector3, dom_stick: Vector2, delta: float) -> void:
	if not is_instance_valid(_grabbed_node):
		_grabbed_object_id = ""
		if _mesh_builder != null:
			_mesh_builder.set_active_grab_id("")
		return
	if not _is_controller_pose_valid(dom_ctrl):
		return

	# Thumbstick Left/Right: Uniformly scale grabbed object in both free-grab AND hand-locked modes!
	if absf(dom_stick.x) > 0.22:
		var sf: float = clampf(1.0 + dom_stick.x * 1.25 * delta, 0.5, 2.0)
		_grabbed_node.scale = (_grabbed_node.scale * sf).clamp(Vector3.ONE * 0.05, Vector3.ONE * 15.0)

	var desired_global: Transform3D
	var hand_rot: Quaternion = dom_ctrl.global_transform.basis.orthonormalized().get_rotation_quaternion()

	if _grab_hand_locked:
		# Stays locked to your hand until you release Grip (finish the grab)!
		var locked_pos: Vector3 = dom_ctrl.global_position + ray_dir * 0.15
		var locked_rot: Quaternion = (hand_rot * _grab_locked_rot_offset).normalized()
		desired_global = Transform3D(Basis(locked_rot), locked_pos)
	else:
		var rel_delta: Transform3D = dom_ctrl.global_transform * _grab_hand_inv_start
		var base_xform: Transform3D = rel_delta * _grab_obj_global_start
		# Reel toward hand (Stick Down) or push away (Stick Up) without teleport-jumping on grab start!
		if absf(dom_stick.y) > 0.18:
			_grab_reel_offset = clampf(_grab_reel_offset + dom_stick.y * 2.2 * delta, -6.0, 8.0)
		var target_pos: Vector3 = base_xform.origin + ray_dir * _grab_reel_offset
		if dom_stick.y < -0.18 and target_pos.distance_to(dom_ctrl.global_position) <= 0.22:
			_grab_hand_locked = true
			var cur_o_rot: Quaternion = _grabbed_node.global_transform.basis.orthonormalized().get_rotation_quaternion()
			_grab_locked_rot_offset = (hand_rot.inverse() * cur_o_rot).normalized()
			if _v2_palette != null:
				_v2_palette.set_status_text("Locked to hand! Twist wrist to rotate • Stick L/R scale • Release grip to drop")
		desired_global = Transform3D(base_xform.basis.orthonormalized(), target_pos)

	var local_xform: Transform3D = _world_root.global_transform.affine_inverse() * desired_global
	if not local_xform.is_finite():
		return
	if _gizmo != null and _gizmo.snap_enabled:
		local_xform.origin = _gizmo.snap_position(local_xform.origin)
	_grabbed_node.position = local_xform.origin
	_grabbed_node.quaternion = local_xform.basis.orthonormalized().get_rotation_quaternion()

	# Propagate grab transform to all secondary multi-selected objects!
	for sec_id in _grab_multi_rel.keys():
		var rec: Dictionary = _grab_multi_rel[sec_id]
		var snode: Node3D = rec.get("node") as Node3D
		if snode != null and is_instance_valid(snode):
			var rel_xf: Transform3D = rec["rel_xform"] as Transform3D
			var target_xf: Transform3D = _grabbed_node.transform * rel_xf
			snode.position = target_xf.origin
			snode.quaternion = target_xf.basis.orthonormalized().get_rotation_quaternion()
			var scl_ratio: float = _grabbed_node.scale.x / maxf(0.001, _grab_primary_start_scale.x)
			var s_start: Vector3 = rec["start_scale"] as Vector3
			snode.scale = (s_start * scl_ratio).clamp(Vector3.ONE * 0.05, Vector3.ONE * 15.0)

	# Drag-to-Slot highlight on Properties panel + Drop-to-Snap Bone Proximity + Mid-Grab Axis Guide
	if _props_panel != null:
		_props_panel.set_drag_target_highlighted(true, _grabbed_object_id)
	if _armature_mgr != null and _grabbed_node.global_position.is_finite():
		var snap_pos: Vector3 = _grabbed_node.global_position if _armature_mgr.has_method(&"_bone_local_to_world") else (_world_root.global_transform.affine_inverse() * _grabbed_node.global_position)
		_armature_mgr.update_prop_snap_proximity(snap_pos)
	if _qol_tools != null:
		var grab_disp: Vector3 = _grabbed_node.global_position - _grab_obj_global_start.origin
		if grab_disp.length() > 0.06:
			var nd: Vector3 = grab_disp.normalized()
			var ax_x: float = absf(nd.x)
			var ax_y: float = absf(nd.y)
			var ax_z: float = absf(nd.z)
			if ax_x > 0.84:
				_qol_tools.update_axis_guide(true, _grabbed_node.global_position, 0)
			elif ax_y > 0.84:
				_qol_tools.update_axis_guide(true, _grabbed_node.global_position, 1)
			elif ax_z > 0.84:
				_qol_tools.update_axis_guide(true, _grabbed_node.global_position, 2)
			else:
				_qol_tools.update_axis_guide(false, Vector3.ZERO, 0)
		else:
			_qol_tools.update_axis_guide(false, Vector3.ZERO, 0)

	# Optimistic 90-120Hz local preview + 25Hz throttled network sync (0.04s)
	_grab_stream_accum += delta
	if _grab_stream_accum >= 0.04:
		_grab_stream_accum = 0.0
		_grab_streamed = true
		_emit_grabbed_objects_transforms(false)


func _end_object_grab(commit: bool) -> void:
	if _grabbed_object_id.is_empty():
		return
	var oid: String = _grabbed_object_id
	var dom_ctrl: XRController3D = get_dominant_controller()
	var drop_pos: Vector3 = dom_ctrl.global_position if (dom_ctrl != null and dom_ctrl.global_position.is_finite()) else Vector3.ZERO

	if commit:
		# Check Drag-to-Slot drop via VRInputRouter semantic signal
		if input_router != null:
			input_router.emit_drag_to_slot(oid, "", drop_pos)
		var bound_slot: bool = false
		if _props_panel != null:
			_props_panel.set_drag_target_highlighted(false, "")
		if _node_graph != null:
			bound_slot = _node_graph.try_drop_object_onto_node_socket(oid, drop_pos)
		if bound_slot and input_router != null:
			input_router.trigger_haptic(true, 260.0, 0.55, 0.04)

		if is_instance_valid(_grabbed_node):
			_emit_grabbed_objects_transforms(true)

		# Check Drop-to-Snap Bone Parenting Lock
		if _armature_mgr != null:
			if _armature_mgr.commit_bone_snap_if_locked(oid) and input_router != null:
				input_router.trigger_haptic_both(280.0, 0.60, 0.045)
	else:
		if _props_panel != null:
			_props_panel.set_drag_target_highlighted(false, "")
		if _armature_mgr != null:
			_armature_mgr.clear_snap_highlight()
		if _grab_streamed and is_instance_valid(_grabbed_node) and _world_root != null:
			var start_local: Transform3D = _world_root.global_transform.affine_inverse() * _grab_obj_global_start
			if start_local.is_finite():
				_grabbed_node.position = start_local.origin
				_grabbed_node.quaternion = start_local.basis.orthonormalized().get_rotation_quaternion()
				_grabbed_node.scale = _grab_primary_start_scale
			for sec_id_r in _grab_multi_rel.keys():
				var rec_r: Dictionary = _grab_multi_rel[sec_id_r]
				var sn_r: Node3D = rec_r.get("node") as Node3D
				if sn_r != null and is_instance_valid(sn_r):
					if rec_r.has("start_pos"):
						sn_r.position = rec_r["start_pos"] as Vector3
					if rec_r.has("start_rot"):
						sn_r.quaternion = rec_r["start_rot"] as Quaternion
					if rec_r.has("start_scale"):
						sn_r.scale = rec_r["start_scale"] as Vector3
			_emit_grabbed_objects_transforms(true)

	object_lease_released.emit(oid)
	for sec_id in _grab_multi_rel.keys():
		object_lease_released.emit(str(sec_id))
	_grab_multi_rel.clear()
	if _mesh_builder != null:
		_mesh_builder.set_active_grab_id("")
	if _qol_tools != null:
		_qol_tools.update_axis_guide(false, Vector3.ZERO, 0)
	_grabbed_object_id = ""
	_grabbed_node = null
	_grab_hand_locked = false
	_grab_reel_offset = 0.0
	_grab_streamed = false


func _update_two_hand_world_grab() -> void:
	if not _is_controller_pose_valid(left_controller) or not _is_controller_pose_valid(right_controller):
		if _is_two_hand_grabbing:
			_is_two_hand_grabbing = false
			if _two_hand_tether != null:
				_two_hand_tether.visible = false
			if _scale_badge != null:
				_scale_badge.visible = false
		return
	var l_pos: Vector3 = left_controller.global_position
	var r_pos: Vector3 = right_controller.global_position
	var midpoint: Vector3 = (l_pos + r_pos) * 0.5
	var hand_vec: Vector3 = r_pos - l_pos
	var dist: float = maxf(hand_vec.length(), 0.04)
	var yaw: float = atan2(hand_vec.x, hand_vec.z)

	if not _is_two_hand_grabbing:
		_is_two_hand_grabbing = true
		_grab_start_midpoint = midpoint
		_grab_start_dist = dist
		_grab_start_yaw = yaw
		_grab_start_world_xform = _world_root.global_transform
		_two_hand_tether.visible = true
		_scale_badge.visible = true

	var start_scale: float = _grab_start_world_xform.basis.get_scale().x
	var clamped_scale: float = clampf(start_scale * (dist / _grab_start_dist), WORLD_MIN_SCALE, WORLD_MAX_SCALE)
	var scale_snapped: bool = false
	if _qol_tools != null:
		var sdet: Dictionary = _qol_tools.evaluate_scale_detent(_prev_two_hand_scale, clamped_scale)
		clamped_scale = float(sdet.get("scale", clamped_scale))
		scale_snapped = bool(sdet.get("snapped", false))
		if bool(sdet.get("haptic", false)) and input_router != null:
			input_router.trigger_haptic_both(240.0, 0.45, 0.04)
	_prev_two_hand_scale = clamped_scale
	var eff_ratio: float = clamped_scale / maxf(start_scale, 0.0001)
	var delta_basis: Basis = Basis(Vector3.UP, yaw - _grab_start_yaw) * Basis.from_scale(Vector3.ONE * eff_ratio)
	var next_world_xf := Transform3D(delta_basis * _grab_start_world_xform.basis, midpoint + delta_basis * (_grab_start_world_xform.origin - _grab_start_midpoint))
	if not next_world_xf.is_finite():
		return
	_world_root.global_transform = next_world_xf

	_two_hand_immediate.clear_surfaces()
	_two_hand_immediate.surface_begin(Mesh.PRIMITIVE_LINES)
	_two_hand_immediate.surface_add_vertex(l_pos)
	_two_hand_immediate.surface_add_vertex(r_pos)
	_two_hand_immediate.surface_end()
	_scale_badge.global_position = midpoint + Vector3(0.0, 0.08, 0.0)
	_scale_badge.text = "World Scale: 1.00x [1:1 SNAP]" if scale_snapped else ("World Scale: %.2fx" % clamped_scale)
	if input_router != null:
		input_router.check_world_scale_haptic(clamped_scale)


func _cast_layer_ray(origin: Vector3, dir: Vector3, max_len: float, mask: int) -> Dictionary:
	if not (origin.is_finite() and dir.is_finite() and dir.length_squared() > 1e-8 and is_finite(max_len) and max_len > 0.0):
		return {}
	var space_state: PhysicsDirectSpaceState3D = get_world_3d().direct_space_state
	if space_state == null:
		return {}
	var q := PhysicsRayQueryParameters3D.create(origin, origin + dir * max_len, mask)
	q.collide_with_areas = true
	q.collide_with_bodies = true
	return space_state.intersect_ray(q)


## Forgiving Volumetric Sphere/Cone Proximity Detection with Magnetic Hover Snapping:
## 1) Direct pinpoint ray hit first for precision.
## 2) Volumetric sphere proximity check around controller tip (<0.14m).
## 3) Angular cone multi-probe sweep along ray direction so small gizmos/wedges/ports never require pinpoint laser aim!
func _cast_volumetric_layer_hit(
	origin: Vector3,
	dir: Vector3,
	max_len: float,
	mask: int,
	sphere_radius: float = 0.045,
	cone_deg: float = 6.0
) -> Dictionary:
	if not (origin.is_finite() and dir.is_finite() and dir.length_squared() > 1e-8 and is_finite(max_len) and max_len > 0.0):
		return {}
	var direct: Dictionary = _cast_layer_ray(origin, dir, max_len, mask)
	if not direct.is_empty():
		return direct

	var space_state: PhysicsDirectSpaceState3D = get_world_3d().direct_space_state
	var unit_d: Vector3 = dir.normalized()

	# Volumetric sphere proximity near controller tip
	var tip_q := PhysicsShapeQueryParameters3D.new()
	var sph := SphereShape3D.new()
	sph.radius = maxf(0.035, sphere_radius)
	tip_q.shape = sph
	tip_q.transform = Transform3D(Basis.IDENTITY, origin + unit_d * 0.065)
	tip_q.collision_mask = mask
	tip_q.collide_with_areas = true
	tip_q.collide_with_bodies = true
	var tip_hits: Array[Dictionary] = space_state.intersect_shape(tip_q, 8)
	if not tip_hits.is_empty():
		var best_col: Object = null
		var best_pos: Vector3 = origin + unit_d * 0.065
		var best_d2: float = 1e9
		for h in tip_hits:
			var col: Object = h.get("collider", null)
			if col is Node3D:
				var gp: Vector3 = (col as Node3D).global_position
				var d2: float = gp.distance_squared_to(origin + unit_d * 0.065)
				if d2 < best_d2:
					best_d2 = d2
					best_col = col
					best_pos = gp
		if best_col != null:
			return {"collider": best_col, "position": best_pos, "normal": -unit_d, "magnetic": true}

	# Forgiving 6-probe cone sweep around ray axis for magnetic hover snapping at distance
	var ref_up: Vector3 = Vector3.UP if absf(unit_d.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
	var right_v: Vector3 = unit_d.cross(ref_up).normalized()
	var up_v: Vector3 = right_v.cross(unit_d).normalized()
	var tan_c: float = tan(deg_to_rad(clampf(cone_deg, 1.5, 14.0)))
	var best_hit: Dictionary = {}
	var best_dist: float = max_len + 1.0
	for k in range(6):
		var ang: float = (TAU * float(k)) / 6.0
		var probe_dir: Vector3 = (unit_d + (right_v * cos(ang) + up_v * sin(ang)) * tan_c).normalized()
		var ph: Dictionary = _cast_layer_ray(origin, probe_dir, max_len, mask)
		if not ph.is_empty():
			var hp: Vector3 = ph.get("position", origin + probe_dir * max_len)
			var hd: float = origin.distance_to(hp)
			if hd < best_dist:
				best_dist = hd
				best_hit = ph
				best_hit["magnetic"] = true
	return best_hit


func _process_v2_node_and_timeline(
	dom_ctrl: XRController3D,
	ray_origin: Vector3,
	ray_dir: Vector3,
	tip_pos: Vector3,
	dom_grip: bool,
	dom_trigger: bool,
	just_pressed: bool,
	just_released: bool,
	mod_held: bool
) -> bool:
	# Active 3D Timeline drag via top handle bar
	if _grabbed_timeline and _timeline != null and _timeline.visible:
		if dom_grip:
			if _is_controller_pose_valid(dom_ctrl):
				var tl_xf: Transform3D = dom_ctrl.global_transform * _grabbed_timeline_offset
				if tl_xf.is_finite():
					_timeline.global_transform = tl_xf
			return true
		_grabbed_timeline = false

	# Active 3D Node Card drag
	if not _grabbed_node_card.is_empty() and _node_graph != null:
		if dom_grip:
			if _is_controller_pose_valid(dom_ctrl) and tip_pos.is_finite():
				_node_graph.move_node_card(_grabbed_node_card, tip_pos)
			return true
		_grabbed_node_card = ""

	# Active 3D Node Wire pull (forgiving volumetric magnetic socket hit!)
	if _node_graph != null and _node_graph.visible:
		var nhit: Dictionary = _cast_volumetric_layer_hit(ray_origin, ray_dir, 5.0, SpatialNodeGraph.NODE_COLLISION_LAYER, 0.048, 5.5)
		var wire_active: bool = _node_graph._dragging_wire
		if not nhit.is_empty():
			var ncol: Object = nhit.get("collider", null)
			var np: Vector3 = nhit.get("position", tip_pos)
			_last_hovered_kind = "node"
			_update_pointer_visuals(ray_origin, np, true, Color(0.24, 0.96, 0.72))
			# Keep active wire drag updating & releasing cleanly even when sweeping over a NodeCard!
			if wire_active:
				if just_released:
					if ncol != null and ncol.has_meta(&"sb_node_socket") and str(ncol.get_meta(&"sb_socket_dir", "")) == "in":
						_node_graph.finish_wire_drag(str(ncol.get_meta(&"sb_node_name")), str(ncol.get_meta(&"sb_socket_id")), np)
					else:
						_node_graph.finish_wire_drag("", "", np)
				elif dom_trigger:
					_node_graph.update_wire_drag(np)
				return true
			if ncol != null and ncol.has_meta(&"sb_node_hide_btn") and just_pressed:
				_node_graph.set_graph_visible(false)
				_last_hovered_kind = "empty"
				if input_router != null:
					input_router.trigger_haptic(true, 180.0, 0.30, 0.025)
				return true
			if ncol != null and ncol.has_meta(&"sb_node_sidebar_btn") and just_pressed:
				_node_graph.sidebar_toggle_requested.emit()
				if input_router != null:
					input_router.trigger_haptic(true, 160.0, 0.22, 0.018)
				return true
			if ncol != null and ncol.has_meta(&"sb_node_orb") and just_pressed:
				_node_graph.toggle_pack()
				return true
			if ncol != null and ncol.has_meta(&"sb_node_browser_idname") and just_pressed:
				_node_graph.pick_browser_item(ncol as Area3D)
				return true
			if ncol != null and ncol.has_meta(&"sb_node_socket"):
				if just_pressed and str(ncol.get_meta(&"sb_socket_dir", "")) == "out":
					_node_graph.begin_wire_drag(
						str(ncol.get_meta(&"sb_node_name")),
						str(ncol.get_meta(&"sb_socket_id")),
						str(ncol.get_meta(&"sb_socket_type")),
						np
					)
					return true
			if ncol != null and ncol.has_meta(&"sb_node_card"):
				var card_nm: String = str(ncol.get_meta(&"sb_node_name"))
				if just_pressed:
					_node_graph.select_node(card_nm)
					return true
				if dom_grip:
					_node_graph.select_node(card_nm)
					_grabbed_node_card = card_nm
					return true
			return true
		elif wire_active and dom_trigger:
			_node_graph.update_wire_drag(tip_pos)
			return true
		elif wire_active and just_released:
			_node_graph.finish_wire_drag("", "", tip_pos)
			return true

	# Spatial Timeline Playhead & Diamond Keyframe interactions (forgiving volumetric hit!)
	if _timeline != null and _timeline.visible:
		var thit: Dictionary = _cast_volumetric_layer_hit(ray_origin, ray_dir, 5.0, SpatialTimeline.TIMELINE_LAYER, 0.045, 5.5)
		# Commit dragged keyframe release even when the ray moved onto the rail or open air!
		if _kf_drag_area != null and just_released:
			var drop_tp: Vector3 = (thit.get("position", tip_pos) as Vector3) if not thit.is_empty() else tip_pos
			var dragged_kf: bool = _kf_drag_start_world.distance_to(drop_tp) > 0.025
			_timeline.handle_keyframe_interaction(_kf_drag_area, drop_tp, dragged_kf, mod_held)
			_kf_drag_area = null
			return true
		if not thit.is_empty():
			var tcol: Object = thit.get("collider", null)
			var tp: Vector3 = thit.get("position", tip_pos)
			_update_pointer_visuals(ray_origin, tp, true, Color(1.0, 0.78, 0.24))
			if tcol != null and tcol.has_meta(&"sb_timeline_handle") and dom_grip:
				_grabbed_timeline = true
				_grabbed_timeline_offset = dom_ctrl.global_transform.affine_inverse() * _timeline.global_transform
				if input_router != null:
					input_router.trigger_haptic(true, 180.0, 0.30, 0.025)
				return true
			if tcol != null and tcol.has_meta(&"sb_timeline_hide_btn") and just_pressed:
				_timeline.set_board_visible(false)
				if input_router != null:
					input_router.trigger_haptic(true, 180.0, 0.30, 0.025)
				return true
			if tcol != null and tcol.has_meta(&"sb_kf_obj"):
				if just_pressed:
					_kf_drag_area = tcol as Area3D
					_kf_drag_start_world = tp
				return true
			if dom_trigger and tcol != null and (tcol.has_meta(&"sb_timeline_playhead") or tcol.has_meta(&"sb_timeline_rail")):
				_timeline.scrub_playhead_to_world(tp)
				return true
			return true

	return false


static func _axis_scale_vector(axis_id: String, factor: float) -> Vector3:
	match axis_id.to_lower():
		"x":
			return Vector3(factor, 1.0, 1.0)
		"y":
			return Vector3(1.0, factor, 1.0)
		"z":
			return Vector3(1.0, 1.0, factor)
		_:
			return Vector3(factor, factor, factor)


static func _extract_twist_angle_around_axis(dq: Quaternion, axis: Vector3) -> float:
	var u: Vector3 = axis.normalized()
	var qv := Vector3(dq.x, dq.y, dq.z)
	var proj: Vector3 = u * qv.dot(u)
	var twist := Quaternion(proj.x, proj.y, proj.z, dq.w)
	if twist.length_squared() < 1e-8:
		return 0.0
	twist = twist.normalized()
	var ang: float = 2.0 * atan2(proj.length(), absf(twist.w))
	if proj.dot(u) * (1.0 if twist.w >= 0.0 else -1.0) < 0.0:
		ang = -ang
	return ang


func _get_active_object_selection_ids() -> Array[String]:
	var ids: Array[String] = []
	if _mesh_builder != null:
		ids = _mesh_builder.get_selected_object_ids()
	if ids.is_empty() and not _selected_object_id.is_empty():
		ids.append(_selected_object_id)
	return ids


func _compute_selection_pivot_wr(ids: Array[String]) -> Vector3:
	if ids.is_empty() or _mesh_builder == null:
		return Vector3.ZERO
	var accum := Vector3.ZERO
	var cnt: int = 0
	for oid in ids:
		var n: Node3D = _mesh_builder.get_object_node(oid)
		if n != null:
			accum += n.position
			cnt += 1
	return (accum / float(cnt)) if cnt > 0 else Vector3.ZERO


func _emit_object_transforms_batch(batch: Array, record_undo: bool) -> void:
	if batch.is_empty():
		return
	if batch.size() == 1:
		var rec: Dictionary = batch[0]
		object_transform_committed.emit(
			str(rec["object_id"]),
			rec["pos"] as Vector3,
			rec["rot"] as Quaternion,
			rec["scale"] as Vector3,
			record_undo
		)
	else:
		objects_transform_committed.emit(batch, record_undo)


func _emit_current_selected_objects_transforms(record_undo: bool) -> void:
	if _mesh_builder == null:
		return
	var batch: Array = []
	for oid in _get_active_object_selection_ids():
		var n: Node3D = _mesh_builder.get_object_node(oid)
		if n != null and is_instance_valid(n):
			batch.append({"object_id": oid, "pos": n.position, "rot": n.quaternion, "scale": n.scale})
	_emit_object_transforms_batch(batch, record_undo)


func _emit_grabbed_objects_transforms(record_undo: bool) -> void:
	if _grabbed_node == null or not is_instance_valid(_grabbed_node):
		return
	var batch: Array = [{
		"object_id": _grabbed_object_id,
		"pos": _grabbed_node.position,
		"rot": _grabbed_node.quaternion,
		"scale": _grabbed_node.scale,
	}]
	for sec_id in _grab_multi_rel.keys():
		var snode: Node3D = (_grab_multi_rel[sec_id] as Dictionary).get("node") as Node3D
		if snode != null and is_instance_valid(snode):
			batch.append({"object_id": str(sec_id), "pos": snode.position, "rot": snode.quaternion, "scale": snode.scale})
	_emit_object_transforms_batch(batch, record_undo)


func _emit_gizmo_multi_transforms(record_undo: bool) -> void:
	var batch: Array = []
	for oid in _gizmo_multi_start.keys():
		var n: Node3D = (_gizmo_multi_start[oid] as Dictionary).get("node") as Node3D
		if n != null and is_instance_valid(n):
			batch.append({"object_id": str(oid), "pos": n.position, "rot": n.quaternion, "scale": n.scale})
	if batch.is_empty() and _mesh_builder != null and not _selected_object_id.is_empty():
		var fn: Node3D = _mesh_builder.get_object_node(_selected_object_id)
		if fn != null:
			batch.append({"object_id": _selected_object_id, "pos": fn.position, "rot": fn.quaternion, "scale": fn.scale})
	_emit_object_transforms_batch(batch, record_undo)


func _begin_gizmo_drag(
	gmode: String,
	axis_id: String,
	local_ax: Vector3,
	dom_ctrl: XRController3D,
	target_node: Node3D,
	sel_mode: String
) -> void:
	if not _is_controller_pose_valid(dom_ctrl) or target_node == null:
		return
	_gizmo_dragging = true
	_gizmo_drag_streamed = false
	_gizmo_drag_mode = gmode
	_gizmo_drag_axis_id = axis_id
	_gizmo_selected_axis_id = axis_id if axis_id in ["x", "y", "z"] else ""
	if _gizmo != null:
		_gizmo.update_transform()
	_gizmo_drag_axis_world = (_gizmo.global_basis * local_ax).normalized() if (local_ax.length_squared() > 0.01 and _gizmo != null) else Vector3.UP
	_gizmo_drag_last_pos = dom_ctrl.global_position
	_gizmo_drag_last_rot = dom_ctrl.global_transform.basis.orthonormalized().get_rotation_quaternion()
	_gizmo_drag_start_obj_pos = target_node.position
	_gizmo_drag_start_obj_rot = target_node.quaternion.normalized()
	_gizmo_drag_start_obj_scale = target_node.scale
	_gizmo_drag_start_pivot_world = _gizmo.global_position if _gizmo != null else target_node.global_position
	var inv_w_xf: Transform3D = _world_root.global_transform.affine_inverse()
	_gizmo_drag_start_pivot_wr = inv_w_xf * _gizmo_drag_start_pivot_world
	_gizmo_drag_start_basis_wr = (inv_w_xf.basis * (_gizmo.global_basis if _gizmo != null else Basis.IDENTITY)).orthonormalized()

	_gizmo_multi_start.clear()
	var drag_ids: Array[String] = []
	if sel_mode == "object" and not (_is_editing_armature_bones() or _is_posing_armature()):
		drag_ids = _get_active_object_selection_ids()
		for did in drag_ids:
			var dn: Node3D = _mesh_builder.get_object_node(did) if _mesh_builder != null else null
			if dn != null:
				_gizmo_multi_start[did] = {
					"node": dn,
					"pos": dn.position,
					"rot": dn.quaternion.normalized(),
					"scale": dn.scale,
				}
	else:
		drag_ids = [_selected_object_id]

	_gizmo_drag_total_angle = 0.0
	_gizmo_drag_total_scale = 1.0
	_gizmo_drag_total_move = 0.0
	_gizmo_drag_accum_delta = Vector3.ZERO
	_gizmo_drag_accum_rot = Quaternion.IDENTITY
	_gizmo_drag_accum_scale_vec = Vector3.ONE
	_gizmo_drag_stream_accum = 0.0
	if _gizmo != null:
		_gizmo.reset_angle_snap_counter()
		_gizmo.set_hover_and_active_axis(axis_id, axis_id)
	if _mesh_builder != null and sel_mode == "object" and not (_is_editing_armature_bones() or _is_posing_armature()):
		_mesh_builder.set_active_grab_ids(drag_ids)
	for lid in drag_ids:
		if not lid.is_empty():
			object_lease_requested.emit(lid)
	if input_router != null:
		input_router.trigger_haptic(true, 220.0, 0.34, 0.024)


func _is_editing_armature_bones() -> bool:
	if _mesh_builder == null or _selected_object_id.is_empty():
		return false
	if _mesh_builder.get_selected_object_ids().size() > 1:
		return false
	if _gizmo != null and _gizmo._context_mode == "object":
		return false
	var meta: Dictionary = _mesh_builder.get_object_meta(_selected_object_id)
	if str(meta.get("obj_type", "")).to_upper() != "ARMATURE":
		return false
	if _gizmo != null and _gizmo._context_mode == "edit":
		return true
	if _armature_mgr != null and str(_armature_mgr.get_armature_state(_selected_object_id).get("mode", "")).to_upper() == "EDIT":
		return true
	return str(meta.get("mode", "")).to_upper() == "EDIT"


func _is_posing_armature() -> bool:
	if _mesh_builder == null or _selected_object_id.is_empty():
		return false
	if _mesh_builder.get_selected_object_ids().size() > 1:
		return false
	if _gizmo != null and _gizmo._context_mode == "object":
		return false
	var meta: Dictionary = _mesh_builder.get_object_meta(_selected_object_id)
	if str(meta.get("obj_type", "")).to_upper() != "ARMATURE":
		return false
	if _gizmo != null and _gizmo._context_mode == "pose":
		return true
	if _armature_mgr != null and str(_armature_mgr.get_armature_state(_selected_object_id).get("mode", "")).to_upper() == "POSE":
		return true
	return str(meta.get("mode", "")).to_upper() == "POSE"


func _finish_or_cancel_gizmo_drag(commit: bool, explicit_user_cancel: bool = false) -> void:
	if not _gizmo_dragging:
		_quasimodal_grip_active = false
		return
	var was_quasimodal: bool = _quasimodal_grip_active
	var was_streamed: bool = _gizmo_drag_streamed
	_gizmo_dragging = false
	_gizmo_drag_streamed = false
	_quasimodal_grip_active = false
	if _gizmo != null:
		_gizmo.set_live_metric_badge("", Vector3.ZERO, false)
		_gizmo.set_hover_and_active_axis("", _gizmo_selected_axis_id if commit else "")
	var sel_mode: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
	var arm_edit_rel: bool = _is_editing_armature_bones()
	var arm_pose_rel: bool = _is_posing_armature()
	if commit:
		if arm_edit_rel and _gizmo_drag_mode == "move":
			if _gizmo_drag_accum_delta.length_squared() > 1e-6:
				var bname_r: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				var bpart_r: String = _armature_mgr.active_bone_part if _armature_mgr != null else "body"
				bone_joint_moved.emit(_selected_object_id, bname_r, bpart_r, _gizmo_drag_accum_delta, true)
		elif arm_pose_rel:
			var bname_p: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
			if not bname_p.is_empty():
				bone_pose_transform_requested.emit(
					_selected_object_id,
					bname_p,
					_gizmo_drag_accum_delta,
					_gizmo_drag_accum_rot,
					_gizmo_drag_accum_scale_vec,
					false,
					true
				)
		elif arm_edit_rel:
			pass
		elif sel_mode == "object":
			_emit_gizmo_multi_transforms(true)
		elif _gizmo_drag_mode == "extrude_pull" and absf(_gizmo_drag_total_move) > 0.002:
			extrude_pull_committed.emit(_selected_object_id, _gizmo_drag_total_move)
		elif _gizmo_drag_mode == "move" and _gizmo_drag_accum_delta.length_squared() > 1e-6:
			subobject_move_requested.emit(_selected_object_id, _gizmo_drag_accum_delta, true)
		elif _gizmo_drag_mode == "scale":
			_prepare_vr_subobj_scale_meta(_gizmo_drag_axis_id, true)
			subobject_scale_vec_requested.emit(_selected_object_id, _gizmo_drag_accum_scale_vec, true)
		elif _gizmo_drag_mode == "rotate":
			var dq_c: Quaternion = _prepare_vr_subobj_rotate_quat(_gizmo_drag_accum_rot, _gizmo_drag_axis_id, _gizmo_drag_start_obj_rot)
			subobject_rotate_requested.emit(_selected_object_id, dq_c, true)
	else:
		# Cancel path: revert local transforms and close any open Blender drag-undo transaction!
		if sel_mode == "object" and not arm_edit_rel and not arm_pose_rel:
			if _gizmo_multi_start.size() > 1:
				for cid in _gizmo_multi_start.keys():
					var crec: Dictionary = _gizmo_multi_start[cid]
					var cn: Node3D = crec["node"] as Node3D
					if cn != null and is_instance_valid(cn):
						cn.position = crec["pos"] as Vector3
						cn.quaternion = crec["rot"] as Quaternion
						cn.scale = crec["scale"] as Vector3
			elif _mesh_builder != null and not _selected_object_id.is_empty():
				var tn_c: Node3D = _mesh_builder.get_object_node(_selected_object_id)
				if tn_c != null and is_instance_valid(tn_c):
					tn_c.position = _gizmo_drag_start_obj_pos
					tn_c.quaternion = _gizmo_drag_start_obj_rot
					tn_c.scale = _gizmo_drag_start_obj_scale
			if was_streamed:
				_emit_gizmo_multi_transforms(true)
		elif was_streamed and not _selected_object_id.is_empty():
			if arm_edit_rel and _gizmo_drag_mode == "move":
				var bn_ce: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				var bp_ce: String = _armature_mgr.active_bone_part if _armature_mgr != null else "body"
				if not bn_ce.is_empty():
					bone_joint_moved.emit(_selected_object_id, bn_ce, bp_ce, Vector3.ZERO, true)
			elif arm_pose_rel:
				var bn_cp: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				if not bn_cp.is_empty():
					bone_pose_transform_requested.emit(_selected_object_id, bn_cp, Vector3.ZERO, Quaternion.IDENTITY, Vector3.ONE, false, true)
			elif _gizmo_drag_mode == "move":
				subobject_move_requested.emit(_selected_object_id, Vector3.ZERO, true)
			elif _gizmo_drag_mode == "scale":
				_prepare_vr_subobj_scale_meta(_gizmo_drag_axis_id, true)
				subobject_scale_vec_requested.emit(_selected_object_id, Vector3.ONE, true)
			elif _gizmo_drag_mode == "rotate":
				_last_subobj_transform_meta = {"space": "world"}
				subobject_rotate_requested.emit(_selected_object_id, Quaternion.IDENTITY, true)
			if explicit_user_cancel and input_router != null:
				input_router.undo_requested.emit()

	_gizmo_drag_accum_delta = Vector3.ZERO
	_gizmo_drag_accum_rot = Quaternion.IDENTITY
	_gizmo_drag_accum_scale_vec = Vector3.ONE
	if _mesh_builder != null:
		_mesh_builder.set_active_grab_id("")
	for rel_oid in _gizmo_multi_start.keys():
		object_lease_released.emit(str(rel_oid))
	if not _selected_object_id.is_empty() and not _gizmo_multi_start.has(_selected_object_id):
		object_lease_released.emit(_selected_object_id)
	_gizmo_multi_start.clear()
	if was_quasimodal and not _quasimodal_return_tool.is_empty():
		_active_tool = _quasimodal_return_tool
		tool_auto_restored.emit(_quasimodal_return_tool)


func _process_v2_gizmo_handles(
	dom_ctrl: XRController3D,
	ray_origin: Vector3,
	ray_dir: Vector3,
	tip_pos: Vector3,
	interact_held: bool,
	dom_stick: Vector2,
	delta: float
) -> bool:
	if _gizmo == null or _selected_object_id.is_empty():
		if _gizmo_dragging:
			_finish_or_cancel_gizmo_drag(false)
		_quasimodal_grip_active = false
		return false
	var sel_mode: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
	# STRICT DISCREET SELECT vs TRANSFORM (with Spring-Loaded Quasimodal Grip exception while Grip is held!):
	# Gizmo handles ONLY intercept Point Select / Orb Select clicks when Move / Rotate / Scale is active,
	# OR while an active Quasimodal Grip drag is in progress!
	if not (_active_tool in ["move", "rotate", "scale"]) and not _quasimodal_grip_active:
		if _gizmo_dragging:
			_finish_or_cancel_gizmo_drag(false)
		return false
	if sel_mode != "object":
		var has_sub_for_giz: bool = (_mesh_builder != null and _mesh_builder.get_subobject_selection_count() > 0) or (_topo_overlay != null and _topo_overlay.get_selected_count(_selected_object_id, sel_mode) > 0)
		if not has_sub_for_giz:
			if _gizmo_dragging:
				_finish_or_cancel_gizmo_drag(false)
			_quasimodal_grip_active = false
			return false

	var target_node: Node3D = _mesh_builder.get_object_node(_selected_object_id) if _mesh_builder != null else null
	if target_node == null:
		if _gizmo_dragging:
			_finish_or_cancel_gizmo_drag(false)
		_quasimodal_grip_active = false
		return false

	if _gizmo_dragging:
		if not interact_held:
			_finish_or_cancel_gizmo_drag(true)
			return true
		if not _is_controller_pose_valid(dom_ctrl):
			return true

		var cur_hand: Vector3 = dom_ctrl.global_position
		var cur_rot: Quaternion = dom_ctrl.global_transform.basis.orthonormalized().get_rotation_quaternion()
		var hand_delta_w: Vector3 = cur_hand - _gizmo_drag_last_pos
		var hand_dq_w: Quaternion = (cur_rot * _gizmo_drag_last_rot.inverse()).normalized()
		_gizmo_drag_last_pos = cur_hand
		_gizmo_drag_last_rot = cur_rot

		var inv_w_basis: Basis = _world_root.global_transform.basis.inverse()
		var cam_right: Vector3 = xr_camera.global_transform.basis.x.normalized() if xr_camera != null else Vector3.RIGHT
		var cam_up: Vector3 = xr_camera.global_transform.basis.y.normalized() if xr_camera != null else Vector3.UP
		var lr_ud_motion: float = hand_delta_w.dot(cam_right) + hand_delta_w.dot(cam_up)
		var stick_lr: float = dom_stick.x if absf(dom_stick.x) > 0.18 else 0.0
		var is_free: bool = (_gizmo_drag_axis_id == "free")

		if _gizmo_drag_mode == "extrude_pull":
			var raw_axis_d: float = hand_delta_w.dot(_gizmo_drag_axis_world)
			var w_scale_ep: float = maxf(_world_root.global_basis.get_scale().x, 0.001)
			var axis_d: float = raw_axis_d / w_scale_ep
			var d_pull: Vector3 = inv_w_basis * (_gizmo_drag_axis_world * raw_axis_d)
			_gizmo_drag_accum_delta += d_pull
			_gizmo_drag_total_move += axis_d
			_gizmo.set_live_metric_badge("Extrude: %+.2f m" % _gizmo_drag_total_move, cur_hand, true)
			return true

		if _gizmo_drag_mode == "move":
			var move_w: Vector3 = Vector3.ZERO
			if is_free:
				# Center Free Modify Circle: follows controller freely anywhere in 3D space!
				move_w = hand_delta_w + cam_right * (stick_lr * 1.15 * delta)
			else:
				# Axis Locked Move: follows controller along axis + Left/Right thumbstick fine nudge!
				var along: float = hand_delta_w.dot(_gizmo_drag_axis_world) + stick_lr * 1.15 * delta
				_gizmo_drag_total_move += along
				move_w = _gizmo_drag_axis_world * along
			var d_wr: Vector3 = inv_w_basis * move_w
			var badge_m: String = "Free Move" if is_free else ("Move %s: %+.2f m" % [_gizmo_drag_axis_id.to_upper(), _gizmo_drag_total_move])
			_gizmo.set_live_metric_badge(badge_m, cur_hand, true)

			if _is_editing_armature_bones():
				_gizmo_drag_accum_delta += d_wr
				_gizmo_drag_stream_accum += delta
				if _gizmo_drag_stream_accum >= 0.05 and _gizmo_drag_accum_delta.length_squared() > 1e-6:
					_gizmo_drag_stream_accum = 0.0
					_gizmo_drag_streamed = true
					var bname_m: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
					var bpart_m: String = _armature_mgr.active_bone_part if _armature_mgr != null else "body"
					bone_joint_moved.emit(_selected_object_id, bname_m, bpart_m, _gizmo_drag_accum_delta, false)
					_gizmo_drag_accum_delta = Vector3.ZERO
			elif _is_posing_armature():
				_gizmo_drag_accum_delta += d_wr
				_gizmo_drag_stream_accum += delta
				if _gizmo_drag_stream_accum >= 0.03 and _gizmo_drag_accum_delta.length_squared() > 1e-6:
					_gizmo_drag_stream_accum = 0.0
					_gizmo_drag_streamed = true
					var bname_pm: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
					if not bname_pm.is_empty():
						bone_pose_transform_requested.emit(_selected_object_id, bname_pm, _gizmo_drag_accum_delta, Quaternion.IDENTITY, Vector3.ONE, false, false)
					_gizmo_drag_accum_delta = Vector3.ZERO
			elif sel_mode == "object":
				_gizmo_drag_accum_delta += d_wr
				var snap_ax_vr: Vector3 = Vector3.ZERO if is_free else (inv_w_basis * _gizmo_drag_axis_world)
				var eff_delta: Vector3 = _gizmo.snap_move_delta(_gizmo_drag_accum_delta, snap_ax_vr, is_free)
				if _gizmo_multi_start.size() > 1:
					for mid in _gizmo_multi_start.keys():
						var mrec: Dictionary = _gizmo_multi_start[mid]
						var mn: Node3D = mrec["node"] as Node3D
						if mn != null and is_instance_valid(mn):
							mn.position = (mrec["pos"] as Vector3) + eff_delta
				else:
					target_node.position = _gizmo_drag_start_obj_pos + eff_delta
				_gizmo_drag_stream_accum += delta
				if _gizmo_drag_stream_accum >= 0.04:
					_gizmo_drag_stream_accum = 0.0
					_gizmo_drag_streamed = true
					_emit_gizmo_multi_transforms(false)
			else:
				_gizmo_drag_accum_delta += d_wr
				_gizmo_drag_stream_accum += delta
				if _gizmo_drag_stream_accum >= 0.08 and _gizmo_drag_accum_delta.length_squared() > 1e-6:
					_gizmo_drag_stream_accum = 0.0
					_gizmo_drag_streamed = true
					subobject_move_requested.emit(_selected_object_id, _gizmo_drag_accum_delta, false)
					_gizmo_drag_accum_delta = Vector3.ZERO

		elif _gizmo_drag_mode == "scale":
			# Unified Scale Controls: axis-aligned drag OR L/R + U/D playspace movement + L/R thumbstick!
			var along_s: float = 0.0 if is_free else hand_delta_w.dot(_gizmo_drag_axis_world)
			var primary_delta: float = along_s if (not is_free and absf(along_s) >= absf(lr_ud_motion) * 0.75) else lr_ud_motion
			var scale_delta: float = primary_delta * 2.4 + stick_lr * 1.65 * delta
			_gizmo_drag_total_scale = clampf(_gizmo_drag_total_scale * exp(scale_delta), 0.05, 12.0)
			var total_sv: Vector3 = _axis_scale_vector(_gizmo_drag_axis_id, _gizmo_drag_total_scale)
			var step_sv: Vector3 = _axis_scale_vector(_gizmo_drag_axis_id, clampf(exp(scale_delta), 0.72, 1.38))

			var badge_s: String = ("Free Scale: %.2fx" % _gizmo_drag_total_scale) if is_free else ("Scale %s: %.2fx" % [_gizmo_drag_axis_id.to_upper(), _gizmo_drag_total_scale])
			_gizmo.set_live_metric_badge(badge_s, cur_hand, true)

			if _is_posing_armature():
				_gizmo_drag_accum_scale_vec = Vector3(
					_gizmo_drag_accum_scale_vec.x * step_sv.x,
					_gizmo_drag_accum_scale_vec.y * step_sv.y,
					_gizmo_drag_accum_scale_vec.z * step_sv.z
				)
				_gizmo_drag_stream_accum += delta
				if _gizmo_drag_stream_accum >= 0.03 and _gizmo_drag_accum_scale_vec.distance_to(Vector3.ONE) > 0.005:
					_gizmo_drag_stream_accum = 0.0
					_gizmo_drag_streamed = true
					var bname_ps: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
					if not bname_ps.is_empty():
						bone_pose_transform_requested.emit(_selected_object_id, bname_ps, Vector3.ZERO, Quaternion.IDENTITY, _gizmo_drag_accum_scale_vec, false, false)
					_gizmo_drag_accum_scale_vec = Vector3.ONE
			elif sel_mode == "object" and not _is_editing_armature_bones():
				var axis_wr_s: Vector3 = Vector3.ZERO if is_free else (inv_w_basis * _gizmo_drag_axis_world).normalized()
				if _gizmo_multi_start.size() > 1:
					var g_inv: Basis = _gizmo_drag_start_basis_wr.inverse()
					for sid in _gizmo_multi_start.keys():
						var srec: Dictionary = _gizmo_multi_start[sid]
						var sn: Node3D = srec["node"] as Node3D
						if sn != null and is_instance_valid(sn):
							var s_start: Vector3 = srec["scale"] as Vector3
							var local_sv: Vector3 = SpatialTransformGizmo.project_axis_scale_to_local(srec["rot"] as Quaternion, axis_wr_s, _gizmo_drag_total_scale)
							sn.scale = Vector3(
								clampf(s_start.x * local_sv.x, 0.05, 15.0),
								clampf(s_start.y * local_sv.y, 0.05, 15.0),
								clampf(s_start.z * local_sv.z, 0.05, 15.0)
							)
							var rel_g: Vector3 = g_inv * ((srec["pos"] as Vector3) - _gizmo_drag_start_pivot_wr)
							sn.position = _gizmo_drag_start_pivot_wr + _gizmo_drag_start_basis_wr * Vector3(rel_g.x * total_sv.x, rel_g.y * total_sv.y, rel_g.z * total_sv.z)
				else:
					var local_sv_1: Vector3 = SpatialTransformGizmo.project_axis_scale_to_local(_gizmo_drag_start_obj_rot, axis_wr_s, _gizmo_drag_total_scale)
					target_node.scale = Vector3(
						clampf(_gizmo_drag_start_obj_scale.x * local_sv_1.x, 0.05, 15.0),
						clampf(_gizmo_drag_start_obj_scale.y * local_sv_1.y, 0.05, 15.0),
						clampf(_gizmo_drag_start_obj_scale.z * local_sv_1.z, 0.05, 15.0)
					)
					# Keep scaling strictly centered around the object's current visual pivot (never drift toward spawn/world origin!)
					if _mesh_builder != null:
						var new_ctr_w: Vector3 = _mesh_builder.get_object_aabb_world(_selected_object_id).get_center()
						var pivot_drift_w: Vector3 = _gizmo_drag_start_pivot_world - new_ctr_w
						if pivot_drift_w.length_squared() > 1e-8:
							target_node.position += inv_w_basis * pivot_drift_w
				_gizmo_drag_stream_accum += delta
				if _gizmo_drag_stream_accum >= 0.04:
					_gizmo_drag_stream_accum = 0.0
					_gizmo_drag_streamed = true
					_emit_gizmo_multi_transforms(false)
			elif _is_editing_armature_bones():
				pass
			else:
				_gizmo_drag_accum_scale_vec = Vector3(
					_gizmo_drag_accum_scale_vec.x * step_sv.x,
					_gizmo_drag_accum_scale_vec.y * step_sv.y,
					_gizmo_drag_accum_scale_vec.z * step_sv.z
				)
				_gizmo_drag_stream_accum += delta
				if _gizmo_drag_stream_accum >= 0.08 and _gizmo_drag_accum_scale_vec.distance_to(Vector3.ONE) > 0.008:
					_gizmo_drag_stream_accum = 0.0
					_gizmo_drag_streamed = true
					_prepare_vr_subobj_scale_meta(_gizmo_drag_axis_id, true)
					subobject_scale_vec_requested.emit(_selected_object_id, _gizmo_drag_accum_scale_vec, false)
					_gizmo_drag_accum_scale_vec = Vector3.ONE

		elif _gizmo_drag_mode == "rotate":
			if is_free:
				# Center Free Modify Circle: rotates freely following your controller's exact 3D orientation!
				var world_rot_q: Quaternion = inv_w_basis.orthonormalized().get_rotation_quaternion()
				var dq_wr: Quaternion = (world_rot_q * hand_dq_w * world_rot_q.inverse()).normalized()
				if absf(stick_lr) > 0.01:
					dq_wr = (Quaternion(Vector3.UP, stick_lr * 2.2 * delta) * dq_wr).normalized()
				_gizmo.set_live_metric_badge("Free Rotate (Follow Hand)", cur_hand, true)
				if _is_posing_armature():
					_gizmo_drag_accum_rot = (dq_wr * _gizmo_drag_accum_rot).normalized()
					_gizmo_drag_stream_accum += delta
					if _gizmo_drag_stream_accum >= 0.03 and absf(_gizmo_drag_accum_rot.get_angle()) > 0.004:
						_gizmo_drag_stream_accum = 0.0
						_gizmo_drag_streamed = true
						var bp_f: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
						if not bp_f.is_empty():
							bone_pose_transform_requested.emit(_selected_object_id, bp_f, Vector3.ZERO, _gizmo_drag_accum_rot, Vector3.ONE, false, false)
						_gizmo_drag_accum_rot = Quaternion.IDENTITY
				elif sel_mode == "object" and not _is_editing_armature_bones():
					if _gizmo_multi_start.size() > 1:
						for rid in _gizmo_multi_start.keys():
							var rn: Node3D = (_gizmo_multi_start[rid] as Dictionary)["node"] as Node3D
							if rn != null and is_instance_valid(rn):
								rn.position = _gizmo_drag_start_pivot_wr + (dq_wr * (rn.position - _gizmo_drag_start_pivot_wr))
								rn.quaternion = (dq_wr * rn.quaternion).normalized()
					else:
						target_node.quaternion = (dq_wr * target_node.quaternion).normalized()
					_gizmo_drag_stream_accum += delta
					if _gizmo_drag_stream_accum >= 0.04:
						_gizmo_drag_stream_accum = 0.0
						_gizmo_drag_streamed = true
						_emit_gizmo_multi_transforms(false)
				else:
					_gizmo_drag_accum_rot = (dq_wr * _gizmo_drag_accum_rot).normalized()
					_gizmo_drag_stream_accum += delta
					if _gizmo_drag_stream_accum >= 0.08:
						_gizmo_drag_stream_accum = 0.0
						_gizmo_drag_streamed = true
						_last_subobj_transform_meta = {"space": "world"}
						subobject_rotate_requested.emit(_selected_object_id, _gizmo_drag_accum_rot, false)
						_gizmo_drag_accum_rot = Quaternion.IDENTITY
			else:
				# Axis-Locked Rotate: strictly locked to true World/Local axis plane!
				var wrist_spin: float = _extract_twist_angle_around_axis(hand_dq_w, _gizmo_drag_axis_world)
				var rad_v: Vector3 = (cur_hand - _gizmo_drag_start_pivot_world)
				rad_v -= _gizmo_drag_axis_world * rad_v.dot(_gizmo_drag_axis_world)
				var slide_spin: float = 0.0
				if rad_v.length() > 0.05:
					var tangent_w: Vector3 = _gizmo_drag_axis_world.cross(rad_v.normalized()).normalized()
					slide_spin = hand_delta_w.dot(tangent_w) / maxf(0.18, rad_v.length())
				else:
					slide_spin = lr_ud_motion * 3.2
				var stick_spin: float = stick_lr * 2.4 * delta
				var frame_ang: float = wrist_spin + slide_spin + stick_spin
				_gizmo_drag_total_angle += frame_ang

				var coarse: bool = input_router != null and input_router.is_axis_lock_held()
				var eff_total: float = _gizmo.evaluate_total_angle_snap(_gizmo_drag_total_angle, coarse)
				var axis_wr: Vector3 = (inv_w_basis * _gizmo_drag_axis_world).normalized()
				_gizmo.set_live_metric_badge("Rotate %s: %+.1f°" % [_gizmo_drag_axis_id.to_upper(), rad_to_deg(eff_total)], cur_hand, true)

				if _is_posing_armature():
					if absf(frame_ang) > 0.0005:
						var dq_p := Quaternion(axis_wr, frame_ang).normalized()
						_gizmo_drag_accum_rot = (dq_p * _gizmo_drag_accum_rot).normalized()
					_gizmo_drag_stream_accum += delta
					if _gizmo_drag_stream_accum >= 0.03 and absf(_gizmo_drag_accum_rot.get_angle()) > 0.004:
						_gizmo_drag_stream_accum = 0.0
						_gizmo_drag_streamed = true
						var bp_a: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
						if not bp_a.is_empty():
							bone_pose_transform_requested.emit(_selected_object_id, bp_a, Vector3.ZERO, _gizmo_drag_accum_rot, Vector3.ONE, false, false)
						_gizmo_drag_accum_rot = Quaternion.IDENTITY
				elif sel_mode == "object" and not _is_editing_armature_bones():
					var total_q := Quaternion(axis_wr, eff_total).normalized()
					if _gizmo_multi_start.size() > 1:
						for rid2 in _gizmo_multi_start.keys():
							var rrec: Dictionary = _gizmo_multi_start[rid2]
							var rn2: Node3D = rrec["node"] as Node3D
							if rn2 != null and is_instance_valid(rn2):
								rn2.position = _gizmo_drag_start_pivot_wr + (total_q * ((rrec["pos"] as Vector3) - _gizmo_drag_start_pivot_wr))
								rn2.quaternion = (total_q * (rrec["rot"] as Quaternion)).normalized()
					else:
						target_node.quaternion = (total_q * _gizmo_drag_start_obj_rot).normalized()
					_gizmo_drag_stream_accum += delta
					if _gizmo_drag_stream_accum >= 0.04:
						_gizmo_drag_stream_accum = 0.0
						_gizmo_drag_streamed = true
						_emit_gizmo_multi_transforms(false)
				elif _is_editing_armature_bones():
					pass
				else:
					if absf(frame_ang) > 0.0005:
						var dq_step := Quaternion(axis_wr, frame_ang).normalized()
						_gizmo_drag_accum_rot = (dq_step * _gizmo_drag_accum_rot).normalized()
					_gizmo_drag_stream_accum += delta
					if _gizmo_drag_stream_accum >= 0.08 and absf(_gizmo_drag_accum_rot.get_angle()) > 0.004:
						_gizmo_drag_stream_accum = 0.0
						_gizmo_drag_streamed = true
						var dq_emit_a: Quaternion = _prepare_vr_subobj_rotate_quat(_gizmo_drag_accum_rot, _gizmo_drag_axis_id, _gizmo_drag_start_obj_rot)
						subobject_rotate_requested.emit(_selected_object_id, dq_emit_a, false)
						_gizmo_drag_accum_rot = Quaternion.IDENTITY
		return true

	# Zero-Miss Analytical Geometric Ray-Handle Picker (works cleanly on Move, Rotate, Scale & Free Center!)
	if not _is_controller_pose_valid(dom_ctrl):
		return false
	var ghit: Dictionary = _gizmo.pick_handle_by_ray(ray_origin, ray_dir, tip_pos)
	if ghit.is_empty():
		if not _gizmo_hovered_axis_id.is_empty():
			_gizmo_hovered_axis_id = ""
			_gizmo.set_hover_and_active_axis("", _gizmo_selected_axis_id)
		return false

	var aid: String = str(ghit.get("axis_id", ""))
	var gmode: String = str(ghit.get("mode", _active_tool))
	var gp: Vector3 = ghit.get("hit_pos", tip_pos) as Vector3
	var local_ax: Vector3 = ghit.get("axis_local", Vector3.RIGHT) as Vector3

	if aid != _gizmo_hovered_axis_id:
		_gizmo_hovered_axis_id = aid
		_gizmo.set_hover_and_active_axis(aid, _gizmo_selected_axis_id)
		if input_router != null:
			input_router.trigger_haptic(true, 190.0, 0.20, 0.014)

	_update_pointer_visuals(ray_origin, gp, true, Color(1.0, 0.92, 0.28))
	if interact_held:
		_begin_gizmo_drag(gmode, aid, local_ax, dom_ctrl, target_node, sel_mode)
	return true


func _process_palette_thumbstick_locomotion(stick: Vector2, delta: float) -> void:
	if stick.length() < 0.22:
		return
	var cam_basis: Basis = xr_camera.global_transform.basis
	var fwd: Vector3 = -cam_basis.z
	fwd.y = 0.0
	if fwd.length_squared() < 0.001:
		return
	fwd = fwd.normalized()
	var right_v: Vector3 = cam_basis.x
	right_v.y = 0.0
	xr_origin.global_position += (right_v.normalized() * stick.x + fwd * stick.y) * 2.2 * delta


func _cast_scene_ray(origin: Vector3, dir: Vector3, max_dist: float) -> Dictionary:
	if not (origin.is_finite() and dir.is_finite() and dir.length_squared() > 1e-8 and is_finite(max_dist) and max_dist > 0.0):
		return {}
	var space_state: PhysicsDirectSpaceState3D = get_world_3d().direct_space_state
	if space_state == null:
		return {}
	var query := PhysicsRayQueryParameters3D.create(origin, origin + dir * max_dist, 1 | 2)
	return space_state.intersect_ray(query)


func _is_grip_held(ctrl: XRController3D) -> bool:
	return ctrl.is_button_pressed("grip_click") or ctrl.get_float("grip") > GRIP_THRESHOLD


func _is_trigger_held(ctrl: XRController3D) -> bool:
	return ctrl.is_button_pressed("trigger_click") or ctrl.get_float("trigger") > TRIGGER_THRESHOLD


func set_sculpt_radius(r: float) -> void:
	_sculpt_radius = clampf(r, 0.04, 0.75)


func set_sculpt_strength(s: float) -> void:
	_sculpt_strength = clampf(s, 0.05, 1.0)


func _update_pointer_visuals(ray_origin: Vector3, hit_point: Vector3, has_hit: bool, color: Color) -> void:
	var dist: float = ray_origin.distance_to(hit_point)
	var show_beam: bool = (dist > 0.04) and ((not _in_proximity_mode) or has_hit)
	_proximity_tip.visible = _in_proximity_mode and (dist <= 0.04)
	_laser_mesh.visible = false
	if _laser_beam != null:
		_laser_beam.visible = show_beam
		if show_beam:
			var dir: Vector3 = (hit_point - ray_origin).normalized()
			if dir.length_squared() < 1e-6:
				dir = Vector3.FORWARD
			var up_ref: Vector3 = Vector3.UP if absf(dir.dot(Vector3.UP)) < 0.98 else Vector3.RIGHT
			var bx: Vector3 = up_ref.cross(dir).normalized()
			var bz: Vector3 = dir.cross(bx).normalized()
			_laser_beam.global_transform = Transform3D(Basis(bx, dir, bz), (ray_origin + hit_point) * 0.5)
			_laser_beam.scale = Vector3(1.0, dist, 1.0)
			if _laser_beam.material_override is StandardMaterial3D:
				(_laser_beam.material_override as StandardMaterial3D).albedo_color = Color(color.r, color.g, color.b, 0.88)
	_laser_hit_dot.visible = has_hit
	if has_hit:
		_laser_hit_dot.global_position = hit_point


func _build_xr_rig() -> void:
	xr_origin = XROrigin3D.new()
	xr_origin.name = "XROrigin3D"
	add_child(xr_origin)

	xr_camera = XRCamera3D.new()
	xr_camera.name = "XRCamera3D"
	xr_camera.near = 0.02
	xr_camera.far = 250.0
	xr_origin.add_child(xr_camera)

	left_controller = XRController3D.new()
	left_controller.name = "LeftController"
	left_controller.tracker = &"left_hand"
	left_controller.pose = &"aim"
	xr_origin.add_child(left_controller)
	_attach_hand_ring(left_controller, Color(0.32, 0.78, 1.0))

	right_controller = XRController3D.new()
	right_controller.name = "RightController"
	right_controller.tracker = &"right_hand"
	right_controller.pose = &"aim"
	xr_origin.add_child(right_controller)
	_attach_hand_ring(right_controller, Color(1.0, 0.68, 0.22))

	_proximity_tip = MeshInstance3D.new()
	_proximity_tip.position = Vector3(0.0, 0.0, -0.055)
	var tip_sphere := SphereMesh.new()
	tip_sphere.radius = 0.011
	tip_sphere.height = 0.022
	_proximity_tip.mesh = tip_sphere
	var tip_mat := StandardMaterial3D.new()
	tip_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	tip_mat.albedo_color = Color(1.0, 0.84, 0.24)
	_proximity_tip.material_override = tip_mat
	_proximity_tip.visible = false
	right_controller.add_child(_proximity_tip)

	_laser_immediate = ImmediateMesh.new()
	_laser_mesh = MeshInstance3D.new()
	_laser_mesh.mesh = _laser_immediate
	_laser_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var laser_mat := StandardMaterial3D.new()
	laser_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	laser_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	laser_mat.albedo_color = Color(0.45, 0.88, 1.0, 0.85)
	_laser_mesh.material_override = laser_mat
	_laser_mesh.visible = false
	add_child(_laser_mesh)

	_laser_beam = MeshInstance3D.new()
	_laser_beam.name = "LaserBeamCylinder"
	var beam_cyl := CylinderMesh.new()
	beam_cyl.height = 1.0
	beam_cyl.top_radius = 0.0018
	beam_cyl.bottom_radius = 0.0024
	beam_cyl.radial_segments = 8
	beam_cyl.rings = 1
	_laser_beam.mesh = beam_cyl
	var beam_mat := StandardMaterial3D.new()
	beam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	beam_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	beam_mat.albedo_color = Color(0.35, 0.95, 1.0, 0.88)
	beam_mat.render_priority = 60
	_laser_beam.material_override = beam_mat
	_laser_beam.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_laser_beam.visible = false
	add_child(_laser_beam)

	_laser_hit_dot = MeshInstance3D.new()
	var dot_mesh := SphereMesh.new()
	dot_mesh.radius = 0.012
	dot_mesh.height = 0.024
	_laser_hit_dot.mesh = dot_mesh
	var dot_mat := StandardMaterial3D.new()
	dot_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dot_mat.albedo_color = Color(1.0, 0.72, 0.20)
	_laser_hit_dot.material_override = dot_mat
	_laser_hit_dot.visible = false
	add_child(_laser_hit_dot)

	_two_hand_immediate = ImmediateMesh.new()
	_two_hand_tether = MeshInstance3D.new()
	_two_hand_tether.mesh = _two_hand_immediate
	_two_hand_tether.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var tether_mat := StandardMaterial3D.new()
	tether_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	tether_mat.albedo_color = Color(0.28, 0.94, 0.84)
	_two_hand_tether.material_override = tether_mat
	_two_hand_tether.visible = false
	add_child(_two_hand_tether)

	_scale_badge = Label3D.new()
	_scale_badge.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_scale_badge.no_depth_test = true
	_scale_badge.font_size = 28
	_scale_badge.pixel_size = 0.0020
	_scale_badge.modulate = Color(0.32, 0.96, 0.88)
	_scale_badge.visible = false
	add_child(_scale_badge)

	# 3D Curve Ribbon Preview
	_curve_preview_imm = ImmediateMesh.new()
	_curve_preview_mesh = MeshInstance3D.new()
	_curve_preview_mesh.mesh = _curve_preview_imm
	_curve_preview_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var cpmat := StandardMaterial3D.new()
	cpmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	cpmat.albedo_color = Color(0.35, 0.96, 0.72)
	_curve_preview_mesh.material_override = cpmat
	_curve_preview_mesh.visible = false
	add_child(_curve_preview_mesh)

	# 6-DoF Sculpt Brush Volume Sphere
	_sculpt_brush_sphere = MeshInstance3D.new()
	var sbs := SphereMesh.new()
	sbs.radius = 1.0
	sbs.height = 2.0
	sbs.radial_segments = 20
	sbs.rings = 12
	_sculpt_brush_sphere.mesh = sbs
	_sculpt_brush_sphere.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var sbmat := StandardMaterial3D.new()
	sbmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	sbmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	sbmat.cull_mode = BaseMaterial3D.CULL_DISABLED
	sbmat.albedo_color = Color(0.96, 0.38, 0.65, 0.22)
	_sculpt_brush_sphere.material_override = sbmat
	_sculpt_brush_sphere.visible = false
	add_child(_sculpt_brush_sphere)

	# Resizable 3D Orb Select Volume Sphere (Cyan = Add, Red-Orange = Remove)
	_select_orb_sphere = MeshInstance3D.new()
	_select_orb_sphere.name = "SelectOrbSphere"
	var sos := SphereMesh.new()
	sos.radius = 1.0
	sos.height = 2.0
	sos.radial_segments = 24
	sos.rings = 14
	_select_orb_sphere.mesh = sos
	_select_orb_sphere.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var somat := StandardMaterial3D.new()
	somat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	somat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	somat.cull_mode = BaseMaterial3D.CULL_DISABLED
	somat.albedo_color = Color(0.24, 0.88, 1.0, 0.24)
	_select_orb_sphere.material_override = somat
	_select_orb_sphere.visible = false
	add_child(_select_orb_sphere)

	_select_orb_label = Label3D.new()
	_select_orb_label.name = "SelectOrbLabel"
	_select_orb_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_select_orb_label.no_depth_test = true
	_select_orb_label.font_size = 24
	_select_orb_label.pixel_size = 0.0014
	_select_orb_label.outline_size = 5
	_select_orb_label.visible = false
	add_child(_select_orb_label)


func _attach_hand_ring(parent_ctrl: XRController3D, color: Color) -> void:
	var torus := MeshInstance3D.new()
	var tm := TorusMesh.new()
	tm.inner_radius = 0.022
	tm.outer_radius = 0.029
	tm.rings = 18
	tm.ring_segments = 10
	torus.mesh = tm
	torus.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	mat.emission_enabled = true
	mat.emission = color
	mat.emission_energy_multiplier = 0.35
	torus.material_override = mat
	parent_ctrl.add_child(torus)

	var pointer_cone := MeshInstance3D.new()
	var cm := CylinderMesh.new()
	cm.top_radius = 0.002
	cm.bottom_radius = 0.009
	cm.height = 0.045
	pointer_cone.mesh = cm
	pointer_cone.position = Vector3(0.0, 0.0, -0.025)
	pointer_cone.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
	pointer_cone.material_override = mat
	parent_ctrl.add_child(pointer_cone)
