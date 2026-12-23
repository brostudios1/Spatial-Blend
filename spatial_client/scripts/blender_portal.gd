class_name BlenderWindowPortal
extends Node3D

## Floating 3D Live Blender Window Portal in VR (Milestone 4).
## Decodes incoming SBVP v1 PNG binary frames captured from the live Desktop
## Blender GUI window and displays them on a resizable, movable 3D screen right
## beside your sculpture. Forwards VR laser hover, clicks, and thumbstick scroll
## back into Blender so Shader Nodes, Geometry Nodes, UV Editor, and Add-ons
## are directly usable inside VR.

signal portal_input_event(action: String, u: float, v: float, button: String, wheel_delta: int)
signal portal_close_requested()

const SBVP_HEADER_SIZE: int = 12
const PORTAL_SIZE: Vector2 = Vector2(1.16, 0.65)

var is_portal_open: bool = false

var _screen_mesh: MeshInstance3D
var _screen_mat: StandardMaterial3D
var _frame_mesh: MeshInstance3D
var _pointer_dot: MeshInstance3D
var _header_label: Label3D
var _texture: ImageTexture = null
var _last_trigger: bool = false
var _last_right_btn: bool = false
var _last_u: float = 0.5
var _last_v: float = 0.5
var _move_throttle: float = 0.0
var _wheel_throttle: float = 0.0


func _ready() -> void:
	visible = false
	_build_portal_geometry()


func _process(delta: float) -> void:
	if _move_throttle > 0.0:
		_move_throttle -= delta
	if _wheel_throttle > 0.0:
		_wheel_throttle -= delta


func open_in_front_of(cam_world_xform: Transform3D) -> void:
	is_portal_open = true
	visible = true
	var fwd: Vector3 = -cam_world_xform.basis.z
	fwd.y = 0.0
	if fwd.length_squared() < 0.001:
		fwd = Vector3.FORWARD
	fwd = fwd.normalized()
	var right_v: Vector3 = cam_world_xform.basis.x
	right_v.y = 0.0
	right_v = right_v.normalized()

	# Park slightly to the right of your view so your central sculpture stays unobstructed.
	global_position = cam_world_xform.origin + fwd * 1.45 + right_v * 0.55
	look_at(cam_world_xform.origin, Vector3.UP)
	rotate_object_local(Vector3.UP, PI)


func _release_held_buttons() -> void:
	if _last_trigger:
		_last_trigger = false
		portal_input_event.emit("up", _last_u, _last_v, "left", 0)
	if _last_right_btn:
		_last_right_btn = false
		portal_input_event.emit("up", _last_u, _last_v, "right", 0)


func close_portal() -> void:
	_release_held_buttons()
	is_portal_open = false
	visible = false
	if _pointer_dot != null:
		_pointer_dot.visible = false


func apply_sbvp_frame(packet: PackedByteArray) -> void:
	if packet.size() <= SBVP_HEADER_SIZE:
		return
	if packet[0] != 0x53 or packet[1] != 0x42 or packet[2] != 0x56 or packet[3] != 0x50:
		return
	var png_bytes: PackedByteArray = packet.slice(SBVP_HEADER_SIZE)
	var img := Image.new()
	if img.load_png_from_buffer(png_bytes) != OK:
		return

	if _texture == null or _texture.get_size() != Vector2(img.get_width(), img.get_height()):
		_texture = ImageTexture.create_from_image(img)
		_screen_mat.albedo_texture = _texture
	else:
		_texture.update(img)

	var aspect: float = float(img.get_width()) / maxf(1.0, float(img.get_height()))
	var quad: QuadMesh = _screen_mesh.mesh as QuadMesh
	if quad != null:
		quad.size = Vector2(PORTAL_SIZE.y * aspect, PORTAL_SIZE.y)


func process_pointer_ray(
	ray_origin: Vector3,
	ray_dir: Vector3,
	trigger_pressed: bool,
	right_btn_pressed: bool,
	stick_y: float
) -> Dictionary:
	if not visible or not is_portal_open:
		return {"hit": false, "hit_pos": Vector3.ZERO}

	var dir_norm: Vector3 = ray_dir.normalized()
	var inv_xform: Transform3D = global_transform.affine_inverse()
	var local_orig: Vector3 = inv_xform * ray_origin
	var local_dir: Vector3 = (inv_xform.basis * dir_norm).normalized()

	if absf(local_dir.z) < 0.001:
		_pointer_dot.visible = false
		_release_held_buttons()
		return {"hit": false, "hit_pos": Vector3.ZERO}

	var t_hit: float = -local_orig.z / local_dir.z
	if t_hit <= 0.0 or t_hit > 6.0:
		_pointer_dot.visible = false
		_release_held_buttons()
		return {"hit": false, "hit_pos": Vector3.ZERO}

	var local_hit: Vector3 = local_orig + local_dir * t_hit
	var quad: QuadMesh = _screen_mesh.mesh as QuadMesh
	var qsize: Vector2 = quad.size if quad != null else PORTAL_SIZE
	var hw: float = qsize.x * 0.5
	var hh: float = qsize.y * 0.5

	if absf(local_hit.x) > hw or absf(local_hit.y) > hh:
		_pointer_dot.visible = false
		_release_held_buttons()
		return {"hit": false, "hit_pos": Vector3.ZERO}

	var u: float = clampf((local_hit.x + hw) / qsize.x, 0.0, 1.0)
	var v: float = clampf(1.0 - ((local_hit.y + hh) / qsize.y), 0.0, 1.0)
	_last_u = u
	_last_v = v
	var world_hit: Vector3 = global_transform * local_hit

	_pointer_dot.visible = true
	_pointer_dot.position = Vector3(local_hit.x, local_hit.y, 0.01)

	if _move_throttle <= 0.0:
		_move_throttle = 0.04
		portal_input_event.emit("move", u, v, "left", 0)

	if trigger_pressed and not _last_trigger:
		portal_input_event.emit("down", u, v, "left", 0)
	elif not trigger_pressed and _last_trigger:
		portal_input_event.emit("up", u, v, "left", 0)

	if right_btn_pressed and not _last_right_btn:
		portal_input_event.emit("down", u, v, "right", 0)
	elif not right_btn_pressed and _last_right_btn:
		portal_input_event.emit("up", u, v, "right", 0)

	if absf(stick_y) > 0.35 and _wheel_throttle <= 0.0:
		_wheel_throttle = 0.12
		portal_input_event.emit("wheel", u, v, "left", 1 if stick_y > 0.0 else -1)

	_last_trigger = trigger_pressed
	_last_right_btn = right_btn_pressed
	return {"hit": true, "hit_pos": world_hit}


func _build_portal_geometry() -> void:
	_frame_mesh = MeshInstance3D.new()
	_frame_mesh.name = "PortalFrame"
	var fm := BoxMesh.new()
	fm.size = Vector3(PORTAL_SIZE.x + 0.05, PORTAL_SIZE.y + 0.09, 0.014)
	_frame_mesh.mesh = fm
	_frame_mesh.position = Vector3(0.0, 0.015, -0.01)
	var fmat := StandardMaterial3D.new()
	fmat.albedo_color = Color(0.07, 0.09, 0.14)
	fmat.roughness = 0.35
	_frame_mesh.material_override = fmat
	add_child(_frame_mesh)

	_screen_mesh = MeshInstance3D.new()
	_screen_mesh.name = "PortalScreen"
	var qm := QuadMesh.new()
	qm.size = PORTAL_SIZE
	_screen_mesh.mesh = qm
	_screen_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_screen_mat = StandardMaterial3D.new()
	_screen_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_screen_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_screen_mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	_screen_mat.albedo_color = Color(1.0, 1.0, 1.0)
	_screen_mesh.material_override = _screen_mat
	add_child(_screen_mesh)

	_header_label = Label3D.new()
	_header_label.text = "LIVE BLENDER WINDOW PORTAL (Trigger=LMB • Stick Y=Scroll)"
	_header_label.position = Vector3(0.0, PORTAL_SIZE.y * 0.5 + 0.032, 0.005)
	_header_label.font_size = 22
	_header_label.pixel_size = 0.0014
	_header_label.modulate = Color(0.45, 0.90, 1.0)
	add_child(_header_label)

	_pointer_dot = MeshInstance3D.new()
	var sm := SphereMesh.new()
	sm.radius = 0.008
	sm.height = 0.016
	_pointer_dot.mesh = sm
	var pmat := StandardMaterial3D.new()
	pmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	pmat.albedo_color = Color(1.0, 0.72, 0.18)
	_pointer_dot.material_override = pmat
	_pointer_dot.visible = false
	add_child(_pointer_dot)
