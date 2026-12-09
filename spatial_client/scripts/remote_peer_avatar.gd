class_name RemotePeerAvatar
extends Node3D

## Lightweight procedural remote collaborator avatar rendered inside WorldRoot.
## Supports dynamic VR (2 hand gizmos + 2 pointer beams) vs Desktop (1 mouse
## beam + cursor tip), proportional avatar scaling [0.1, 10.0], and smooth
## exponential transform & pointer interpolation across network ticks.

const COLLISION_LAYER_FRUSTUM: int = 2
const MIN_AVATAR_SCALE: float = 0.1
const MAX_AVATAR_SCALE: float = 10.0
const SMOOTH_SPEED: float = 18.0
const BASE_RAY_RADIUS: float = 0.0042
const INTERACT_RAY_RADIUS: float = 0.0068

var peer_id: String = ""
var display_name: String = "Peer"
var is_host: bool = false
var mode: String = "DESKTOP" # "VR" | "DESKTOP"
var tool_name: String = "select"
var color: Color = Color(0.3, 0.8, 1.0)
var avatar_scale: float = 1.0
var target_avatar_scale: float = 1.0

var head_pivot: Node3D = null
var head_scale_root: Node3D = null
var head_mesh: MeshInstance3D = null
var visor_mesh: MeshInstance3D = null
var left_eye_mesh: MeshInstance3D = null
var right_eye_mesh: MeshInstance3D = null
var click_body: StaticBody3D = null
var click_shape: CollisionShape3D = null
var badge: Label3D = null

var primary_hand: MeshInstance3D = null
var primary_ray: MeshInstance3D = null
var primary_tip: MeshInstance3D = null

var secondary_hand: MeshInstance3D = null
var secondary_ray: MeshInstance3D = null
var secondary_tip: MeshInstance3D = null

var target_head_pos: Vector3 = Vector3(0.0, 1.6, 2.5)
var target_head_rot: Quaternion = Quaternion.IDENTITY
var has_pose: bool = false

var _pri_active: bool = false
var _pri_interacting: bool = false
var _pri_target_origin: Vector3 = Vector3.ZERO
var _pri_target_end: Vector3 = Vector3.ZERO
var _pri_cur_origin: Vector3 = Vector3.ZERO
var _pri_cur_end: Vector3 = Vector3.ZERO

var _sec_active: bool = false
var _sec_interacting: bool = false
var _sec_target_origin: Vector3 = Vector3.ZERO
var _sec_target_end: Vector3 = Vector3.ZERO
var _sec_cur_origin: Vector3 = Vector3.ZERO
var _sec_cur_end: Vector3 = Vector3.ZERO

var _ui_hidden: bool = false
var _built: bool = false

var _head_mat: StandardMaterial3D = null
var _eye_mat: StandardMaterial3D = null
var _hand_mat: StandardMaterial3D = null
var _tip_mat: StandardMaterial3D = null
var _pri_ray_mat: StandardMaterial3D = null
var _sec_ray_mat: StandardMaterial3D = null


static func clamp_scale(val: float) -> float:
	if is_nan(val) or is_inf(val):
		return 1.0
	return clampf(val, MIN_AVATAR_SCALE, MAX_AVATAR_SCALE)


static func normalize_mode(raw_mode: String) -> String:
	return "VR" if raw_mode.strip_edges().to_upper() == "VR" else "DESKTOP"


static func sanitize_name(raw_name: String, fallback: String = "Peer") -> String:
	var trimmed: String = raw_name.strip_edges().substr(0, 24).strip_edges()
	return fallback if trimmed.is_empty() else trimmed


func setup(pid: String, peer_info: Dictionary = {}) -> void:
	peer_id = pid
	name = "Peer_%s" % pid.validate_node_name()
	if not _built:
		_build_visuals()
		_built = true
	if not peer_info.is_empty():
		apply_peer_info(peer_info)
	else:
		_refresh_appearance()


func _build_visuals() -> void:
	head_pivot = Node3D.new()
	head_pivot.name = "HeadPivot"
	head_pivot.visible = false
	add_child(head_pivot)

	head_scale_root = Node3D.new()
	head_scale_root.name = "HeadScaleRoot"
	head_pivot.add_child(head_scale_root)

	# Stylized floating oval/pill head
	var cap := CapsuleMesh.new()
	cap.radius = 0.105
	cap.height = 0.28
	cap.radial_segments = 16
	cap.rings = 6
	head_mesh = MeshInstance3D.new()
	head_mesh.name = "HeadMesh"
	head_mesh.mesh = cap
	head_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_head_mat = StandardMaterial3D.new()
	_head_mat.roughness = 0.35
	_head_mat.metallic = 0.08
	head_mesh.material_override = _head_mat
	head_scale_root.add_child(head_mesh)

	# Forward-facing visor + subtle glowing eye indicators along -Z
	var visor_box := BoxMesh.new()
	visor_box.size = Vector3(0.145, 0.046, 0.036)
	visor_mesh = MeshInstance3D.new()
	visor_mesh.name = "VisorMesh"
	visor_mesh.mesh = visor_box
	visor_mesh.position = Vector3(0.0, 0.022, -0.095)
	visor_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var visor_mat := StandardMaterial3D.new()
	visor_mat.albedo_color = Color(0.06, 0.08, 0.12, 1.0)
	visor_mat.roughness = 0.18
	visor_mat.metallic = 0.4
	visor_mesh.material_override = visor_mat
	head_scale_root.add_child(visor_mesh)

	var eye_sph := SphereMesh.new()
	eye_sph.radius = 0.013
	eye_sph.height = 0.026
	eye_sph.radial_segments = 10
	eye_sph.rings = 6
	_eye_mat = StandardMaterial3D.new()
	_eye_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_hand_mat = StandardMaterial3D.new()
	_hand_mat.roughness = 0.32
	_tip_mat = StandardMaterial3D.new()
	_tip_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_tip_mat.no_depth_test = true
	_pri_ray_mat = StandardMaterial3D.new()
	_pri_ray_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_pri_ray_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_sec_ray_mat = StandardMaterial3D.new()
	_sec_ray_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_sec_ray_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA

	left_eye_mesh = MeshInstance3D.new()
	left_eye_mesh.name = "LeftEye"
	left_eye_mesh.mesh = eye_sph
	left_eye_mesh.position = Vector3(-0.036, 0.024, -0.114)
	left_eye_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	left_eye_mesh.material_override = _eye_mat
	head_scale_root.add_child(left_eye_mesh)

	right_eye_mesh = MeshInstance3D.new()
	right_eye_mesh.name = "RightEye"
	right_eye_mesh.mesh = eye_sph
	right_eye_mesh.position = Vector3(0.036, 0.024, -0.114)
	right_eye_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	right_eye_mesh.material_override = _eye_mat
	head_scale_root.add_child(right_eye_mesh)

	click_body = StaticBody3D.new()
	click_body.name = "HeadClickBody"
	click_body.collision_layer = COLLISION_LAYER_FRUSTUM
	click_body.collision_mask = 0
	click_body.set_meta(&"sb_peer_frustum_id", peer_id)
	head_scale_root.add_child(click_body)

	click_shape = CollisionShape3D.new()
	var sph_col := SphereShape3D.new()
	sph_col.radius = 0.17
	click_shape.shape = sph_col
	click_body.add_child(click_shape)

	badge = Label3D.new()
	badge.name = "PeerBadge"
	badge.position = Vector3(0.0, 0.24, 0.0)
	badge.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	badge.no_depth_test = true
	badge.font_size = 30
	badge.pixel_size = 0.0022
	badge.outline_size = 8
	badge.outline_modulate = Color(0.04, 0.05, 0.08, 0.92)
	head_pivot.add_child(badge)

	var pri: Dictionary = _create_pointer_nodes("Primary", _pri_ray_mat)
	primary_hand = pri["hand"]
	primary_ray = pri["ray"]
	primary_tip = pri["tip"]

	var sec: Dictionary = _create_pointer_nodes("Secondary", _sec_ray_mat)
	secondary_hand = sec["hand"]
	secondary_ray = sec["ray"]
	secondary_tip = sec["tip"]


func _create_pointer_nodes(prefix: String, ray_mat: StandardMaterial3D) -> Dictionary:
	var hand_box := BoxMesh.new()
	hand_box.size = Vector3(0.052, 0.036, 0.105)
	var hand := MeshInstance3D.new()
	hand.name = prefix + "Hand"
	hand.mesh = hand_box
	hand.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	hand.material_override = _hand_mat
	hand.visible = false
	add_child(hand)

	var cyl := CylinderMesh.new()
	cyl.top_radius = BASE_RAY_RADIUS
	cyl.bottom_radius = BASE_RAY_RADIUS
	cyl.height = 1.0
	cyl.radial_segments = 6
	cyl.rings = 1
	var ray := MeshInstance3D.new()
	ray.name = prefix + "Ray"
	ray.mesh = cyl
	ray.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	ray.material_override = ray_mat
	ray.visible = false
	add_child(ray)

	var tip_sph := SphereMesh.new()
	tip_sph.radius = 0.018
	tip_sph.height = 0.036
	tip_sph.radial_segments = 10
	tip_sph.rings = 6
	var tip := MeshInstance3D.new()
	tip.name = prefix + "Tip"
	tip.mesh = tip_sph
	tip.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	tip.material_override = _tip_mat
	tip.visible = false
	add_child(tip)

	return {"hand": hand, "ray": ray, "tip": tip}


func _process(delta: float) -> void:
	step_interpolation(delta)


func step_interpolation(delta: float) -> void:
	if not _built or head_pivot == null:
		return
	var w: float = clampf(1.0 - exp(-SMOOTH_SPEED * maxf(delta, 0.0)), 0.0, 1.0)
	avatar_scale = lerpf(avatar_scale, target_avatar_scale, w)
	_apply_scale_layout()

	if has_pose:
		head_pivot.position = head_pivot.position.lerp(target_head_pos, w)
		head_pivot.quaternion = head_pivot.quaternion.slerp(target_head_rot, w).normalized()

	var is_vr: bool = (mode == "VR")
	_pri_cur_origin = _pri_cur_origin.lerp(_pri_target_origin, w)
	_pri_cur_end = _pri_cur_end.lerp(_pri_target_end, w)
	_sec_cur_origin = _sec_cur_origin.lerp(_sec_target_origin, w)
	_sec_cur_end = _sec_cur_end.lerp(_sec_target_end, w)

	_update_pointer_nodes(
		primary_hand, primary_ray, primary_tip,
		_pri_active, is_vr and _pri_active, _pri_interacting,
		_pri_cur_origin, _pri_cur_end
	)
	_update_pointer_nodes(
		secondary_hand, secondary_ray, secondary_tip,
		is_vr and _sec_active, is_vr and _sec_active, _sec_interacting,
		_sec_cur_origin, _sec_cur_end
	)


func _update_pointer_nodes(
	hand: MeshInstance3D,
	ray: MeshInstance3D,
	tip: MeshInstance3D,
	show_beam: bool,
	show_hand: bool,
	interacting: bool,
	origin: Vector3,
	end_pt: Vector3
) -> void:
	if hand != null:
		hand.visible = show_hand
		if show_hand:
			hand.position = origin
			hand.scale = Vector3.ONE * avatar_scale
			var fwd: Vector3 = end_pt - origin
			if fwd.length_squared() > 0.0001:
				var dir: Vector3 = fwd.normalized()
				var up_v: Vector3 = Vector3.FORWARD if absf(dir.dot(Vector3.UP)) > 0.98 else Vector3.UP
				hand.basis = Basis.looking_at(dir, up_v)

	if tip != null:
		tip.visible = show_beam
		if show_beam:
			tip.position = end_pt
			var tip_mult: float = 1.45 if interacting else 1.0
			tip.scale = Vector3.ONE * avatar_scale * tip_mult

	if ray != null:
		var seg: Vector3 = end_pt - origin
		var seg_len: float = seg.length()
		ray.visible = show_beam and seg_len > 0.005
		if ray.visible:
			var dir: Vector3 = seg / seg_len
			var up_v: Vector3 = Vector3.FORWARD if absf(dir.dot(Vector3.UP)) > 0.98 else Vector3.UP
			var look_b: Basis = Basis.looking_at(dir, up_v)
			# CylinderMesh local Y aligns along the look ray (-Z of look_b) via X +90 deg.
			var ray_basis: Basis = look_b * Basis(Vector3.RIGHT, PI * 0.5)
			var thick_scale: float = avatar_scale * (1.6 if interacting else 1.0)
			ray.transform = Transform3D(
				ray_basis.scaled(Vector3(thick_scale, seg_len, thick_scale)),
				(origin + end_pt) * 0.5
			)
			_update_beam_color(ray, interacting)


func _update_beam_color(ray: MeshInstance3D, interacting: bool) -> void:
	var mat := ray.material_override as StandardMaterial3D
	if mat == null:
		return
	var col: Color = color.lightened(0.32) if interacting else color
	mat.albedo_color = Color(col.r, col.g, col.b, 0.88 if interacting else 0.55)


func _apply_scale_layout() -> void:
	if head_scale_root != null:
		head_scale_root.scale = Vector3.ONE * avatar_scale
	if badge != null:
		badge.position = Vector3(0.0, 0.24 * avatar_scale, 0.0)
		badge.pixel_size = clampf(0.0022 * avatar_scale, 0.0005, 0.016)


func apply_peer_info(peer_info: Dictionary) -> void:
	if peer_info.has("display_name") or peer_info.has("name"):
		display_name = sanitize_name(str(peer_info.get("display_name", peer_info.get("name", display_name))), display_name)
	if peer_info.has("is_host"):
		is_host = bool(peer_info.get("is_host", false))
	if peer_info.has("mode"):
		mode = normalize_mode(str(peer_info.get("mode", mode)))
	if peer_info.has("avatar_scale"):
		target_avatar_scale = clamp_scale(float(peer_info.get("avatar_scale", target_avatar_scale)))
		avatar_scale = target_avatar_scale
	if peer_info.has("tool"):
		tool_name = str(peer_info.get("tool", tool_name))
	color = Color.from_string(str(peer_info.get("color", "#4CC9F0")), color)
	_apply_scale_layout()
	_refresh_appearance()


func apply_presence(presence: Dictionary) -> void:
	if presence.has("display_name") or presence.has("name"):
		display_name = sanitize_name(str(presence.get("display_name", presence.get("name", display_name))), display_name)
	if presence.has("is_host"):
		is_host = bool(presence.get("is_host", is_host))
	if presence.has("color"):
		color = Color.from_string(str(presence.get("color", "#4CC9F0")), color)
	if presence.has("tool"):
		tool_name = str(presence.get("tool", tool_name))
	if presence.has("mode"):
		mode = normalize_mode(str(presence.get("mode", mode)))
	if presence.has("avatar_scale"):
		target_avatar_scale = clamp_scale(float(presence.get("avatar_scale", target_avatar_scale)))

	var head_var: Variant = presence.get("head_transform", presence.get("camera", null))
	if head_var is Dictionary:
		var hd: Dictionary = head_var
		var p_arr: Variant = hd.get("pos", null)
		if p_arr is Array and p_arr.size() == 3:
			target_head_pos = Vector3(float(p_arr[0]), float(p_arr[1]), float(p_arr[2]))
		var r_arr: Variant = hd.get("rot", null)
		if r_arr is Array and r_arr.size() == 4:
			target_head_rot = Quaternion(
				float(r_arr[0]), float(r_arr[1]), float(r_arr[2]), float(r_arr[3])
			).normalized()
		if not has_pose:
			head_pivot.position = target_head_pos
			head_pivot.quaternion = target_head_rot
			head_pivot.visible = true
			has_pose = true
			avatar_scale = target_avatar_scale
			_apply_scale_layout()

	var pri_var: Variant = presence.get("primary_pointer", null)
	if pri_var is Dictionary:
		var pd: Dictionary = pri_var
		_pri_active = bool(pd.get("active", false))
		_pri_interacting = bool(pd.get("is_interacting", false))
		var orig: Variant = pd.get("origin", null)
		if orig is Array and orig.size() == 3:
			_pri_target_origin = Vector3(float(orig[0]), float(orig[1]), float(orig[2]))
		var end_v: Variant = pd.get("end_point", null)
		if end_v is Array and end_v.size() == 3:
			_pri_target_end = Vector3(float(end_v[0]), float(end_v[1]), float(end_v[2]))
	else:
		var cur_var: Variant = presence.get("cursor", null)
		if cur_var is Dictionary:
			var cd: Dictionary = cur_var
			_pri_active = bool(cd.get("active", false))
			_pri_interacting = bool(cd.get("is_interacting", false))
			var ro: Variant = cd.get("ray_origin", null)
			if ro is Array and ro.size() == 3:
				_pri_target_origin = Vector3(float(ro[0]), float(ro[1]), float(ro[2]))
			var cp: Variant = cd.get("pos", null)
			if cp is Array and cp.size() == 3:
				_pri_target_end = Vector3(float(cp[0]), float(cp[1]), float(cp[2]))

	var sec_var: Variant = presence.get("secondary_pointer", null)
	if mode == "VR" and sec_var is Dictionary:
		var sd: Dictionary = sec_var
		_sec_active = bool(sd.get("active", false))
		_sec_interacting = bool(sd.get("is_interacting", false))
		var s_orig: Variant = sd.get("origin", null)
		if s_orig is Array and s_orig.size() == 3:
			_sec_target_origin = Vector3(float(s_orig[0]), float(s_orig[1]), float(s_orig[2]))
		var s_end: Variant = sd.get("end_point", null)
		if s_end is Array and s_end.size() == 3:
			_sec_target_end = Vector3(float(s_end[0]), float(s_end[1]), float(s_end[2]))
	else:
		_sec_active = false
		_sec_interacting = false

	_refresh_appearance()


func set_ui_hidden(hidden: bool) -> void:
	_ui_hidden = hidden
	visible = not hidden
	if click_body != null:
		click_body.collision_layer = COLLISION_LAYER_FRUSTUM if (not hidden) else 0
	if click_shape != null:
		click_shape.disabled = hidden


func get_head_world_transform() -> Transform3D:
	if head_pivot != null:
		return head_pivot.global_transform
	return global_transform


func _refresh_appearance() -> void:
	if not _built:
		return
	var host_tag: String = " [HOST]" if is_host else ""
	var mode_tag: String = "VR" if mode == "VR" else "PC"
	badge.text = "%s%s [%s] • %.2fx" % [display_name, host_tag, mode_tag, target_avatar_scale]
	badge.modulate = color

	if _head_mat != null:
		_head_mat.albedo_color = color
	if _eye_mat != null:
		_eye_mat.albedo_color = color.lightened(0.45)
	if _hand_mat != null:
		_hand_mat.albedo_color = color.lightened(0.15)
	if _tip_mat != null:
		_tip_mat.albedo_color = color.lightened(0.28)
	_update_beam_color(primary_ray, _pri_interacting)
	_update_beam_color(secondary_ray, _sec_interacting)
