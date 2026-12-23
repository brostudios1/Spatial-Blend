class_name SpatialArmatureManager
extends Node3D

## SpatialBlend v2 — Phase 4 Armature Gizmos, Pose Mode & Drop-to-Snap Bone Parenting.
##
## Prop-to-Bone Parenting Workflow:
##   1. Grab any 3D prop (hat, sword, glasses) and move it near any Armature bone (<0.28m)
##   2. Nearest candidate bone glows BLUE with a snap tether label
##   3. Tap Dominant `A` to lock the snap target (glows GREEN) or cycle candidate bones
##   4. Release Dominant Grip -> commits `parent_to_bone` (Ctrl+P -> Bone, Keep Transform)

signal command_requested(op: String, object_id: String, params: Dictionary)

const BONE_COLLISION_LAYER: int = 64
const SNAP_PROXIMITY_M: float = 0.28

# High-contrast Armature bone & joint selection palette
const JOINT_COLOR_UNSELECTED: Color = Color(0.48, 0.72, 0.84, 0.90) # Neutral slate/cyan
const JOINT_COLOR_HOVERED: Color = Color(1.0, 0.96, 0.72, 1.0)     # Bright white-gold
const JOINT_COLOR_SELECTED: Color = Color(1.0, 0.165, 0.102, 1.0)  # High-contrast crimson/red-orange (#FF2A1A)
const BONE_COLOR_SELECTED: Color = Color(1.0, 0.416, 0.0, 0.98)    # Saturated deep orange (#FF6A00)
const BONE_COLOR_PRIMARY_OBJ: Color = Color(1.0, 0.60, 0.0, 0.96)  # Bright active orange (#FF9900)
const BONE_COLOR_SECONDARY_OBJ: Color = Color(0.878, 0.310, 0.086, 0.96) # Secondary multi-select (#E04F16)

var _bone_nodes: Dictionary = {} # "armature::bone" -> Dictionary {area, mesh, mat, head, tail, arm, bone}
var _armature_state: Dictionary = {} # arm_id -> {mode, active_bone, selected_bones, selected_part, x_mirror}
var _snap_candidate_key: String = ""
var _snap_locked: bool = false
var _snap_label: Label3D = null
var active_armature_id: String = ""
var active_bone_name: String = ""
var active_bone_part: String = "body" # body | head | tail
var hovered_armature_id: String = ""
var hovered_bone_name: String = ""
var hovered_bone_part: String = ""
var in_front_always: bool = true


func _ready() -> void:
	_snap_label = Label3D.new()
	_snap_label.name = "BoneSnapLabel"
	_snap_label.pixel_size = 0.0014
	_snap_label.font_size = 22
	_snap_label.outline_size = 5
	_snap_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_snap_label.visible = false
	add_child(_snap_label)


func apply_armatures_state(armatures: Array) -> void:
	for k in _bone_nodes.keys():
		var info: Dictionary = _bone_nodes[k]
		var a: Node = info.get("area")
		if a != null and is_instance_valid(a):
			a.queue_free()
	_bone_nodes.clear()

	_armature_state.clear()
	var incoming_ids: Dictionary = {}
	for arm_v in armatures:
		if arm_v is Dictionary:
			var aid: String = str((arm_v as Dictionary).get("id", (arm_v as Dictionary).get("name", "")))
			if not aid.is_empty():
				incoming_ids[aid] = true

	if not active_armature_id.is_empty() and not incoming_ids.has(active_armature_id):
		active_armature_id = ""
		active_bone_name = ""
		active_bone_part = "body"
	if not hovered_armature_id.is_empty() and not incoming_ids.has(hovered_armature_id):
		hovered_armature_id = ""
		hovered_bone_name = ""
		hovered_bone_part = ""

	for arm in armatures:
		if not (arm is Dictionary):
			continue
		var arm_id: String = str(arm.get("id", arm.get("name", "")))
		var ab: String = str(arm.get("active_bone", ""))
		var sp: String = str(arm.get("selected_part", "body"))
		_armature_state[arm_id] = {
			"mode": str(arm.get("mode", "OBJECT")),
			"active_bone": ab,
			"selected_bones": arm.get("selected_bones", []),
			"selected_part": sp,
			"x_mirror": bool(arm.get("x_mirror", false)),
		}
		if arm_id == active_armature_id or active_armature_id.is_empty():
			active_armature_id = arm_id
			active_bone_name = ab
			active_bone_part = sp
		var bones: Array = arm.get("bones", []) if arm.get("bones") is Array else []
		for b in bones:
			if not (b is Dictionary):
				continue
			var bname: String = str(b.get("name", ""))
			var ha: Array = b.get("head", [0.0, 0.0, 0.0])
			var ta: Array = b.get("tail", [0.0, 0.1, 0.0])
			if ha.size() != 3 or ta.size() != 3:
				continue
			var head := Vector3(float(ha[0]), float(ha[1]), float(ha[2]))
			var tail := Vector3(float(ta[0]), float(ta[1]), float(ta[2]))
			_spawn_bone_gizmo(arm_id, bname, head, tail)

	if not active_armature_id.is_empty() and not active_bone_name.is_empty():
		if not _bone_nodes.has("%s::%s" % [active_armature_id, active_bone_name]):
			active_bone_name = ""
			active_bone_part = "body"
	if not hovered_armature_id.is_empty() and not hovered_bone_name.is_empty():
		if not _bone_nodes.has("%s::%s" % [hovered_armature_id, hovered_bone_name]):
			hovered_bone_name = ""
			hovered_bone_part = ""
	if not _snap_candidate_key.is_empty() and not _bone_nodes.has(_snap_candidate_key):
		clear_snap_highlight()


func set_active_bone(arm_id: String, bone_name: String, part: String = "body") -> void:
	active_armature_id = arm_id
	active_bone_name = bone_name
	active_bone_part = part


func clear_bone_selection(arm_id: String = "") -> void:
	if arm_id.is_empty() or arm_id == active_armature_id:
		active_bone_name = ""
		active_bone_part = "body"
	if not arm_id.is_empty() and _armature_state.has(arm_id):
		var st: Dictionary = _armature_state[arm_id]
		st["active_bone"] = ""
		st["selected_bones"] = []
		st["selected_part"] = "body"
		_armature_state[arm_id] = st


func set_hovered_bone(arm_id: String, bone_name: String, part: String) -> void:
	hovered_armature_id = arm_id
	hovered_bone_name = bone_name
	hovered_bone_part = part


func set_in_front_always(enabled: bool) -> void:
	in_front_always = enabled


func get_armature_state(arm_id: String) -> Dictionary:
	return _armature_state.get(arm_id, {}) as Dictionary


func is_armature_x_mirror(arm_id: String) -> bool:
	return bool((_armature_state.get(arm_id, {}) as Dictionary).get("x_mirror", false))


## Compute an orthonormal world_root-local basis aligned to the active bone's head->tail Y axis.
func get_active_bone_local_basis_wr(arm_id: String, fallback_basis: Basis = Basis.IDENTITY) -> Basis:
	if arm_id.is_empty():
		return fallback_basis
	var bname: String = active_bone_name if (arm_id == active_armature_id and not active_bone_name.is_empty()) else str((_armature_state.get(arm_id, {}) as Dictionary).get("active_bone", ""))
	if bname.is_empty():
		return fallback_basis
	var key: String = "%s::%s" % [arm_id, bname]
	if not _bone_nodes.has(key):
		return fallback_basis
	var info: Dictionary = _bone_nodes[key]
	var head: Vector3 = info.get("head", Vector3.ZERO) as Vector3
	var tail: Vector3 = info.get("tail", Vector3.UP) as Vector3
	var bone_y: Vector3 = tail - head
	if bone_y.length_squared() < 1e-8:
		return fallback_basis
	bone_y = bone_y.normalized()
	var ref_z: Vector3 = fallback_basis.z.normalized()
	if absf(bone_y.dot(ref_z)) > 0.96:
		ref_z = fallback_basis.x.normalized()
	var bone_x: Vector3 = bone_y.cross(ref_z).normalized()
	if bone_x.length_squared() < 1e-6:
		return fallback_basis
	var bone_z: Vector3 = bone_x.cross(bone_y).normalized()
	return Basis(bone_x, bone_y, bone_z).orthonormalized()


## Compute an orthonormal world-space basis aligned to the active bone's head->tail Y axis (for Pose Local gizmos).
func get_active_bone_world_basis(arm_id: String, fallback_basis: Basis = Basis.IDENTITY) -> Basis:
	var wr_rot: Basis = global_basis.orthonormalized()
	var fallback_wr: Basis = wr_rot.inverse() * fallback_basis.orthonormalized()
	var local_b: Basis = get_active_bone_local_basis_wr(arm_id, fallback_wr)
	return (wr_rot * local_b).orthonormalized()


func is_prop_near_bone() -> bool:
	return not _snap_candidate_key.is_empty()


func _bone_local_to_world(local_pos: Vector3) -> Vector3:
	if is_inside_tree():
		return to_global(local_pos)
	var xf: Transform3D = transform
	var p: Node = get_parent()
	while p != null:
		if p is Node3D:
			xf = (p as Node3D).transform * xf
		p = p.get_parent()
	return xf * local_pos


## Continuously update Drop-to-Snap highlight while the user holds a 3D prop with Dominant Grip.
func update_prop_snap_proximity(prop_world_pos: Vector3) -> bool:
	if _bone_nodes.is_empty():
		clear_snap_highlight()
		return false

	if _snap_locked and _bone_nodes.has(_snap_candidate_key):
		var locked_info: Dictionary = _bone_nodes[_snap_candidate_key]
		var mid_l_w: Vector3 = _bone_local_to_world((locked_info["head"] + locked_info["tail"]) * 0.5)
		if prop_world_pos.distance_to(mid_l_w) <= SNAP_PROXIMITY_M * 1.8:
			_refresh_bone_colors()
			return true
		_snap_locked = false

	var best_key: String = ""
	var best_d: float = SNAP_PROXIMITY_M
	for k in _bone_nodes.keys():
		var info: Dictionary = _bone_nodes[k]
		var mid_w: Vector3 = _bone_local_to_world((info["head"] + info["tail"]) * 0.5)
		var d: float = prop_world_pos.distance_to(mid_w)
		if d < best_d:
			best_d = d
			best_key = str(k)

	_snap_candidate_key = best_key
	if best_key.is_empty():
		_snap_locked = false
	_refresh_bone_colors()
	return not best_key.is_empty()


## Dominant `A` tap while holding a prop near an Armature locks (GREEN) or unlocks the snap target!
func toggle_lock_bone_snap() -> Dictionary:
	if _snap_candidate_key.is_empty() or not _bone_nodes.has(_snap_candidate_key):
		return {}
	_snap_locked = not _snap_locked
	_refresh_bone_colors()
	var info: Dictionary = _bone_nodes[_snap_candidate_key]
	return {"locked": _snap_locked, "armature": str(info["arm"]), "bone": str(info["bone"])}


## On Dominant Grip release: if locked (or close candidate), commit Blender `parent_to_bone`!
func commit_bone_snap_if_locked(prop_object_id: String) -> bool:
	if not _snap_locked or _snap_candidate_key.is_empty() or not _bone_nodes.has(_snap_candidate_key):
		clear_snap_highlight()
		return false
	var info: Dictionary = _bone_nodes[_snap_candidate_key]
	command_requested.emit("parent_to_bone", prop_object_id, {
		"armature_id": str(info["arm"]),
		"bone_name": str(info["bone"]),
	})
	clear_snap_highlight()
	return true


func clear_snap_highlight() -> void:
	_snap_candidate_key = ""
	_snap_locked = false
	if _snap_label != null:
		_snap_label.visible = false
	_refresh_bone_colors()


func _spawn_bone_gizmo(arm_id: String, bone_name: String, head: Vector3, tail: Vector3) -> void:
	var vec: Vector3 = tail - head
	var length: float = maxf(0.04, vec.length())
	var mid: Vector3 = (head + tail) * 0.5

	var area := Area3D.new()
	area.name = "Bone_%s_%s" % [arm_id, bone_name]
	area.collision_layer = BONE_COLLISION_LAYER
	area.collision_mask = 0
	area.position = mid
	area.set_meta(&"sb_bone_gizmo", true)
	area.set_meta(&"sb_armature_id", arm_id)
	area.set_meta(&"sb_bone_name", bone_name)

	if vec.length_squared() > 1e-8:
		var up_dir: Vector3 = vec.normalized()
		if absf(up_dir.dot(Vector3.UP)) < 0.99:
			area.basis = Basis.looking_at(up_dir, Vector3.UP) * Basis(Vector3.RIGHT, -PI * 0.5)

	var mi := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.008
	cyl.bottom_radius = 0.022
	cyl.height = length
	cyl.radial_segments = 6
	mi.mesh = cyl
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.86, 0.88, 0.94, 0.72)
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.no_depth_test = true
	mi.material_override = mat
	mi.visible = false # Octahedral bones are rendered cleanly by SpatialMeshBuilder; show this overlay only during prop-snap!
	area.add_child(mi)

	var cs := CollisionShape3D.new()
	var cap := CapsuleShape3D.new()
	cap.radius = 0.032
	cap.height = length + 0.04
	cs.shape = cap
	area.add_child(cs)
	add_child(area)

	_bone_nodes["%s::%s" % [arm_id, bone_name]] = {
		"area": area,
		"mesh": mi,
		"mat": mat,
		"head": head,
		"tail": tail,
		"arm": arm_id,
		"bone": bone_name,
	}


func _refresh_bone_colors() -> void:
	for k in _bone_nodes.keys():
		var info: Dictionary = _bone_nodes[k]
		var mat: StandardMaterial3D = info["mat"]
		var mi: MeshInstance3D = info["mesh"]
		if str(k) == _snap_candidate_key:
			mi.visible = true
			if _snap_locked:
				mat.albedo_color = Color(0.18, 0.98, 0.44, 0.96) # GREEN locked!
			else:
				mat.albedo_color = Color(0.24, 0.68, 1.0, 0.94) # BLUE candidate!
			if _snap_label != null:
				var mid: Vector3 = (info["head"] + info["tail"]) * 0.5
				_snap_label.position = mid + Vector3(0.0, 0.08, 0.0)
				_snap_label.text = ("LOCKED -> %s (Release Grip)" % str(info["bone"])) if _snap_locked else ("Snap: %s (Tap A to Lock)" % str(info["bone"]))
				_snap_label.modulate = Color(0.25, 1.0, 0.50) if _snap_locked else Color(0.40, 0.82, 1.0)
				_snap_label.visible = true
		else:
			mi.visible = false
			mat.albedo_color = Color(0.86, 0.88, 0.94, 0.72)
