class_name SpatialTimeline
extends Node3D

## SpatialBlend v2 — Phase 4 Collapsible Horizontal Spatial Timeline.
##
## Backed by Blender 5.3 Slotted Actions (`blender_host/anim_ops.py`):
##   - Pinnable, two-hand scalable horizontal 3D board
##   - Clip Bars (trim / slide track)
##   - Diamond Keyframes (drag to retime, X/Alt+drag to duplicate, tap to cycle Stepped/Linear/Bezier)
##   - Draggable 3D Playhead Needle + In/Out Loop Brackets
##   - Live VR Puppeteer Auto-Key + Translucent Onion Skinning (`frame-1` cyan / `frame+1` magenta)

signal command_requested(op: String, object_id: String, params: Dictionary)

const TIMELINE_LAYER: int = 256
const BOARD_WIDTH: float = 0.96
const BOARD_HEIGHT: float = 0.28

var frame_current: int = 1
var frame_start: int = 1
var frame_end: int = 120
var fps: int = 24
var is_playing: bool = false
var auto_key: bool = false
var onion_skin_enabled: bool = false

var _play_accum: float = 0.0
var _tracks_root: Node3D = null
var _playhead: Area3D = null
var _header_label: Label3D = null
var _onion_root: Node3D = null
var _motion_path_root: Node3D = null
var _tracks_data: Array = []


func _ready() -> void:
	_build_board()
	set_board_visible(false)


func set_board_visible(vis: bool) -> void:
	visible = vis
	_set_colliders_active(self, vis)


func _set_colliders_active(node: Node, active: bool) -> void:
	if node == null:
		return
	if node is Area3D:
		(node as Area3D).collision_layer = TIMELINE_LAYER if active else 0
	elif node is CollisionShape3D:
		(node as CollisionShape3D).disabled = not active
	for ch in node.get_children():
		_set_colliders_active(ch, active)


func _process(delta: float) -> void:
	if is_playing and fps > 0:
		_play_accum += delta
		var frame_dt: float = 1.0 / float(fps)
		if _play_accum >= frame_dt:
			_play_accum -= frame_dt
			frame_current += 1
			if frame_current > frame_end:
				frame_current = frame_start
			_update_playhead_x()
			command_requested.emit("set_frame", "", {"frame": frame_current})


func toggle_board(anchor_xform: Transform3D) -> void:
	var show_now: bool = not visible
	set_board_visible(show_now)
	if show_now:
		var fwd: Vector3 = -anchor_xform.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		global_position = anchor_xform.origin + fwd * 0.62 + Vector3(0.0, -0.22, 0.0)
		look_at(Vector3(anchor_xform.origin.x, global_position.y, anchor_xform.origin.z), Vector3.UP)
		rotate_object_local(Vector3.UP, PI)
		command_requested.emit("get_timeline", "", {})


func toggle_play_pause() -> void:
	is_playing = not is_playing
	command_requested.emit("set_frame_range", "", {"is_playing": is_playing})
	_refresh_header()


func toggle_auto_key() -> void:
	auto_key = not auto_key
	command_requested.emit("set_frame_range", "", {"auto_key": auto_key})
	_refresh_header()


func toggle_onion_skin(active_obj_id: String) -> void:
	onion_skin_enabled = not onion_skin_enabled
	if onion_skin_enabled:
		command_requested.emit("get_onion_skin", active_obj_id, {"offsets": [-1, 1]})
	else:
		_clear_onion_ghosts()
	_refresh_header()


func apply_timeline_state(state: Dictionary) -> void:
	frame_current = int(state.get("frame_current", frame_current))
	frame_start = int(state.get("frame_start", frame_start))
	frame_end = maxi(frame_start + 1, int(state.get("frame_end", frame_end)))
	fps = maxi(1, int(state.get("fps", fps)))
	is_playing = bool(state.get("is_playing", is_playing))
	auto_key = bool(state.get("auto_key", auto_key))
	_tracks_data = state.get("tracks", []) if state.get("tracks") is Array else []
	_refresh_header()
	_rebuild_tracks()
	_update_playhead_x()


func apply_onion_skin_state(state: Dictionary, mesh_builder: SpatialMeshBuilder) -> void:
	_clear_onion_ghosts()
	if not onion_skin_enabled or mesh_builder == null:
		return
	var ghosts: Array = state.get("ghosts", []) if state.get("ghosts") is Array else []
	for g in ghosts:
		if not (g is Dictionary):
			continue
		var oid: String = str(g.get("object_id", ""))
		var off: int = int(g.get("offset", -1))
		var src: Node3D = mesh_builder.get_object_node(oid)
		if src == null:
			continue
		var src_mi: MeshInstance3D = src.get_node_or_null("SolidMesh") as MeshInstance3D
		if src_mi == null or src_mi.mesh == null:
			continue
		var ghost_mi := MeshInstance3D.new()
		ghost_mi.mesh = src_mi.mesh
		var pos_a: Array = g.get("pos", [0.0, 0.0, 0.0])
		var rot_a: Array = g.get("rot", [0.0, 0.0, 0.0, 1.0])
		var scl_a: Array = g.get("scale", [1.0, 1.0, 1.0])
		ghost_mi.position = Vector3(float(pos_a[0]), float(pos_a[1]), float(pos_a[2]))
		ghost_mi.quaternion = Quaternion(float(rot_a[0]), float(rot_a[1]), float(rot_a[2]), float(rot_a[3])).normalized()
		ghost_mi.scale = Vector3(float(scl_a[0]), float(scl_a[1]), float(scl_a[2]))
		var gmat := StandardMaterial3D.new()
		gmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		gmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		gmat.albedo_color = Color(0.18, 0.88, 1.0, 0.24) if off < 0 else Color(1.0, 0.32, 0.78, 0.24)
		ghost_mi.material_override = gmat
		_onion_root.add_child(ghost_mi)


## Convert a world hit along the horizontal board into a frame index and scrub playhead.
func scrub_playhead_to_world(world_pos: Vector3) -> int:
	var lp: Vector3 = to_local(world_pos)
	var t: float = clampf((lp.x + BOARD_WIDTH * 0.44) / (BOARD_WIDTH * 0.88), 0.0, 1.0)
	frame_current = int(round(lerpf(float(frame_start), float(frame_end), t)))
	_update_playhead_x()
	command_requested.emit("set_frame", "", {"frame": frame_current})
	return frame_current


## Handle tapping a Diamond Keyframe (cycle Stepped/Linear/Bezier) or dragging to retime/duplicate!
func handle_keyframe_interaction(area: Area3D, drop_world: Vector3, is_drag: bool, duplicate_mod: bool) -> void:
	if area == null or not area.has_meta(&"sb_kf_obj"):
		return
	var oid: String = str(area.get_meta(&"sb_kf_obj"))
	var from_fr: int = int(area.get_meta(&"sb_kf_frame"))
	if not is_drag:
		command_requested.emit("set_keyframe_interpolation", oid, {"frame": from_fr})
		return
	var lp: Vector3 = to_local(drop_world)
	var t: float = clampf((lp.x + BOARD_WIDTH * 0.44) / (BOARD_WIDTH * 0.88), 0.0, 1.0)
	var to_fr: int = int(round(lerpf(float(frame_start), float(frame_end), t)))
	if to_fr == from_fr:
		return
	if duplicate_mod:
		command_requested.emit("duplicate_keyframe", oid, {"from_frame": from_fr, "to_frame": to_fr})
	else:
		command_requested.emit("move_keyframe", oid, {"from_frame": from_fr, "to_frame": to_fr})


# ---------------------------------------------------------------------------
# Internal 3D Board Construction
# ---------------------------------------------------------------------------

func _build_board() -> void:
	var bg := MeshInstance3D.new()
	var bm := BoxMesh.new()
	bm.size = Vector3(BOARD_WIDTH, BOARD_HEIGHT, 0.016)
	bg.mesh = bm
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.06, 0.08, 0.13, 0.94)
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.no_depth_test = true
	mat.render_priority = 60
	bg.material_override = mat
	add_child(bg)

	# Grabbable Top Handle Bar (Grip to move/reposition Timeline anywhere in 3D space!)
	var handle := Area3D.new()
	handle.name = "TimelineDragHandle"
	handle.collision_layer = TIMELINE_LAYER
	handle.collision_mask = 0
	handle.position = Vector3(-0.08, BOARD_HEIGHT * 0.5 + 0.028, 0.016)
	handle.set_meta(&"sb_timeline_handle", true)
	var hmi := MeshInstance3D.new()
	var hbm := BoxMesh.new()
	hbm.size = Vector3(0.56, 0.028, 0.014)
	hmi.mesh = hbm
	var hmat := StandardMaterial3D.new()
	hmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	hmat.albedo_color = Color(0.26, 0.78, 0.98, 0.92)
	hmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	hmat.no_depth_test = true
	hmat.render_priority = 70
	hmi.material_override = hmat
	handle.add_child(hmi)
	var hcs := CollisionShape3D.new()
	var hbox := BoxShape3D.new()
	hbox.size = Vector3(0.60, 0.048, 0.030)
	hcs.shape = hbox
	handle.add_child(hcs)
	add_child(handle)

	# Playhead rail collider
	var rail := Area3D.new()
	rail.collision_layer = TIMELINE_LAYER
	rail.collision_mask = 0
	rail.set_meta(&"sb_timeline_rail", true)
	var rcs := CollisionShape3D.new()
	var rbox := BoxShape3D.new()
	rbox.size = Vector3(BOARD_WIDTH * 0.90, BOARD_HEIGHT * 0.85, 0.025)
	rcs.shape = rbox
	rail.add_child(rcs)
	add_child(rail)

	_header_label = Label3D.new()
	_header_label.pixel_size = 0.0010
	_header_label.font_size = 20
	_header_label.position = Vector3(-0.06, BOARD_HEIGHT * 0.5 - 0.022, 0.012)
	_header_label.modulate = Color(0.45, 0.90, 1.0)
	_header_label.no_depth_test = true
	_header_label.render_priority = 72
	add_child(_header_label)

	# Clickable 3D "[X] HIDE" button on top-right of Timeline board
	var close_area := Area3D.new()
	close_area.name = "TimelineHideButton"
	close_area.collision_layer = TIMELINE_LAYER
	close_area.collision_mask = 0
	close_area.position = Vector3(BOARD_WIDTH * 0.5 - 0.075, BOARD_HEIGHT * 0.5 + 0.028, 0.016)
	close_area.set_meta(&"sb_timeline_hide_btn", true)
	var cmi := MeshInstance3D.new()
	var cbm := BoxMesh.new()
	cbm.size = Vector3(0.14, 0.042, 0.014)
	cmi.mesh = cbm
	var cmat := StandardMaterial3D.new()
	cmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	cmat.albedo_color = Color(0.68, 0.16, 0.20, 0.96)
	cmat.no_depth_test = true
	cmat.render_priority = 70
	cmi.material_override = cmat
	close_area.add_child(cmi)
	var ccs := CollisionShape3D.new()
	var cbox := BoxShape3D.new()
	cbox.size = Vector3(0.15, 0.052, 0.026)
	ccs.shape = cbox
	close_area.add_child(ccs)
	var clbl := Label3D.new()
	clbl.text = "[X] HIDE"
	clbl.pixel_size = 0.0009
	clbl.font_size = 20
	clbl.position = Vector3(0.0, 0.0, 0.010)
	clbl.modulate = Color.WHITE
	clbl.no_depth_test = true
	clbl.render_priority = 74
	close_area.add_child(clbl)
	add_child(close_area)

	_tracks_root = Node3D.new()
	_tracks_root.name = "TracksRoot"
	add_child(_tracks_root)

	# Draggable 3D Playhead Needle
	_playhead = Area3D.new()
	_playhead.name = "PlayheadNeedle"
	_playhead.collision_layer = TIMELINE_LAYER
	_playhead.collision_mask = 0
	_playhead.set_meta(&"sb_timeline_playhead", true)
	var pmi := MeshInstance3D.new()
	var pbm := BoxMesh.new()
	pbm.size = Vector3(0.008, BOARD_HEIGHT * 0.88, 0.022)
	pmi.mesh = pbm
	var pmat := StandardMaterial3D.new()
	pmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	pmat.albedo_color = Color(1.0, 0.34, 0.24)
	pmat.no_depth_test = true
	pmat.render_priority = 70
	pmi.material_override = pmat
	_playhead.add_child(pmi)
	var pcs := CollisionShape3D.new()
	var pbox := BoxShape3D.new()
	pbox.size = Vector3(0.035, BOARD_HEIGHT * 0.90, 0.032)
	pcs.shape = pbox
	_playhead.add_child(pcs)
	add_child(_playhead)

	# In / Out Loop Brackets
	for brk_x in [-BOARD_WIDTH * 0.28, BOARD_WIDTH * 0.44]:
		var brk := MeshInstance3D.new()
		var brk_m := BoxMesh.new()
		brk_m.size = Vector3(0.010, BOARD_HEIGHT * 0.82, 0.020)
		brk.mesh = brk_m
		brk.position = Vector3(brk_x, -0.01, 0.010)
		var bmat := StandardMaterial3D.new()
		bmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		bmat.albedo_color = Color(0.24, 0.92, 0.62)
		bmat.no_depth_test = true
		bmat.render_priority = 65
		brk.material_override = bmat
		add_child(brk)

	_onion_root = Node3D.new()
	_onion_root.name = "OnionSkinGhosts"
	_onion_root.top_level = true
	add_child(_onion_root)

	_refresh_header()
	_update_playhead_x()


func _refresh_header() -> void:
	if _header_label == null:
		return
	var st: String = "PLAY" if is_playing else "PAUSE"
	var ak: String = "AUTO-KEY ON" if auto_key else "AUTO-KEY OFF"
	var on_s: String = "ONION ON" if onion_skin_enabled else "ONION OFF"
	_header_label.text = "SPATIAL TIMELINE | Frame %d [%d..%d] @ %dfps | %s | %s | %s" % [frame_current, frame_start, frame_end, fps, st, ak, on_s]


func _frame_to_x(fr: int) -> float:
	var t: float = clampf(float(fr - frame_start) / float(maxi(1, frame_end - frame_start)), 0.0, 1.0)
	return lerpf(-BOARD_WIDTH * 0.28, BOARD_WIDTH * 0.44, t)


func _update_playhead_x() -> void:
	if _playhead != null:
		_playhead.position = Vector3(_frame_to_x(frame_current), -0.012, 0.014)


func _rebuild_tracks() -> void:
	for ch in _tracks_root.get_children():
		ch.queue_free()

	var max_tracks: int = mini(5, _tracks_data.size())
	for ti in range(max_tracks):
		var tr: Dictionary = _tracks_data[ti]
		var oid: String = str(tr.get("object_id", ""))
		var c_start: int = int(tr.get("clip_start", frame_start))
		var c_end: int = int(tr.get("clip_end", frame_end))
		var kfs: Array = tr.get("keyframes", []) if tr.get("keyframes") is Array else []
		var row_y: float = (BOARD_HEIGHT * 0.5 - 0.068) - float(ti) * 0.042

		# Track name label
		var lbl := Label3D.new()
		lbl.text = oid.left(12)
		lbl.pixel_size = 0.00075
		lbl.font_size = 18
		lbl.position = Vector3(-BOARD_WIDTH * 0.47, row_y, 0.012)
		lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
		lbl.modulate = Color(0.78, 0.88, 0.96)
		lbl.no_depth_test = true
		lbl.render_priority = 72
		_tracks_root.add_child(lbl)

		# Clip Bar
		var x0: float = _frame_to_x(c_start)
		var x1: float = _frame_to_x(c_end)
		var bar_w: float = maxf(0.03, absf(x1 - x0))
		var bar := MeshInstance3D.new()
		var bbm := BoxMesh.new()
		bbm.size = Vector3(bar_w, 0.022, 0.008)
		bar.mesh = bbm
		bar.position = Vector3((x0 + x1) * 0.5, row_y, 0.010)
		var bmat := StandardMaterial3D.new()
		bmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		bmat.albedo_color = Color(0.18, 0.46, 0.72, 0.75)
		bmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		bmat.no_depth_test = true
		bmat.render_priority = 64
		bar.material_override = bmat
		_tracks_root.add_child(bar)

		# Diamond Keyframes (color coded: Red=Stepped, Blue=Linear, Amber=Bezier)
		for kf in kfs:
			if not (kf is Dictionary):
				continue
			var fr: int = int(kf.get("frame", 1))
			var interp: String = str(kf.get("interpolation", "BEZIER")).to_upper()
			var kcol: Color = Color(1.0, 0.34, 0.34) if interp == "CONSTANT" else (Color(0.28, 0.74, 1.0) if interp == "LINEAR" else Color(1.0, 0.82, 0.22))

			var karea := Area3D.new()
			karea.collision_layer = TIMELINE_LAYER
			karea.collision_mask = 0
			karea.position = Vector3(_frame_to_x(fr), row_y, 0.016)
			karea.rotation_degrees = Vector3(0.0, 0.0, 45.0)
			karea.set_meta(&"sb_kf_obj", oid)
			karea.set_meta(&"sb_kf_frame", fr)
			karea.set_meta(&"sb_kf_interp", interp)

			var kmi := MeshInstance3D.new()
			var kbm := BoxMesh.new()
			kbm.size = Vector3(0.016, 0.016, 0.012)
			kmi.mesh = kbm
			var kmat := StandardMaterial3D.new()
			kmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
			kmat.albedo_color = kcol
			kmat.no_depth_test = true
			kmat.render_priority = 68
			kmi.material_override = kmat
			karea.add_child(kmi)

			var kcs := CollisionShape3D.new()
			var kbox := BoxShape3D.new()
			kbox.size = Vector3(0.026, 0.026, 0.022)
			kcs.shape = kbox
			karea.add_child(kcs)
			_tracks_root.add_child(karea)
	_set_colliders_active(_tracks_root, visible)


func _clear_onion_ghosts() -> void:
	if _onion_root == null:
		return
	for ch in _onion_root.get_children():
		ch.queue_free()


## Render a Ghosted 3D Motion Path Arc + draggable 3D keyframe diamond nodes in world space!
func apply_motion_path_state(state: Dictionary, world_root: Node3D = null) -> void:
	clear_motion_path()
	if _motion_path_root == null:
		_motion_path_root = Node3D.new()
		_motion_path_root.name = "MotionPathArc3D"
		_motion_path_root.top_level = true
		add_child(_motion_path_root)
	var pts_raw: Array = state.get("points", []) if state.get("points") is Array else []
	var kfs_raw: Array = state.get("keyframes", []) if state.get("keyframes") is Array else []
	var oid: String = str(state.get("object_id", ""))
	if pts_raw.size() < 2:
		return

	var wr_xf: Transform3D = world_root.global_transform if world_root != null else Transform3D.IDENTITY
	var imm := ImmediateMesh.new()
	imm.surface_begin(Mesh.PRIMITIVE_LINE_STRIP)
	for p_item in pts_raw:
		if p_item is Array and p_item.size() == 3:
			var lp := Vector3(float(p_item[0]), float(p_item[1]), float(p_item[2]))
			imm.surface_add_vertex(wr_xf * lp)
	imm.surface_end()
	var arc_mi := MeshInstance3D.new()
	arc_mi.mesh = imm
	var arc_mat := StandardMaterial3D.new()
	arc_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	arc_mat.albedo_color = Color(0.28, 0.94, 1.0, 0.88)
	arc_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	arc_mat.no_depth_test = true
	arc_mat.render_priority = 66
	arc_mi.material_override = arc_mat
	_motion_path_root.add_child(arc_mi)

	for kf in kfs_raw:
		if not (kf is Dictionary):
			continue
		var fr: int = int(kf.get("frame", 1))
		var pa: Variant = kf.get("pos", null)
		if not (pa is Array) or (pa as Array).size() != 3:
			continue
		var wp: Vector3 = wr_xf * Vector3(float(pa[0]), float(pa[1]), float(pa[2]))
		var karea := Area3D.new()
		karea.collision_layer = TIMELINE_LAYER
		karea.collision_mask = 0
		_motion_path_root.add_child(karea)
		if karea.is_inside_tree():
			karea.global_position = wp
		else:
			karea.position = wp
		karea.rotation_degrees = Vector3(45.0, 45.0, 0.0)
		karea.set_meta(&"sb_kf_obj", oid)
		karea.set_meta(&"sb_kf_frame", fr)
		karea.set_meta(&"sb_kf_interp", "BEZIER")
		var kmi := MeshInstance3D.new()
		var kbm := BoxMesh.new()
		kbm.size = Vector3(0.036, 0.036, 0.036)
		kmi.mesh = kbm
		var kmat := StandardMaterial3D.new()
		kmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		kmat.albedo_color = Color(1.0, 0.82, 0.22, 0.95)
		kmat.no_depth_test = true
		kmat.render_priority = 70
		kmi.material_override = kmat
		karea.add_child(kmi)
		var kcs := CollisionShape3D.new()
		var ks := SphereShape3D.new()
		ks.radius = 0.045
		kcs.shape = ks
		karea.add_child(kcs)
		var flbl := Label3D.new()
		flbl.text = "F%d" % fr
		flbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		flbl.pixel_size = 0.0011
		flbl.font_size = 20
		flbl.outline_size = 4
		flbl.position = Vector3(0.0, 0.045, 0.0)
		flbl.modulate = Color(1.0, 0.90, 0.36)
		flbl.no_depth_test = true
		flbl.render_priority = 72
		karea.add_child(flbl)


func clear_motion_path() -> void:
	if _motion_path_root == null:
		return
	for ch in _motion_path_root.get_children():
		ch.queue_free()
