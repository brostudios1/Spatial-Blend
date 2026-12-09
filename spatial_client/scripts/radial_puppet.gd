class_name RadialPuppet
extends Node3D

## SpatialBlend v2 — 3D Continuous Radial Puppet Dial (F9 Adjust Last Operation / Shape Key Scrub).

signal parameter_adjusted(param_name: String, value: float)

var _puppet_root: Node3D = null
var _puppet_dial_mesh: MeshInstance3D = null
var _puppet_needle: MeshInstance3D = null
var _puppet_grad_tex: GradientTexture2D = null
var _puppet_label: Label3D = null
var _puppet_last_op: String = "extrude"
var _puppet_param_name: String = "amount"
var _puppet_value: float = 0.25
var _puppet_min: float = 0.01
var _puppet_max: float = 1.50
var _puppet_open_xform: Transform3D = Transform3D.IDENTITY


func _ready() -> void:
	name = "RadialPuppet"
	_build_puppet_3d()


func is_open() -> bool:
	return _puppet_root != null and _puppet_root.visible


func set_last_op_meta(op_name: String, param_name: String, current_val: float, min_val: float, max_val: float) -> void:
	_puppet_last_op = op_name
	_puppet_param_name = param_name
	_puppet_value = current_val
	_puppet_min = min_val
	_puppet_max = max_val
	_refresh_visual()


func open_puppet(anchor_xform: Transform3D, camera_pos: Vector3 = Vector3.ZERO) -> void:
	if _puppet_root == null:
		return
	var dial_basis: Basis = anchor_xform.basis.orthonormalized()
	if camera_pos != Vector3.ZERO and camera_pos.distance_to(anchor_xform.origin) > 0.05:
		var look_dir: Vector3 = (camera_pos - anchor_xform.origin).normalized()
		var z_axis: Vector3 = look_dir
		var up_ref: Vector3 = Vector3.UP if absf(z_axis.dot(Vector3.UP)) < 0.96 else Vector3.RIGHT
		var x_axis: Vector3 = up_ref.cross(z_axis).normalized()
		var y_axis: Vector3 = z_axis.cross(x_axis).normalized()
		dial_basis = Basis(x_axis, y_axis, z_axis)
	_puppet_open_xform = Transform3D(dial_basis, anchor_xform.origin)
	_puppet_root.global_transform = _puppet_open_xform
	_puppet_root.visible = true
	_refresh_visual()


func update_hand(cur_xform: Transform3D, stick: Vector2 = Vector2.ZERO) -> float:
	if not is_open():
		return -1.0
	var local_rel: Vector3 = _puppet_open_xform.affine_inverse() * cur_xform.origin
	var aim_2d := Vector2(local_rel.x, local_rel.y)
	var active: bool = false
	if aim_2d.length() > 0.032:
		active = true
	elif stick.length() > 0.25:
		aim_2d = Vector2(stick.x, stick.y) * 0.10
		active = true
	if not active:
		return -1.0

	var ang: float = atan2(aim_2d.x, aim_2d.y)
	if ang < 0.0:
		ang += TAU
	var norm: float = clampf(ang / TAU, 0.0, 1.0)
	_puppet_value = lerpf(_puppet_min, _puppet_max, norm)
	if _puppet_needle != null:
		_puppet_needle.visible = true
		_puppet_needle.position = Vector3(sin(ang) * 0.10, cos(ang) * 0.10, 0.014)
	_refresh_visual()
	parameter_adjusted.emit(_puppet_param_name, _puppet_value)
	return norm


func scrub_stick(stick: Vector2) -> void:
	if not is_open():
		return
	if stick.length() < 0.28:
		return
	var ang: float = atan2(stick.x, stick.y)
	if ang < 0.0:
		ang += TAU
	var norm: float = clampf(ang / TAU, 0.0, 1.0)
	_puppet_value = lerpf(_puppet_min, _puppet_max, norm)
	if _puppet_needle != null:
		_puppet_needle.visible = true
		_puppet_needle.position = Vector3(sin(ang) * 0.10, cos(ang) * 0.10, 0.014)
	_refresh_visual()


func close_puppet(_is_flick: bool = false, stick: Vector2 = Vector2.ZERO) -> void:
	if stick.length() > 0.45:
		scrub_stick(stick)
	if _puppet_root != null:
		_puppet_root.visible = false
	if _puppet_needle != null:
		_puppet_needle.visible = false
	parameter_adjusted.emit(_puppet_param_name, _puppet_value)


func _build_puppet_3d() -> void:
	_puppet_root = Node3D.new()
	_puppet_root.name = "RadialPuppetRoot"
	_puppet_root.visible = false
	add_child(_puppet_root)

	_puppet_grad_tex = GradientTexture2D.new()
	_puppet_grad_tex.width = 256
	_puppet_grad_tex.height = 256
	_puppet_grad_tex.fill = GradientTexture2D.FILL_CONIC
	_puppet_grad_tex.fill_from = Vector2(0.5, 0.5)
	_puppet_grad_tex.fill_to = Vector2(0.5, 0.0)
	var grad := Gradient.new()
	grad.colors = PackedColorArray([Color(0.18, 0.88, 1.0, 0.94), Color(0.18, 0.88, 1.0, 0.94), Color(0.08, 0.11, 0.18, 0.84), Color(0.08, 0.11, 0.18, 0.84)])
	grad.offsets = PackedFloat32Array([0.0, 0.25, 0.26, 1.0])
	_puppet_grad_tex.gradient = grad

	_puppet_dial_mesh = MeshInstance3D.new()
	var qm := QuadMesh.new()
	qm.size = Vector2(0.24, 0.24)
	_puppet_dial_mesh.mesh = qm
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.albedo_texture = _puppet_grad_tex
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.no_depth_test = true
	mat.render_priority = 115
	_puppet_dial_mesh.material_override = mat
	_puppet_root.add_child(_puppet_dial_mesh)

	_puppet_needle = MeshInstance3D.new()
	var nsph := SphereMesh.new()
	nsph.radius = 0.012
	nsph.height = 0.024
	_puppet_needle.mesh = nsph
	var nmat := StandardMaterial3D.new()
	nmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	nmat.albedo_color = Color(1.0, 0.88, 0.22)
	nmat.no_depth_test = true
	nmat.render_priority = 122
	_puppet_needle.material_override = nmat
	_puppet_needle.visible = false
	_puppet_root.add_child(_puppet_needle)

	_puppet_label = Label3D.new()
	_puppet_label.pixel_size = 0.0011
	_puppet_label.font_size = 24
	_puppet_label.outline_size = 6
	_puppet_label.position = Vector3(0.0, 0.0, 0.012)
	_puppet_label.modulate = Color(0.95, 0.98, 1.0)
	_puppet_label.no_depth_test = true
	_puppet_label.render_priority = 124
	_puppet_root.add_child(_puppet_label)


func _refresh_visual() -> void:
	if _puppet_grad_tex == null or _puppet_label == null:
		return
	var norm: float = clampf((_puppet_value - _puppet_min) / maxf(0.0001, _puppet_max - _puppet_min), 0.02, 0.98)
	_puppet_grad_tex.gradient.offsets = PackedFloat32Array([0.0, norm, minf(0.99, norm + 0.01), 1.0])
	_puppet_label.text = "F9 %s\n%s: %.2f\n(Flick Hand & Release)" % [_puppet_last_op.to_upper(), _puppet_param_name, _puppet_value]
