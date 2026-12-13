class_name SpatialTimeline
extends Node3D

## SpatialBlend v2 — Approachable Frame-Grid Spatial Timeline (VR & Desktop).
##
## Backed by Blender 5.3 Slotted Actions (`blender_host/anim_ops.py`):
##   - Crisp 2D-in-3D frame-grid cel/keyframe track panel hosted in SpatialWindowManager
##   - Numbered frame ruler, visible frame cells, and colored keyframe/animation span chunks
##   - Full VR point-and-click transport, keying, interpolation, Auto-Key, and Onion Skin buttons
##   - Zoom In/Out (scales frame cells smoothly) + Horizontal Pan/Scroll
##   - Resizable Timeline window (S / M / L size presets + draggable bottom-right resize handle)
##   - World-space 3D Onion Skin ghosts & 3D Motion Path Arc overlay

signal command_requested(op: String, object_id: String, params: Dictionary)

const TIMELINE_LAYER: int = 256
const BOARD_WIDTH: float = 0.96
const BOARD_HEIGHT: float = 0.28
const BASE_CELL_PX: float = 14.0
const MIN_ZOOM: float = 0.5
const MAX_ZOOM: float = 6.0

const SIZE_PRESETS: Dictionary = {
	"S": {"size_m": Vector2(0.70, 0.30), "vp_px": Vector2i(1180, 520)},
	"M": {"size_m": Vector2(0.92, 0.38), "vp_px": Vector2i(1480, 640)},
	"L": {"size_m": Vector2(1.18, 0.48), "vp_px": Vector2i(1880, 800)},
}

class TimelineGridCanvas extends Control:
	signal frame_scrubbed(frame: int)
	signal keyframe_move_requested(object_id: String, from_frame: int, to_frame: int)

	const RULER_H: float = 24.0
	const ROW_H: float = 26.0

	var frame_start: int = 1
	var frame_end: int = 120
	var frame_current: int = 1
	var cell_px: float = 14.0
	var tracks: Array = []
	var _scrubbing: bool = false
	var _sel_oid: String = ""
	var _sel_frame: int = -1
	var _drag_kf: bool = false
	var _drag_from_frame: int = -1
	var _drag_preview_frame: int = -1

	func refresh_canvas(f_start: int, f_end: int, f_cur: int, cell_w: float, tracks_in: Array) -> void:
		frame_start = f_start
		frame_end = maxi(f_start + 1, f_end)
		frame_current = clampi(f_cur, frame_start, frame_end)
		cell_px = clampf(cell_w, 6.0, 96.0)
		tracks = tracks_in
		var total_frames: int = maxi(1, frame_end - frame_start + 1)
		var rows: int = maxi(3, tracks.size())
		custom_minimum_size = Vector2(maxf(480.0, float(total_frames) * cell_px + 20.0), RULER_H + float(rows) * ROW_H + 8.0)
		queue_redraw()

	func _x_to_frame(local_x: float) -> int:
		var idx: int = int(floor(local_x / maxf(1.0, cell_px)))
		return clampi(frame_start + idx, frame_start, frame_end)

	func _frame_to_px(fr: int) -> float:
		return float(fr - frame_start) * cell_px

	func _hit_test_keyframe(local_pos: Vector2) -> Array:
		if local_pos.y < RULER_H:
			return []
		var row_idx: int = int(floor((local_pos.y - RULER_H) / ROW_H))
		if row_idx < 0 or row_idx >= tracks.size():
			return []
		var tr: Variant = tracks[row_idx]
		if not (tr is Dictionary):
			return []
		var oid: String = str((tr as Dictionary).get("object_id", ""))
		var kfs_raw: Array = (tr as Dictionary).get("keyframes", []) if (tr as Dictionary).get("keyframes") is Array else []
		for kf in kfs_raw:
			if not (kf is Dictionary):
				continue
			var fr: int = clampi(int((kf as Dictionary).get("frame", 1)), frame_start, frame_end)
			var cx: float = _frame_to_px(fr) + cell_px * 0.5
			var cy: float = RULER_H + float(row_idx) * ROW_H + ROW_H * 0.5
			if Vector2(cx, cy).distance_to(local_pos) <= maxf(7.5, cell_px * 0.48):
				return [oid, fr]
		return []

	func _gui_input(event: InputEvent) -> void:
		if event is InputEventMouseButton:
			var mb := event as InputEventMouseButton
			if mb.button_index == MOUSE_BUTTON_LEFT:
				if mb.pressed:
					var hit: Array = _hit_test_keyframe(mb.position)
					if hit.size() == 2:
						_sel_oid = str(hit[0])
						_sel_frame = int(hit[1])
						_drag_kf = true
						_drag_from_frame = _sel_frame
						_drag_preview_frame = _sel_frame
						_scrubbing = false
						queue_redraw()
						accept_event()
						return
					_scrubbing = true
					var fr: int = _x_to_frame(mb.position.x)
					frame_current = fr
					queue_redraw()
					frame_scrubbed.emit(fr)
					accept_event()
				else:
					if _drag_kf:
						_drag_kf = false
						if not _sel_oid.is_empty() and _drag_preview_frame != _drag_from_frame and _drag_preview_frame >= frame_start:
							keyframe_move_requested.emit(_sel_oid, _drag_from_frame, _drag_preview_frame)
							_sel_frame = _drag_preview_frame
						queue_redraw()
						accept_event()
					_scrubbing = false
		elif event is InputEventMouseMotion:
			var mm := event as InputEventMouseMotion
			if _drag_kf:
				var nf: int = _x_to_frame(mm.position.x)
				if nf != _drag_preview_frame:
					_drag_preview_frame = nf
					queue_redraw()
				accept_event()
			elif _scrubbing:
				var fr: int = _x_to_frame(mm.position.x)
				if fr != frame_current:
					frame_current = fr
					queue_redraw()
					frame_scrubbed.emit(fr)
				accept_event()

	func _draw() -> void:
		var font: Font = ThemeDB.fallback_font
		var total_frames: int = maxi(1, frame_end - frame_start + 1)
		var rows: int = maxi(3, tracks.size())
		var grid_w: float = float(total_frames) * cell_px
		var grid_h: float = RULER_H + float(rows) * ROW_H

		# 1. Background & Ruler Strip
		draw_rect(Rect2(0.0, 0.0, maxf(size.x, grid_w), RULER_H), Color(0.09, 0.12, 0.19, 1.0), true)
		draw_rect(Rect2(0.0, RULER_H, maxf(size.x, grid_w), float(rows) * ROW_H), Color(0.06, 0.08, 0.12, 1.0), true)

		# 2. Alternating Track Rows
		for ri in range(rows):
			var ry: float = RULER_H + float(ri) * ROW_H
			var rcol: Color = Color(0.08, 0.10, 0.15, 1.0) if (ri % 2 == 0) else Color(0.065, 0.085, 0.13, 1.0)
			draw_rect(Rect2(0.0, ry, maxf(size.x, grid_w), ROW_H), rcol, true)
			draw_line(Vector2(0.0, ry + ROW_H), Vector2(maxf(size.x, grid_w), ry + ROW_H), Color(0.16, 0.21, 0.30, 0.85), 1.0)

		# 3. Frame Grid Columns & Ruler Numbers
		var label_step: int = 1 if cell_px >= 26.0 else (2 if cell_px >= 16.0 else (5 if cell_px >= 9.0 else 10))
		for fi in range(total_frames):
			var fr_num: int = frame_start + fi
			var fx: float = float(fi) * cell_px
			var is_major: bool = (fr_num == frame_start) or (fr_num % 5 == 0)
			var line_col: Color = Color(0.24, 0.32, 0.44, 0.85) if is_major else Color(0.14, 0.18, 0.26, 0.72)
			draw_line(Vector2(fx, RULER_H), Vector2(fx, grid_h), line_col, 1.0)
			var tick_top: float = RULER_H - (9.0 if is_major else 5.0)
			draw_line(Vector2(fx, tick_top), Vector2(fx, RULER_H), Color(0.45, 0.62, 0.80, 0.9) if is_major else Color(0.25, 0.33, 0.45, 0.7), 1.0)
			if font != null and ((fr_num == frame_start) or (fr_num % label_step == 0)):
				draw_string(font, Vector2(fx + 2.0, 14.0), str(fr_num), HORIZONTAL_ALIGNMENT_LEFT, -1, 10, Color(0.76, 0.86, 0.96))

		draw_line(Vector2(0.0, RULER_H), Vector2(maxf(size.x, grid_w), RULER_H), Color(0.30, 0.68, 0.92, 0.95), 1.5)

		# 4. In / Out Range Boundary Lines
		draw_line(Vector2(0.0, RULER_H), Vector2(0.0, grid_h), Color(0.24, 0.92, 0.62, 0.9), 2.0)
		draw_line(Vector2(grid_w, RULER_H), Vector2(grid_w, grid_h), Color(0.24, 0.92, 0.62, 0.9), 2.0)

		# 5. Track Animation Span Chunks + Keyframe Cells
		if tracks.is_empty():
			if font != null:
				draw_string(font, Vector2(12.0, RULER_H + 18.0), "No keyframes yet — select an object & click +Key to add animation chunks", HORIZONTAL_ALIGNMENT_LEFT, -1, 10, Color(0.58, 0.68, 0.80))
		else:
			for ti in range(tracks.size()):
				var tr: Variant = tracks[ti]
				if not (tr is Dictionary):
					continue
				var ry: float = RULER_H + float(ti) * ROW_H
				var kfs_raw: Array = tr.get("keyframes", []) if tr.get("keyframes") is Array else []
				var sorted_kfs: Array[Dictionary] = []
				for kf in kfs_raw:
					if kf is Dictionary:
						sorted_kfs.append(kf as Dictionary)
				sorted_kfs.sort_custom(func(a: Dictionary, b: Dictionary) -> bool: return int(a.get("frame", 1)) < int(b.get("frame", 1)))

				var c_start: int = int(tr.get("clip_start", frame_start))
				var c_end: int = int(tr.get("clip_end", frame_end))
				if sorted_kfs.is_empty():
					var sx0: float = _frame_to_px(clampi(c_start, frame_start, frame_end))
					var sx1: float = _frame_to_px(clampi(c_end, frame_start, frame_end)) + cell_px
					draw_rect(Rect2(sx0 + 1.0, ry + 4.0, maxf(cell_px - 2.0, sx1 - sx0 - 2.0), ROW_H - 8.0), Color(0.18, 0.44, 0.70, 0.55), true)
				else:
					for ki in range(sorted_kfs.size()):
						var cur_kf: Dictionary = sorted_kfs[ki]
						var fr0: int = clampi(int(cur_kf.get("frame", 1)), frame_start, frame_end)
						var interp: String = str(cur_kf.get("interpolation", "BEZIER")).to_upper()
						var base_col: Color = (
							Color(0.96, 0.34, 0.36) if interp == "CONSTANT"
							else (Color(0.24, 0.76, 1.0) if interp == "LINEAR" else Color(1.0, 0.76, 0.22))
						)
						# Span Chunk extending to the next keyframe (or end of clip)
						var next_fr: int = (
							clampi(int(sorted_kfs[ki + 1].get("frame", fr0)), frame_start, frame_end)
							if (ki + 1 < sorted_kfs.size())
							else clampi(maxi(fr0, c_end), frame_start, frame_end)
						)
						var span_x0: float = _frame_to_px(fr0) + 1.0
						var span_w: float = maxf(cell_px - 2.0, float(maxi(1, next_fr - fr0)) * cell_px - 2.0)
						var chunk_rect := Rect2(span_x0, ry + 3.0, span_w, ROW_H - 6.0)
						draw_rect(chunk_rect, Color(base_col.r, base_col.g, base_col.b, 0.34), true)
						draw_rect(chunk_rect, Color(base_col.r, base_col.g, base_col.b, 0.88), false, 1.2)

						# Keyframe Cell Highlight + Keyframe Marker Dot/Diamond
						var cell_rect := Rect2(_frame_to_px(fr0) + 1.0, ry + 3.0, maxf(6.0, cell_px - 2.0), ROW_H - 6.0)
						draw_rect(cell_rect, Color(base_col.r, base_col.g, base_col.b, 0.78), true)
						var cx: float = _frame_to_px(fr0) + cell_px * 0.5
						var cy: float = ry + ROW_H * 0.5
						var r: float = clampf(minf(cell_px * 0.28, 5.5), 3.0, 5.5)
						var pts := PackedVector2Array([
							Vector2(cx, cy - r),
							Vector2(cx + r, cy),
							Vector2(cx, cy + r),
							Vector2(cx - r, cy),
						])
						draw_colored_polygon(pts, Color(0.06, 0.08, 0.12, 0.95))
						var tr_oid: String = str((tr as Dictionary).get("object_id", ""))
						if tr_oid == _sel_oid and fr0 == _sel_frame:
							draw_polyline(PackedVector2Array([pts[0], pts[1], pts[2], pts[3], pts[0]]), Color(0.45, 0.98, 1.0, 1.0), 2.0, true)
						var span_w_lbl: float = _frame_to_px(next_fr) - _frame_to_px(fr0)
						if font != null and span_w_lbl >= 52.0:
							var interp_short: String = "Step" if interp == "CONSTANT" else ("Lin" if interp == "LINEAR" else "Bez")
							draw_string(font, Vector2(cx + r + 5.0, cy + 3.5), "%s · %s" % [tr_oid.left(8), interp_short], HORIZONTAL_ALIGNMENT_LEFT, span_w_lbl - r - 8.0, 9, Color(0.95, 0.98, 1.0, 0.88))

		# 6. Playhead Scrubber Head + Vertical Hairline
		var px: float = _frame_to_px(frame_current) + cell_px * 0.5
		draw_rect(Rect2(px - 6.0, 1.0, 12.0, RULER_H - 2.0), Color(1.0, 0.30, 0.26, 0.95), true)
		draw_line(Vector2(px, RULER_H), Vector2(px, grid_h), Color(1.0, 0.34, 0.28, 0.96), 2.0)


class CornerResizeHandle extends Control:
	## Crisp backwards-L bracket resize grip with hover/drag snap glow.
	const IDLE_COL: Color = Color(0.28, 0.78, 1.0, 0.90)
	const HOT_COL: Color = Color(0.55, 0.98, 1.0, 1.0)
	const HALO_COL: Color = Color(0.55, 0.98, 1.0, 0.24)

	var _hovered: bool = false
	var _dragging: bool = false

	func _init() -> void:
		custom_minimum_size = Vector2(28, 24)
		mouse_default_cursor_shape = Control.CURSOR_FDIAGSIZE
		mouse_filter = Control.MOUSE_FILTER_STOP
		focus_mode = Control.FOCUS_NONE

	func set_dragging(active: bool) -> void:
		if _dragging == active:
			return
		_dragging = active
		queue_redraw()

	func _notification(what: int) -> void:
		if what == NOTIFICATION_MOUSE_ENTER:
			_hovered = true
			queue_redraw()
		elif what == NOTIFICATION_MOUSE_EXIT:
			_hovered = false
			queue_redraw()

	func _draw() -> void:
		var hot: bool = _hovered or _dragging
		var col: Color = HOT_COL if hot else IDLE_COL
		var thick: float = 3.5 if hot else 2.2
		var pad: float = 3.0
		var x0: float = pad
		var y1: float = size.y - pad
		var x1: float = size.x - pad
		var y0: float = pad
		if hot:
			draw_rect(Rect2(0.0, 0.0, size.x, size.y), HALO_COL, true)
		draw_line(Vector2(x0, y1), Vector2(x1, y1), col, thick, true)
		draw_line(Vector2(x1, y0), Vector2(x1, y1), col, thick, true)
		var r: float = thick * 0.5
		draw_circle(Vector2(x1, y1), r, col)
		draw_circle(Vector2(x0, y1), r * 0.85, col)
		draw_circle(Vector2(x1, y0), r * 0.85, col)


var frame_current: int = 1
var frame_start: int = 1
var frame_end: int = 120
var fps: int = 24
var is_playing: bool = false
var auto_key: bool = false
var onion_skin_enabled: bool = false
var zoom_factor: float = 1.0
var size_preset: String = "M"

var _window_mgr: SpatialWindowManager = null
var _panel_id: String = "timeline"
var _play_accum: float = 0.0
var _onion_root: Node3D = null
var _motion_path_root: Node3D = null
var _tracks_data: Array = []

var _play_btn: Button = null
var _autokey_btn: Button = null
var _onion_btn: Button = null
var _status_lbl: Label = null
var _zoom_lbl: Label = null
var _size_btns: Dictionary = {}
var _track_labels_box: VBoxContainer = null
var _labels_scroll: ScrollContainer = null
var _grid_scroll: ScrollContainer = null
var _grid_canvas: TimelineGridCanvas = null
var _resize_grip: CornerResizeHandle = null
var _resizing_drag: bool = false
var _resize_start_mouse: Vector2 = Vector2.ZERO
var _resize_start_m: Vector2 = Vector2(0.88, 0.34)
var _resize_start_px: Vector2i = Vector2i(1440, 560)


func _ready() -> void:
	_onion_root = Node3D.new()
	_onion_root.name = "OnionSkinGhosts"
	_onion_root.top_level = true
	add_child(_onion_root)
	visible = false


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	if _window_mgr == null:
		return
	var spec: Dictionary = SIZE_PRESETS["M"]
	var panel: SpatialWindowManager.SpatialPanel = _window_mgr.create_panel(
		_panel_id,
		"Timeline",
		spec["size_m"],
		spec["vp_px"],
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


func set_board_visible(vis: bool) -> void:
	visible = vis
	if _window_mgr != null:
		_window_mgr.set_panel_visible(_panel_id, vis)


func _process(delta: float) -> void:
	if is_playing and fps > 0:
		_play_accum += delta
		var frame_dt: float = 1.0 / float(fps)
		if _play_accum >= frame_dt:
			_play_accum -= frame_dt
			frame_current += 1
			if frame_current > frame_end:
				frame_current = frame_start
			_refresh_ui()
			command_requested.emit("set_frame", "", {"frame": frame_current})


func toggle_board(anchor_xform: Transform3D) -> void:
	var show_now: bool = not visible
	set_board_visible(show_now)
	if show_now:
		if _window_mgr != null:
			var p: SpatialWindowManager.SpatialPanel = _window_mgr.get_panel(_panel_id)
			if p != null:
				var fwd: Vector3 = -anchor_xform.basis.z
				fwd.y = 0.0
				fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
				p.global_position = anchor_xform.origin + fwd * 0.72 + Vector3(0.0, -0.18, 0.0)
				p.look_at(Vector3(anchor_xform.origin.x, p.global_position.y, anchor_xform.origin.z), Vector3.UP)
				p.rotate_object_local(Vector3.UP, PI)
				p.is_pinned = true
		_refresh_ui()
		command_requested.emit("get_timeline", "", {})


func toggle_play_pause() -> void:
	is_playing = not is_playing
	command_requested.emit("set_frame_range", "", {"is_playing": is_playing})
	_refresh_ui()


func toggle_auto_key() -> void:
	auto_key = not auto_key
	command_requested.emit("set_frame_range", "", {"auto_key": auto_key})
	_refresh_ui()


func toggle_onion_skin(active_obj_id: String) -> void:
	onion_skin_enabled = not onion_skin_enabled
	if onion_skin_enabled:
		command_requested.emit("get_onion_skin", active_obj_id, {"offsets": [-1, 1]})
	else:
		_clear_onion_ghosts()
	_refresh_ui()


func set_zoom(new_zoom: float) -> float:
	if is_nan(new_zoom) or is_inf(new_zoom):
		new_zoom = 1.0
	zoom_factor = clampf(new_zoom, MIN_ZOOM, MAX_ZOOM)
	_refresh_ui()
	return zoom_factor


func get_cell_width_px() -> float:
	return BASE_CELL_PX * zoom_factor


func set_board_size_preset(preset_key: String) -> bool:
	var pk: String = preset_key.to_upper()
	if not SIZE_PRESETS.has(pk):
		return false
	size_preset = pk
	var spec: Dictionary = SIZE_PRESETS[pk]
	if _window_mgr != null:
		_window_mgr.resize_panel(_panel_id, spec["size_m"], spec["vp_px"])
	_refresh_ui()
	return true


func fit_range() -> void:
	var total_frames: int = maxi(1, frame_end - frame_start + 1)
	var avail_w: float = float(_grid_scroll.size.x) - 18.0 if (_grid_scroll != null and _grid_scroll.size.x > 120.0) else 560.0
	var target_cell: float = avail_w / float(total_frames)
	set_zoom(target_cell / BASE_CELL_PX)
	if _grid_scroll != null:
		_grid_scroll.scroll_horizontal = 0


func apply_timeline_state(state: Dictionary) -> void:
	frame_current = int(state.get("frame_current", frame_current))
	frame_start = int(state.get("frame_start", frame_start))
	frame_end = maxi(frame_start + 1, int(state.get("frame_end", frame_end)))
	fps = maxi(1, int(state.get("fps", fps)))
	is_playing = bool(state.get("is_playing", is_playing))
	auto_key = bool(state.get("auto_key", auto_key))
	_tracks_data = state.get("tracks", []) if state.get("tracks") is Array else []
	_refresh_ui()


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


## Backwards-compatible coordinate helper & world scrub (aligned with track-label gutter).
func _frame_to_x(fr: int) -> float:
	var t: float = clampf(float(fr - frame_start) / float(maxi(1, frame_end - frame_start)), 0.0, 1.0)
	return lerpf(-BOARD_WIDTH * 0.28, BOARD_WIDTH * 0.44, t)


func scrub_playhead_to_world(world_pos: Vector3) -> int:
	var lp: Vector3 = to_local(world_pos)
	var x_min: float = -BOARD_WIDTH * 0.28
	var x_max: float = BOARD_WIDTH * 0.44
	var t: float = clampf((lp.x - x_min) / maxf(0.01, x_max - x_min), 0.0, 1.0)
	frame_current = int(round(lerpf(float(frame_start), float(frame_end), t)))
	_refresh_ui()
	command_requested.emit("set_frame", "", {"frame": frame_current})
	return frame_current


func handle_keyframe_interaction(area: Area3D, drop_world: Vector3, is_drag: bool, duplicate_mod: bool) -> void:
	if area == null or not area.has_meta(&"sb_kf_obj"):
		return
	var oid: String = str(area.get_meta(&"sb_kf_obj"))
	var from_fr: int = int(area.get_meta(&"sb_kf_frame"))
	if not is_drag:
		command_requested.emit("set_keyframe_interpolation", oid, {"frame": from_fr})
		return
	var lp: Vector3 = to_local(drop_world)
	var x_min: float = -BOARD_WIDTH * 0.28
	var x_max: float = BOARD_WIDTH * 0.44
	var t: float = clampf((lp.x - x_min) / maxf(0.01, x_max - x_min), 0.0, 1.0)
	var to_fr: int = int(round(lerpf(float(frame_start), float(frame_end), t)))
	if to_fr == from_fr:
		return
	if duplicate_mod:
		command_requested.emit("duplicate_keyframe", oid, {"from_frame": from_fr, "to_frame": to_fr})
	else:
		command_requested.emit("move_keyframe", oid, {"from_frame": from_fr, "to_frame": to_fr})


# ---------------------------------------------------------------------------
# Internal Frame-Grid Panel UI Construction
# ---------------------------------------------------------------------------

func _make_btn(text: String, tip: String, toggle: bool = false) -> Button:
	var b := Button.new()
	b.text = text
	b.tooltip_text = tip
	b.toggle_mode = toggle
	b.add_theme_font_size_override(&"font_size", 10)
	return b


func _build_ui(root: Control) -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override(&"margin_left", 6)
	margin.add_theme_constant_override(&"margin_right", 6)
	margin.add_theme_constant_override(&"margin_top", 5)
	margin.add_theme_constant_override(&"margin_bottom", 5)
	root.add_child(margin)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 4)
	margin.add_child(vbox)

	# 1. Top Transport & Keyframe Bar (100% VR point-and-click)
	var top_row := HBoxContainer.new()
	top_row.name = "TimelineToolbar"
	top_row.add_theme_constant_override(&"separation", 3)
	vbox.add_child(top_row)

	var start_b := _make_btn("", "Jump to Start Frame")
	BlenderIcons.apply_button_icon(start_b, "rew", 14)
	start_b.pressed.connect(func() -> void:
		frame_current = frame_start
		_refresh_ui()
		command_requested.emit("set_frame", "", {"frame": frame_current})
	)
	top_row.add_child(start_b)

	var prev_b := _make_btn("", "Previous Frame")
	BlenderIcons.apply_button_icon(prev_b, "prev_keyframe", 14)
	prev_b.pressed.connect(func() -> void:
		frame_current = maxi(frame_start, frame_current - 1)
		_refresh_ui()
		command_requested.emit("set_frame", "", {"frame": frame_current})
	)
	top_row.add_child(prev_b)

	_play_btn = _make_btn("Play", "Play / Pause Animation", true)
	_play_btn.name = "TimelinePlayBtn"
	BlenderIcons.apply_button_icon(_play_btn, "play", 14)
	_play_btn.pressed.connect(func() -> void: toggle_play_pause())
	top_row.add_child(_play_btn)

	var next_b := _make_btn("", "Next Frame")
	BlenderIcons.apply_button_icon(next_b, "next_keyframe", 14)
	next_b.pressed.connect(func() -> void:
		frame_current = mini(frame_end, frame_current + 1)
		_refresh_ui()
		command_requested.emit("set_frame", "", {"frame": frame_current})
	)
	top_row.add_child(next_b)

	var end_b := _make_btn("", "Jump to End Frame")
	BlenderIcons.apply_button_icon(end_b, "ff", 14)
	end_b.pressed.connect(func() -> void:
		frame_current = frame_end
		_refresh_ui()
		command_requested.emit("set_frame", "", {"frame": frame_current})
	)
	top_row.add_child(end_b)

	top_row.add_child(VSeparator.new())

	var add_k := _make_btn("+ Key", "Insert Keyframe at current frame")
	add_k.name = "TimelineAddKeyBtn"
	BlenderIcons.apply_button_icon(add_k, "keyframe_hlt", 13)
	add_k.pressed.connect(func() -> void:
		command_requested.emit("insert_keyframe", "", {"frame": frame_current})
	)
	top_row.add_child(add_k)

	var del_k := _make_btn("- Key", "Delete Keyframe at current frame")
	del_k.name = "TimelineDelKeyBtn"
	BlenderIcons.apply_button_icon(del_k, "trash", 13)
	del_k.pressed.connect(func() -> void:
		command_requested.emit("delete_keyframe", "", {"frame": frame_current})
	)
	top_row.add_child(del_k)

	var interp_b := _make_btn("Interp", "Cycle Keyframe Interpolation (Bezier / Linear / Stepped)")
	BlenderIcons.apply_button_icon(interp_b, "keyframe", 13)
	interp_b.pressed.connect(func() -> void:
		command_requested.emit("set_keyframe_interpolation", "", {"frame": frame_current})
	)
	top_row.add_child(interp_b)

	_autokey_btn = _make_btn("Auto-Key", "Automatically insert keyframes when transforming objects", true)
	BlenderIcons.apply_button_icon(_autokey_btn, "rec", 13)
	_autokey_btn.pressed.connect(func() -> void: toggle_auto_key())
	top_row.add_child(_autokey_btn)

	_onion_btn = _make_btn("Onion", "Toggle Onion Skin +/-1 Frame Ghosts", true)
	BlenderIcons.apply_button_icon(_onion_btn, "onionskin_on", 13)
	_onion_btn.pressed.connect(func() -> void: toggle_onion_skin(""))
	top_row.add_child(_onion_btn)

	var sp := Control.new()
	sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top_row.add_child(sp)

	_status_lbl = Label.new()
	_status_lbl.text = "F 1/120 • 24fps"
	_status_lbl.add_theme_font_size_override(&"font_size", 10)
	_status_lbl.add_theme_color_override(&"font_color", Color(0.45, 0.90, 1.0))
	top_row.add_child(_status_lbl)

	var close_b := _make_btn("X", "Hide Timeline")
	close_b.pressed.connect(func() -> void: set_board_visible(false))
	top_row.add_child(close_b)

	# 2. Main Split Area: Fixed Track Labels (Left) + Scrollable Frame Grid (Right)
	var body_row := HBoxContainer.new()
	body_row.name = "TimelineBodyRow"
	body_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	body_row.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body_row.custom_minimum_size = Vector2(0, 72)
	body_row.clip_contents = true
	body_row.add_theme_constant_override(&"separation", 4)
	vbox.add_child(body_row)

	var gutter_col := VBoxContainer.new()
	gutter_col.custom_minimum_size = Vector2(108, 0)
	gutter_col.size_flags_vertical = Control.SIZE_EXPAND_FILL
	gutter_col.add_theme_constant_override(&"separation", 0)
	body_row.add_child(gutter_col)

	var gutter_hdr := Label.new()
	gutter_hdr.text = "TRACKS"
	gutter_hdr.custom_minimum_size = Vector2(108, int(TimelineGridCanvas.RULER_H))
	gutter_hdr.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	gutter_hdr.add_theme_font_size_override(&"font_size", 9)
	gutter_hdr.add_theme_color_override(&"font_color", Color(0.62, 0.78, 0.94))
	gutter_col.add_child(gutter_hdr)

	_labels_scroll = ScrollContainer.new()
	_labels_scroll.name = "TimelineLabelsScroll"
	_labels_scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_labels_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_labels_scroll.custom_minimum_size = Vector2(108, 48)
	_labels_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_labels_scroll.vertical_scroll_mode = ScrollContainer.SCROLL_MODE_SHOW_NEVER
	gutter_col.add_child(_labels_scroll)

	_track_labels_box = VBoxContainer.new()
	_track_labels_box.name = "TimelineTrackLabels"
	_track_labels_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_track_labels_box.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_track_labels_box.add_theme_constant_override(&"separation", 0)
	_labels_scroll.add_child(_track_labels_box)

	_grid_scroll = ScrollContainer.new()
	_grid_scroll.name = "TimelineGridScroll"
	_grid_scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_grid_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_grid_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_AUTO
	_grid_scroll.vertical_scroll_mode = ScrollContainer.SCROLL_MODE_AUTO
	body_row.add_child(_grid_scroll)

	_grid_canvas = TimelineGridCanvas.new()
	_grid_canvas.name = "TimelineGridCanvas"
	_grid_canvas.frame_scrubbed.connect(func(fr: int) -> void:
		frame_current = fr
		_refresh_header_and_buttons()
		command_requested.emit("set_frame", "", {"frame": frame_current})
	)
	_grid_canvas.keyframe_move_requested.connect(func(oid: String, from_fr: int, to_fr: int) -> void:
		command_requested.emit("move_keyframe", oid, {"from_frame": from_fr, "to_frame": to_fr})
	)
	_grid_scroll.add_child(_grid_canvas)

	var grid_vbar: VScrollBar = _grid_scroll.get_v_scroll_bar()
	grid_vbar.value_changed.connect(func(v: float) -> void:
		if _labels_scroll != null and _labels_scroll.scroll_vertical != int(v):
			_labels_scroll.scroll_vertical = int(v)
	)
	var labels_vbar: VScrollBar = _labels_scroll.get_v_scroll_bar()
	labels_vbar.value_changed.connect(func(v: float) -> void:
		if _grid_scroll != null and _grid_scroll.scroll_vertical != int(v):
			_grid_scroll.scroll_vertical = int(v)
	)

	# 3. Bottom Zoom, Pan & Window Resize Bar
	var bot_row := HBoxContainer.new()
	bot_row.name = "TimelineFooterBar"
	bot_row.add_theme_constant_override(&"separation", 4)
	vbox.add_child(bot_row)

	var zoom_out := _make_btn("Zoom", "Zoom out timeline frame cells")
	zoom_out.name = "TimelineZoomOutBtn"
	BlenderIcons.apply_button_icon(zoom_out, "zoom_out", 13)
	zoom_out.pressed.connect(func() -> void: set_zoom(zoom_factor / 1.35))
	bot_row.add_child(zoom_out)

	_zoom_lbl = Label.new()
	_zoom_lbl.text = "1.0x"
	_zoom_lbl.custom_minimum_size = Vector2(36, 0)
	_zoom_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_zoom_lbl.add_theme_font_size_override(&"font_size", 10)
	_zoom_lbl.add_theme_color_override(&"font_color", Color(0.84, 0.92, 1.0))
	bot_row.add_child(_zoom_lbl)

	var zoom_in := _make_btn("Zoom", "Zoom in timeline frame cells")
	zoom_in.name = "TimelineZoomInBtn"
	BlenderIcons.apply_button_icon(zoom_in, "zoom_in", 13)
	zoom_in.pressed.connect(func() -> void: set_zoom(zoom_factor * 1.35))
	bot_row.add_child(zoom_in)

	var fit_b := _make_btn("Fit", "Fit full frame range in view")
	BlenderIcons.apply_button_icon(fit_b, "view_zoom", 13)
	fit_b.pressed.connect(func() -> void: fit_range())
	bot_row.add_child(fit_b)

	var pan_l := _make_btn("◀ Pan", "Scroll timeline left")
	pan_l.pressed.connect(func() -> void:
		if _grid_scroll != null:
			_grid_scroll.scroll_horizontal = maxi(0, _grid_scroll.scroll_horizontal - int(round(get_cell_width_px() * 8.0)))
	)
	bot_row.add_child(pan_l)

	var pan_r := _make_btn("Pan ▶", "Scroll timeline right")
	pan_r.pressed.connect(func() -> void:
		if _grid_scroll != null:
			_grid_scroll.scroll_horizontal += int(round(get_cell_width_px() * 8.0))
	)
	bot_row.add_child(pan_r)

	var legend := Label.new()
	legend.text = "Amber=Bezier  Cyan=Linear  Red=Stepped"
	legend.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	legend.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	legend.clip_text = true
	legend.add_theme_font_size_override(&"font_size", 9)
	legend.add_theme_color_override(&"font_color", Color(0.62, 0.72, 0.84))
	bot_row.add_child(legend)

	var sz_lbl := Label.new()
	sz_lbl.text = "Window:"
	sz_lbl.add_theme_font_size_override(&"font_size", 9)
	sz_lbl.add_theme_color_override(&"font_color", Color(0.72, 0.82, 0.92))
	bot_row.add_child(sz_lbl)

	for pk in ["S", "M", "L"]:
		var pkey: String = str(pk)
		var sb := _make_btn(pkey, "Resize Timeline Window (%s)" % pkey, true)
		sb.name = "TimelineSizeBtn_" + pkey
		sb.pressed.connect(func() -> void: set_board_size_preset(pkey))
		bot_row.add_child(sb)
		_size_btns[pkey] = sb

	_resize_grip = CornerResizeHandle.new()
	_resize_grip.name = "TimelineResizeGrip"
	_resize_grip.tooltip_text = "Drag corner L-bracket to resize Timeline window"
	_resize_grip.gui_input.connect(_on_resize_grip_input)
	bot_row.add_child(_resize_grip)

	_refresh_ui()


func _on_resize_grip_input(event: InputEvent) -> void:
	if _window_mgr == null:
		return
	var p: SpatialWindowManager.SpatialPanel = _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			_resizing_drag = mb.pressed
			if _resize_grip != null:
				_resize_grip.set_dragging(_resizing_drag)
			if mb.pressed:
				_resize_start_mouse = mb.global_position
				_resize_start_m = p.size_m
				_resize_start_px = p.viewport_px
	elif event is InputEventMouseMotion and _resizing_drag:
		var mm := event as InputEventMouseMotion
		var delta: Vector2 = mm.global_position - _resize_start_mouse
		var new_m := Vector2(
			clampf(_resize_start_m.x + delta.x * 0.0012, 0.56, 1.38),
			clampf(_resize_start_m.y + delta.y * 0.0010, 0.24, 0.68)
		)
		var new_px := Vector2i(
			clampi(_resize_start_px.x + int(round(delta.x * 2.0)), 960, 2100),
			clampi(_resize_start_px.y + int(round(delta.y * 2.0)), 400, 1040)
		)
		_window_mgr.resize_panel(_panel_id, new_m, new_px)


func _refresh_header_and_buttons() -> void:
	if _status_lbl != null:
		_status_lbl.text = "F %d/%d • %dfps" % [frame_current, frame_end, fps]
	if _play_btn != null:
		_play_btn.text = "Pause" if is_playing else "Play"
		BlenderIcons.apply_button_icon(_play_btn, "pause" if is_playing else "play", 14)
		_play_btn.set_pressed_no_signal(is_playing)
	if _autokey_btn != null:
		_autokey_btn.set_pressed_no_signal(auto_key)
	if _onion_btn != null:
		_onion_btn.set_pressed_no_signal(onion_skin_enabled)
	if _zoom_lbl != null:
		_zoom_lbl.text = "%.1fx" % zoom_factor
	for pk in _size_btns.keys():
		var b: Button = _size_btns[pk] as Button
		if b != null:
			b.set_pressed_no_signal(str(pk) == size_preset)


func _refresh_ui() -> void:
	_refresh_header_and_buttons()
	if _track_labels_box != null:
		for ch in _track_labels_box.get_children():
			ch.queue_free()
		var track_colors: Array[Color] = [
			Color(0.32, 0.88, 1.0),
			Color(1.0, 0.78, 0.24),
			Color(0.36, 0.96, 0.62),
			Color(0.98, 0.44, 0.68),
			Color(0.76, 0.56, 1.0),
		]
		if _tracks_data.is_empty():
			var empty_l := Label.new()
			empty_l.text = "(Scene)"
			empty_l.custom_minimum_size = Vector2(108, int(TimelineGridCanvas.ROW_H))
			empty_l.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
			empty_l.add_theme_font_size_override(&"font_size", 10)
			empty_l.add_theme_color_override(&"font_color", Color(0.55, 0.64, 0.76))
			_track_labels_box.add_child(empty_l)
		else:
			for ti in range(_tracks_data.size()):
				var tr: Variant = _tracks_data[ti]
				if not (tr is Dictionary):
					continue
				var oid: String = str((tr as Dictionary).get("object_id", "Track"))
				var kfs: Array = (tr as Dictionary).get("keyframes", []) if (tr as Dictionary).get("keyframes") is Array else []
				var row := HBoxContainer.new()
				row.custom_minimum_size = Vector2(108, int(TimelineGridCanvas.ROW_H))
				row.add_theme_constant_override(&"separation", 4)
				var swatch := ColorRect.new()
				swatch.custom_minimum_size = Vector2(4, 18)
				swatch.size_flags_vertical = Control.SIZE_SHRINK_CENTER
				swatch.color = track_colors[ti % track_colors.size()]
				row.add_child(swatch)
				var lbl := Label.new()
				lbl.text = "%s (%d)" % [oid.left(10), kfs.size()]
				lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				lbl.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
				lbl.clip_text = true
				lbl.add_theme_font_size_override(&"font_size", 10)
				lbl.add_theme_color_override(&"font_color", Color(0.86, 0.92, 0.98))
				row.add_child(lbl)
				_track_labels_box.add_child(row)
		if _labels_scroll != null and _grid_scroll != null:
			_labels_scroll.scroll_vertical = _grid_scroll.scroll_vertical

	if _grid_canvas != null:
		_grid_canvas.refresh_canvas(frame_start, frame_end, frame_current, get_cell_width_px(), _tracks_data)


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
