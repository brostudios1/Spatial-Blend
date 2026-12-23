class_name SpatialMeshBuilder
extends Node3D

signal scene_metadata_updated(outliner: Array, active_modifiers_rna: Array, active_shape_keys: Array)

## Decodes SBMS v1 binary mesh packets directly into Godot ArrayMesh instances,
## manages Blender-style OBJECT / VERTEX / EDGE / FACE selection & visual overlays,
## renders Proportional Editing 3D falloff sphere, Boolean wireframe cutters,
## live PBR + procedural texture previews, and clickable Avatar Armature bones.

const SBMS_HEADER_SIZE: int = 80
const SBMS_VERSION: int = 1
const FLAG_HAS_NORMALS: int = 0x01
const FLAG_HAS_UVS: int = 0x02
const FLAG_HAS_COLORS: int = 0x04
const FLAG_HAS_EDGES: int = 0x08

const COLLISION_LAYER_MESH: int = 1

class MeshEntry:
	var object_id: String
	var root: Node3D
	var mesh_instance: MeshInstance3D
	var wire_instance: MeshInstance3D
	var body: StaticBody3D
	var collider: CollisionShape3D
	var lease_label: Label3D
	var role_badge: Label3D
	var solid_material: StandardMaterial3D
	var wire_material: StandardMaterial3D
	var base_color: Color = Color(0.78, 0.82, 0.88, 1.0)
	var revision: int = 0
	var vertex_count: int = 0
	var triangle_count: int = 0
	var lease_owner_id: String = ""
	var lease_owner_name: String = ""
	var lease_owner_color: Color = Color.WHITE
	var is_local_lease: bool = false

	# Cached local topology & Blender RNA metadata
	var raw_vertices: PackedVector3Array = PackedVector3Array()
	var raw_uvs: PackedVector2Array = PackedVector2Array()
	var raw_indices: PackedInt32Array = PackedInt32Array()
	var unique_verts: PackedVector3Array = PackedVector3Array()
	var loop_to_unique: PackedInt32Array = PackedInt32Array()
	var unique_edges: Array[Vector2i] = []
	var unique_edge_set: Dictionary = {} # Vector2i(lo, hi) -> true (for exact quad/ngon face flood!)
	var texture_type: String = "solid"
	var paint_texture: ImageTexture = null
	var is_cutter: bool = false
	var modifiers_rna: Array = []
	var shape_keys: Array = []

var _entries: Dictionary = {} # object_id (String) -> MeshEntry
var _last_scene_revision: int = 0
var _scene_epoch: String = ""
var _pending_leases: Dictionary = {} # object_id (String) -> {owner_id, owner_name, owner_color, local_peer_id}
var _scene_object_nodes: Dictionary = {} # non-mesh object_id (Camera/Light/Armature) -> Node3D
var _camera_nodes: Dictionary = {} # cam_name -> Node3D
var _hidden_camera_proxy_id: String = ""
var _light_nodes: Dictionary = {} # light_name -> Node3D
var _armature_nodes: Dictionary = {} # arm_name -> Node3D
var _armature_aabbs: Dictionary = {} # arm_name -> AABB (local to arm holder)
var _armature_bone_world: Dictionary = {} # "arm::bone" -> {head: Vector3, tail: Vector3, part_pos...}
var _active_grab_id: String = ""
var _active_grab_ids: Dictionary = {} # oid -> true (prevents server overwrite during multi-object drag!)
var _outliner_cache: Array = []
var _selected_id: String = ""
var _selected_ids: Array[String] = []
var _selection_mode: String = "object" # "object" | "vertex" | "edge" | "face"
var _shading_mode: int = 0 # 0 = Solid, 1 = Solid+Wire, 2 = Wireframe (X-Ray)
var _hovered_bone_arm: String = ""
var _hovered_bone_name: String = ""
var _hovered_bone_part: String = ""
var _armature_in_front: bool = true
var _primary_sel_overlay_mat: ShaderMaterial = null
var _secondary_sel_overlay_mat: ShaderMaterial = null
var _primary_sel_xray_overlay_mat: ShaderMaterial = null
var _secondary_sel_xray_overlay_mat: ShaderMaterial = null

# Sub-object selections in active object's local Godot coordinates
var _sel_vert_indices: Array[int] = []
var _sel_edge_indices: Array[int] = []
var _sel_faces: Array[Dictionary] = [] # [{center: Vector3, normal: Vector3, tris: PackedVector3Array}]

# Sub-object & Proportional Editing visualizers
var _vert_multimesh: MultiMeshInstance3D
var _edge_highlight: MeshInstance3D
var _edge_immediate: ImmediateMesh
var _face_highlight: MeshInstance3D
var _face_immediate: ImmediateMesh
var _prop_sphere: MeshInstance3D

# Scene pipeline visualizers (Blender cameras, lights, humanoid rigs)
var _weight_paint_visual_mode: bool = false
var _cameras_root: Node3D
var _lights_root: Node3D
var _armatures_root: Node3D
var _proc_tex_cache: Dictionary = {} # key -> ImageTexture


func _ready() -> void:
	_build_subobject_visualizers()
	_cameras_root = Node3D.new()
	_cameras_root.name = "BlenderCameras"
	add_child(_cameras_root)

	_lights_root = Node3D.new()
	_lights_root.name = "BlenderLights"
	add_child(_lights_root)

	_armatures_root = Node3D.new()
	_armatures_root.name = "BlenderArmatures"
	add_child(_armatures_root)


# ---------------------------------------------------------------------------
# Binary SBMS Mesh Ingestion
# ---------------------------------------------------------------------------

static func _safe_scale_axis(v: float) -> float:
	if not is_finite(v):
		return 1.0
	var sign_v: float = -1.0 if v < 0.0 else 1.0
	var mag: float = absf(v)
	if mag < 0.001:
		mag = 0.001
	return sign_v * mag


func apply_binary_mesh(packet: PackedByteArray) -> String:
	if packet.size() < SBMS_HEADER_SIZE:
		return ""
	if packet[0] != 0x53 or packet[1] != 0x42 or packet[2] != 0x4D or packet[3] != 0x53:
		return ""
	if packet[4] != SBMS_VERSION:
		return ""

	var flags: int = packet[5]
	var name_len: int = packet.decode_u16(6)
	var revision: int = packet.decode_u32(8)
	var v_count: int = packet.decode_u32(12)
	var i_count: int = packet.decode_u32(16)
	var e_count: int = packet.decode_u32(20)

	var pos := Vector3(packet.decode_float(24), packet.decode_float(28), packet.decode_float(32))
	if not pos.is_finite():
		pos = Vector3.ZERO
	var raw_rot := Quaternion(
		packet.decode_float(36), packet.decode_float(40), packet.decode_float(44), packet.decode_float(48)
	)
	var rot: Quaternion = raw_rot.normalized() if (raw_rot.is_finite() and raw_rot.length_squared() > 1e-8) else Quaternion.IDENTITY
	var scl := Vector3(packet.decode_float(52), packet.decode_float(56), packet.decode_float(60))
	if not scl.is_finite():
		scl = Vector3.ONE
	var c_r: float = packet.decode_float(64)
	var c_g: float = packet.decode_float(68)
	var c_b: float = packet.decode_float(72)
	var c_a: float = packet.decode_float(76)
	var base_color := Color(
		c_r if is_finite(c_r) else 0.78,
		c_g if is_finite(c_g) else 0.82,
		c_b if is_finite(c_b) else 0.88,
		clampf(c_a if is_finite(c_a) else 1.0, 0.0, 1.0)
	)

	var name_end: int = SBMS_HEADER_SIZE + name_len
	if packet.size() < name_end:
		return ""
	var object_id: String = packet.slice(SBMS_HEADER_SIZE, name_end).get_string_from_utf8()
	if object_id.is_empty():
		return ""
	if _entries.has(object_id):
		var existing_entry: MeshEntry = _entries[object_id] as MeshEntry
		if existing_entry != null and existing_entry.revision > 0 and revision < existing_entry.revision:
			return ""
	var offset: int = (name_end + 3) & ~3

	var pos_bytes: int = v_count * 12
	var norm_bytes: int = v_count * 12 if (flags & FLAG_HAS_NORMALS) != 0 else 0
	var uv_bytes: int = v_count * 8 if (flags & FLAG_HAS_UVS) != 0 else 0
	var col_bytes: int = v_count * 16 if (flags & FLAG_HAS_COLORS) != 0 else 0
	var idx_bytes: int = i_count * 4
	var edge_bytes: int = e_count * 4 if (flags & FLAG_HAS_EDGES) != 0 else 0

	if packet.size() < offset + pos_bytes + norm_bytes + uv_bytes + col_bytes + idx_bytes + edge_bytes:
		return ""

	var entry: MeshEntry = _get_or_create_entry(object_id)
	entry.revision = revision
	entry.vertex_count = v_count
	entry.triangle_count = i_count / 3
	entry.base_color = base_color

	if not is_actively_grabbed(object_id):
		entry.root.position = pos
		entry.root.quaternion = rot
		entry.root.scale = Vector3(_safe_scale_axis(scl.x), _safe_scale_axis(scl.y), _safe_scale_axis(scl.z))
	entry.solid_material.albedo_color = Color.WHITE if entry.texture_type != "solid" else base_color.linear_to_srgb()

	if v_count == 0 or (i_count == 0 and edge_bytes < 8):
		entry.mesh_instance.mesh = null
		entry.wire_instance.mesh = null
		entry.collider.shape = null
		entry.raw_vertices = PackedVector3Array()
		entry.raw_indices = PackedInt32Array()
		entry.unique_verts = PackedVector3Array()
		entry.unique_edges.clear()
		return object_id

	var vertices: PackedVector3Array = packet.slice(offset, offset + pos_bytes).to_vector3_array()
	offset += pos_bytes

	var normals := PackedVector3Array()
	if norm_bytes > 0:
		normals = packet.slice(offset, offset + norm_bytes).to_vector3_array()
		offset += norm_bytes

	var uvs := PackedVector2Array()
	if uv_bytes > 0:
		uvs = packet.slice(offset, offset + uv_bytes).to_vector2_array()
		offset += uv_bytes

	var colors := PackedColorArray()
	if col_bytes > 0:
		colors = packet.slice(offset, offset + col_bytes).to_color_array()
		offset += col_bytes

	var indices: PackedInt32Array = packet.slice(offset, offset + idx_bytes).to_int32_array()
	offset += idx_bytes

	var edge_indices := PackedInt32Array()
	if edge_bytes > 0:
		edge_indices = packet.slice(offset, offset + edge_bytes).to_int32_array()

	for vi_chk in range(vertices.size()):
		if not vertices[vi_chk].is_finite():
			vertices[vi_chk] = Vector3.ZERO
	if normals.size() == v_count:
		for ni_chk in range(normals.size()):
			if not normals[ni_chk].is_finite() or normals[ni_chk].length_squared() < 1e-8:
				normals[ni_chk] = Vector3.UP
	var valid_idx_len: int = (indices.size() / 3) * 3
	if valid_idx_len != indices.size():
		indices.resize(valid_idx_len)
	for ii_chk in range(indices.size()):
		if indices[ii_chk] < 0 or indices[ii_chk] >= v_count:
			indices[ii_chk] = 0
	if edge_indices.size() > 0:
		var even_len: int = (edge_indices.size() / 2) * 2
		if even_len != edge_indices.size():
			edge_indices.resize(even_len)
		var max_idx: int = maxi(0, v_count - 1)
		for ei: int in range(edge_indices.size()):
			var ev: int = edge_indices[ei]
			if ev < 0:
				edge_indices[ei] = 0
			elif ev > max_idx:
				edge_indices[ei] = max_idx

	if v_count <= 0 or (indices.is_empty() and edge_indices.size() < 2):
		entry.mesh_instance.mesh = null
		entry.wire_instance.mesh = null
		entry.collider.shape = null
		return object_id

	# Cache topology & UVs for sub-object picking & Phase 5 3D Texture Painting
	entry.raw_vertices = vertices
	entry.raw_uvs = uvs
	entry.raw_indices = indices
	_rebuild_unique_topology(entry, vertices, edge_indices)

	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	if normals.size() == v_count:
		arrays[Mesh.ARRAY_NORMAL] = normals
	if uvs.size() == v_count:
		arrays[Mesh.ARRAY_TEX_UV] = uvs
	if colors.size() == v_count:
		arrays[Mesh.ARRAY_COLOR] = colors
	arrays[Mesh.ARRAY_INDEX] = indices

	if indices.is_empty():
		entry.mesh_instance.mesh = null
	else:
		var solid_mesh := ArrayMesh.new()
		solid_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
		solid_mesh.surface_set_material(0, entry.solid_material)
		entry.mesh_instance.mesh = solid_mesh

	if edge_indices.size() >= 2:
		var wire_arrays: Array = []
		wire_arrays.resize(Mesh.ARRAY_MAX)
		wire_arrays[Mesh.ARRAY_VERTEX] = vertices
		wire_arrays[Mesh.ARRAY_INDEX] = edge_indices
		var wire_mesh := ArrayMesh.new()
		wire_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, wire_arrays)
		wire_mesh.surface_set_material(0, entry.wire_material)
		entry.wire_instance.mesh = wire_mesh
	else:
		entry.wire_instance.mesh = null

	if indices.is_empty():
		entry.collider.shape = null
	else:
		_rebuild_collider(entry, vertices, indices)
	_update_entry_visual_state(entry)

	if object_id == _selected_id:
		_sanitize_subobject_selection(entry)
		_refresh_subobject_overlays()

	return object_id


func _rebuild_unique_topology(
	entry: MeshEntry,
	vertices: PackedVector3Array,
	edge_indices: PackedInt32Array
) -> void:
	var vert_map: Dictionary = {} # quantized Vector3i -> unique_idx
	var uniq := PackedVector3Array()
	var loop_to_uniq := PackedInt32Array()
	loop_to_uniq.resize(vertices.size())

	for i in range(vertices.size()):
		var v: Vector3 = vertices[i]
		var key := Vector3i(int(round(v.x * 2000.0)), int(round(v.y * 2000.0)), int(round(v.z * 2000.0)))
		if vert_map.has(key):
			loop_to_uniq[i] = int(vert_map[key])
		else:
			var uid: int = uniq.size()
			vert_map[key] = uid
			uniq.append(v)
			loop_to_uniq[i] = uid

	entry.unique_verts = uniq
	entry.loop_to_unique = loop_to_uniq
	entry.unique_edges.clear()
	entry.unique_edge_set.clear()

	var e_len: int = edge_indices.size()
	var i: int = 0
	while i + 1 < e_len:
		var a: int = edge_indices[i]
		var b: int = edge_indices[i + 1]
		i += 2
		if a < 0 or b < 0 or a >= loop_to_uniq.size() or b >= loop_to_uniq.size():
			continue
		var ua: int = loop_to_uniq[a]
		var ub: int = loop_to_uniq[b]
		if ua == ub:
			continue
		var lo: int = mini(ua, ub)
		var hi: int = maxi(ua, ub)
		var ekey := Vector2i(lo, hi)
		if not entry.unique_edge_set.has(ekey):
			entry.unique_edge_set[ekey] = true
			entry.unique_edges.append(ekey)


func _rebuild_collider(
	entry: MeshEntry,
	vertices: PackedVector3Array,
	indices: PackedInt32Array
) -> void:
	var tri_faces := PackedVector3Array()
	tri_faces.resize(indices.size())
	var v_len: int = vertices.size()
	for i in range(indices.size()):
		var vi: int = indices[i]
		if vi >= 0 and vi < v_len:
			tri_faces[i] = vertices[vi]
	var shape := ConcavePolygonShape3D.new()
	shape.set_faces(tri_faces)
	entry.collider.shape = shape


# ---------------------------------------------------------------------------
# Authoritative Scene State (Transforms, Materials, Cameras, Lights, Rigs)
# ---------------------------------------------------------------------------

func apply_scene_state(state: Dictionary) -> void:
	var epoch: String = str(state.get("host_epoch", state.get("scene_epoch", "")))
	var st_rev: int = int(state.get("revision", -1))
	if (not epoch.is_empty() and epoch != _scene_epoch) or (st_rev > 0 and _last_scene_revision > 0 and st_rev < _last_scene_revision):
		for e_val in _entries.values():
			var me: MeshEntry = e_val as MeshEntry
			if me != null:
				me.revision = 0
		_scene_epoch = epoch
		_last_scene_revision = maxi(0, st_rev)
	elif st_rev > _last_scene_revision:
		_last_scene_revision = st_rev
	_last_objects_meta.clear()
	_last_outliner = state.get("outliner", []) if state.get("outliner") is Array else []
	_last_collections = state.get("collections", []) if state.get("collections") is Array else []
	_last_cameras = state.get("cameras", []) if state.get("cameras") is Array else []
	if state.get("gp_strokes") is Array:
		rebuild_gp3_strokes(state.get("gp_strokes"))

	var removed: Variant = state.get("removed", [])
	if removed is Array:
		for rid in removed:
			remove_object(str(rid))

	var live_ids: Dictionary = {}
	var objects: Variant = state.get("objects", [])
	if objects is Array:
		for item in objects:
			if not (item is Dictionary):
				continue
			var oid: String = str(item.get("object_id", ""))
			if oid.is_empty():
				continue
			_last_objects_meta[oid] = item
			live_ids[oid] = true
			if _entries.has(oid):
				var entry: MeshEntry = _entries[oid]
				if not is_actively_grabbed(oid):
					var pos_arr: Variant = item.get("pos", null)
					if pos_arr is Array and pos_arr.size() == 3:
						entry.root.position = Vector3(float(pos_arr[0]), float(pos_arr[1]), float(pos_arr[2]))
					var rot_arr: Variant = item.get("rot", null)
					if rot_arr is Array and rot_arr.size() == 4:
						entry.root.quaternion = Quaternion(
							float(rot_arr[0]), float(rot_arr[1]), float(rot_arr[2]), float(rot_arr[3])
						).normalized()
					var scl_arr: Variant = item.get("scale", null)
					if scl_arr is Array and scl_arr.size() == 3:
						entry.root.scale = Vector3(
							_safe_scale_axis(float(scl_arr[0])),
							_safe_scale_axis(float(scl_arr[1])),
							_safe_scale_axis(float(scl_arr[2]))
						)
				var mat_meta: Variant = item.get("material", null)
				if mat_meta is Dictionary:
					_apply_material_metadata(entry, mat_meta)
				entry.root.visible = bool(item.get("visible", true))
				entry.is_cutter = bool(item.get("is_cutter", false))
				if item.has("modifiers_rna") and item["modifiers_rna"] is Array:
					entry.modifiers_rna = item["modifiers_rna"]
				if item.has("shape_keys") and item["shape_keys"] is Array:
					entry.shape_keys = item["shape_keys"]
				_update_entry_visual_state(entry)

	for existing_id in _entries.keys():
		if not live_ids.has(existing_id):
			remove_object(str(existing_id))

	if state.has("outliner") and state["outliner"] is Array:
		_outliner_cache = state["outliner"]
	if state.has("cameras") and state["cameras"] is Array:
		_rebuild_scene_cameras(state["cameras"])
	if state.has("lights") and state["lights"] is Array:
		_rebuild_scene_lights(state["lights"])
	if state.has("armatures") and state["armatures"] is Array:
		for arm_item in state["armatures"]:
			if arm_item is Dictionary:
				var aid: String = str(arm_item.get("id", arm_item.get("name", "")))
				if not aid.is_empty():
					_last_objects_meta[aid] = {
						"object_id": aid,
						"name": aid,
						"obj_type": "ARMATURE",
						"pos": arm_item.get("pos", [0.0, 0.0, 0.0]),
						"rot": arm_item.get("rot", [0.0, 0.0, 0.0, 1.0]),
						"scale": arm_item.get("scale", [1.0, 1.0, 1.0]),
						"mode": str(arm_item.get("mode", "OBJECT")),
						"active_bone": str(arm_item.get("active_bone", "")),
						"selected_bones": arm_item.get("selected_bones", []),
						"selected_part": str(arm_item.get("selected_part", "body")),
						"x_mirror": bool(arm_item.get("x_mirror", false)),
						"bones": arm_item.get("bones", []),
						"constraints": arm_item.get("constraints", []),
					}
		_rebuild_scene_armatures(state["armatures"])

	# Re-evaluate selected entry visuals after all transforms settle so shapes moving into/out of
	# other shapes immediately toggle nested X-ray selection rim & wireframe highlighting.
	for sid_v in _selected_ids:
		if _entries.has(sid_v):
			_update_entry_visual_state(_entries[sid_v])
	if not _selected_id.is_empty() and not (_selected_id in _selected_ids) and _entries.has(_selected_id):
		_update_entry_visual_state(_entries[_selected_id])

	_emit_active_metadata()


func _apply_material_metadata(entry: MeshEntry, meta: Dictionary) -> void:
	var c_arr: Variant = meta.get("color", null)
	if c_arr is Array and c_arr.size() >= 3:
		entry.base_color = Color(float(c_arr[0]), float(c_arr[1]), float(c_arr[2]), float(c_arr[3] if c_arr.size() > 3 else 1.0))

	entry.solid_material.metallic = clampf(float(meta.get("metallic", 0.05)), 0.0, 1.0)
	entry.solid_material.metallic_specular = 0.60
	entry.solid_material.roughness = clampf(float(meta.get("roughness", 0.45)), 0.04, 1.0)
	var em: float = float(meta.get("emission", 0.0))
	if em > 0.01:
		entry.solid_material.emission_enabled = true
		entry.solid_material.emission = entry.base_color.linear_to_srgb()
		entry.solid_material.emission_energy_multiplier = em
	else:
		entry.solid_material.emission_enabled = false

	var tex_type: String = str(meta.get("texture_type", "solid"))
	entry.texture_type = tex_type
	if tex_type == "solid":
		if entry.paint_texture != null:
			entry.solid_material.albedo_texture = entry.paint_texture
			entry.solid_material.albedo_color = Color.WHITE
			entry.solid_material.uv1_triplanar = false
		else:
			entry.solid_material.albedo_texture = null
			entry.solid_material.albedo_color = entry.base_color.linear_to_srgb()
	else:
		entry.solid_material.albedo_texture = _get_or_build_procedural_texture(tex_type, entry.base_color)
		entry.solid_material.albedo_color = Color.WHITE
		entry.solid_material.uv1_triplanar = true
		entry.solid_material.uv1_scale = Vector3.ONE * maxf(0.5, float(meta.get("texture_scale", 5.0)) * 0.35)


func _get_or_build_procedural_texture(tex_type: String, base_col: Color) -> ImageTexture:
	var key: String = "%s_%s" % [tex_type, base_col.to_html(false)]
	if _proc_tex_cache.has(key):
		return _proc_tex_cache[key]

	var sz: int = 128
	var img := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	var dark: Color = base_col.darkened(0.68)

	for y in range(sz):
		for x in range(sz):
			var c: Color = base_col
			match tex_type:
				"checker":
					var cx: int = (x / 16) % 2
					var cy: int = (y / 16) % 2
					c = base_col if ((cx + cy) % 2 == 0) else dark
				"brick":
					var row: int = y / 16
					var bx: int = (x + (16 if row % 2 == 1 else 0)) % 32
					var by: int = y % 16
					c = dark if (bx < 2 or by < 2) else base_col
				"voronoi":
					var gx: float = fmod(float(x), 32.0) - 16.0
					var gy: float = fmod(float(y), 32.0) - 16.0
					var d: float = clampf(Vector2(gx, gy).length() / 22.0, 0.0, 1.0)
					c = base_col.lerp(dark, d)
				"noise":
					var v: float = 0.5 + 0.5 * sin(float(x) * 0.23 + cos(float(y) * 0.19) * 2.4) * cos(float(y) * 0.27 - sin(float(x) * 0.15) * 2.1)
					c = dark.lerp(base_col, clampf(v, 0.0, 1.0))
			img.set_pixel(x, y, c)

	var tex := ImageTexture.create_from_image(img)
	_proc_tex_cache[key] = tex
	return tex


# ---------------------------------------------------------------------------
# Sub-Object Selection Mode API (OBJECT / VERTEX / EDGE / FACE)
# ---------------------------------------------------------------------------

func set_selection_mode(mode: String) -> void:
	var m: String = mode.to_lower().strip_edges()
	if not (m in ["object", "vertex", "edge", "face"]):
		m = "object"
	_selection_mode = m
	clear_subobject_selection()
	for oid in _entries.keys():
		_update_entry_visual_state(_entries[oid])
	_refresh_subobject_overlays()


func get_selection_mode() -> String:
	return _selection_mode


func clear_subobject_selection() -> void:
	_sel_vert_indices.clear()
	_sel_edge_indices.clear()
	_sel_faces.clear()
	_refresh_subobject_overlays()


func get_subobject_selection_count() -> int:
	match _selection_mode:
		"vertex":
			return _sel_vert_indices.size()
		"edge":
			return _sel_edge_indices.size()
		"face":
			return _sel_faces.size()
		_:
			return 0 if _selected_id.is_empty() else 1


func pick_subobject_by_ray(
	object_id: String,
	ray_origin: Vector3,
	ray_dir: Vector3,
	multi_select: bool = false,
	max_world_dist: float = 0.048
) -> Dictionary:
	## Direct world-space ray-to-vertex / ray-to-edge precision picker for Edit Mode Point Select.
	## Eliminates missed corner-vertex hits and guarantees picks resolve to the exact hovered vertex/edge (never mesh origin!).
	if not _entries.has(object_id):
		return {"hit": false}
	var entry: MeshEntry = _entries[object_id]
	var unit_d: Vector3 = ray_dir.normalized()
	var obj_xf: Transform3D = entry.root.global_transform
	var best_d: float = maxf(0.015, max_world_dist)
	var best_t: float = INF
	var best_world_pt: Vector3 = Vector3.ZERO

	if _selection_mode == "vertex":
		if entry.unique_verts.is_empty():
			return {"hit": false}
		var best_vi: int = -1
		for i in range(entry.unique_verts.size()):
			var wp: Vector3 = obj_xf * entry.unique_verts[i]
			var t: float = (wp - ray_origin).dot(unit_d)
			if t <= 0.02:
				continue
			var d: float = (ray_origin + unit_d * t).distance_to(wp)
			if d <= best_d and (d < best_d * 0.72 or t < best_t):
				best_d = d
				best_t = t
				best_vi = i
				best_world_pt = wp
		if best_vi < 0:
			return {"hit": false}
		if object_id != _selected_id:
			set_selected_object(object_id)
		if not multi_select:
			_sel_vert_indices.clear()
		var existing: int = _sel_vert_indices.find(best_vi)
		if existing >= 0:
			_sel_vert_indices.remove_at(existing)
		else:
			_sel_vert_indices.append(best_vi)
		_refresh_subobject_overlays()
		return {"hit": true, "world_pos": best_world_pt, "index": best_vi}

	if _selection_mode == "edge":
		if entry.unique_edges.is_empty():
			return {"hit": false}
		var best_ei: int = -1
		for i in range(entry.unique_edges.size()):
			var ep: Vector2i = entry.unique_edges[i]
			var wa: Vector3 = obj_xf * entry.unique_verts[ep.x]
			var wb: Vector3 = obj_xf * entry.unique_verts[ep.y]
			var wmid: Vector3 = (wa + wb) * 0.5
			var t_mid: float = (wmid - ray_origin).dot(unit_d)
			if t_mid <= 0.02:
				continue
			var ray_pt: Vector3 = ray_origin + unit_d * t_mid
			var closest_seg: Vector3 = Geometry3D.get_closest_point_to_segment(ray_pt, wa, wb)
			var t_cl: float = (closest_seg - ray_origin).dot(unit_d)
			if t_cl <= 0.02:
				continue
			var d: float = (ray_origin + unit_d * t_cl).distance_to(closest_seg)
			if d <= best_d and (d < best_d * 0.72 or t_cl < best_t):
				best_d = d
				best_t = t_cl
				best_ei = i
				best_world_pt = closest_seg
		if best_ei < 0:
			return {"hit": false}
		if object_id != _selected_id:
			set_selected_object(object_id)
		if not multi_select:
			_sel_edge_indices.clear()
		var existing_e: int = _sel_edge_indices.find(best_ei)
		if existing_e >= 0:
			_sel_edge_indices.remove_at(existing_e)
		else:
			_sel_edge_indices.append(best_ei)
		_refresh_subobject_overlays()
		return {"hit": true, "world_pos": best_world_pt, "index": best_ei}

	return {"hit": false}


func pick_subobject_at_world_point(
	object_id: String,
	world_hit: Vector3,
	world_normal: Vector3,
	multi_select: bool = false
) -> bool:
	if not _entries.has(object_id):
		return false
	if object_id != _selected_id:
		set_selected_object(object_id)

	var entry: MeshEntry = _entries[object_id]
	var inv_xform: Transform3D = entry.root.global_transform.affine_inverse()
	var local_hit: Vector3 = inv_xform * world_hit
	var local_normal: Vector3 = (inv_xform.basis * world_normal).normalized()
	var aabb_diag: float = 1.0
	if entry.mesh_instance.mesh != null:
		aabb_diag = maxf(0.2, entry.mesh_instance.mesh.get_aabb().size.length())

	if _selection_mode == "vertex":
		if entry.unique_verts.is_empty():
			return false
		# Tight precision radius so clicking the middle of a face never grabs a distant vertex.
		var max_v_dist: float = clampf(aabb_diag * 0.14, 0.04, 0.18)
		var best_vi: int = -1
		var best_d2: float = max_v_dist * max_v_dist
		for i in range(entry.unique_verts.size()):
			var d2: float = entry.unique_verts[i].distance_squared_to(local_hit)
			if d2 < best_d2:
				best_d2 = d2
				best_vi = i
		if best_vi < 0:
			return false
		if not multi_select:
			_sel_vert_indices.clear()
		var existing: int = _sel_vert_indices.find(best_vi)
		if existing >= 0:
			_sel_vert_indices.remove_at(existing)
		else:
			_sel_vert_indices.append(best_vi)
		_refresh_subobject_overlays()
		return true

	if _selection_mode == "edge":
		if entry.unique_edges.is_empty():
			return false
		var max_e_dist: float = clampf(aabb_diag * 0.12, 0.035, 0.15)
		var best_ei: int = -1
		var best_d2: float = max_e_dist * max_e_dist
		for i in range(entry.unique_edges.size()):
			var ep: Vector2i = entry.unique_edges[i]
			var a: Vector3 = entry.unique_verts[ep.x]
			var b: Vector3 = entry.unique_verts[ep.y]
			var closest: Vector3 = Geometry3D.get_closest_point_to_segment(local_hit, a, b)
			var d2: float = closest.distance_squared_to(local_hit)
			if d2 < best_d2:
				best_d2 = d2
				best_ei = i
		if best_ei < 0:
			return false
		if not multi_select:
			_sel_edge_indices.clear()
		var existing_e: int = _sel_edge_indices.find(best_ei)
		if existing_e >= 0:
			_sel_edge_indices.remove_at(existing_e)
		else:
			_sel_edge_indices.append(best_ei)
		_refresh_subobject_overlays()
		return true

	if _selection_mode == "face":
		var face_data: Dictionary = _find_coplanar_face_at(entry, local_hit, local_normal)
		if face_data.is_empty():
			return false
		if not multi_select:
			_sel_faces.clear()
		var center_v: Vector3 = face_data["center"]
		var removed_dup: bool = false
		for fi in range(_sel_faces.size()):
			if (_sel_faces[fi]["center"] as Vector3).distance_to(center_v) < 0.012:
				_sel_faces.remove_at(fi)
				removed_dup = true
				break
		if not removed_dup:
			_sel_faces.append(face_data)
		_refresh_subobject_overlays()
		return true

	return false


func _point_in_triangle_dist2(p: Vector3, a: Vector3, b: Vector3, c: Vector3) -> float:
	# Exact point-to-triangle distance squared (checks barycentric interior + 3 edges).
	var ab: Vector3 = b - a
	var ac: Vector3 = c - a
	var n: Vector3 = ab.cross(ac)
	var n_len2: float = n.length_squared()
	if n_len2 < 1e-10:
		return p.distance_squared_to(a)
	var plane_dist: float = (p - a).dot(n) / sqrt(n_len2)
	var proj: Vector3 = p - (n / sqrt(n_len2)) * plane_dist

	var v0: Vector3 = ac
	var v1: Vector3 = ab
	var v2: Vector3 = proj - a
	var d00: float = v0.dot(v0)
	var d01: float = v0.dot(v1)
	var d11: float = v1.dot(v1)
	var d20: float = v2.dot(v0)
	var d21: float = v2.dot(v1)
	var denom: float = d00 * d11 - d01 * d01
	if absf(denom) > 1e-10:
		var u: float = (d11 * d20 - d01 * d21) / denom
		var v: float = (d00 * d21 - d01 * d20) / denom
		if u >= -0.001 and v >= -0.001 and (u + v) <= 1.001:
			return plane_dist * plane_dist

	var e0: Vector3 = Geometry3D.get_closest_point_to_segment(p, a, b)
	var e1: Vector3 = Geometry3D.get_closest_point_to_segment(p, b, c)
	var e2: Vector3 = Geometry3D.get_closest_point_to_segment(p, c, a)
	return minf(p.distance_squared_to(e0), minf(p.distance_squared_to(e1), p.distance_squared_to(e2)))


func _find_coplanar_face_at(entry: MeshEntry, local_hit: Vector3, local_normal: Vector3) -> Dictionary:
	## Exact single-polygon face picker: finds the exact hit triangle via point-in-triangle
	## distance, then flood-fills ONLY across internal triangulation diagonals (edges NOT in
	## Blender's unique_edge_set) so a quad/n-gon selects cleanly without leaking into neighbors!
	var verts: PackedVector3Array = entry.raw_vertices
	var idxs: PackedInt32Array = entry.raw_indices
	var l2u: PackedInt32Array = entry.loop_to_unique
	if idxs.size() < 3 or l2u.size() != verts.size():
		return {}

	var best_tri: int = -1
	var best_score: float = INF
	var tri_count: int = idxs.size() / 3
	for t in range(tri_count):
		var a: Vector3 = verts[idxs[t * 3]]
		var b: Vector3 = verts[idxs[t * 3 + 1]]
		var c: Vector3 = verts[idxs[t * 3 + 2]]
		var n: Vector3 = (c - a).cross(b - a).normalized()
		if n.dot(local_normal) < 0.25:
			continue
		var d2: float = _point_in_triangle_dist2(local_hit, a, b, c)
		var score: float = d2 + maxf(0.0, 1.0 - n.dot(local_normal)) * 0.02
		if score < best_score:
			best_score = score
			best_tri = t

	if best_tri < 0 or best_score > 0.035:
		return {}
	# Reject faces whose plane is significantly behind the raycast hit surface
	var hit_a: Vector3 = verts[idxs[best_tri * 3]]
	var hit_b: Vector3 = verts[idxs[best_tri * 3 + 1]]
	var hit_c: Vector3 = verts[idxs[best_tri * 3 + 2]]
	var hit_n: Vector3 = (hit_c - hit_a).cross(hit_b - hit_a).normalized()
	if hit_n.dot(local_normal) < 0.45 or absf((local_hit - hit_a).dot(hit_n)) > 0.05:
		return {}

	# Build adjacency across ONLY internal (non-Blender-edge) diagonals!
	var diag_to_tris: Dictionary = {} # Vector2i -> Array[int]
	for t in range(tri_count):
		var u0: int = l2u[idxs[t * 3]]
		var u1: int = l2u[idxs[t * 3 + 1]]
		var u2: int = l2u[idxs[t * 3 + 2]]
		for pair in [[u0, u1], [u1, u2], [u2, u0]]:
			var lo: int = mini(int(pair[0]), int(pair[1]))
			var hi: int = maxi(int(pair[0]), int(pair[1]))
			var ekey := Vector2i(lo, hi)
			if not entry.unique_edge_set.has(ekey):
				if not diag_to_tris.has(ekey):
					diag_to_tris[ekey] = []
				(diag_to_tris[ekey] as Array).append(t)

	# BFS flood-fill from best_tri strictly across internal diagonals of the SAME Blender polygon.
	var visited: Dictionary = {best_tri: true}
	var queue: Array[int] = [best_tri]
	var face_tris := PackedVector3Array()
	var tri_indices: Array[int] = []
	var sum_ctr: Vector3 = Vector3.ZERO
	var count_t: int = 0

	var ta: Vector3 = verts[idxs[best_tri * 3]]
	var tb: Vector3 = verts[idxs[best_tri * 3 + 1]]
	var tc: Vector3 = verts[idxs[best_tri * 3 + 2]]
	var seed_n: Vector3 = (tc - ta).cross(tb - ta).normalized()

	while not queue.is_empty():
		var cur: int = queue.pop_front()
		tri_indices.append(cur)
		var a: Vector3 = verts[idxs[cur * 3]]
		var b: Vector3 = verts[idxs[cur * 3 + 1]]
		var c: Vector3 = verts[idxs[cur * 3 + 2]]
		face_tris.append(a)
		face_tris.append(b)
		face_tris.append(c)
		sum_ctr += (a + b + c) / 3.0
		count_t += 1

		var u0: int = l2u[idxs[cur * 3]]
		var u1: int = l2u[idxs[cur * 3 + 1]]
		var u2: int = l2u[idxs[cur * 3 + 2]]
		for pair in [[u0, u1], [u1, u2], [u2, u0]]:
			var ekey := Vector2i(mini(int(pair[0]), int(pair[1])), maxi(int(pair[0]), int(pair[1])))
			if diag_to_tris.has(ekey):
				for nb in (diag_to_tris[ekey] as Array):
					var nb_i: int = int(nb)
					if not visited.has(nb_i):
						visited[nb_i] = true
						queue.append(nb_i)

	if count_t == 0:
		return {}
	return {
		"center": sum_ctr / float(count_t),
		"normal": seed_n,
		"tris": face_tris,
		"tri_indices": tri_indices,
	}


func select_subobjects_in_sphere(
	object_id: String,
	world_center: Vector3,
	world_radius: float,
	remove_mode: bool = false
) -> int:
	if not _entries.has(object_id):
		return 0
	var entry: MeshEntry = _entries[object_id]
	var inv_xform: Transform3D = entry.root.global_transform.affine_inverse()
	var local_center: Vector3 = inv_xform * world_center
	var avg_s: float = maxf(0.01, (entry.root.global_basis.get_scale().x + entry.root.global_basis.get_scale().y + entry.root.global_basis.get_scale().z) / 3.0)
	var r_local: float = maxf(0.01, world_radius / avg_s)
	var r2: float = r_local * r_local
	var changed: int = 0

	if _selection_mode == "vertex":
		for i in range(entry.unique_verts.size()):
			if entry.unique_verts[i].distance_squared_to(local_center) <= r2:
				var idx: int = _sel_vert_indices.find(i)
				if remove_mode:
					if idx >= 0:
						_sel_vert_indices.remove_at(idx)
						changed += 1
				elif idx < 0:
					_sel_vert_indices.append(i)
					changed += 1
	elif _selection_mode == "edge":
		for i in range(entry.unique_edges.size()):
			var ep: Vector2i = entry.unique_edges[i]
			var mid: Vector3 = (entry.unique_verts[ep.x] + entry.unique_verts[ep.y]) * 0.5
			if mid.distance_squared_to(local_center) <= r2:
				var idx: int = _sel_edge_indices.find(i)
				if remove_mode:
					if idx >= 0:
						_sel_edge_indices.remove_at(idx)
						changed += 1
				elif idx < 0:
					_sel_edge_indices.append(i)
					changed += 1
	elif _selection_mode == "face":
		var verts: PackedVector3Array = entry.raw_vertices
		var idxs: PackedInt32Array = entry.raw_indices
		var tri_count: int = idxs.size() / 3
		for t in range(tri_count):
			var a: Vector3 = verts[idxs[t * 3]]
			var b: Vector3 = verts[idxs[t * 3 + 1]]
			var c: Vector3 = verts[idxs[t * 3 + 2]]
			var ctr: Vector3 = (a + b + c) / 3.0
			if ctr.distance_squared_to(local_center) <= r2:
				var n: Vector3 = (c - a).cross(b - a).normalized()
				var fdata: Dictionary = _find_coplanar_face_at(entry, ctr, n)
				if fdata.is_empty():
					continue
				var fc: Vector3 = fdata["center"]
				var found_i: int = -1
				for fi in range(_sel_faces.size()):
					if (_sel_faces[fi]["center"] as Vector3).distance_to(fc) < 0.012:
						found_i = fi
						break
				if remove_mode:
					if found_i >= 0:
						_sel_faces.remove_at(found_i)
						changed += 1
				elif found_i < 0:
					_sel_faces.append(fdata)
					changed += 1

	if changed > 0:
		_refresh_subobject_overlays()
	return changed


func get_selection_params() -> Dictionary:
	var out: Dictionary = {"selection_mode": _selection_mode}
	if not _entries.has(_selected_id):
		return out
	var entry: MeshEntry = _entries[_selected_id]

	if _selection_mode == "vertex":
		var pts: Array = []
		for vi in _sel_vert_indices:
			if vi >= 0 and vi < entry.unique_verts.size():
				var v: Vector3 = entry.unique_verts[vi]
				pts.append([v.x, v.y, v.z])
		out["selected_points"] = pts
	elif _selection_mode == "edge":
		var edges_arr: Array = []
		for ei in _sel_edge_indices:
			if ei >= 0 and ei < entry.unique_edges.size():
				var ep: Vector2i = entry.unique_edges[ei]
				var a: Vector3 = entry.unique_verts[ep.x]
				var b: Vector3 = entry.unique_verts[ep.y]
				edges_arr.append([[a.x, a.y, a.z], [b.x, b.y, b.z]])
		out["selected_edges"] = edges_arr
	elif _selection_mode == "face":
		var faces_arr: Array = []
		for f in _sel_faces:
			var c: Vector3 = f["center"]
			var n: Vector3 = f["normal"]
			faces_arr.append({"center": [c.x, c.y, c.z], "normal": [n.x, n.y, n.z]})
		out["selected_faces"] = faces_arr
	return out


func get_selection_pivot_world() -> Vector3:
	if not _entries.has(_selected_id):
		return Vector3(0.0, 1.0, 0.0)
	var entry: MeshEntry = _entries[_selected_id]
	var acc := Vector3.ZERO
	var count: int = 0
	if _selection_mode == "vertex":
		for vi in _sel_vert_indices:
			if vi >= 0 and vi < entry.unique_verts.size():
				acc += entry.unique_verts[vi]
				count += 1
	elif _selection_mode == "edge":
		for ei in _sel_edge_indices:
			if ei >= 0 and ei < entry.unique_edges.size():
				var ep: Vector2i = entry.unique_edges[ei]
				acc += (entry.unique_verts[ep.x] + entry.unique_verts[ep.y]) * 0.5
				count += 1
	elif _selection_mode == "face":
		for f in _sel_faces:
			acc += f["center"] as Vector3
			count += 1
	if count > 0:
		return entry.root.global_transform * (acc / float(count))
	return get_object_aabb_world(_selected_id).get_center()


# ---------------------------------------------------------------------------
# Sub-Object Visual Overlays
# ---------------------------------------------------------------------------

func set_proportional_visual(enabled: bool, radius_world: float, has_active_subsel: bool = false) -> void:
	if _prop_sphere == null:
		return
	var any_sub: bool = has_active_subsel or (get_subobject_selection_count() > 0)
	if not enabled or _selection_mode == "object" or _selected_id.is_empty() or not any_sub:
		_prop_sphere.visible = false
		return
	_prop_sphere.visible = true
	_prop_sphere.global_position = get_selection_pivot_world()
	var r: float = clampf(radius_world, 0.05, 1.50)
	_prop_sphere.global_basis = Basis.from_scale(Vector3.ONE * r)


func apply_edge_loop_result(object_id: String, loop_edges: Array) -> void:
	if not _entries.has(object_id):
		return
	set_selected_object(object_id)
	_selection_mode = "edge"
	_sel_edge_indices.clear()
	var entry: MeshEntry = _entries[object_id]
	for pair in loop_edges:
		if not (pair is Array) or pair.size() != 2:
			continue
		var pa_arr: Array = pair[0]
		var pb_arr: Array = pair[1]
		var a := Vector3(float(pa_arr[0]), float(pa_arr[1]), float(pa_arr[2]))
		var b := Vector3(float(pb_arr[0]), float(pb_arr[1]), float(pb_arr[2]))
		var best_ei: int = -1
		var best_d2: float = INF
		for ei in range(entry.unique_edges.size()):
			var ep: Vector2i = entry.unique_edges[ei]
			var u: Vector3 = entry.unique_verts[ep.x]
			var v: Vector3 = entry.unique_verts[ep.y]
			var d2: float = minf(u.distance_squared_to(a) + v.distance_squared_to(b), u.distance_squared_to(b) + v.distance_squared_to(a))
			if d2 < best_d2:
				best_d2 = d2
				best_ei = ei
		if best_ei >= 0 and _sel_edge_indices.find(best_ei) < 0:
			_sel_edge_indices.append(best_ei)
	_refresh_subobject_overlays()


func _emit_active_metadata() -> void:
	var mods: Array = []
	var skeys: Array = []
	if _entries.has(_selected_id):
		var e: MeshEntry = _entries[_selected_id]
		mods = e.modifiers_rna
		skeys = e.shape_keys
	scene_metadata_updated.emit(_outliner_cache, mods, skeys)


func _build_subobject_visualizers() -> void:
	_prop_sphere = MeshInstance3D.new()
	_prop_sphere.name = "ProportionalFalloffSphere"
	var psm := SphereMesh.new()
	psm.radius = 1.0
	psm.height = 2.0
	psm.radial_segments = 24
	psm.rings = 14
	_prop_sphere.mesh = psm
	_prop_sphere.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var pmat := StandardMaterial3D.new()
	pmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	pmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	pmat.cull_mode = BaseMaterial3D.CULL_BACK
	pmat.albedo_color = Color(1.0, 0.72, 0.22, 0.09)
	_prop_sphere.material_override = pmat
	_prop_sphere.visible = false
	add_child(_prop_sphere)
	_vert_multimesh = MultiMeshInstance3D.new()
	_vert_multimesh.name = "VertexNodesOverlay"
	_vert_multimesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	var sphere := SphereMesh.new()
	sphere.radius = 0.011
	sphere.height = 0.022
	sphere.radial_segments = 10
	sphere.rings = 6
	mm.mesh = sphere
	_vert_multimesh.multimesh = mm
	var vmat := StandardMaterial3D.new()
	vmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	vmat.vertex_color_use_as_albedo = true
	vmat.no_depth_test = true
	_vert_multimesh.material_override = vmat
	_vert_multimesh.visible = false
	add_child(_vert_multimesh)

	_edge_immediate = ImmediateMesh.new()
	_edge_highlight = MeshInstance3D.new()
	_edge_highlight.name = "EdgeSelectionOverlay"
	_edge_highlight.mesh = _edge_immediate
	_edge_highlight.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var emat := StandardMaterial3D.new()
	emat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	emat.albedo_color = Color(1.0, 0.55, 0.05)
	emat.no_depth_test = true
	_edge_highlight.material_override = emat
	_edge_highlight.visible = false
	add_child(_edge_highlight)

	_face_immediate = ImmediateMesh.new()
	_face_highlight = MeshInstance3D.new()
	_face_highlight.name = "FaceSelectionOverlay"
	_face_highlight.mesh = _face_immediate
	_face_highlight.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var fmat := StandardMaterial3D.new()
	fmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	fmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	fmat.cull_mode = BaseMaterial3D.CULL_DISABLED
	fmat.albedo_color = Color(1.0, 0.58, 0.12, 0.48)
	_face_highlight.material_override = fmat
	_face_highlight.visible = false
	add_child(_face_highlight)


func set_active_grab_id(object_id: String) -> void:
	_active_grab_id = object_id
	_active_grab_ids.clear()
	if not object_id.is_empty():
		_active_grab_ids[object_id] = true


func set_active_grab_ids(ids: Array[String]) -> void:
	_active_grab_ids.clear()
	_active_grab_id = ""
	for oid in ids:
		if not oid.is_empty():
			_active_grab_ids[oid] = true
			if _active_grab_id.is_empty():
				_active_grab_id = oid


func is_actively_grabbed(oid: String) -> bool:
	return (not oid.is_empty()) and (oid == _active_grab_id or _active_grab_ids.has(oid))


func get_bound_armature_id(oid: String) -> String:
	if oid.is_empty():
		return ""
	var meta: Dictionary = get_object_meta(oid)
	if str(meta.get("obj_type", "")).to_upper() == "ARMATURE":
		return oid
	var ba: String = str(meta.get("bound_armature", ""))
	if not ba.is_empty():
		return ba
	var par: String = str(meta.get("parent", ""))
	if not par.is_empty() and str(get_object_meta(par).get("obj_type", "")).to_upper() == "ARMATURE":
		return par
	return ""


func get_first_armature_id() -> String:
	for k in _armature_nodes.keys():
		return str(k)
	return ""


func get_skinned_mesh_for_armature(arm_oid: String) -> String:
	if arm_oid.is_empty():
		return ""
	var meta: Dictionary = get_object_meta(arm_oid)
	if str(meta.get("obj_type", "")).to_upper() == "MESH":
		return arm_oid
	for k in _entries.keys():
		var oid: String = str(k)
		if get_bound_armature_id(oid) == arm_oid:
			return oid
	for k in _last_objects_meta.keys():
		var oid2: String = str(k)
		if get_bound_armature_id(oid2) == arm_oid and str(get_object_meta(oid2).get("obj_type", "")).to_upper() == "MESH":
			return oid2
	return ""


func offset_selected_faces_local(object_id: String, delta_world_root: Vector3) -> void:
	if _selection_mode != "face" or _sel_faces.is_empty() or not _entries.has(object_id):
		return
	var entry: MeshEntry = _entries[object_id]
	var delta_local: Vector3 = entry.root.transform.basis.inverse() * delta_world_root
	for f in _sel_faces:
		f["center"] = (f["center"] as Vector3) + delta_local
		var tris: PackedVector3Array = f["tris"]
		for i in range(tris.size()):
			tris[i] = tris[i] + delta_local
		f["tris"] = tris
	_refresh_subobject_overlays()


func _sanitize_subobject_selection(entry: MeshEntry) -> void:
	var kept_v: Array[int] = []
	for vi in _sel_vert_indices:
		if vi >= 0 and vi < entry.unique_verts.size():
			kept_v.append(vi)
	_sel_vert_indices = kept_v

	var kept_e: Array[int] = []
	for ei in _sel_edge_indices:
		if ei >= 0 and ei < entry.unique_edges.size():
			kept_e.append(ei)
	_sel_edge_indices = kept_e

	# Recompute selected face centers/normals/triangles directly from updated mesh vertices
	# so continuous face drags NEVER send stale pre-move centers that grab faces behind!
	var verts: PackedVector3Array = entry.raw_vertices
	var idxs: PackedInt32Array = entry.raw_indices
	var tri_count: int = idxs.size() / 3
	var kept_f: Array[Dictionary] = []
	for f in _sel_faces:
		var t_list: Variant = f.get("tri_indices", null)
		if t_list is Array and not (t_list as Array).is_empty():
			var valid: bool = true
			var new_tris := PackedVector3Array()
			var sum_ctr: Vector3 = Vector3.ZERO
			var sum_n: Vector3 = Vector3.ZERO
			var n_cnt: int = 0
			for ti_v in (t_list as Array):
				var ti: int = int(ti_v)
				if ti < 0 or ti >= tri_count:
					valid = false
					break
				var a: Vector3 = verts[idxs[ti * 3]]
				var b: Vector3 = verts[idxs[ti * 3 + 1]]
				var c: Vector3 = verts[idxs[ti * 3 + 2]]
				new_tris.append(a)
				new_tris.append(b)
				new_tris.append(c)
				sum_ctr += (a + b + c) / 3.0
				sum_n += (c - a).cross(b - a)
				n_cnt += 1
			if valid and n_cnt > 0:
				f["center"] = sum_ctr / float(n_cnt)
				if sum_n.length_squared() > 1e-8:
					f["normal"] = sum_n.normalized()
				f["tris"] = new_tris
				kept_f.append(f)
		else:
			kept_f.append(f)
	_sel_faces = kept_f


func _refresh_subobject_overlays() -> void:
	_vert_multimesh.visible = false
	_edge_highlight.visible = false
	_face_highlight.visible = false
	_edge_immediate.clear_surfaces()
	_face_immediate.clear_surfaces()

	if _selection_mode == "object" or not _entries.has(_selected_id):
		return
	var entry: MeshEntry = _entries[_selected_id]

	# Attach overlays directly inside entry.root so they move/scale with the object.
	for overlay in [_vert_multimesh, _edge_highlight, _face_highlight]:
		if overlay.get_parent() != entry.root:
			if overlay.get_parent() != null:
				overlay.get_parent().remove_child(overlay)
			entry.root.add_child(overlay)
		overlay.transform = Transform3D.IDENTITY

	if _selection_mode == "vertex" and not entry.unique_verts.is_empty():
		var count: int = mini(entry.unique_verts.size(), 4096)
		var mm: MultiMesh = _vert_multimesh.multimesh
		mm.instance_count = count
		var sel_lookup: Dictionary = {}
		for vi in _sel_vert_indices:
			sel_lookup[vi] = true
		for i in range(count):
			var is_sel: bool = sel_lookup.has(i)
			var b: Basis = Basis.from_scale(Vector3.ONE * (1.6 if is_sel else 0.85))
			mm.set_instance_transform(i, Transform3D(b, entry.unique_verts[i]))
			mm.set_instance_color(i, Color(1.0, 0.56, 0.08) if is_sel else Color(0.28, 0.86, 1.0))
		_vert_multimesh.visible = true

	elif _selection_mode == "edge" and not _sel_edge_indices.is_empty():
		_edge_immediate.surface_begin(Mesh.PRIMITIVE_LINES)
		for ei in _sel_edge_indices:
			if ei >= 0 and ei < entry.unique_edges.size():
				var ep: Vector2i = entry.unique_edges[ei]
				_edge_immediate.surface_add_vertex(entry.unique_verts[ep.x])
				_edge_immediate.surface_add_vertex(entry.unique_verts[ep.y])
		_edge_immediate.surface_end()
		_edge_highlight.visible = true

	elif _selection_mode == "face" and not _sel_faces.is_empty():
		_face_immediate.surface_begin(Mesh.PRIMITIVE_TRIANGLES)
		for f in _sel_faces:
			var tris: PackedVector3Array = f["tris"]
			var n: Vector3 = f["normal"]
			for p in tris:
				_face_immediate.surface_add_vertex(p + n * 0.004)
		_face_immediate.surface_end()
		_face_highlight.visible = true


# ---------------------------------------------------------------------------
# Blender Scene Cameras, Lights, & Humanoid Armatures
# ---------------------------------------------------------------------------

func _rebuild_scene_cameras(cams: Array) -> void:
	var live_cams: Dictionary = {}
	for item in cams:
		if not (item is Dictionary):
			continue
		var cname: String = str(item.get("name", "Camera"))
		live_cams[cname] = true
		var meta_copy: Dictionary = item.duplicate()
		meta_copy["object_id"] = cname
		meta_copy["obj_type"] = "CAMERA"
		_last_objects_meta[cname] = meta_copy

		var holder: Node3D = _camera_nodes.get(cname, null)
		if holder == null or not is_instance_valid(holder):
			holder = Node3D.new()
			holder.name = "Cam_%s" % cname.validate_node_name()

			var wire := MeshInstance3D.new()
			wire.name = "CamWire"
			wire.mesh = _build_camera_gizmo_mesh()
			wire.rotation_degrees = Vector3(-90.0, 0.0, 0.0)
			var mat := StandardMaterial3D.new()
			mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			wire.material_override = mat
			holder.add_child(wire)

			var pick_body := StaticBody3D.new()
			pick_body.name = "PickBody"
			pick_body.collision_layer = COLLISION_LAYER_MESH
			pick_body.collision_mask = 0
			pick_body.set_meta(&"sb_object_id", cname)
			var cs := CollisionShape3D.new()
			var sph := SphereShape3D.new()
			sph.radius = 0.28
			cs.shape = sph
			pick_body.add_child(cs)
			holder.add_child(pick_body)

			var lbl := Label3D.new()
			lbl.name = "CamLabel"
			lbl.position = Vector3(0.0, 0.24, 0.0)
			lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
			lbl.font_size = 22
			lbl.pixel_size = 0.0018
			holder.add_child(lbl)

			_cameras_root.add_child(holder)
			_camera_nodes[cname] = holder
			_scene_object_nodes[cname] = holder

		if not is_actively_grabbed(cname):
			var p: Variant = item.get("pos", [0, 1.6, 2.8])
			if p is Array and p.size() == 3:
				holder.position = Vector3(float(p[0]), float(p[1]), float(p[2]))
			var r: Variant = item.get("rot", [0, 0, 0, 1])
			if r is Array and r.size() == 4:
				holder.quaternion = Quaternion(float(r[0]), float(r[1]), float(r[2]), float(r[3])).normalized()

		var is_sel: bool = (cname == _selected_id)
		var col: Color = Color(0.24, 0.94, 1.0) if is_sel else (Color(1.0, 0.84, 0.22) if bool(item.get("active", false)) else Color(0.65, 0.72, 0.82))
		var wnode: MeshInstance3D = holder.get_node_or_null("CamWire") as MeshInstance3D
		if wnode != null:
			wnode.layers = 1 << 9
			if wnode.material_override is StandardMaterial3D:
				(wnode.material_override as StandardMaterial3D).albedo_color = col
		var lnode: Label3D = holder.get_node_or_null("CamLabel") as Label3D
		if lnode != null:
			lnode.layers = 1 << 9
			lnode.text = "CAM: %s (%dmm)" % [cname, int(item.get("lens", 35))]
			lnode.modulate = col
		holder.visible = (cname != _hidden_camera_proxy_id)

	if not _hidden_camera_proxy_id.is_empty() and not live_cams.has(_hidden_camera_proxy_id):
		_hidden_camera_proxy_id = ""

	for existing in _camera_nodes.keys():
		if not live_cams.has(existing):
			var old_n: Node3D = _camera_nodes[existing]
			if is_instance_valid(old_n):
				old_n.queue_free()
			_camera_nodes.erase(existing)
			_scene_object_nodes.erase(existing)


func _build_camera_gizmo_mesh() -> ArrayMesh:
	var pts := PackedVector3Array([
		Vector3.ZERO, Vector3(-0.18, 0.11, -0.35),
		Vector3.ZERO, Vector3(0.18, 0.11, -0.35),
		Vector3.ZERO, Vector3(0.18, -0.11, -0.35),
		Vector3.ZERO, Vector3(-0.18, -0.11, -0.35),
		Vector3(-0.18, 0.11, -0.35), Vector3(0.18, 0.11, -0.35),
		Vector3(0.18, 0.11, -0.35), Vector3(0.18, -0.11, -0.35),
		Vector3(0.18, -0.11, -0.35), Vector3(-0.18, -0.11, -0.35),
		Vector3(-0.18, -0.11, -0.35), Vector3(-0.18, 0.11, -0.35),
		Vector3(-0.07, 0.13, -0.35), Vector3(0.07, 0.13, -0.35),
		Vector3(0.07, 0.13, -0.35), Vector3(0.0, 0.20, -0.35),
		Vector3(0.0, 0.20, -0.35), Vector3(-0.07, 0.13, -0.35),
	])
	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = pts
	var m := ArrayMesh.new()
	m.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arr)
	return m


func _rebuild_scene_lights(lights: Array) -> void:
	var live_lights: Dictionary = {}
	for item in lights:
		if not (item is Dictionary):
			continue
		var lname: String = str(item.get("name", "Light"))
		live_lights[lname] = true
		var meta_copy: Dictionary = item.duplicate()
		meta_copy["object_id"] = lname
		meta_copy["obj_type"] = "LIGHT"
		_last_objects_meta[lname] = meta_copy

		var col_arr: Variant = item.get("color", [1.0, 0.96, 0.90])
		var lcol := Color(1.0, 0.96, 0.90)
		if col_arr is Array and col_arr.size() >= 3:
			lcol = Color(float(col_arr[0]), float(col_arr[1]), float(col_arr[2]))
		var ltype: String = str(item.get("light_type", "POINT"))
		var energy: float = float(item.get("energy", 100.0))

		var holder: Node3D = _light_nodes.get(lname, null)
		var needs_light_rebuild: bool = false
		if holder == null or not is_instance_valid(holder):
			holder = Node3D.new()
			holder.name = "Light_%s" % lname.validate_node_name()
			holder.set_meta(&"sb_light_type", ltype)

			var bulb := MeshInstance3D.new()
			bulb.name = "LightBulb"
			var sm := SphereMesh.new()
			sm.radius = 0.075
			sm.height = 0.15
			bulb.mesh = sm
			var bmat := StandardMaterial3D.new()
			bmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			bulb.material_override = bmat
			holder.add_child(bulb)

			var lbl := Label3D.new()
			lbl.name = "LightLabel"
			lbl.position = Vector3(0.0, 0.16, 0.0)
			lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
			lbl.font_size = 20
			lbl.pixel_size = 0.0016
			holder.add_child(lbl)

			var pick_body := StaticBody3D.new()
			pick_body.name = "PickBody"
			pick_body.collision_layer = COLLISION_LAYER_MESH
			pick_body.collision_mask = 0
			pick_body.set_meta(&"sb_object_id", lname)
			var cs := CollisionShape3D.new()
			var sph := SphereShape3D.new()
			sph.radius = 0.28
			cs.shape = sph
			pick_body.add_child(cs)
			holder.add_child(pick_body)

			_lights_root.add_child(holder)
			_light_nodes[lname] = holder
			_scene_object_nodes[lname] = holder
			needs_light_rebuild = true
		elif str(holder.get_meta(&"sb_light_type", "")) != ltype:
			var old_emitter: Node = holder.get_node_or_null("LightEmitter")
			if old_emitter != null:
				old_emitter.queue_free()
			holder.set_meta(&"sb_light_type", ltype)
			needs_light_rebuild = true

		if needs_light_rebuild:
			if ltype == "SUN":
				var dl := DirectionalLight3D.new()
				dl.name = "LightEmitter"
				dl.rotation_degrees = Vector3(-45.0, 35.0, 0.0)
				holder.add_child(dl)
			elif ltype == "SPOT":
				var sl := SpotLight3D.new()
				sl.name = "LightEmitter"
				sl.spot_range = 14.0
				holder.add_child(sl)
			elif ltype == "AREA" and ClassDB.class_exists(&"AreaLight3D"):
				var al_obj: Object = ClassDB.instantiate(&"AreaLight3D")
				if al_obj is Node3D:
					var al: Node3D = al_obj
					al.name = "LightEmitter"
					al.set(&"area_range", 12.0)
					holder.add_child(al)
			else:
				var ol := OmniLight3D.new()
				ol.name = "LightEmitter"
				ol.omni_range = 10.0
				holder.add_child(ol)

		# Update emitter properties in-place
		var emitter: Node = holder.get_node_or_null("LightEmitter")
		if emitter != null:
			if emitter is DirectionalLight3D:
				(emitter as DirectionalLight3D).light_color = lcol
				(emitter as DirectionalLight3D).light_energy = clampf(energy * 0.25, 0.1, 2.5)
			elif emitter is SpotLight3D:
				(emitter as SpotLight3D).light_color = lcol
				(emitter as SpotLight3D).light_energy = clampf(energy * 0.018, 0.2, 5.0)
				(emitter as SpotLight3D).spot_angle = rad_to_deg(float(item.get("spot_size", 0.785))) * 0.5
			elif emitter is OmniLight3D:
				(emitter as OmniLight3D).light_color = lcol
				(emitter as OmniLight3D).light_energy = clampf(energy * 0.015, 0.2, 4.0)
			else:
				emitter.set(&"light_color", lcol)
				emitter.set(&"light_energy", clampf(energy * 0.016, 0.2, 5.0))
				var sz_x: float = maxf(0.1, float(item.get("size", 1.2)))
				var sz_y: float = maxf(0.1, float(item.get("size_y", sz_x)))
				emitter.set(&"area_size", Vector2(sz_x, sz_y))

		if not is_actively_grabbed(lname):
			var p: Variant = item.get("pos", [1.5, 2.4, 1.5])
			if p is Array and p.size() == 3:
				holder.position = Vector3(float(p[0]), float(p[1]), float(p[2]))
			var r: Variant = item.get("rot", [0, 0, 0, 1])
			if r is Array and r.size() == 4:
				holder.quaternion = Quaternion(float(r[0]), float(r[1]), float(r[2]), float(r[3])).normalized()

		var is_sel: bool = (lname == _selected_id)
		var display_col: Color = Color(0.24, 0.94, 1.0) if is_sel else lcol
		var bnode: MeshInstance3D = holder.get_node_or_null("LightBulb") as MeshInstance3D
		if bnode != null and bnode.material_override is StandardMaterial3D:
			(bnode.material_override as StandardMaterial3D).albedo_color = display_col
		var lnode: Label3D = holder.get_node_or_null("LightLabel") as Label3D
		if lnode != null:
			lnode.text = "%s (%s)" % [lname, ltype]
			lnode.modulate = display_col

	for existing in _light_nodes.keys():
		if not live_lights.has(existing):
			var old_n: Node3D = _light_nodes[existing]
			if is_instance_valid(old_n):
				old_n.queue_free()
			_light_nodes.erase(existing)
			_scene_object_nodes.erase(existing)


func _build_octahedral_bone_mesh(length: float) -> ArrayMesh:
	var h: float = maxf(0.04, length)
	var w: float = clampf(h * 0.13, 0.014, 0.048)
	var y_mid: float = h * 0.22
	var p_head := Vector3(0.0, 0.0, 0.0)
	var p_tail := Vector3(0.0, h, 0.0)
	var c0 := Vector3(w, y_mid, w)
	var c1 := Vector3(-w, y_mid, w)
	var c2 := Vector3(-w, y_mid, -w)
	var c3 := Vector3(w, y_mid, -w)
	var ring: Array[Vector3] = [c0, c1, c2, c3]

	var verts := PackedVector3Array()
	var norms := PackedVector3Array()
	for i in range(4):
		var a: Vector3 = ring[i]
		var b: Vector3 = ring[(i + 1) % 4]
		# Bottom pyramid face (head -> b -> a)
		var n1: Vector3 = (b - p_head).cross(a - p_head).normalized()
		verts.append(p_head); verts.append(b); verts.append(a)
		norms.append(n1); norms.append(n1); norms.append(n1)
		# Top pyramid face (tail -> a -> b)
		var n2: Vector3 = (a - p_tail).cross(b - p_tail).normalized()
		verts.append(p_tail); verts.append(a); verts.append(b)
		norms.append(n2); norms.append(n2); norms.append(n2)

	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = norms
	var am := ArrayMesh.new()
	am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return am


func _rebuild_scene_armatures(arms: Array) -> void:
	var live_arms: Dictionary = {}
	_armature_bone_world.clear()

	for item in arms:
		if not (item is Dictionary):
			continue
		var arm_name: String = str(item.get("name", item.get("id", "Armature")))
		if arm_name.is_empty():
			continue
		live_arms[arm_name] = true

		var holder: Node3D = _armature_nodes.get(arm_name, null)
		if holder == null or not is_instance_valid(holder):
			holder = Node3D.new()
			holder.name = "Arm_%s" % arm_name.validate_node_name()
			_armatures_root.add_child(holder)
			_armature_nodes[arm_name] = holder
			_scene_object_nodes[arm_name] = holder

		if not is_actively_grabbed(arm_name):
			var p: Variant = item.get("pos", [0.0, 0.0, 0.0])
			if p is Array and p.size() == 3:
				holder.position = Vector3(float(p[0]), float(p[1]), float(p[2]))
			var r: Variant = item.get("rot", [0.0, 0.0, 0.0, 1.0])
			if r is Array and r.size() == 4:
				holder.quaternion = Quaternion(float(r[0]), float(r[1]), float(r[2]), float(r[3])).normalized()
			var sc: Variant = item.get("scale", [1.0, 1.0, 1.0])
			if sc is Array and sc.size() == 3:
				holder.scale = Vector3(maxf(0.01, float(sc[0])), maxf(0.01, float(sc[1])), maxf(0.01, float(sc[2])))

		# Rebuild bone children under holder (local to holder so moving holder moves bones at 90Hz!)
		for ch in holder.get_children():
			holder.remove_child(ch)
			ch.queue_free()

		var bones: Variant = item.get("bones", [])
		var arm_mode: String = str(item.get("mode", "OBJECT")).to_upper()
		var min_p := Vector3(1e5, 1e5, 1e5)
		var max_p := Vector3(-1e5, -1e5, -1e5)
		var has_bounds: bool = false

		if bones is Array:
			for b in bones:
				if not (b is Dictionary):
					continue
				var bname: String = str(b.get("name", "Bone"))
				var hl: Variant = b.get("head_local", b.get("head", null))
				var tl: Variant = b.get("tail_local", b.get("tail", null))
				if not (hl is Array and tl is Array and hl.size() == 3 and tl.size() == 3):
					continue
				var hv := Vector3(float(hl[0]), float(hl[1]), float(hl[2]))
				var tv := Vector3(float(tl[0]), float(tl[1]), float(tl[2]))
				var hw_arr: Variant = b.get("head", hl)
				var tw_arr: Variant = b.get("tail", tl)
				var hw := Vector3(float(hw_arr[0]), float(hw_arr[1]), float(hw_arr[2])) if (hw_arr is Array and hw_arr.size() == 3) else hv
				var tw := Vector3(float(tw_arr[0]), float(tw_arr[1]), float(tw_arr[2])) if (tw_arr is Array and tw_arr.size() == 3) else tv
				_armature_bone_world["%s::%s" % [arm_name, bname]] = {"head": hw, "tail": tw, "head_local": hv, "tail_local": tv}

				min_p = min_p.min(hv).min(tv)
				max_p = max_p.max(hv).max(tv)
				has_bounds = true

				var vec: Vector3 = tv - hv
				var length: float = maxf(0.04, vec.length())
				var dir_n: Vector3 = vec.normalized() if vec.length_squared() > 1e-6 else Vector3.UP
				var ref_x: Vector3 = Vector3.RIGHT if absf(dir_n.dot(Vector3.RIGHT)) < 0.92 else Vector3.BACK
				var bz: Vector3 = ref_x.cross(dir_n).normalized()
				var bx: Vector3 = dir_n.cross(bz).normalized()
				var bone_basis := Basis(bx, dir_n, bz)

				# 1. Octahedral Bone Body (clickable in Object, Edit, and Pose modes!)
				var body_sb := StaticBody3D.new()
				body_sb.name = "BoneBody_%s" % bname.validate_node_name()
				body_sb.position = hv
				body_sb.basis = bone_basis
				body_sb.collision_layer = COLLISION_LAYER_MESH
				body_sb.collision_mask = 0
				body_sb.set_meta(&"sb_object_id", arm_name)
				body_sb.set_meta(&"sb_bone_armature", arm_name)
				body_sb.set_meta(&"sb_bone_name", bname)
				body_sb.set_meta(&"sb_bone_part", "body")

				var body_mi := MeshInstance3D.new()
				body_mi.name = "BoneMesh"
				body_mi.mesh = _build_octahedral_bone_mesh(length)
				body_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				var bmat := StandardMaterial3D.new()
				bmat.roughness = 0.32
				bmat.metallic = 0.14
				bmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
				body_mi.material_override = bmat
				body_sb.add_child(body_mi)

				# Crisp Emissive Bone-Cage Wireframe Outline (unmistakable edge contrast over meshes!)
				var cage_mi := MeshInstance3D.new()
				cage_mi.name = "BoneCageWire"
				cage_mi.mesh = _build_octahedral_bone_wire_mesh(length)
				cage_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				var cmat := StandardMaterial3D.new()
				cmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
				cmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
				cage_mi.material_override = cmat
				body_sb.add_child(cage_mi)

				var body_cs := CollisionShape3D.new()
				var cap := CapsuleShape3D.new()
				cap.radius = clampf(length * 0.16, 0.026, 0.065)
				cap.height = maxf(length, cap.radius * 2.1)
				body_cs.shape = cap
				body_cs.position = Vector3(0.0, length * 0.5, 0.0)
				body_sb.add_child(body_cs)
				holder.add_child(body_sb)

				# 2. Head & Tail Joint Spheres (prominent interactive handles in Edit Mode, clean joints in Object/Pose!)
				var joint_r: float = clampf(length * 0.11, 0.018, 0.038)
				for jspec in [["head", hv], ["tail", tv]]:
					var jpart: String = str(jspec[0])
					var jpos: Vector3 = jspec[1] as Vector3
					var j_sb := StaticBody3D.new()
					j_sb.name = "Bone_%s_%s" % [jpart, bname.validate_node_name()]
					j_sb.position = jpos
					j_sb.collision_layer = COLLISION_LAYER_MESH
					j_sb.collision_mask = 0
					j_sb.set_meta(&"sb_object_id", arm_name)
					j_sb.set_meta(&"sb_bone_armature", arm_name)
					j_sb.set_meta(&"sb_bone_name", bname)
					j_sb.set_meta(&"sb_bone_part", jpart)

					var j_cs := CollisionShape3D.new()
					var jsph := SphereShape3D.new()
					jsph.radius = maxf(0.038, joint_r * 1.45)
					j_cs.shape = jsph
					j_sb.add_child(j_cs)

					var j_mi := MeshInstance3D.new()
					j_mi.name = "JointMesh"
					var jmesh := SphereMesh.new()
					jmesh.radius = joint_r
					jmesh.height = joint_r * 2.0
					j_mi.mesh = jmesh
					j_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
					var jmat := StandardMaterial3D.new()
					jmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
					jmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
					j_mi.material_override = jmat
					j_sb.add_child(j_mi)
					holder.add_child(j_sb)

		if has_bounds:
			var mid_p: Vector3 = (min_p + max_p) * 0.5
			var sz: Vector3 = (max_p - min_p).max(Vector3(0.24, 0.24, 0.24))
			_armature_aabbs[arm_name] = AABB(mid_p - sz * 0.5, sz)
			# Floating Armature Label cleanly above top bone
			var lbl := Label3D.new()
			lbl.name = "ArmLabel"
			lbl.text = arm_name
			lbl.position = Vector3((min_p.x + max_p.x) * 0.5, max_p.y + 0.14, (min_p.z + max_p.z) * 0.5)
			lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
			lbl.font_size = 22
			lbl.pixel_size = 0.0016
			lbl.outline_size = 5
			lbl.no_depth_test = true
			lbl.render_priority = 58
			holder.add_child(lbl)
		else:
			_armature_aabbs[arm_name] = AABB(Vector3(-0.2, 0.0, -0.2), Vector3(0.4, 0.6, 0.4))
		_apply_armature_holder_highlights(arm_name, holder, item)

	# Clean up deleted armatures
	for existing in _armature_nodes.keys():
		if not live_arms.has(existing):
			var old_n: Node3D = _armature_nodes[existing]
			if is_instance_valid(old_n):
				old_n.queue_free()
			_armature_nodes.erase(existing)
			_armature_aabbs.erase(existing)
			_scene_object_nodes.erase(existing)

	_refresh_active_bone_ring()


func get_armature_bone_pivot_world(arm_name: String, bone_name: String, part: String = "body") -> Dictionary:
	var key: String = "%s::%s" % [arm_name, bone_name]
	if not _armature_bone_world.has(key):
		return {"valid": false, "pos": Vector3.ZERO}
	var rec: Dictionary = _armature_bone_world[key]
	var holder: Node3D = _armature_nodes.get(arm_name, null)
	var h_loc: Vector3 = rec.get("head_local", Vector3.ZERO) as Vector3
	var t_loc: Vector3 = rec.get("tail_local", Vector3.ZERO) as Vector3
	var p_loc: Vector3 = h_loc if part == "head" else (t_loc if part == "tail" else (h_loc + t_loc) * 0.5)
	var pos_w: Vector3 = holder.to_global(p_loc) if (holder != null and is_instance_valid(holder)) else p_loc
	return {"valid": true, "pos": pos_w, "head": holder.to_global(h_loc) if holder != null else h_loc, "tail": holder.to_global(t_loc) if holder != null else t_loc}


func _build_octahedral_bone_wire_mesh(length: float) -> ArrayMesh:
	var w: float = clampf(length * 0.115, 0.016, 0.052)
	var k: float = clampf(length * 0.20, 0.025, 0.12)
	var p_head := Vector3(0.0, 0.0, 0.0)
	var p_tail := Vector3(0.0, length, 0.0)
	var r0 := Vector3(w, k, 0.0)
	var r1 := Vector3(0.0, k, w)
	var r2 := Vector3(-w, k, 0.0)
	var r3 := Vector3(0.0, k, -w)
	var ring: Array[Vector3] = [r0, r1, r2, r3]
	var pts := PackedVector3Array()
	for i in range(4):
		var a: Vector3 = ring[i]
		var b: Vector3 = ring[(i + 1) % 4]
		pts.append(p_head); pts.append(a)
		pts.append(a); pts.append(p_tail)
		pts.append(a); pts.append(b)
	var arr: Array = []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = pts
	var am := ArrayMesh.new()
	am.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arr)
	return am


## Analytical Ray-to-Bone Joint & Body Picker: prioritizes exact Head/Tail spheres over Body capsules
## so users can cleanly pick any individual joint, move it, clear selection, and pick another!
func pick_armature_bone_by_ray(
	arm_name: String,
	ray_origin: Vector3,
	ray_dir: Vector3,
	joint_tol: float = 0.058,
	body_tol: float = 0.050
) -> Dictionary:
	var holder: Node3D = _armature_nodes.get(arm_name, null)
	if holder == null or not is_instance_valid(holder) or not holder.visible or not holder.is_visible_in_tree():
		return {"hit": false}
	var unit_d: Vector3 = ray_dir.normalized()
	var prefix: String = arm_name + "::"

	var best_joint: Dictionary = {}
	var best_joint_d: float = joint_tol
	var best_body: Dictionary = {}
	var best_body_d: float = body_tol

	for k in _armature_bone_world.keys():
		var ks: String = str(k)
		if not ks.begins_with(prefix):
			continue
		var bname: String = ks.substr(prefix.length())
		var rec: Dictionary = _armature_bone_world[k]
		var hw: Vector3 = holder.to_global(rec.get("head_local", Vector3.ZERO) as Vector3)
		var tw: Vector3 = holder.to_global(rec.get("tail_local", Vector3.ZERO) as Vector3)

		for jspec in [["head", hw], ["tail", tw]]:
			var jp: Vector3 = jspec[1] as Vector3
			var t_j: float = (jp - ray_origin).dot(unit_d)
			if t_j < 0.02:
				continue
			var d_j: float = (ray_origin + unit_d * t_j).distance_to(jp)
			if d_j < best_joint_d:
				best_joint_d = d_j
				best_joint = {"hit": true, "bone_name": bname, "part": str(jspec[0]), "pos": jp, "dist": d_j}

		# Ray-to-segment distance for bone body (between 20% and 80% so endpoints favor head/tail!)
		var seg_a: Vector3 = hw.lerp(tw, 0.15)
		var seg_b: Vector3 = hw.lerp(tw, 0.85)
		var u: Vector3 = unit_d
		var v: Vector3 = seg_b - seg_a
		var w0: Vector3 = ray_origin - seg_a
		var a_d: float = u.dot(u)
		var b_d: float = u.dot(v)
		var c_d: float = v.dot(v)
		var d_d: float = u.dot(w0)
		var e_d: float = v.dot(w0)
		var denom: float = a_d * c_d - b_d * b_d
		var s_t: float = 0.0
		var t_seg: float = 0.5
		if denom > 1e-6:
			t_seg = clampf((a_d * e_d - b_d * d_d) / denom, 0.0, 1.0)
			s_t = maxf(0.02, (-d_d + b_d * t_seg) / a_d)
		else:
			s_t = maxf(0.02, -d_d)
		var closest_ray: Vector3 = ray_origin + u * s_t
		var closest_seg: Vector3 = seg_a + v * t_seg
		var d_b: float = closest_ray.distance_to(closest_seg)
		if d_b < best_body_d:
			best_body_d = d_b
			best_body = {"hit": true, "bone_name": bname, "part": "body", "pos": closest_seg, "dist": d_b}

	if not best_joint.is_empty():
		return best_joint
	if not best_body.is_empty():
		return best_body
	return {"hit": false}


var _active_bone_ring: MeshInstance3D = null
var _active_bone_highlight_enabled: bool = false
var _active_bone_name_hint: String = ""


## Weight Paint / Rigging Viewport Affordance: glowing highlight ring around the active deform bone!
func set_active_bone_highlight(enabled: bool, bone_name: String = "") -> void:
	_active_bone_highlight_enabled = enabled
	if not bone_name.is_empty():
		_active_bone_name_hint = bone_name
	_refresh_active_bone_ring()


func _refresh_active_bone_ring() -> void:
	if _active_bone_ring == null and _armatures_root != null:
		_active_bone_ring = MeshInstance3D.new()
		_active_bone_ring.name = "ActiveBoneHighlightRing"
		var tm := TorusMesh.new()
		tm.inner_radius = 0.058
		tm.outer_radius = 0.072
		_active_bone_ring.mesh = tm
		var rmat := StandardMaterial3D.new()
		rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		rmat.albedo_color = Color(1.0, 0.86, 0.22, 0.96)
		rmat.no_depth_test = true
		rmat.render_priority = 88
		_active_bone_ring.material_override = rmat
		_active_bone_ring.visible = false
		add_child(_active_bone_ring)
	if _active_bone_ring == null:
		return
	if not _active_bone_highlight_enabled or _armatures_root == null:
		_active_bone_ring.visible = false
		return
	var best_pos: Vector3 = Vector3.ZERO
	var found: bool = false
	for k in _armature_bone_world.keys():
		var rec: Dictionary = _armature_bone_world[k]
		var parts: PackedStringArray = str(k).split("::")
		var bn: String = parts[1] if parts.size() > 1 else str(k)
		var mid: Vector3 = ((rec.get("head", Vector3.ZERO) as Vector3) + (rec.get("tail", Vector3.ZERO) as Vector3)) * 0.5
		if not found or (not _active_bone_name_hint.is_empty() and bn.to_lower() == _active_bone_name_hint.to_lower()):
			best_pos = mid
			found = true
			if not _active_bone_name_hint.is_empty() and bn.to_lower() == _active_bone_name_hint.to_lower():
				break
	_active_bone_ring.visible = found
	if found:
		_active_bone_ring.position = best_pos


# ---------------------------------------------------------------------------
# Object Selection, Leases, & Accessors
# ---------------------------------------------------------------------------

var _gp3_root: Node3D = null
var _v2_shading_mode: String = "material" # material | solid | solid_wire | wireframe | xray | face_orientation | uv_grid
var _face_orient_mat: ShaderMaterial = null
var _clay_mat: StandardMaterial3D = null
var _uv_grid_mat: StandardMaterial3D = null
var _scope_isolated_id: String = ""
var _last_objects_meta: Dictionary = {}
var _last_collections: Array = []
var _last_outliner: Array = []
var _last_cameras: Array = []


func get_object_meta(object_id: String) -> Dictionary:
	return _last_objects_meta.get(object_id, {})


## Phase 5.2A: Attach a live painted or checker ImageTexture to a mesh's solid material.
func set_object_paint_texture(object_id: String, tex: ImageTexture) -> void:
	if not _entries.has(object_id) or tex == null:
		return
	var entry: MeshEntry = _entries[object_id]
	entry.paint_texture = tex
	entry.solid_material.albedo_texture = tex
	entry.solid_material.albedo_color = Color.WHITE
	entry.solid_material.uv1_triplanar = false
	_update_entry_visual_state(entry)


## Phase 5.2A: Ray-triangle barycentric UV query against cached mesh vertices/UVs (90-120Hz local!).
func sample_uv_at_world_point(object_id: String, world_hit: Vector3, world_normal: Vector3) -> Dictionary:
	if not _entries.has(object_id):
		return {}
	var entry: MeshEntry = _entries[object_id]
	if entry.raw_vertices.is_empty() or entry.raw_uvs.size() != entry.raw_vertices.size() or entry.raw_indices.size() < 3:
		return {}
	var inv_xf: Transform3D = entry.root.global_transform.affine_inverse()
	var lp: Vector3 = inv_xf * world_hit
	var ln: Vector3 = (inv_xf.basis * world_normal).normalized()

	var best_uv: Vector2 = Vector2(0.5, 0.5)
	var best_score: float = 1e9
	var found: bool = false
	var idx_count: int = entry.raw_indices.size()
	var i: int = 0
	while i + 2 < idx_count:
		var i0: int = entry.raw_indices[i]
		var i1: int = entry.raw_indices[i + 1]
		var i2: int = entry.raw_indices[i + 2]
		i += 3
		var a: Vector3 = entry.raw_vertices[i0]
		var b: Vector3 = entry.raw_vertices[i1]
		var c: Vector3 = entry.raw_vertices[i2]
		var tri_n: Vector3 = (b - a).cross(c - a)
		var area2: float = tri_n.length()
		if area2 < 1e-8:
			continue
		var unit_n: Vector3 = tri_n / area2
		# Check triangle facing aligns with hit normal
		var n_dot: float = absf(unit_n.dot(ln))
		if n_dot < 0.25:
			continue
		var plane_d: float = absf((lp - a).dot(unit_n))
		if plane_d > 0.08:
			continue
		var proj: Vector3 = lp - unit_n * (lp - a).dot(unit_n)
		var v0: Vector3 = b - a
		var v1: Vector3 = c - a
		var v2: Vector3 = proj - a
		var d00: float = v0.dot(v0)
		var d01: float = v0.dot(v1)
		var d11: float = v1.dot(v1)
		var d20: float = v2.dot(v0)
		var d21: float = v2.dot(v1)
		var denom: float = d00 * d11 - d01 * d01
		if absf(denom) < 1e-10:
			continue
		var bv: float = (d11 * d20 - d01 * d21) / denom
		var bw: float = (d00 * d21 - d01 * d20) / denom
		var bu: float = 1.0 - bv - bw
		if bu >= -0.05 and bv >= -0.05 and bw >= -0.05:
			var sc: float = plane_d + (1.0 - n_dot) * 0.02
			if sc < best_score:
				best_score = sc
				best_uv = entry.raw_uvs[i0] * clampf(bu, 0.0, 1.0) + entry.raw_uvs[i1] * clampf(bv, 0.0, 1.0) + entry.raw_uvs[i2] * clampf(bw, 0.0, 1.0)
				found = true
	if not found:
		return {}
	return {"uv": Vector2(clampf(best_uv.x, 0.0, 1.0), clampf(best_uv.y, 0.0, 1.0)), "local_pos": lp, "local_normal": ln}


func get_outliner_entries() -> Array:
	return _last_outliner


func get_collections() -> Array:
	return _last_collections


func get_camera_names() -> Array[String]:
	var names: Array[String] = []
	for c in _last_cameras:
		if c is Dictionary:
			var cname: String = str(c.get("name", ""))
			if not cname.is_empty() and not (cname in names):
				names.append(cname)
	return names


func get_camera_lens_mm(cam_name: String) -> float:
	for c in _last_cameras:
		if c is Dictionary:
			var cname: String = str(c.get("name", ""))
			if (not cam_name.is_empty() and cname == cam_name) or (cam_name.is_empty() and bool(c.get("active", false))):
				return maxf(5.0, float(c.get("lens", 50.0)))
	if not _last_cameras.is_empty() and _last_cameras[0] is Dictionary:
		return maxf(5.0, float((_last_cameras[0] as Dictionary).get("lens", 50.0)))
	return 50.0


func get_camera_live_local_transform(cam_name: String) -> Transform3D:
	var target_name: String = cam_name if not cam_name.is_empty() else get_active_or_first_camera_name()
	if not target_name.is_empty() and _camera_nodes.has(target_name):
		var holder: Node3D = _camera_nodes[target_name] as Node3D
		if holder != null and is_instance_valid(holder):
			var b_cam: Basis = Basis(holder.quaternion.normalized()) * Basis(Vector3.RIGHT, -PI * 0.5)
			return Transform3D(b_cam, holder.position)
	return get_camera_world_transform_by_name(target_name)


func get_active_or_first_camera_name() -> String:
	var first_name: String = ""
	for c in _last_cameras:
		if not (c is Dictionary):
			continue
		var cname: String = str(c.get("name", ""))
		if bool(c.get("active", false)):
			return cname
		if first_name.is_empty():
			first_name = cname
	return first_name


func set_camera_proxy_hidden(cam_name: String, hidden: bool) -> void:
	_hidden_camera_proxy_id = cam_name if (hidden and not cam_name.is_empty()) else ""
	for cname in _camera_nodes.keys():
		var holder: Node3D = _camera_nodes[cname]
		if holder != null and is_instance_valid(holder):
			holder.visible = (str(cname) != _hidden_camera_proxy_id)


func is_camera_proxy_hidden(cam_name: String) -> bool:
	return not _hidden_camera_proxy_id.is_empty() and _hidden_camera_proxy_id == cam_name


func get_camera_world_transform_by_name(cam_name: String) -> Transform3D:
	var picked: Dictionary = {}
	for c in _last_cameras:
		if not (c is Dictionary):
			continue
		if not cam_name.is_empty():
			if str(c.get("name", "")) == cam_name:
				picked = c
				break
		else:
			if bool(c.get("active", false)):
				picked = c
				break
			if picked.is_empty():
				picked = c
	if not picked.is_empty():
		var p: Array = picked.get("pos", [0.0, 1.6, 2.8])
		var r: Array = picked.get("rot", [0.0, 0.0, 0.0, 1.0])
		if p.size() == 3 and r.size() == 4:
			var q := Quaternion(float(r[0]), float(r[1]), float(r[2]), float(r[3])).normalized()
			var b_cam: Basis = Basis(q) * Basis(Vector3.RIGHT, -PI * 0.5)
			return Transform3D(b_cam, Vector3(float(p[0]), float(p[1]), float(p[2])))
	return Transform3D.IDENTITY


func get_viewport_shading() -> String:
	return _v2_shading_mode


func _ensure_shading_materials() -> void:
	if _face_orient_mat == null:
		var sh := Shader.new()
		sh.code = """
shader_type spatial;
render_mode cull_disabled;
void fragment() {
	ALBEDO = FRONT_FACING ? vec3(0.14, 0.44, 0.96) : vec3(0.96, 0.16, 0.18);
	ROUGHNESS = 0.55;
}
"""
		_face_orient_mat = ShaderMaterial.new()
		_face_orient_mat.shader = sh
	if _clay_mat == null:
		_clay_mat = StandardMaterial3D.new()
		_clay_mat.albedo_color = Color(0.76, 0.72, 0.68, 1.0)
		_clay_mat.roughness = 0.74
		_clay_mat.metallic = 0.0
		_clay_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	if _uv_grid_mat == null:
		_uv_grid_mat = _build_uv_grid_material()
	if _primary_sel_overlay_mat == null:
		_primary_sel_overlay_mat = _build_selection_rim_overlay(Color(1.0, 0.60, 0.0, 1.0), 0.78, false) # Bright Blender orange (#FF9900)
	if _secondary_sel_overlay_mat == null:
		_secondary_sel_overlay_mat = _build_selection_rim_overlay(Color(0.15, 0.91, 1.0, 1.0), 0.76, false) # High-contrast Electric Cyan (#26E8FF)
	if _primary_sel_xray_overlay_mat == null:
		_primary_sel_xray_overlay_mat = _build_selection_rim_overlay(Color(1.0, 0.68, 0.06, 1.0), 0.80, true)
	if _secondary_sel_xray_overlay_mat == null:
		_secondary_sel_xray_overlay_mat = _build_selection_rim_overlay(Color(0.22, 0.94, 1.0, 1.0), 0.80, true)


func _build_selection_rim_overlay(rim_col: Color, rim_strength: float, xray_in_front: bool = false) -> ShaderMaterial:
	var sh := Shader.new()
	var render_flags: String = (
		"render_mode unshaded, blend_mix, depth_test_disabled, depth_draw_never, cull_back;"
		if xray_in_front
		else "render_mode unshaded, blend_mix, depth_draw_never, cull_back;"
	)
	sh.code = """
shader_type spatial;
%s
uniform vec4 rim_color : source_color = vec4(1.0, 0.60, 0.0, 1.0);
uniform float rim_power = 2.0;
uniform float rim_alpha = 0.78;
void fragment() {
	float fresnel = pow(1.0 - clamp(abs(dot(normalize(NORMAL), normalize(VIEW))), 0.0, 1.0), rim_power);
	ALBEDO = rim_color.rgb;
	ALPHA = clamp(fresnel * rim_alpha + 0.10, 0.0, 0.88);
}
""" % render_flags
	var smat := ShaderMaterial.new()
	smat.shader = sh
	smat.set_shader_parameter(&"rim_color", rim_col)
	smat.set_shader_parameter(&"rim_alpha", rim_strength)
	smat.render_priority = 47 if xray_in_front else 38
	return smat


func _build_uv_grid_material() -> StandardMaterial3D:
	var sz: int = 256
	var tile: int = 16
	var img := Image.create(sz, sz, false, Image.FORMAT_RGBA8)
	var palette: Array[Color] = [
		Color(0.86, 0.28, 0.30), Color(0.24, 0.74, 0.46), Color(0.24, 0.54, 0.92), Color(0.92, 0.72, 0.22),
		Color(0.72, 0.36, 0.88), Color(0.22, 0.80, 0.84), Color(0.94, 0.50, 0.22), Color(0.60, 0.84, 0.28),
	]
	for y in range(sz):
		var ty: int = y / tile
		var ly: int = y % tile
		for x in range(sz):
			var tx: int = x / tile
			var lx: int = x % tile
			var quad_idx: int = ((tx / 4) + (ty / 4) * 4) % palette.size()
			var base_c: Color = palette[quad_idx]
			var is_light: bool = ((tx + ty) % 2) == 0
			var c: Color = base_c.lightened(0.28) if is_light else base_c.darkened(0.42)
			# Crisp cell border + center crosshair to spot UV stretching & orientation immediately
			if lx == 0 or ly == 0:
				c = Color(0.08, 0.09, 0.12, 1.0)
			elif (lx == tile / 2 and abs(ly - tile / 2) <= 2) or (ly == tile / 2 and abs(lx - tile / 2) <= 2):
				c = Color(0.98, 0.98, 0.98, 1.0)
			img.set_pixel(x, y, c)
	img.generate_mipmaps()
	var tex := ImageTexture.create_from_image(img)
	var mat := StandardMaterial3D.new()
	mat.albedo_texture = tex
	mat.albedo_color = Color.WHITE
	mat.roughness = 0.62
	mat.metallic = 0.0
	mat.uv1_triplanar = false
	mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	return mat


func set_viewport_shading(mode_name: String) -> void:
	var m: String = mode_name.to_lower().strip_edges()
	if not (m in ["material", "solid", "solid_wire", "wireframe", "xray", "face_orientation", "uv_grid"]):
		m = "material"
	_v2_shading_mode = m
	match m:
		"solid_wire":
			_shading_mode = 1
		"wireframe", "xray":
			_shading_mode = 2
		_:
			_shading_mode = 0
	_ensure_shading_materials()
	for oid in _entries.keys():
		_update_entry_visual_state(_entries[oid])


func set_scope_isolate(object_id: String) -> void:
	_scope_isolated_id = object_id
	for oid in _entries.keys():
		_update_entry_visual_state(_entries[oid])


func rebuild_gp3_strokes(gp_list: Array) -> void:
	if _gp3_root == null:
		_gp3_root = Node3D.new()
		_gp3_root.name = "GreasePencil3Root"
		add_child(_gp3_root)
	for ch in _gp3_root.get_children():
		ch.queue_free()

	for gp in gp_list:
		if not (gp is Dictionary):
			continue
		var strokes: Array = gp.get("strokes", []) if gp.get("strokes") is Array else []
		for st in strokes:
			if not (st is Dictionary):
				continue
			var pts_raw: Array = st.get("points", []) if st.get("points") is Array else []
			if pts_raw.size() < 2:
				continue
			var c_arr: Array = st.get("color", [1.0, 0.85, 0.25, 1.0]) if st.get("color") is Array else [1.0, 0.85, 0.25, 1.0]
			var col := Color(float(c_arr[0]), float(c_arr[1]), float(c_arr[2]), 1.0).linear_to_srgb() if c_arr.size() >= 3 else Color.YELLOW
			var base_r: float = clampf(float(st.get("radius", 0.022)), 0.008, 0.15)
			var rads_raw: Array = st.get("radii", []) if st.get("radii") is Array else []

			var pts: Array[Vector3] = []
			for pt_raw in pts_raw:
				if pt_raw is Array and (pt_raw as Array).size() == 3:
					pts.append(Vector3(float(pt_raw[0]), float(pt_raw[1]), float(pt_raw[2])))
			if pts.size() < 2:
				continue

			# Build real 6-sided 3D stroke tube (matches Blender GP3 stroke thickness instead of 1px lines!)
			const SIDES: int = 6
			var verts := PackedVector3Array()
			var rings: Array[Array] = []
			for i in range(pts.size()):
				var p: Vector3 = pts[i]
				var tang: Vector3
				if i == 0:
					tang = pts[1] - pts[0]
				elif i == pts.size() - 1:
					tang = pts[i] - pts[i - 1]
				else:
					tang = pts[i + 1] - pts[i - 1]
				if tang.length_squared() < 1e-8:
					tang = Vector3.UP
				else:
					tang = tang.normalized()
				var ref_up: Vector3 = Vector3.UP if absf(tang.dot(Vector3.UP)) < 0.92 else Vector3.RIGHT
				var bx: Vector3 = tang.cross(ref_up).normalized()
				var by: Vector3 = tang.cross(bx).normalized()
				var r: float = clampf(float(rads_raw[i]), 0.006, 0.15) if (i < rads_raw.size() and float(rads_raw[i]) > 0.001) else base_r
				var ring: Array[Vector3] = []
				for s in range(SIDES):
					var ang: float = (TAU * float(s)) / float(SIDES)
					ring.append(p + (bx * cos(ang) + by * sin(ang)) * r)
				rings.append(ring)

			for i in range(rings.size() - 1):
				var r0: Array = rings[i]
				var r1: Array = rings[i + 1]
				for s in range(SIDES):
					var sn: int = (s + 1) % SIDES
					var a0: Vector3 = r0[s]
					var b0: Vector3 = r0[sn]
					var a1: Vector3 = r1[s]
					var b1: Vector3 = r1[sn]
					verts.append(a0); verts.append(b0); verts.append(b1)
					verts.append(a0); verts.append(b1); verts.append(a1)
			if verts.size() < 3:
				continue
			var arr: Array = []
			arr.resize(Mesh.ARRAY_MAX)
			arr[Mesh.ARRAY_VERTEX] = verts
			var am := ArrayMesh.new()
			am.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arr)
			var mi := MeshInstance3D.new()
			mi.mesh = am
			var mat := StandardMaterial3D.new()
			mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			mat.cull_mode = BaseMaterial3D.CULL_DISABLED
			mat.albedo_color = col
			mi.material_override = mat
			_gp3_root.add_child(mi)


func remove_object(object_id: String) -> void:
	if not _entries.has(object_id):
		return
	var entry: MeshEntry = _entries[object_id]
	# Rescue sub-object visualizers before freeing object root
	for overlay in [_vert_multimesh, _edge_highlight, _face_highlight]:
		if overlay != null and overlay.get_parent() == entry.root:
			entry.root.remove_child(overlay)
			add_child(overlay)
			overlay.visible = false
	if is_instance_valid(entry.root):
		entry.root.queue_free()
	_entries.erase(object_id)
	if _selected_id == object_id:
		_selected_id = ""
		clear_subobject_selection()


func clear_all() -> void:
	for oid in _entries.keys():
		remove_object(str(oid))
	_selected_id = ""
	_last_scene_revision = 0
	_scene_epoch = ""


func clear_all_objects() -> void:
	clear_all()


## Analytical world-space raycast against all live visible mesh objects (local AABB fast-reject + Möller-Trumbore triangle hit).
func raycast_meshes(ray_origin: Vector3, ray_dir: Vector3, max_dist: float = 100.0) -> Dictionary:
	if ray_dir.length_squared() < 1e-10 or max_dist <= 0.0:
		return {}

	var dir_w: Vector3 = ray_dir.normalized()
	var best_dist: float = max_dist
	var best_pos: Vector3 = Vector3.ZERO
	var best_norm: Vector3 = Vector3.ZERO
	var best_oid: String = ""
	var hit_any: bool = false

	for oid in _entries.keys():
		var entry: MeshEntry = _entries[oid]
		if entry == null or entry.root == null or not is_instance_valid(entry.root):
			continue
		if not entry.root.visible:
			continue
		if entry.mesh_instance == null or entry.mesh_instance.mesh == null:
			continue

		var inv_xf: Transform3D = entry.root.global_transform.affine_inverse()
		var orig_l: Vector3 = inv_xf * ray_origin
		var dir_l: Vector3 = inv_xf.basis * dir_w
		if dir_l.length_squared() < 1e-12:
			continue

		var local_aabb: AABB = entry.mesh_instance.mesh.get_aabb()
		if not local_aabb.has_point(orig_l):
			var seg_end: Vector3 = orig_l + dir_l * best_dist
			if local_aabb.intersects_segment(orig_l, seg_end) == null:
				continue

		var verts: PackedVector3Array = entry.raw_vertices
		var idxs: PackedInt32Array = entry.raw_indices

		if idxs.size() < 3 or verts.size() < 3:
			var aabb_hit: Variant = local_aabb.intersects_segment(orig_l, orig_l + dir_l * best_dist)
			if aabb_hit is Vector3:
				var hit_w_fb: Vector3 = entry.root.global_transform * (aabb_hit as Vector3)
				var d_fb: float = ray_origin.distance_to(hit_w_fb)
				if d_fb >= 0.0 and d_fb < best_dist:
					best_dist = d_fb
					best_pos = hit_w_fb
					best_norm = -dir_w
					best_oid = str(oid)
					hit_any = true
			continue

		var tri_count: int = idxs.size() / 3
		for t in range(tri_count):
			var i0: int = idxs[t * 3]
			var i1: int = idxs[t * 3 + 1]
			var i2: int = idxs[t * 3 + 2]
			if i0 < 0 or i1 < 0 or i2 < 0 or i0 >= verts.size() or i1 >= verts.size() or i2 >= verts.size():
				continue
			var v0: Vector3 = verts[i0]
			var v1: Vector3 = verts[i1]
			var v2: Vector3 = verts[i2]

			var e1: Vector3 = v1 - v0
			var e2: Vector3 = v2 - v0
			var pvec: Vector3 = dir_l.cross(e2)
			var det: float = e1.dot(pvec)
			if absf(det) < 1e-10:
				continue
			var inv_det: float = 1.0 / det
			var tvec: Vector3 = orig_l - v0
			var u: float = tvec.dot(pvec) * inv_det
			if u < -1e-5 or u > 1.0 + 1e-5:
				continue
			var qvec: Vector3 = tvec.cross(e1)
			var v: float = dir_l.dot(qvec) * inv_det
			if v < -1e-5 or u + v > 1.0 + 1e-5:
				continue
			var t_hit: float = e2.dot(qvec) * inv_det
			if t_hit < 0.0 or t_hit >= best_dist:
				continue

			var hit_l: Vector3 = orig_l + dir_l * t_hit
			var hit_w: Vector3 = entry.root.global_transform * hit_l
			var dist_w: float = ray_origin.distance_to(hit_w)
			if dist_w >= best_dist:
				continue

			var n_l: Vector3 = e1.cross(e2)
			var n_w: Vector3 = (inv_xf.basis.transposed() * n_l) if n_l.length_squared() >= 1e-16 else -dir_w
			if n_w.length_squared() < 1e-16:
				n_w = -dir_w
			else:
				n_w = n_w.normalized()
			if n_w.dot(dir_w) > 0.0:
				n_w = -n_w

			best_dist = dist_w
			best_pos = hit_w
			best_norm = n_w
			best_oid = str(oid)
			hit_any = true

	if not hit_any:
		return {}
	return {
		"hit": true,
		"position": best_pos,
		"normal": best_norm,
		"object_id": best_oid,
		"distance": best_dist,
	}


func set_selected_object(object_id: String) -> void:
	var all_ids: Array[String] = []
	if not object_id.is_empty():
		all_ids.append(object_id)
	set_selected_objects(object_id, all_ids)


func set_selected_objects(primary_id: String, all_ids: Array[String]) -> void:
	var prev_id: String = _selected_id
	var prev_all: Array[String] = _selected_ids.duplicate()
	_selected_id = primary_id
	_selected_ids = []
	for sid in all_ids:
		var s: String = str(sid)
		if not s.is_empty() and not (s in _selected_ids):
			_selected_ids.append(s)
	if not _selected_id.is_empty() and not (_selected_id in _selected_ids):
		_selected_ids.append(_selected_id)

	if prev_id != _selected_id:
		clear_subobject_selection()

	var touched: Dictionary = {}
	if not prev_id.is_empty():
		touched[prev_id] = true
	for pid in prev_all:
		touched[pid] = true
	if not _selected_id.is_empty():
		touched[_selected_id] = true
	for cid in _selected_ids:
		touched[cid] = true
	for eid in _entries.keys():
		var e_chk: MeshEntry = _entries[eid]
		if e_chk != null and e_chk.is_cutter:
			touched[eid] = true
	for oid in touched.keys():
		if _entries.has(oid):
			_update_entry_visual_state(_entries[oid])

	_refresh_scene_object_highlights()
	_refresh_subobject_overlays()
	_emit_active_metadata()


func get_selected_object_ids() -> Array[String]:
	return _selected_ids.duplicate()


func is_object_selected(object_id: String) -> bool:
	return object_id == _selected_id or (object_id in _selected_ids)


func set_hovered_bone_joint(arm_id: String, bone_name: String, part: String) -> void:
	if _hovered_bone_arm == arm_id and _hovered_bone_name == bone_name and _hovered_bone_part == part:
		return
	_hovered_bone_arm = arm_id
	_hovered_bone_name = bone_name
	_hovered_bone_part = part
	_refresh_scene_object_highlights()


func get_armature_joint_color(arm_name: String, bone_name: String, part: String) -> Color:
	var holder: Node3D = _armature_nodes.get(arm_name, null)
	if holder == null or not is_instance_valid(holder):
		return Color.BLACK
	var want_part: String = part.to_lower()
	var target_sb_name: String = "Bone_%s_%s" % [want_part, bone_name.validate_node_name()]
	var sb: Node = holder.get_node_or_null(target_sb_name)
	if sb == null:
		for ch in holder.get_children():
			if ch is StaticBody3D and str(ch.get_meta(&"sb_bone_name", "")) == bone_name and str(ch.get_meta(&"sb_bone_part", "")) == want_part:
				sb = ch
				break
	if sb != null:
		var jmi: MeshInstance3D = sb.get_node_or_null("JointMesh") as MeshInstance3D
		if jmi != null and jmi.material_override is StandardMaterial3D:
			return (jmi.material_override as StandardMaterial3D).albedo_color
	return Color.BLACK


func apply_local_bone_selection_visual(arm_name: String, bone_name: String, part: String) -> void:
	if _last_objects_meta.has(arm_name):
		var meta: Dictionary = _last_objects_meta[arm_name]
		meta["active_bone"] = bone_name
		meta["selected_part"] = part
		var bones: Variant = meta.get("bones", [])
		if bones is Array:
			for b in bones:
				if b is Dictionary:
					var is_match: bool = (not bone_name.is_empty()) and (str(b.get("name", "")) == bone_name)
					b["active"] = is_match
					b["selected"] = is_match
		_last_objects_meta[arm_name] = meta
	_refresh_scene_object_highlights()


func _refresh_scene_object_highlights() -> void:
	for cname in _camera_nodes.keys():
		var holder: Node3D = _camera_nodes[cname]
		if not is_instance_valid(holder):
			continue
		var is_sel: bool = (str(cname) == _selected_id)
		var meta: Dictionary = _last_objects_meta.get(cname, {})
		var col: Color = Color(0.24, 0.94, 1.0) if is_sel else (Color(1.0, 0.84, 0.22) if bool(meta.get("active", false)) else Color(0.65, 0.72, 0.82))
		var wnode: MeshInstance3D = holder.get_node_or_null("CamWire") as MeshInstance3D
		if wnode != null and wnode.material_override is StandardMaterial3D:
			(wnode.material_override as StandardMaterial3D).albedo_color = col
		var lnode: Label3D = holder.get_node_or_null("CamLabel") as Label3D
		if lnode != null:
			lnode.modulate = col
	for lname in _light_nodes.keys():
		var holder: Node3D = _light_nodes[lname]
		if not is_instance_valid(holder):
			continue
		var is_sel: bool = (str(lname) == _selected_id)
		var meta: Dictionary = _last_objects_meta.get(lname, {})
		var col_arr: Variant = meta.get("color", [1.0, 0.96, 0.90])
		var lcol := Color(1.0, 0.96, 0.90)
		if col_arr is Array and col_arr.size() >= 3:
			lcol = Color(float(col_arr[0]), float(col_arr[1]), float(col_arr[2]))
		var col: Color = Color(0.24, 0.94, 1.0) if is_sel else lcol
		var bnode: MeshInstance3D = holder.get_node_or_null("LightBulb") as MeshInstance3D
		if bnode != null and bnode.material_override is StandardMaterial3D:
			(bnode.material_override as StandardMaterial3D).albedo_color = col
		var lnode: Label3D = holder.get_node_or_null("LightLabel") as Label3D
		if lnode != null:
			lnode.modulate = col
	for aname in _armature_nodes.keys():
		var holder: Node3D = _armature_nodes[aname]
		if not is_instance_valid(holder):
			continue
		var meta: Dictionary = _last_objects_meta.get(aname, {})
		_apply_armature_holder_highlights(str(aname), holder, meta)


func _apply_armature_holder_highlights(aname: String, holder: Node3D, meta: Dictionary) -> void:
	if not is_instance_valid(holder):
		return
	var arm_mode: String = str(meta.get("mode", "OBJECT")).to_upper()
	var active_bn: String = str(meta.get("active_bone", ""))
	var sel_part: String = str(meta.get("selected_part", "body")).to_lower()
	var sel_bset: Dictionary = {}
	var sbones: Variant = meta.get("bones", [])
	if sbones is Array:
		for sb_d in sbones:
			if sb_d is Dictionary and bool(sb_d.get("selected", false)):
				sel_bset[str(sb_d.get("name", ""))] = true

	var is_primary: bool = (aname == _selected_id)
	var is_secondary: bool = (not is_primary) and (aname in _selected_ids)
	var is_sel: bool = is_primary or is_secondary
	var use_in_front: bool = _armature_in_front or is_sel or (arm_mode != "OBJECT")
	var depth_mode: BaseMaterial3D.DepthDrawMode = (
		BaseMaterial3D.DEPTH_DRAW_DISABLED if use_in_front else BaseMaterial3D.DEPTH_DRAW_OPAQUE_ONLY
	)
	var obj_col: Color = Color(1.0, 0.72, 0.08, 0.96) if is_primary else Color(1.0, 0.42, 0.10, 0.94)

	for ch in holder.get_children():
		if ch is StaticBody3D:
			var sb_part: String = str(ch.get_meta(&"sb_bone_part", ""))
			var sb_bn: String = str(ch.get_meta(&"sb_bone_name", ""))
			var b_act: bool = (not active_bn.is_empty()) and (sb_bn == active_bn)
			var b_sel: bool = b_act or sel_bset.has(sb_bn)
			if sb_part == "body":
				var bmi: MeshInstance3D = ch.get_node_or_null("BoneMesh") as MeshInstance3D
				if bmi != null and bmi.material_override is StandardMaterial3D:
					var bm: StandardMaterial3D = bmi.material_override as StandardMaterial3D
					bm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
					bm.depth_draw_mode = depth_mode
					bm.no_depth_test = use_in_front
					bm.render_priority = 52 if use_in_front else 42
					if arm_mode == "EDIT":
						bm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED if (b_act or b_sel) else BaseMaterial3D.SHADING_MODE_PER_PIXEL
						bm.albedo_color = Color(1.0, 0.416, 0.0, 0.98) if b_act else (Color(0.878, 0.310, 0.086, 0.95) if b_sel else Color(0.56, 0.62, 0.70, 0.86))
						bm.emission_enabled = b_act or b_sel
						bm.emission = Color(1.0, 0.416, 0.0)
						bm.emission_energy_multiplier = 0.48 if (b_act or b_sel) else 0.0
					elif arm_mode == "POSE":
						bm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED if b_sel else BaseMaterial3D.SHADING_MODE_PER_PIXEL
						bm.albedo_color = Color(0.18, 0.88, 1.0, 0.98) if b_sel else Color(0.36, 0.48, 0.64, 0.84)
						bm.emission_enabled = b_sel
						bm.emission = Color(0.18, 0.88, 1.0)
						bm.emission_energy_multiplier = 0.38 if b_sel else 0.0
					else:
						bm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED if is_sel else BaseMaterial3D.SHADING_MODE_PER_PIXEL
						bm.albedo_color = obj_col if is_sel else Color(0.58, 0.64, 0.72, 0.88)
						bm.emission_enabled = is_sel
						bm.emission = Color(obj_col.r, obj_col.g, obj_col.b)
						bm.emission_energy_multiplier = (0.78 if is_primary else 0.58) if is_sel else 0.0
				var cmi: MeshInstance3D = ch.get_node_or_null("BoneCageWire") as MeshInstance3D
				if cmi != null and cmi.material_override is StandardMaterial3D:
					var cm: StandardMaterial3D = cmi.material_override as StandardMaterial3D
					cm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
					cm.depth_draw_mode = depth_mode
					cm.no_depth_test = use_in_front
					cm.render_priority = 54 if use_in_front else 43
					cm.albedo_color = (
						Color(1.0, 0.94, 0.48, 1.0) if (is_primary and arm_mode == "OBJECT")
						else (Color(1.0, 0.66, 0.24, 1.0) if (is_secondary and arm_mode == "OBJECT")
						else (Color(0.14, 0.08, 0.04, 1.0) if (arm_mode == "EDIT" and b_sel)
						else Color(0.10, 0.12, 0.16, 0.92)))
					)
			elif sb_part in ["head", "tail"]:
				var jmi: MeshInstance3D = ch.get_node_or_null("JointMesh") as MeshInstance3D
				if jmi != null and jmi.material_override is StandardMaterial3D:
					var jm: StandardMaterial3D = jmi.material_override as StandardMaterial3D
					jm.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
					jm.depth_draw_mode = depth_mode
					jm.no_depth_test = use_in_front
					jm.render_priority = 56 if use_in_front else 44
					var j_active: bool = (arm_mode == "EDIT" and b_sel and (sel_part == sb_part or sel_part == "body"))
					var j_hov: bool = (_hovered_bone_arm == aname and _hovered_bone_name == sb_bn and _hovered_bone_part == sb_part)
					if j_active:
						jm.albedo_color = Color(1.0, 0.165, 0.102, 1.0)
						jmi.scale = Vector3(1.25, 1.25, 1.25)
					elif j_hov:
						jm.albedo_color = Color(1.0, 0.96, 0.72, 1.0)
						jmi.scale = Vector3(1.15, 1.15, 1.15)
					elif arm_mode == "POSE" and b_sel:
						jm.albedo_color = Color(1.0, 0.165, 0.102, 1.0)
						jmi.scale = Vector3(1.18, 1.18, 1.18)
					elif is_primary and arm_mode == "OBJECT":
						jm.albedo_color = Color(1.0, 0.92, 0.36, 1.0)
						jmi.scale = Vector3(1.18, 1.18, 1.18)
					elif is_secondary and arm_mode == "OBJECT":
						jm.albedo_color = Color(1.0, 0.56, 0.18, 0.98)
						jmi.scale = Vector3(1.10, 1.10, 1.10)
					else:
						jm.albedo_color = Color(0.48, 0.72, 0.84, 0.90)
						jmi.scale = Vector3.ONE
		elif ch is Label3D and ch.name == "ArmLabel":
			var albl: Label3D = ch as Label3D
			albl.render_priority = 58
			albl.text = ("RIG: %s (%s)" % [aname, arm_mode]) if (is_sel or arm_mode != "OBJECT") else aname
			albl.modulate = (
				Color(1.0, 0.72, 0.14) if (is_primary and arm_mode == "OBJECT")
				else (Color(0.96, 0.42, 0.12) if (is_secondary and arm_mode == "OBJECT")
				else (Color(1.0, 0.56, 0.12) if arm_mode == "EDIT"
				else (Color(0.28, 0.94, 1.0) if arm_mode == "POSE" else Color(0.75, 0.84, 0.92))))
			)


func pick_any_armature_by_ray(
	ray_origin: Vector3,
	ray_dir: Vector3,
	joint_tol: float = 0.058,
	body_tol: float = 0.050
) -> Dictionary:
	var best: Dictionary = {"hit": false}
	var best_d: float = 1e9
	for aname in _armature_nodes.keys():
		var res: Dictionary = pick_armature_bone_by_ray(str(aname), ray_origin, ray_dir, joint_tol, body_tol)
		if bool(res.get("hit", false)):
			var d: float = float(res.get("dist", 1e9))
			if d < best_d:
				best_d = d
				best = res.duplicate()
				best["armature_id"] = str(aname)
	return best


static func resolve_piercing_pick(
	hits: Array[Dictionary],
	current_selected_id: String,
	current_selected_ids: Array[String],
	additive: bool,
	prefer_in_front_armature: bool = true
) -> Dictionary:
	if hits.is_empty():
		return {}
	if prefer_in_front_armature:
		for h_arm in hits:
			if bool(h_arm.get("is_armature", false)):
				var arm_oid: String = str(h_arm.get("oid", ""))
				if additive:
					if not (arm_oid in current_selected_ids):
						return h_arm
				elif current_selected_id != arm_oid:
					return h_arm
				break
	if additive:
		for h in hits:
			var h_oid: String = str(h.get("oid", ""))
			if not h_oid.is_empty() and not (h_oid in current_selected_ids):
				return h
		return hits[0]
	if hits.size() > 1 and not current_selected_id.is_empty():
		for i in range(hits.size()):
			if str(hits[i].get("oid", "")) == current_selected_id:
				return hits[(i + 1) % hits.size()]
	return hits[0]


func pick_object_by_piercing_ray(
	ray_origin: Vector3,
	ray_dir: Vector3,
	max_dist: float,
	space_state: PhysicsDirectSpaceState3D,
	current_selected_id: String,
	current_selected_ids: Array[String],
	additive: bool,
	collision_mask: int = 3
) -> Dictionary:
	if space_state == null:
		return {}
	var unit_d: Vector3 = ray_dir.normalized()
	if unit_d.length_squared() < 1e-6:
		return {}
	var ray_end: Vector3 = ray_origin + unit_d * max_dist
	var excluded: Array[RID] = []
	var hits: Array[Dictionary] = []
	var seen_oids: Dictionary = {}

	for _step in range(16):
		var q := PhysicsRayQueryParameters3D.create(ray_origin, ray_end, collision_mask)
		q.exclude = excluded
		var h: Dictionary = space_state.intersect_ray(q)
		if h.is_empty():
			break
		var col: Object = h.get("collider", null)
		if col is CollisionObject3D:
			excluded.append((col as CollisionObject3D).get_rid())
		if col == null:
			break
		if hits.is_empty() and col.has_meta(&"sb_peer_frustum_id"):
			return {
				"is_peer_frustum": true,
				"peer_frustum_id": str(col.get_meta(&"sb_peer_frustum_id")),
				"position": h.get("position", ray_end),
				"normal": h.get("normal", Vector3.UP),
				"collider": col,
			}
		if col.has_meta(&"sb_object_id"):
			var oid: String = str(col.get_meta(&"sb_object_id"))
			if not oid.is_empty() and not seen_oids.has(oid) and not is_object_locked(oid):
				seen_oids[oid] = true
				var h_pos: Vector3 = h.get("position", ray_end) as Vector3
				hits.append({
					"oid": oid,
					"collider": col,
					"position": h_pos,
					"normal": h.get("normal", Vector3.UP),
					"dist": ray_origin.distance_to(h_pos),
					"is_armature": col.has_meta(&"sb_bone_name") or _armature_nodes.has(oid),
					"bone_name": str(col.get_meta(&"sb_bone_name", "")),
					"bone_part": str(col.get_meta(&"sb_bone_part", "body")),
					"is_peer_frustum": false,
				})

	var arm_hit: Dictionary = pick_any_armature_by_ray(ray_origin, unit_d)
	if bool(arm_hit.get("hit", false)):
		var arm_id: String = str(arm_hit.get("armature_id", ""))
		var arm_pos: Vector3 = arm_hit.get("pos", Vector3.ZERO) as Vector3
		var arm_ray_d: float = ray_origin.distance_to(arm_pos)
		if not arm_id.is_empty() and arm_ray_d <= max_dist and not is_object_locked(arm_id):
			if seen_oids.has(arm_id):
				for i in range(hits.size()):
					if str(hits[i].get("oid", "")) == arm_id:
						hits[i]["is_armature"] = true
						hits[i]["bone_name"] = str(arm_hit.get("bone_name", ""))
						hits[i]["bone_part"] = str(arm_hit.get("part", "body"))
						break
			else:
				seen_oids[arm_id] = true
				hits.append({
					"oid": arm_id,
					"collider": null,
					"position": arm_pos,
					"normal": Vector3.UP,
					"dist": arm_ray_d,
					"is_armature": true,
					"bone_name": str(arm_hit.get("bone_name", "")),
					"bone_part": str(arm_hit.get("part", "body")),
					"is_peer_frustum": false,
				})

	return resolve_piercing_pick(hits, current_selected_id, current_selected_ids, additive, _armature_in_front)


func get_selected_object_id() -> String:
	return _selected_id


func set_lease_visual(
	object_id: String,
	owner_id: String,
	owner_name: String,
	owner_color: String,
	local_peer_id: String
) -> void:
	if not _entries.has(object_id):
		if owner_id.is_empty():
			_pending_leases.erase(object_id)
		else:
			_pending_leases[object_id] = {
				"owner_id": owner_id,
				"owner_name": owner_name,
				"owner_color": owner_color,
				"local_peer_id": local_peer_id,
			}
		return
	_pending_leases.erase(object_id)
	var entry: MeshEntry = _entries[object_id]
	entry.lease_owner_id = owner_id
	entry.lease_owner_name = owner_name
	entry.lease_owner_color = Color.from_string(owner_color, Color(0.3, 0.8, 1.0))
	entry.is_local_lease = (not owner_id.is_empty()) and (owner_id == local_peer_id)
	_update_entry_visual_state(entry)


func clear_all_leases() -> void:
	_pending_leases.clear()
	for oid in _entries.keys():
		var entry: MeshEntry = _entries[oid]
		if entry != null and not entry.lease_owner_id.is_empty():
			entry.lease_owner_id = ""
			entry.lease_owner_name = ""
			entry.is_local_lease = false
			_update_entry_visual_state(entry)


func cycle_shading_mode() -> String:
	match _v2_shading_mode:
		"material":
			set_viewport_shading("solid_wire")
			return "Faces + Wire"
		"solid_wire":
			set_viewport_shading("wireframe")
			return "Wireframe"
		"wireframe":
			set_viewport_shading("xray")
			return "X-Ray"
		"xray":
			set_viewport_shading("solid")
			return "Solid Clay"
		"solid":
			set_viewport_shading("uv_grid")
			return "UV Map Grid"
		_:
			set_viewport_shading("material")
			return "Material (Tex)"


func set_wireframe_all(enabled: bool) -> void:
	set_viewport_shading("wireframe" if enabled else "material")


func get_object_node(object_id: String) -> Node3D:
	if _entries.has(object_id):
		var entry: MeshEntry = _entries[object_id]
		return entry.root
	if _armature_nodes.has(object_id):
		var an: Node3D = _armature_nodes[object_id]
		if is_instance_valid(an):
			return an
	if _scene_object_nodes.has(object_id):
		var sn: Node3D = _scene_object_nodes[object_id]
		if is_instance_valid(sn):
			return sn
	return null


func get_object_ids() -> PackedStringArray:
	var out := PackedStringArray()
	for oid in _entries.keys():
		out.append(str(oid))
	return out


func is_object_locked(object_id: String) -> bool:
	if object_id.is_empty():
		return false
	if _last_objects_meta.has(object_id):
		var meta: Variant = _last_objects_meta[object_id]
		if meta is Dictionary and bool((meta as Dictionary).get("locked", false)):
			return true
	for entry in _last_outliner:
		if entry is Dictionary and str((entry as Dictionary).get("id", "")) == object_id:
			return bool((entry as Dictionary).get("locked", false))
	return false


func get_all_selectable_object_ids() -> PackedStringArray:
	var seen: Dictionary = {}
	var out := PackedStringArray()
	for oid in _entries.keys():
		var s: String = str(oid)
		if not seen.has(s) and not is_object_locked(s):
			seen[s] = true
			out.append(s)
	for aid in _armature_nodes.keys():
		var sa: String = str(aid)
		if not seen.has(sa) and not is_object_locked(sa):
			seen[sa] = true
			out.append(sa)
	for cid in _camera_nodes.keys():
		var sc: String = str(cid)
		if not seen.has(sc) and not is_object_locked(sc):
			seen[sc] = true
			out.append(sc)
	for lid in _light_nodes.keys():
		var sl: String = str(lid)
		if not seen.has(sl) and not is_object_locked(sl):
			seen[sl] = true
			out.append(sl)
	return out


func is_armature_object(object_id: String) -> bool:
	return _armature_nodes.has(object_id) or str(get_object_meta(object_id).get("obj_type", "")).to_upper() == "ARMATURE"


func get_object_aabb_world(object_id: String) -> AABB:
	if _armature_nodes.has(object_id):
		var ah: Node3D = _armature_nodes[object_id]
		if is_instance_valid(ah):
			var laabb: AABB = _armature_aabbs.get(object_id, AABB(Vector3(-0.2, 0.0, -0.2), Vector3(0.4, 0.6, 0.4))) as AABB
			return ah.global_transform * laabb
	if _scene_object_nodes.has(object_id):
		var sn: Node3D = _scene_object_nodes[object_id]
		if is_instance_valid(sn):
			return AABB(sn.global_position - Vector3(0.22, 0.22, 0.22), Vector3(0.44, 0.44, 0.44))
	if not _entries.has(object_id):
		return AABB(Vector3(-0.5, 0.5, -0.5), Vector3.ONE)
	var entry: MeshEntry = _entries[object_id]
	if entry.mesh_instance.mesh == null:
		return AABB(entry.root.global_position - Vector3(0.5, 0.5, 0.5), Vector3.ONE)
	return entry.root.global_transform * entry.mesh_instance.mesh.get_aabb()


func get_stats() -> Dictionary:
	var total_v: int = 0
	var total_t: int = 0
	for oid in _entries.keys():
		var e: MeshEntry = _entries[oid]
		total_v += e.vertex_count
		total_t += e.triangle_count
	return {"objects": _entries.size(), "vertices": total_v, "triangles": total_t}


func _get_or_create_entry(object_id: String) -> MeshEntry:
	if _entries.has(object_id):
		return _entries[object_id]

	var entry := MeshEntry.new()
	entry.object_id = object_id

	entry.root = Node3D.new()
	entry.root.name = "SB_%s" % object_id.validate_node_name()
	add_child(entry.root)

	entry.solid_material = StandardMaterial3D.new()
	entry.solid_material.albedo_color = entry.base_color
	entry.solid_material.roughness = 0.42
	entry.solid_material.metallic = 0.05
	# Match Blender's default double-sided viewport shading (Backface Culling OFF) so thin shells & sharp extrudes never vanish in VR
	entry.solid_material.cull_mode = BaseMaterial3D.CULL_DISABLED

	entry.wire_material = StandardMaterial3D.new()
	entry.wire_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	entry.wire_material.albedo_color = Color(1.0, 0.65, 0.15, 0.95)

	entry.mesh_instance = MeshInstance3D.new()
	entry.mesh_instance.name = "SolidMesh"
	entry.mesh_instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
	entry.root.add_child(entry.mesh_instance)

	entry.wire_instance = MeshInstance3D.new()
	entry.wire_instance.name = "WireOverlay"
	entry.wire_instance.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	entry.wire_instance.scale = Vector3(1.002, 1.002, 1.002)
	entry.wire_instance.visible = (_shading_mode > 0)
	entry.root.add_child(entry.wire_instance)

	entry.body = StaticBody3D.new()
	entry.body.name = "PickBody"
	entry.body.collision_layer = COLLISION_LAYER_MESH
	entry.body.collision_mask = 0
	entry.body.set_meta(&"sb_object_id", object_id)
	entry.root.add_child(entry.body)

	entry.collider = CollisionShape3D.new()
	entry.collider.name = "PickShape"
	entry.body.add_child(entry.collider)

	entry.lease_label = Label3D.new()
	entry.lease_label.name = "LeaseBadge"
	entry.lease_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	entry.lease_label.no_depth_test = true
	entry.lease_label.font_size = 28
	entry.lease_label.pixel_size = 0.0025
	entry.lease_label.outline_size = 6
	entry.lease_label.outline_modulate = Color(0.05, 0.06, 0.09, 0.9)
	entry.lease_label.visible = false
	entry.root.add_child(entry.lease_label)

	entry.role_badge = Label3D.new()
	entry.role_badge.name = "RoleBadge"
	entry.role_badge.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	entry.role_badge.no_depth_test = true
	entry.role_badge.render_priority = 62
	entry.role_badge.font_size = 44
	entry.role_badge.pixel_size = 0.0042
	entry.role_badge.outline_size = 10
	entry.role_badge.outline_modulate = Color(0.04, 0.06, 0.10, 0.94)
	entry.role_badge.visible = false
	entry.root.add_child(entry.role_badge)

	_entries[object_id] = entry
	if _pending_leases.has(object_id):
		var pl: Dictionary = _pending_leases[object_id]
		_pending_leases.erase(object_id)
		set_lease_visual(
			object_id,
			str(pl.get("owner_id", "")),
			str(pl.get("owner_name", "")),
			str(pl.get("owner_color", "#FFFFFF")),
			str(pl.get("local_peer_id", ""))
		)
	return entry


func is_entry_nested_in_another(entry: MeshEntry) -> bool:
	if entry == null or not is_instance_valid(entry.root) or not entry.root.visible or entry.is_cutter or entry.mesh_instance.mesh == null:
		return false
	var entry_aabb: AABB = entry.root.global_transform * entry.mesh_instance.mesh.get_aabb()
	var entry_vol: float = maxf(1e-7, entry_aabb.size.x * entry_aabb.size.y * entry_aabb.size.z)
	var entry_ctr: Vector3 = entry_aabb.get_center()
	for oid_other in _entries.keys():
		if str(oid_other) == entry.object_id:
			continue
		var other: MeshEntry = _entries[oid_other]
		if other == null or not is_instance_valid(other.root) or not other.root.visible or other.is_cutter or other.mesh_instance.mesh == null:
			continue
		var other_aabb: AABB = other.root.global_transform * other.mesh_instance.mesh.get_aabb()
		if not entry_aabb.intersects(other_aabb):
			continue
		var other_vol: float = maxf(1e-7, other_aabb.size.x * other_aabb.size.y * other_aabb.size.z)
		var strictly_smaller: bool = entry_vol < other_vol * 0.98
		var equal_concentric: bool = (entry_vol <= other_vol * 1.15) and other_aabb.grow(0.02).has_point(entry_ctr)
		if strictly_smaller or equal_concentric:
			return true
	return false


func is_object_nested_visual(object_id: String) -> bool:
	if not _entries.has(object_id):
		return false
	return is_entry_nested_in_another(_entries[object_id])


func _has_bound_boolean_modifier(object_id: String, match_cutter_id: String = "") -> bool:
	var meta: Variant = _last_objects_meta.get(object_id, null)
	if not (meta is Dictionary):
		return false
	var mods: Variant = (meta as Dictionary).get("modifiers_rna", null)
	if not (mods is Array):
		return false
	for m in mods:
		if not (m is Dictionary) or str(m.get("type", "")) != "BOOLEAN":
			continue
		var props: Variant = m.get("props", null)
		if not (props is Array):
			continue
		for pr in props:
			if pr is Dictionary and str(pr.get("kind", "")) == "OBJECT":
				var bound: String = str(pr.get("value", "")).strip_edges()
				if not bound.is_empty() and (match_cutter_id.is_empty() or bound == match_cutter_id):
					return true
	return false


func _update_entry_role_badge(entry: MeshEntry, is_primary_sel: bool, is_secondary_sel: bool, has_remote_lease: bool) -> void:
	if entry == null or entry.role_badge == null or not is_instance_valid(entry.role_badge):
		return
	if has_remote_lease or not entry.root.visible:
		entry.role_badge.visible = false
		return

	var badge_text: String = ""
	var badge_col: Color = Color.WHITE
	if entry.is_cutter:
		var cutter_relevant: bool = is_primary_sel or is_secondary_sel or (not _selected_id.is_empty() and _has_bound_boolean_modifier(_selected_id, entry.object_id))
		if cutter_relevant:
			badge_text = "[ACTIVE CUTTER]" if is_primary_sel else "[CUTTER]"
			badge_col = Color(1.0, 0.78, 0.18) if is_primary_sel else Color(1.0, 0.34, 0.38)
	elif _selected_ids.size() >= 2 and (is_primary_sel or is_secondary_sel):
		badge_text = "[ACTIVE]" if is_primary_sel else "[SELECTED]"
		badge_col = Color(1.0, 0.72, 0.14) if is_primary_sel else Color(0.22, 0.94, 1.0)
	elif is_primary_sel and _has_bound_boolean_modifier(entry.object_id):
		badge_text = "[BOOL TARGET]"
		badge_col = Color(1.0, 0.80, 0.28)

	if badge_text.is_empty():
		entry.role_badge.visible = false
		return
	entry.role_badge.visible = true
	entry.role_badge.text = badge_text
	entry.role_badge.modulate = badge_col
	var top_y: float = 0.65
	if entry.mesh_instance != null and entry.mesh_instance.mesh != null:
		top_y = entry.mesh_instance.mesh.get_aabb().end.y + 0.32
	entry.role_badge.position = Vector3(0.0, top_y, 0.0)


func set_weight_paint_visual_mode(enabled: bool) -> void:
	if _weight_paint_visual_mode == enabled:
		return
	_weight_paint_visual_mode = enabled
	for oid in _entries.keys():
		_update_entry_visual_state(_entries[oid])


func _update_entry_visual_state(entry: MeshEntry) -> void:
	var is_primary_sel: bool = (entry.object_id == _selected_id)
	var is_secondary_sel: bool = (not is_primary_sel) and (entry.object_id in _selected_ids)
	var is_selected: bool = is_primary_sel or is_secondary_sel
	var has_remote_lease: bool = (not entry.lease_owner_id.is_empty()) and (not entry.is_local_lease)
	var has_tex: bool = (entry.texture_type != "solid") or (entry.paint_texture != null)
	var base_solid_col: Color = Color.WHITE if has_tex else entry.base_color
	var scope_dimmed: bool = (not _scope_isolated_id.is_empty()) and (entry.object_id != _scope_isolated_id)
	var is_nested_sel: bool = (
		is_selected
		and _selection_mode == "object"
		and not entry.is_cutter
		and not has_remote_lease
		and _v2_shading_mode != "wireframe"
		and _v2_shading_mode != "xray"
		and is_entry_nested_in_another(entry)
	)

	_ensure_shading_materials()
	_update_entry_role_badge(entry, is_primary_sel, is_secondary_sel, has_remote_lease)
	# Apply unmistakable high-contrast Fresnel rim overlay in Object Mode (X-ray depth_test_disabled if nested inside another shape!):
	# Primary Active = Bright Blender Orange (#FF9900), Secondary Multi-Selected = Electric Cyan (#26E8FF)!
	if _selection_mode == "object" and not entry.is_cutter and not has_remote_lease and _v2_shading_mode != "wireframe" and not _weight_paint_visual_mode:
		if is_primary_sel:
			entry.mesh_instance.material_overlay = _primary_sel_xray_overlay_mat if is_nested_sel else _primary_sel_overlay_mat
		elif is_secondary_sel:
			entry.mesh_instance.material_overlay = _secondary_sel_xray_overlay_mat if is_nested_sel else _secondary_sel_overlay_mat
		else:
			entry.mesh_instance.material_overlay = null
	else:
		entry.mesh_instance.material_overlay = null

	# Live Boolean Cutter objects render as translucent crimson wireframe cutters!
	if entry.is_cutter:
		entry.mesh_instance.visible = true
		entry.mesh_instance.material_override = null
		entry.solid_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		entry.solid_material.albedo_color = Color(1.0, 0.24, 0.28, 0.14)
		entry.wire_instance.visible = true
		entry.wire_material.albedo_color = Color(1.0, 0.30, 0.34, 1.0) if not is_selected else Color(1.0, 0.78, 0.18, 1.0)
		entry.wire_material.no_depth_test = false
		entry.wire_material.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
		entry.wire_material.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_OPAQUE_ONLY
		entry.wire_material.render_priority = 0
		entry.lease_label.visible = false
		return

	_ensure_shading_materials()

	# Single source of truth for all 7 Viewport Shading modes (persists across SBMS updates & spawns!)
	match _v2_shading_mode:
		"wireframe":
			entry.mesh_instance.visible = false
			entry.mesh_instance.material_override = null
			entry.wire_instance.visible = true
			entry.wire_material.no_depth_test = false
			entry.wire_material.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
			entry.wire_material.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_OPAQUE_ONLY
			entry.wire_material.render_priority = 0
			entry.wire_material.albedo_color = (
				Color(0.28, 0.88, 1.0, 0.98)
				if (is_selected and _selection_mode != "object")
				else (Color(1.0, 0.65, 0.15, 1.0) if is_selected else Color(0.76, 0.86, 0.98, 0.88))
			)
			entry.lease_label.visible = has_remote_lease
			return
		"xray":
			entry.mesh_instance.visible = true
			entry.mesh_instance.material_override = null
			entry.solid_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			entry.solid_material.albedo_color = Color(base_solid_col.r, base_solid_col.g, base_solid_col.b, 0.16 if scope_dimmed else 0.32)
			entry.wire_instance.visible = true
			entry.wire_material.no_depth_test = true
			entry.wire_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			entry.wire_material.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
			entry.wire_material.render_priority = 48
			entry.wire_material.albedo_color = (
				Color(0.28, 0.88, 1.0, 0.95)
				if (is_selected and _selection_mode != "object")
				else (Color(1.0, 0.65, 0.15, 1.0) if is_selected else Color(0.72, 0.82, 0.95, 0.78))
			)
			entry.lease_label.visible = has_remote_lease
			return
		"solid":
			entry.mesh_instance.visible = true
			entry.mesh_instance.material_override = _clay_mat
			entry.wire_material.no_depth_test = false
			entry.wire_material.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
			entry.wire_material.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_OPAQUE_ONLY
			entry.wire_material.render_priority = 0
		"face_orientation":
			entry.mesh_instance.visible = true
			entry.mesh_instance.material_override = _face_orient_mat
			entry.wire_material.no_depth_test = false
			entry.wire_material.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
			entry.wire_material.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_OPAQUE_ONLY
			entry.wire_material.render_priority = 0
		"uv_grid":
			entry.mesh_instance.visible = true
			entry.mesh_instance.material_override = _uv_grid_mat
			entry.wire_material.no_depth_test = false
			entry.wire_material.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
			entry.wire_material.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_OPAQUE_ONLY
			entry.wire_material.render_priority = 0
		_: # "material" or "solid_wire"
			entry.mesh_instance.visible = true
			entry.mesh_instance.material_override = null
			if scope_dimmed:
				entry.solid_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
				entry.solid_material.albedo_color = Color(base_solid_col.r, base_solid_col.g, base_solid_col.b, 0.16)
			else:
				entry.solid_material.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
				entry.solid_material.albedo_color = base_solid_col
			entry.wire_material.no_depth_test = false
			entry.wire_material.transparency = BaseMaterial3D.TRANSPARENCY_DISABLED
			entry.wire_material.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_OPAQUE_ONLY
			entry.wire_material.render_priority = 0

	if has_remote_lease:
		entry.wire_instance.visible = true
		entry.wire_material.albedo_color = entry.lease_owner_color
		entry.lease_label.visible = true
		entry.lease_label.text = "Editing: %s" % entry.lease_owner_name
		entry.lease_label.modulate = entry.lease_owner_color
		var top_y: float = 0.65
		if entry.mesh_instance.mesh != null:
			top_y = entry.mesh_instance.mesh.get_aabb().end.y + 0.16
		entry.lease_label.position = Vector3(0.0, top_y, 0.0)
	elif is_selected:
		entry.wire_instance.visible = true
		if is_nested_sel:
			entry.wire_material.no_depth_test = true
			entry.wire_material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
			entry.wire_material.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
			entry.wire_material.render_priority = 48
			entry.wire_material.albedo_color = (
				Color(1.0, 0.72, 0.10, 0.92) if is_primary_sel else Color(0.22, 0.94, 1.0, 0.90)
			)
		else:
			entry.wire_material.albedo_color = (
				Color(0.118, 0.133, 0.161, 0.96) # High-contrast dark charcoal (#1E2229) for Faces+Wire & Edit topology over light surfaces!
				if (_selection_mode != "object" or _v2_shading_mode == "solid_wire")
				else (Color(1.0, 0.60, 0.0, 1.0) if is_primary_sel else Color(0.15, 0.91, 1.0, 1.0)) # #FF9900 primary vs #26E8FF secondary!
			)
		entry.lease_label.visible = false
	else:
		entry.wire_instance.visible = (_v2_shading_mode == "solid_wire") or (entry.mesh_instance.mesh == null and entry.wire_instance.mesh != null)
		entry.wire_material.albedo_color = Color(0.118, 0.133, 0.161, 0.92)
		entry.lease_label.visible = false
