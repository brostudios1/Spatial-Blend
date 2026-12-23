class_name UIVSEPanel
extends Node3D

## SpatialBlend v2 — Blender 5.3 Video Sequence Editor (VSE) Spatial Panel.
## Renders multi-channel strip timeline (Ch 1..6), playhead, strip add/split/mute/delete.

signal command_requested(op: String, object_id: String, params: Dictionary)

const PANEL_ID: String = "vse_editor"
const STRIP_COLORS: Dictionary = {
	"COLOR": Color(0.95, 0.68, 0.18, 0.96),
	"TEXT": Color(0.24, 0.86, 0.94, 0.96),
	"SCENE": Color(0.66, 0.44, 0.96, 0.96),
	"MOVIE": Color(0.28, 0.58, 0.96, 0.96),
	"IMAGE": Color(0.46, 0.78, 0.98, 0.96),
	"SOUND": Color(0.26, 0.86, 0.56, 0.96),
}


class VSEStripCanvas extends Control:
	const CHANNELS: int = 6
	const LABEL_W: float = 48.0
	var strips: Array = []
	var frame_current: int = 1
	var frame_start: int = 1
	var frame_end: int = 120

	func _init() -> void:
		custom_minimum_size = Vector2(420.0, 210.0)
		clip_contents = true
		mouse_filter = Control.MOUSE_FILTER_IGNORE

	func _draw() -> void:
		if size.x <= 1.0 or size.y <= 1.0:
			return
		draw_rect(Rect2(Vector2.ZERO, size), Color(0.06, 0.08, 0.13, 0.98), true)
		var font: Font = ThemeDB.fallback_font
		var tx: float = LABEL_W
		var tw: float = maxf(1.0, size.x - LABEL_W - 8.0)
		var ch_h: float = (size.y - 12.0) / float(CHANNELS)
		for ci in range(CHANNELS):
			var y: float = 6.0 + float(CHANNELS - 1 - ci) * ch_h
			var bg: Color = Color(0.09, 0.12, 0.19, 1.0) if (ci % 2 == 0) else Color(0.11, 0.15, 0.23, 1.0)
			draw_rect(Rect2(tx, y, tw, ch_h - 2.0), bg, true)
			draw_string(font, Vector2(6.0, y + ch_h * 0.65), "Ch %d" % (ci + 1), HORIZONTAL_ALIGNMENT_LEFT, LABEL_W - 8.0, 11, Color(0.72, 0.82, 0.94))

		var span: float = float(maxi(1, frame_end - frame_start))
		for s_v in strips:
			if not (s_v is Dictionary):
				continue
			var s: Dictionary = s_v as Dictionary
			var ch: int = clampi(int(s.get("channel", 1)), 1, CHANNELS)
			var f0: float = float(s.get("frame_final_start", s.get("frame_start", 1)))
			var f1: float = float(s.get("frame_final_end", f0 + float(s.get("frame_final_duration", 25))))
			var x0: float = tx + clampf((f0 - float(frame_start)) / span, 0.0, 1.0) * tw
			var x1: float = tx + clampf((f1 - float(frame_start)) / span, 0.0, 1.0) * tw
			var y: float = 6.0 + float(CHANNELS - ch) * ch_h
			var stype: String = str(s.get("type", "COLOR")).to_upper()
			var col: Color = STRIP_COLORS.get(stype, Color(0.95, 0.68, 0.18, 0.96))
			if bool(s.get("mute", false)):
				col.a = 0.35
			var r := Rect2(x0, y + 2.0, maxf(6.0, x1 - x0), ch_h - 6.0)
			draw_rect(r, col, true)
			draw_rect(r, Color(0.05, 0.08, 0.12, 0.9), false, 1.2)
			draw_string(font, Vector2(r.position.x + 4.0, r.position.y + r.size.y * 0.72), str(s.get("name", stype)), HORIZONTAL_ALIGNMENT_LEFT, maxf(10.0, r.size.x - 8.0), 10, Color(0.05, 0.07, 0.10))

		var px: float = tx + clampf((float(frame_current) - float(frame_start)) / span, 0.0, 1.0) * tw
		draw_line(Vector2(px, 4.0), Vector2(px, size.y - 4.0), Color(0.32, 0.92, 1.0, 0.95), 2.0)
		draw_rect(Rect2(Vector2.ZERO, size), Color(0.24, 0.52, 0.84, 0.7), false, 1.4)


var _window_mgr: SpatialWindowManager = null
var _panel_id: String = PANEL_ID
var _canvas: VSEStripCanvas = null
var _preview_rect: TextureRect = null
var _strip_list: VBoxContainer = null
var _status_lbl: Label = null
var _strips: Array = []
var _selected_strip_name: String = ""
var _last_preview_frame: int = -1
var _last_preview_texture: ImageTexture = null


func get_selected_strip_name() -> String:
	return _selected_strip_name


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	var panel := _window_mgr.create_panel(
		_panel_id,
		"Video Sequence Editor (VSE)",
		Vector2(0.76, 0.44),
		Vector2i(1320, 760),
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
		p.global_position = anchor_xform.origin + fwd * 0.92 + Vector3(0.0, 0.04, 0.0)
		p.look_at(anchor_xform.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
		_window_mgr.set_panel_visible(_panel_id, true)
		_window_mgr.bring_panel_to_front(_panel_id)
		command_requested.emit("vse_op", "", {"action": "list"})
	else:
		_window_mgr.set_panel_visible(_panel_id, false)


func apply_vse_state(state: Dictionary) -> void:
	var sv: Variant = state.get("strips", [])
	_strips = sv if sv is Array else []
	if not _selected_strip_name.is_empty():
		var found: bool = false
		for s_v in _strips:
			if s_v is Dictionary and str((s_v as Dictionary).get("name", "")) == _selected_strip_name:
				found = true
				break
		if not found:
			_selected_strip_name = ""
	if _canvas != null:
		_canvas.strips = _strips
		_canvas.frame_current = int(state.get("frame_current", 1))
		_canvas.frame_start = int(state.get("frame_start", 1))
		_canvas.frame_end = maxi(_canvas.frame_start + 1, int(state.get("frame_end", 120)))
		_canvas.queue_redraw()
	if _status_lbl != null:
		_status_lbl.text = "%d Strip(s) | Fr %d" % [_strips.size(), int(state.get("frame_current", 1))]
	_rebuild_strip_list()


func apply_vse_preview(st: Dictionary) -> void:
	var fr: int = int(st.get("frame", _last_preview_frame if _last_preview_frame >= 0 else 1))
	_last_preview_frame = fr
	var b64: String = str(st.get("jpeg_base64", st.get("png_base64", st.get("image_base64", ""))))
	var decoded_w: int = 0
	var decoded_h: int = 0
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
					decoded_w = iw
					decoded_h = ih
					_last_preview_texture = ImageTexture.create_from_image(img)
					if _preview_rect != null:
						_preview_rect.texture = _last_preview_texture
						_preview_rect.visible = true
	if _status_lbl != null:
		if decoded_w > 0 and decoded_h > 0:
			_status_lbl.text = "Preview Fr %d (%dx%d) | %d Strip(s)" % [fr, decoded_w, decoded_h, _strips.size()]
		else:
			_status_lbl.text = "Preview Fr %d | %d Strip(s)" % [fr, _strips.size()]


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
	bar.name = "VSEToolbar"
	bar.add_theme_constant_override(&"separation", 6)
	vbox.add_child(bar)

	bar.add_child(_make_btn("+ Color", "add", func() -> void:
		command_requested.emit("vse_op", "", {"action": "add_strip", "strip_type": "COLOR", "channel": 1, "length": 30, "color": [0.24, 0.56, 0.90]})
	))
	bar.add_child(_make_btn("+ Text", "add", func() -> void:
		command_requested.emit("vse_op", "", {"action": "add_strip", "strip_type": "TEXT", "channel": 2, "length": 30, "text": "SpatialBlend"})
	))
	bar.add_child(_make_btn("+ Scene", "scene_data", func() -> void:
		command_requested.emit("vse_op", "", {"action": "add_strip", "strip_type": "SCENE", "channel": 3})
	))
	bar.add_child(_make_btn("Split", "mod_explode", func() -> void:
		if _selected_strip_name.is_empty():
			if _status_lbl != null:
				_status_lbl.text = "Select a strip first"
			return
		command_requested.emit("vse_op", "", {"action": "split_strip", "strip_name": _selected_strip_name})
	))
	bar.add_child(_make_btn("Refresh", "file_refresh", func() -> void:
		command_requested.emit("vse_op", "", {"action": "list"})
	))

	_status_lbl = Label.new()
	_status_lbl.text = "0 Strip(s)"
	_status_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_status_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_status_lbl.add_theme_font_size_override(&"font_size", 12)
	_status_lbl.add_theme_color_override(&"font_color", Color(0.55, 0.88, 1.0))
	bar.add_child(_status_lbl)

	var close_b := _make_btn("", "x", func() -> void: set_panel_visible(false))
	close_b.tooltip_text = "Close VSE"
	close_b.custom_minimum_size = Vector2(30, 28)
	bar.add_child(close_b)

	_preview_rect = TextureRect.new()
	_preview_rect.name = "VSEPreviewRect"
	_preview_rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_preview_rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_preview_rect.custom_minimum_size = Vector2(0, 120)
	_preview_rect.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_preview_rect.visible = false
	vbox.add_child(_preview_rect)

	_canvas = VSEStripCanvas.new()
	_canvas.name = "VSEStripCanvas"
	_canvas.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_canvas.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_child(_canvas)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.custom_minimum_size = Vector2(0, 120)
	vbox.add_child(scroll)

	_strip_list = VBoxContainer.new()
	_strip_list.name = "VSEStripList"
	_strip_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_strip_list.add_theme_constant_override(&"separation", 3)
	scroll.add_child(_strip_list)


func _rebuild_strip_list() -> void:
	if _strip_list == null:
		return
	for ch in _strip_list.get_children():
		ch.queue_free()
	for s_v in _strips:
		if not (s_v is Dictionary):
			continue
		var s: Dictionary = s_v as Dictionary
		var sname: String = str(s.get("name", "Strip"))
		var muted: bool = bool(s.get("mute", false))
		var row := HBoxContainer.new()
		row.add_theme_constant_override(&"separation", 6)
		var lbl := Label.new()
		lbl.text = "Ch %d | %s [%s] (%d..%d)" % [int(s.get("channel", 1)), sname, str(s.get("type", "")), int(s.get("frame_final_start", 1)), int(s.get("frame_final_end", 30))]
		lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		lbl.add_theme_font_size_override(&"font_size", 11)
		row.add_child(lbl)
		var sel_txt: String = "* %s" % sname if sname == _selected_strip_name else "Sel"
		row.add_child(_make_btn(sel_txt, "", func() -> void:
			_selected_strip_name = sname
			if _status_lbl != null:
				_status_lbl.text = "Selected: %s" % sname
			_rebuild_strip_list()
		))
		row.add_child(_make_btn("Unmute" if muted else "Mute", "", func() -> void:
			command_requested.emit("vse_op", "", {"action": "edit_strip", "strip_name": sname, "mute": not muted})
		))
		row.add_child(_make_btn("Del", "trash", func() -> void:
			command_requested.emit("vse_op", "", {"action": "delete_strip", "strip_name": sname})
		))
		_strip_list.add_child(row)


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
