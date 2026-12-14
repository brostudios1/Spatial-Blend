class_name UIAssetBrowserPanel
extends Node3D

## SpatialBlend v2 — Blender 5.3 Asset Browser Spatial Panel.
## Toolbar ops + quick import/export formats + scrollable asset card grid.

signal command_requested(op: String, object_id: String, params: Dictionary)

const PANEL_ID: String = "asset_browser"
const GRID_COLUMNS: int = 4
const CARD_MIN: Vector2 = Vector2(240, 96)
const QUICK_FORMATS: Array = [
	["USD", "usd"], ["Alembic", "abc"], ["BVH", "bvh"],
	["SVG Curve", "svg_curves"], ["SVG GP", "svg_gp"], ["GP PDF", "pdf_gp"],
]
const TYPE_COLORS: Dictionary = {
	"OBJECT": Color(0.36, 0.72, 1.0),
	"MATERIAL": Color(1.0, 0.62, 0.32),
	"POSE": Color(0.72, 0.52, 1.0),
	"NODETREE": Color(0.42, 0.92, 0.62),
}
const CARD_BG: Color = Color(0.11, 0.15, 0.22, 1.0)
const TEXT_COL: Color = Color(0.84, 0.91, 0.98)


var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _panel_id: String = PANEL_ID
var _active_object_id: String = ""
var _search: LineEdit = null
var _grid: GridContainer = null
var _status_lbl: Label = null
var _assets: Array = []


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_router = router
	var panel := _window_mgr.create_panel(
		_panel_id,
		"Asset Browser",
		Vector2(0.70, 0.44),
		Vector2i(1100, 680),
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


func apply_asset_browser_state(data: Dictionary) -> void:
	var av: Variant = data.get("assets", data.get("items", []))
	_assets = av if av is Array else []
	_rebuild_grid()
	_update_status()


func _request_refresh() -> void:
	var q: String = _search.text.strip_edges() if _search != null else ""
	command_requested.emit("asset_browser_op", _active_object_id, {"action": "list_assets", "query": q})


func _emit_op(op: String, params: Dictionary = {}) -> void:
	command_requested.emit(op, _active_object_id, params)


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
	bar.name = "AssetBrowserToolbar"
	bar.add_theme_constant_override(&"separation", 4)
	vbox.add_child(bar)

	_search = LineEdit.new()
	_search.placeholder_text = "Search assets..."
	_search.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_search.custom_minimum_size = Vector2(180, 28)
	_search.add_theme_font_size_override(&"font_size", 12)
	_search.text_submitted.connect(func(_t: String) -> void: _request_refresh())
	bar.add_child(_search)

	bar.add_child(_make_btn("Refresh", "file_refresh", func() -> void: _request_refresh()))
	bar.add_child(_make_btn("Mark Asset", "add", func() -> void:
		_emit_op("asset_browser_op", {"action": "mark_asset", "object_id": _active_object_id})
	))
	bar.add_child(_make_btn("Clear Asset", "x", func() -> void:
		_emit_op("asset_browser_op", {"action": "clear_asset", "object_id": _active_object_id})
	))
	bar.add_child(_make_btn("Purge Orphans", "trash", func() -> void:
		_emit_op("blend_data_ops", {"action": "purge_orphans"})
	))
	bar.add_child(_make_btn("Pack All", "disk_drive", func() -> void:
		_emit_op("blend_data_ops", {"action": "pack_resources"})
	))

	_status_lbl = Label.new()
	_status_lbl.text = "Object: — | 0 assets"
	_status_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_status_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_status_lbl.add_theme_font_size_override(&"font_size", 12)
	_status_lbl.add_theme_color_override(&"font_color", Color(0.55, 0.88, 1.0))
	bar.add_child(_status_lbl)

	var close_b := _make_btn("", "x", func() -> void:
		if _window_mgr != null:
			_window_mgr.set_panel_visible(_panel_id, false)
	)
	close_b.tooltip_text = "Close Asset Browser"
	close_b.custom_minimum_size = Vector2(30, 28)
	bar.add_child(close_b)

	var fmt_bar := HBoxContainer.new()
	fmt_bar.name = "AssetBrowserFormats"
	fmt_bar.add_theme_constant_override(&"separation", 4)
	vbox.add_child(fmt_bar)
	for fmt_pair in QUICK_FORMATS:
		var flbl: String = str(fmt_pair[0])
		var fid: String = str(fmt_pair[1])
		fmt_bar.add_child(_make_btn("Export " + flbl, "export", func() -> void:
			_emit_op("import_export_ext", {"direction": "export", "format": fid, "filepath": "export_scene." + fid})
		))
	fmt_bar.add_child(_make_btn("Link/Append", "file_blend", func() -> void:
		_emit_op("library_link_append", {"action": "reload_libraries"})
	))

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	vbox.add_child(scroll)

	_grid = GridContainer.new()
	_grid.name = "AssetBrowserGrid"
	_grid.columns = GRID_COLUMNS
	_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_grid.add_theme_constant_override(&"h_separation", 6)
	_grid.add_theme_constant_override(&"v_separation", 6)
	scroll.add_child(_grid)


func _rebuild_grid() -> void:
	if _grid == null:
		return
	for c in _grid.get_children():
		c.queue_free()
	for a in _assets:
		var d: Dictionary = a if a is Dictionary else {"name": str(a)}
		_grid.add_child(_make_card(d))


func _make_card(d: Dictionary) -> PanelContainer:
	var name_s: String = str(d.get("name", d.get("id", "asset")))
	var type_s: String = str(d.get("type", d.get("asset_type", "OBJECT"))).to_upper()
	var aid: String = str(d.get("id", name_s))

	var card := PanelContainer.new()
	card.custom_minimum_size = CARD_MIN
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var sb := StyleBoxFlat.new()
	sb.bg_color = CARD_BG
	sb.set_corner_radius_all(4)
	sb.content_margin_left = 8.0
	sb.content_margin_right = 8.0
	sb.content_margin_top = 6.0
	sb.content_margin_bottom = 6.0
	card.add_theme_stylebox_override(&"panel", sb)

	var col := VBoxContainer.new()
	col.add_theme_constant_override(&"separation", 4)
	card.add_child(col)

	var name_lbl := Label.new()
	name_lbl.text = name_s
	name_lbl.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	name_lbl.add_theme_font_size_override(&"font_size", 13)
	name_lbl.add_theme_color_override(&"font_color", TEXT_COL)
	col.add_child(name_lbl)

	var badge := Label.new()
	badge.text = type_s
	badge.add_theme_font_size_override(&"font_size", 10)
	badge.add_theme_color_override(&"font_color", TYPE_COLORS.get(type_s, Color(0.7, 0.7, 0.7)))
	col.add_child(badge)

	var spawn_b := _make_btn("Spawn", "add", func() -> void:
		_emit_op("asset_browser_op", {"action": "spawn_asset", "asset_name": aid, "asset_type": type_s})
	)
	spawn_b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	col.add_child(spawn_b)
	return card


func _update_status() -> void:
	if _status_lbl == null:
		return
	var oid: String = _active_object_id if not _active_object_id.is_empty() else "—"
	_status_lbl.text = "Object: %s | %d assets" % [oid, _assets.size()]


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
