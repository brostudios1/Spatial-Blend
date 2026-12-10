class_name UICameraMonitorPanel
extends Node3D

## SpatialBlend v2 — Flat 2D Live Camera Monitor Window (VR & Desktop).
##
## Renders a real-time 2D Godot pre-render feed of any Blender camera in the scene:
##   - Multi-camera dropdown selector (`OptionButton`) synced to `SpatialMeshBuilder`
##   - Streams live Animation Timeline motion, moving objects, armatures, and lights at full FPS
##   - Syncs Blender focal length (mm, 36mm 16:9 sensor) to exact Godot vertical FOV
##   - Excludes camera wireframe proxy layer (layer 10) so the lens is never obstructed
##   - Grabbable, pinnable, and resizable (`S / M / L`) inside `SpatialWindowManager`

signal render_requested(camera_name: String)

const CAMERA_PROXY_LAYER_BIT: int = 1 << 9

var _window_mgr: SpatialWindowManager = null
var _mesh_builder: SpatialMeshBuilder = null
var _world_root: Node3D = null
var _panel_id: String = "camera_monitor"

var _cam_option: OptionButton = null
var _status_lbl: Label = null
var _size_btns: Dictionary = {}
var _current_size_preset: String = "M"

var _feed_container: SubViewportContainer = null
var _feed_viewport: SubViewport = null
var _feed_camera: Camera3D = null
var _empty_overlay: Label = null

var _camera_names: Array[String] = []
var _selected_camera_name: String = ""
var _suppress_option_cb: bool = false


func setup(window_mgr: SpatialWindowManager, mesh_builder: SpatialMeshBuilder, world_root: Node3D) -> void:
	_window_mgr = window_mgr
	_mesh_builder = mesh_builder
	_world_root = world_root
	var panel: SpatialWindowManager.SpatialPanel = _window_mgr.create_panel(
		_panel_id,
		"Camera Monitor (Live 2D)",
		Vector2(0.56, 0.38),
		Vector2i(1120, 740),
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
				var right: Vector3 = anchor_xform.basis.x
				var pos: Vector3 = anchor_xform.origin + fwd * 0.78 + right * 0.24 - Vector3(0.0, 0.04, 0.0)
				p.root_node.global_position = pos
				p.root_node.look_at(anchor_xform.origin, Vector3.UP)
				p.root_node.rotate_object_local(Vector3.UP, PI)
		_sync_feed_camera()
	if _feed_viewport != null:
		_feed_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS if vis else SubViewport.UPDATE_DISABLED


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
	var sz_m := Vector2(0.56, 0.38)
	var sz_px := Vector2i(1120, 740)
	match key:
		"S":
			sz_m = Vector2(0.42, 0.29)
			sz_px = Vector2i(860, 580)
		"M":
			sz_m = Vector2(0.56, 0.38)
			sz_px = Vector2i(1120, 740)
		"L":
			sz_m = Vector2(0.76, 0.50)
			sz_px = Vector2i(1440, 940)
		_:
			return false
	_current_size_preset = key
	for k in _size_btns.keys():
		(_size_btns[k] as Button).button_pressed = (str(k) == key)
	return _window_mgr.resize_panel(_panel_id, sz_m, sz_px)


func _process(_delta: float) -> void:
	if not is_monitor_visible():
		return
	_sync_feed_camera()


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

	# Convert Blender focal length (mm on 36mm full-frame 16:9 sensor) to exact vertical FOV
	var lens_mm: float = _mesh_builder.get_camera_lens_mm(target_cam)
	var sensor_h_mm: float = 36.0 * (9.0 / 16.0)
	var fov_deg: float = clampf(rad_to_deg(2.0 * atan(sensor_h_mm / (2.0 * maxf(5.0, lens_mm)))), 8.0, 120.0)
	_feed_camera.fov = fov_deg

	if _status_lbl != null:
		_status_lbl.text = "%dmm • LIVE 2D" % int(round(lens_mm))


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
	vbox.add_theme_constant_override(&"separation", 6)
	margin.add_child(vbox)

	# VR-only InnerHeader (suppressed cleanly in Desktop flattened frame)
	var hdr := HBoxContainer.new()
	hdr.name = "InnerHeader"
	hdr.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.add_child(hdr)
	var title_lbl := Label.new()
	title_lbl.text = "CAMERA MONITOR (LIVE 2D PRE-RENDER)"
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_lbl.add_theme_font_size_override(&"font_size", 12)
	title_lbl.add_theme_color_override(&"font_color", Color(0.36, 0.90, 1.0))
	hdr.add_child(title_lbl)
	var close_btn := Button.new()
	close_btn.text = "X"
	close_btn.add_theme_font_size_override(&"font_size", 11)
	close_btn.pressed.connect(func() -> void: set_monitor_visible(false))
	hdr.add_child(close_btn)

	# Always-visible Monitor Controls Row (Camera dropdown, focal length, S/M/L resize, Blender Render)
	var ctrl_row := HBoxContainer.new()
	ctrl_row.name = "MonitorControls"
	ctrl_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	ctrl_row.add_theme_constant_override(&"separation", 6)
	vbox.add_child(ctrl_row)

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
	ren_btn.text = "Render"
	ren_btn.custom_minimum_size = Vector2(64, 26)
	ren_btn.add_theme_font_size_override(&"font_size", 11)
	ren_btn.tooltip_text = "Trigger final Blender EEVEE/Cycles render from this camera"
	ren_btn.pressed.connect(func() -> void:
		render_requested.emit(_selected_camera_name)
	)
	ctrl_row.add_child(ren_btn)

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

	_feed_container = SubViewportContainer.new()
	_feed_container.name = "CameraFeedContainer"
	_feed_container.stretch = true
	_feed_container.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_feed_container.size_flags_vertical = Control.SIZE_EXPAND_FILL
	frame_panel.add_child(_feed_container)

	_feed_viewport = SubViewport.new()
	_feed_viewport.name = "CameraFeedViewport"
	_feed_viewport.own_world_3d = false
	_feed_viewport.render_target_update_mode = SubViewport.UPDATE_DISABLED
	_feed_viewport.msaa_3d = Viewport.MSAA_2X
	_feed_container.add_child(_feed_viewport)

	_feed_camera = Camera3D.new()
	_feed_camera.name = "LiveMonitorCamera3D"
	_feed_camera.current = true
	_feed_camera.near = 0.05
	_feed_camera.far = 500.0
	_feed_camera.cull_mask = 0xFFFFF & (~CAMERA_PROXY_LAYER_BIT)
	_feed_viewport.add_child(_feed_camera)

	_empty_overlay = Label.new()
	_empty_overlay.text = "No Cameras in Scene — click + Add 3D Shape -> + Camera"
	_empty_overlay.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_empty_overlay.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_empty_overlay.add_theme_font_size_override(&"font_size", 14)
	_empty_overlay.add_theme_color_override(&"font_color", Color(0.68, 0.80, 0.94, 0.90))
	_empty_overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	_empty_overlay.visible = false
	frame_panel.add_child(_empty_overlay)
