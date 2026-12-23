class_name DesktopController
extends Node3D

## Blender-Style Desktop (Flat-Screen) Viewport & Modeling Controller.
## Programmatically constructs DesktopCamera3D and a Tab-hold Radial Pie Menu.
##
## Controls:
##   - MMB Drag (or Alt + LMB): Orbit around pivot
##   - Shift + MMB Drag (or Alt + Shift + LMB): Pan camera & pivot
##   - Mouse Wheel: Smooth zoom toward pivot
##   - LMB Click: Select mesh, apply active modeling tool at clicked face, or snap to peer frustum
##   - Tab (Hold & Release): Open Blender-style 8-slice Radial Pie Menu at cursor
##   - G / R / S (+ optional X / Y / Z axis lock): Modal Grab / Rotate / Scale selected object
##   - F / Numpad . : Frame selected object
##   - Numpad 1 / 3 / 7 : Front / Right / Top orthographic-style viewpoints
##   - Ctrl+Z / Ctrl+Shift+Z : Undo / Redo

const MenuCatalog = preload("res://scripts/menu_catalog.gd")

signal object_selected(object_id: String)
signal object_multi_selected(object_id: String, additive: bool)
signal bone_selected(armature_id: String, bone_name: String, part: String, additive: bool)
signal subobject_picked(object_id: String, mode: String, count: int)
signal tool_applied(op: String, object_id: String, hit_point_local: Vector3, hit_normal_local: Vector3)
signal object_transform_committed(object_id: String, local_pos: Vector3, local_rot: Quaternion, local_scale: Vector3, record_undo: bool)
signal objects_transform_committed(transforms: Array, record_undo: bool)
signal subobject_move_requested(object_id: String, delta_world_root: Vector3, record_undo: bool)
signal subobject_rotate_requested(object_id: String, delta_rot: Quaternion, record_undo: bool)
signal subobject_scale_vec_requested(object_id: String, scale_vec: Vector3, record_undo: bool)
signal bone_joint_moved(armature_id: String, bone_name: String, part: String, delta_world_root: Vector3, record_undo: bool)
signal bone_pose_transform_requested(armature_id: String, bone_name: String, delta_pos: Vector3, delta_rot: Quaternion, delta_scale: Vector3, insert_keyframe: bool, record_undo: bool)
signal object_lease_requested(object_id: String)
signal object_lease_released(object_id: String)
signal peer_frustum_clicked(peer_id: String)
signal tool_selected_from_pie(tool_name: String)
signal primitive_requested(primitive_name: String)
signal quick_action_requested(action_name: String)
signal desktop_brush_stroke_point(ray_origin: Vector3, ray_dir: Vector3, phase: String, shift_held: bool, ctrl_held: bool)
signal modal_hint_changed(hint_text: String)
signal camera_view_exited()
signal lasso_select_requested(polygon: Array, action: String, cam_data: Dictionary)

# ---------------------------------------------------------------------------
# Custom Tab-Hold Radial Pie Menu Overlay
# ---------------------------------------------------------------------------

class RadialPieOverlay:
	extends Control

	signal slice_activated(slice_id: String)

	const OUTER_RADIUS: float = 166.0
	const INNER_RADIUS: float = 42.0
	var center_label: String = "TOOLS"

	var slices: Array[Dictionary] = [
		{"id": "select", "label": "Select", "color": Color(0.32, 0.78, 1.0)},
		{"id": "move", "label": "Move (G)", "color": Color(0.24, 0.86, 0.68)},
		{"id": "extrude", "label": "Extrude", "color": Color(1.0, 0.68, 0.20)},
		{"id": "bevel", "label": "Bevel", "color": Color(0.96, 0.44, 0.62)},
		{"id": "subdivide", "label": "Subdiv", "color": Color(0.70, 0.54, 1.0)},
		{"id": "smooth", "label": "Smooth", "color": Color(0.42, 0.90, 0.54)},
		{"id": "add_cube", "label": "+ Cube", "color": Color(0.95, 0.82, 0.30)},
		{"id": "delete", "label": "Delete", "color": Color(0.96, 0.32, 0.34)},
	]

	var center_pos: Vector2 = Vector2.ZERO
	var hovered_index: int = -1
	var is_open: bool = false

	func _ready() -> void:
		set_anchors_preset(Control.PRESET_FULL_RECT)
		mouse_filter = Control.MOUSE_FILTER_IGNORE
		visible = false

	func open_at(pos: Vector2) -> void:
		center_pos = pos
		hovered_index = -1
		is_open = true
		visible = true
		queue_redraw()

	func update_mouse(pos: Vector2) -> void:
		if not is_open:
			return
		var delta_v: Vector2 = pos - center_pos
		if delta_v.length() < INNER_RADIUS * 0.75:
			hovered_index = -1
		else:
			var angle: float = fposmod(atan2(delta_v.y, delta_v.x) + PI / float(slices.size()), TAU)
			hovered_index = int(floor(angle / (TAU / float(slices.size())))) % slices.size()
		queue_redraw()

	func close_and_commit() -> void:
		if not is_open:
			return
		is_open = false
		visible = false
		if hovered_index >= 0 and hovered_index < slices.size():
			slice_activated.emit(str(slices[hovered_index]["id"]))


	func cancel() -> void:
		if not is_open:
			return
		is_open = false
		visible = false
		hovered_index = -1
		queue_redraw()

	func _draw() -> void:
		if not is_open:
			return
		var count: int = slices.size()
		var step: float = TAU / float(count)
		var font: Font = ThemeDB.fallback_font

		# Soft backdrop disc
		draw_circle(center_pos, OUTER_RADIUS + 8.0, Color(0.05, 0.07, 0.11, 0.72))

		for i in range(count):
			var a0: float = float(i) * step - step * 0.5 + 0.03
			var a1: float = float(i + 1) * step - step * 0.5 - 0.03
			var hovered: bool = (i == hovered_index)
			var accent: Color = slices[i]["color"]
			var fill: Color = Color(accent.r, accent.g, accent.b, 0.85) if hovered else Color(0.11, 0.14, 0.21, 0.88)
			var r_out: float = OUTER_RADIUS + (10.0 if hovered else 0.0)

			var pts := PackedVector2Array()
			var segs: int = 12
			for s in range(segs + 1):
				var a: float = lerpf(a0, a1, float(s) / float(segs))
				pts.append(center_pos + Vector2(cos(a), sin(a)) * r_out)
			for s in range(segs, -1, -1):
				var a: float = lerpf(a0, a1, float(s) / float(segs))
				pts.append(center_pos + Vector2(cos(a), sin(a)) * INNER_RADIUS)

			draw_colored_polygon(pts, fill)
			draw_arc(center_pos, r_out, a0, a1, 14, accent, 2.5 if hovered else 1.5, true)

			var mid_a: float = (a0 + a1) * 0.5
			var label_r: float = (INNER_RADIUS + r_out) * 0.52
			var label_pos: Vector2 = center_pos + Vector2(cos(mid_a), sin(mid_a)) * label_r
			var txt: String = str(slices[i]["label"])
			var txt_size: Vector2 = font.get_string_size(txt, HORIZONTAL_ALIGNMENT_CENTER, -1, 14)
			var txt_color: Color = Color(0.04, 0.06, 0.09) if hovered else Color(0.92, 0.96, 1.0)
			draw_string(font, label_pos - Vector2(txt_size.x * 0.5, -5.0), txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 14, txt_color)

		# Center cancel ring
		draw_circle(center_pos, INNER_RADIUS - 3.0, Color(0.08, 0.10, 0.15, 0.95))
		draw_arc(center_pos, INNER_RADIUS - 3.0, 0.0, TAU, 32, Color(0.45, 0.60, 0.78, 0.8), 2.0, true)
		var center_txt: String = center_label if not center_label.is_empty() else "TOOLS"
		var csize: Vector2 = font.get_string_size(center_txt, HORIZONTAL_ALIGNMENT_CENTER, -1, 12)
		draw_string(font, center_pos - Vector2(csize.x * 0.5, -4.0), center_txt, HORIZONTAL_ALIGNMENT_LEFT, -1, 12, Color(0.75, 0.85, 0.95))


# ---------------------------------------------------------------------------
# Desktop Controller State
# ---------------------------------------------------------------------------

var camera: Camera3D

var _world_root: Node3D
var _mesh_builder: SpatialMeshBuilder
var _pie_menu: RadialPieOverlay
var _active: bool = true
var _active_tool: String = "select"
var _selected_object_id: String = ""

# Orbital camera parameters
var _pivot: Vector3 = Vector3(0.0, 1.0, 0.0)
var _distance: float = 3.6
var _yaw: float = 0.62
var _pitch: float = -0.34

# Smooth snap-to-peer / camera transition
var _snapping: bool = false
var _in_camera_view: bool = false
var _snap_target_pivot: Vector3 = Vector3.ZERO
var _snap_target_yaw: float = 0.0
var _snap_target_pitch: float = 0.0
var _snap_target_distance: float = 2.5

# Navigation drag flags
var _orbiting: bool = false
var _panning: bool = false
var _rmb_flying: bool = false

# Blender modal transform (G / R / S) + Plane Locks (Shift+X/Y/Z) + Numeric Typing
var _modal_mode: String = "" # "", "grab", "rotate", "scale"
var _modal_axis: String = "" # "", "x", "y", "z", "yz", "xz", "xy"
var _modal_axis_local: bool = false
var _modal_numeric: String = ""
var _modal_node: Node3D = null
var _modal_is_subobject: bool = false
var _modal_armature_mode: String = "" # "" | "EDIT" | "POSE"
var _armature_mgr: SpatialArmatureManager = null
var _modal_sub_delta: Vector3 = Vector3.ZERO
var _modal_sub_rot: Quaternion = Quaternion.IDENTITY
var _modal_sub_scale_vec: Vector3 = Vector3.ONE
var _modal_start_mouse: Vector2 = Vector2.ZERO
var _modal_start_pos: Vector3 = Vector3.ZERO
var _modal_start_pivot_world: Vector3 = Vector3.ZERO
var _modal_start_pivot_wr: Vector3 = Vector3.ZERO
var _modal_start_rot: Quaternion = Quaternion.IDENTITY
var _modal_start_scale: Vector3 = Vector3.ONE
var _modal_multi_start: Dictionary = {} # oid -> {node, pos, rot, scale}
var _pie_context: String = "tools" # "tools" | "mode" | "shading" | "add"
var _last_mouse_pos: Vector2 = Vector2.ZERO
var _has_mouse_pos: bool = false
var _gizmo: SpatialTransformGizmo = null
var _last_pose_scale_local: bool = false
var _lasso_mode: bool = false
var _lasso_dragging: bool = false
var _lasso_action: String = "replace"
var _lasso_points: PackedVector2Array = PackedVector2Array()


func set_lasso_mode(on: bool) -> void:
	_lasso_mode = on
	if not on:
		_lasso_dragging = false
		_lasso_points.clear()


func is_lasso_mode() -> bool:
	return _lasso_mode


func _commit_lasso_drag() -> void:
	_lasso_dragging = false
	if _lasso_points.size() < 3 or camera == null:
		_lasso_points.clear()
		return
	var vp_sz: Vector2 = get_viewport().get_visible_rect().size
	if vp_sz.x <= 1.0 or vp_sz.y <= 1.0:
		_lasso_points.clear()
		return
	var poly: Array = []
	for pt in _lasso_points:
		poly.append([clampf(pt.x / vp_sz.x, 0.0, 1.0), clampf(pt.y / vp_sz.y, 0.0, 1.0)])
	var cxf: Transform3D = (_world_root.global_transform.affine_inverse() * camera.global_transform) if _world_root != null else camera.global_transform
	var cbasis: Basis = cxf.basis.orthonormalized()
	var cam_data: Dictionary = {
		"cam_pos": [cxf.origin.x, cxf.origin.y, cxf.origin.z],
		"cam_right": [cbasis.x.x, cbasis.x.y, cbasis.x.z],
		"cam_up": [cbasis.y.x, cbasis.y.y, cbasis.y.z],
		"cam_forward": [-cbasis.z.x, -cbasis.z.y, -cbasis.z.z],
		"fov_y_deg": camera.fov,
		"aspect": vp_sz.x / maxf(vp_sz.y, 1.0),
	}
	lasso_select_requested.emit(poly, _lasso_action, cam_data)
	_lasso_points.clear()

# 3D Gizmo interactive handle dragging (Desktop mouse on Move / Rotate / Scale / Free handles)
var _gizmo_dragging: bool = false
var _gizmo_drag_streamed: bool = false
var _last_subobj_transform_meta: Dictionary = {"space": "world"}
var _gizmo_drag_mode: String = ""
var _gizmo_drag_axis_id: String = ""
var _gizmo_drag_axis_world: Vector3 = Vector3.UP
var _gizmo_drag_start_mouse: Vector2 = Vector2.ZERO
var _gizmo_drag_last_mouse: Vector2 = Vector2.ZERO
var _gizmo_drag_last_axis_t: float = 0.0
var _gizmo_drag_axis_t_valid: bool = false
var _gizmo_drag_start_pivot_world: Vector3 = Vector3.ZERO
var _gizmo_drag_start_pivot_wr: Vector3 = Vector3.ZERO
var _gizmo_drag_start_basis_wr: Basis = Basis.IDENTITY
var _gizmo_drag_node: Node3D = null
var _gizmo_drag_start_pos: Vector3 = Vector3.ZERO
var _gizmo_drag_start_rot: Quaternion = Quaternion.IDENTITY
var _gizmo_drag_start_scale: Vector3 = Vector3.ONE
var _gizmo_drag_multi_start: Dictionary = {}
var _gizmo_drag_is_subobject: bool = false
var _gizmo_drag_armature_mode: String = ""
var _gizmo_drag_total_move: float = 0.0
var _gizmo_drag_total_angle: float = 0.0
var _gizmo_drag_total_scale: float = 1.0
var _gizmo_drag_accum_delta: Vector3 = Vector3.ZERO
var _gizmo_drag_accum_rot: Quaternion = Quaternion.IDENTITY
var _gizmo_drag_accum_scale_vec: Vector3 = Vector3.ONE
var _gizmo_drag_stream_accum: float = 0.0
var _gizmo_hovered_axis_id: String = ""

# Presence cursor telemetry
var _last_cursor_world: Vector3 = Vector3(0.0, 1.0, 0.0)
var _last_ray_origin_world: Vector3 = Vector3.ZERO
var _last_ray_dir_world: Vector3 = Vector3.FORWARD
var _last_cursor_active: bool = false


func _ready() -> void:
	camera = Camera3D.new()
	camera.name = "DesktopCamera3D"
	camera.fov = 65.0
	camera.near = 0.03
	camera.far = 300.0
	add_child(camera)
	_apply_orbit_transform()


func setup(world_root: Node3D, mesh_builder: SpatialMeshBuilder, ui_layer: CanvasLayer) -> void:
	_world_root = world_root
	_mesh_builder = mesh_builder

	_pie_menu = RadialPieOverlay.new()
	_pie_menu.name = "RadialPieMenu"
	_pie_menu.z_index = 100
	_pie_menu.slice_activated.connect(_on_pie_slice_activated)
	ui_layer.add_child(_pie_menu)


func set_active(enabled: bool) -> void:
	_active = enabled
	set_process(enabled)
	set_process_input(enabled)
	set_process_unhandled_input(enabled)
	_orbiting = false
	_panning = false
	_rmb_flying = false
	if camera != null:
		camera.current = enabled
		if enabled:
			camera.fov = 65.0
			camera.make_current()
	if enabled:
		if DisplayServer.get_name() != "headless":
			Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
		var vp: Viewport = get_viewport()
		if vp != null:
			var fo: Control = vp.gui_get_focus_owner()
			if fo != null and not (fo is LineEdit or fo is TextEdit):
				fo.release_focus()
	else:
		cancel_active_modal()


func cancel_active_modal(explicit_user_cancel: bool = false) -> void:
	_cancel_desktop_gizmo_drag(explicit_user_cancel)
	_cancel_modal_transform()
	_lasso_dragging = false
	_lasso_points.clear()
	if _pie_menu != null and _pie_menu.is_open:
		_pie_menu.cancel()
	if bool(get_meta(&"_desktop_brush_dragging", false)):
		set_meta(&"_desktop_brush_dragging", false)
		desktop_brush_stroke_point.emit(Vector3.ZERO, Vector3.FORWARD, "end", false, false)


func get_last_subobject_transform_meta() -> Dictionary:
	return _last_subobj_transform_meta


func _prepare_gizmo_subobj_scale_meta() -> void:
	var orient: String = _gizmo.orientation.to_lower() if _gizmo != null else "global"
	if orient == "global" or _gizmo_drag_axis_id == "free":
		_last_subobj_transform_meta = {"space": "world"}
	elif orient == "local":
		_last_subobj_transform_meta = {"space": "local"}
	else:
		var bq: Quaternion = _gizmo_drag_start_basis_wr.orthonormalized().get_rotation_quaternion()
		_last_subobj_transform_meta = {
			"space": "world",
			"basis_rot": [bq.x, bq.y, bq.z, bq.w],
		}


func _prepare_gizmo_subobj_rotate_quat(dq_wr: Quaternion) -> Quaternion:
	var orient: String = _gizmo.orientation.to_lower() if _gizmo != null else "global"
	if orient == "local" and _gizmo_drag_axis_id in ["x", "y", "z"]:
		_last_subobj_transform_meta = {"space": "local"}
		var inv_r: Quaternion = _gizmo_drag_start_rot.normalized().inverse()
		return (inv_r * dq_wr * _gizmo_drag_start_rot.normalized()).normalized()
	_last_subobj_transform_meta = {"space": "world"}
	return dq_wr.normalized()


func is_active() -> bool:
	return _active


func set_active_tool(tool_name: String) -> void:
	if _active_tool != tool_name:
		if _gizmo_dragging and not (tool_name in ["move", "rotate", "scale"]):
			_cancel_desktop_gizmo_drag()
		if not _modal_mode.is_empty():
			_cancel_modal_transform()
	_active_tool = tool_name


func set_selected_object(object_id: String) -> void:
	_selected_object_id = object_id


func set_armature_manager(mgr: SpatialArmatureManager) -> void:
	_armature_mgr = mgr


func set_transform_gizmo(gizmo: SpatialTransformGizmo) -> void:
	_gizmo = gizmo


func is_pose_scale_local() -> bool:
	return _last_pose_scale_local


func get_camera_world_transform() -> Transform3D:
	if camera != null:
		return camera.global_transform
	return global_transform


func align_to_camera_transform(target_world_xform: Transform3D) -> void:
	_exit_camera_view()
	_snapping = false
	var forward: Vector3 = (-target_world_xform.basis.z).normalized()
	_distance = clampf(_distance, 1.2, 8.0)
	_pivot = target_world_xform.origin + forward * _distance
	var offset: Vector3 = target_world_xform.origin - _pivot
	_yaw = atan2(offset.x, offset.z)
	_pitch = clampf(-asin(clampf(offset.y / maxf(offset.length(), 0.001), -0.99, 0.99)), -1.25, 1.25)
	_apply_orbit_transform()


func set_camera_view_active(active: bool) -> void:
	_in_camera_view = active


func _exit_camera_view() -> void:
	if _in_camera_view:
		_in_camera_view = false
		camera_view_exited.emit()


func snap_to_world_transform(target_world_xform: Transform3D) -> void:
	var forward: Vector3 = (-target_world_xform.basis.z).normalized()
	_snap_target_distance = 2.4
	_snap_target_pivot = target_world_xform.origin + forward * _snap_target_distance
	var offset: Vector3 = target_world_xform.origin - _snap_target_pivot
	_snap_target_yaw = atan2(offset.x, offset.z)
	_snap_target_pitch = clampf(-asin(clampf(offset.y / maxf(offset.length(), 0.001), -0.99, 0.99)), -1.48, 1.48)
	_snapping = true


func focus_aabb(aabb: AABB) -> void:
	_exit_camera_view()
	_snap_target_pivot = aabb.get_center()
	_snap_target_distance = clampf(aabb.size.length() * 1.6, 1.2, 18.0)
	_snap_target_yaw = _yaw
	_snap_target_pitch = _pitch
	_snapping = true


func get_presence_snapshot(world_root: Node3D) -> Dictionary:
	var inv_world: Transform3D = world_root.global_transform.affine_inverse()
	var cam_xform: Transform3D = inv_world * get_camera_world_transform()
	var cam_rot: Quaternion = cam_xform.basis.orthonormalized().get_rotation_quaternion()
	var vp_size: Vector2 = get_viewport().get_visible_rect().size
	var aspect: float = vp_size.x / maxf(vp_size.y, 1.0)
	var orig_l: Vector3 = inv_world * _last_ray_origin_world
	var cursor_l: Vector3 = inv_world * _last_cursor_world
	var interacting: bool = _gizmo_dragging or (not _modal_mode.is_empty()) or Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT)
	return {
		"cam_pos": cam_xform.origin,
		"cam_rot": cam_rot,
		"fov": camera.fov,
		"aspect": aspect,
		"cursor_pos": cursor_l,
		"ray_origin": orig_l,
		"ray_dir": (inv_world.basis * _last_ray_dir_world).normalized(),
		"cursor_active": _last_cursor_active,
		"primary_pointer": {
			"active": _last_cursor_active,
			"origin": [orig_l.x, orig_l.y, orig_l.z],
			"end_point": [cursor_l.x, cursor_l.y, cursor_l.z],
			"is_interacting": interacting and _last_cursor_active,
		},
		"secondary_pointer": {
			"active": false,
			"origin": [0.0, 0.0, 0.0],
			"end_point": [0.0, 0.0, 0.0],
			"is_interacting": false,
		},
	}


func _process(delta: float) -> void:
	if not _active:
		return

	if _snapping:
		var w: float = 1.0 - exp(-10.0 * delta)
		_pivot = _pivot.lerp(_snap_target_pivot, w)
		_distance = lerpf(_distance, _snap_target_distance, w)
		_yaw = lerp_angle(_yaw, _snap_target_yaw, w)
		_pitch = lerpf(_pitch, _snap_target_pitch, w)
		_apply_orbit_transform()
		if _pivot.distance_to(_snap_target_pivot) < 0.01 and absf(_distance - _snap_target_distance) < 0.02:
			_snapping = false

	if _rmb_flying and camera != null:
		var focus_owner: Control = get_viewport().gui_get_focus_owner()
		if not (focus_owner is LineEdit or focus_owner is TextEdit):
			var move_dir := Vector3.ZERO
			var fwd: Vector3 = -camera.global_transform.basis.z
			var right_v: Vector3 = camera.global_transform.basis.x
			if Input.is_key_pressed(KEY_W):
				move_dir += fwd
			if Input.is_key_pressed(KEY_S):
				move_dir -= fwd
			if Input.is_key_pressed(KEY_D):
				move_dir += right_v
			if Input.is_key_pressed(KEY_A):
				move_dir -= right_v
			if Input.is_key_pressed(KEY_E):
				move_dir += Vector3.UP
			if Input.is_key_pressed(KEY_Q):
				move_dir += Vector3.DOWN
			if move_dir.length_squared() > 1e-6:
				_snapping = false
				var speed: float = 3.2 * (2.2 if Input.is_key_pressed(KEY_SHIFT) else 1.0)
				_pivot += move_dir.normalized() * speed * delta
				_apply_orbit_transform()

	if _gizmo_dragging:
		_gizmo_drag_stream_accum += delta

	_update_hover_cursor()


func _input(event: InputEvent) -> void:
	if not _active:
		return
	if event is InputEventMouse:
		_last_mouse_pos = (event as InputEventMouse).position
		_has_mouse_pos = true
	if event is InputEventKey:
		var kev: InputEventKey = event
		var focus_owner: Control = get_viewport().gui_get_focus_owner()
		if focus_owner is LineEdit or focus_owner is TextEdit:
			return
		# Tab: Object <-> Edit Mode toggle; Ctrl+Tab: Mode Pie (Object / Edit / Sculpt / Pose / Draw); Shift+Tab: Snap Toggle!
		if kev.keycode == KEY_TAB and not kev.echo:
			if kev.ctrl_pressed:
				if kev.pressed:
					_open_context_pie("mode")
				else:
					_pie_menu.close_and_commit()
			elif kev.shift_pressed:
				if kev.pressed:
					quick_action_requested.emit("toggle_snap")
			elif kev.pressed:
				quick_action_requested.emit("toggle_edit_mode")
			get_viewport().set_input_as_handled()
		elif kev.keycode == KEY_Z and not kev.ctrl_pressed and not kev.alt_pressed and not kev.echo and _modal_mode.is_empty():
			if kev.pressed:
				_open_context_pie("shading")
			else:
				_pie_menu.close_and_commit()
			get_viewport().set_input_as_handled()


func _open_context_pie(kind: String) -> void:
	_pie_context = kind
	_pie_menu.center_label = kind.to_upper()
	var slices: Array[Dictionary] = MenuCatalog.get_desktop_pie_slices(kind)
	if not slices.is_empty():
		_pie_menu.slices = slices
	var pie_pos: Vector2 = _last_mouse_pos if _has_mouse_pos else get_viewport().get_mouse_position()
	_pie_menu.open_at(pie_pos)


func _unhandled_input(event: InputEvent) -> void:
	if not _active:
		return

	if event is InputEventKey:
		var kev: InputEventKey = event
		var focus_owner: Control = get_viewport().gui_get_focus_owner()
		if focus_owner is LineEdit or focus_owner is TextEdit:
			return

		if kev.pressed and not kev.echo:
			if _gizmo_dragging and kev.keycode == KEY_ESCAPE:
				_cancel_desktop_gizmo_drag(true)
				get_viewport().set_input_as_handled()
				return
			_handle_hotkey(kev)
			return

	if event is InputEventMouseMotion:
		var mev: InputEventMouseMotion = event
		if _pie_menu != null and _pie_menu.is_open:
			_pie_menu.update_mouse(mev.position)
			return

		if _gizmo_dragging:
			_update_desktop_gizmo_drag(mev.position)
			get_viewport().set_input_as_handled()
			return

		if not _modal_mode.is_empty():
			_update_modal_transform(mev.position)
			return

		if _orbiting or _rmb_flying:
			_snapping = false
			_yaw -= mev.relative.x * 0.0065
			_pitch = clampf(_pitch - mev.relative.y * 0.0065, -1.48, 1.48)
			_apply_orbit_transform()
			return

		if _panning:
			_snapping = false
			var pan_scale: float = _distance * 0.0014
			var right_v: Vector3 = camera.global_transform.basis.x
			var up_v: Vector3 = camera.global_transform.basis.y
			_pivot += (-right_v * mev.relative.x + up_v * mev.relative.y) * pan_scale
			_apply_orbit_transform()
			return

		if _lasso_dragging:
			if _lasso_points.is_empty() or _lasso_points[_lasso_points.size() - 1].distance_to(mev.position) >= 6.0:
				_lasso_points.append(mev.position)
			get_viewport().set_input_as_handled()
			return

	if event is InputEventMouseButton:
		var bev: InputEventMouseButton = event
		if _pie_menu != null and _pie_menu.is_open:
			if bev.pressed and bev.button_index == MOUSE_BUTTON_LEFT:
				_pie_menu.update_mouse(bev.position)
				_pie_menu.close_and_commit()
				get_viewport().set_input_as_handled()
			elif bev.pressed and bev.button_index == MOUSE_BUTTON_RIGHT:
				_pie_menu.cancel()
				get_viewport().set_input_as_handled()
			return

		if _gizmo_dragging:
			if not bev.pressed and bev.button_index == MOUSE_BUTTON_LEFT:
				_commit_desktop_gizmo_drag()
				get_viewport().set_input_as_handled()
			elif bev.pressed and bev.button_index == MOUSE_BUTTON_RIGHT:
				_cancel_desktop_gizmo_drag(true)
				get_viewport().set_input_as_handled()
			return

		# Confirm or cancel modal transform with LMB / RMB.
		if not _modal_mode.is_empty():
			if bev.pressed and bev.button_index == MOUSE_BUTTON_LEFT:
				_commit_modal_transform()
				get_viewport().set_input_as_handled()
			elif bev.pressed and bev.button_index == MOUSE_BUTTON_RIGHT:
				_cancel_modal_transform()
				get_viewport().set_input_as_handled()
			return

		# Blender navigation: MMB (or Alt+LMB) orbit, Shift+MMB pan, Wheel zoom.
		if bev.button_index == MOUSE_BUTTON_LEFT and (bev.ctrl_pressed or _lasso_mode) and not bev.alt_pressed:
			if bev.pressed:
				_lasso_dragging = true
				_lasso_action = "subtract" if (bev.ctrl_pressed and bev.shift_pressed) else ("add" if bev.shift_pressed else "replace")
				_lasso_points = PackedVector2Array([bev.position])
				get_viewport().set_input_as_handled()
				return
			elif _lasso_dragging:
				_commit_lasso_drag()
				get_viewport().set_input_as_handled()
				return

		if bev.button_index == MOUSE_BUTTON_MIDDLE or (bev.button_index == MOUSE_BUTTON_LEFT and bev.alt_pressed):
			if bev.pressed:
				_exit_camera_view()
				_panning = bev.shift_pressed
				_orbiting = not bev.shift_pressed
			else:
				_orbiting = false
				_panning = false
			return

		if bev.button_index == MOUSE_BUTTON_WHEEL_UP and bev.pressed:
			_exit_camera_view()
			_snapping = false
			_distance = clampf(_distance * 0.88, 0.35, 60.0)
			_apply_orbit_transform()
			return

		if bev.button_index == MOUSE_BUTTON_WHEEL_DOWN and bev.pressed:
			_exit_camera_view()
			_snapping = false
			_distance = clampf(_distance * 1.13, 0.35, 60.0)
			_apply_orbit_transform()
			return

		if bev.button_index == MOUSE_BUTTON_RIGHT and not bev.alt_pressed:
			if bev.pressed:
				_exit_camera_view()
				set_meta(&"_rmb_press_ms", Time.get_ticks_msec())
				set_meta(&"_rmb_press_pos", bev.position)
				_rmb_flying = true
			else:
				_rmb_flying = false
				var dt_ms: int = Time.get_ticks_msec() - int(get_meta(&"_rmb_press_ms", 0))
				var p0: Vector2 = get_meta(&"_rmb_press_pos", bev.position) as Vector2
				if dt_ms < 220 and bev.position.distance_to(p0) < 5.0:
					quick_action_requested.emit("open_context_menu")
			return

		if bev.button_index == MOUSE_BUTTON_LEFT and not bev.alt_pressed:
			var brush_active: bool = bool(get_meta(&"desktop_brush_mode_active", false))
			if brush_active and camera != null:
				var r_orig: Vector3 = camera.project_ray_origin(bev.position)
				var r_dir: Vector3 = camera.project_ray_normal(bev.position)
				set_meta(&"_desktop_brush_dragging", bev.pressed)
				desktop_brush_stroke_point.emit(r_orig, r_dir, "start" if bev.pressed else "end", bev.shift_pressed, bev.ctrl_pressed)
				get_viewport().set_input_as_handled()
				return
			if bev.pressed:
				if _try_begin_desktop_gizmo_drag(bev.position):
					get_viewport().set_input_as_handled()
					return
				_handle_viewport_click(bev.position, bev.shift_pressed)


# ---------------------------------------------------------------------------
# Hotkeys & Modal G / R / S Transform
# ---------------------------------------------------------------------------

func _handle_hotkey(kev: InputEventKey) -> void:
	# Undo / Redo / Save
	if kev.ctrl_pressed and kev.keycode == KEY_Z:
		quick_action_requested.emit("redo" if kev.shift_pressed else "undo")
		get_viewport().set_input_as_handled()
		return
	if kev.ctrl_pressed and kev.keycode == KEY_S:
		quick_action_requested.emit("save_blend")
		get_viewport().set_input_as_handled()
		return
	if kev.ctrl_pressed and kev.keycode == KEY_B:
		quick_action_requested.emit("bevel")
		get_viewport().set_input_as_handled()
		return
	if kev.ctrl_pressed and kev.keycode == KEY_R:
		quick_action_requested.emit("loop_cut")
		get_viewport().set_input_as_handled()
		return
	if kev.ctrl_pressed and kev.keycode == KEY_E:
		quick_action_requested.emit("uv_clear_seam" if kev.shift_pressed else "uv_mark_seam")
		get_viewport().set_input_as_handled()
		return
	if kev.ctrl_pressed and kev.keycode == KEY_U:
		quick_action_requested.emit("uv_smart_unwrap")
		get_viewport().set_input_as_handled()
		return
	if kev.ctrl_pressed and kev.keycode == KEY_J:
		quick_action_requested.emit("join_objects")
		get_viewport().set_input_as_handled()
		return
	if kev.ctrl_pressed and kev.keycode == KEY_A:
		quick_action_requested.emit("apply_transforms")
		get_viewport().set_input_as_handled()
		return
	if kev.ctrl_pressed and kev.keycode == KEY_P:
		var arm_m: String = _get_active_armature_mode()
		if arm_m == "EDIT":
			quick_action_requested.emit("parent_bone_edit")
		else:
			quick_action_requested.emit("bind_auto_weights")
		get_viewport().set_input_as_handled()
		return
	if kev.shift_pressed and kev.keycode == KEY_D:
		var in_sub: bool = _mesh_builder != null and _mesh_builder.get_selection_mode() != "object"
		quick_action_requested.emit("duplicate_elements" if in_sub else "duplicate")
		get_viewport().set_input_as_handled()
		return
	if kev.alt_pressed and kev.keycode == KEY_D:
		quick_action_requested.emit("linked_duplicate")
		get_viewport().set_input_as_handled()
		return
	if kev.shift_pressed and kev.keycode == KEY_A:
		if _pie_menu != null and _pie_menu.is_open and _pie_context == "add":
			_pie_menu.cancel()
		else:
			_open_context_pie("add")
		get_viewport().set_input_as_handled()
		return
	if kev.alt_pressed and kev.keycode == KEY_Z:
		quick_action_requested.emit("toggle_xray")
		get_viewport().set_input_as_handled()
		return
	if kev.alt_pressed and kev.keycode == KEY_A:
		quick_action_requested.emit("clear_selection")
		get_viewport().set_input_as_handled()
		return
	if kev.alt_pressed and kev.keycode == KEY_H:
		quick_action_requested.emit("unhide_all")
		get_viewport().set_input_as_handled()
		return

	# Modal cancel / confirm / axis & plane locks / numeric typing!
	if not _modal_mode.is_empty():
		var handled_num: bool = false
		if kev.keycode >= KEY_0 and kev.keycode <= KEY_9:
			_modal_numeric += str(kev.keycode - KEY_0)
			handled_num = true
		elif kev.keycode >= KEY_KP_0 and kev.keycode <= KEY_KP_9:
			_modal_numeric += str(kev.keycode - KEY_KP_0)
			handled_num = true
		elif kev.keycode == KEY_MINUS or kev.keycode == KEY_KP_SUBTRACT:
			_modal_numeric = _modal_numeric.substr(1) if _modal_numeric.begins_with("-") else ("-" + _modal_numeric)
			handled_num = true
		elif kev.keycode == KEY_PERIOD or kev.keycode == KEY_KP_PERIOD:
			if not ("." in _modal_numeric):
				_modal_numeric += "."
			handled_num = true
		elif kev.keycode == KEY_BACKSPACE and not _modal_numeric.is_empty():
			_modal_numeric = _modal_numeric.substr(0, _modal_numeric.length() - 1)
			handled_num = true

		if handled_num:
			_apply_modal_numeric_value()
			_emit_modal_hint()
			get_viewport().set_input_as_handled()
			return

		match kev.keycode:
			KEY_ESCAPE:
				_cancel_modal_transform()
			KEY_ENTER, KEY_KP_ENTER:
				_commit_modal_transform()
			KEY_X:
				var want_x: String = "yz" if kev.shift_pressed else "x"
				if _modal_axis == want_x and not _modal_axis_local:
					_modal_axis_local = true
				elif _modal_axis == want_x and _modal_axis_local:
					_modal_axis = ""
					_modal_axis_local = false
				else:
					_modal_axis = want_x
					_modal_axis_local = false
				_emit_modal_hint()
			KEY_Y:
				var want_y: String = "xz" if kev.shift_pressed else "y"
				if _modal_axis == want_y and not _modal_axis_local:
					_modal_axis_local = true
				elif _modal_axis == want_y and _modal_axis_local:
					_modal_axis = ""
					_modal_axis_local = false
				else:
					_modal_axis = want_y
					_modal_axis_local = false
				_emit_modal_hint()
			KEY_Z:
				var want_z: String = "xy" if kev.shift_pressed else "z"
				if _modal_axis == want_z and not _modal_axis_local:
					_modal_axis_local = true
				elif _modal_axis == want_z and _modal_axis_local:
					_modal_axis = ""
					_modal_axis_local = false
				else:
					_modal_axis = want_z
					_modal_axis_local = false
				_emit_modal_hint()
		get_viewport().set_input_as_handled()
		return

	if _rmb_flying and (kev.keycode in [KEY_W, KEY_A, KEY_S, KEY_D, KEY_E, KEY_Q]):
		get_viewport().set_input_as_handled()
		return

	if kev.ctrl_pressed or kev.alt_pressed:
		if kev.keycode == KEY_KP_DIVIDE:
			quick_action_requested.emit("toggle_scope")
		elif kev.alt_pressed and not kev.ctrl_pressed:
			match kev.keycode:
				KEY_G:
					quick_action_requested.emit("clear_location")
				KEY_R:
					quick_action_requested.emit("clear_rotation")
				KEY_S:
					quick_action_requested.emit("clear_scale")
				KEY_P:
					quick_action_requested.emit("unparent")
				KEY_B:
					quick_action_requested.emit("toggle_clipping_box")
				KEY_Q:
					quick_action_requested.emit("transfer_mode")
				KEY_I:
					quick_action_requested.emit("clear_keyframes" if kev.shift_pressed else "delete_keyframe")
			get_viewport().set_input_as_handled()
		elif kev.ctrl_pressed and kev.alt_pressed:
			match kev.keycode:
				KEY_Q:
					quick_action_requested.emit("toggle_quad_view")
				KEY_KP_0, KEY_0:
					quick_action_requested.emit("align_camera_to_view")
			get_viewport().set_input_as_handled()
		elif kev.ctrl_pressed and not kev.alt_pressed:
			match kev.keycode:
				KEY_M:
					quick_action_requested.emit("mirror_x")
				KEY_L:
					quick_action_requested.emit("link_data")
				KEY_I:
					quick_action_requested.emit("select_invert")
				KEY_1:
					quick_action_requested.emit("subsurf_level:1")
				KEY_2:
					quick_action_requested.emit("subsurf_level:2")
				KEY_3:
					quick_action_requested.emit("subsurf_level:3")
				KEY_4:
					quick_action_requested.emit("subsurf_level:4")
				KEY_5:
					quick_action_requested.emit("subsurf_level:5")
				KEY_LEFT:
					quick_action_requested.emit("jump_keyframe_prev")
				KEY_RIGHT:
					quick_action_requested.emit("jump_keyframe_next")
				KEY_SPACE:
					if kev.shift_pressed:
						quick_action_requested.emit("play_reverse")
			get_viewport().set_input_as_handled()
		return

	match kev.keycode:
		KEY_G:
			if kev.shift_pressed:
				quick_action_requested.emit("select_grouped")
				get_viewport().set_input_as_handled()
			else:
				_begin_modal_transform("grab")
		KEY_R:
			if kev.shift_pressed:
				quick_action_requested.emit("repeat_last")
				get_viewport().set_input_as_handled()
			else:
				_begin_modal_transform("rotate")
		KEY_S:
			if kev.shift_pressed:
				_open_context_pie("snap")
				get_viewport().set_input_as_handled()
			else:
				_begin_modal_transform("scale")
		KEY_COMMA:
			_open_context_pie("orientation")
			get_viewport().set_input_as_handled()
		KEY_PERIOD:
			_open_context_pie("pivot")
			get_viewport().set_input_as_handled()
		KEY_QUOTELEFT:
			_open_context_pie("view")
			get_viewport().set_input_as_handled()
		KEY_W:
			if not _rmb_flying:
				quick_action_requested.emit("cycle_select_tool")
				get_viewport().set_input_as_handled()
		KEY_D:
			if not _rmb_flying and not kev.shift_pressed:
				quick_action_requested.emit("toggle_annotations")
				get_viewport().set_input_as_handled()
		KEY_F1:
			quick_action_requested.emit("open_context_help")
			get_viewport().set_input_as_handled()
		KEY_HOME:
			focus_aabb(AABB(Vector3(-2.0, -0.5, -2.0), Vector3(4.0, 3.0, 4.0)))
			get_viewport().set_input_as_handled()
		KEY_KP_5:
			if camera != null:
				if camera.projection == Camera3D.PROJECTION_PERSPECTIVE:
					camera.projection = Camera3D.PROJECTION_ORTHOGONAL
					camera.size = maxf(1.5, _distance * 0.85)
				else:
					camera.projection = Camera3D.PROJECTION_PERSPECTIVE
			get_viewport().set_input_as_handled()
		KEY_1:
			quick_action_requested.emit("sel_vert")
			get_viewport().set_input_as_handled()
		KEY_2:
			quick_action_requested.emit("sel_edge")
			get_viewport().set_input_as_handled()
		KEY_3:
			quick_action_requested.emit("sel_face")
			get_viewport().set_input_as_handled()
		KEY_A:
			quick_action_requested.emit("select_all")
			get_viewport().set_input_as_handled()
		KEY_H:
			quick_action_requested.emit("hide_selected")
			get_viewport().set_input_as_handled()
		KEY_L:
			quick_action_requested.emit("select_linked_objects" if kev.shift_pressed else "select_linked")
			get_viewport().set_input_as_handled()
		KEY_E:
			quick_action_requested.emit("extrude")
			get_viewport().set_input_as_handled()
		KEY_I:
			var in_mesh_edit: bool = (_mesh_builder != null and _mesh_builder.get_selection_mode() != "object")
			quick_action_requested.emit("inset" if in_mesh_edit else "insert_keyframe")
			get_viewport().set_input_as_handled()
		KEY_K:
			var in_mesh_edit_k: bool = (_mesh_builder != null and _mesh_builder.get_selection_mode() != "object")
			if in_mesh_edit_k:
				quick_action_requested.emit("knife_bisect")
			elif kev.shift_pressed:
				quick_action_requested.emit("open_keying_set_picker")
			else:
				quick_action_requested.emit("insert_keyframe_keyingset")
			get_viewport().set_input_as_handled()
		KEY_LEFT:
			if kev.shift_pressed:
				quick_action_requested.emit("jump_frame_start")
				get_viewport().set_input_as_handled()
		KEY_RIGHT:
			if kev.shift_pressed:
				quick_action_requested.emit("jump_frame_end")
				get_viewport().set_input_as_handled()
		KEY_M:
			quick_action_requested.emit("merge_verts")
			get_viewport().set_input_as_handled()
		KEY_F:
			if kev.shift_pressed or _selected_object_id.is_empty():
				focus_aabb(AABB(Vector3(-0.8, 0.2, -0.8), Vector3(1.6, 1.6, 1.6)))
			elif _mesh_builder != null and _mesh_builder.get_selection_mode() != "object":
				quick_action_requested.emit("fill_face")
			else:
				focus_aabb(_mesh_builder.get_object_aabb_world(_selected_object_id))
		KEY_O:
			if kev.shift_pressed:
				_open_context_pie("proportional")
			else:
				quick_action_requested.emit("toggle_proportional")
			get_viewport().set_input_as_handled()
		KEY_P:
			quick_action_requested.emit("separate_selection")
		KEY_KP_DIVIDE:
			quick_action_requested.emit("toggle_scope")
		KEY_X, KEY_DELETE, KEY_BACKSPACE:
			quick_action_requested.emit("delete_global" if (kev.keycode == KEY_X and kev.shift_pressed) else "delete")
		KEY_T:
			quick_action_requested.emit("toggle_toolbar")
		KEY_N:
			quick_action_requested.emit("toggle_properties")
		KEY_F3:
			quick_action_requested.emit("open_search")
		KEY_F4:
			quick_action_requested.emit("open_file_menu")
			get_viewport().set_input_as_handled()
		KEY_F9:
			quick_action_requested.emit("open_f9")
			get_viewport().set_input_as_handled()
		KEY_Q:
			if not _rmb_flying:
				quick_action_requested.emit("open_quick_favorites")
				get_viewport().set_input_as_handled()
		KEY_SPACE:
			if kev.shift_pressed:
				_open_context_pie("popup_toolbar")
				get_viewport().set_input_as_handled()
			else:
				quick_action_requested.emit("play_pause")
		KEY_KP_PERIOD:
			if not _selected_object_id.is_empty():
				focus_aabb(_mesh_builder.get_object_aabb_world(_selected_object_id))
			else:
				focus_aabb(AABB(Vector3(-0.8, 0.2, -0.8), Vector3(1.6, 1.6, 1.6)))
		KEY_KP_1:
			_exit_camera_view()
			_yaw = 0.0
			_pitch = 0.0
			_apply_orbit_transform()
		KEY_KP_3:
			_exit_camera_view()
			_yaw = PI * 0.5
			_pitch = 0.0
			_apply_orbit_transform()
		KEY_KP_7:
			_exit_camera_view()
			_yaw = 0.0
			_pitch = -1.46
			_apply_orbit_transform()
		KEY_KP_0:
			quick_action_requested.emit("snap_to_camera")


func _apply_modal_numeric_value() -> void:
	if _modal_node == null:
		return
	var cleared_num: bool = _modal_numeric.is_empty() or _modal_numeric == "-"
	if (not cleared_num) and not _modal_numeric.is_valid_float():
		return
	var v: float = (1.0 if _modal_mode == "scale" else 0.0) if cleared_num else _modal_numeric.to_float()
	match _modal_mode:
		"grab":
			var constraint_basis: Basis = Basis(_modal_start_rot) if _modal_axis_local else Basis.IDENTITY
			if _modal_axis_local and _modal_armature_mode == "POSE" and _armature_mgr != null:
				constraint_basis = _armature_mgr.get_active_bone_local_basis_wr(_selected_object_id, constraint_basis)
			var vec := constraint_basis * Vector3(v, 0.0, 0.0)
			if _modal_axis == "y":
				vec = constraint_basis * Vector3(0.0, v, 0.0)
			elif _modal_axis == "z":
				vec = constraint_basis * Vector3(0.0, 0.0, v)
			elif _modal_axis == "xy":
				vec = constraint_basis * Vector3(v, v, 0.0)
			elif _modal_axis == "xz":
				vec = constraint_basis * Vector3(v, 0.0, v)
			elif _modal_axis == "yz":
				vec = constraint_basis * Vector3(0.0, v, v)
			if _modal_is_subobject:
				_modal_sub_delta = vec
			elif _modal_multi_start.size() > 1:
				for mid in _modal_multi_start.keys():
					var mrec: Dictionary = _modal_multi_start[mid]
					var mn: Node3D = mrec["node"] as Node3D
					if mn != null and is_instance_valid(mn):
						mn.position = (mrec["pos"] as Vector3) + vec
			else:
				_modal_node.position = _modal_start_pos + vec
		"rotate":
			var rot_basis: Basis = Basis(_modal_start_rot) if _modal_axis_local else Basis.IDENTITY
			if _modal_axis_local and _modal_armature_mode == "POSE" and _armature_mgr != null:
				rot_basis = _armature_mgr.get_active_bone_local_basis_wr(_selected_object_id, rot_basis)
			var axis := rot_basis.y
			if _modal_axis == "x":
				axis = rot_basis.x
			elif _modal_axis == "z":
				axis = rot_basis.z
			var dq := Quaternion(axis.normalized(), deg_to_rad(v)).normalized()
			if _modal_is_subobject:
				_modal_sub_rot = dq
			elif _modal_multi_start.size() > 1:
				for rid in _modal_multi_start.keys():
					var rrec: Dictionary = _modal_multi_start[rid]
					var rn: Node3D = rrec["node"] as Node3D
					if rn != null and is_instance_valid(rn):
						rn.position = _modal_start_pivot_wr + (dq * ((rrec["pos"] as Vector3) - _modal_start_pivot_wr))
						rn.quaternion = (dq * (rrec["rot"] as Quaternion)).normalized()
			else:
				_modal_node.quaternion = (dq * _modal_start_rot).normalized()
		"scale":
			var sf: float = clampf(v, 0.05, 20.0)
			var svec := Vector3(sf, sf, sf)
			if _modal_axis == "x":
				svec = Vector3(sf, 1.0, 1.0)
			elif _modal_axis == "y":
				svec = Vector3(1.0, sf, 1.0)
			elif _modal_axis == "z":
				svec = Vector3(1.0, 1.0, sf)
			if _modal_is_subobject:
				_modal_sub_scale_vec = svec
			elif _modal_multi_start.size() > 1:
				for sid in _modal_multi_start.keys():
					var srec: Dictionary = _modal_multi_start[sid]
					var sn: Node3D = srec["node"] as Node3D
					if sn != null and is_instance_valid(sn):
						var s_rot: Quaternion = srec["rot"] as Quaternion
						var loc_sv: Vector3 = svec
						if _modal_axis in ["x", "y", "z"]:
							var ax_b: Vector3 = Vector3.RIGHT if _modal_axis == "x" else (Vector3.UP if _modal_axis == "y" else Vector3.BACK)
							var ax_m: Vector3 = (Basis(s_rot) * ax_b).normalized() if _modal_axis_local else ax_b
							loc_sv = SpatialTransformGizmo.project_axis_scale_to_local(s_rot, ax_m, sf)
						sn.scale = (srec["scale"] as Vector3) * loc_sv
						var loc_b_n: Basis = Basis(_modal_start_rot) if _modal_axis_local else Basis.IDENTITY
						var rel_loc_n: Vector3 = loc_b_n.inverse() * ((srec["pos"] as Vector3) - _modal_start_pivot_wr)
						sn.position = _modal_start_pivot_wr + loc_b_n * Vector3(rel_loc_n.x * svec.x, rel_loc_n.y * svec.y, rel_loc_n.z * svec.z)
			else:
				var loc_sv_1: Vector3 = svec
				if _modal_axis in ["x", "y", "z"]:
					var ax_b1: Vector3 = Vector3.RIGHT if _modal_axis == "x" else (Vector3.UP if _modal_axis == "y" else Vector3.BACK)
					var ax_w1: Vector3 = (Basis(_modal_start_rot) * ax_b1).normalized() if _modal_axis_local else ax_b1
					loc_sv_1 = SpatialTransformGizmo.project_axis_scale_to_local(_modal_start_rot, ax_w1, sf)
				_modal_node.scale = _modal_start_scale * loc_sv_1
				_keep_modal_scale_centered_on_pivot()


func _keep_modal_scale_centered_on_pivot() -> void:
	if _modal_node == null or _mesh_builder == null or _world_root == null or _selected_object_id.is_empty():
		return
	var new_ctr_w: Vector3 = _mesh_builder.get_object_aabb_world(_selected_object_id).get_center()
	var drift_w: Vector3 = _modal_start_pivot_world - new_ctr_w
	if drift_w.length_squared() > 1e-8:
		_modal_node.position += _world_root.global_transform.basis.inverse() * drift_w


func _get_active_armature_mode() -> String:
	if _mesh_builder == null or _selected_object_id.is_empty():
		return ""
	if _mesh_builder.get_selected_object_ids().size() > 1:
		return ""
	var meta: Dictionary = _mesh_builder.get_object_meta(_selected_object_id)
	if str(meta.get("obj_type", "")).to_upper() != "ARMATURE":
		return ""
	if _armature_mgr != null:
		var st: Dictionary = _armature_mgr.get_armature_state(_selected_object_id)
		var m: String = str(st.get("mode", "")).to_upper()
		if m in ["EDIT", "POSE"]:
			return m
	var mm: String = str(meta.get("mode", "")).to_upper()
	return mm if mm in ["EDIT", "POSE"] else ""


func _begin_modal_transform(mode: String) -> void:
	if _selected_object_id.is_empty() or _mesh_builder == null:
		return
	var node: Node3D = _mesh_builder.get_object_node(_selected_object_id)
	if node == null:
		return

	var sel_mode: String = _mesh_builder.get_selection_mode()
	_modal_armature_mode = _get_active_armature_mode()
	_modal_is_subobject = (sel_mode != "object") or (not _modal_armature_mode.is_empty())
	_modal_sub_delta = Vector3.ZERO
	_modal_sub_rot = Quaternion.IDENTITY
	_modal_sub_scale_vec = Vector3.ONE
	_modal_mode = mode
	_modal_axis = ""
	_modal_axis_local = false
	_modal_numeric = ""
	_modal_node = node
	_modal_start_mouse = get_viewport().get_mouse_position()
	_modal_start_pos = node.position
	_modal_start_pivot_world = _mesh_builder.get_object_aabb_world(_selected_object_id).get_center()
	_modal_start_rot = node.quaternion
	_modal_start_scale = node.scale
	_modal_multi_start.clear()
	if not _modal_is_subobject:
		var sel_ids: Array[String] = _mesh_builder.get_selected_object_ids()
		if sel_ids.is_empty():
			sel_ids = [_selected_object_id]
		var piv_acc := Vector3.ZERO
		var piv_cnt: int = 0
		for sid in sel_ids:
			var sn: Node3D = _mesh_builder.get_object_node(sid)
			if sn != null:
				_modal_multi_start[sid] = {"node": sn, "pos": sn.position, "rot": sn.quaternion.normalized(), "scale": sn.scale}
				piv_acc += sn.position
				piv_cnt += 1
				object_lease_requested.emit(sid)
		_modal_start_pivot_wr = (piv_acc / float(piv_cnt)) if piv_cnt > 0 else node.position
		_mesh_builder.set_active_grab_ids(sel_ids)
	else:
		object_lease_requested.emit(_selected_object_id)
	_emit_modal_hint()


func _update_modal_transform(mouse_pos: Vector2) -> void:
	if not is_instance_valid(_modal_node):
		_cancel_modal_transform()
		return

	var delta_px: Vector2 = mouse_pos - _modal_start_mouse
	var cam_basis: Basis = camera.global_transform.basis

	match _modal_mode:
		"grab":
			var world_delta: Vector3 = (
				cam_basis.x * delta_px.x - cam_basis.y * delta_px.y
			) * (_distance * 0.0022)
			var local_delta: Vector3 = _world_root.global_transform.basis.inverse() * world_delta
			var snap_ax_wr := Vector3.ZERO
			if not _modal_axis.is_empty():
				var cb: Basis = Basis(_modal_start_rot) if _modal_axis_local else Basis.IDENTITY
				if _modal_axis_local and _modal_armature_mode == "POSE" and _armature_mgr != null:
					cb = _armature_mgr.get_active_bone_local_basis_wr(_selected_object_id, cb)
				var c_delta: Vector3 = cb.inverse() * local_delta
				if _modal_axis == "x":
					c_delta = Vector3(c_delta.x, 0.0, 0.0)
					snap_ax_wr = cb.x
				elif _modal_axis == "y":
					c_delta = Vector3(0.0, c_delta.y, 0.0)
					snap_ax_wr = cb.y
				elif _modal_axis == "z":
					c_delta = Vector3(0.0, 0.0, c_delta.z)
					snap_ax_wr = cb.z
				elif _modal_axis == "yz":
					c_delta = Vector3(0.0, c_delta.y, c_delta.z)
				elif _modal_axis == "xz":
					c_delta = Vector3(c_delta.x, 0.0, c_delta.z)
				elif _modal_axis == "xy":
					c_delta = Vector3(c_delta.x, c_delta.y, 0.0)
				local_delta = cb * c_delta
			if _gizmo != null and _gizmo.snap_enabled:
				local_delta = _gizmo.snap_move_delta(local_delta, snap_ax_wr, _modal_axis.is_empty() or _modal_axis.length() > 1)
			if _modal_is_subobject:
				_modal_sub_delta = local_delta
			elif _modal_multi_start.size() > 1:
				for mid in _modal_multi_start.keys():
					var mrec: Dictionary = _modal_multi_start[mid]
					var mn: Node3D = mrec["node"] as Node3D
					if mn != null and is_instance_valid(mn):
						mn.position = (mrec["pos"] as Vector3) + local_delta
			else:
				_modal_node.position = _modal_start_pos + local_delta

		"rotate":
			var raw_angle: float = (delta_px.x - delta_px.y) * 0.012
			var angle: float = _gizmo.evaluate_total_angle_snap(raw_angle, Input.is_key_pressed(KEY_SHIFT)) if _gizmo != null else raw_angle
			var rb: Basis = Basis(_modal_start_rot) if _modal_axis_local else Basis.IDENTITY
			if _modal_axis_local and _modal_armature_mode == "POSE" and _armature_mgr != null:
				rb = _armature_mgr.get_active_bone_local_basis_wr(_selected_object_id, rb)
			var axis: Vector3 = Vector3.UP
			if _modal_axis == "x":
				axis = rb.x
			elif _modal_axis == "y":
				axis = rb.y
			elif _modal_axis == "z":
				axis = rb.z
			else:
				axis = (_world_root.global_transform.basis.inverse() * (-cam_basis.z)).normalized()
			var dq := Quaternion(axis.normalized(), angle).normalized()
			if _modal_is_subobject:
				_modal_sub_rot = dq
			elif _modal_multi_start.size() > 1:
				for rid in _modal_multi_start.keys():
					var rrec: Dictionary = _modal_multi_start[rid]
					var rn: Node3D = rrec["node"] as Node3D
					if rn != null and is_instance_valid(rn):
						rn.position = _modal_start_pivot_wr + (dq * ((rrec["pos"] as Vector3) - _modal_start_pivot_wr))
						rn.quaternion = (dq * (rrec["rot"] as Quaternion)).normalized()
			else:
				_modal_node.quaternion = (dq * _modal_start_rot).normalized()

		"scale":
			var factor: float = clampf(1.0 + (delta_px.x - delta_px.y) * 0.005, 0.08, 8.0)
			var svec := Vector3(factor, factor, factor)
			if _modal_axis == "x":
				svec = Vector3(factor, 1.0, 1.0)
			elif _modal_axis == "y":
				svec = Vector3(1.0, factor, 1.0)
			elif _modal_axis == "z":
				svec = Vector3(1.0, 1.0, factor)
			if _modal_is_subobject:
				_modal_sub_scale_vec = svec
			elif _modal_multi_start.size() > 1:
				for sid in _modal_multi_start.keys():
					var srec: Dictionary = _modal_multi_start[sid]
					var sn: Node3D = srec["node"] as Node3D
					if sn != null and is_instance_valid(sn):
						var s_rot2: Quaternion = srec["rot"] as Quaternion
						var loc_sv2: Vector3 = svec
						if _modal_axis in ["x", "y", "z"]:
							var ax_b2: Vector3 = Vector3.RIGHT if _modal_axis == "x" else (Vector3.UP if _modal_axis == "y" else Vector3.BACK)
							var ax_m2: Vector3 = (Basis(s_rot2) * ax_b2).normalized() if _modal_axis_local else ax_b2
							loc_sv2 = SpatialTransformGizmo.project_axis_scale_to_local(s_rot2, ax_m2, factor)
						sn.scale = (srec["scale"] as Vector3) * loc_sv2
						var loc_b_m: Basis = Basis(_modal_start_rot) if _modal_axis_local else Basis.IDENTITY
						var rel_loc_m: Vector3 = loc_b_m.inverse() * ((srec["pos"] as Vector3) - _modal_start_pivot_wr)
						sn.position = _modal_start_pivot_wr + loc_b_m * Vector3(rel_loc_m.x * svec.x, rel_loc_m.y * svec.y, rel_loc_m.z * svec.z)
			else:
				var loc_sv3: Vector3 = svec
				if _modal_axis in ["x", "y", "z"]:
					var ax_b3: Vector3 = Vector3.RIGHT if _modal_axis == "x" else (Vector3.UP if _modal_axis == "y" else Vector3.BACK)
					var ax_w3: Vector3 = (Basis(_modal_start_rot) * ax_b3).normalized() if _modal_axis_local else ax_b3
					loc_sv3 = SpatialTransformGizmo.project_axis_scale_to_local(_modal_start_rot, ax_w3, factor)
				_modal_node.scale = _modal_start_scale * loc_sv3
				_keep_modal_scale_centered_on_pivot()


func _commit_modal_transform() -> void:
	if is_instance_valid(_modal_node) and not _selected_object_id.is_empty():
		if not _modal_armature_mode.is_empty():
			var bname: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
			var bpart: String = _armature_mgr.active_bone_part if _armature_mgr != null else "body"
			if _modal_armature_mode == "EDIT" and _modal_mode == "grab" and _modal_sub_delta.length_squared() > 1e-8:
				bone_joint_moved.emit(_selected_object_id, bname, bpart, _modal_sub_delta, true)
			elif _modal_armature_mode == "POSE" and not bname.is_empty():
				_last_pose_scale_local = _modal_axis_local
				bone_pose_transform_requested.emit(
					_selected_object_id,
					bname,
					_modal_sub_delta if _modal_mode == "grab" else Vector3.ZERO,
					_modal_sub_rot if _modal_mode == "rotate" else Quaternion.IDENTITY,
					_modal_sub_scale_vec if _modal_mode == "scale" else Vector3.ONE,
					false,
					true
				)
		elif _modal_is_subobject:
			match _modal_mode:
				"grab":
					if _modal_sub_delta.length_squared() > 1e-8:
						subobject_move_requested.emit(_selected_object_id, _modal_sub_delta, true)
				"rotate":
					if absf(_modal_sub_rot.get_angle()) > 1e-4:
						var rot_emit: Quaternion = _modal_sub_rot.normalized()
						if _modal_axis_local and _modal_axis in ["x", "y", "z"]:
							_last_subobj_transform_meta = {"space": "local"}
							var inv_mr: Quaternion = _modal_start_rot.normalized().inverse()
							rot_emit = (inv_mr * rot_emit * _modal_start_rot.normalized()).normalized()
						else:
							_last_subobj_transform_meta = {"space": "world"}
						subobject_rotate_requested.emit(_selected_object_id, rot_emit, true)
				"scale":
					if _modal_sub_scale_vec.distance_to(Vector3.ONE) > 1e-4:
						_last_subobj_transform_meta = {"space": "local" if _modal_axis_local else "world"}
						subobject_scale_vec_requested.emit(_selected_object_id, _modal_sub_scale_vec, true)
		elif _modal_multi_start.size() > 1:
			var batch: Array = []
			for oid in _modal_multi_start.keys():
				var n: Node3D = (_modal_multi_start[oid] as Dictionary)["node"] as Node3D
				if n != null and is_instance_valid(n):
					batch.append({"object_id": str(oid), "pos": n.position, "rot": n.quaternion, "scale": n.scale})
			if not batch.is_empty():
				objects_transform_committed.emit(batch, true)
		else:
			object_transform_committed.emit(
				_selected_object_id,
				_modal_node.position,
				_modal_node.quaternion,
				_modal_node.scale,
				true
			)
		for rel_id in _modal_multi_start.keys():
			object_lease_released.emit(str(rel_id))
		if not _modal_multi_start.has(_selected_object_id):
			object_lease_released.emit(_selected_object_id)
	if _mesh_builder != null:
		_mesh_builder.set_active_grab_id("")
	_modal_multi_start.clear()
	_modal_mode = ""
	_modal_axis = ""
	_modal_axis_local = false
	_modal_is_subobject = false
	_modal_armature_mode = ""
	_modal_sub_delta = Vector3.ZERO
	_modal_sub_rot = Quaternion.IDENTITY
	_modal_sub_scale_vec = Vector3.ONE
	_modal_node = null
	modal_hint_changed.emit("")


func _cancel_modal_transform() -> void:
	if not _modal_is_subobject:
		if _modal_multi_start.size() > 1:
			for oid in _modal_multi_start.keys():
				var rec: Dictionary = _modal_multi_start[oid]
				var n: Node3D = rec["node"] as Node3D
				if n != null and is_instance_valid(n):
					n.position = rec["pos"] as Vector3
					n.quaternion = rec["rot"] as Quaternion
					n.scale = rec["scale"] as Vector3
		elif is_instance_valid(_modal_node):
			_modal_node.position = _modal_start_pos
			_modal_node.quaternion = _modal_start_rot
			_modal_node.scale = _modal_start_scale
	if not _modal_mode.is_empty():
		for rel_id in _modal_multi_start.keys():
			object_lease_released.emit(str(rel_id))
		if not _selected_object_id.is_empty() and not _modal_multi_start.has(_selected_object_id):
			object_lease_released.emit(_selected_object_id)
	if _mesh_builder != null:
		_mesh_builder.set_active_grab_id("")
	_modal_multi_start.clear()
	_modal_mode = ""
	_modal_axis = ""
	_modal_axis_local = false
	_modal_is_subobject = false
	_modal_armature_mode = ""
	_modal_sub_delta = Vector3.ZERO
	_modal_sub_rot = Quaternion.IDENTITY
	_modal_sub_scale_vec = Vector3.ONE
	_modal_node = null
	modal_hint_changed.emit("")


func _emit_modal_hint() -> void:
	var scope_tag: String = "EDIT %s " % _mesh_builder.get_selection_mode().to_upper() if (_modal_is_subobject and _mesh_builder != null) else ""
	var space_tag: String = " Local" if _modal_axis_local else ""
	var axis_txt: String = " [Axis: %s%s]" % [_modal_axis.to_upper(), space_tag] if not _modal_axis.is_empty() else " [X/Y/Z or XX/YY/ZZ Local]"
	var num_txt: String = " [Val: %s]" % _modal_numeric if not _modal_numeric.is_empty() else ""
	modal_hint_changed.emit("%s%s MODE%s%s — Type # or Drag • LMB/Enter Confirm • RMB/Esc Cancel" % [scope_tag, _modal_mode.to_upper(), axis_txt, num_txt])


# ---------------------------------------------------------------------------
# Raycasting & Pie Menu Callbacks
# ---------------------------------------------------------------------------

func _handle_viewport_click(screen_pos: Vector2, shift_event: bool = false) -> void:
	var shift_held: bool = shift_event or Input.is_key_pressed(KEY_SHIFT)
	var sel_mode: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
	# In Armature Edit / Pose Mode, check analytical ray-to-bone joint picker FIRST so Head/Tail spheres never miss!
	if not _selected_object_id.is_empty() and _mesh_builder != null and camera != null:
		var ometa: Dictionary = _mesh_builder.get_object_meta(_selected_object_id)
		var arm_m: String = str(ometa.get("mode", "OBJECT")).to_upper()
		if str(ometa.get("obj_type", "")).to_upper() == "ARMATURE" and (arm_m == "EDIT" or arm_m == "POSE"):
			var r_oa: Vector3 = camera.project_ray_origin(screen_pos)
			var r_da: Vector3 = camera.project_ray_normal(screen_pos)
			var bpick: Dictionary = _mesh_builder.pick_armature_bone_by_ray(_selected_object_id, r_oa, r_da)
			if bool(bpick.get("hit", false)):
				bone_selected.emit(_selected_object_id, str(bpick.get("bone_name", "")), str(bpick.get("part", "body")), shift_held)
				return
	# In Edit Mode Vertex/Edge select, check direct world-space ray-to-vertex/edge hit FIRST so corner vertices never miss!
	if sel_mode in ["vertex", "edge"] and not _selected_object_id.is_empty() and _mesh_builder != null and camera != null:
		var r_o: Vector3 = camera.project_ray_origin(screen_pos)
		var r_d: Vector3 = camera.project_ray_normal(screen_pos)
		var rpick: Dictionary = _mesh_builder.pick_subobject_by_ray(_selected_object_id, r_o, r_d, shift_held, 0.052)
		if bool(rpick.get("hit", false)):
			subobject_picked.emit(_selected_object_id, sel_mode, _mesh_builder.get_subobject_selection_count())
			return

	# Object Mode: use piercing raycast + analytical armature check so enclosed armatures & nested shapes can always be clicked or Shift-selected!
	if sel_mode == "object" and _mesh_builder != null and camera != null and _get_active_armature_mode().is_empty():
		var r_obj_o: Vector3 = camera.project_ray_origin(screen_pos)
		var r_obj_d: Vector3 = camera.project_ray_normal(screen_pos)
		var picked: Dictionary = _mesh_builder.pick_object_by_piercing_ray(
			r_obj_o,
			r_obj_d,
			120.0,
			get_world_3d().direct_space_state,
			_selected_object_id,
			_mesh_builder.get_selected_object_ids(),
			shift_held,
			1 | 2
		)
		if picked.is_empty():
			if not shift_held:
				quick_action_requested.emit("clear_selection")
			return
		if bool(picked.get("is_peer_frustum", false)):
			peer_frustum_clicked.emit(str(picked.get("peer_frustum_id", "")))
			return
		var oid_p: String = str(picked.get("oid", ""))
		if oid_p.is_empty():
			return
		if shift_held:
			_selected_object_id = oid_p
			object_multi_selected.emit(oid_p, true)
		elif oid_p != _selected_object_id:
			_selected_object_id = oid_p
			object_selected.emit(oid_p)
		if _active_tool == "move":
			_begin_modal_transform("grab")
		return

	var hit: Dictionary = _raycast_screen(screen_pos)
	if hit.is_empty():
		quick_action_requested.emit("clear_selection")
		return

	var collider: Object = hit.get("collider", null)
	if collider == null:
		return

	if collider.has_meta(&"sb_peer_frustum_id"):
		var target_peer: String = str(collider.get_meta(&"sb_peer_frustum_id"))
		peer_frustum_clicked.emit(target_peer)
		return

	if collider.has_meta(&"sb_object_id"):
		var oid: String = str(collider.get_meta(&"sb_object_id"))
		var arm_mode_click: String = _get_active_armature_mode()
		var is_bone_click: bool = collider.has_meta(&"sb_bone_name")
		# In Armature Pose/Edit Bones mode, never let a stray click on a skinned child mesh drop out of Pose/Edit!
		if not arm_mode_click.is_empty() and not is_bone_click and oid != _selected_object_id:
			if _mesh_builder != null and _mesh_builder.get_bound_armature_id(oid) == _selected_object_id:
				return
		if sel_mode == "object" and shift_held and arm_mode_click.is_empty():
			_selected_object_id = oid
			object_multi_selected.emit(oid, true)
		elif oid != _selected_object_id and arm_mode_click.is_empty():
			_selected_object_id = oid
			object_selected.emit(oid)

		if is_bone_click:
			bone_selected.emit(oid, str(collider.get_meta(&"sb_bone_name")), str(collider.get_meta(&"sb_bone_part", "body")), shift_held)

		var hit_w: Vector3 = hit.get("position", Vector3.ZERO) as Vector3
		var norm_w: Vector3 = hit.get("normal", Vector3.UP) as Vector3
		if sel_mode != "object":
			if _mesh_builder.pick_subobject_at_world_point(oid, hit_w, norm_w, shift_held):
				subobject_picked.emit(oid, sel_mode, _mesh_builder.get_subobject_selection_count())

		if _active_tool == "move" and sel_mode == "object":
			_begin_modal_transform("grab")


func _ray_param_on_axis(ray_o: Vector3, ray_d: Vector3, pivot: Vector3, axis_w: Vector3) -> Dictionary:
	var u: Vector3 = axis_w.normalized()
	var v: Vector3 = ray_d.normalized()
	var b: float = u.dot(v)
	var denom: float = 1.0 - b * b
	if denom < 0.03:
		return {"valid": false, "t": 0.0}
	var w: Vector3 = pivot - ray_o
	var d: float = u.dot(w)
	var e: float = v.dot(w)
	var t: float = (b * e - d) / denom
	var s: float = b * t + e
	if s < 0.05:
		return {"valid": false, "t": 0.0}
	return {"valid": true, "t": t}


static func _axis_scale_vec_for_id(axis_id: String, sf: float) -> Vector3:
	match axis_id:
		"x":
			return Vector3(sf, 1.0, 1.0)
		"y":
			return Vector3(1.0, sf, 1.0)
		"z":
			return Vector3(1.0, 1.0, sf)
		_:
			return Vector3(sf, sf, sf)


func _try_begin_desktop_gizmo_drag(screen_pos: Vector2) -> bool:
	if _gizmo == null or not _gizmo.visible or _mesh_builder == null or camera == null:
		return false
	if not (_active_tool in ["move", "rotate", "scale"]) or _selected_object_id.is_empty():
		return false
	var target_node: Node3D = _mesh_builder.get_object_node(_selected_object_id)
	if target_node == null or not is_instance_valid(target_node):
		return false
	_gizmo.update_transform()
	var ray_o: Vector3 = camera.project_ray_origin(screen_pos)
	var ray_d: Vector3 = camera.project_ray_normal(screen_pos)
	var ghit: Dictionary = _gizmo.pick_handle_by_ray(ray_o, ray_d)
	if ghit.is_empty():
		return false

	var aid: String = str(ghit.get("axis_id", ""))
	var gmode: String = str(ghit.get("mode", _active_tool))
	var local_ax: Vector3 = ghit.get("axis_local", Vector3.ZERO) as Vector3
	if gmode == "extrude_pull":
		return false

	var sel_mode: String = _mesh_builder.get_selection_mode()
	_gizmo_drag_armature_mode = _get_active_armature_mode()
	_gizmo_drag_is_subobject = (sel_mode != "object") or (not _gizmo_drag_armature_mode.is_empty())
	_gizmo_dragging = true
	_gizmo_drag_mode = gmode
	_gizmo_drag_axis_id = aid
	_gizmo_hovered_axis_id = aid
	_gizmo_drag_axis_world = (_gizmo.global_basis * local_ax).normalized() if local_ax.length_squared() > 0.01 else Vector3.UP
	_gizmo_drag_start_mouse = screen_pos
	_gizmo_drag_last_mouse = screen_pos
	_gizmo_drag_start_pivot_world = _gizmo.global_position
	var inv_w_xf: Transform3D = _world_root.global_transform.affine_inverse() if _world_root != null else Transform3D.IDENTITY
	_gizmo_drag_start_pivot_wr = inv_w_xf * _gizmo_drag_start_pivot_world
	_gizmo_drag_start_basis_wr = (inv_w_xf.basis * _gizmo.global_basis).orthonormalized()
	_gizmo_drag_node = target_node
	_gizmo_drag_start_pos = target_node.position
	_gizmo_drag_start_rot = target_node.quaternion.normalized()
	_gizmo_drag_start_scale = target_node.scale
	_gizmo_drag_multi_start.clear()

	if aid != "free" and gmode == "move":
		var rpa: Dictionary = _ray_param_on_axis(ray_o, ray_d, _gizmo_drag_start_pivot_world, _gizmo_drag_axis_world)
		_gizmo_drag_axis_t_valid = bool(rpa.get("valid", false))
		_gizmo_drag_last_axis_t = float(rpa.get("t", 0.0))
	else:
		_gizmo_drag_axis_t_valid = false
		_gizmo_drag_last_axis_t = 0.0

	if not _gizmo_drag_is_subobject:
		var sel_ids: Array[String] = _mesh_builder.get_selected_object_ids()
		if sel_ids.is_empty():
			sel_ids = [_selected_object_id]
		for did in sel_ids:
			var dn: Node3D = _mesh_builder.get_object_node(did)
			if dn != null and is_instance_valid(dn):
				_gizmo_drag_multi_start[did] = {
					"node": dn,
					"pos": dn.position,
					"rot": dn.quaternion.normalized(),
					"scale": dn.scale,
				}
				object_lease_requested.emit(did)
		_mesh_builder.set_active_grab_ids(sel_ids)
	else:
		object_lease_requested.emit(_selected_object_id)

	_gizmo_drag_total_move = 0.0
	_gizmo_drag_total_angle = 0.0
	_gizmo_drag_total_scale = 1.0
	_gizmo_drag_accum_delta = Vector3.ZERO
	_gizmo_drag_accum_rot = Quaternion.IDENTITY
	_gizmo_drag_accum_scale_vec = Vector3.ONE
	_gizmo_drag_stream_accum = 0.0
	_gizmo_drag_streamed = false
	_gizmo.reset_angle_snap_counter()
	_gizmo.set_hover_and_active_axis(aid, aid)
	return true


func _emit_desktop_gizmo_transforms(record_undo: bool) -> void:
	if _gizmo_drag_multi_start.size() > 1:
		var batch: Array = []
		for oid in _gizmo_drag_multi_start.keys():
			var n: Node3D = (_gizmo_drag_multi_start[oid] as Dictionary)["node"] as Node3D
			if n != null and is_instance_valid(n):
				batch.append({"object_id": str(oid), "pos": n.position, "rot": n.quaternion, "scale": n.scale})
		if not batch.is_empty():
			objects_transform_committed.emit(batch, record_undo)
	elif is_instance_valid(_gizmo_drag_node) and not _selected_object_id.is_empty():
		object_transform_committed.emit(
			_selected_object_id,
			_gizmo_drag_node.position,
			_gizmo_drag_node.quaternion,
			_gizmo_drag_node.scale,
			record_undo
		)


func _update_desktop_gizmo_drag(mouse_pos: Vector2) -> void:
	if not _gizmo_dragging or camera == null or _gizmo == null or not is_instance_valid(_gizmo_drag_node):
		_cancel_desktop_gizmo_drag()
		return

	var delta_px: Vector2 = mouse_pos - _gizmo_drag_last_mouse
	_gizmo_drag_last_mouse = mouse_pos
	var cam_basis: Basis = camera.global_transform.basis
	var inv_w_basis: Basis = _world_root.global_transform.basis.inverse() if _world_root != null else Basis.IDENTITY
	var is_free: bool = (_gizmo_drag_axis_id == "free")
	var sel_mode: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"

	if _gizmo_drag_mode == "move":
		var move_w: Vector3 = Vector3.ZERO
		if is_free:
			move_w = (cam_basis.x * delta_px.x - cam_basis.y * delta_px.y) * (_distance * 0.0022)
		else:
			var ray_o: Vector3 = camera.project_ray_origin(mouse_pos)
			var ray_d: Vector3 = camera.project_ray_normal(mouse_pos)
			var rpa: Dictionary = _ray_param_on_axis(ray_o, ray_d, _gizmo_drag_start_pivot_world, _gizmo_drag_axis_world)
			var step_along: float = 0.0
			if bool(rpa.get("valid", false)) and _gizmo_drag_axis_t_valid:
				var cur_t: float = float(rpa.get("t", 0.0))
				step_along = cur_t - _gizmo_drag_last_axis_t
				_gizmo_drag_last_axis_t = cur_t
			else:
				var world_d: Vector3 = (cam_basis.x * delta_px.x - cam_basis.y * delta_px.y) * (_distance * 0.0022)
				step_along = world_d.dot(_gizmo_drag_axis_world)
				if bool(rpa.get("valid", false)):
					_gizmo_drag_axis_t_valid = true
					_gizmo_drag_last_axis_t = float(rpa.get("t", 0.0))
			_gizmo_drag_total_move += step_along
			move_w = _gizmo_drag_axis_world * step_along

		var d_wr: Vector3 = inv_w_basis * move_w
		var badge_m: String = "Free Move" if is_free else ("Move %s: %+.2f m" % [_gizmo_drag_axis_id.to_upper(), _gizmo_drag_total_move])
		_gizmo.set_live_metric_badge(badge_m, _gizmo.global_position, true)

		if _gizmo_drag_armature_mode == "EDIT":
			_gizmo_drag_accum_delta += d_wr
			if _gizmo_drag_stream_accum >= 0.05 and _gizmo_drag_accum_delta.length_squared() > 1e-6:
				_gizmo_drag_stream_accum = 0.0
				var bn_e: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				var bp_e: String = _armature_mgr.active_bone_part if _armature_mgr != null else "body"
				if not bn_e.is_empty():
					_gizmo_drag_streamed = true
					bone_joint_moved.emit(_selected_object_id, bn_e, bp_e, _gizmo_drag_accum_delta, false)
				_gizmo_drag_accum_delta = Vector3.ZERO
		elif _gizmo_drag_armature_mode == "POSE":
			_gizmo_drag_accum_delta += d_wr
			if _gizmo_drag_stream_accum >= 0.03 and _gizmo_drag_accum_delta.length_squared() > 1e-6:
				_gizmo_drag_stream_accum = 0.0
				var bn_p: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				if not bn_p.is_empty():
					_gizmo_drag_streamed = true
					bone_pose_transform_requested.emit(_selected_object_id, bn_p, _gizmo_drag_accum_delta, Quaternion.IDENTITY, Vector3.ONE, false, false)
				_gizmo_drag_accum_delta = Vector3.ZERO
		elif not _gizmo_drag_is_subobject and sel_mode == "object":
			_gizmo_drag_accum_delta += d_wr
			var snap_ax_d: Vector3 = Vector3.ZERO if is_free else (inv_w_basis * _gizmo_drag_axis_world)
			var eff_d: Vector3 = _gizmo.snap_move_delta(_gizmo_drag_accum_delta, snap_ax_d, is_free)
			if _gizmo_drag_multi_start.size() > 1:
				for mid in _gizmo_drag_multi_start.keys():
					var mrec: Dictionary = _gizmo_drag_multi_start[mid]
					var mn: Node3D = mrec["node"] as Node3D
					if mn != null and is_instance_valid(mn):
						mn.position = (mrec["pos"] as Vector3) + eff_d
			else:
				_gizmo_drag_node.position = _gizmo_drag_start_pos + eff_d
			if _gizmo_drag_stream_accum >= 0.04:
				_gizmo_drag_stream_accum = 0.0
				_gizmo_drag_streamed = true
				_emit_desktop_gizmo_transforms(false)
		else:
			_gizmo_drag_accum_delta += d_wr
			if _gizmo_drag_stream_accum >= 0.08 and _gizmo_drag_accum_delta.length_squared() > 1e-6:
				_gizmo_drag_stream_accum = 0.0
				_gizmo_drag_streamed = true
				subobject_move_requested.emit(_selected_object_id, _gizmo_drag_accum_delta, false)
				_gizmo_drag_accum_delta = Vector3.ZERO

	elif _gizmo_drag_mode == "scale":
		var proj_delta: float = (delta_px.x - delta_px.y) * 0.0055
		if not is_free and not camera.is_position_behind(_gizmo_drag_start_pivot_world) and not camera.is_position_behind(_gizmo_drag_start_pivot_world + _gizmo_drag_axis_world * 0.25):
			var p0_2d: Vector2 = camera.unproject_position(_gizmo_drag_start_pivot_world)
			var p1_2d: Vector2 = camera.unproject_position(_gizmo_drag_start_pivot_world + _gizmo_drag_axis_world * 0.25)
			var screen_ax: Vector2 = p1_2d - p0_2d
			if screen_ax.length_squared() > 16.0:
				proj_delta = delta_px.dot(screen_ax.normalized()) * 0.0065
		_gizmo_drag_total_scale = clampf(_gizmo_drag_total_scale * exp(proj_delta), 0.05, 12.0)
		var total_sv: Vector3 = _axis_scale_vec_for_id(_gizmo_drag_axis_id, _gizmo_drag_total_scale)
		var step_sv: Vector3 = _axis_scale_vec_for_id(_gizmo_drag_axis_id, clampf(exp(proj_delta), 0.72, 1.38))
		var badge_s: String = ("Free Scale: %.2fx" % _gizmo_drag_total_scale) if is_free else ("Scale %s: %.2fx" % [_gizmo_drag_axis_id.to_upper(), _gizmo_drag_total_scale])
		_gizmo.set_live_metric_badge(badge_s, _gizmo.global_position, true)

		if _gizmo_drag_armature_mode == "POSE":
			_last_pose_scale_local = (_gizmo.orientation in ["local", "normal"])
			_gizmo_drag_accum_scale_vec = Vector3(
				_gizmo_drag_accum_scale_vec.x * step_sv.x,
				_gizmo_drag_accum_scale_vec.y * step_sv.y,
				_gizmo_drag_accum_scale_vec.z * step_sv.z
			)
			if _gizmo_drag_stream_accum >= 0.03 and _gizmo_drag_accum_scale_vec.distance_to(Vector3.ONE) > 0.005:
				_gizmo_drag_stream_accum = 0.0
				var bn_ps: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				if not bn_ps.is_empty():
					_gizmo_drag_streamed = true
					bone_pose_transform_requested.emit(_selected_object_id, bn_ps, Vector3.ZERO, Quaternion.IDENTITY, _gizmo_drag_accum_scale_vec, false, false)
				_gizmo_drag_accum_scale_vec = Vector3.ONE
		elif _gizmo_drag_armature_mode == "EDIT":
			pass
		elif not _gizmo_drag_is_subobject and sel_mode == "object":
			var axis_wr_s: Vector3 = Vector3.ZERO if is_free else (inv_w_basis * _gizmo_drag_axis_world).normalized()
			if _gizmo_drag_multi_start.size() > 1:
				var g_inv: Basis = _gizmo_drag_start_basis_wr.inverse()
				for sid in _gizmo_drag_multi_start.keys():
					var srec: Dictionary = _gizmo_drag_multi_start[sid]
					var sn: Node3D = srec["node"] as Node3D
					if sn != null and is_instance_valid(sn):
						var s_start: Vector3 = srec["scale"] as Vector3
						var loc_sv: Vector3 = SpatialTransformGizmo.project_axis_scale_to_local(srec["rot"] as Quaternion, axis_wr_s, _gizmo_drag_total_scale)
						sn.scale = Vector3(
							clampf(s_start.x * loc_sv.x, 0.05, 15.0),
							clampf(s_start.y * loc_sv.y, 0.05, 15.0),
							clampf(s_start.z * loc_sv.z, 0.05, 15.0)
						)
						var rel_g: Vector3 = g_inv * ((srec["pos"] as Vector3) - _gizmo_drag_start_pivot_wr)
						sn.position = _gizmo_drag_start_pivot_wr + _gizmo_drag_start_basis_wr * Vector3(rel_g.x * total_sv.x, rel_g.y * total_sv.y, rel_g.z * total_sv.z)
			else:
				var loc_sv_1: Vector3 = SpatialTransformGizmo.project_axis_scale_to_local(_gizmo_drag_start_rot, axis_wr_s, _gizmo_drag_total_scale)
				_gizmo_drag_node.scale = Vector3(
					clampf(_gizmo_drag_start_scale.x * loc_sv_1.x, 0.05, 15.0),
					clampf(_gizmo_drag_start_scale.y * loc_sv_1.y, 0.05, 15.0),
					clampf(_gizmo_drag_start_scale.z * loc_sv_1.z, 0.05, 15.0)
				)
				if _mesh_builder != null:
					var new_ctr_w: Vector3 = _mesh_builder.get_object_aabb_world(_selected_object_id).get_center()
					var pivot_drift_w: Vector3 = _gizmo_drag_start_pivot_world - new_ctr_w
					if pivot_drift_w.length_squared() > 1e-8:
						_gizmo_drag_node.position += inv_w_basis * pivot_drift_w
			if _gizmo_drag_stream_accum >= 0.04:
				_gizmo_drag_stream_accum = 0.0
				_gizmo_drag_streamed = true
				_emit_desktop_gizmo_transforms(false)
		else:
			_gizmo_drag_accum_scale_vec = Vector3(
				_gizmo_drag_accum_scale_vec.x * step_sv.x,
				_gizmo_drag_accum_scale_vec.y * step_sv.y,
				_gizmo_drag_accum_scale_vec.z * step_sv.z
			)
			if _gizmo_drag_stream_accum >= 0.08 and _gizmo_drag_accum_scale_vec.distance_to(Vector3.ONE) > 0.008:
				_gizmo_drag_stream_accum = 0.0
				_gizmo_drag_streamed = true
				_prepare_gizmo_subobj_scale_meta()
				subobject_scale_vec_requested.emit(_selected_object_id, _gizmo_drag_accum_scale_vec, false)
				_gizmo_drag_accum_scale_vec = Vector3.ONE

	elif _gizmo_drag_mode == "rotate":
		var frame_ang: float = (delta_px.x - delta_px.y) * 0.012
		var axis_wr_r: Vector3 = (inv_w_basis * (-cam_basis.z)).normalized() if is_free else (inv_w_basis * _gizmo_drag_axis_world).normalized()
		if is_free:
			var badge_rf: String = "Free Rotate: %+.1f°" % rad_to_deg(_gizmo_drag_total_angle)
			_gizmo.set_live_metric_badge(badge_rf, _gizmo.global_position, true)
		else:
			_gizmo.set_live_metric_badge("Rotate %s: %+.1f°" % [_gizmo_drag_axis_id.to_upper(), rad_to_deg(_gizmo_drag_total_angle + frame_ang)], _gizmo.global_position, true)
		_gizmo_drag_total_angle += frame_ang

		if _gizmo_drag_armature_mode == "POSE":
			if absf(frame_ang) > 0.0005:
				var dq_p := Quaternion(axis_wr_r, frame_ang).normalized()
				_gizmo_drag_accum_rot = (dq_p * _gizmo_drag_accum_rot).normalized()
			if _gizmo_drag_stream_accum >= 0.03 and absf(_gizmo_drag_accum_rot.get_angle()) > 0.004:
				_gizmo_drag_stream_accum = 0.0
				var bp_r: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
				if not bp_r.is_empty():
					_gizmo_drag_streamed = true
					bone_pose_transform_requested.emit(_selected_object_id, bp_r, Vector3.ZERO, _gizmo_drag_accum_rot, Vector3.ONE, false, false)
				_gizmo_drag_accum_rot = Quaternion.IDENTITY
		elif _gizmo_drag_armature_mode == "EDIT":
			pass
		elif not _gizmo_drag_is_subobject and sel_mode == "object":
			var eff_total: float = _gizmo.evaluate_total_angle_snap(_gizmo_drag_total_angle, Input.is_key_pressed(KEY_SHIFT))
			var total_q := Quaternion(axis_wr_r, eff_total).normalized()
			if _gizmo_drag_multi_start.size() > 1:
				for rid in _gizmo_drag_multi_start.keys():
					var rrec: Dictionary = _gizmo_drag_multi_start[rid]
					var rn: Node3D = rrec["node"] as Node3D
					if rn != null and is_instance_valid(rn):
						rn.position = _gizmo_drag_start_pivot_wr + (total_q * ((rrec["pos"] as Vector3) - _gizmo_drag_start_pivot_wr))
						rn.quaternion = (total_q * (rrec["rot"] as Quaternion)).normalized()
			else:
				_gizmo_drag_node.quaternion = (total_q * _gizmo_drag_start_rot).normalized()
			if _gizmo_drag_stream_accum >= 0.04:
				_gizmo_drag_stream_accum = 0.0
				_gizmo_drag_streamed = true
				_emit_desktop_gizmo_transforms(false)
		else:
			if absf(frame_ang) > 0.0005:
				var dq_sub := Quaternion(axis_wr_r, frame_ang).normalized()
				_gizmo_drag_accum_rot = (dq_sub * _gizmo_drag_accum_rot).normalized()
			if _gizmo_drag_stream_accum >= 0.08 and absf(_gizmo_drag_accum_rot.get_angle()) > 0.004:
				_gizmo_drag_stream_accum = 0.0
				_gizmo_drag_streamed = true
				var dq_emit_s: Quaternion = _prepare_gizmo_subobj_rotate_quat(_gizmo_drag_accum_rot)
				subobject_rotate_requested.emit(_selected_object_id, dq_emit_s, false)
				_gizmo_drag_accum_rot = Quaternion.IDENTITY


func _commit_desktop_gizmo_drag() -> void:
	if not _gizmo_dragging:
		return
	_gizmo_dragging = false
	_gizmo_drag_streamed = false
	if _gizmo != null:
		_gizmo.set_live_metric_badge("", Vector3.ZERO, false)
		_gizmo.set_hover_and_active_axis(_gizmo_hovered_axis_id, "")
	var sel_mode: String = _mesh_builder.get_selection_mode() if _mesh_builder != null else "object"
	if _gizmo_drag_armature_mode == "EDIT" and _gizmo_drag_mode == "move":
		if _gizmo_drag_accum_delta.length_squared() > 1e-6:
			var bn_e: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
			var bp_e: String = _armature_mgr.active_bone_part if _armature_mgr != null else "body"
			if not bn_e.is_empty():
				bone_joint_moved.emit(_selected_object_id, bn_e, bp_e, _gizmo_drag_accum_delta, true)
	elif _gizmo_drag_armature_mode == "POSE":
		var bn_p: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
		if not bn_p.is_empty():
			if _gizmo_drag_mode == "scale" and _gizmo != null:
				_last_pose_scale_local = (_gizmo.orientation in ["local", "normal"])
			bone_pose_transform_requested.emit(
				_selected_object_id,
				bn_p,
				_gizmo_drag_accum_delta,
				_gizmo_drag_accum_rot,
				_gizmo_drag_accum_scale_vec,
				false,
				true
			)
	elif _gizmo_drag_armature_mode == "EDIT":
		pass
	elif not _gizmo_drag_is_subobject and sel_mode == "object":
		_emit_desktop_gizmo_transforms(true)
	elif _gizmo_drag_mode == "move" and _gizmo_drag_accum_delta.length_squared() > 1e-6:
		subobject_move_requested.emit(_selected_object_id, _gizmo_drag_accum_delta, true)
	elif _gizmo_drag_mode == "scale":
		_prepare_gizmo_subobj_scale_meta()
		subobject_scale_vec_requested.emit(_selected_object_id, _gizmo_drag_accum_scale_vec, true)
	elif _gizmo_drag_mode == "rotate":
		var dq_emit_c: Quaternion = _prepare_gizmo_subobj_rotate_quat(_gizmo_drag_accum_rot)
		subobject_rotate_requested.emit(_selected_object_id, dq_emit_c, true)

	for rel_id in _gizmo_drag_multi_start.keys():
		object_lease_released.emit(str(rel_id))
	if not _selected_object_id.is_empty() and not _gizmo_drag_multi_start.has(_selected_object_id):
		object_lease_released.emit(_selected_object_id)
	if _mesh_builder != null:
		_mesh_builder.set_active_grab_id("")
	_gizmo_drag_multi_start.clear()
	_gizmo_drag_node = null
	_gizmo_drag_accum_delta = Vector3.ZERO
	_gizmo_drag_accum_rot = Quaternion.IDENTITY
	_gizmo_drag_accum_scale_vec = Vector3.ONE


func _cancel_desktop_gizmo_drag(explicit_user_cancel: bool = false) -> void:
	if not _gizmo_dragging:
		return
	var was_streamed: bool = _gizmo_drag_streamed
	_gizmo_dragging = false
	_gizmo_drag_streamed = false
	if _gizmo != null:
		_gizmo.set_live_metric_badge("", Vector3.ZERO, false)
		_gizmo.set_hover_and_active_axis("", "")
	if not _gizmo_drag_is_subobject and _gizmo_drag_armature_mode.is_empty():
		if _gizmo_drag_multi_start.size() > 1:
			for oid in _gizmo_drag_multi_start.keys():
				var rec: Dictionary = _gizmo_drag_multi_start[oid]
				var n: Node3D = rec["node"] as Node3D
				if n != null and is_instance_valid(n):
					n.position = rec["pos"] as Vector3
					n.quaternion = rec["rot"] as Quaternion
					n.scale = rec["scale"] as Vector3
		elif is_instance_valid(_gizmo_drag_node):
			_gizmo_drag_node.position = _gizmo_drag_start_pos
			_gizmo_drag_node.quaternion = _gizmo_drag_start_rot
			_gizmo_drag_node.scale = _gizmo_drag_start_scale
		# Revert streamed object transforms back to Blender AND close open drag-undo transaction!
		if was_streamed:
			_emit_desktop_gizmo_transforms(true)
	elif was_streamed:
		# Close Blender's open drag-undo transaction and revert streamed subobject/armature deltas!
		if _gizmo_drag_armature_mode == "EDIT":
			var bn_ce: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
			var bp_ce: String = _armature_mgr.active_bone_part if _armature_mgr != null else "body"
			if not bn_ce.is_empty():
				bone_joint_moved.emit(_selected_object_id, bn_ce, bp_ce, Vector3.ZERO, true)
		elif _gizmo_drag_armature_mode == "POSE":
			var bn_cp: String = _armature_mgr.active_bone_name if _armature_mgr != null else ""
			if not bn_cp.is_empty():
				bone_pose_transform_requested.emit(_selected_object_id, bn_cp, Vector3.ZERO, Quaternion.IDENTITY, Vector3.ONE, false, true)
		elif _gizmo_drag_mode == "move":
			subobject_move_requested.emit(_selected_object_id, Vector3.ZERO, true)
		elif _gizmo_drag_mode == "scale":
			_prepare_gizmo_subobj_scale_meta()
			subobject_scale_vec_requested.emit(_selected_object_id, Vector3.ONE, true)
		elif _gizmo_drag_mode == "rotate":
			_last_subobj_transform_meta = {"space": "world"}
			subobject_rotate_requested.emit(_selected_object_id, Quaternion.IDENTITY, true)
		if explicit_user_cancel:
			quick_action_requested.emit("undo")
	for rel_id in _gizmo_drag_multi_start.keys():
		object_lease_released.emit(str(rel_id))
	if not _selected_object_id.is_empty() and not _gizmo_drag_multi_start.has(_selected_object_id):
		object_lease_released.emit(_selected_object_id)
	if _mesh_builder != null:
		_mesh_builder.set_active_grab_id("")
	_gizmo_drag_multi_start.clear()
	_gizmo_drag_node = null
	_gizmo_drag_accum_delta = Vector3.ZERO
	_gizmo_drag_accum_rot = Quaternion.IDENTITY
	_gizmo_drag_accum_scale_vec = Vector3.ONE


func _update_hover_cursor() -> void:
	if camera == null:
		return
	var mouse_pos: Vector2 = get_viewport().get_mouse_position()
	var origin: Vector3 = camera.project_ray_origin(mouse_pos)
	var dir: Vector3 = camera.project_ray_normal(mouse_pos)
	_last_ray_origin_world = origin
	_last_ray_dir_world = dir

	if _gizmo != null and _gizmo.visible and (_active_tool in ["move", "rotate", "scale"]) and not _gizmo_dragging and _modal_mode.is_empty():
		var ghit_h: Dictionary = _gizmo.pick_handle_by_ray(origin, dir)
		var aid_h: String = str(ghit_h.get("axis_id", ""))
		if aid_h != _gizmo_hovered_axis_id:
			_gizmo_hovered_axis_id = aid_h
			_gizmo.set_hover_and_active_axis(aid_h, "")
	elif not _gizmo_hovered_axis_id.is_empty():
		_gizmo_hovered_axis_id = ""
		if _gizmo != null:
			_gizmo.set_hover_and_active_axis("", "")

	var hit: Dictionary = _raycast_screen(mouse_pos)
	if not hit.is_empty():
		_last_cursor_world = hit.get("position", origin + dir * 2.5)
		_last_cursor_active = true
	else:
		# Intersect horizontal workplane y = pivot.y so remote peers see a smooth 3D cursor.
		if absf(dir.y) > 0.001:
			var t: float = (_pivot.y - origin.y) / dir.y
			if t > 0.1 and t < 40.0:
				_last_cursor_world = origin + dir * t
				_last_cursor_active = true
				return
		_last_cursor_world = origin + dir * _distance
		_last_cursor_active = true


func _raycast_screen(screen_pos: Vector2) -> Dictionary:
	var origin: Vector3 = camera.project_ray_origin(screen_pos)
	var dir: Vector3 = camera.project_ray_normal(screen_pos)
	var space_state: PhysicsDirectSpaceState3D = get_world_3d().direct_space_state
	var query := PhysicsRayQueryParameters3D.create(origin, origin + dir * 120.0, 1 | 2)
	return space_state.intersect_ray(query)


func _apply_orbit_transform() -> void:
	if camera == null:
		return
	var cos_p: float = cos(_pitch)
	var offset := Vector3(
		sin(_yaw) * cos_p,
		-sin(_pitch),
		cos(_yaw) * cos_p
	) * _distance
	camera.global_position = _pivot + offset
	camera.look_at(_pivot, Vector3.UP)


func _on_pie_slice_activated(slice_id: String) -> void:
	if slice_id.begins_with("prim:"):
		primitive_requested.emit(slice_id.substr(5))
		return
	if slice_id.begins_with("mode:") or slice_id.begins_with("shade:") or slice_id.begins_with("snap:") or slice_id.begins_with("orient:") or slice_id.begins_with("pivot:") or slice_id.begins_with("prop_falloff:"):
		if slice_id.begins_with("orient:") and _gizmo != null:
			var o_low: String = slice_id.substr(7).to_lower()
			if o_low in ["global", "local", "normal", "cursor"]:
				_gizmo.orientation = o_low
		quick_action_requested.emit(slice_id)
		return
	if slice_id.begins_with("view:"):
		var v_dir: String = slice_id.substr(5).to_lower()
		match v_dir:
			"top":
				_exit_camera_view()
				_snapping = false
				_yaw = 0.0
				_pitch = -1.46
				_apply_orbit_transform()
			"bottom":
				_exit_camera_view()
				_snapping = false
				_yaw = 0.0
				_pitch = 1.46
				_apply_orbit_transform()
			"front":
				_exit_camera_view()
				_snapping = false
				_yaw = 0.0
				_pitch = 0.0
				_apply_orbit_transform()
			"back":
				_exit_camera_view()
				_snapping = false
				_yaw = PI
				_pitch = 0.0
				_apply_orbit_transform()
			"right":
				_exit_camera_view()
				_snapping = false
				_yaw = PI * 0.5
				_pitch = 0.0
				_apply_orbit_transform()
			"left":
				_exit_camera_view()
				_snapping = false
				_yaw = -PI * 0.5
				_pitch = 0.0
				_apply_orbit_transform()
			"camera":
				quick_action_requested.emit("snap_to_camera")
			"frame_selected":
				if not _selected_object_id.is_empty() and _mesh_builder != null:
					focus_aabb(_mesh_builder.get_object_aabb_world(_selected_object_id))
				else:
					focus_aabb(AABB(Vector3(-0.8, 0.2, -0.8), Vector3(1.6, 1.6, 1.6)))
		return
	if slice_id.begins_with("tool:"):
		var t_sub: String = slice_id.substr(5).to_lower()
		match t_sub:
			"select_box":
				set_lasso_mode(false)
				tool_selected_from_pie.emit("select")
			"cursor":
				quick_action_requested.emit("snap:cursor_to_selected")
			"move", "rotate", "scale", "measure":
				tool_selected_from_pie.emit(t_sub)
			"annotate":
				quick_action_requested.emit("toggle_annotations")
			"add_cube":
				primitive_requested.emit("cube")
			_:
				if not t_sub.is_empty() and not (":" in t_sub):
					tool_selected_from_pie.emit(t_sub)
		return
	if slice_id.begins_with("act:"):
		quick_action_requested.emit(slice_id.substr(4))
		return
	if slice_id == "add_cube":
		primitive_requested.emit("cube")
		return
	if slice_id == "move" and not _selected_object_id.is_empty():
		tool_selected_from_pie.emit("move")
		_begin_modal_transform("grab")
		return
	if slice_id == "delete" and not _selected_object_id.is_empty():
		tool_applied.emit("delete", _selected_object_id, Vector3.ZERO, Vector3.UP)
		return
	tool_selected_from_pie.emit(slice_id)
