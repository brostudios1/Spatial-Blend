class_name SpatialNodeGraph
extends Node3D

## SpatialBlend v2 — Phase 3 3D Spatial Node Editor.
##
## Features:
##   - Supports live Blender 5.3 Geometry Nodes & Shader Nodes
##   - Pack / Unpack: blooms into grabbable 3D Node Cards in a concave arc or folds into a glowing Node Orb
##   - Official Blender socket color coding on 3D socket spheres (collision layer 128)
##   - 3D Cubic Bezier wire rendering (`_sample_cubic_bezier`) + in-flight wire pulling
##   - Drop wire into empty air -> opens type-filtered 3D Add Node Browser right at your hand
##   - Support Trigger Wire Slicing: cuts any wire intersecting the Support hand slice ray
##   - Drag-to-Slot: dropping a 3D object onto an OBJECT socket binds it live in Blender.

signal command_requested(op: String, object_id: String, params: Dictionary)
signal graph_visibility_changed(is_visible: bool)
signal node_selected(node_name: String)
signal tree_state_applied(state: Dictionary, active_node: String)
signal sidebar_toggle_requested()

const NODE_COLLISION_LAYER: int = 128

var owner_object_id: String = ""
var tree_kind: String = "GEOMETRY"
var is_packed: bool = true
var selected_node_name: String = ""
var show_wire_colors: bool = true

var _graph_root: Node3D = null
var _orb_node: Area3D = null
var _orb_label: Label3D = null
var _hide_btn_area: Area3D = null
var _sidebar_btn_area: Area3D = null
var _wires_mesh: MeshInstance3D = null
var _live_wire_mesh: MeshInstance3D = null

var _node_cards: Dictionary = {} # node_name -> Node3D
var _card_bg_mats: Dictionary = {} # node_name -> StandardMaterial3D
var _card_base_colors: Dictionary = {} # node_name -> Color
var _card_rims: Dictionary = {} # node_name -> MeshInstance3D
var _socket_positions: Dictionary = {} # "node::in/out::socket_id" -> Node3D marker
var _max_card_top_y: float = 0.24
var _nodes_data: Array = []
var _links_data: Array = []
var _catalog_data: Array = []
var _catalog_by_kind: Dictionary = {}
var group_breadcrumb: Array = []
var last_link_rejected_reason: String = ""

# Wire dragging & magnetic port snapping state
var _dragging_wire: bool = false
var _drag_from_node: String = ""
var _drag_from_socket: String = ""
var _drag_from_type: String = ""
var _drag_start_world: Vector3 = Vector3.ZERO
var _drag_end_world: Vector3 = Vector3.ZERO
var _snapped_target_node: String = ""
var _snapped_target_socket: String = ""
var _snap_halo: MeshInstance3D = null
var _feedback_label: Label3D = null
var _feedback_hide_msec: int = 0

# Floating Drop-in-Air Add Node Browser
var _browser_root: Node3D = null


func _ready() -> void:
	_build_base_nodes()
	set_graph_visible(false)


func _process(_delta: float) -> void:
	if _feedback_label != null and _feedback_label.visible and _feedback_hide_msec > 0 and Time.get_ticks_msec() >= _feedback_hide_msec:
		_feedback_label.visible = false
	if visible and not is_packed:
		_rebuild_bezier_wires()
		if _dragging_wire:
			_rebuild_live_drag_wire()


func set_graph_visible(vis: bool) -> void:
	visible = vis
	if not vis:
		cancel_active_wire_drag()
		if _browser_root != null:
			_browser_root.visible = false
		if _feedback_label != null:
			_feedback_label.visible = false
	_sync_colliders()
	graph_visibility_changed.emit(vis)


func cancel_active_wire_drag() -> void:
	_dragging_wire = false
	_drag_from_node = ""
	_drag_from_socket = ""
	_drag_from_type = ""
	_drag_start_world = Vector3.ZERO
	_drag_end_world = Vector3.ZERO
	_snapped_target_node = ""
	_snapped_target_socket = ""
	if _live_wire_mesh != null:
		_live_wire_mesh.visible = false
		_tint_live_wire(Color(1.0, 0.86, 0.25))
	if _snap_halo != null:
		_snap_halo.visible = false
		_tint_snap_halo(Color(0.28, 1.0, 0.78, 0.96))


func _tint_snap_halo(col: Color) -> void:
	if _snap_halo != null:
		var mat: StandardMaterial3D = _snap_halo.material_override as StandardMaterial3D
		if mat != null:
			mat.albedo_color = col


func _tint_live_wire(col: Color) -> void:
	if _live_wire_mesh != null:
		var mat: StandardMaterial3D = _live_wire_mesh.material_override as StandardMaterial3D
		if mat != null:
			mat.albedo_color = col


func toggle_graph_visible() -> bool:
	set_graph_visible(not visible)
	return visible


func _sync_colliders() -> void:
	_set_area_subtree_active(_hide_btn_area, visible)
	_set_area_subtree_active(_sidebar_btn_area, visible and (not is_packed))
	_set_area_subtree_active(_orb_node, visible and is_packed)
	_set_area_subtree_active(_graph_root, visible and (not is_packed))
	_set_area_subtree_active(_browser_root, visible and _browser_root != null and _browser_root.visible)


func _set_area_subtree_active(node: Node, active: bool) -> void:
	if node == null:
		return
	if node is Area3D:
		var a: Area3D = node as Area3D
		a.collision_layer = NODE_COLLISION_LAYER if active else 0
	elif node is CollisionShape3D:
		(node as CollisionShape3D).disabled = not active
	for ch in node.get_children():
		_set_area_subtree_active(ch, active)


func apply_node_tree_state(state: Dictionary, anchor_world_pos: Vector3) -> void:
	var src: Dictionary = state
	if (not src.has("nodes")) and state.get("node_tree") is Dictionary:
		src = state.get("node_tree", {}) as Dictionary

	owner_object_id = str(src.get("object_id", state.get("object_id", "")))
	tree_kind = str(src.get("tree_kind", state.get("tree_kind", "GEOMETRY"))).to_upper()
	is_packed = bool(src.get("packed", state.get("packed", false)))
	_nodes_data = src.get("nodes", []) if src.get("nodes") is Array else []
	_links_data = src.get("links", []) if src.get("links") is Array else []

	var bc_raw: Variant = state.get("breadcrumb", src.get("breadcrumb", []))
	group_breadcrumb = (bc_raw as Array).duplicate() if bc_raw is Array else []

	if src.has("catalog") and src.get("catalog") is Array:
		_catalog_data = src.get("catalog", []) as Array
		_catalog_by_kind[tree_kind] = _catalog_data
	elif state.has("catalog") and state.get("catalog") is Array:
		_catalog_data = state.get("catalog", []) as Array
		_catalog_by_kind[tree_kind] = _catalog_data
	else:
		var cached_cat: Variant = _catalog_by_kind.get(tree_kind, [])
		_catalog_data = cached_cat if cached_cat is Array else []

	if not visible:
		global_position = anchor_world_pos + Vector3(0.0, 0.35, 0.0)

	_orb_node.visible = is_packed
	var orb_owner: String = "Scene" if owner_object_id.is_empty() else owner_object_id
	if not group_breadcrumb.is_empty():
		var bc_parts: PackedStringArray = PackedStringArray()
		for b in group_breadcrumb:
			bc_parts.append(str(b))
		orb_owner = "%s / %s" % [orb_owner, " / ".join(bc_parts)]
	_orb_label.text = "%s ORB\n%s" % [tree_kind, orb_owner]
	_graph_root.visible = not is_packed
	_wires_mesh.visible = not is_packed
	if _hide_btn_area != null:
		_hide_btn_area.position = Vector3(0.0, 0.22, 0.02) if is_packed else Vector3(-0.14, 0.34, 0.04)
	if _sidebar_btn_area != null:
		_sidebar_btn_area.visible = not is_packed
		_sidebar_btn_area.position = Vector3(0.14, 0.34, 0.04)

	if not is_packed:
		_rebuild_node_cards(_nodes_data)
		_resolve_initial_selection()
		_refresh_card_selection_highlight()
		_rebuild_bezier_wires()
		var bar_y: float = maxf(0.34, _max_card_top_y + 0.068)
		if _hide_btn_area != null:
			_hide_btn_area.position = Vector3(-0.14, bar_y, 0.04)
		if _sidebar_btn_area != null:
			_sidebar_btn_area.position = Vector3(0.14, bar_y, 0.04)

	set_graph_visible(true)
	tree_state_applied.emit(state, selected_node_name)


func get_group_breadcrumb() -> Array:
	return group_breadcrumb.duplicate()


func apply_node_catalog(st: Dictionary) -> void:
	var kind: String = str(st.get("tree_kind", tree_kind)).to_upper()
	var raw: Variant = st.get("items", st.get("nodes", st.get("catalog", [])))
	var raw_list: Array = raw if raw is Array else []
	var normalized: Array = []
	for entry in raw_list:
		if entry is Dictionary:
			var e: Dictionary = entry as Dictionary
			var idname: String = str(e.get("idname", e.get("id", e.get("name", ""))))
			if idname.is_empty():
				continue
			var label: String = str(e.get("label", e.get("name", idname)))
			var category: String = str(e.get("category", e.get("group", "")))
			var accepts: Array = e.get("accepts", []) if e.get("accepts") is Array else []
			normalized.append({
				"idname": idname,
				"label": label,
				"category": category,
				"accepts": accepts,
			})
		elif entry is String and not str(entry).is_empty():
			var s_id: String = str(entry)
			normalized.append({"idname": s_id, "label": s_id, "category": "", "accepts": []})
	_catalog_by_kind[kind] = normalized
	if kind == tree_kind.to_upper() or _catalog_data.is_empty():
		_catalog_data = normalized
	if _browser_root != null and _browser_root.visible:
		_show_drop_add_browser(_browser_root.global_position)


func get_node_catalog(kind: String = "") -> Array:
	var k: String = kind.to_upper() if not kind.is_empty() else tree_kind.to_upper()
	var cached: Variant = _catalog_by_kind.get(k, [])
	return cached if cached is Array else []


func select_node(node_name: String) -> void:
	if node_name.is_empty():
		return
	selected_node_name = node_name
	_refresh_card_selection_highlight()
	node_selected.emit(node_name)


func set_wire_colors_enabled(enabled: bool) -> void:
	show_wire_colors = enabled
	if visible and not is_packed:
		_rebuild_bezier_wires()


func _resolve_initial_selection() -> void:
	if not selected_node_name.is_empty() and _node_cards.has(selected_node_name):
		return
	for n_item in _nodes_data:
		if n_item is Dictionary:
			var nm: String = str(n_item.get("name", ""))
			if nm not in ["Group Input", "GroupInput", "Group Output", "GroupOutput", "Material Output"]:
				selected_node_name = nm
				return
	if _nodes_data.size() > 0 and _nodes_data[0] is Dictionary:
		selected_node_name = str(_nodes_data[0].get("name", ""))


func _refresh_card_selection_highlight() -> void:
	for nm in _card_bg_mats.keys():
		var mat: StandardMaterial3D = _card_bg_mats[nm]
		var is_sel: bool = (str(nm) == selected_node_name)
		if mat != null:
			var base_c: Color = _card_base_colors.get(nm, Color(0.08, 0.11, 0.17, 0.96))
			mat.albedo_color = base_c
			mat.emission_enabled = false
		if _card_rims.has(nm):
			var rim: MeshInstance3D = _card_rims[nm]
			if is_instance_valid(rim):
				rim.visible = is_sel


func toggle_pack() -> void:
	if owner_object_id.is_empty() and tree_kind.to_upper() != "COMPOSITOR":
		return
	if is_packed:
		command_requested.emit("unpack_node_tree", owner_object_id, {"tree_kind": tree_kind})
	else:
		command_requested.emit("pack_node_tree", owner_object_id, {"tree_kind": tree_kind})


static func are_socket_types_compatible(from_type: String, to_type: String) -> bool:
	var a: String = from_type.to_upper()
	var b: String = to_type.to_upper()
	if a.is_empty() or b.is_empty():
		return true
	if a == "CUSTOM" or b == "CUSTOM" or a == "VIRTUAL" or b == "VIRTUAL":
		return true
	if a == b:
		return true
	if a == "SHADER" or b == "SHADER" or a == "GEOMETRY" or b == "GEOMETRY":
		return false
	var numeric_group: PackedStringArray = PackedStringArray(["VALUE", "FLOAT", "INT", "BOOLEAN", "VECTOR", "RGBA", "COLOR"])
	if a in numeric_group and b in numeric_group:
		return true
	if (a == "ROTATION" and b == "VECTOR") or (a == "VECTOR" and b == "ROTATION"):
		return true
	return false


func begin_wire_drag(from_node: String, from_socket: String, socket_type: String, start_world: Vector3) -> void:
	_dragging_wire = true
	_drag_from_node = from_node
	_drag_from_socket = from_socket
	_drag_from_type = socket_type.to_upper()
	_drag_start_world = start_world
	_drag_end_world = start_world
	_live_wire_mesh.visible = true
	_tint_live_wire(Color(1.0, 0.86, 0.25))


func update_wire_drag(hand_world_pos: Vector3) -> void:
	if not _dragging_wire:
		return
	var snap: Dictionary = find_magnetic_input_socket(hand_world_pos, 0.095)
	if not snap.is_empty():
		_snapped_target_node = str(snap["node"])
		_snapped_target_socket = str(snap["socket"])
		_drag_end_world = snap["pos"] as Vector3
		if _snap_halo != null:
			_snap_halo.global_position = _drag_end_world
			_snap_halo.visible = true
			_tint_snap_halo(Color(0.28, 1.0, 0.78, 0.96))
		_tint_live_wire(Color(1.0, 0.86, 0.25))
		if _feedback_label != null:
			_feedback_label.visible = false
		return
	var bad: Dictionary = _find_nearest_incompatible_input_socket(hand_world_pos, 0.095)
	if not bad.is_empty():
		_snapped_target_node = ""
		_snapped_target_socket = ""
		_drag_end_world = bad["pos"] as Vector3
		if _snap_halo != null:
			_snap_halo.global_position = _drag_end_world
			_snap_halo.visible = true
			_tint_snap_halo(Color(1.0, 0.22, 0.22, 0.96))
		_tint_live_wire(Color(1.0, 0.22, 0.22))
		if _feedback_label != null:
			_feedback_label.text = "Incompatible: %s -> %s" % [_drag_from_type, str(bad["type"])]
			_feedback_label.global_position = _drag_end_world + Vector3(0.0, 0.045, 0.0)
			_feedback_label.visible = true
		return
	_snapped_target_node = ""
	_snapped_target_socket = ""
	_drag_end_world = hand_world_pos
	if _snap_halo != null:
		_snap_halo.visible = false
	if _feedback_label != null:
		_feedback_label.visible = false
	_tint_live_wire(Color(1.0, 0.86, 0.25))


func find_magnetic_input_socket(world_pos: Vector3, snap_radius: float = 0.095) -> Dictionary:
	var best_d: float = snap_radius
	var best: Dictionary = {}
	for key in _socket_positions.keys():
		var parts: PackedStringArray = str(key).split("::")
		if parts.size() != 3 or parts[1] != "in" or parts[0] == _drag_from_node:
			continue
		var marker: Node3D = _socket_positions[key]
		if not is_instance_valid(marker):
			continue
		var target_type: String = str(marker.get_meta(&"sb_socket_type", ""))
		if not are_socket_types_compatible(_drag_from_type, target_type):
			continue
		var d: float = marker.global_position.distance_to(world_pos)
		if d < best_d:
			best_d = d
			best = {"node": parts[0], "socket": parts[2], "pos": marker.global_position}
	return best


func _find_nearest_incompatible_input_socket(world_pos: Vector3, snap_radius: float = 0.095) -> Dictionary:
	var best_d: float = snap_radius
	var best: Dictionary = {}
	for key in _socket_positions.keys():
		var parts: PackedStringArray = str(key).split("::")
		if parts.size() != 3 or parts[1] != "in" or parts[0] == _drag_from_node:
			continue
		var marker: Node3D = _socket_positions[key]
		if not is_instance_valid(marker):
			continue
		var target_type: String = str(marker.get_meta(&"sb_socket_type", ""))
		if are_socket_types_compatible(_drag_from_type, target_type):
			continue
		var d: float = marker.global_position.distance_to(world_pos)
		if d < best_d:
			best_d = d
			best = {"node": parts[0], "socket": parts[2], "pos": marker.global_position, "type": target_type}
	return best


func finish_wire_drag(target_node: String, target_socket: String, drop_world_pos: Vector3) -> void:
	if not _dragging_wire:
		return
	var from_node: String = _drag_from_node
	var from_sock: String = _drag_from_socket
	var from_type: String = _drag_from_type
	var final_node: String = target_node if not target_node.is_empty() else _snapped_target_node
	var final_sock: String = target_socket if not target_socket.is_empty() else _snapped_target_socket
	cancel_active_wire_drag()

	if not final_node.is_empty() and not final_sock.is_empty():
		var target_type: String = ""
		var marker_v: Variant = _socket_positions.get("%s::in::%s" % [final_node, final_sock], null)
		if marker_v is Node3D and is_instance_valid(marker_v as Node3D):
			target_type = str((marker_v as Node3D).get_meta(&"sb_socket_type", ""))
		if not are_socket_types_compatible(from_type, target_type):
			last_link_rejected_reason = "Incompatible sockets: %s -> %s" % [from_type, target_type]
			if _feedback_label != null:
				_feedback_label.text = last_link_rejected_reason
				_feedback_label.global_position = drop_world_pos + Vector3(0.0, 0.05, 0.0)
				_feedback_label.visible = true
				_feedback_hide_msec = Time.get_ticks_msec() + 2500
			return
		last_link_rejected_reason = ""
		command_requested.emit("link_sockets", owner_object_id, {
			"tree_kind": tree_kind,
			"from_node": from_node,
			"from_socket": from_sock,
			"to_node": final_node,
			"to_socket": final_sock,
		})
	else:
		# Dropped in empty air -> spawn type-filtered Add Node Browser right at drop point!
		_drag_from_node = from_node
		_drag_from_socket = from_sock
		_drag_from_type = from_type
		_show_drop_add_browser(drop_world_pos)
		_drag_from_node = ""
		_drag_from_socket = ""
		_drag_from_type = ""


## Support Trigger Wire Slicing: find closest Bezier wire segment to controller ray/tip and slice it!
func try_slice_wire_near(world_point: Vector3, max_dist: float = 0.08) -> bool:
	if not visible or is_packed:
		return false
	for link in _links_data:
		if not (link is Dictionary):
			continue
		var p0: Vector3 = _get_socket_world_pos(str(link.get("from_node", "")), "out", str(link.get("from_socket", "")))
		var p3: Vector3 = _get_socket_world_pos(str(link.get("to_node", "")), "in", str(link.get("to_socket", "")))
		if p0 == Vector3.ZERO and p3 == Vector3.ZERO:
			continue
		var span: float = maxf(0.12, p0.distance_to(p3) * 0.42)
		var p1: Vector3 = p0 + Vector3(span, 0.0, 0.0)
		var p2: Vector3 = p3 - Vector3(span, 0.0, 0.0)
		for s in range(1, 12):
			var t: float = float(s) / 12.0
			var pt: Vector3 = _sample_cubic(p0, p1, p2, p3, t)
			if pt.distance_to(world_point) <= max_dist:
				command_requested.emit("unlink_sockets", owner_object_id, {
					"tree_kind": tree_kind,
					"from_node": str(link.get("from_node", "")),
					"from_socket": str(link.get("from_socket", "")),
					"to_node": str(link.get("to_node", "")),
					"to_socket": str(link.get("to_socket", "")),
				})
				return true
	return false


## Spatial Drag-to-Slot: drop a held 3D scene object directly onto an OBJECT socket in 3D space.
func try_drop_object_onto_node_socket(dropped_object_id: String, world_pos: Vector3) -> bool:
	if not visible or is_packed or (owner_object_id.is_empty() and tree_kind.to_upper() != "COMPOSITOR"):
		return false
	for skey in _socket_positions.keys():
		var marker: Node3D = _socket_positions[skey]
		if not is_instance_valid(marker):
			continue
		if str(marker.get_meta(&"sb_socket_type", "")) != "OBJECT":
			continue
		if marker.global_position.distance_to(world_pos) <= 0.14:
			command_requested.emit("bind_object_socket", owner_object_id, {
				"tree_kind": tree_kind,
				"node_name": str(marker.get_meta(&"sb_node_name", "")),
				"socket": str(marker.get_meta(&"sb_socket_id", "")),
				"target_object_id": dropped_object_id,
			})
			return true
	return false


## Scrub an unlinked numeric input socket inline in 3D space!
func scrub_node_socket(node_name: String, socket_id: String, new_value: Variant) -> void:
	command_requested.emit("set_node_input", owner_object_id, {
		"tree_kind": tree_kind,
		"node_name": node_name,
		"socket": socket_id,
		"value": new_value,
	})


func move_node_card(node_name: String, new_world_pos: Vector3) -> void:
	if not _node_cards.has(node_name):
		return
	var card: Node3D = _node_cards[node_name]
	card.global_position = new_world_pos
	var lp: Vector3 = _graph_root.to_local(new_world_pos)
	command_requested.emit("move_node", owner_object_id, {
		"tree_kind": tree_kind,
		"node_name": node_name,
		"pos3d": [lp.x, lp.y, lp.z],
	})


# ---------------------------------------------------------------------------
# 3D Node Card, Socket Sphere & Cubic Bezier Wire Construction
# ---------------------------------------------------------------------------

func _build_base_nodes() -> void:
	_graph_root = Node3D.new()
	_graph_root.name = "UnpackedGraphRoot"
	add_child(_graph_root)

	# Glowing Pack/Unpack Node Orb
	_orb_node = Area3D.new()
	_orb_node.name = "NodeOrb"
	_orb_node.collision_layer = NODE_COLLISION_LAYER
	_orb_node.collision_mask = 0
	_orb_node.set_meta(&"sb_node_orb", true)
	var omesh := MeshInstance3D.new()
	var sph := SphereMesh.new()
	sph.radius = 0.09
	sph.height = 0.18
	omesh.mesh = sph
	var omat := StandardMaterial3D.new()
	omat.albedo_color = Color(0.16, 0.88, 0.72, 0.85)
	omat.emission_enabled = true
	omat.emission = Color(0.12, 0.92, 0.74)
	omat.emission_energy_multiplier = 1.6
	omat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	omesh.material_override = omat
	_orb_node.add_child(omesh)
	var ocs := CollisionShape3D.new()
	var osph := SphereShape3D.new()
	osph.radius = 0.11
	ocs.shape = osph
	_orb_node.add_child(ocs)
	_orb_label = Label3D.new()
	_orb_label.pixel_size = 0.0012
	_orb_label.font_size = 20
	_orb_label.position = Vector3(0.0, 0.13, 0.0)
	_orb_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_orb_node.add_child(_orb_label)
	var orb_ico := Sprite3D.new()
	orb_ico.name = "NodeOrbBlenderIcon"
	orb_ico.texture = BlenderIcons.get_icon("nodetree", 32)
	orb_ico.pixel_size = 0.0014
	orb_ico.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	orb_ico.no_depth_test = true
	orb_ico.render_priority = 92
	orb_ico.position = Vector3(0.0, 0.0, 0.095)
	_orb_node.add_child(orb_ico)
	add_child(_orb_node)

	_wires_mesh = MeshInstance3D.new()
	_wires_mesh.name = "BezierWires"
	var wmat := StandardMaterial3D.new()
	wmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	wmat.vertex_color_use_as_albedo = true
	_wires_mesh.material_override = wmat
	add_child(_wires_mesh)

	_live_wire_mesh = MeshInstance3D.new()
	_live_wire_mesh.name = "InFlightWire"
	_live_wire_mesh.top_level = true
	_live_wire_mesh.visible = false
	var lmat := StandardMaterial3D.new()
	lmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	lmat.albedo_color = Color(1.0, 0.86, 0.25)
	_live_wire_mesh.material_override = lmat
	add_child(_live_wire_mesh)

	_snap_halo = MeshInstance3D.new()
	_snap_halo.name = "MagneticSnapHalo"
	_snap_halo.top_level = true
	var htm := TorusMesh.new()
	htm.inner_radius = 0.018
	htm.outer_radius = 0.028
	_snap_halo.mesh = htm
	var h_smat := StandardMaterial3D.new()
	h_smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	h_smat.albedo_color = Color(0.28, 1.0, 0.78, 0.96)
	h_smat.no_depth_test = true
	h_smat.render_priority = 96
	_snap_halo.material_override = h_smat
	_snap_halo.visible = false
	add_child(_snap_halo)

	_feedback_label = Label3D.new()
	_feedback_label.name = "WireFeedbackLabel"
	_feedback_label.top_level = true
	_feedback_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_feedback_label.pixel_size = 0.00095
	_feedback_label.font_size = 22
	_feedback_label.outline_size = 4
	_feedback_label.modulate = Color(1.0, 0.40, 0.40)
	_feedback_label.no_depth_test = true
	_feedback_label.render_priority = 98
	_feedback_label.visible = false
	add_child(_feedback_label)

	_browser_root = Node3D.new()
	_browser_root.name = "DropAddNodeBrowser"
	_browser_root.top_level = true
	_browser_root.visible = false
	add_child(_browser_root)

	# Clickable 3D "[X] HIDE NODES" dismiss bar always visible above the graph / orb!
	_hide_btn_area = Area3D.new()
	_hide_btn_area.name = "HideNodesButton"
	_hide_btn_area.collision_layer = NODE_COLLISION_LAYER
	_hide_btn_area.collision_mask = 0
	_hide_btn_area.position = Vector3(0.0, 0.34, 0.04)
	_hide_btn_area.set_meta(&"sb_node_hide_btn", true)
	var hmesh := MeshInstance3D.new()
	var hbm := BoxMesh.new()
	hbm.size = Vector3(0.24, 0.056, 0.016)
	hmesh.mesh = hbm
	var hmat := StandardMaterial3D.new()
	hmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	hmat.albedo_color = Color(0.68, 0.16, 0.20, 0.94)
	hmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	hmat.no_depth_test = true
	hmat.render_priority = 90
	hmesh.material_override = hmat
	_hide_btn_area.add_child(hmesh)
	var hcs := CollisionShape3D.new()
	var hbox := BoxShape3D.new()
	hbox.size = Vector3(0.26, 0.072, 0.034)
	hcs.shape = hbox
	_hide_btn_area.add_child(hcs)
	var hlbl := Label3D.new()
	hlbl.text = "[X] HIDE NODES"
	hlbl.pixel_size = 0.00095
	hlbl.font_size = 22
	hlbl.outline_size = 4
	hlbl.position = Vector3(0.0, 0.0, 0.012)
	hlbl.modulate = Color(1.0, 0.95, 0.95)
	hlbl.no_depth_test = true
	hlbl.render_priority = 95
	_hide_btn_area.add_child(hlbl)
	add_child(_hide_btn_area)

	# Clickable 3D "[N] SIDEBAR" toggle button right beside "[X] HIDE NODES"
	_sidebar_btn_area = Area3D.new()
	_sidebar_btn_area.name = "ToggleNodeSidebarButton"
	_sidebar_btn_area.collision_layer = NODE_COLLISION_LAYER
	_sidebar_btn_area.collision_mask = 0
	_sidebar_btn_area.position = Vector3(0.14, 0.34, 0.04)
	_sidebar_btn_area.set_meta(&"sb_node_sidebar_btn", true)
	var sbmesh := MeshInstance3D.new()
	var sbbm := BoxMesh.new()
	sbbm.size = Vector3(0.24, 0.056, 0.016)
	sbmesh.mesh = sbbm
	var sbmat := StandardMaterial3D.new()
	sbmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	sbmat.albedo_color = Color(0.16, 0.42, 0.72, 0.94)
	sbmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	sbmat.no_depth_test = true
	sbmat.render_priority = 90
	sbmesh.material_override = sbmat
	_sidebar_btn_area.add_child(sbmesh)
	var sbcs := CollisionShape3D.new()
	var sbbox := BoxShape3D.new()
	sbbox.size = Vector3(0.26, 0.072, 0.034)
	sbcs.shape = sbbox
	_sidebar_btn_area.add_child(sbcs)
	var sblbl := Label3D.new()
	sblbl.text = "[N] SIDEBAR"
	sblbl.pixel_size = 0.00095
	sblbl.font_size = 22
	sblbl.outline_size = 4
	sblbl.position = Vector3(0.0, 0.0, 0.012)
	sblbl.modulate = Color(0.92, 0.98, 1.0)
	sblbl.no_depth_test = true
	sblbl.render_priority = 95
	_sidebar_btn_area.add_child(sblbl)
	add_child(_sidebar_btn_area)


func _rebuild_node_cards(nodes_arr: Array) -> void:
	for ch in _graph_root.get_children():
		ch.queue_free()
	_node_cards.clear()
	_card_bg_mats.clear()
	_card_base_colors.clear()
	_card_rims.clear()
	_socket_positions.clear()
	_max_card_top_y = 0.24

	for n_item in nodes_arr:
		if not (n_item is Dictionary):
			continue
		var nname: String = str(n_item.get("name", "Node"))
		var nlabel: String = str(n_item.get("label", nname))
		var p3: Array = n_item.get("pos3d", [0.0, 0.0, 0.0]) if n_item.get("pos3d") is Array else [0.0, 0.0, 0.0]
		var inputs: Array = n_item.get("inputs", []) if n_item.get("inputs") is Array else []
		var outputs: Array = n_item.get("outputs", []) if n_item.get("outputs") is Array else []
		var enum_props: Array = n_item.get("enum_props", []) if n_item.get("enum_props") is Array else []

		var total_rows: int = maxi(1, outputs.size() + enum_props.size() + inputs.size())
		var compact: bool = (total_rows >= 10)
		var row_h: float = 0.022 if compact else 0.032
		var card_w: float = 0.31 if compact else 0.28
		var hdr_h: float = 0.034
		var card_h: float = hdr_h + 0.022 + float(total_rows) * row_h

		var card := Area3D.new()
		card.name = "NodeCard_" + nname
		card.collision_layer = NODE_COLLISION_LAYER
		card.collision_mask = 0
		card.position = Vector3(float(p3[0]), float(p3[1]), float(p3[2])) if p3.size() == 3 else Vector3.ZERO
		card.set_meta(&"sb_node_card", true)
		card.set_meta(&"sb_node_name", nname)
		_graph_root.add_child(card)
		_node_cards[nname] = card
		_max_card_top_y = maxf(_max_card_top_y, card.position.y + card_h * 0.5)

		var bg := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(card_w, card_h, 0.016)
		bg.mesh = bm
		var bg_mat := StandardMaterial3D.new()
		var is_muted: bool = bool(n_item.get("mute", false))
		var base_col: Color = Color(0.08, 0.11, 0.17, 0.56 if is_muted else 0.96)
		if bool(n_item.get("use_custom_color", false)):
			var cc_v: Variant = n_item.get("color", null)
			if cc_v is Array and (cc_v as Array).size() >= 3:
				base_col = Color(float(cc_v[0]), float(cc_v[1]), float(cc_v[2]), 0.56 if is_muted else 0.96)
		bg_mat.albedo_color = base_col
		bg_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		bg_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		bg.material_override = bg_mat
		card.add_child(bg)
		_card_bg_mats[nname] = bg_mat
		_card_base_colors[nname] = base_col

		# Crisp Blender-style active-node outline rim (sits cleanly behind card without washing out labels!)
		var rim := MeshInstance3D.new()
		var rbm := BoxMesh.new()
		rbm.size = Vector3(card_w + 0.012, card_h + 0.012, 0.010)
		rim.mesh = rbm
		rim.position = Vector3(0.0, 0.0, -0.005)
		var rmat := StandardMaterial3D.new()
		rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		rmat.albedo_color = Color(0.32, 0.86, 1.0, 0.95)
		rim.material_override = rmat
		rim.visible = false
		card.add_child(rim)
		_card_rims[nname] = rim

		# Blender-style colored node header strip
		var ntype_s: String = str(n_item.get("type", n_item.get("idname", n_item.get("bl_idname", "")))).to_upper()
		var strip_col: Color = Color(0.14, 0.44, 0.58, 0.96)
		if ntype_s.contains("OUTPUT"):
			strip_col = Color(0.56, 0.20, 0.22, 0.96)
		elif ntype_s.contains("BSDF") or ntype_s.contains("SHADER"):
			strip_col = Color(0.18, 0.50, 0.30, 0.96)
		elif ntype_s.contains("INPUT"):
			strip_col = Color(0.42, 0.26, 0.42, 0.96)
		var hstrip := MeshInstance3D.new()
		var hsm := BoxMesh.new()
		hsm.size = Vector3(card_w - 0.004, hdr_h, 0.004)
		hstrip.mesh = hsm
		hstrip.position = Vector3(0.0, card_h * 0.5 - hdr_h * 0.5 - 0.002, 0.009)
		var hsmat := StandardMaterial3D.new()
		hsmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		hsmat.albedo_color = strip_col
		hstrip.material_override = hsmat
		card.add_child(hstrip)

		var ccs := CollisionShape3D.new()
		var cbox := BoxShape3D.new()
		cbox.size = Vector3(card_w, card_h, 0.022)
		ccs.shape = cbox
		card.add_child(ccs)

		var hdr := Label3D.new()
		hdr.text = nlabel
		hdr.pixel_size = 0.00090
		hdr.font_size = 20
		hdr.position = Vector3(0.012, card_h * 0.5 - hdr_h * 0.5 - 0.002, 0.013)
		hdr.modulate = Color(0.94, 0.98, 1.0)
		card.add_child(hdr)

		var n_ico_name: String = "node_material" if (tree_kind.to_upper() == "SHADER" or ntype_s.contains("BSDF") or ntype_s.contains("SHADER")) else ("geometry_nodes" if tree_kind.to_upper() == "GEOMETRY" else ("shading_texture" if tree_kind.to_upper() == "TEXTURE" else ("nodetree" if tree_kind.to_upper() == "COMPOSITOR" else "node")))
		var n_ico := Sprite3D.new()
		n_ico.name = "NodeCardIcon"
		n_ico.texture = BlenderIcons.get_icon(n_ico_name, 28)
		n_ico.pixel_size = 0.00085
		n_ico.no_depth_test = true
		n_ico.render_priority = 92
		n_ico.position = Vector3(-card_w * 0.5 + 0.020, card_h * 0.5 - hdr_h * 0.5 - 0.002, 0.014)
		card.add_child(n_ico)

		# Blender top-to-bottom layout: (1) Output sockets -> (2) Enum dropdown pills -> (3) Input sockets
		var cur_y: float = card_h * 0.5 - hdr_h - 0.014

		for o_v in outputs:
			if o_v is Dictionary:
				_add_socket_sphere(card, nname, "out", o_v as Dictionary, Vector3(card_w * 0.5, cur_y, 0.008), card_w, compact)
				cur_y -= row_h

		for ep_v in enum_props:
			if ep_v is Dictionary:
				_add_enum_pill(card, ep_v as Dictionary, cur_y, card_w, row_h)
				cur_y -= row_h

		for in_v in inputs:
			if in_v is Dictionary:
				_add_socket_sphere(card, nname, "in", in_v as Dictionary, Vector3(-card_w * 0.5, cur_y, 0.008), card_w, compact)
				cur_y -= row_h


func _add_enum_pill(card: Node3D, ep: Dictionary, local_y: float, card_w: float, row_h: float) -> void:
	var pill_w: float = card_w - 0.028
	var pill_h: float = maxf(0.015, row_h - 0.004)
	var pmesh := MeshInstance3D.new()
	var pbm := BoxMesh.new()
	pbm.size = Vector3(pill_w, pill_h, 0.003)
	pmesh.mesh = pbm
	pmesh.position = Vector3(0.0, local_y, 0.010)
	var pmat := StandardMaterial3D.new()
	pmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	pmat.albedo_color = Color(0.13, 0.17, 0.25, 0.98)
	pmesh.material_override = pmat
	card.add_child(pmesh)

	var lbl := Label3D.new()
	lbl.text = str(ep.get("value_label", ep.get("value", "")))
	lbl.pixel_size = 0.00056
	lbl.font_size = 18
	lbl.position = Vector3(-pill_w * 0.5 + 0.008, local_y, 0.013)
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	lbl.modulate = Color(0.86, 0.93, 1.0)
	lbl.render_priority = 94
	card.add_child(lbl)

	var chev := Label3D.new()
	chev.text = "v"
	chev.pixel_size = 0.00050
	chev.font_size = 16
	chev.position = Vector3(pill_w * 0.5 - 0.010, local_y, 0.013)
	chev.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	chev.modulate = Color(0.55, 0.78, 0.96)
	chev.render_priority = 94
	card.add_child(chev)


func _add_socket_sphere(card: Node3D, node_name: String, dir_tag: String, sdict: Dictionary, local_pos: Vector3, card_w: float = 0.28, compact: bool = false) -> void:
	var sid: String = str(sdict.get("identifier", sdict.get("name", "")))
	var sname: String = str(sdict.get("name", sid))
	var stype: String = str(sdict.get("type", "VALUE")).to_upper()
	var is_linked: bool = bool(sdict.get("is_linked", false))
	var sval: Variant = sdict.get("value", null)
	var col_arr: Array = sdict.get("color", [0.65, 0.65, 0.65, 1.0]) if sdict.get("color") is Array else [0.65, 0.65, 0.65, 1.0]
	var scol := Color(float(col_arr[0]), float(col_arr[1]), float(col_arr[2]), 1.0) if col_arr.size() >= 3 else Color.WHITE

	var area := Area3D.new()
	area.collision_layer = NODE_COLLISION_LAYER
	area.collision_mask = 0
	area.position = local_pos
	area.set_meta(&"sb_node_socket", true)
	area.set_meta(&"sb_node_name", node_name)
	area.set_meta(&"sb_socket_dir", dir_tag)
	area.set_meta(&"sb_socket_id", sid)
	area.set_meta(&"sb_socket_type", stype)
	area.set_meta(&"sb_socket_value", sval)
	card.add_child(area)

	var sm := MeshInstance3D.new()
	var sph := SphereMesh.new()
	var srad: float = 0.0085 if compact else 0.012
	sph.radius = srad
	sph.height = srad * 2.0
	sm.mesh = sph
	var smat := StandardMaterial3D.new()
	smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	smat.albedo_color = scol
	sm.material_override = smat
	area.add_child(sm)

	var scs := CollisionShape3D.new()
	var ssph := SphereShape3D.new()
	ssph.radius = 0.016 if compact else 0.022
	scs.shape = ssph
	area.add_child(scs)

	var inner_w: float = card_w - 0.028
	var bar_h: float = 0.016 if compact else 0.020
	var font_px: float = 0.00056 if compact else 0.00070

	# Blender-style visual widgets inside unlinked input rows (Factor blue bar, Color swatch bar, Bool pill)
	if dir_tag == "in" and (not is_linked) and sval != null:
		if stype == "VALUE" or stype == "INT":
			var fval: float = float(sval) if (sval is float or sval is int) else 0.0
			var smin: float = float(sdict.get("min", 0.0))
			var smax: float = float(sdict.get("max", 1.0))
			var frac: float = clampf((fval - smin) / maxf(0.0001, smax - smin), 0.0, 1.0) if (smax > smin and smax <= 2.0 and smin >= 0.0) else 0.0

			var track := MeshInstance3D.new()
			var tbm := BoxMesh.new()
			tbm.size = Vector3(inner_w, bar_h, 0.002)
			track.mesh = tbm
			track.position = Vector3(card_w * 0.5, 0.0, 0.002)
			var tmat := StandardMaterial3D.new()
			tmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			tmat.albedo_color = Color(0.14, 0.18, 0.26, 0.96)
			track.material_override = tmat
			area.add_child(track)

			if frac > 0.01:
				var fill_w: float = inner_w * frac
				var fill := MeshInstance3D.new()
				var fbm := BoxMesh.new()
				fbm.size = Vector3(fill_w, bar_h, 0.0025)
				fill.mesh = fbm
				fill.position = Vector3(0.014 + fill_w * 0.5, 0.0, 0.003)
				var fmat := StandardMaterial3D.new()
				fmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
				fmat.albedo_color = Color(0.24, 0.50, 0.84, 0.95)
				fill.material_override = fmat
				area.add_child(fill)

			var v_lbl := Label3D.new()
			v_lbl.text = ("%d" % int(roundf(fval))) if stype == "INT" else ("%.3f" % fval)
			v_lbl.pixel_size = font_px
			v_lbl.font_size = 18
			v_lbl.outline_size = 3
			v_lbl.outline_modulate = Color(0.04, 0.06, 0.10, 0.95)
			v_lbl.position = Vector3(card_w - 0.018, 0.0, 0.008)
			v_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
			v_lbl.modulate = Color(0.92, 0.97, 1.0)
			v_lbl.render_priority = 94
			area.add_child(v_lbl)
		elif stype == "RGBA" and sval is Array and (sval as Array).size() >= 3:
			var sw_w: float = inner_w * 0.44
			var sw := MeshInstance3D.new()
			var sbm := BoxMesh.new()
			sbm.size = Vector3(sw_w, bar_h * 0.86, 0.003)
			sw.mesh = sbm
			sw.position = Vector3(card_w - 0.016 - sw_w * 0.5, 0.0, 0.003)
			var swmat := StandardMaterial3D.new()
			swmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			swmat.albedo_color = Color(float(sval[0]), float(sval[1]), float(sval[2]), 1.0)
			sw.material_override = swmat
			area.add_child(sw)
		elif stype == "BOOLEAN":
			var b_on: bool = bool(sval)
			var b_lbl := Label3D.new()
			b_lbl.text = "[x]" if b_on else "[ ]"
			b_lbl.pixel_size = font_px
			b_lbl.font_size = 18
			b_lbl.position = Vector3(card_w - 0.018, 0.0, 0.008)
			b_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
			b_lbl.modulate = Color(0.40, 0.90, 1.0) if b_on else Color(0.60, 0.68, 0.78)
			b_lbl.render_priority = 94
			area.add_child(b_lbl)

	var lbl := Label3D.new()
	lbl.text = sname
	lbl.pixel_size = font_px
	lbl.font_size = 18
	lbl.outline_size = 3
	lbl.outline_modulate = Color(0.04, 0.06, 0.10, 0.96)
	lbl.position = Vector3(0.018 if dir_tag == "in" else -0.018, 0.0, 0.008)
	lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT if dir_tag == "in" else HORIZONTAL_ALIGNMENT_RIGHT
	lbl.modulate = Color(0.94, 0.98, 1.0)
	lbl.render_priority = 94
	area.add_child(lbl)

	_socket_positions["%s::%s::%s" % [node_name, dir_tag, sid]] = area


func _get_socket_world_pos(node_name: String, dir_tag: String, socket_id: String) -> Vector3:
	var key: String = "%s::%s::%s" % [node_name, dir_tag, socket_id]
	if _socket_positions.has(key):
		var m: Node3D = _socket_positions[key]
		if is_instance_valid(m):
			return m.global_position
	return Vector3.ZERO


func _rebuild_bezier_wires() -> void:
	var verts := PackedVector3Array()
	var colors := PackedColorArray()
	var segs: int = 14

	for link in _links_data:
		if not (link is Dictionary):
			continue
		var p0: Vector3 = _get_socket_world_pos(str(link.get("from_node", "")), "out", str(link.get("from_socket", "")))
		var p3: Vector3 = _get_socket_world_pos(str(link.get("to_node", "")), "in", str(link.get("to_socket", "")))
		if p0 == Vector3.ZERO or p3 == Vector3.ZERO:
			continue
		var l0: Vector3 = to_local(p0)
		var l3: Vector3 = to_local(p3)
		var span: float = maxf(0.10, l0.distance_to(l3) * 0.42)
		var l1: Vector3 = l0 + Vector3(span, 0.0, 0.0)
		var l2: Vector3 = l3 - Vector3(span, 0.0, 0.0)
		var c_arr: Array = link.get("color", [0.3, 0.9, 0.8, 1.0]) if link.get("color") is Array else [0.3, 0.9, 0.8, 1.0]
		var col := (Color(float(c_arr[0]), float(c_arr[1]), float(c_arr[2]), 1.0) if c_arr.size() >= 3 else Color.CYAN) if show_wire_colors else Color(0.75, 0.82, 0.90, 1.0)

		var prev: Vector3 = l0
		for i in range(1, segs + 1):
			var cur: Vector3 = _sample_cubic(l0, l1, l2, l3, float(i) / float(segs))
			verts.append(prev)
			verts.append(cur)
			colors.append(col)
			colors.append(col)
			prev = cur

	var am := ArrayMesh.new()
	if verts.size() >= 2:
		var arr: Array = []
		arr.resize(Mesh.ARRAY_MAX)
		arr[Mesh.ARRAY_VERTEX] = verts
		arr[Mesh.ARRAY_COLOR] = colors
		am.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arr)
	_wires_mesh.mesh = am


func _rebuild_live_drag_wire() -> void:
	var im := ImmediateMesh.new()
	im.surface_begin(Mesh.PRIMITIVE_LINES)
	var span: float = maxf(0.08, _drag_start_world.distance_to(_drag_end_world) * 0.4)
	var p1: Vector3 = _drag_start_world + Vector3(span, 0.0, 0.0)
	var p2: Vector3 = _drag_end_world - Vector3(span, 0.0, 0.0)
	var prev: Vector3 = _drag_start_world
	for i in range(1, 13):
		var cur: Vector3 = _sample_cubic(_drag_start_world, p1, p2, _drag_end_world, float(i) / 12.0)
		im.surface_add_vertex(prev)
		im.surface_add_vertex(cur)
		prev = cur
	im.surface_end()
	_live_wire_mesh.mesh = im


func open_add_node_browser(world_pos: Vector3) -> void:
	set_graph_visible(true)
	is_packed = false
	if _graph_root != null:
		_graph_root.visible = true
	if _orb_node != null:
		_orb_node.visible = false
	_drag_from_node = ""
	_drag_from_socket = ""
	_drag_from_type = ""
	_show_drop_add_browser(world_pos)
	_sync_colliders()


func get_last_removable_node_name() -> String:
	var keys: Array = _node_cards.keys()
	for i in range(keys.size() - 1, -1, -1):
		var nm: String = str(keys[i])
		if nm not in ["Group Input", "Group Output", "Material Output", "Principled BSDF"]:
			return nm
	return ""


func _show_drop_add_browser(drop_world: Vector3) -> void:
	for ch in _browser_root.get_children():
		ch.queue_free()
	_browser_root.global_position = drop_world
	_browser_root.visible = true

	var matching: Array = []
	for item in _catalog_data:
		if not (item is Dictionary):
			continue
		var acc: Array = item.get("accepts", []) if item.get("accepts") is Array else []
		if _drag_from_type.is_empty() or acc.is_empty() or (_drag_from_type in acc):
			matching.append(item)
	if matching.is_empty():
		matching = _catalog_data.slice(0, 6)

	var shown: int = mini(12, matching.size())
	var local_drop: Vector3 = _graph_root.to_local(drop_world)
	var rows_per_col: int = 6
	for i in range(shown):
		var entry: Dictionary = matching[i]
		var idn: String = str(entry.get("idname", ""))
		var lbl_txt: String = str(entry.get("label", idn))
		var col_i: int = i / rows_per_col
		var row_i: int = i % rows_per_col
		var row_area := Area3D.new()
		row_area.collision_layer = NODE_COLLISION_LAYER
		row_area.collision_mask = 0
		row_area.position = Vector3(float(col_i) * 0.255, float(rows_per_col - 1 - row_i) * 0.042, 0.0)
		row_area.set_meta(&"sb_node_browser_idname", idn)
		row_area.set_meta(&"sb_node_browser_pos3d", [local_drop.x, local_drop.y, local_drop.z])
		row_area.set_meta(&"sb_node_browser_from_node", _drag_from_node)
		row_area.set_meta(&"sb_node_browser_from_socket", _drag_from_socket)

		var pill := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(0.24, 0.034, 0.012)
		pill.mesh = bm
		var pm := StandardMaterial3D.new()
		pm.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		pm.albedo_color = Color(0.10, 0.18, 0.28, 0.94)
		pill.material_override = pm
		row_area.add_child(pill)

		var cs := CollisionShape3D.new()
		var bsh := BoxShape3D.new()
		bsh.size = Vector3(0.24, 0.036, 0.02)
		cs.shape = bsh
		row_area.add_child(cs)

		var lbl := Label3D.new()
		lbl.text = "+ " + lbl_txt
		lbl.pixel_size = 0.00085
		lbl.font_size = 18
		lbl.position = Vector3(0.0, 0.0, 0.009)
		lbl.modulate = Color(0.75, 0.96, 1.0)
		row_area.add_child(lbl)
		_browser_root.add_child(row_area)
	_sync_colliders()


func pick_browser_item(area: Area3D) -> void:
	if area == null or not area.has_meta(&"sb_node_browser_idname"):
		return
	command_requested.emit("add_node", owner_object_id, {
		"tree_kind": tree_kind,
		"idname": str(area.get_meta(&"sb_node_browser_idname")),
		"pos3d": area.get_meta(&"sb_node_browser_pos3d"),
		"auto_from_node": str(area.get_meta(&"sb_node_browser_from_node", "")),
		"auto_from_socket": str(area.get_meta(&"sb_node_browser_from_socket", "")),
	})
	_browser_root.visible = false
	_sync_colliders()


static func _sample_cubic(p0: Vector3, p1: Vector3, p2: Vector3, p3: Vector3, t: float) -> Vector3:
	var u: float = 1.0 - t
	return (u * u * u) * p0 + 3.0 * (u * u) * t * p1 + 3.0 * u * (t * t) * p2 + (t * t * t) * p3
