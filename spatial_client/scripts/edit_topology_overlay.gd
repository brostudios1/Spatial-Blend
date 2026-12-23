class_name EditTopologyOverlay
extends Node3D

## SpatialBlend v2 — Phase 2 Real Edit-Mode Topology Overlay (SBTP v1 Decoder).
##
## Decodes binary `SBTP` packets directly from Blender 5.3 BMesh:
##   - Raw BMesh vertices rendered via GPU-instanced `MultiMeshInstance3D` (orange selected / white unselected)
##   - Clean Quad/N-Gon Wireframe Cages (zero triangulation diagonals!)
##   - Face center handles + selection bitmasks
##   - Drag-Sphere paint-select translucent 3D bubble
##   - Proportional Editing (`O`) translucent radius sphere

const SBTP_HEADER_SIZE: int = 48
const SBTP_HAS_SEAMS: int = 0x01
const SBTP_HAS_WEIGHTS: int = 0x02
const SBTP_EDIT_ACTIVE: int = 0x04

class TopologyCache extends RefCounted:
	var object_id: String = ""
	var revision: int = 0
	var edit_active: bool = false
	var has_seams: bool = false
	var has_weights: bool = false
	var verts: PackedVector3Array = PackedVector3Array()
	var edges: PackedInt32Array = PackedInt32Array() # pairs [v0, v1, ...]
	var face_centers: PackedVector3Array = PackedVector3Array()
	var face_normals: PackedVector3Array = PackedVector3Array()
	var sel_verts: PackedByteArray = PackedByteArray()
	var sel_edges: PackedByteArray = PackedByteArray()
	var sel_faces: PackedByteArray = PackedByteArray()
	var seam_edges: PackedByteArray = PackedByteArray()
	var vert_weights_u8: PackedByteArray = PackedByteArray()

var _cache: Dictionary = {} # object_id -> TopologyCache
var _active_object_id: String = ""
var _selection_mode: String = "vertex" # vertex | edge | face
var _weight_overlay_enabled: bool = false
var _target_node: Node3D = null

var _vert_multimesh: MultiMeshInstance3D = null
var _face_multimesh: MultiMeshInstance3D = null
var _cage_mesh_inst: MeshInstance3D = null
var _sel_edge_mesh_inst: MeshInstance3D = null
var _seam_edge_mesh_inst: MeshInstance3D = null
var _weight_multimesh: MultiMeshInstance3D = null
var _weight_heat_mat: ShaderMaterial = null

# Drag-Sphere Select & Proportional Editing Spheres
var _drag_sphere: MeshInstance3D = null
var _prop_sphere: MeshInstance3D = null


func _ready() -> void:
	_build_visuals()


func _process(_delta: float) -> void:
	if _target_node != null and is_instance_valid(_target_node):
		global_transform = _target_node.global_transform


func set_selection_mode(mode_name: String) -> void:
	_selection_mode = mode_name
	_refresh_active_visuals()


func set_weight_overlay_enabled(enabled: bool) -> void:
	_weight_overlay_enabled = enabled
	_refresh_active_visuals()


func set_active_target(object_id: String, target_node: Node3D) -> void:
	_active_object_id = object_id
	_target_node = target_node
	visible = (target_node != null and not object_id.is_empty() and _cache.has(object_id))
	_refresh_active_visuals()


func get_topology(object_id: String) -> TopologyCache:
	return _cache.get(object_id, null)


func get_selected_count(object_id: String, mode: String = "") -> int:
	var tc: TopologyCache = _cache.get(object_id, null)
	if tc == null:
		return 0
	var m: String = mode.to_lower() if not mode.is_empty() else _selection_mode
	var mask: PackedByteArray = tc.sel_verts
	if m == "edge":
		mask = tc.sel_edges
	elif m == "face":
		mask = tc.sel_faces
	var cnt: int = 0
	for b in mask:
		var v: int = int(b)
		while v > 0:
			cnt += (v & 1)
			v >>= 1
	if cnt == 0:
		# Fallback: check verts mask in case selection propagated across modes
		for b in tc.sel_verts:
			var v: int = int(b)
			while v > 0:
				cnt += (v & 1)
				v >>= 1
	return cnt


func get_selection_centroid_world(object_id: String, mode: String = "") -> Dictionary:
	var tc: TopologyCache = _cache.get(object_id, null)
	if tc == null or _target_node == null or not is_instance_valid(_target_node):
		return {"valid": false, "pos": Vector3.ZERO}
	var m: String = mode.to_lower() if not mode.is_empty() else _selection_mode
	var acc := Vector3.ZERO
	var cnt: int = 0

	if m == "face" and not tc.sel_faces.is_empty():
		for fi in range(tc.face_centers.size()):
			var bi: int = fi >> 3
			if bi < tc.sel_faces.size() and ((int(tc.sel_faces[bi]) & (1 << (fi & 7))) != 0):
				acc += tc.face_centers[fi]
				cnt += 1
	elif m == "edge" and not tc.sel_edges.is_empty():
		var e_count: int = tc.edges.size() / 2
		for ei in range(e_count):
			var bi: int = ei >> 3
			if bi < tc.sel_edges.size() and ((int(tc.sel_edges[bi]) & (1 << (ei & 7))) != 0):
				var v0: int = tc.edges[ei * 2]
				var v1: int = tc.edges[ei * 2 + 1]
				if v0 >= 0 and v0 < tc.verts.size() and v1 >= 0 and v1 < tc.verts.size():
					acc += (tc.verts[v0] + tc.verts[v1]) * 0.5
					cnt += 1

	if cnt == 0 and not tc.sel_verts.is_empty():
		for vi in range(tc.verts.size()):
			var bi: int = vi >> 3
			if bi < tc.sel_verts.size() and ((int(tc.sel_verts[bi]) & (1 << (vi & 7))) != 0):
				acc += tc.verts[vi]
				cnt += 1

	if cnt <= 0:
		return {"valid": false, "pos": Vector3.ZERO}
	return {"valid": true, "pos": _target_node.global_transform * (acc / float(cnt))}


func clear_cache() -> void:
	_cache.clear()
	_active_object_id = ""
	_target_node = null
	visible = false
	_refresh_active_visuals()


static func peek_sbtp_object_id(packet: PackedByteArray) -> String:
	if packet.size() < SBTP_HEADER_SIZE:
		return ""
	if packet[0] != 0x53 or packet[1] != 0x42 or packet[2] != 0x54 or packet[3] != 0x50:
		return ""
	var name_len: int = packet.decode_u16(6)
	if name_len <= 0:
		return ""
	var name_padded: int = name_len + ((4 - (name_len % 4)) % 4)
	if packet.size() < SBTP_HEADER_SIZE + name_padded:
		return ""
	return packet.slice(SBTP_HEADER_SIZE, SBTP_HEADER_SIZE + name_len).get_string_from_utf8()


## Decode an SBTP v1 binary packet from Blender 5.3 into raw BMesh quad/n-gon topology.
func apply_sbtp_packet(packet: PackedByteArray, target_node: Node3D = null, auto_activate: bool = true) -> String:
	if packet.size() < SBTP_HEADER_SIZE:
		return ""
	if packet[0] != 0x53 or packet[1] != 0x42 or packet[2] != 0x54 or packet[3] != 0x50:
		return ""

	var name_len: int = packet.decode_u16(6)
	if name_len <= 0:
		return ""
	var rev: int = packet.decode_u32(8)
	var v_count: int = packet.decode_u32(12)
	var e_count: int = packet.decode_u32(16)
	var f_count: int = packet.decode_u32(20)
	var sv_bytes: int = packet.decode_u32(24)
	var se_bytes: int = packet.decode_u32(28)
	var sf_bytes: int = packet.decode_u32(32)
	var flags: int = packet.decode_u32(36)
	var seam_bytes: int = packet.decode_u32(40)
	var weight_bytes: int = packet.decode_u32(44)

	var name_padded: int = name_len + ((4 - (name_len % 4)) % 4)
	var cursor: int = SBTP_HEADER_SIZE
	if packet.size() < cursor + name_padded:
		return ""
	var obj_id: String = packet.slice(cursor, cursor + name_len).get_string_from_utf8()
	cursor += name_padded

	# Respect monotonic revision ordering per object (reject stale out-of-order packets)
	var prev_tc: TopologyCache = _cache.get(obj_id, null)
	if prev_tc != null and rev > 0 and prev_tc.revision > 0 and rev < prev_tc.revision:
		return ""

	var tc := TopologyCache.new()
	tc.object_id = obj_id
	tc.revision = rev
	tc.has_seams = (flags & SBTP_HAS_SEAMS) != 0
	tc.has_weights = (flags & SBTP_HAS_WEIGHTS) != 0
	tc.edit_active = (flags & SBTP_EDIT_ACTIVE) != 0

	var vp_bytes: int = v_count * 12
	var ei_bytes: int = e_count * 8
	var fc_bytes: int = f_count * 12
	var fn_bytes: int = f_count * 12
	if packet.size() < cursor + vp_bytes + ei_bytes + fc_bytes + fn_bytes + sv_bytes + se_bytes + sf_bytes + seam_bytes + weight_bytes:
		return ""

	tc.verts.resize(v_count)
	for i in range(v_count):
		var o: int = cursor + i * 12
		var v := Vector3(packet.decode_float(o), packet.decode_float(o + 4), packet.decode_float(o + 8))
		tc.verts[i] = v if v.is_finite() else Vector3.ZERO
	cursor += vp_bytes

	tc.edges.resize(e_count * 2)
	for i in range(e_count):
		var o: int = cursor + i * 8
		tc.edges[i * 2] = int(packet.decode_u32(o))
		tc.edges[i * 2 + 1] = int(packet.decode_u32(o + 4))
	cursor += ei_bytes

	tc.face_centers.resize(f_count)
	for i in range(f_count):
		var o: int = cursor + i * 12
		var fc := Vector3(packet.decode_float(o), packet.decode_float(o + 4), packet.decode_float(o + 8))
		tc.face_centers[i] = fc if fc.is_finite() else Vector3.ZERO
	cursor += fc_bytes

	tc.face_normals.resize(f_count)
	for i in range(f_count):
		var o: int = cursor + i * 12
		var fn := Vector3(packet.decode_float(o), packet.decode_float(o + 4), packet.decode_float(o + 8))
		tc.face_normals[i] = fn if (fn.is_finite() and fn.length_squared() > 1e-10) else Vector3.UP
	cursor += fn_bytes

	tc.sel_verts = packet.slice(cursor, cursor + sv_bytes)
	cursor += sv_bytes
	tc.sel_edges = packet.slice(cursor, cursor + se_bytes)
	cursor += se_bytes
	tc.sel_faces = packet.slice(cursor, cursor + sf_bytes)
	cursor += sf_bytes
	if seam_bytes > 0:
		tc.seam_edges = packet.slice(cursor, cursor + seam_bytes)
		cursor += seam_bytes
	if weight_bytes > 0:
		tc.vert_weights_u8 = packet.slice(cursor, cursor + mini(v_count, weight_bytes))

	_cache[obj_id] = tc
	if obj_id == _active_object_id:
		if target_node != null:
			_target_node = target_node
		if tc.edit_active or tc.has_seams or (_weight_overlay_enabled and tc.has_weights):
			visible = (_target_node != null)
		else:
			visible = false
		_refresh_active_visuals()
	elif auto_activate and _active_object_id.is_empty():
		if target_node != null:
			_target_node = target_node
		if tc.edit_active or tc.has_seams or (_weight_overlay_enabled and tc.has_weights):
			_active_object_id = obj_id
			visible = (_target_node != null)
		_refresh_active_visuals()
	return obj_id


func show_drag_sphere(world_center: Vector3, radius: float, active: bool) -> void:
	if _drag_sphere == null:
		return
	_drag_sphere.visible = active
	if active:
		_drag_sphere.global_position = world_center
		var d: float = maxf(0.02, radius * 2.0)
		_drag_sphere.scale = Vector3(d, d, d)


func show_proportional_sphere(world_center: Vector3, radius: float, active: bool) -> void:
	if _prop_sphere == null:
		return
	_prop_sphere.visible = active
	if active:
		_prop_sphere.global_position = world_center
		var d: float = maxf(0.04, radius * 2.0)
		_prop_sphere.scale = Vector3(d, d, d)


## Fast local hit query against raw BMesh vertices/edges/faces for tight precision picking!
func pick_nearest_index(object_id: String, mode_name: String, world_hit: Vector3, max_dist_local: float = 0.25) -> int:
	var tc: TopologyCache = get_topology(object_id)
	if tc == null or _target_node == null:
		return -1
	var local_p: Vector3 = _target_node.to_local(world_hit)
	var best_idx: int = -1
	var best_d2: float = max_dist_local * max_dist_local

	match mode_name:
		"vertex":
			for i in range(tc.verts.size()):
				var d2: float = tc.verts[i].distance_squared_to(local_p)
				if d2 < best_d2:
					best_d2 = d2
					best_idx = i
		"edge":
			var e_cnt: int = tc.edges.size() / 2
			for i in range(e_cnt):
				var v0: int = tc.edges[i * 2]
				var v1: int = tc.edges[i * 2 + 1]
				if v0 >= 0 and v1 >= 0 and v0 < tc.verts.size() and v1 < tc.verts.size():
					var mid: Vector3 = (tc.verts[v0] + tc.verts[v1]) * 0.5
					var d2: float = mid.distance_squared_to(local_p)
					if d2 < best_d2:
						best_d2 = d2
						best_idx = i
		"face":
			for i in range(tc.face_centers.size()):
				var d2: float = tc.face_centers[i].distance_squared_to(local_p)
				if d2 < best_d2:
					best_d2 = d2
					best_idx = i
	return best_idx


# ---------------------------------------------------------------------------
# Visual Rendering (MultiMesh Vertices + Clean Quad Wire Cage)
# ---------------------------------------------------------------------------

func _build_visuals() -> void:
	# GPU-Instanced Vertex Nodes
	_vert_multimesh = MultiMeshInstance3D.new()
	_vert_multimesh.name = "EditVertsMultiMesh"
	var vmm := MultiMesh.new()
	vmm.transform_format = MultiMesh.TRANSFORM_3D
	vmm.use_colors = true
	var vmesh := BoxMesh.new()
	vmesh.size = Vector3(0.009, 0.009, 0.009)
	vmm.mesh = vmesh
	_vert_multimesh.multimesh = vmm
	var vmat := StandardMaterial3D.new()
	vmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	vmat.vertex_color_use_as_albedo = true
	vmat.no_depth_test = true
	_vert_multimesh.material_override = vmat
	add_child(_vert_multimesh)

	# GPU-Instanced Face Center Dots
	_face_multimesh = MultiMeshInstance3D.new()
	_face_multimesh.name = "EditFacesMultiMesh"
	var fmm := MultiMesh.new()
	fmm.transform_format = MultiMesh.TRANSFORM_3D
	fmm.use_colors = true
	var fmesh := SphereMesh.new()
	fmesh.radius = 0.011
	fmesh.height = 0.022
	fmesh.radial_segments = 8
	fmesh.rings = 4
	fmm.mesh = fmesh
	_face_multimesh.multimesh = fmm
	_face_multimesh.material_override = vmat
	add_child(_face_multimesh)

	# Clean Quad/N-Gon Edge Cage (unselected) — high-contrast dark charcoal (#1E2229) matching Blender's default Edit wire!
	_cage_mesh_inst = MeshInstance3D.new()
	_cage_mesh_inst.name = "QuadWireCage"
	var cmat := StandardMaterial3D.new()
	cmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	cmat.albedo_color = Color(0.118, 0.133, 0.161, 0.95)
	cmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	_cage_mesh_inst.material_override = cmat
	add_child(_cage_mesh_inst)

	# Highlighted Selected Edges (Blender Orange)
	_sel_edge_mesh_inst = MeshInstance3D.new()
	_sel_edge_mesh_inst.name = "SelectedEdgesOverlay"
	var smat := StandardMaterial3D.new()
	smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	smat.albedo_color = Color(1.0, 0.56, 0.12, 1.0)
	smat.no_depth_test = true
	_sel_edge_mesh_inst.material_override = smat
	add_child(_sel_edge_mesh_inst)

	# Phase 5.1: Crisp Bright-Red UV Seam Edges Overlay
	_seam_edge_mesh_inst = MeshInstance3D.new()
	_seam_edge_mesh_inst.name = "UVSeamEdgesOverlay"
	var seam_mat := StandardMaterial3D.new()
	seam_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	seam_mat.albedo_color = Color(1.0, 0.14, 0.14, 1.0)
	seam_mat.no_depth_test = true
	_seam_edge_mesh_inst.material_override = seam_mat
	add_child(_seam_edge_mesh_inst)

	# Phase 5.2B: Canonical Blender Weight Paint Heat-Map Shader Overlay (0.0 Blue -> 0.25 Cyan -> 0.50 Green -> 0.75 Yellow -> 1.0 Red)
	var w_shader := Shader.new()
	w_shader.code = """
shader_type spatial;
render_mode unshaded, depth_test_disabled;
varying float v_weight;
void vertex() {
	v_weight = INSTANCE_CUSTOM.r;
}
vec3 weight_ramp(float w) {
	if (w <= 0.002) {
		return vec3(0.02, 0.04, 0.14);
	} else if (w < 0.25) {
		return mix(vec3(0.0, 0.12, 0.92), vec3(0.0, 0.85, 0.95), w / 0.25);
	} else if (w < 0.50) {
		return mix(vec3(0.0, 0.85, 0.95), vec3(0.10, 0.92, 0.24), (w - 0.25) / 0.25);
	} else if (w < 0.75) {
		return mix(vec3(0.10, 0.92, 0.24), vec3(1.0, 0.92, 0.10), (w - 0.50) / 0.25);
	}
	return mix(vec3(1.0, 0.92, 0.10), vec3(1.0, 0.12, 0.08), (w - 0.75) / 0.25);
}
void fragment() {
	ALBEDO = weight_ramp(clamp(v_weight, 0.0, 1.0));
}
"""
	_weight_heat_mat = ShaderMaterial.new()
	_weight_heat_mat.shader = w_shader

	_weight_multimesh = MultiMeshInstance3D.new()
	_weight_multimesh.name = "WeightHeatMapMultiMesh"
	var wmm := MultiMesh.new()
	wmm.transform_format = MultiMesh.TRANSFORM_3D
	wmm.use_custom_data = true
	var wsph := SphereMesh.new()
	wsph.radius = 0.018
	wsph.height = 0.036
	wsph.radial_segments = 8
	wsph.rings = 4
	wmm.mesh = wsph
	_weight_multimesh.multimesh = wmm
	_weight_multimesh.material_override = _weight_heat_mat
	_weight_multimesh.visible = false
	add_child(_weight_multimesh)

	# Drag-Sphere Selection Bubble (top_level world-space)
	_drag_sphere = MeshInstance3D.new()
	_drag_sphere.name = "DragSelectSphere"
	_drag_sphere.top_level = true
	_drag_sphere.visible = false
	var ds_mesh := SphereMesh.new()
	ds_mesh.radius = 0.5
	ds_mesh.height = 1.0
	_drag_sphere.mesh = ds_mesh
	var ds_mat := StandardMaterial3D.new()
	ds_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	ds_mat.albedo_color = Color(0.25, 0.88, 1.0, 0.22)
	ds_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	ds_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_drag_sphere.material_override = ds_mat
	add_child(_drag_sphere)

	# Proportional Editing Radius Sphere
	_prop_sphere = MeshInstance3D.new()
	_prop_sphere.name = "ProportionalRadiusSphere"
	_prop_sphere.top_level = true
	_prop_sphere.visible = false
	_prop_sphere.mesh = ds_mesh
	var ps_mat := StandardMaterial3D.new()
	ps_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	ps_mat.albedo_color = Color(1.0, 0.72, 0.22, 0.14)
	ps_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	ps_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	_prop_sphere.material_override = ps_mat
	add_child(_prop_sphere)


static func _bit_set(mask: PackedByteArray, idx: int) -> bool:
	var byte_i: int = idx >> 3
	if byte_i < 0 or byte_i >= mask.size():
		return false
	return (mask[byte_i] & (1 << (idx & 7))) != 0


func _refresh_active_visuals() -> void:
	var tc: TopologyCache = get_topology(_active_object_id)
	if tc == null or (not tc.edit_active and not tc.has_seams and not (_weight_overlay_enabled and tc.has_weights)):
		if _weight_multimesh != null:
			_weight_multimesh.visible = false
		visible = false
		return
	visible = true

	# 1. Update MultiMesh Vertices
	var vmm: MultiMesh = _vert_multimesh.multimesh
	var v_cnt: int = mini(tc.verts.size(), 16384)
	vmm.instance_count = v_cnt
	var unsel_v := Color(0.86, 0.94, 1.0, 0.9)
	var sel_v := Color(1.0, 0.56, 0.12, 1.0)
	for i in range(v_cnt):
		var is_sel: bool = _bit_set(tc.sel_verts, i)
		var sc: float = 1.45 if is_sel else 1.0
		vmm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3(sc, sc, sc)), tc.verts[i]))
		vmm.set_instance_color(i, sel_v if is_sel else unsel_v)
	_vert_multimesh.visible = tc.edit_active and (_selection_mode == "vertex") and (not _weight_overlay_enabled)

	# 1b. Phase 5.2B: Weight Paint Heat-Map Shader Overlay
	if _weight_multimesh != null:
		var show_w: bool = _weight_overlay_enabled and tc.has_weights and tc.vert_weights_u8.size() >= v_cnt
		_weight_multimesh.visible = show_w
		if show_w:
			var wmm: MultiMesh = _weight_multimesh.multimesh
			wmm.instance_count = v_cnt
			for i in range(v_cnt):
				var w_norm: float = float(tc.vert_weights_u8[i]) / 255.0
				var wsc: float = lerpf(0.75, 1.45, w_norm)
				wmm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3(wsc, wsc, wsc)), tc.verts[i]))
				wmm.set_instance_custom_data(i, Color(w_norm, 0.0, 0.0, 1.0))

	# 2. Update MultiMesh Face Centers
	var fmm: MultiMesh = _face_multimesh.multimesh
	var f_cnt: int = mini(tc.face_centers.size(), 16384)
	fmm.instance_count = f_cnt
	for i in range(f_cnt):
		var is_fsel: bool = _bit_set(tc.sel_faces, i)
		var fsc: float = 1.55 if is_fsel else 0.85
		fmm.set_instance_transform(i, Transform3D(Basis.IDENTITY.scaled(Vector3(fsc, fsc, fsc)), tc.face_centers[i]))
		fmm.set_instance_color(i, sel_v if is_fsel else Color(0.55, 0.72, 0.88, 0.72))
	_face_multimesh.visible = tc.edit_active and (_selection_mode == "face") and (not _weight_overlay_enabled)

	# 3. Build Clean Quad/N-Gon Edge Lines + Selected Edges + Bright-Red UV Seams
	var cage_verts := PackedVector3Array()
	var sel_edge_verts := PackedVector3Array()
	var seam_edge_verts := PackedVector3Array()
	var e_cnt: int = tc.edges.size() / 2
	for i in range(e_cnt):
		var a: int = tc.edges[i * 2]
		var b: int = tc.edges[i * 2 + 1]
		if a < 0 or b < 0 or a >= tc.verts.size() or b >= tc.verts.size():
			continue
		if tc.has_seams and _bit_set(tc.seam_edges, i):
			seam_edge_verts.append(tc.verts[a])
			seam_edge_verts.append(tc.verts[b])
		elif tc.edit_active and _bit_set(tc.sel_edges, i):
			sel_edge_verts.append(tc.verts[a])
			sel_edge_verts.append(tc.verts[b])
		elif tc.edit_active:
			cage_verts.append(tc.verts[a])
			cage_verts.append(tc.verts[b])

	_cage_mesh_inst.mesh = _lines_mesh(cage_verts)
	_sel_edge_mesh_inst.mesh = _lines_mesh(sel_edge_verts)
	if _seam_edge_mesh_inst != null:
		_seam_edge_mesh_inst.mesh = _lines_mesh(seam_edge_verts)


func _lines_mesh(pts: PackedVector3Array) -> ArrayMesh:
	var am := ArrayMesh.new()
	if pts.size() < 2:
		return am
	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = pts
	am.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arr)
	return am
