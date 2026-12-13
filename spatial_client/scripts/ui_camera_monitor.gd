class_name UICameraMonitorPanel
extends Node3D

## SpatialBlend v2 — Flat 2D Live Camera Monitor Window (VR & Desktop).
##
## Renders a real-time 2D Godot pre-render feed of any Blender camera in the scene:
##   - Multi-camera dropdown selector (`OptionButton`) synced to `SpatialMeshBuilder`
##   - Native Blender Camera View controls: Focal Length (`lens` mm), Depth of Field (`use_dof` /
##     `focus_distance`), Passepartout & Rule-of-Thirds / Safe Area guides overlay,
##     Snap View (`Numpad 0`), Set Active Camera (`Ctrl+Numpad 0`), and Render Shutter (`F12`)
##   - Streams live Animation Timeline motion, moving objects, armatures, and lights at full FPS
##   - Excludes camera wireframe proxy layer (layer 10) so the lens is never obstructed
##   - Grabbable, pinnable, and resizable (`S / M / L`) inside `SpatialWindowManager`

signal render_requested(camera_name: String)
signal command_requested(op: String, object_id: String, params: Dictionary)
signal snap_view_requested(camera_name: String)

const CAMERA_PROXY_LAYER_BIT: int = 1 << 9
const LENS_MIN_MM: float = 14.0
const LENS_MAX_MM: float = 135.0
const FOCUS_MIN_M: float = 0.5
const FOCUS_MAX_M: float = 30.0


class CameraGuidesOverlay extends Control:
	var show_passepartout: bool = true
	var show_thirds: bool = true
	var show_safe_areas: bool = true
	var camera_label: String = ""

	func _init() -> void:
		mouse_filter = Control.MOUSE_FILTER_IGNORE
		set_anchors_preset(Control.PRESET_FULL_RECT)

	func _draw() -> void:
		var w: float = size.x
		var h: float = size.y
		if w < 16.0 or h < 16.0:
			return
		var margin_x: float = w * 0.055 if show_passepartout else 0.0
		var margin_y: float = h * 0.055 if show_passepartout else 0.0
		var frame_r := Rect2(margin_x, margin_y, w - margin_x * 2.0, h - margin_y * 2.0)

		if show_passepartout:
			var dark := Color(0.01, 0.02, 0.04, 0.58)
			draw_rect(Rect2(0.0, 0.0, w, margin_y), dark, true)
			draw_rect(Rect2(0.0, h - margin_y, w, margin_y), dark, true)
			draw_rect(Rect2(0.0, margin_y, margin_x, h - margin_y * 2.0), dark, true)
			draw_rect(Rect2(w - margin_x, margin_y, margin_x, h - margin_y * 2.0), dark, true)
			# Crisp Blender camera frame border
			draw_rect(frame_r, Color(0.95, 0.72, 0.22, 0.88), false, 1.5)

		if show_thirds:
			var t_col := Color(0.42, 0.88, 1.0, 0.34)
			for i in [1, 2]:
				var gx: float = frame_r.position.x + frame_r.size.x * (float(i) / 3.0)
				var gy: float = frame_r.position.y + frame_r.size.y * (float(i) / 3.0)
				draw_line(Vector2(gx, frame_r.position.y), Vector2(gx, frame_r.end.y), t_col, 1.0)
				draw_line(Vector2(frame_r.position.x, gy), Vector2(frame_r.end.x, gy), t_col, 1.0)

		if show_safe_areas:
			var action_inset := Vector2(frame_r.size.x * 0.05, frame_r.size.y * 0.05)
			var title_inset := Vector2(frame_r.size.x * 0.10, frame_r.size.y * 0.10)
			draw_rect(Rect2(frame_r.position + action_inset, frame_r.size - action_inset * 2.0), Color(0.85, 0.92, 1.0, 0.24), false, 1.0)
			draw_rect(Rect2(frame_r.position + title_inset, frame_r.size - title_inset * 2.0), Color(0.85, 0.92, 1.0, 0.18), false, 1.0)
			# Center reticle crosshair
			var c: Vector2 = frame_r.get_center()
			var r_col := Color(0.95, 0.72, 0.22, 0.55)
			draw_line(c + Vector2(-8.0, 0.0), c + Vector2(8.0, 0.0), r_col, 1.0)
			draw_line(c + Vector2(0.0, -8.0), c + Vector2(0.0, 8.0), r_col, 1.0)


var _window_mgr: SpatialWindowManager = null
var _mesh_builder: SpatialMeshBuilder = null
var _world_root: Node3D = null
var _panel_id: String = "camera_monitor"

var _cam_option: OptionButton = null
var _status_lbl: Label = null
var _size_btns: Dictionary = {}
var _current_size_preset: String = "M"

var _lens_slider: HSlider = null
var _lens_value_lbl: Label = null
var _dof_toggle: CheckButton = null
var _focus_slider: HSlider = null
var _guides_toggle: Button = null
var _snap_view_btn: Button = null
var _set_active_btn: Button = null
var _guides_overlay: CameraGuidesOverlay = null

var _feed_viewport: SubViewport = null
var _feed_camera: Camera3D = null
var _feed_tex_rect: TextureRect = null
var _empty_overlay: Label = null

var _camera_names: Array[String] = []
var _selected_camera_name: String = ""
var _suppress_option_cb: bool = false
var _is_dragging_lens: bool = false
var _is_dragging_focus: bool = false
var _guides_enabled: bool = true
var _dof_enabled: bool = false
var _focus_distance_m: float = 5.0


func setup(window_mgr: SpatialWindowManager, mesh_builder: SpatialMeshBuilder, world_root: Node3D) -> void:
	_window_mgr = window_mgr
	_mesh_builder = mesh_builder
	_world_root = world_root
	var panel: SpatialWindowManager.SpatialPanel = _window_mgr.create_panel(
		_panel_id,
		"Camera Monitor (Live 2D)",
		Vector2(0.58, 0.42),
		Vector2i(1160, 800),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)
	refresh_cameras()


func toggle_visible(anchor_xform: Transform3D) -> void:
	if _window_mgr == null:
		return
	var next_vis: bool = not _window_mgr.is_panel_visible(_panel_id)
	set_monitor_visible(next_vis, anchor_xform)


func set_monitor_visible(vis: bool, anchor_xform: Transform3D = Transform3D.IDENTITY) -> void:
	if _window_mgr == null:
		return
	_window_mgr.set_panel_visible(_panel_id, vis)
	if vis:
		refresh_cameras()
		if anchor_xform != Transform3D.IDENTITY:
			var p: SpatialWindowManager.SpatialPanel = _window_mgr.get_panel(_panel_id)
			if p != null:
				var fwd: Vector3 = -anchor_xform.basis.z
				fwd.y = 0.0
				fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
				var right: Vector3 = anchor_xform.basis.x
				right.y = 0.0
				right = right.normalized() if right.length() > 0.01 else Vector3.RIGHT
				p.global_position = anchor_xform.origin + fwd * 0.72 + right * 0.16 + Vector3(0.0, -0.02, 0.0)
				p.look_at(Vector3(anchor_xform.origin.x, p.global_position.y, anchor_xform.origin.z), Vector3.UP)
				p.rotate_object_local(Vector3.UP, PI)
				p.is_pinned = true
				p.is_hand_docked = false
		if _feed_viewport != null:
			var main_vp: Viewport = get_viewport()
			if main_vp != null and main_vp.world_3d != null:
				_feed_viewport.world_3d = main_vp.world_3d
			_feed_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
			if _feed_tex_rect != null:
				_feed_tex_rect.texture = _feed_viewport.get_texture()
		_sync_feed_camera()
	elif _feed_viewport != null:
		_feed_viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED


func is_monitor_visible() -> bool:
	return _window_mgr != null and _window_mgr.is_panel_visible(_panel_id)


func get_selected_camera_name() -> String:
	return _selected_camera_name


func select_camera(cam_name: String) -> void:
	if cam_name.is_empty():
		return
	_selected_camera_name = cam_name
	if _cam_option != null:
		_suppress_option_cb = true
		for i in range(_cam_option.item_count):
			if _cam_option.get_item_text(i) == cam_name:
				_cam_option.select(i)
				break
		_suppress_option_cb = false
	_sync_feed_camera()


func refresh_cameras() -> void:
	var names: Array[String] = _mesh_builder.get_camera_names() if _mesh_builder != null else []
	var active_default: String = _mesh_builder.get_active_or_first_camera_name() if _mesh_builder != null else ""

	if _selected_camera_name.is_empty() or not (_selected_camera_name in names):
		_selected_camera_name = active_default

	var changed: bool = (names != _camera_names)
	_camera_names = names.duplicate()

	if _cam_option != null and (changed or _cam_option.item_count == 0):
		_suppress_option_cb = true
		_cam_option.clear()
		if _camera_names.is_empty():
			_cam_option.add_item("(No Cameras in Scene)")
			_cam_option.select(0)
		else:
			var sel_idx: int = 0
			for i in range(_camera_names.size()):
				_cam_option.add_item(_camera_names[i])
				if _camera_names[i] == _selected_camera_name:
					sel_idx = i
			_cam_option.select(sel_idx)
		_suppress_option_cb = false

	if _empty_overlay != null:
		_empty_overlay.visible = _camera_names.is_empty()


func set_size_preset(preset: String) -> bool:
	if _window_mgr == null:
		return false
	var key: String = preset.to_upper().strip_edges()
	var sz_m := Vector2(0.58, 0.42)
	var sz_px := Vector2i(1160, 800)
	var feed_px := Vector2i(960, 540)
	match key:
		"S":
			sz_m = Vector2(0.44, 0.32)
			sz_px = Vector2i(880, 620)
			feed_px = Vector2i(640, 360)
		"M":
			sz_m = Vector2(0.58, 0.42)
			sz_px = Vector2i(1160, 800)
			feed_px = Vector2i(960, 540)
		"L":
			sz_m = Vector2(0.78, 0.54)
			sz_px = Vector2i(1480, 980)
			feed_px = Vector2i(1280, 720)
		_:
			return false
	_current_size_preset = key
	for k in _size_btns.keys():
		(_size_btns[k] as Button).button_pressed = (str(k) == key)
	if _feed_viewport != null:
		_feed_viewport.size = feed_px
		if _feed_tex_rect != null:
			_feed_tex_rect.texture = _feed_viewport.get_texture()
	return _window_mgr.resize_panel(_panel_id, sz_m, sz_px)


func _process(_delta: float) -> void:
	if not is_monitor_visible():
		return
	_sync_feed_camera()


func _apply_lens_to_feed(lens_mm: float) -> void:
	if _feed_camera == null:
		return
	var sensor_h_mm: float = 36.0 * (9.0 / 16.0)
	var fov_deg: float = clampf(rad_to_deg(2.0 * atan(sensor_h_mm / (2.0 * maxf(5.0, lens_mm)))), 8.0, 120.0)
	_feed_camera.fov = fov_deg
	if _lens_value_lbl != null:
		_lens_value_lbl.text = "%dmm" % int(round(lens_mm))
	if _status_lbl != null:
		_status_lbl.text = "%dmm • %s" % [int(round(lens_mm)), "DOF" if _dof_enabled else "LIVE 2D"]


func _sync_feed_camera() -> void:
	if _feed_viewport == null or _feed_camera == null:
		return
	var main_vp: Viewport = get_viewport()
	if main_vp != null and main_vp.world_3d != null and _feed_viewport.world_3d != main_vp.world_3d:
		_feed_viewport.world_3d = main_vp.world_3d

	if _mesh_builder == null or _camera_names.is_empty():
		if _status_lbl != null:
			_status_lbl.text = "No Camera"
		return

	var target_cam: String = _selected_camera_name
	if target_cam.is_empty() or not (target_cam in _camera_names):
		target_cam = _mesh_builder.get_active_or_first_camera_name()
		_selected_camera_name = target_cam

	var local_xf: Transform3D = _mesh_builder.get_camera_live_local_transform(target_cam)
	var world_xf: Transform3D = (_world_root.global_transform * local_xf) if _world_root != null else local_xf
	if world_xf.is_finite():
		_feed_camera.global_transform = world_xf

	var lens_mm: float = _mesh_builder.get_camera_lens_mm(target_cam)
	if not _is_dragging_lens:
		_apply_lens_to_feed(lens_mm)
		if _lens_slider != null:
			_lens_slider.set_value_no_signal(clampf(lens_mm, LENS_MIN_MM, LENS_MAX_MM))


func _build_ui(root: Control) -> void:
	var bg := PanelContainer.new()
	bg.set_anchors_preset(Control.PRESET_FULL_RECT)
	var bg_st := StyleBoxFlat.new()
	bg_st.bg_color = Color(0.05, 0.08, 0.13, 0.96)
	bg_st.border_color = Color(0.28, 0.80, 1.0, 0.88)
	bg_st.set_border_width_all(2)
	bg_st.set_corner_radius_all(8)
	bg.add_theme_stylebox_override(&"panel", bg_st)
	root.add_child(bg)

	var margin := MarginContainer.new()
	margin.set_anchors_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override(&"margin_left", 10)
	margin.add_theme_constant_override(&"margin_right", 10)
	margin.add_theme_constant_override(&"margin_top", 8)
	margin.add_theme_constant_override(&"margin_bottom", 8)
	bg.add_child(margin)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 5)
	margin.add_child(vbox)

	# VR-only InnerHeader (suppressed cleanly in Desktop flattened frame)
	var hdr := HBoxContainer.new()
	hdr.name = "InnerHeader"
	hdr.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hdr.add_theme_constant_override(&"separation", 5)
	vbox.add_child(hdr)
	hdr.add_child(BlenderIcons.make_icon_rect("view_camera", 16, Color(0.36, 0.90, 1.0, 1.0)))
	var title_lbl := Label.new()
	title_lbl.text = "CAMERA MONITOR (LIVE 2D PRE-RENDER)"
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_lbl.add_theme_font_size_override(&"font_size", 12)
	title_lbl.add_theme_color_override(&"font_color", Color(0.36, 0.90, 1.0))
	hdr.add_child(title_lbl)
	var close_btn := Button.new()
	close_btn.text = ""
	close_btn.tooltip_text = "Close Camera Monitor"
	close_btn.add_theme_font_size_override(&"font_size", 11)
	BlenderIcons.apply_button_icon(close_btn, "x", 13)
	close_btn.pressed.connect(func() -> void: set_monitor_visible(false))
	hdr.add_child(close_btn)

	# Row 1: Multi-Camera Dropdown, Status, S/M/L Resize, Blender Render Shutter (F12)
	var ctrl_row := HBoxContainer.new()
	ctrl_row.name = "MonitorControls"
	ctrl_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	ctrl_row.add_theme_constant_override(&"separation", 6)
	vbox.add_child(ctrl_row)

	ctrl_row.add_child(BlenderIcons.make_icon_rect("camera_data", 15, Color(0.76, 0.88, 1.0, 0.95)))
	var cam_lbl := Label.new()
	cam_lbl.text = "Camera:"
	cam_lbl.add_theme_font_size_override(&"font_size", 11)
	cam_lbl.add_theme_color_override(&"font_color", Color(0.76, 0.88, 1.0))
	ctrl_row.add_child(cam_lbl)

	_cam_option = OptionButton.new()
	_cam_option.name = "CameraSelectOpt"
	_cam_option.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_cam_option.custom_minimum_size = Vector2(150, 26)
	_cam_option.add_theme_font_size_override(&"font_size", 11)
	_cam_option.item_selected.connect(func(idx: int) -> void:
		if _suppress_option_cb or _camera_names.is_empty():
			return
		var chosen: String = _cam_option.get_item_text(idx)
		if chosen in _camera_names:
			_selected_camera_name = chosen
			_sync_feed_camera()
	)
	ctrl_row.add_child(_cam_option)

	_status_lbl = Label.new()
	_status_lbl.text = "50mm • LIVE 2D"
	_status_lbl.add_theme_font_size_override(&"font_size", 11)
	_status_lbl.add_theme_color_override(&"font_color", Color(0.30, 0.96, 0.72))
	ctrl_row.add_child(_status_lbl)

	for sz_k in ["S", "M", "L"]:
		var sb := Button.new()
		sb.text = sz_k
		sb.toggle_mode = true
		sb.button_pressed = (sz_k == _current_size_preset)
		sb.custom_minimum_size = Vector2(28, 26)
		sb.add_theme_font_size_override(&"font_size", 10)
		sb.tooltip_text = "Resize Camera Monitor window (%s)" % sz_k
		var key_copy: String = sz_k
		sb.pressed.connect(func() -> void: set_size_preset(key_copy))
		ctrl_row.add_child(sb)
		_size_btns[sz_k] = sb

	var ren_btn := Button.new()
	ren_btn.name = "MonitorRenderBtn"
	ren_btn.text = "Render [F12]"
	ren_btn.custom_minimum_size = Vector2(94, 26)
	ren_btn.add_theme_font_size_override(&"font_size", 10)
	ren_btn.tooltip_text = "Trigger final Blender EEVEE/Cycles render from this camera (F12)"
	BlenderIcons.apply_button_icon(ren_btn, "render_still", 14)
	ren_btn.pressed.connect(func() -> void:
		render_requested.emit(_selected_camera_name)
	)
	ctrl_row.add_child(ren_btn)

	# Row 2: Native Blender Camera Controls (Focal Length, DOF/Focus, Passepartout/Guides, Snap View, Set Active)
	var b_row := HBoxContainer.new()
	b_row.name = "CameraBlenderControls"
	b_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b_row.add_theme_constant_override(&"separation", 5)
	vbox.add_child(b_row)

	var lens_lbl := Label.new()
	lens_lbl.text = "Lens"
	lens_lbl.add_theme_font_size_override(&"font_size", 10)
	lens_lbl.add_theme_color_override(&"font_color", Color(0.76, 0.88, 1.0))
	b_row.add_child(lens_lbl)

	_lens_slider = HSlider.new()
	_lens_slider.name = "CameraLensSlider"
	_lens_slider.min_value = LENS_MIN_MM
	_lens_slider.max_value = LENS_MAX_MM
	_lens_slider.step = 1.0
	_lens_slider.value = 50.0
	_lens_slider.custom_minimum_size = Vector2(96, 20)
	_lens_slider.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_lens_slider.drag_started.connect(func() -> void: _is_dragging_lens = true)
	_lens_slider.drag_ended.connect(func(_changed: bool) -> void:
		_is_dragging_lens = false
		if not _selected_camera_name.is_empty():
			command_requested.emit("set_camera_props", _selected_camera_name, {"lens": _lens_slider.value, "record_undo": true})
	)
	_lens_slider.value_changed.connect(func(v: float) -> void:
		_apply_lens_to_feed(v)
		if not _selected_camera_name.is_empty():
			command_requested.emit("set_camera_props", _selected_camera_name, {"lens": v, "record_undo": false})
	)
	b_row.add_child(_lens_slider)

	_lens_value_lbl = Label.new()
	_lens_value_lbl.text = "50mm"
	_lens_value_lbl.custom_minimum_size = Vector2(40, 0)
	_lens_value_lbl.add_theme_font_size_override(&"font_size", 10)
	b_row.add_child(_lens_value_lbl)

	_dof_toggle = CheckButton.new()
	_dof_toggle.name = "CameraDofToggle"
	_dof_toggle.text = "DOF"
	_dof_toggle.add_theme_font_size_override(&"font_size", 10)
	_dof_toggle.tooltip_text = "Toggle Blender Depth of Field on this camera"
	_dof_toggle.toggled.connect(func(on: bool) -> void:
		_dof_enabled = on
		if not _selected_camera_name.is_empty():
			command_requested.emit("set_camera_props", _selected_camera_name, {"use_dof": on, "focus_distance": _focus_distance_m})
	)
	b_row.add_child(_dof_toggle)

	_focus_slider = HSlider.new()
	_focus_slider.name = "CameraFocusSlider"
	_focus_slider.min_value = FOCUS_MIN_M
	_focus_slider.max_value = FOCUS_MAX_M
	_focus_slider.step = 0.25
	_focus_slider.value = _focus_distance_m
	_focus_slider.custom_minimum_size = Vector2(72, 20)
	_focus_slider.tooltip_text = "Depth of Field Focus Distance (m)"
	_focus_slider.drag_started.connect(func() -> void: _is_dragging_focus = true)
	_focus_slider.drag_ended.connect(func(_changed: bool) -> void: _is_dragging_focus = false)
	_focus_slider.value_changed.connect(func(d: float) -> void:
		_focus_distance_m = d
		if not _selected_camera_name.is_empty():
			command_requested.emit("set_camera_props", _selected_camera_name, {"use_dof": _dof_enabled, "focus_distance": d, "record_undo": false})
	)
	b_row.add_child(_focus_slider)

	_guides_toggle = Button.new()
	_guides_toggle.name = "CameraGuidesToggle"
	_guides_toggle.text = "Guides"
	_guides_toggle.toggle_mode = true
	_guides_toggle.button_pressed = _guides_enabled
	_guides_toggle.custom_minimum_size = Vector2(68, 24)
	_guides_toggle.add_theme_font_size_override(&"font_size", 10)
	_guides_toggle.tooltip_text = "Toggle Blender Passepartout, Rule-of-Thirds & Safe Area composition guides"
	BlenderIcons.apply_button_icon(_guides_toggle, "view_ortho", 13)
	_guides_toggle.toggled.connect(func(on: bool) -> void:
		_guides_enabled = on
		if _guides_overlay != null:
			_guides_overlay.show_passepartout = on
			_guides_overlay.show_thirds = on
			_guides_overlay.show_safe_areas = on
			_guides_overlay.visible = on
			_guides_overlay.queue_redraw()
		if not _selected_camera_name.is_empty():
			command_requested.emit("set_camera_props", _selected_camera_name, {"show_passepartout": on, "show_composition_thirds": on, "show_safe_areas": on})
	)
	b_row.add_child(_guides_toggle)

	_snap_view_btn = Button.new()
	_snap_view_btn.name = "CameraSnapViewBtn"
	_snap_view_btn.text = "View [0]"
	_snap_view_btn.custom_minimum_size = Vector2(74, 24)
	_snap_view_btn.add_theme_font_size_override(&"font_size", 10)
	_snap_view_btn.tooltip_text = "Snap viewport into this camera (Numpad 0)"
	BlenderIcons.apply_button_icon(_snap_view_btn, "view_camera", 13)
	_snap_view_btn.pressed.connect(func() -> void:
		if not _selected_camera_name.is_empty():
			snap_view_requested.emit(_selected_camera_name)
	)
	b_row.add_child(_snap_view_btn)

	_set_active_btn = Button.new()
	_set_active_btn.name = "CameraSetActiveBtn"
	_set_active_btn.text = "Active"
	_set_active_btn.custom_minimum_size = Vector2(68, 24)
	_set_active_btn.add_theme_font_size_override(&"font_size", 10)
	_set_active_btn.tooltip_text = "Set as Scene Active Render Camera (Ctrl+Numpad 0)"
	BlenderIcons.apply_button_icon(_set_active_btn, "camera_data", 13)
	_set_active_btn.pressed.connect(func() -> void:
		if not _selected_camera_name.is_empty():
			command_requested.emit("set_camera_props", _selected_camera_name, {"set_active": true})
	)
	b_row.add_child(_set_active_btn)

	# Flat 2D Live Godot Pre-Render Viewport Frame
	var frame_panel := PanelContainer.new()
	frame_panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	frame_panel.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var f_st := StyleBoxFlat.new()
	f_st.bg_color = Color(0.02, 0.04, 0.07, 1.0)
	f_st.border_color = Color(0.24, 0.62, 0.92, 0.78)
	f_st.set_border_width_all(1)
	f_st.set_corner_radius_all(4)
	frame_panel.add_theme_stylebox_override(&"panel", f_st)
	vbox.add_child(frame_panel)

	var feed_holder := Control.new()
	feed_holder.name = "CameraFeedHolder"
	feed_holder.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	feed_holder.size_flags_vertical = Control.SIZE_EXPAND_FILL
	feed_holder.clip_contents = true
	frame_panel.add_child(feed_holder)

	# Keep the 3D SubViewport parented to this Node3D directly (NOT inside SpatialPanel's 2D
	# SubViewport which sets disable_3d=true and size_2d_override_stretch=true).
	_feed_viewport = SubViewport.new()
	_feed_viewport.name = "CameraMonitorFeedViewport"
	_feed_viewport.size = Vector2i(960, 540)
	_feed_viewport.own_world_3d = false
	_feed_viewport.transparent_bg = false
	_feed_viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED
	add_child(_feed_viewport)

	_feed_camera = Camera3D.new()
	_feed_camera.name = "CameraMonitorFeedCamera"
	_feed_camera.current = true
	_feed_camera.near = 0.05
	_feed_camera.far = 250.0
	_feed_camera.cull_mask = 0xFFFFF & (~CAMERA_PROXY_LAYER_BIT)
	_feed_viewport.add_child(_feed_camera)

	_feed_tex_rect = TextureRect.new()
	_feed_tex_rect.name = "CameraFeedTexture"
	_feed_tex_rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	_feed_tex_rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_feed_tex_rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_feed_tex_rect.texture = _feed_viewport.get_texture()
	feed_holder.add_child(_feed_tex_rect)

	_guides_overlay = CameraGuidesOverlay.new()
	_guides_overlay.name = "CameraGuidesOverlay"
	_guides_overlay.visible = _guides_enabled
	feed_holder.add_child(_guides_overlay)

	_empty_overlay = Label.new()
	_empty_overlay.text = "No Blender Camera in Scene — Add a Camera to view live 2D feed"
	_empty_overlay.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_empty_overlay.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_empty_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_empty_overlay.add_theme_font_size_override(&"font_size", 13)
	_empty_overlay.add_theme_color_override(&"font_color", Color(0.65, 0.78, 0.92, 0.85))
	_empty_overlay.visible = false
	feed_holder.add_child(_empty_overlay)
