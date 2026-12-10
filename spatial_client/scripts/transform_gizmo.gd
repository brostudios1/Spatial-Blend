class_name SpatialTransformGizmo
extends Node3D

## SpatialBlend v2 — Unified VR & Flatscreen 3D Transform Gizmos (Move / Rotate / Scale).
##
## Features:
##   - Identical, unmistakable grab grammar across Move [G], Rotate [R], and Scale [S]:
##       * Center "Free Modify" Circle (orb + halo ring):
##           - Move: free 3D translation following controller
##           - Rotate: free 3D orientation following controller rotation
##           - Scale: uniform XYZ scaling
##       * X / Y / Z Axis Handles (Red=X, Green=Y, Blue=Z):
##           - Move: bold axis arrows extending cleanly past the mesh AABB
##           - Rotate: ONE bold single ring per axis (hollow center -> zero overlap with Free orb!)
##           - Scale: bold axis shafts with chunky cube tips locked strictly to X, Y, or Z
##   - Analytical Geometric Ray-Handle Picker (`pick_handle_by_ray`):
##       * Generous magnetic hit tubes on Move/Scale shafts, hollow ring perimeters on Rotate,
##         and center Free sphere — 100% immune to thin-box ray misses or overlapping solid discs!
##   - Adaptive Auto-Sizing so handles ALWAYS protrude cleanly outside the selected mesh!
##   - Unmistakable visual hover/active-axis glow (`1.16x` scale + gold rim + live axis badge)
##   - Object Bounding-Box corner handles, Edit Pull-Normal Extrude arrow, Live Metric Badge,
##     Symmetry Mirror Planes & 3D Tape Measure.

signal handle_transform_delta(mode: String, axis: Vector3, delta_val: float, snapped: bool)
signal angle_snap_tick(degrees: float)

const GIZMO_COLLISION_LAYER: int = 32
const FREE_RADIUS: float = 0.0475
const AXIS_START: float = 0.0675
const AXIS_LENGTH: float = 0.22
const AXIS_END: float = AXIS_START + AXIS_LENGTH
const ROTATE_RING_RADIUS: float = 0.22
const INNER_RING_RADIUS: float = 0.12
const OUTER_RING_RADIUS: float = 0.22
const IDLE_OPACITY_MULT: float = 0.30

var mode: String = "move" # move | rotate | scale
var orientation: String = "global" # global | local | normal | cursor
var pivot_mode: String = "median" # median | individual | cursor
var cursor_3d_pos: Vector3 = Vector3.ZERO
var snap_enabled: bool = false
var snap_grid_step: float = 0.125
var angle_snap_step_deg: float = 15.0

var _target_node: Node3D = null
var _target_object_id: String = ""
var _mesh_builder: SpatialMeshBuilder = null
var _topo_overlay: EditTopologyOverlay = null
var _armature_mgr: SpatialArmatureManager = null
var _handles_enabled_for_tool: bool = false
var _handles_root: Node3D = null
var _free_group: Node3D = null
var _free_orb: MeshInstance3D = null
var _free_halo: MeshInstance3D = null
var _free_orb_mat: StandardMaterial3D = null
var _free_halo_mat: StandardMaterial3D = null
var _move_group: Node3D = null
var _rotate_group: Node3D = null
var _scale_group: Node3D = null
var _pull_normal_area: Area3D = null
var _bbox_root: Node3D = null
var _bbox_corners: Array[Node3D] = []
var _bbox_arm_len_current: float = 0.06
var _live_metric_label: Label3D = null
var _hover_hint_label: Label3D = null
var _context_mode: String = "object"
var _cursor_mesh: MeshInstance3D = null
var _gizmo_scale: float = 1.0

# Handle lookup for instant hover & active-axis highlight:
# key = "move:x", "rotate:y", "scale:z", etc. -> {node: Node3D, mats: Array[StandardMaterial3D], base_col: Color}
var _handle_visuals: Dictionary = {}
var _hovered_axis_id: String = ""
var _locked_axis_id: String = ""

# Symmetry Mirror Planes (X / Y / Z)
var _mirror_planes: Dictionary = {}
var symmetry_x: bool = false
var symmetry_y: bool = false
var symmetry_z: bool = false

# 3D Tape Measure
var _measure_root: Node3D = null
var _measure_line: MeshInstance3D = null
var _measure_label: Label3D = null
var _measure_a: Vector3 = Vector3.ZERO
var _measure_b: Vector3 = Vector3.ZERO
var _measure_active: bool = false

# Cumulative angle snapping state
var _last_snapped_step: int = 0
var _single_shot_preview_active: bool = false


func _ready() -> void:
	_build_handles()
	_build_3d_cursor()
	_build_symmetry_planes()
	_build_tape_measure()
	_build_mode_affordances()
	visible = false
	_sync_handle_colliders()


func set_context_mode(ctx_mode: String) -> void:
	_context_mode = ctx_mode.to_lower().strip_edges()
	_refresh_mode_affordances()


func set_live_metric_badge(text: String, world_pos: Vector3, active: bool) -> void:
	if _live_metric_label == null:
		return
	_live_metric_label.visible = active and not text.is_empty()
	if _live_metric_label.visible:
		_live_metric_label.global_position = world_pos + Vector3(0.0, 0.095, 0.0)
		_live_metric_label.text = text


## Transient visual preview for single-shot radial modal ops (Extrude / Inset / Bevel).
func set_single_shot_preview(
	active: bool,
	pivot_world: Vector3 = Vector3.ZERO,
	pull_dir: Vector3 = Vector3.UP,
	distance: float = 0.0,
	badge_text: String = "",
	hand_pos: Vector3 = Vector3.ZERO
) -> void:
	_single_shot_preview_active = active
	if _pull_normal_area != null:
		_pull_normal_area.visible = active
		_set_group_colliders(_pull_normal_area, false)
		if active:
			_pull_normal_area.global_position = pivot_world
			var dir_n: Vector3 = pull_dir.normalized() if pull_dir.length_squared() > 1e-6 else Vector3.UP
			var ref_x: Vector3 = Vector3.RIGHT if absf(dir_n.dot(Vector3.RIGHT)) < 0.92 else Vector3.BACK
			var bz: Vector3 = ref_x.cross(dir_n).normalized()
			var bx: Vector3 = dir_n.cross(bz).normalized()
			var sy: float = clampf(0.45 + absf(distance) * 2.2, 0.45, 2.8)
			_pull_normal_area.global_basis = Basis(bx, dir_n * (1.0 if distance >= 0.0 else -1.0) * sy, bz)
	set_live_metric_badge(badge_text, hand_pos, active)


func bind_pivot_sources(mesh_builder: SpatialMeshBuilder, topo_overlay: EditTopologyOverlay, armature_mgr: SpatialArmatureManager = null) -> void:
	_mesh_builder = mesh_builder
	_topo_overlay = topo_overlay
	_armature_mgr = armature_mgr


func _resolve_selection_pivot_world() -> Vector3:
	if pivot_mode == "cursor":
		return cursor_3d_pos
	if _mesh_builder != null and not _target_object_id.is_empty():
		var ometa: Dictionary = _mesh_builder.get_object_meta(_target_object_id)
		if str(ometa.get("obj_type", "")).to_upper() == "ARMATURE" and (_context_mode == "edit" or _context_mode == "pose"):
			var bname: String = _armature_mgr.active_bone_name if (_armature_mgr != null and not _armature_mgr.active_bone_name.is_empty()) else str(ometa.get("active_bone", ""))
			var bpart: String = "head" if _context_mode == "pose" else (_armature_mgr.active_bone_part if _armature_mgr != null else str(ometa.get("selected_part", "body")))
			if not bname.is_empty():
				var bres: Dictionary = _mesh_builder.get_armature_bone_pivot_world(_target_object_id, bname, bpart)
				if bool(bres.get("valid", false)):
					return bres.get("pos", _target_node.global_position) as Vector3
		var smode: String = _mesh_builder.get_selection_mode()
		if smode != "object":
			if _mesh_builder.get_subobject_selection_count() > 0:
				return _mesh_builder.get_selection_pivot_world()
			if _topo_overlay != null:
				var sbtp_res: Dictionary = _topo_overlay.get_selection_centroid_world(_target_object_id, smode)
				if bool(sbtp_res.get("valid", false)):
					return sbtp_res.get("pos", _target_node.global_position) as Vector3
		# Multi-object Object Mode selection: center gizmo at the median centroid of all selected objects!
		var sel_ids: Array[String] = _mesh_builder.get_selected_object_ids()
		if sel_ids.size() > 1 and pivot_mode == "median":
			var accum := Vector3.ZERO
			var cnt: int = 0
			for sid in sel_ids:
				var saabb: AABB = _mesh_builder.get_object_aabb_world(sid)
				if saabb.size.length_squared() > 1e-6:
					accum += saabb.get_center()
					cnt += 1
				else:
					var sn: Node3D = _mesh_builder.get_object_node(sid)
					if sn != null:
						accum += sn.global_position
						cnt += 1
			if cnt > 0:
				return accum / float(cnt)
		var aabb: AABB = _mesh_builder.get_object_aabb_world(_target_object_id)
		if aabb.size.length_squared() > 1e-6:
			return aabb.get_center()
	return _target_node.global_position


## Resolve authoritative World or Local orthonormal basis shared cleanly by Move, Rotate, and Scale.
## NEVER billboards toward the HMD / camera!
func resolve_gizmo_basis() -> Basis:
	var parent_n: Node3D = get_parent() as Node3D
	var world_basis: Basis = parent_n.global_basis.orthonormalized() if parent_n != null else Basis.IDENTITY
	var has_target: bool = _target_node != null and is_instance_valid(_target_node)
	var use_local_basis: bool = has_target and (
		orientation == "local"
		or orientation == "normal"
	)
	if not use_local_basis:
		return world_basis
	var target_b: Basis = _target_node.global_basis.orthonormalized()
	if _context_mode == "pose" and _armature_mgr != null and not _target_object_id.is_empty():
		return _armature_mgr.get_active_bone_world_basis(_target_object_id, target_b)
	return target_b


## Project a world/gizmo-axis scale factor into an object's local XYZ scale axes (shear-free diagonal of R^T * S * R).
static func project_axis_scale_to_local(obj_rot_wr: Quaternion, axis_wr: Vector3, scale_factor: float) -> Vector3:
	if axis_wr.length_squared() < 1e-6:
		return Vector3(scale_factor, scale_factor, scale_factor)
	var d: Vector3 = obj_rot_wr.normalized().inverse() * axis_wr.normalized()
	var dm: float = scale_factor - 1.0
	return Vector3(
		clampf(1.0 + dm * d.x * d.x, 0.05, 20.0),
		clampf(1.0 + dm * d.y * d.y, 0.05, 20.0),
		clampf(1.0 + dm * d.z * d.z, 0.05, 20.0)
	)


func update_transform() -> void:
	if _target_node == null or not is_instance_valid(_target_node):
		return
	global_position = _resolve_selection_pivot_world()
	global_basis = resolve_gizmo_basis()
	_gizmo_scale = _compute_adaptive_gizmo_scale()
	if _handles_root != null:
		_handles_root.scale = Vector3.ONE * _gizmo_scale
	# Prevent center Free Modify circle from occluding small Armature bone joints or Edit vertices!
	var precision_target: bool = _is_precision_sub_target()
	if _free_group != null:
		_free_group.scale = Vector3.ONE * (0.56 if precision_target else 0.88)
	if _free_orb != null:
		_free_orb.visible = not precision_target
	# Keep center Free Modify halo strictly locked to gizmo basis (ZERO camera look_at billboarding!).
	if _free_halo != null:
		_free_halo.basis = Basis.IDENTITY


func _compute_adaptive_gizmo_scale() -> float:
	var target_r: float = 0.45
	if _mesh_builder != null and not _target_object_id.is_empty():
		var smode: String = _mesh_builder.get_selection_mode()
		if smode == "object":
			var aabb: AABB = _mesh_builder.get_object_aabb_world(_target_object_id)
			if aabb.size.length_squared() > 1e-6:
				target_r = maxf(target_r, aabb.size.length() * 0.42)
		else:
			target_r = 0.55
	# Ensure handles always protrude cleanly outside the mesh bounds without oversizing on large scales!
	return clampf(target_r / AXIS_END * 1.15, 0.65, 1.35)


func _is_precision_sub_target() -> bool:
	if _mesh_builder == null or _target_object_id.is_empty():
		return false
	var ometa: Dictionary = _mesh_builder.get_object_meta(_target_object_id)
	if str(ometa.get("obj_type", "")).to_upper() == "ARMATURE" and (_context_mode == "edit" or _context_mode == "pose"):
		return true
	var smode: String = _mesh_builder.get_selection_mode()
	return smode in ["vertex", "edge"]


func _has_active_selection_for_gizmo() -> bool:
	if _target_node == null or not is_instance_valid(_target_node) or _target_object_id.is_empty():
		return false
	if _mesh_builder == null:
		return true
	var ometa: Dictionary = _mesh_builder.get_object_meta(_target_object_id)
	if str(ometa.get("obj_type", "")).to_upper() == "ARMATURE" and (_context_mode == "edit" or _context_mode == "pose"):
		if _armature_mgr != null and _armature_mgr.active_armature_id == _target_object_id:
			return not _armature_mgr.active_bone_name.is_empty()
		return not str(ometa.get("active_bone", "")).is_empty()
	var smode: String = _mesh_builder.get_selection_mode()
	if smode == "object":
		return true
	if _mesh_builder.get_subobject_selection_count() > 0:
		return true
	if _topo_overlay != null and _topo_overlay.get_selected_count(_target_object_id, smode) > 0:
		return true
	return false


func _process(_delta: float) -> void:
	var should_show: bool = _handles_enabled_for_tool and _has_active_selection_for_gizmo()
	if should_show:
		if not visible:
			visible = true
			_sync_handle_colliders()
		update_transform()
	elif visible:
		visible = false
		_hovered_axis_id = ""
		_sync_handle_colliders()
	_refresh_mode_affordances()


func attach_to(target: Node3D, object_id: String = "") -> void:
	_target_node = target
	_target_object_id = object_id if not object_id.is_empty() else (
		_mesh_builder.get_selected_object_id() if (_mesh_builder != null and target != null) else ""
	)
	var should_show: bool = _handles_enabled_for_tool and target != null and is_instance_valid(target)
	visible = should_show
	if should_show:
		update_transform()
	_sync_handle_colliders()


func set_handles_enabled(enabled: bool) -> void:
	_handles_enabled_for_tool = enabled
	if not enabled:
		_hovered_axis_id = ""
		_locked_axis_id = ""
	var should_show: bool = _handles_enabled_for_tool and _target_node != null and is_instance_valid(_target_node)
	visible = should_show
	if should_show:
		update_transform()
	_sync_handle_colliders()
	_refresh_handle_highlights()


func set_mode(new_mode: String) -> void:
	var m: String = new_mode.to_lower().strip_edges()
	if not (m in ["move", "rotate", "scale"]):
		return
	if mode != m:
		_hovered_axis_id = ""
		_locked_axis_id = ""
	mode = m
	if _move_group != null:
		_move_group.visible = (mode == "move")
	if _rotate_group != null:
		_rotate_group.visible = (mode == "rotate")
	if _scale_group != null:
		_scale_group.visible = (mode == "scale")
	if _free_group != null:
		_free_group.visible = true
	if visible:
		update_transform()
	_sync_handle_colliders()
	_refresh_handle_highlights()


func set_hover_and_active_axis(hovered_id: String, locked_id: String = "") -> void:
	var changed: bool = (_hovered_axis_id != hovered_id) or (_locked_axis_id != locked_id)
	_hovered_axis_id = hovered_id
	_locked_axis_id = locked_id
	if changed:
		_refresh_handle_highlights()


func get_locked_axis_id() -> String:
	return _locked_axis_id


func get_axis_world_direction(axis_id: String) -> Vector3:
	match axis_id.to_lower():
		"x":
			return global_basis.x.normalized()
		"y":
			return global_basis.y.normalized()
		"z":
			return global_basis.z.normalized()
		_:
			return Vector3.UP


## Zero-Miss Analytical Geometric Ray-Handle Picker (immune to thin-box misses or overlapping discs!):
## Evaluates exact ray distance to:
##   1) Center Free Modify circle/orb (highest priority when pointing at center)
##   2) Move / Scale X, Y, Z shafts (with generous magnetic capture tube)
##   3) Rotate X, Y, Z hollow ring perimeters (exact ray-plane ring distance, ZERO center overlap!)
##   4) Edit Mode Pull-Normal Extrusion arrow when visible
func pick_handle_by_ray(ray_origin: Vector3, ray_dir: Vector3, tip_pos: Vector3 = Vector3.ZERO) -> Dictionary:
	if not visible and (_pull_normal_area == null or not _pull_normal_area.visible):
		return {}

	var unit_d: Vector3 = ray_dir.normalized()
	var gs: float = maxf(0.5, _gizmo_scale)
	var pivot: Vector3 = global_position
	var best: Dictionary = {}
	var best_score: float = 1e9

	# 1. Active Transform Gizmo handles (Center Free + X/Y/Z Axis)
	if visible and _handles_enabled_for_tool:
		# 1a. Center Free Modify Circle/Orb (tighter hollow ring on bone joints/verts so target remains clearly visible!)
		var precision_free: bool = _is_precision_sub_target()
		var free_r: float = ((FREE_RADIUS * 0.60 + 0.010) if precision_free else (FREE_RADIUS + 0.016)) * gs
		var to_piv: Vector3 = pivot - ray_origin
		var t_piv: float = maxf(0.0, to_piv.dot(unit_d))
		var closest_on_ray: Vector3 = ray_origin + unit_d * t_piv
		var d_center: float = closest_on_ray.distance_to(pivot)
		var tip_near_center: bool = (tip_pos != Vector3.ZERO) and (tip_pos.distance_to(pivot) <= free_r * 1.15)
		if d_center <= free_r or tip_near_center:
			var sc_free: float = d_center * 0.85
			if sc_free < best_score:
				best_score = sc_free
				best = {
					"mode": mode,
					"axis_id": "free",
					"axis_local": Vector3.ZERO,
					"hit_pos": pivot,
					"distance": t_piv,
				}

		var axis_specs: Array[Array] = [
			["x", Vector3.RIGHT, global_basis.x.normalized()],
			["y", Vector3.UP, global_basis.y.normalized()],
			["z", Vector3.BACK, global_basis.z.normalized()],
		]

		if mode == "move" or mode == "scale":
			# 1b. Move & Scale Axis Shafts (start cleanly outside Free Circle -> zero overlap!)
			var tube_r: float = 0.055 * gs
			for sp in axis_specs:
				var aid: String = str(sp[0])
				var local_ax: Vector3 = sp[1] as Vector3
				var world_ax: Vector3 = sp[2] as Vector3
				var seg_a: Vector3 = pivot + world_ax * (AXIS_START * gs)
				var seg_b: Vector3 = pivot + world_ax * ((AXIS_END + 0.03) * gs)
				var res: Dictionary = _closest_ray_to_segment(ray_origin, unit_d, seg_a, seg_b)
				var dist_seg: float = float(res["dist"])
				var seg_pt: Vector3 = res["seg_pt"] as Vector3
				var ray_t: float = float(res["ray_t"])
				# Also allow direct proximity touch with controller tip!
				if tip_pos != Vector3.ZERO:
					var tip_d: float = _point_to_segment_dist(tip_pos, seg_a, seg_b)
					if tip_d < dist_seg:
						dist_seg = tip_d
						seg_pt = tip_pos
				if dist_seg <= tube_r and dist_seg < best_score:
					best_score = dist_seg
					best = {
						"mode": mode,
						"axis_id": aid,
						"axis_local": local_ax,
						"hit_pos": seg_pt,
						"distance": ray_t,
					}
		elif mode == "rotate":
			# 1c. Rotate Single-Ring Perimeters (HOLLOW center -> ZERO solid-disc overlap!)
			var ring_r: float = ROTATE_RING_RADIUS * gs
			var ring_tol: float = 0.055 * gs
			for sp in axis_specs:
				var aid: String = str(sp[0])
				var local_ax: Vector3 = sp[1] as Vector3
				var world_ax: Vector3 = sp[2] as Vector3
				var rres: Dictionary = _closest_ray_to_ring(ray_origin, unit_d, pivot, world_ax, ring_r)
				var r_dist: float = float(rres["dist"])
				var r_pt: Vector3 = rres["ring_pt"] as Vector3
				var ray_t: float = float(rres["ray_t"])
				if tip_pos != Vector3.ZERO:
					var rel_tip: Vector3 = tip_pos - pivot
					var in_plane: Vector3 = rel_tip - world_ax * rel_tip.dot(world_ax)
					var planar_r: float = in_plane.length()
					var ring_tip_pt: Vector3 = pivot + (in_plane.normalized() * ring_r if planar_r > 1e-4 else Vector3.ZERO)
					var tip_d: float = tip_pos.distance_to(ring_tip_pt)
					if tip_d < r_dist:
						r_dist = tip_d
						r_pt = ring_tip_pt
				if r_dist <= ring_tol and r_dist < best_score:
					best_score = r_dist
					best = {
						"mode": "rotate",
						"axis_id": aid,
						"axis_local": local_ax,
						"hit_pos": r_pt,
						"distance": ray_t,
					}

	# 2. Edit Mode Pull-Normal Extrusion Handle (when visible & no transform axis closer)
	if _pull_normal_area != null and _pull_normal_area.visible:
		var pa: Vector3 = _pull_normal_area.global_position
		var pb: Vector3 = pa + Vector3.UP * 0.28
		var pres: Dictionary = _closest_ray_to_segment(ray_origin, unit_d, pa, pb)
		var pd: float = float(pres["dist"])
		if pd <= 0.085 and pd < best_score:
			best = {
				"mode": "extrude_pull",
				"axis_id": "n",
				"axis_local": Vector3.UP,
				"hit_pos": pres["seg_pt"] as Vector3,
				"distance": float(pres["ray_t"]),
			}

	return best


static func _closest_ray_to_segment(ray_o: Vector3, ray_d: Vector3, seg_a: Vector3, seg_b: Vector3) -> Dictionary:
	var u: Vector3 = ray_d
	var v: Vector3 = seg_b - seg_a
	var w: Vector3 = ray_o - seg_a
	var a: float = u.dot(u)
	var b: float = u.dot(v)
	var c: float = v.dot(v)
	var d: float = u.dot(w)
	var e: float = v.dot(w)
	var denom: float = a * c - b * b
	var sc: float = 0.0
	var tc: float = 0.0
	if denom < 1e-6:
		sc = maxf(0.0, -d / maxf(a, 1e-6))
		tc = clampf((e + b * sc) / maxf(c, 1e-6), 0.0, 1.0)
	else:
		sc = maxf(0.0, (b * e - c * d) / denom)
		tc = clampf((a * e - b * d) / denom, 0.0, 1.0)
		# Re-project sc onto clamped segment point for exact minimum distance
		var pt_s: Vector3 = seg_a + v * tc
		sc = maxf(0.0, (pt_s - ray_o).dot(u))
	var ray_pt: Vector3 = ray_o + u * sc
	var seg_pt: Vector3 = seg_a + v * tc
	return {"dist": ray_pt.distance_to(seg_pt), "ray_pt": ray_pt, "seg_pt": seg_pt, "ray_t": sc}


static func _point_to_segment_dist(pt: Vector3, seg_a: Vector3, seg_b: Vector3) -> float:
	var ab: Vector3 = seg_b - seg_a
	var l2: float = ab.length_squared()
	if l2 < 1e-8:
		return pt.distance_to(seg_a)
	var t: float = clampf((pt - seg_a).dot(ab) / l2, 0.0, 1.0)
	return pt.distance_to(seg_a + ab * t)


static func _closest_ray_to_ring(ray_o: Vector3, ray_d: Vector3, center: Vector3, normal: Vector3, radius: float) -> Dictionary:
	# Sample exact ray-plane intersection first (fast & exact when not edge-on), plus 16 perimeter samples for grazing angles!
	var best_d: float = 1e9
	var best_pt: Vector3 = center
	var best_t: float = 0.0

	var denom: float = ray_d.dot(normal)
	if absf(denom) > 0.08:
		var t: float = (center - ray_o).dot(normal) / denom
		if t >= 0.0:
			var hit_p: Vector3 = ray_o + ray_d * t
			var rel: Vector3 = hit_p - center
			var r_len: float = rel.length()
			if r_len > 1e-4:
				var ring_p: Vector3 = center + (rel / r_len) * radius
				var d: float = hit_p.distance_to(ring_p)
				best_d = d
				best_pt = ring_p
				best_t = t

	# Perimeter fallback handles viewing a rotation ring nearly edge-on!
	var ref_v: Vector3 = Vector3.UP if absf(normal.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
	var bx: Vector3 = normal.cross(ref_v).normalized()
	var by: Vector3 = normal.cross(bx).normalized()
	for i in range(32):
		var ang: float = (TAU * float(i)) / 32.0
		var pt: Vector3 = center + (bx * cos(ang) + by * sin(ang)) * radius
		var t_proj: float = maxf(0.0, (pt - ray_o).dot(ray_d))
		var d: float = (ray_o + ray_d * t_proj).distance_to(pt)
		if d < best_d:
			best_d = d
			best_pt = pt
			best_t = t_proj

	return {"dist": best_d, "ring_pt": best_pt, "ray_t": best_t}


func _refresh_handle_highlights() -> void:
	var active_key: String = _locked_axis_id if not _locked_axis_id.is_empty() else _hovered_axis_id

	# Update Center Free Modify Circle visual
	var free_hot: bool = (active_key == "free")
	if _free_orb_mat != null and _free_halo_mat != null and _free_group != null:
		if free_hot:
			_free_orb_mat.albedo_color = Color(1.0, 0.92, 0.30, 0.65)
			_free_halo_mat.albedo_color = Color(1.0, 0.96, 0.50, 0.88)
			_free_group.scale = Vector3(1.18, 1.18, 1.18)
		else:
			_free_orb_mat.albedo_color = Color(0.86, 0.94, 1.0, 0.42 * IDLE_OPACITY_MULT)
			_free_halo_mat.albedo_color = Color(0.32, 0.92, 1.0, 0.92 * IDLE_OPACITY_MULT)
			_free_group.scale = Vector3.ONE

	# Update X/Y/Z handle visuals for active mode
	for hkey in _handle_visuals.keys():
		var info: Dictionary = _handle_visuals[hkey]
		var parts: PackedStringArray = str(hkey).split(":")
		if parts.size() != 2:
			continue
		var hmode: String = parts[0]
		var haxis: String = parts[1]
		var hnode: Node3D = info["node"] as Node3D
		var mats: Array = info["mats"]
		var base_col: Color = info["base_col"] as Color
		if not is_instance_valid(hnode) or hmode != mode:
			continue

		var is_hot: bool = (haxis == active_key)
		var is_dim: bool = (not active_key.is_empty()) and (not is_hot)
		hnode.scale = Vector3(1.16, 1.16, 1.16) if is_hot else Vector3.ONE
		for m in mats:
			if m is StandardMaterial3D:
				var sm: StandardMaterial3D = m as StandardMaterial3D
				if is_hot:
					sm.albedo_color = Color(1.0, 0.92, 0.28, 0.85)
				elif is_dim:
					sm.albedo_color = Color(base_col.r, base_col.g, base_col.b, 0.42 * IDLE_OPACITY_MULT)
				else:
					sm.albedo_color = Color(base_col.r, base_col.g, base_col.b, 0.96 * IDLE_OPACITY_MULT)

	# Update floating hover/axis hint badge right above gizmo!
	if _hover_hint_label != null:
		if not active_key.is_empty() and visible:
			var mode_txt: String = mode.to_upper()
			if active_key == "free":
				_hover_hint_label.text = "FREE %s (Drag)" % mode_txt
				_hover_hint_label.modulate = Color(0.38, 0.96, 1.0)
			else:
				var tag: String = "LOCKED" if not _locked_axis_id.is_empty() else "HOVER"
				_hover_hint_label.text = "%s %s [%s]\n(Drag / Stick L-R)" % [mode_txt, active_key.to_upper(), tag]
				_hover_hint_label.modulate = Color(1.0, 0.92, 0.30)
			_hover_hint_label.position = Vector3(0.0, (AXIS_END + 0.25) * _gizmo_scale, 0.0)
			_hover_hint_label.visible = true
		else:
			_hover_hint_label.visible = false


func _sync_handle_colliders() -> void:
	_set_group_colliders(_free_group, visible)
	_set_group_colliders(_move_group, visible and mode == "move")
	_set_group_colliders(_rotate_group, visible and mode == "rotate")
	_set_group_colliders(_scale_group, visible and mode == "scale")
	_set_group_colliders(_pull_normal_area, _pull_normal_area != null and _pull_normal_area.visible)


func _set_group_colliders(group: Node, active: bool) -> void:
	if group == null:
		return
	if group is Area3D:
		(group as Area3D).collision_layer = GIZMO_COLLISION_LAYER if active else 0
	elif group is CollisionShape3D:
		(group as CollisionShape3D).disabled = not active
	for ch in group.get_children():
		_set_group_colliders(ch, active)


func cycle_orientation() -> String:
	var list: Array[String] = ["global", "local", "normal", "cursor"]
	var idx: int = list.find(orientation)
	orientation = list[(idx + 1) % list.size()]
	return orientation


func cycle_pivot() -> String:
	var list: Array[String] = ["median", "individual", "cursor"]
	var idx: int = list.find(pivot_mode)
	pivot_mode = list[(idx + 1) % list.size()]
	return pivot_mode


func set_3d_cursor(world_pos: Vector3) -> void:
	cursor_3d_pos = world_pos
	if _cursor_mesh != null:
		_cursor_mesh.global_position = world_pos
		_cursor_mesh.visible = true


func set_symmetry(sx: bool, sy: bool, sz: bool) -> void:
	symmetry_x = sx
	symmetry_y = sy
	symmetry_z = sz
	if _mirror_planes.has("x"):
		(_mirror_planes["x"] as Node3D).visible = sx
	if _mirror_planes.has("y"):
		(_mirror_planes["y"] as Node3D).visible = sy
	if _mirror_planes.has("z"):
		(_mirror_planes["z"] as Node3D).visible = sz


func get_symmetry_summary() -> String:
	var parts: Array[String] = []
	if symmetry_x:
		parts.append("X")
	if symmetry_y:
		parts.append("Y")
	if symmetry_z:
		parts.append("Z")
	return "".join(parts) if not parts.is_empty() else "OFF"


func snap_position(pos: Vector3) -> Vector3:
	if not snap_enabled:
		return pos
	var s: float = maxf(0.01, snap_grid_step)
	return Vector3(
		snappedf(pos.x, s),
		snappedf(pos.y, s),
		snappedf(pos.z, s)
	)


## Cumulative incremental move snap along the active axis (world or local) or free XYZ.
func snap_move_delta(accum_delta_wr: Vector3, axis_wr: Vector3, is_free: bool) -> Vector3:
	if not snap_enabled:
		return accum_delta_wr
	var step: float = maxf(0.01, snap_grid_step)
	if is_free or axis_wr.length_squared() < 1e-6:
		return snap_position(accum_delta_wr)
	var ax_n: Vector3 = axis_wr.normalized()
	return ax_n * snappedf(accum_delta_wr.dot(ax_n), step)


## Cumulative Angle Snapping (NEVER snaps tiny per-frame deltas to 0!).
## Only quantizes when `snap_enabled` or `coarse_45` (axis-lock modifier) is active.
func evaluate_total_angle_snap(total_angle_rad: float, coarse_45: bool = false) -> float:
	if not snap_enabled and not coarse_45:
		return total_angle_rad
	var step_deg: float = 45.0 if coarse_45 else angle_snap_step_deg
	var step_rad: float = deg_to_rad(step_deg)
	var snapped_idx: int = int(round(total_angle_rad / step_rad))
	if snapped_idx != _last_snapped_step:
		_last_snapped_step = snapped_idx
		angle_snap_tick.emit(float(snapped_idx) * step_deg)
	return float(snapped_idx) * step_rad


func reset_angle_snap_counter() -> void:
	_last_snapped_step = 0


## Legacy compatibility wrapper
func evaluate_dual_ring_angle(raw_angle_rad: float, _pointer_dist_from_pivot: float, coarse_45: bool = false) -> float:
	return evaluate_total_angle_snap(raw_angle_rad, coarse_45)


func set_tape_measure(start_world: Vector3, end_world: Vector3, active: bool) -> void:
	_measure_active = active
	_measure_a = start_world
	_measure_b = end_world
	if _measure_root == null:
		return
	_measure_root.visible = active
	if not active:
		return
	var dist: float = start_world.distance_to(end_world)
	var mid: Vector3 = (start_world + end_world) * 0.5
	_measure_label.global_position = mid + Vector3(0.0, 0.06, 0.0)
	_measure_label.text = "%.3f m (%.1f cm)" % [dist, dist * 100.0]

	var im := ImmediateMesh.new()
	im.surface_begin(Mesh.PRIMITIVE_LINES)
	im.surface_add_vertex(start_world)
	im.surface_add_vertex(end_world)
	im.surface_end()
	_measure_line.mesh = im


# ---------------------------------------------------------------------------
# Procedural Gizmo Mesh Construction (Move Arrows, Single Rotate Rings, Scale Cubes, Free Center)
# ---------------------------------------------------------------------------

func _build_handles() -> void:
	_handles_root = Node3D.new()
	_handles_root.name = "HandlesRoot"
	add_child(_handles_root)

	# 0. Center "Free Modify" Circle (present on Move, Rotate, AND Scale!)
	_free_group = Node3D.new()
	_free_group.name = "FreeModifyCenter"
	_handles_root.add_child(_free_group)

	var free_area := _create_gizmo_area("Free_Center", "free", "free", Vector3.ZERO)
	_free_orb = MeshInstance3D.new()
	var f_sph := SphereMesh.new()
	f_sph.radius = FREE_RADIUS * 0.62
	f_sph.height = FREE_RADIUS * 1.24
	_free_orb.mesh = f_sph
	_free_orb_mat = _unshaded_mat(Color(0.86, 0.94, 1.0, 0.18 * IDLE_OPACITY_MULT), 84)
	_free_orb.material_override = _free_orb_mat
	free_area.add_child(_free_orb)

	_free_halo = MeshInstance3D.new()
	var f_tor := TorusMesh.new()
	f_tor.inner_radius = FREE_RADIUS - 0.003
	f_tor.outer_radius = FREE_RADIUS + 0.003
	_free_halo.mesh = f_tor
	_free_halo_mat = _unshaded_mat(Color(0.32, 0.92, 1.0, 0.92 * IDLE_OPACITY_MULT), 85)
	_free_halo.material_override = _free_halo_mat
	free_area.add_child(_free_halo)

	var f_cs := CollisionShape3D.new()
	var f_shape := SphereShape3D.new()
	f_shape.radius = FREE_RADIUS + 0.008
	f_cs.shape = f_shape
	free_area.add_child(f_cs)
	_free_group.add_child(free_area)

	_move_group = Node3D.new()
	_move_group.name = "MoveHandles"
	_handles_root.add_child(_move_group)

	_rotate_group = Node3D.new()
	_rotate_group.name = "RotateHandles"
	_rotate_group.visible = false
	_handles_root.add_child(_rotate_group)

	_scale_group = Node3D.new()
	_scale_group.name = "ScaleHandles"
	_scale_group.visible = false
	_handles_root.add_child(_scale_group)

	var axes: Array[Array] = [
		["x", Vector3.RIGHT, Color(0.98, 0.28, 0.32), Vector3(0.0, 0.0, -90.0)],
		["y", Vector3.UP, Color(0.26, 0.94, 0.44), Vector3(0.0, 0.0, 0.0)],
		["z", Vector3.BACK, Color(0.28, 0.62, 1.0), Vector3(90.0, 0.0, 0.0)],
	]

	for spec in axes:
		var aid: String = str(spec[0])
		var dir: Vector3 = spec[1]
		var col: Color = spec[2]
		var rot_deg: Vector3 = spec[3]

		# --- 1. MOVE ARROW HANDLE (50% slim precision shaft + crisp arrow cone + X/Y/Z badge!) ---
		var m_area := _create_gizmo_area("Move_" + aid, "move", aid, dir)
		var m_mat: StandardMaterial3D = _unshaded_mat(Color(col.r, col.g, col.b, 0.96 * IDLE_OPACITY_MULT), 82)
		var shaft := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = 0.00425
		cyl.bottom_radius = 0.00425
		cyl.height = AXIS_LENGTH
		shaft.mesh = cyl
		shaft.position = Vector3(0.0, AXIS_START + AXIS_LENGTH * 0.5, 0.0)
		shaft.material_override = m_mat
		m_area.add_child(shaft)

		var tip := MeshInstance3D.new()
		var cone := CylinderMesh.new()
		cone.top_radius = 0.0008
		cone.bottom_radius = 0.0115
		cone.height = 0.031
		tip.mesh = cone
		tip.position = Vector3(0.0, AXIS_END + 0.013, 0.0)
		tip.material_override = m_mat
		m_area.add_child(tip)

		var m_lbl := _make_axis_badge(aid.to_upper(), col, Vector3(0.0, AXIS_END + 0.048, 0.0))
		m_area.add_child(m_lbl)

		var cs := CollisionShape3D.new()
		var bshape := BoxShape3D.new()
		bshape.size = Vector3(0.06, AXIS_LENGTH + 0.04, 0.06)
		cs.shape = bshape
		cs.position = Vector3(0.0, AXIS_START + AXIS_LENGTH * 0.55, 0.0)
		m_area.add_child(cs)
		m_area.rotation_degrees = rot_deg
		_move_group.add_child(m_area)
		_handle_visuals["move:" + aid] = {"node": m_area, "mats": [m_mat], "base_col": col}

		# --- 2. ROTATE SINGLE-RING HANDLE (50% slim precision ring per axis, hollow center!) ---
		var r_area := _create_gizmo_area("Rotate_" + aid, "rotate", aid, dir)
		var r_mat: StandardMaterial3D = _unshaded_mat(Color(col.r, col.g, col.b, 0.96 * IDLE_OPACITY_MULT), 82)
		var ring := MeshInstance3D.new()
		var tm := TorusMesh.new()
		tm.inner_radius = ROTATE_RING_RADIUS - 0.00475
		tm.outer_radius = ROTATE_RING_RADIUS + 0.00475
		tm.rings = 48
		ring.mesh = tm
		ring.material_override = r_mat
		r_area.add_child(ring)

		# Perimeter-only segmented colliders (HOLLOW inside so center Free Rotate orb is never occluded!)
		for seg_i in range(8):
			var sang: float = (TAU * float(seg_i)) / 8.0
			var r_cs := CollisionShape3D.new()
			var r_sph := SphereShape3D.new()
			r_sph.radius = 0.036
			r_cs.shape = r_sph
			r_cs.position = Vector3(cos(sang) * ROTATE_RING_RADIUS, 0.0, sin(sang) * ROTATE_RING_RADIUS)
			r_area.add_child(r_cs)

		# Crisp axis letter badge cleanly placed on ring rim
		var badge_ang: float = 0.65 if aid == "x" else (2.35 if aid == "y" else 3.90)
		var r_lbl := _make_axis_badge(aid.to_upper(), col, Vector3(cos(badge_ang) * (ROTATE_RING_RADIUS + 0.028), 0.0, sin(badge_ang) * (ROTATE_RING_RADIUS + 0.028)))
		r_area.add_child(r_lbl)

		r_area.rotation_degrees = rot_deg
		_rotate_group.add_child(r_area)
		_handle_visuals["rotate:" + aid] = {"node": r_area, "mats": [r_mat], "base_col": col}

		# --- 3. SCALE CUBE-TIP HANDLE (50% slim shaft + compact cube tip + X/Y/Z badge!) ---
		var s_area := _create_gizmo_area("Scale_" + aid, "scale", aid, dir)
		var s_mat: StandardMaterial3D = _unshaded_mat(Color(col.r, col.g, col.b, 0.96 * IDLE_OPACITY_MULT), 82)
		var s_shaft := MeshInstance3D.new()
		s_shaft.mesh = cyl
		s_shaft.position = Vector3(0.0, AXIS_START + AXIS_LENGTH * 0.5, 0.0)
		s_shaft.material_override = s_mat
		s_area.add_child(s_shaft)

		var cube := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(0.023, 0.023, 0.023)
		cube.mesh = bm
		cube.position = Vector3(0.0, AXIS_END + 0.010, 0.0)
		cube.material_override = s_mat
		s_area.add_child(cube)

		var s_lbl := _make_axis_badge(aid.to_upper(), col, Vector3(0.0, AXIS_END + 0.048, 0.0))
		s_area.add_child(s_lbl)

		var s_cs := CollisionShape3D.new()
		s_cs.shape = bshape
		s_cs.position = Vector3(0.0, AXIS_START + AXIS_LENGTH * 0.55, 0.0)
		s_area.add_child(s_cs)
		s_area.rotation_degrees = rot_deg
		_scale_group.add_child(s_area)
		_handle_visuals["scale:" + aid] = {"node": s_area, "mats": [s_mat], "base_col": col}

	# Floating hover/locked-axis status label above the gizmo
	_hover_hint_label = Label3D.new()
	_hover_hint_label.name = "GizmoHoverHint"
	_hover_hint_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_hover_hint_label.pixel_size = 0.0014
	_hover_hint_label.font_size = 24
	_hover_hint_label.outline_size = 6
	_hover_hint_label.no_depth_test = true
	_hover_hint_label.render_priority = 119
	_hover_hint_label.visible = false
	add_child(_hover_hint_label)


func _make_axis_badge(txt: String, col: Color, local_pos: Vector3) -> Label3D:
	var lbl := Label3D.new()
	lbl.text = txt
	lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	lbl.pixel_size = 0.0010
	lbl.font_size = 20
	lbl.outline_size = 4
	lbl.position = local_pos
	var c_lit: Color = col.lightened(0.25)
	lbl.modulate = Color(c_lit.r, c_lit.g, c_lit.b, 0.45)
	lbl.outline_modulate = Color(0.0, 0.0, 0.0, 0.45)
	lbl.no_depth_test = true
	lbl.render_priority = 90
	return lbl


func _create_gizmo_area(node_name: String, gmode: String, axis_id: String, axis_dir: Vector3) -> Area3D:
	var area := Area3D.new()
	area.name = node_name
	area.collision_layer = GIZMO_COLLISION_LAYER
	area.collision_mask = 0
	area.set_meta(&"sb_gizmo_mode", gmode)
	area.set_meta(&"sb_gizmo_axis_id", axis_id)
	area.set_meta(&"sb_gizmo_axis", axis_dir)
	return area


func _build_3d_cursor() -> void:
	_cursor_mesh = MeshInstance3D.new()
	_cursor_mesh.name = "Cursor3D"
	var tm := TorusMesh.new()
	tm.inner_radius = 0.032
	tm.outer_radius = 0.042
	_cursor_mesh.mesh = tm
	_cursor_mesh.material_override = _unshaded_mat(Color(1.0, 0.35, 0.35, 0.92), 80)
	_cursor_mesh.visible = false
	add_child(_cursor_mesh)


func _build_symmetry_planes() -> void:
	var specs: Array[Array] = [
		["x", Vector3(0.0, 90.0, 0.0), Color(0.95, 0.25, 0.32, 0.12)],
		["y", Vector3(90.0, 0.0, 0.0), Color(0.25, 0.92, 0.45, 0.12)],
		["z", Vector3(0.0, 0.0, 0.0), Color(0.25, 0.56, 1.0, 0.12)],
	]
	for sp in specs:
		var mi := MeshInstance3D.new()
		var qm := QuadMesh.new()
		qm.size = Vector2(3.6, 3.6)
		mi.mesh = qm
		mi.rotation_degrees = sp[1]
		mi.material_override = _unshaded_mat(sp[2], 30)
		mi.visible = false
		mi.top_level = true
		add_child(mi)
		_mirror_planes[str(sp[0])] = mi


func _build_tape_measure() -> void:
	_measure_root = Node3D.new()
	_measure_root.name = "TapeMeasure3D"
	_measure_root.top_level = true
	_measure_root.visible = false
	add_child(_measure_root)

	_measure_line = MeshInstance3D.new()
	_measure_line.material_override = _unshaded_mat(Color(1.0, 0.88, 0.20, 0.98), 86)
	_measure_root.add_child(_measure_line)

	_measure_label = Label3D.new()
	_measure_label.pixel_size = 0.0018
	_measure_label.font_size = 28
	_measure_label.outline_size = 6
	_measure_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_measure_label.modulate = Color(1.0, 0.92, 0.30)
	_measure_label.no_depth_test = true
	_measure_label.render_priority = 92
	_measure_root.add_child(_measure_label)


func _build_mode_affordances() -> void:
	# 1. Object Mode Slim Bounding-Box Corner Brackets (8 delicate L-brackets dynamically scaled to AABB!)
	_bbox_root = Node3D.new()
	_bbox_root.name = "ObjectBBoxCorners"
	_bbox_root.top_level = true
	_bbox_root.visible = false
	add_child(_bbox_root)
	var cmat: StandardMaterial3D = _unshaded_mat(Color(1.0, 0.64, 0.08, 0.92), 76)
	var bar_x := BoxMesh.new()
	bar_x.size = Vector3(1.0, 0.085, 0.085)
	var bar_y := BoxMesh.new()
	bar_y.size = Vector3(0.085, 1.0, 0.085)
	var bar_z := BoxMesh.new()
	bar_z.size = Vector3(0.085, 0.085, 1.0)
	var corner_signs: Array[Vector3] = [
		Vector3(1.0, 1.0, 1.0), Vector3(-1.0, 1.0, 1.0),
		Vector3(1.0, -1.0, 1.0), Vector3(-1.0, -1.0, 1.0),
		Vector3(1.0, 1.0, -1.0), Vector3(-1.0, 1.0, -1.0),
		Vector3(1.0, -1.0, -1.0), Vector3(-1.0, -1.0, -1.0),
	]
	for i in range(8):
		var cnode := Node3D.new()
		cnode.name = "CornerBracket_%d" % i
		var sg: Vector3 = corner_signs[i]
		for bspec in [[bar_x, Vector3(sg.x * 0.5, 0.0, 0.0)], [bar_y, Vector3(0.0, sg.y * 0.5, 0.0)], [bar_z, Vector3(0.0, 0.0, sg.z * 0.5)]]:
			var bmi := MeshInstance3D.new()
			bmi.mesh = bspec[0] as Mesh
			bmi.position = bspec[1] as Vector3
			bmi.material_override = cmat
			cnode.add_child(bmi)
		_bbox_root.add_child(cnode)
		_bbox_corners.append(cnode)

	# 2. Edit Mode Pull-Normal Extrusion Handle (slim cyan pull arrow along active selection normal)
	_pull_normal_area = _create_gizmo_area("PullNormalExtrude", "extrude_pull", "n", Vector3.UP)
	_pull_normal_area.top_level = true
	_pull_normal_area.visible = false
	var p_shaft := MeshInstance3D.new()
	var pcyl := CylinderMesh.new()
	pcyl.top_radius = 0.0065
	pcyl.bottom_radius = 0.0065
	pcyl.height = 0.20
	p_shaft.mesh = pcyl
	p_shaft.position = Vector3(0.0, 0.10, 0.0)
	var pmat: StandardMaterial3D = _unshaded_mat(Color(0.22, 0.98, 0.86, 0.96), 84)
	p_shaft.material_override = pmat
	_pull_normal_area.add_child(p_shaft)

	var p_tip := MeshInstance3D.new()
	var pcone := CylinderMesh.new()
	pcone.top_radius = 0.0015
	pcone.bottom_radius = 0.018
	pcone.height = 0.052
	p_tip.mesh = pcone
	p_tip.position = Vector3(0.0, 0.22, 0.0)
	p_tip.material_override = pmat
	_pull_normal_area.add_child(p_tip)

	var p_cs := CollisionShape3D.new()
	var pbox := BoxShape3D.new()
	pbox.size = Vector3(0.082, 0.28, 0.082)
	p_cs.shape = pbox
	p_cs.position = Vector3(0.0, 0.16, 0.0)
	_pull_normal_area.add_child(p_cs)
	add_child(_pull_normal_area)

	# 3. Live Floating Metric Badge (e.g. "Move X: +0.20 m", "Scale Y: 1.45x", "Rotate Z: +45.0°")
	_live_metric_label = Label3D.new()
	_live_metric_label.name = "LiveMetricBadge"
	_live_metric_label.top_level = true
	_live_metric_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_live_metric_label.pixel_size = 0.0014
	_live_metric_label.font_size = 28
	_live_metric_label.outline_size = 6
	_live_metric_label.modulate = Color(0.98, 0.94, 0.34)
	_live_metric_label.no_depth_test = true
	_live_metric_label.render_priority = 118
	_live_metric_label.visible = false
	add_child(_live_metric_label)


func _refresh_mode_affordances() -> void:
	var has_target: bool = _target_node != null and is_instance_valid(_target_node) and _mesh_builder != null and not _target_object_id.is_empty()
	if _bbox_root != null:
		var show_bbox: bool = has_target and _context_mode == "object"
		_bbox_root.visible = show_bbox
		if show_bbox:
			var aabb: AABB = _mesh_builder.get_object_aabb_world(_target_object_id)
			var p0: Vector3 = aabb.position
			var p1: Vector3 = aabb.end
			var diag: float = aabb.size.length()
			# Dynamically size slim brackets from AABB diagonal (clamped to sensible world meters!)
			_bbox_arm_len_current = clampf(diag * 0.085, 0.032, 0.14)
			var pts: Array[Vector3] = [
				Vector3(p0.x, p0.y, p0.z), Vector3(p1.x, p0.y, p0.z),
				Vector3(p0.x, p1.y, p0.z), Vector3(p1.x, p1.y, p0.z),
				Vector3(p0.x, p0.y, p1.z), Vector3(p1.x, p0.y, p1.z),
				Vector3(p0.x, p1.y, p1.z), Vector3(p1.x, p1.y, p1.z),
			]
			var bsc := Vector3(_bbox_arm_len_current, _bbox_arm_len_current, _bbox_arm_len_current)
			for i in range(mini(8, _bbox_corners.size())):
				_bbox_corners[i].global_position = pts[i]
				_bbox_corners[i].scale = bsc

	if _pull_normal_area != null and not _single_shot_preview_active:
		# NEVER show Pull-Normal Extrude handle during Point Select / Orb Select or when 0 sub-elements are selected!
		# Only allow it when Transform Handles are explicitly enabled in Edit Mode with an active sub-selection AND mode == "extrude".
		var show_pull: bool = has_target and _handles_enabled_for_tool and mode == "extrude" and _context_mode == "edit" and _has_active_selection_for_gizmo() and _mesh_builder.get_selection_mode() != "object"
		if _pull_normal_area.visible != show_pull:
			_pull_normal_area.visible = show_pull
			_set_group_colliders(_pull_normal_area, show_pull)
		if show_pull:
			var piv: Vector3 = _resolve_selection_pivot_world()
			_pull_normal_area.global_position = piv + Vector3(0.0, 0.04, 0.0)
			_pull_normal_area.global_basis = Basis.IDENTITY


func _unshaded_mat(col: Color, prio: int = 80) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = col
	m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	m.cull_mode = BaseMaterial3D.CULL_DISABLED
	m.no_depth_test = true
	m.render_priority = prio
	return m
