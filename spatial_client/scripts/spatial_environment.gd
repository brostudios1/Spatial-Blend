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


## Spawn a grabbable, pinnable 2D Reference Image Plane (PNG/JPG) floating in 3D space.
func spawn_reference_board(ref_data: Dictionary, spawn_xform: Transform3D) -> Node3D:
	var b64: String = str(ref_data.get("image_base64", ""))
	var fmt: String = str(ref_data.get("format", "png")).to_lower()
	var img := Image.new()
	var raw: PackedByteArray = Marshalls.base64_to_raw(b64)
	var err: Error = img.load_png_from_buffer(raw) if fmt == "png" else img.load_jpg_from_buffer(raw)
	if err != OK:
		return null

	var tex := ImageTexture.create_from_image(img)
	var aspect: float = float(maxi(1, img.get_width())) / float(maxi(1, img.get_height()))
	var h_m: float = 0.56
	var w_m: float = clampf(h_m * aspect, 0.32, 1.15)

	var board := StaticBody3D.new()
	board.name = "RefBoard_%d" % (_ref_boards.size() + 1)
	board.collision_layer = 16
	board.set_meta(&"sb_ref_board", true)
	board.set_meta(&"sb_ref_name", str(ref_data.get("name", "Reference")))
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
