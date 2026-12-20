class_name UIImageEditorPanel
extends Node3D

## SpatialBlend v2 — Blender 5.3 Image Editor Spatial Panel.
## Image selector + ops toolbar + live RGB histogram / luma waveform scope canvas.

signal command_requested(op: String, object_id: String, params: Dictionary)

const PANEL_ID: String = "image_editor"
const COLORSPACES: Array[String] = ["sRGB", "Non-Color", "Linear Rec.709", "AgX Base sRGB"]
const SCOPE_BG: Color = Color(0.05, 0.07, 0.11, 1.0)
const SCOPE_GRID: Color = Color(0.18, 0.24, 0.34, 1.0)
const HIST_R: Color = Color(1.0, 0.32, 0.32, 0.85)
const HIST_G: Color = Color(0.36, 1.0, 0.42, 0.85)
const HIST_B: Color = Color(0.42, 0.56, 1.0, 0.85)
const WAVE_COL: Color = Color(0.95, 0.98, 1.0, 0.9)


class ScopeCanvas:
	extends Control

	var hist_r: PackedFloat32Array = PackedFloat32Array()
	var hist_g: PackedFloat32Array = PackedFloat32Array()
	var hist_b: PackedFloat32Array = PackedFloat32Array()
	var waveform: PackedFloat32Array = PackedFloat32Array()

	func apply(data: Dictionary) -> void:
		var hist_v: Variant = data.get("histogram", {})
		var hist_d: Dictionary = hist_v as Dictionary if hist_v is Dictionary else {}
		hist_r = _to_f32(data.get("hist_r", hist_d.get("r", [])))
		hist_g = _to_f32(data.get("hist_g", hist_d.get("g", [])))
		hist_b = _to_f32(data.get("hist_b", hist_d.get("b", [])))
		waveform = _to_f32(data.get("waveform", []))
		queue_redraw()

	func _to_f32(v: Variant) -> PackedFloat32Array:
		var out := PackedFloat32Array()
		if v is Array:
			for e in (v as Array):
				out.append(float(e))
		elif v is PackedFloat32Array:
			out = v
		return out

	func _draw() -> void:
		var sz: Vector2 = size
		if sz.x < 4.0 or sz.y < 4.0:
			return
		draw_rect(Rect2(Vector2.ZERO, sz), SCOPE_BG, true)
		for i in range(1, 4):
			var gx: float = sz.x * float(i) / 4.0
			var gy: float = sz.y * float(i) / 4.0
			draw_line(Vector2(gx, 0.0), Vector2(gx, sz.y), SCOPE_GRID, 1.0)
			draw_line(Vector2(0.0, gy), Vector2(sz.x, gy), SCOPE_GRID, 1.0)
		var hist_h: float = sz.y * 0.55
		_draw_hist(hist_r, HIST_R, hist_h)
		_draw_hist(hist_g, HIST_G, hist_h)
		_draw_hist(hist_b, HIST_B, hist_h)
		_draw_waveform(Rect2(0.0, hist_h + 2.0, sz.x, sz.y - hist_h - 2.0))

	func _draw_hist(bins: PackedFloat32Array, col: Color, h: float) -> void:
		var n: int = bins.size()
		if n < 2:
			return
		var peak: float = 0.0001
		for b in bins:
			peak = maxf(peak, b)
		var bw: float = size.x / float(n)
		for i in range(n):
			var v: float = clampf(bins[i] / peak, 0.0, 1.0)
			var bh: float = v * h
			draw_rect(Rect2(float(i) * bw, h - bh, maxf(1.0, bw - 0.5), bh), col, true)

	func _draw_waveform(r: Rect2) -> void:
		var n: int = waveform.size()
		if n < 2:
			return
		var pts := PackedVector2Array()
		for i in range(n):
			var x: float = r.position.x + r.size.x * float(i) / float(n - 1)
			var y: float = r.position.y + r.size.y * (1.0 - clampf(waveform[i], 0.0, 1.0))
			pts.append(Vector2(x, y))
		draw_polyline(pts, WAVE_COL, 1.5, true)


var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _panel_id: String = PANEL_ID
var _active_object_id: String = ""
var _image_name: String = ""
var _colorspace: String = "sRGB"


func get_active_image_name() -> String:
	return _image_name


func get_active_colorspace() -> String:
	return _colorspace
var _image_selector: OptionButton = null
var _colorspace_selector: OptionButton = null
var _scope_canvas: ScopeCanvas = null
var _status_lbl: Label = null


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_router = router
	var panel := _window_mgr.create_panel(
		_panel_id,
		"Image Editor",
		Vector2(0.68, 0.44),
		Vector2i(1080, 680),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


func set_active_object(oid: String) -> void:
	_active_object_id = oid
	_update_status()


func open_panel(cam_xf: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p := _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	var fwd: Vector3 = -cam_xf.basis.z
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
	p.global_position = cam_xf.origin + fwd * 0.92 + Vector3(0.0, 0.04, 0.0)
	p.look_at(cam_xf.origin, Vector3.UP)
	p.rotate_object_local(Vector3.UP, PI)
	p.is_pinned = true
	_window_mgr.set_panel_visible(_panel_id, true)
	_window_mgr.bring_panel_to_front(_panel_id)
	_emit_op("list")


func apply_image_state(data: Dictionary) -> void:
	var imgs_v: Variant = data.get("images", [])
	if imgs_v is Array and _image_selector != null:
		_image_selector.clear()
		for it in (imgs_v as Array):
			var nm: String = str(it.get("name", it)) if it is Dictionary else str(it)
			_image_selector.add_item(nm)
	if data.has("image_name") or data.has("image"):
		_image_name = str(data.get("image_name", data.get("image", _image_name)))
	if data.has("colorspace"):
		_colorspace = str(data.get("colorspace", _colorspace))
	_sync_selectors()
	if _scope_canvas != null:
		_scope_canvas.apply(data)
	_update_status()


func _emit_op(action: String, extra: Dictionary = {}) -> void:
	var params: Dictionary = {"action": action, "image_name": _image_name, "colorspace": _colorspace}
	for k in extra.keys():
		params[k] = extra[k]
	command_requested.emit("image_editor_op", _active_object_id, params)


func _sync_selectors() -> void:
	if _image_selector != null and not _image_name.is_empty():
		for i in range(_image_selector.item_count):
			if _image_selector.get_item_text(i) == _image_name:
				_image_selector.select(i)
				break
	if _colorspace_selector != null:
		var idx: int = COLORSPACES.find(_colorspace)
		if idx >= 0:
			_colorspace_selector.select(idx)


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

	var bar := HFlowContainer.new()
	bar.name = "ImageEditorToolbar"
	bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bar.add_theme_constant_override(&"h_separation", 4)
	bar.add_theme_constant_override(&"v_separation", 4)
	vbox.add_child(bar)

	_image_selector = OptionButton.new()
	_image_selector.focus_mode = Control.FOCUS_NONE
	_image_selector.custom_minimum_size = Vector2(130, 28)
	_image_selector.add_theme_font_size_override(&"font_size", 11)
	_image_selector.item_selected.connect(func(i: int) -> void:
		_image_name = _image_selector.get_item_text(i)
		_emit_op("compute_scopes")
	)
	bar.add_child(_image_selector)

	bar.add_child(_make_btn("New", "add", func() -> void: _emit_op("create", {"name": "SB_Image", "width": 512, "height": 512})))
	bar.add_child(_make_btn("Flip", "image", func() -> void: _emit_op("flip")))
	bar.add_child(_make_btn("Invert", "image", func() -> void: _emit_op("invert")))
	bar.add_child(_make_btn("Pack", "disk_drive", func() -> void: _emit_op("pack")))
	bar.add_child(_make_btn("Reload", "file_refresh", func() -> void: _emit_op("reload")))
	bar.add_child(_make_btn("Scopes", "render_result", func() -> void: _emit_op("compute_scopes")))

	_colorspace_selector = OptionButton.new()
	_colorspace_selector.focus_mode = Control.FOCUS_NONE
	_colorspace_selector.custom_minimum_size = Vector2(120, 28)
	_colorspace_selector.add_theme_font_size_override(&"font_size", 11)
	for cs in COLORSPACES:
		_colorspace_selector.add_item(cs)
	_colorspace_selector.select(0)
	_colorspace_selector.item_selected.connect(func(i: int) -> void:
		_colorspace = COLORSPACES[i]
		_emit_op("set_colorspace", {"colorspace": _colorspace})
	)
	bar.add_child(_colorspace_selector)

	_status_lbl = Label.new()
	_status_lbl.text = "Image: — | sRGB"
	_status_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_status_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	_status_lbl.add_theme_font_size_override(&"font_size", 12)
	_status_lbl.add_theme_color_override(&"font_color", Color(0.68, 0.92, 1.0))
	vbox.add_child(_status_lbl)

	_scope_canvas = ScopeCanvas.new()
	_scope_canvas.name = "ScopeCanvas"
	_scope_canvas.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_scope_canvas.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_scope_canvas.custom_minimum_size = Vector2(0, 320)
	vbox.add_child(_scope_canvas)


func _update_status() -> void:
	if _status_lbl == null:
		return
	var img: String = _image_name if not _image_name.is_empty() else "—"
	_status_lbl.text = "Image: %s | %s" % [img, _colorspace]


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
