class_name UIMotionTrackPanel
extends Node3D

## SpatialBlend v2 — Blender 5.3 Movie Clip & 2D Motion Tracking Spatial Panel.
## Interactive normalized 2D marker placement + Compositor TrackPos node binding.

signal command_requested(op: String, object_id: String, params: Dictionary)

const PANEL_ID: String = "motion_track"


class MotionTrackCanvas extends Control:
	signal marker_placed(u: float, v: float)

	var tracks: Array = []
	var background_texture: Texture2D = null

	func _init() -> void:
		custom_minimum_size = Vector2(420.0, 230.0)
		clip_contents = true
		mouse_filter = Control.MOUSE_FILTER_STOP
		focus_mode = Control.FOCUS_NONE

	func _gui_input(event: InputEvent) -> void:
		if event is InputEventMouseButton:
			var mb := event as InputEventMouseButton
			if mb.button_index == MOUSE_BUTTON_LEFT and mb.pressed and size.x > 1.0 and size.y > 1.0:
				var u: float = clampf(mb.position.x / size.x, 0.0, 1.0)
				var v: float = clampf(1.0 - (mb.position.y / size.y), 0.0, 1.0)
				marker_placed.emit(u, v)
				accept_event()

	func _draw() -> void:
		if size.x <= 1.0 or size.y <= 1.0:
			return
		draw_rect(Rect2(Vector2.ZERO, size), Color(0.06, 0.08, 0.12, 0.98), true)
		if background_texture != null:
			draw_texture_rect(background_texture, Rect2(Vector2.ZERO, size), false)
		for gi in range(1, 8):
			var gx: float = size.x * (float(gi) / 8.0)
			var gy: float = size.y * (float(gi) / 8.0)
			draw_line(Vector2(gx, 0.0), Vector2(gx, size.y), Color(0.18, 0.24, 0.34, 0.5), 1.0)
			draw_line(Vector2(0.0, gy), Vector2(size.x, gy), Color(0.18, 0.24, 0.34, 0.5), 1.0)
		var font: Font = ThemeDB.fallback_font
		for t_v in tracks:
			if not (t_v is Dictionary):
				continue
			var tr: Dictionary = t_v as Dictionary
			var pos: Array = tr.get("position", [0.5, 0.5]) if tr.get("position") is Array else [0.5, 0.5]
			var cx: float = float(pos[0]) * size.x if pos.size() >= 2 else size.x * 0.5
			var cy: float = (1.0 - float(pos[1])) * size.y if pos.size() >= 2 else size.y * 0.5
			var c := Vector2(cx, cy)
			draw_rect(Rect2(c - Vector2(12.0, 12.0), Vector2(24.0, 24.0)), Color(0.30, 0.94, 0.56, 0.95), false, 1.6)
			draw_line(c - Vector2(16.0, 0.0), c + Vector2(16.0, 0.0), Color(0.32, 0.90, 1.0, 0.9), 1.2)
			draw_line(c - Vector2(0.0, 16.0), c + Vector2(0.0, 16.0), Color(0.32, 0.90, 1.0, 0.9), 1.2)
			draw_string(font, c + Vector2(14.0, -6.0), str(tr.get("name", "Track")), HORIZONTAL_ALIGNMENT_LEFT, 140.0, 11, Color(0.92, 0.98, 1.0))
		draw_rect(Rect2(Vector2.ZERO, size), Color(0.24, 0.52, 0.84, 0.72), false, 1.4)


var _window_mgr: SpatialWindowManager = null
var _panel_id: String = PANEL_ID
var _canvas: MotionTrackCanvas = null
var _track_list: VBoxContainer = null
var _status_lbl: Label = null
var _active_clip_name: String = ""
var _tracks: Array = []
var _last_preview_clip: String = ""
var _last_preview_frame: int = -1
var _last_preview_texture: ImageTexture = null


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	var panel := _window_mgr.create_panel(
		_panel_id,
		"Movie Clip & Motion Tracking",
		Vector2(0.68, 0.46),
		Vector2i(1200, 800),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


func is_panel_visible() -> bool:
	return _window_mgr != null and _window_mgr.is_panel_visible(_panel_id)


func set_panel_visible(vis: bool) -> void:
	if _window_mgr != null:
		_window_mgr.set_panel_visible(_panel_id, vis)


func toggle_visible(anchor_xform: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p := _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	var show_now: bool = not p.visible
	if show_now:
		var fwd: Vector3 = -anchor_xform.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = anchor_xform.origin + fwd * 0.90 + Vector3(0.0, 0.04, 0.0)
		p.look_at(anchor_xform.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
		_window_mgr.set_panel_visible(_panel_id, true)
		_window_mgr.bring_panel_to_front(_panel_id)
		command_requested.emit("clip_track_op", "", {"action": "list"})
	else:
		_window_mgr.set_panel_visible(_panel_id, false)


func apply_clip_tracking_state(state: Dictionary) -> void:
	var clips_v: Variant = state.get("clips", [])
	var clips: Array = clips_v if clips_v is Array else []
	_tracks = []
	if not clips.is_empty() and clips[0] is Dictionary:
		var c0: Dictionary = clips[0] as Dictionary
		_active_clip_name = str(c0.get("name", ""))
		var tv: Variant = c0.get("tracks", [])
		_tracks = tv if tv is Array else []
	else:
		_active_clip_name = ""
	if _canvas != null:
		_canvas.tracks = _tracks
		_canvas.queue_redraw()
	if _status_lbl != null:
		_status_lbl.text = "%s (%d Track(s))" % [_active_clip_name if not _active_clip_name.is_empty() else "No Clip", _tracks.size()]
	_rebuild_track_list()


func apply_clip_preview(st: Dictionary) -> void:
	var clip_name: String = str(st.get("clip", st.get("clip_name", _active_clip_name)))
	if not clip_name.is_empty():
		_active_clip_name = clip_name
		_last_preview_clip = clip_name
	var fr: int = int(st.get("frame", _last_preview_frame if _last_preview_frame >= 0 else 1))
	_last_preview_frame = fr
	var tv: Variant = st.get("tracks", null)
	if tv is Array:
		_tracks = tv as Array
		if _canvas != null:
			_canvas.tracks = _tracks
		_rebuild_track_list()
	var b64: String = str(st.get("jpeg_base64", st.get("png_base64", st.get("image_base64", ""))))
	if not b64.is_empty():
		var raw: PackedByteArray = Marshalls.base64_to_raw(b64)
		if raw.size() >= 4:
			var img := Image.new()
			var is_png: bool = (raw[0] == 0x89 and raw[1] == 0x50 and raw[2] == 0x4E and raw[3] == 0x47)
			var err: Error = img.load_png_from_buffer(raw) if is_png else img.load_jpg_from_buffer(raw)
			if err != OK or img.is_empty():
				err = img.load_jpg_from_buffer(raw) if is_png else img.load_png_from_buffer(raw)
			if err == OK and not img.is_empty():
				var iw: int = img.get_width()
				var ih: int = img.get_height()
				if iw > 0 and ih > 0 and iw <= 8192 and ih <= 8192:
					_last_preview_texture = ImageTexture.create_from_image(img)
					if _canvas != null:
						_canvas.background_texture = _last_preview_texture
						_canvas.queue_redraw()
	if _status_lbl != null:
		var cname_disp: String = _active_clip_name if not _active_clip_name.is_empty() else "Clip"
		_status_lbl.text = "%s | Fr %d (%d Track(s))" % [cname_disp, fr, _tracks.size()]


func _build_ui(root: Control) -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override(&"margin_left", 10)
	margin.add_theme_constant_override(&"margin_right", 10)
	margin.add_theme_constant_override(&"margin_top", 8)
	margin.add_theme_constant_override(&"margin_bottom", 8)
	root.add_child(margin)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 6)
	margin.add_child(vbox)

	var bar := HBoxContainer.new()
	bar.name = "MotionTrackToolbar"
	bar.add_theme_constant_override(&"separation", 6)
	vbox.add_child(bar)

	bar.add_child(_make_btn("+ Clip", "add", func() -> void:
		command_requested.emit("clip_track_op", "", {"action": "load_clip", "synthetic": true})
	))
	bar.add_child(_make_btn("+ Track", "tracker", func() -> void:
		command_requested.emit("clip_track_op", "", {"action": "add_track", "clip_name": _active_clip_name, "position": [0.5, 0.5]})
	))
	bar.add_child(_make_btn("Bind Compositor", "nodetree", func() -> void:
		var tn: String = str((_tracks[0] as Dictionary).get("name", "")) if not _tracks.is_empty() and _tracks[0] is Dictionary else ""
		if not tn.is_empty():
			command_requested.emit("clip_track_op", "", {"action": "bind_compositor", "clip_name": _active_clip_name, "track_name": tn})
	))
	bar.add_child(_make_btn("Refresh", "file_refresh", func() -> void:
		command_requested.emit("clip_track_op", "", {"action": "list"})
	))

	_status_lbl = Label.new()
	_status_lbl.text = "No Clip"
	_status_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_status_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_status_lbl.add_theme_font_size_override(&"font_size", 12)
	_status_lbl.add_theme_color_override(&"font_color", Color(0.55, 0.88, 1.0))
	bar.add_child(_status_lbl)

	var close_b := _make_btn("", "x", func() -> void: set_panel_visible(false))
	close_b.tooltip_text = "Close Motion Tracking"
	close_b.custom_minimum_size = Vector2(30, 28)
	bar.add_child(close_b)

	_canvas = MotionTrackCanvas.new()
	_canvas.name = "MotionTrackCanvas"
	_canvas.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_canvas.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_canvas.marker_placed.connect(func(u: float, v: float) -> void:
		command_requested.emit("clip_track_op", "", {"action": "add_track", "clip_name": _active_clip_name, "position": [u, v]})
	)
	vbox.add_child(_canvas)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.custom_minimum_size = Vector2(0, 120)
	vbox.add_child(scroll)

	_track_list = VBoxContainer.new()
	_track_list.name = "MotionTrackList"
	_track_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_track_list.add_theme_constant_override(&"separation", 3)
	scroll.add_child(_track_list)


func _rebuild_track_list() -> void:
	if _track_list == null:
		return
	for ch in _track_list.get_children():
		ch.queue_free()
	for t_v in _tracks:
		if not (t_v is Dictionary):
			continue
		var tr: Dictionary = t_v as Dictionary
		var tname: String = str(tr.get("name", "Track"))
		var pos: Array = tr.get("position", [0.5, 0.5]) if tr.get("position") is Array else [0.5, 0.5]
		var row := HBoxContainer.new()
		row.add_theme_constant_override(&"separation", 6)
		var lbl := Label.new()
		lbl.text = "%s  (%.3f, %.3f)" % [tname, float(pos[0]) if pos.size() >= 2 else 0.5, float(pos[1]) if pos.size() >= 2 else 0.5]
		lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		lbl.add_theme_font_size_override(&"font_size", 11)
		row.add_child(lbl)
		row.add_child(_make_btn("Bind", "nodetree", func() -> void:
			command_requested.emit("clip_track_op", "", {"action": "bind_compositor", "clip_name": _active_clip_name, "track_name": tname})
		))
		row.add_child(_make_btn("Del", "trash", func() -> void:
			command_requested.emit("clip_track_op", "", {"action": "delete_track", "clip_name": _active_clip_name, "track_name": tname})
		))
		_track_list.add_child(row)


func _make_btn(txt: String, icon_name: String, cb: Callable) -> Button:
	var b := Button.new()
	b.text = txt
	b.focus_mode = Control.FOCUS_NONE
	b.custom_minimum_size = Vector2(0, 28)
	b.add_theme_font_size_override(&"font_size", 11)
	if not icon_name.is_empty():
		BlenderIcons.apply_button_icon(b, icon_name, 13)
	b.pressed.connect(cb)
	return b
