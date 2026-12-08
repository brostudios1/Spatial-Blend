class_name PeerPresenceManager
extends Node3D

## Cursor-Only Collaborator Presence (No Avatars).
## Renders every remote peer using three lightweight, color-coded primitives:
##   1. Clickable wireframe camera frustum (click/trigger to snap view to peer)
##   2. Blender-style 3D crosshair cursor + laser ray
##   3. Floating "Name • Active Tool" billboard badge
##
## Lives inside WorldRoot so peer coordinates stay anchored to the sculpture
## even while a VR user two-hand scales or rotates WorldRoot locally.

const COLLISION_LAYER_FRUSTUM: int = 2
const SMOOTH_SPEED: float = 18.0

class RemotePeerVisual:
	var peer_id: String
	var display_name: String
	var tool_name: String = "select"
	var mode: String = "desktop"
	var color: Color = Color(0.3, 0.8, 1.0)

	var root: Node3D
	var frustum_pivot: Node3D
	var frustum_mesh: MeshInstance3D
	var frustum_body: StaticBody3D
	var badge: Label3D

	var cursor_root: Node3D
	var cursor_mesh: MeshInstance3D
	var ray_mesh: MeshInstance3D
	var ray_immediate: ImmediateMesh

	var target_cam_pos: Vector3 = Vector3(0.0, 1.6, 2.5)
	var target_cam_rot: Quaternion = Quaternion.IDENTITY
	var target_cursor_pos: Vector3 = Vector3.ZERO
	var target_ray_origin: Vector3 = Vector3(0.0, 1.4, 2.2)
	var cursor_active: bool = false
	var has_pose: bool = false

var _peers: Dictionary = {} # peer_id (String) -> RemotePeerVisual
var _hidden_peers: Dictionary = {} # peer_id (String) -> true


func _process(delta: float) -> void:
	var weight: float = 1.0 - exp(-SMOOTH_SPEED * delta)
	for pid in _peers.keys():
		var p: RemotePeerVisual = _peers[pid]
		if not p.has_pose:
			continue

		p.frustum_pivot.position = p.frustum_pivot.position.lerp(p.target_cam_pos, weight)
		p.frustum_pivot.quaternion = p.frustum_pivot.quaternion.slerp(p.target_cam_rot, weight).normalized()

		p.cursor_root.visible = p.cursor_active
		p.ray_mesh.visible = p.cursor_active
		if p.cursor_active:
			p.cursor_root.position = p.cursor_root.position.lerp(p.target_cursor_pos, weight)
			_update_ray_line(p.ray_immediate, p.target_ray_origin, p.cursor_root.position)


func upsert_peer_info(peer_info: Dictionary) -> void:
	var pid: String = str(peer_info.get("peer_id", ""))
	if pid.is_empty():
		return
	var role: String = str(peer_info.get("role", "client"))
	if role == "host":
		return

	var p: RemotePeerVisual = _get_or_create_peer(pid)
	p.display_name = str(peer_info.get("name", "Guest"))
	p.tool_name = str(peer_info.get("tool", "select"))
	p.color = Color.from_string(str(peer_info.get("color", "#4CC9F0")), p.color)
	_refresh_peer_appearance(p)


func update_presence(presence: Dictionary) -> void:
	var pid: String = str(presence.get("peer_id", ""))
	if pid.is_empty():
		return

	var p: RemotePeerVisual = _get_or_create_peer(pid)
	if presence.has("name"):
		p.display_name = str(presence.get("name", p.display_name))
	if presence.has("color"):
		p.color = Color.from_string(str(presence.get("color", "#4CC9F0")), p.color)
	if presence.has("tool"):
		p.tool_name = str(presence.get("tool", p.tool_name))
	if presence.has("mode"):
		p.mode = str(presence.get("mode", p.mode))

	var cam_data: Variant = presence.get("camera", null)
	if cam_data is Dictionary:
		var pos_arr: Variant = cam_data.get("pos", null)
		if pos_arr is Array and pos_arr.size() == 3:
			p.target_cam_pos = Vector3(float(pos_arr[0]), float(pos_arr[1]), float(pos_arr[2]))
		var rot_arr: Variant = cam_data.get("rot", null)
		if rot_arr is Array and rot_arr.size() == 4:
			p.target_cam_rot = Quaternion(
				float(rot_arr[0]), float(rot_arr[1]), float(rot_arr[2]), float(rot_arr[3])
			).normalized()

		if not p.has_pose:
			p.frustum_pivot.position = p.target_cam_pos
			p.frustum_pivot.quaternion = p.target_cam_rot
			p.frustum_pivot.visible = true
			p.has_pose = true

	var cur_data: Variant = presence.get("cursor", null)
	if cur_data is Dictionary:
		p.cursor_active = bool(cur_data.get("active", false))
		var cpos: Variant = cur_data.get("pos", null)
		if cpos is Array and cpos.size() == 3:
			p.target_cursor_pos = Vector3(float(cpos[0]), float(cpos[1]), float(cpos[2]))
		var rorig: Variant = cur_data.get("ray_origin", null)
		if rorig is Array and rorig.size() == 3:
			p.target_ray_origin = Vector3(float(rorig[0]), float(rorig[1]), float(rorig[2]))

	_refresh_peer_appearance(p)


func remove_peer(peer_id: String) -> void:
	_hidden_peers.erase(peer_id)
	if not _peers.has(peer_id):
		return
	var p: RemotePeerVisual = _peers[peer_id]
	if is_instance_valid(p.root):
		p.root.queue_free()
	_peers.erase(peer_id)


func clear_all() -> void:
	_hidden_peers.clear()
	for pid in _peers.keys():
		var p: RemotePeerVisual = _peers[pid]
		if is_instance_valid(p.root):
			p.root.queue_free()
	_peers.clear()


func set_peer_ui_hidden(peer_id: String, hidden: bool) -> void:
	if peer_id.is_empty():
		return
	if hidden:
		_hidden_peers[peer_id] = true
	else:
		_hidden_peers.erase(peer_id)
	if _peers.has(peer_id):
		_apply_peer_visibility(_peers[peer_id])


func is_peer_ui_hidden(peer_id: String) -> bool:
	return _hidden_peers.has(peer_id)


func get_peer_list() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for pid in _peers.keys():
		var p: RemotePeerVisual = _peers[pid]
		if p == null:
			continue
		out.append({
			"peer_id": p.peer_id,
			"name": p.display_name,
			"mode": p.mode,
			"tool": p.tool_name,
			"color": "#" + p.color.to_html(false),
		})
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var an: String = str(a.get("name", "")).to_lower()
		var bn: String = str(b.get("name", "")).to_lower()
		if an == bn:
			return str(a.get("peer_id", "")) < str(b.get("peer_id", ""))
		return an < bn
	)
	return out


func _apply_peer_visibility(p: RemotePeerVisual) -> void:
	if p == null:
		return
	var vis: bool = not _hidden_peers.has(p.peer_id)
	if is_instance_valid(p.root):
		p.root.visible = vis
	if is_instance_valid(p.frustum_body):
		p.frustum_body.collision_layer = COLLISION_LAYER_FRUSTUM if vis else 0
		for ch in p.frustum_body.get_children():
			if ch is CollisionShape3D:
				(ch as CollisionShape3D).disabled = not vis


func has_peer(peer_id: String) -> bool:
	return _peers.has(peer_id)


func get_peer_count() -> int:
	return _peers.size()


func get_peer_name(peer_id: String) -> String:
	if _peers.has(peer_id):
		var p: RemotePeerVisual = _peers[peer_id]
		return p.display_name
	return "Peer"


func get_peer_camera_world_transform(peer_id: String) -> Transform3D:
	if _peers.has(peer_id):
		var p: RemotePeerVisual = _peers[peer_id]
		return p.frustum_pivot.global_transform
	return Transform3D.IDENTITY


# ---------------------------------------------------------------------------
# Procedural Geometric Primitives (Frustum, 3D Crosshair, Laser, Badge)
# ---------------------------------------------------------------------------

func _get_or_create_peer(peer_id: String) -> RemotePeerVisual:
	if _peers.has(peer_id):
		return _peers[peer_id]

	var p := RemotePeerVisual.new()
	p.peer_id = peer_id
	p.display_name = "Peer"

	p.root = Node3D.new()
	p.root.name = "Peer_%s" % peer_id.validate_node_name()
	add_child(p.root)

	# 1. Wireframe Camera Frustum + Clickable Collider
	p.frustum_pivot = Node3D.new()
	p.frustum_pivot.name = "CameraFrustum"
	p.frustum_pivot.visible = false
	p.root.add_child(p.frustum_pivot)

	p.frustum_mesh = MeshInstance3D.new()
	p.frustum_mesh.name = "FrustumWire"
	p.frustum_mesh.mesh = _build_frustum_wire_mesh()
	p.frustum_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.frustum_pivot.add_child(p.frustum_mesh)

	p.frustum_body = StaticBody3D.new()
	p.frustum_body.name = "FrustumClickBody"
	p.frustum_body.collision_layer = COLLISION_LAYER_FRUSTUM
	p.frustum_body.collision_mask = 0
	p.frustum_body.set_meta(&"sb_peer_frustum_id", peer_id)
	p.frustum_pivot.add_child(p.frustum_body)

	var col_shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(0.42, 0.30, 0.44)
	col_shape.shape = box
	col_shape.position = Vector3(0.0, 0.0, -0.22)
	p.frustum_body.add_child(col_shape)

	# 3. Floating "Name • Active Tool" Badge
	p.badge = Label3D.new()
	p.badge.name = "PeerBadge"
	p.badge.position = Vector3(0.0, 0.24, -0.10)
	p.badge.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	p.badge.no_depth_test = true
	p.badge.font_size = 30
	p.badge.pixel_size = 0.0024
	p.badge.outline_size = 8
	p.badge.outline_modulate = Color(0.04, 0.05, 0.08, 0.92)
	p.frustum_pivot.add_child(p.badge)

	# 2. Blender-Style 3D Crosshair Cursor + Laser Ray
	p.cursor_root = Node3D.new()
	p.cursor_root.name = "CursorCrosshair"
	p.cursor_root.visible = false
	p.root.add_child(p.cursor_root)

	p.cursor_mesh = MeshInstance3D.new()
	p.cursor_mesh.mesh = _build_crosshair_mesh()
	p.cursor_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.cursor_root.add_child(p.cursor_mesh)

	p.ray_immediate = ImmediateMesh.new()
	p.ray_mesh = MeshInstance3D.new()
	p.ray_mesh.name = "LaserRay"
	p.ray_mesh.mesh = p.ray_immediate
	p.ray_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.ray_mesh.visible = false
	p.root.add_child(p.ray_mesh)

	_peers[peer_id] = p
	_refresh_peer_appearance(p)
	_apply_peer_visibility(p)
	return p


func _refresh_peer_appearance(p: RemotePeerVisual) -> void:
	var mode_tag: String = "VR" if p.mode == "vr" else "PC"
	var pretty_tool: String = p.tool_name.capitalize()
	p.badge.text = "%s [%s] • %s" % [p.display_name, mode_tag, pretty_tool]
	p.badge.modulate = p.color

	var frustum_mat := StandardMaterial3D.new()
	frustum_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	frustum_mat.albedo_color = p.color
	p.frustum_mesh.material_override = frustum_mat

	var cursor_mat := StandardMaterial3D.new()
	cursor_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	cursor_mat.albedo_color = p.color.lightened(0.2)
	cursor_mat.no_depth_test = true
	p.cursor_mesh.material_override = cursor_mat

	var ray_mat := StandardMaterial3D.new()
	ray_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	ray_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	ray_mat.albedo_color = Color(p.color.r, p.color.g, p.color.b, 0.55)
	p.ray_mesh.material_override = ray_mat


func _build_frustum_wire_mesh() -> ArrayMesh:
	# Camera looks down -Z in Godot.
	var near_z: float = -0.05
	var far_z: float = -0.36
	var nw: float = 0.045
	var nh: float = 0.030
	var fw: float = 0.19
	var fh: float = 0.12

	var n_tl := Vector3(-nw, nh, near_z)
	var n_tr := Vector3(nw, nh, near_z)
	var n_br := Vector3(nw, -nh, near_z)
	var n_bl := Vector3(-nw, -nh, near_z)

	var f_tl := Vector3(-fw, fh, far_z)
	var f_tr := Vector3(fw, fh, far_z)
	var f_br := Vector3(fw, -fh, far_z)
	var f_bl := Vector3(-fw, -fh, far_z)

	# Up-orientation triangle fin above the far plane (classic Blender camera icon).
	var up_l := Vector3(-0.07, fh + 0.015, far_z)
	var up_r := Vector3(0.07, fh + 0.015, far_z)
	var up_tip := Vector3(0.0, fh + 0.075, far_z)

	var pts := PackedVector3Array([
		# Near rect
		n_tl, n_tr, n_tr, n_br, n_br, n_bl, n_bl, n_tl,
		# Far rect
		f_tl, f_tr, f_tr, f_br, f_br, f_bl, f_bl, f_tl,
		# Frustum rails
		n_tl, f_tl, n_tr, f_tr, n_br, f_br, n_bl, f_bl,
		# Origin rays to near rect
		Vector3.ZERO, n_tl, Vector3.ZERO, n_tr, Vector3.ZERO, n_br, Vector3.ZERO, n_bl,
		# Up fin
		up_l, up_r, up_r, up_tip, up_tip, up_l,
	])

	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = pts
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
	return mesh


func _build_crosshair_mesh() -> ArrayMesh:
	var arm: float = 0.065
	var ring_r: float = 0.038
	var segs: int = 16
	var pts := PackedVector3Array([
		Vector3(-arm, 0.0, 0.0), Vector3(arm, 0.0, 0.0),
		Vector3(0.0, -arm, 0.0), Vector3(0.0, arm, 0.0),
		Vector3(0.0, 0.0, -arm), Vector3(0.0, 0.0, arm),
	])
	for i in range(segs):
		var a0: float = (TAU * float(i)) / float(segs)
		var a1: float = (TAU * float(i + 1)) / float(segs)
		# XY ring + XZ ring for a clean 3D Blender-style reticle.
		pts.append(Vector3(cos(a0) * ring_r, sin(a0) * ring_r, 0.0))
		pts.append(Vector3(cos(a1) * ring_r, sin(a1) * ring_r, 0.0))
		pts.append(Vector3(cos(a0) * ring_r, 0.0, sin(a0) * ring_r))
		pts.append(Vector3(cos(a1) * ring_r, 0.0, sin(a1) * ring_r))

	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = pts
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
	return mesh


func _update_ray_line(imm: ImmediateMesh, from_pt: Vector3, to_pt: Vector3) -> void:
	imm.clear_surfaces()
	if from_pt.distance_squared_to(to_pt) < 0.0001:
		return
	imm.surface_begin(Mesh.PRIMITIVE_LINES)
	imm.surface_add_vertex(from_pt)
	imm.surface_add_vertex(to_pt)
	imm.surface_end()
