class_name SpatialEnvironmentManager
extends Node3D

## SpatialBlend v2 — Diorama Workbench vs 1:1 Architectural Walk Mode,
## Mixed Reality Passthrough, Reference Image Boards, Camera Viewfinder Quad & XRCamera3D Toast HUD.

signal scale_mode_changed(is_walk_mode: bool)
signal passthrough_changed(enabled: bool)

var is_walk_mode: bool = false
var passthrough_enabled: bool = false

var _world_env: WorldEnvironment = null
var _world_root: Node3D = null
var _xr_camera: XRCamera3D = null
var _diorama_pedestal: MeshInstance3D = null
var _studio_grid: MeshInstance3D = null

# XRCamera3D-parented non-blocking HUD Toast Layer
var _vr_toast_label: Label3D = null
var _vr_toast_timer: float = 0.0

# Camera Viewfinder Preview Quad (shown next to grabbed/active Camera!)
var _viewfinder_root: Node3D = null
var _viewfinder_quad: MeshInstance3D = null
var _viewfinder_label: Label3D = null

# Pinnable 2D Reference Image Boards
var _ref_boards: Array[Node3D] = []
var _is_vr_mode: bool = false
var _local_peer_id: String = ""
var _desktop_overlay_layer: CanvasLayer = null
var _hidden_peer_ids: Dictionary = {}


func setup(world_env: WorldEnvironment, world_root: Node3D, studio_grid: MeshInstance3D, xr_cam: XRCamera3D) -> void:
	_world_env = world_env
	_world_root = world_root
	_studio_grid = studio_grid
	_xr_camera = xr_cam
	_build_diorama_pedestal()
	_build_vr_toast_hud()
	_build_camera_viewfinder()
	set_scale_mode(false)


func _process(delta: float) -> void:
	if _vr_toast_timer > 0.0:
		_vr_toast_timer -= delta
		if _vr_toast_timer <= 0.0 and _vr_toast_label != null:
			_vr_toast_label.visible = false


## Toggle between Diorama Workbench Mode (chest-height turntable) and 1:1 Architectural Walk Mode.
func set_scale_mode(walk_mode: bool) -> void:
	is_walk_mode = walk_mode
	if _world_root != null:
		if walk_mode:
			_world_root.position = Vector3.ZERO
			_world_root.scale = Vector3.ONE
		else:
			# Comfortable chest-height Diorama turntable scale!
			_world_root.position = Vector3(0.0, 0.88, -0.55)
			_world_root.scale = Vector3(0.45, 0.45, 0.45)
	if _diorama_pedestal != null:
		_diorama_pedestal.visible = not walk_mode
	if _studio_grid != null:
		_studio_grid.visible = true
	scale_mode_changed.emit(walk_mode)


func toggle_scale_mode() -> bool:
	set_scale_mode(not is_walk_mode)
	return is_walk_mode


## Toggle Mixed Reality Passthrough (`BLEND_MODE_ALPHA_BLEND`) on Quest / OpenXR.
func set_passthrough(enabled: bool, xr_interface: XRInterface) -> bool:
	passthrough_enabled = enabled
	if xr_interface != null and xr_interface.is_initialized():
		var modes: Array = xr_interface.get_supported_environment_blend_modes()
		if enabled and XRInterface.XR_ENV_BLEND_MODE_ALPHA_BLEND in modes:
			xr_interface.set_environment_blend_mode(XRInterface.XR_ENV_BLEND_MODE_ALPHA_BLEND)
		else:
			xr_interface.set_environment_blend_mode(XRInterface.XR_ENV_BLEND_MODE_OPAQUE)

	get_viewport().transparent_bg = enabled
	if _world_env != null and _world_env.environment != null:
		if enabled:
			_world_env.environment.background_mode = Environment.BG_COLOR
			_world_env.environment.background_color = Color(0.0, 0.0, 0.0, 0.0)
		else:
			_world_env.environment.background_mode = Environment.BG_SKY
	passthrough_changed.emit(enabled)
	return enabled


## Show non-blocking floating status/error toast parented cleanly to XRCamera3D.
func show_vr_toast(message: String, color: Color = Color(0.36, 0.90, 1.0), duration: float = 3.2) -> void:
	if _vr_toast_label == null:
		return
	_vr_toast_label.text = message
	_vr_toast_label.modulate = color
	_vr_toast_label.visible = true
	_vr_toast_timer = duration


func set_desktop_overlay_layer(layer: CanvasLayer) -> void:
	_desktop_overlay_layer = layer
	set_vr_mode(_is_vr_mode)


func set_local_peer_id(peer_id: String) -> void:
	_local_peer_id = peer_id
	for b in _ref_boards:
		if is_instance_valid(b) and str(b.get_meta(&"sb_owner_peer_id", "")).is_empty() and not _local_peer_id.is_empty():
			b.set_meta(&"sb_owner_peer_id", _local_peer_id)
	set_vr_mode(_is_vr_mode)


func set_vr_mode(enabled: bool) -> void:
	_is_vr_mode = enabled
	for b in _ref_boards:
		if is_instance_valid(b):
			_apply_ref_board_mode(b)


func set_peer_ui_hidden(peer_id: String, hidden: bool) -> void:
	if peer_id.is_empty():
		return
	if hidden:
		_hidden_peer_ids[peer_id] = true
	else:
		_hidden_peer_ids.erase(peer_id)
	for b in _ref_boards:
		if is_instance_valid(b):
			_apply_ref_board_mode(b)


func is_peer_ui_hidden(peer_id: String) -> bool:
	return _hidden_peer_ids.has(peer_id)


func clear_hidden_peers() -> void:
	if _hidden_peer_ids.is_empty():
		return
	_hidden_peer_ids.clear()
	for b in _ref_boards:
		if is_instance_valid(b):
			_apply_ref_board_mode(b)


func is_ref_board_owned_by_local(board: Node3D) -> bool:
	if not is_instance_valid(board):
		return false
	var owner_id: String = str(board.get_meta(&"sb_owner_peer_id", ""))
	return owner_id.is_empty() or _local_peer_id.is_empty() or owner_id == _local_peer_id


func set_ref_board_visible(board: Node3D, vis: bool) -> void:
	if not is_instance_valid(board):
		return
	board.set_meta(&"sb_ref_visible", vis)
	_apply_ref_board_mode(board)


func close_top_desktop_ref_board() -> bool:
	if _is_vr_mode or _desktop_overlay_layer == null:
		return false
	var top_board: Node3D = null
	var top_idx: int = -1
	for b in _ref_boards:
		if not is_instance_valid(b) or not bool(b.get_meta(&"sb_ref_visible", true)):
			continue
		var dwin: PanelContainer = (b.get_meta(&"sb_desktop_frame") as PanelContainer) if b.has_meta(&"sb_desktop_frame") else null
		if dwin != null and dwin.visible:
			var idx: int = dwin.get_index()
			if idx >= top_idx:
				top_idx = idx
				top_board = b
	if top_board == null:
		return false
	set_ref_board_visible(top_board, false)
	return true


func _clamp_desktop_ref_frame(dwin: PanelContainer) -> void:
	if dwin == null or _desktop_overlay_layer == null:
		return
	var vp: Viewport = _desktop_overlay_layer.get_viewport()
	var vp_sz: Vector2 = vp.get_visible_rect().size if vp != null else Vector2(1440.0, 900.0)
	if vp_sz.x < 320.0 or vp_sz.y < 240.0:
		vp_sz = Vector2(1440.0, 900.0)
	var max_x: float = maxf(16.0, vp_sz.x - dwin.size.x - 16.0)
	var max_y: float = maxf(60.0, vp_sz.y - dwin.size.y - 16.0)
	dwin.position = Vector2(clampf(dwin.position.x, 16.0, max_x), clampf(dwin.position.y, 58.0, max_y))


func _ensure_desktop_ref_frame(board: Node3D) -> PanelContainer:
	var existing: PanelContainer = (board.get_meta(&"sb_desktop_frame") as PanelContainer) if board.has_meta(&"sb_desktop_frame") else null
	if existing != null or _desktop_overlay_layer == null:
		return existing
	var ref_name: String = str(board.get_meta(&"sb_ref_name", "Reference"))
	var tex: Texture2D = board.get_meta(&"sb_ref_tex", null) as Texture2D
	var stagger_idx: int = maxi(0, _ref_boards.size() - 1) % 6

	var frame := PanelContainer.new()
	frame.name = "DesktopRefBoard_" + str(board.name)
	frame.size = Vector2(520.0, 380.0)
	frame.custom_minimum_size = Vector2(520.0, 380.0)
	frame.position = Vector2(440.0 + float(stagger_idx) * 30.0, 90.0 + float(stagger_idx) * 26.0)
	frame.mouse_filter = Control.MOUSE_FILTER_STOP
	frame.visible = false
	var fst := StyleBoxFlat.new()
	fst.bg_color = Color(0.05, 0.07, 0.12, 0.96)
	fst.border_color = Color(0.32, 0.94, 0.80, 0.92)
	fst.set_border_width_all(2)
	fst.set_corner_radius_all(8)
	fst.content_margin_left = 6
	fst.content_margin_right = 6
	fst.content_margin_top = 6
	fst.content_margin_bottom = 6
	frame.add_theme_stylebox_override(&"panel", fst)
	frame.gui_input.connect(func(ev: InputEvent) -> void:
		if ev is InputEventMouseButton and (ev as InputEventMouseButton).pressed:
			frame.move_to_front()
			frame.accept_event()
	)
	_desktop_overlay_layer.add_child(frame)

	var vbox := VBoxContainer.new()
	vbox.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	vbox.add_theme_constant_override(&"separation", 4)
	vbox.mouse_filter = Control.MOUSE_FILTER_STOP
	frame.add_child(vbox)

	var hdr := PanelContainer.new()
	hdr.custom_minimum_size = Vector2(0, 30)
	hdr.mouse_filter = Control.MOUSE_FILTER_STOP
	var hdr_st := StyleBoxFlat.new()
	hdr_st.bg_color = Color(0.10, 0.16, 0.24, 0.98)
	hdr_st.set_corner_radius_all(6)
	hdr_st.content_margin_left = 10
	hdr_st.content_margin_right = 6
	hdr.add_theme_stylebox_override(&"panel", hdr_st)
	hdr.gui_input.connect(func(ev: InputEvent) -> void:
		if ev is InputEventMouseButton:
			var bev: InputEventMouseButton = ev
			if bev.button_index == MOUSE_BUTTON_LEFT:
				frame.move_to_front()
				board.set_meta(&"sb_drag_active", bev.pressed)
				if bev.pressed:
					board.set_meta(&"sb_drag_offset", frame.get_global_mouse_position() - frame.position)
				hdr.accept_event()
		elif ev is InputEventMouseMotion and bool(board.get_meta(&"sb_drag_active", false)):
			var off_v: Vector2 = board.get_meta(&"sb_drag_offset", Vector2.ZERO) as Vector2
			frame.position = frame.get_global_mouse_position() - off_v
			_clamp_desktop_ref_frame(frame)
			hdr.accept_event()
	)
	vbox.add_child(hdr)

	var hrow := HBoxContainer.new()
	hrow.add_theme_constant_override(&"separation", 6)
	hdr.add_child(hrow)

	var title_lbl := Label.new()
	title_lbl.text = "Reference: " + ref_name
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_lbl.clip_text = true
	title_lbl.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	title_lbl.add_theme_font_size_override(&"font_size", 12)
	title_lbl.add_theme_color_override(&"font_color", Color(0.36, 0.94, 0.82))
	hrow.add_child(title_lbl)

	var close_btn := Button.new()
	close_btn.name = "DesktopRefCloseBtn_" + str(board.name)
	close_btn.text = "X"
	close_btn.tooltip_text = "Close Reference Board (Esc)"
	close_btn.custom_minimum_size = Vector2(28, 24)
	var x_st := StyleBoxFlat.new()
	x_st.bg_color = Color(0.54, 0.14, 0.18, 0.96)
	x_st.border_color = Color(1.0, 0.42, 0.46, 0.92)
	x_st.set_border_width_all(1)
	x_st.set_corner_radius_all(4)
	close_btn.add_theme_stylebox_override(&"normal", x_st)
	close_btn.pressed.connect(func() -> void: set_ref_board_visible(board, false))
	hrow.add_child(close_btn)

	var trect := TextureRect.new()
	trect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	trect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	trect.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	trect.size_flags_vertical = Control.SIZE_EXPAND_FILL
	trect.mouse_filter = Control.MOUSE_FILTER_STOP
	trect.texture = tex
	vbox.add_child(trect)

	board.set_meta(&"sb_desktop_frame", frame)
	_clamp_desktop_ref_frame(frame)
	return frame


func _apply_ref_board_mode(board: Node3D) -> void:
	if not is_instance_valid(board):
		return
	var owner_id: String = str(board.get_meta(&"sb_owner_peer_id")) if board.has_meta(&"sb_owner_peer_id") else ""
	var peer_hidden: bool = (not owner_id.is_empty()) and (owner_id != _local_peer_id) and _hidden_peer_ids.has(owner_id)
	var vis: bool = bool(board.get_meta(&"sb_ref_visible", true)) and (not peer_hidden)
	var use_2d: bool = vis and (not _is_vr_mode) and (_desktop_overlay_layer != null) and is_ref_board_owned_by_local(board)
	var dwin: PanelContainer = (board.get_meta(&"sb_desktop_frame") as PanelContainer) if board.has_meta(&"sb_desktop_frame") else null
	if use_2d:
		if dwin == null:
			dwin = _ensure_desktop_ref_frame(board)
		if dwin != null:
			_clamp_desktop_ref_frame(dwin)
			dwin.visible = true
			dwin.move_to_front()
	else:
		board.set_meta(&"sb_drag_active", false)
		if dwin != null:
			dwin.visible = false
	var show_3d: bool = vis and (not use_2d)
	board.visible = show_3d
	if board is StaticBody3D:
		(board as StaticBody3D).collision_layer = 16 if show_3d else 0
	for ch in board.get_children():
		if ch is CollisionShape3D:
			(ch as CollisionShape3D).disabled = not show_3d


## Spawn a grabbable, pinnable 2D Reference Image Plane (PNG/JPG) floating in 3D space (or flattened in Desktop for originator).
func spawn_reference_board(ref_data: Dictionary, spawn_xform: Transform3D, owner_peer_id: String = "") -> Node3D:
	var b64: String = str(ref_data.get("image_base64", ""))
	var fmt: String = str(ref_data.get("format", "png")).to_lower()
	var img := Image.new()
	var raw: PackedByteArray = Marshalls.base64_to_raw(b64)
	var err: Error = img.load_png_from_buffer(raw) if fmt == "png" else img.load_jpg_from_buffer(raw)
	if err != OK:
		return null

	var eff_owner: String = owner_peer_id if not owner_peer_id.is_empty() else str(ref_data.get("sender_id", ""))
	if eff_owner.is_empty():
		eff_owner = _local_peer_id

	var tex := ImageTexture.create_from_image(img)
	var aspect: float = float(maxi(1, img.get_width())) / float(maxi(1, img.get_height()))
	var h_m: float = 0.56
	var w_m: float = clampf(h_m * aspect, 0.32, 1.15)

	var board := StaticBody3D.new()
	board.name = "RefBoard_%d" % (_ref_boards.size() + 1)
	board.collision_layer = 16
	board.set_meta(&"sb_ref_board", true)
	board.set_meta(&"sb_ref_name", str(ref_data.get("name", "Reference")))
	board.set_meta(&"sb_owner_peer_id", eff_owner)
	board.set_meta(&"sb_ref_tex", tex)
	board.set_meta(&"sb_ref_visible", true)
	board.global_transform = spawn_xform

	var mi := MeshInstance3D.new()
	var qm := QuadMesh.new()
	qm.size = Vector2(w_m, h_m)
	mi.mesh = qm
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_texture = tex
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mi.material_override = mat
	board.add_child(mi)

	var cs := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(w_m, h_m, 0.02)
	cs.shape = box
	board.add_child(cs)

	var lbl := Label3D.new()
	lbl.text = str(ref_data.get("name", "Reference"))
	lbl.pixel_size = 0.0012
	lbl.font_size = 20
	lbl.position = Vector3(0.0, h_m * 0.5 + 0.03, 0.0)
	lbl.modulate = Color(0.85, 0.95, 1.0)
	board.add_child(lbl)

	add_child(board)
	_ref_boards.append(board)
	_apply_ref_board_mode(board)
	return board


## Update and show the live Camera Viewfinder Preview Quad right next to a Blender Camera!
func update_camera_viewfinder(preview_data: Dictionary, camera_world_xform: Transform3D) -> void:
	if _viewfinder_root == null:
		return
	var b64: String = str(preview_data.get("png_base64", ""))
	if b64.is_empty():
		return
	var img := Image.new()
	if img.load_png_from_buffer(Marshalls.base64_to_raw(b64)) != OK:
		return
	var tex := ImageTexture.create_from_image(img)
	var mat: StandardMaterial3D = _viewfinder_quad.material_override as StandardMaterial3D
	if mat != null:
		mat.albedo_texture = tex
	_viewfinder_label.text = "CAM VIEWFINDER: %s" % str(preview_data.get("camera_id", "Camera"))
	_viewfinder_root.global_position = camera_world_xform.origin + Vector3(0.0, 0.34, 0.0)
	_viewfinder_root.visible = true


func hide_camera_viewfinder() -> void:
	if _viewfinder_root != null:
		_viewfinder_root.visible = false


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

func _build_diorama_pedestal() -> void:
	_diorama_pedestal = MeshInstance3D.new()
	_diorama_pedestal.name = "DioramaTurntable"
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.62
	cyl.bottom_radius = 0.56
	cyl.height = 0.05
	cyl.radial_segments = 48
	_diorama_pedestal.mesh = cyl
	_diorama_pedestal.position = Vector3(0.0, 0.85, -0.55)
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.11, 0.14, 0.20, 0.92)
	mat.roughness = 0.55
	mat.metallic = 0.20
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_diorama_pedestal.material_override = mat
	add_child(_diorama_pedestal)


func _build_vr_toast_hud() -> void:
	if _xr_camera == null:
		return
	_vr_toast_label = Label3D.new()
	_vr_toast_label.name = "VRHeadToastHUD"
	_vr_toast_label.pixel_size = 0.0011
	_vr_toast_label.font_size = 24
	_vr_toast_label.outline_size = 6
	_vr_toast_label.position = Vector3(0.0, -0.22, -0.95)
	_vr_toast_label.no_depth_test = true
	_vr_toast_label.visible = false
	_xr_camera.add_child(_vr_toast_label)


func _build_camera_viewfinder() -> void:
	_viewfinder_root = Node3D.new()
	_viewfinder_root.name = "CameraViewfinderQuad"
	_viewfinder_root.visible = false
	add_child(_viewfinder_root)

	_viewfinder_quad = MeshInstance3D.new()
	var qm := QuadMesh.new()
	qm.size = Vector2(0.42, 0.24)
	_viewfinder_quad.mesh = qm
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_viewfinder_quad.material_override = mat
	_viewfinder_root.add_child(_viewfinder_quad)

	_viewfinder_label = Label3D.new()
	_viewfinder_label.pixel_size = 0.0010
	_viewfinder_label.font_size = 20
	_viewfinder_label.position = Vector3(0.0, 0.14, 0.0)
	_viewfinder_label.modulate = Color(1.0, 0.85, 0.25)
	_viewfinder_root.add_child(_viewfinder_label)
