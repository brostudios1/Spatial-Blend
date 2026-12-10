class_name UIUVEditorPanel
extends Node3D

## SpatialBlend v2 — Phase 5.1 Pinnable Floating 2D UV Editor Panel.
##
## Features:
##   - Managed via `SpatialWindowManager` (pinnable, grabbable top bar, Wrist-Flick summonable)
##   - Renders active object's flattened UV island wireframe over either the active painted texture
##     or a procedural Color-Grid UV Checker pattern
##   - Quick actions: Smart Unwrap, Angle Unwrap, Pack Islands, Checker On/Off, New Blank Texture (1024/2048),
##     Mark Seam / Clear Seam
##   - Strictly ZERO raw Input/button polling (100% UI button callbacks & signals!)

signal command_requested(op: String, object_id: String, params: Dictionary)
signal paint_blend_mode_selected(blend_mode: String)
signal paint_flood_fill_requested()

class UVCanvasControl extends Control:
	var uv_edges: Array = [] # Array of [u0, v0, u1, v1]
	var bg_texture: Texture2D = null
	var show_checker: bool = true

	func _draw() -> void:
		var rect := Rect2(Vector2.ZERO, size)
		draw_rect(rect, Color(0.08, 0.10, 0.14, 1.0), true)

		if bg_texture != null:
			draw_texture_rect(bg_texture, rect, false)
		elif show_checker:
			var cells: int = 8
			var cw: float = size.x / float(cells)
			var ch: float = size.y / float(cells)
			for gy in range(cells):
				for gx in range(cells):
					var is_alt: bool = ((gx + gy) % 2) == 0
					var col: Color = Color(0.18, 0.22, 0.30, 1.0) if is_alt else Color(0.11, 0.14, 0.20, 1.0)
					draw_rect(Rect2(float(gx) * cw, float(gy) * ch, cw, ch), col, true)

		# Draw flattened UV island wireframe in crisp cyan-orange
		var wire_col := Color(0.28, 0.94, 1.0, 0.92)
		for e in uv_edges:
			if e is Array and e.size() == 4:
				var p0 := Vector2(float(e[0]) * size.x, float(e[1]) * size.y)
				var p1 := Vector2(float(e[2]) * size.x, float(e[3]) * size.y)
				draw_line(p0, p1, wire_col, 1.3, true)

		draw_rect(rect, Color(0.32, 0.76, 0.98, 0.8), false, 2.0)

var _window_mgr: SpatialWindowManager = null
var _panel_id: String = "uv_editor"
var _selected_object_id: String = ""
var _checker_enabled: bool = false
var _canvas: UVCanvasControl = null
var _title_label: Label = null


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	var panel: SpatialWindowManager.SpatialPanel = _window_mgr.create_panel(
		_panel_id,
		"2D UV Editor",
		Vector2(0.54, 0.56),
		Vector2i(1120, 1140),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


func toggle_visible(anchor_xform: Transform3D, active_object_id: String) -> void:
	_selected_object_id = active_object_id
	if _window_mgr == null:
		return
	var p: SpatialWindowManager.SpatialPanel = _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	var show_now: bool = not _window_mgr.is_panel_visible(_panel_id)
	if show_now:
		var fwd: Vector3 = -anchor_xform.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = anchor_xform.origin + fwd * 0.95 + Vector3(0.0, 0.04, 0.0)
		p.look_at(anchor_xform.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
		if not _selected_object_id.is_empty():
			command_requested.emit("uv_get_layout", _selected_object_id, {})
	_window_mgr.set_panel_visible(_panel_id, show_now)


func set_active_object(object_id: String) -> void:
	var changed: bool = (_selected_object_id != object_id)
	_selected_object_id = object_id
	if _title_label != null:
		_title_label.text = ("2D UV EDITOR: " + object_id) if not object_id.is_empty() else "2D UV EDITOR (Select Mesh)"
	var p := _window_mgr.get_panel(_panel_id) if _window_mgr != null else null
	if changed and not object_id.is_empty() and _window_mgr != null and _window_mgr.is_panel_visible(_panel_id):
		command_requested.emit("uv_get_layout", object_id, {})


func apply_uv_layout(layout: Dictionary) -> void:
	var oid: String = str(layout.get("object_id", ""))
	if not oid.is_empty():
		set_active_object(oid)
	if _canvas != null:
		var edges_v: Variant = layout.get("edges", [])
		_canvas.uv_edges = edges_v if edges_v is Array else []
		_canvas.queue_redraw()


func set_canvas_texture(tex: Texture2D) -> void:
	if _canvas != null:
		_canvas.bg_texture = tex
		_canvas.queue_redraw()


func _build_ui(root: Control) -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override(&"margin_left", 8)
	margin.add_theme_constant_override(&"margin_right", 8)
	margin.add_theme_constant_override(&"margin_top", 6)
	margin.add_theme_constant_override(&"margin_bottom", 8)
	root.add_child(margin)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 5)
	margin.add_child(vbox)

	var hdr := HBoxContainer.new()
	hdr.name = "InnerHeader"
	hdr.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.add_child(hdr)
	_title_label = Label.new()
	_title_label.text = "2D UV EDITOR"
	_title_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_title_label.clip_text = true
	_title_label.add_theme_font_size_override(&"font_size", 12)
	_title_label.add_theme_color_override(&"font_color", Color(0.40, 0.90, 1.0))
	hdr.add_child(_title_label)

	var close_btn := Button.new()
	close_btn.text = "X"
	close_btn.custom_minimum_size = Vector2(30, 26)
	close_btn.pressed.connect(func() -> void: _window_mgr.set_panel_visible(_panel_id, false))
	hdr.add_child(close_btn)

	# Row 1: Unwrap & Packing
	var r1 := HBoxContainer.new()
	r1.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	r1.add_theme_constant_override(&"separation", 4)
	vbox.add_child(r1)
	_add_btn(r1, "Smart Unwrap", func() -> void: _emit_uv("uv_unwrap", {"method": "SMART", "margin": 0.02}))
	_add_btn(r1, "Angle Unwrap", func() -> void: _emit_uv("uv_unwrap", {"method": "ANGLE_BASED", "margin": 0.02}))
	_add_btn(r1, "Cube Proj", func() -> void: _emit_uv("uv_unwrap", {"method": "CUBE"}))
	_add_btn(r1, "Pack Islands", func() -> void: _emit_uv("uv_pack_islands", {"margin": 0.02, "rotate": true}))

	# Row 2: Seams, Checker & Blank Paint Textures
	var r2 := HBoxContainer.new()
	r2.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	r2.add_theme_constant_override(&"separation", 4)
	vbox.add_child(r2)
	_add_btn(r2, "Mark Seam", func() -> void: _emit_uv("uv_mark_seam", {"clear": false, "use_active_selection": true}))
	_add_btn(r2, "Clear Seam", func() -> void: _emit_uv("uv_mark_seam", {"clear": true, "use_active_selection": true}))
	var chk_btn := Button.new()
	chk_btn.text = "Checker"
	chk_btn.toggle_mode = true
	chk_btn.button_pressed = _checker_enabled
	chk_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	chk_btn.custom_minimum_size = Vector2(0, 28)
	chk_btn.clip_text = true
	chk_btn.add_theme_font_size_override(&"font_size", 10)
	chk_btn.toggled.connect(func(on: bool) -> void:
		_checker_enabled = on
		_emit_uv("uv_checker_toggle", {"enabled": _checker_enabled, "resolution": 1024})
	)
	r2.add_child(chk_btn)
	_add_btn(r2, "Tex 1K", func() -> void: _emit_uv("paint_new_texture", {"width": 1024, "height": 1024}))
	_add_btn(r2, "Tex 2K", func() -> void: _emit_uv("paint_new_texture", {"width": 2048, "height": 2048}))

	# Row 3: 3D Texture Paint Brush Blend Modes (Mix / Soften / Smear / Erase / Fill)
	var r3 := HBoxContainer.new()
	r3.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	r3.add_theme_constant_override(&"separation", 4)
	vbox.add_child(r3)
	var blend_btns: Dictionary = {}
	for bp in [["draw", "Mix"], ["soften", "Soften"], ["smear", "Smear"], ["erase", "Erase"]]:
		var bk: String = str(bp[0])
		var bb := Button.new()
		bb.text = str(bp[1])
		bb.toggle_mode = true
		bb.button_pressed = (bk == "draw")
		bb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		bb.custom_minimum_size = Vector2(0, 28)
		bb.clip_text = true
		bb.add_theme_font_size_override(&"font_size", 10)
		bb.pressed.connect(func() -> void:
			for k in blend_btns.keys():
				(blend_btns[k] as Button).button_pressed = (str(k) == bk)
			paint_blend_mode_selected.emit(bk)
		)
		r3.add_child(bb)
		blend_btns[bk] = bb
	_add_btn(r3, "Fill", func() -> void: paint_flood_fill_requested.emit())

	# UV Viewport Canvas
	_canvas = UVCanvasControl.new()
	_canvas.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_canvas.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_canvas.custom_minimum_size = Vector2(320, 320)
	vbox.add_child(_canvas)


func _emit_uv(op: String, params: Dictionary) -> void:
	if _selected_object_id.is_empty():
		if _title_label != null:
			_title_label.text = "UV & Paint: Select a mesh first!"
		return
	command_requested.emit(op, _selected_object_id, params)


func _add_btn(parent: Control, txt: String, cb: Callable) -> void:
	var b := Button.new()
	b.text = txt
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.custom_minimum_size = Vector2(0, 28)
	b.clip_text = true
	b.add_theme_font_size_override(&"font_size", 10)
	b.pressed.connect(cb)
	parent.add_child(b)
