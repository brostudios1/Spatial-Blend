class_name UISpreadsheetPanel
extends Node3D

## SpatialBlend v2 — Blender 5.3 Spreadsheet Spatial Panel.
## Domain selector + scrollable tabular view of columns/rows from spreadsheet state.

signal command_requested(op: String, object_id: String, params: Dictionary)

const PANEL_ID: String = "spreadsheet"
const DOMAINS: Array[String] = ["POINT", "EDGE", "FACE", "CORNER", "CURVE", "INSTANCE", "LAYER"]
const DOMAIN_LABELS: Dictionary = {
	"POINT": "Vertex",
	"EDGE": "Edge",
	"FACE": "Face",
	"CORNER": "Corner",
	"CURVE": "Curve",
	"INSTANCE": "Instance",
	"LAYER": "Layer",
}
const ROW_LIMIT: int = 64
const ROW_ALT_A: Color = Color(0.09, 0.12, 0.19, 1.0)
const ROW_ALT_B: Color = Color(0.12, 0.16, 0.24, 1.0)
const HEADER_BG: Color = Color(0.16, 0.22, 0.32, 1.0)
const TEXT_COL: Color = Color(0.82, 0.90, 0.98)
const HEADER_COL: Color = Color(0.62, 0.86, 1.0)


var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _panel_id: String = PANEL_ID
var _active_object_id: String = ""
var _domain: String = "POINT"
var _columns: Array = []
var _rows: Array = []
var _total_rows: int = 0
var _domain_buttons: Dictionary = {}
var _header_bar: HBoxContainer = null
var _row_list: VBoxContainer = null
var _status_lbl: Label = null


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_router = router
	var panel := _window_mgr.create_panel(
		_panel_id,
		"Spreadsheet",
		Vector2(0.72, 0.46),
		Vector2i(1180, 720),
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
	_request_refresh()


func apply_spreadsheet_state(data: Dictionary) -> void:
	var cv: Variant = data.get("columns", [])
	_columns = cv if cv is Array else []
	var rv: Variant = data.get("rows", [])
	_rows = rv if rv is Array else []
	_total_rows = int(data.get("total_count", data.get("total_rows", data.get("row_count", _rows.size()))))
	if data.has("domain"):
		_domain = str(data.get("domain", _domain)).to_upper()
	_rebuild_table()
	_update_status()


func _request_refresh() -> void:
	command_requested.emit("get_spreadsheet_data", _active_object_id, {"domain": _domain, "limit": ROW_LIMIT})


func _set_domain(d: String) -> void:
	_domain = d
	for k in _domain_buttons.keys():
		var b: Button = _domain_buttons[k] as Button
		if b != null:
			b.button_pressed = (str(k) == d)
	_request_refresh()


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
	bar.name = "SpreadsheetToolbar"
	bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	bar.add_theme_constant_override(&"h_separation", 4)
	bar.add_theme_constant_override(&"v_separation", 4)
	vbox.add_child(bar)

	for d in DOMAINS:
		var b := Button.new()
		b.text = DOMAIN_LABELS.get(d, d)
		b.toggle_mode = true
		b.focus_mode = Control.FOCUS_NONE
		b.custom_minimum_size = Vector2(0, 28)
		b.add_theme_font_size_override(&"font_size", 11)
		b.button_pressed = (d == _domain)
		b.pressed.connect(func() -> void: _set_domain(d))
		_domain_buttons[d] = b
		bar.add_child(b)

	var refresh_b := _make_btn("Refresh", "file_refresh", func() -> void: _request_refresh())
	bar.add_child(refresh_b)

	_status_lbl = Label.new()
	_status_lbl.text = "Object: — | Domain: POINT | Showing 0 / 0 rows"
	_status_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_status_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	_status_lbl.add_theme_font_size_override(&"font_size", 12)
	_status_lbl.add_theme_color_override(&"font_color", Color(0.68, 0.92, 1.0))
	vbox.add_child(_status_lbl)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_AUTO
	vbox.add_child(scroll)

	var table := VBoxContainer.new()
	table.name = "SpreadsheetTable"
	table.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	table.add_theme_constant_override(&"separation", 0)
	scroll.add_child(table)

	_header_bar = HBoxContainer.new()
	_header_bar.name = "SpreadsheetHeader"
	_header_bar.add_theme_constant_override(&"separation", 0)
	table.add_child(_header_bar)

	_row_list = VBoxContainer.new()
	_row_list.name = "SpreadsheetRows"
	_row_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_row_list.add_theme_constant_override(&"separation", 0)
	table.add_child(_row_list)


func _rebuild_table() -> void:
	if _header_bar == null or _row_list == null:
		return
	for c in _header_bar.get_children():
		c.queue_free()
	for c in _row_list.get_children():
		c.queue_free()

	var col_count: int = maxi(1, _columns.size())
	var col_w: float = maxf(90.0, 900.0 / float(col_count))

	for i in range(col_count):
		var hname: String = str(_columns[i]) if i < _columns.size() else "col_%d" % i
		var hl := Label.new()
		hl.text = hname
		hl.custom_minimum_size = Vector2(col_w, 26)
		hl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		hl.add_theme_font_size_override(&"font_size", 12)
		hl.add_theme_color_override(&"font_color", HEADER_COL)
		hl.add_theme_stylebox_override(&"normal", _cell_style(HEADER_BG))
		_header_bar.add_child(hl)

	for ri in range(_rows.size()):
		var row_v: Variant = _rows[ri]
		var row: Array = row_v if row_v is Array else [row_v]
		var bg: Color = ROW_ALT_A if (ri % 2 == 0) else ROW_ALT_B
		var rbox := HBoxContainer.new()
		rbox.add_theme_constant_override(&"separation", 0)
		rbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		for ci in range(col_count):
			var cell := Label.new()
			cell.text = str(row[ci]) if ci < row.size() else ""
			cell.custom_minimum_size = Vector2(col_w, 24)
			cell.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			cell.add_theme_font_size_override(&"font_size", 12)
			cell.add_theme_color_override(&"font_color", Color(0.92, 0.95, 0.98))
			cell.add_theme_stylebox_override(&"normal", _cell_style(bg))
			rbox.add_child(cell)
		_row_list.add_child(rbox)


func _cell_style(bg: Color) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = bg
	sb.content_margin_left = 6.0
	sb.content_margin_right = 6.0
	sb.content_margin_top = 2.0
	sb.content_margin_bottom = 2.0
	return sb


func _update_status() -> void:
	if _status_lbl == null:
		return
	var oid: String = _active_object_id if not _active_object_id.is_empty() else "—"
	_status_lbl.text = "Object: %s | Domain: %s | Showing %d / %d rows" % [
		oid, _domain, _rows.size(), _total_rows
	]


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
