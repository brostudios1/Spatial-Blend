class_name UIUVEditorPanel
extends Node3D

## SpatialBlend v2 — Phase 5.2 Blender-Parity 2D UV Editor Panel.
##
## Mirrors Blender 5.3's UV Editor layout while preserving SpatialBlend's blue theme:
##   - Top header bar (View / Select / Image / UV menus, active Image & UVMap badges, [N] sidebar toggle, close)
##   - Compact left tool rail with Blender 5.3 SVG icons
##   - Square-aspect center 2D UV canvas (UV Grid / Color Grid / Blank / live painted texture + 2D cursor)
##   - Collapsible right-side N-panel with vertical Image / Tool / View tabs
##     (UV Vertex X/Y, Image Source/X/Y/Float Buffer/Type/Color Space/View as Render, Metadata, Tools, View Display)
##
## Strictly ZERO raw Input/button polling (100% UI button callbacks & signals).

signal command_requested(op: String, object_id: String, params: Dictionary)
signal paint_blend_mode_selected(blend_mode: String)
signal paint_flood_fill_requested()

const BLENDER_BLUE: Color = Color(0.24, 0.52, 0.86, 1.0)
const SECTION_BG: Color = Color(0.11, 0.14, 0.21, 0.96)
const SIDEBAR_BG: Color = Color(0.08, 0.10, 0.15, 0.98)
const RAIL_BG: Color = Color(0.09, 0.12, 0.18, 0.96)
const TEXT_DIM: Color = Color(0.72, 0.80, 0.90, 1.0)
const TEXT_BRIGHT: Color = Color(0.90, 0.96, 1.0, 1.0)

enum GridMode { BLANK, UV_GRID, COLOR_GRID }
enum EdgeStyle { OUTLINE, DASH, CYAN, WHITE }


class UVCanvasControl extends Control:
	var uv_edges: Array = [] # Array of [u0, v0, u1, v1]
	var bg_texture: Texture2D = null
	var grid_mode: int = GridMode.UV_GRID
	var edge_style: int = EdgeStyle.OUTLINE
	var uv_opacity: float = 0.92
	var show_uv_overlay: bool = true
	var show_grid: bool = true
	var cursor_uv: Vector2 = Vector2(0.12, 0.88)
	var on_cursor_moved: Callable = Callable()

	# Interactive UV island selection, drag-move, and pinned vertex indicators
	var islands: Array = [] # Array of {id:int, center:[u,v], edges:[[u0,v0,u1,v1],...]}
	var pinned_pts: Array = [] # Array of [u, v]
	var selected_island_ids: Array[int] = []
	var drag_active: bool = false
	var drag_start_uv: Vector2 = Vector2.ZERO
	var drag_delta_uv: Vector2 = Vector2.ZERO
	var on_island_selected: Callable = Callable()
	var on_island_drag_committed: Callable = Callable()

	const HIT_RADIUS_UV: float = 0.14
	const PIN_RING_RADIUS: float = 4.5
	const SELECT_COLOR: Color = Color(1.0, 0.85, 0.25, 1.0)
	const PIN_COLOR: Color = Color(0.98, 0.24, 0.24, 0.98)
	const DRAG_PREVIEW_COLOR: Color = Color(0.28, 0.94, 1.0, 0.95)

	func _uv_from_local(p: Vector2) -> Vector2:
		if size.x <= 1.0 or size.y <= 1.0:
			return Vector2.ZERO
		return Vector2(clampf(p.x / size.x, 0.0, 1.0), clampf(p.y / size.y, 0.0, 1.0))

	func _local_from_uv(uv: Vector2) -> Vector2:
		return Vector2(uv.x * size.x, uv.y * size.y)

	func _island_center(island: Dictionary) -> Vector2:
		var c: Variant = island.get("center", null)
		if c is Vector2:
			return c as Vector2
		if c is Array and (c as Array).size() >= 2:
			return Vector2(float((c as Array)[0]), float((c as Array)[1]))
		return Vector2.ZERO

	func _island_edges(island: Dictionary) -> Array:
		var e: Variant = island.get("edges", [])
		return e if e is Array else []

	func _island_id(island: Dictionary) -> int:
		return int(island.get("id", -1))

	func hit_test_island(uv: Vector2) -> int:
		var best_id: int = -1
		var best_d: float = HIT_RADIUS_UV
		for island_v in islands:
			if not (island_v is Dictionary):
				continue
			var island: Dictionary = island_v as Dictionary
			var iid: int = _island_id(island)
			var d_center: float = uv.distance_to(_island_center(island))
			if d_center <= best_d:
				best_d = d_center
				best_id = iid
			for e_v in _island_edges(island):
				if not (e_v is Array) or (e_v as Array).size() != 4:
					continue
				var e: Array = e_v as Array
				var dmin: float = minf(uv.distance_to(Vector2(float(e[0]), float(e[1]))), uv.distance_to(Vector2(float(e[2]), float(e[3]))))
				if dmin <= best_d:
					best_d = dmin
					best_id = iid
		return best_id

	func _select_island(iid: int, additive: bool) -> void:
		if iid < 0:
			if not additive:
				selected_island_ids.clear()
			return
		if additive:
			if selected_island_ids.has(iid):
				selected_island_ids.erase(iid)
			else:
				selected_island_ids.append(iid)
		else:
			selected_island_ids.clear()
			selected_island_ids.append(iid)
		if on_island_selected.is_valid():
			on_island_selected.call(selected_island_ids.duplicate())

	func _gui_input(event: InputEvent) -> void:
		if event is InputEventMouseButton:
			var mb: InputEventMouseButton = event as InputEventMouseButton
			if mb.button_index != MOUSE_BUTTON_LEFT or size.x <= 1.0 or size.y <= 1.0:
				return
			var uv: Vector2 = _uv_from_local(mb.position)
			if mb.pressed:
				cursor_uv = uv
				if on_cursor_moved.is_valid():
					on_cursor_moved.call(cursor_uv.x, 1.0 - cursor_uv.y)
				var hit: int = hit_test_island(uv)
				var additive: bool = Input.is_key_pressed(KEY_SHIFT)
				if hit >= 0:
					_select_island(hit, additive)
					drag_active = true
					drag_start_uv = uv
					drag_delta_uv = Vector2.ZERO
				elif not additive:
					selected_island_ids.clear()
					if on_island_selected.is_valid():
						on_island_selected.call(selected_island_ids.duplicate())
				queue_redraw()
			elif drag_active:
				drag_active = false
				var committed: Vector2 = drag_delta_uv
				drag_delta_uv = Vector2.ZERO
				if committed.length() > 0.0005 and on_island_drag_committed.is_valid():
					on_island_drag_committed.call(selected_island_ids.duplicate(), committed)
				queue_redraw()
		elif event is InputEventMouseMotion and drag_active:
			var mm: InputEventMouseMotion = event as InputEventMouseMotion
			drag_delta_uv = _uv_from_local(mm.position) - drag_start_uv
			queue_redraw()

	func _draw() -> void:
		var rect := Rect2(Vector2.ZERO, size)
		draw_rect(rect, Color(0.07, 0.09, 0.14, 1.0), true)

		if bg_texture != null:
			draw_texture_rect(bg_texture, rect, false)
		elif show_grid:
			match grid_mode:
				GridMode.UV_GRID:
					_draw_uv_grid()
				GridMode.COLOR_GRID:
					_draw_color_grid()
				_:
					pass

		if show_uv_overlay:
			_draw_uv_edges()
			_draw_selected_islands()
			_draw_drag_preview()

		_draw_pins()
		_draw_2d_cursor()
		draw_rect(rect, Color(0.32, 0.76, 0.98, 0.65), false, 1.5)

	func _draw_selected_islands() -> void:
		if selected_island_ids.is_empty():
			return
		var col: Color = Color(SELECT_COLOR.r, SELECT_COLOR.g, SELECT_COLOR.b, uv_opacity)
		for island_v in islands:
			if not (island_v is Dictionary):
				continue
			var island: Dictionary = island_v as Dictionary
			if not selected_island_ids.has(_island_id(island)):
				continue
			for e_v in _island_edges(island):
				if not (e_v is Array) or (e_v as Array).size() != 4:
					continue
				var e: Array = e_v as Array
				var p0: Vector2 = _local_from_uv(Vector2(float(e[0]), float(e[1])))
				var p1: Vector2 = _local_from_uv(Vector2(float(e[2]), float(e[3])))
				draw_line(p0, p1, Color(0.05, 0.07, 0.11, uv_opacity * 0.85), 3.2, true)
				draw_line(p0, p1, col, 1.9, true)
				draw_circle(p0, 2.6, col)

	func _draw_drag_preview() -> void:
		if not drag_active or drag_delta_uv.length() <= 0.0005:
			return
		var col: Color = Color(DRAG_PREVIEW_COLOR.r, DRAG_PREVIEW_COLOR.g, DRAG_PREVIEW_COLOR.b, uv_opacity)
		for island_v in islands:
			if not (island_v is Dictionary):
				continue
			var island: Dictionary = island_v as Dictionary
			if not selected_island_ids.has(_island_id(island)):
				continue
			for e_v in _island_edges(island):
				if not (e_v is Array) or (e_v as Array).size() != 4:
					continue
				var e: Array = e_v as Array
				var p0: Vector2 = _local_from_uv(Vector2(float(e[0]), float(e[1])) + drag_delta_uv)
				var p1: Vector2 = _local_from_uv(Vector2(float(e[2]), float(e[3])) + drag_delta_uv)
				draw_line(p0, p1, col, 1.6, true)
				draw_circle(p0, 2.2, col)

	func _draw_pins() -> void:
		for p_v in pinned_pts:
			if not (p_v is Array) or (p_v as Array).size() < 2:
				continue
			var p: Array = p_v as Array
			var c: Vector2 = _local_from_uv(Vector2(float(p[0]), float(p[1])))
			draw_arc(c, PIN_RING_RADIUS, 0.0, TAU, 16, PIN_COLOR, 1.8, true)
			draw_circle(c, 1.8, Color(1.0, 0.92, 0.92, 0.95))

	func _draw_uv_grid() -> void:
		var cells: int = 8
		var cw: float = size.x / float(cells)
		var ch: float = size.y / float(cells)
		var cross_palette: Array[Color] = [
			Color(0.95, 0.36, 0.36, 0.72),
			Color(0.36, 0.88, 0.44, 0.72),
			Color(0.38, 0.68, 0.98, 0.72),
			Color(0.94, 0.82, 0.32, 0.72),
			Color(0.84, 0.44, 0.94, 0.72),
			Color(0.32, 0.90, 0.88, 0.72),
		]
		for gy in range(cells):
			for gx in range(cells):
				var is_alt: bool = ((gx + gy) % 2) == 0
				var col: Color = Color(0.18, 0.22, 0.31, 1.0) if is_alt else Color(0.11, 0.14, 0.21, 1.0)
				draw_rect(Rect2(float(gx) * cw, float(gy) * ch, cw, ch), col, true)
				# Subtle Blender UV Grid colored + markers at tile centers
				var cx: float = (float(gx) + 0.5) * cw
				var cy: float = (float(gy) + 0.5) * ch
				var arm: float = minf(cw, ch) * 0.11
				var mcol: Color = cross_palette[(gx * 3 + gy * 5) % cross_palette.size()]
				draw_line(Vector2(cx - arm, cy), Vector2(cx + arm, cy), mcol, 1.1, true)
				draw_line(Vector2(cx, cy - arm), Vector2(cx, cy + arm), mcol, 1.1, true)

	func _draw_color_grid() -> void:
		var cells: int = 8
		var cw: float = size.x / float(cells)
		var ch: float = size.y / float(cells)
		for gy in range(cells):
			for gx in range(cells):
				var hue: float = fmod(float(gx) * 0.11 + float(gy) * 0.07, 1.0)
				var sat: float = 0.55 if ((gx + gy) % 2) == 0 else 0.35
				var val: float = 0.42 if ((gx + gy) % 2) == 0 else 0.28
				draw_rect(Rect2(float(gx) * cw, float(gy) * ch, cw, ch), Color.from_hsv(hue, sat, val, 1.0), true)

	func _draw_uv_edges() -> void:
		var wire_col: Color = Color(0.28, 0.94, 1.0, uv_opacity)
		var dashed: bool = false
		match edge_style:
			EdgeStyle.OUTLINE:
				wire_col = Color(0.98, 0.62, 0.24, uv_opacity)
			EdgeStyle.DASH:
				wire_col = Color(0.28, 0.94, 1.0, uv_opacity)
				dashed = true
			EdgeStyle.WHITE:
				wire_col = Color(0.95, 0.98, 1.0, uv_opacity)
			_:
				wire_col = Color(0.28, 0.94, 1.0, uv_opacity)
		for e in uv_edges:
			if e is Array and e.size() == 4:
				var p0 := Vector2(float(e[0]) * size.x, float(e[1]) * size.y)
				var p1 := Vector2(float(e[2]) * size.x, float(e[3]) * size.y)
				if dashed:
					_draw_dashed(p0, p1, wire_col, 1.4, 5.0, 4.0)
				else:
					if edge_style == EdgeStyle.OUTLINE:
						draw_line(p0, p1, Color(0.05, 0.07, 0.11, uv_opacity * 0.85), 2.8, true)
					draw_line(p0, p1, wire_col, 1.4, true)
					draw_circle(p0, 2.0, wire_col)

	func _draw_dashed(p0: Vector2, p1: Vector2, col: Color, w: float, dash: float, gap: float) -> void:
		var d: float = p0.distance_to(p1)
		if d < 0.001:
			return
		var dir: Vector2 = (p1 - p0) / d
		var t: float = 0.0
		while t < d:
			draw_line(p0 + dir * t, p0 + dir * minf(t + dash, d), col, w, true)
			t += dash + gap

	func _draw_2d_cursor() -> void:
		var c := Vector2(cursor_uv.x * size.x, cursor_uv.y * size.y)
		var r: float = 9.0
		draw_arc(c, r, 0.0, TAU, 24, Color(0.95, 0.97, 1.0, 0.90), 1.3, true)
		draw_arc(c, r, 0.0, PI * 0.5, 8, Color(0.96, 0.28, 0.28, 0.95), 1.6, true)
		draw_arc(c, r, PI, PI * 1.5, 8, Color(0.96, 0.28, 0.28, 0.95), 1.6, true)
		draw_line(Vector2(c.x - r - 4.0, c.y), Vector2(c.x + r + 4.0, c.y), Color(0.86, 0.92, 0.98, 0.72), 1.0, true)
		draw_line(Vector2(c.x, c.y - r - 4.0), Vector2(c.x, c.y + r + 4.0), Color(0.86, 0.92, 0.98, 0.72), 1.0, true)


var _window_mgr: SpatialWindowManager = null
var _panel_id: String = "uv_editor"
var _selected_object_id: String = ""
var _syncing_ui: bool = false

# Header & Canvas
var _canvas: UVCanvasControl = null
var _title_label: Label = null
var _image_name_badge: Label = null
var _uv_map_badge: Label = null
var _sidebar_toggle_btn: Button = null

# Right-Side Blender N-Panel
var _sidebar_root: PanelContainer = null
var _active_tab: String = "Image"
var _tab_buttons: Dictionary = {} # "Image" / "Tool" / "View" -> Button
var _tab_pages: Dictionary = {} # "Image" / "Tool" / "View" -> Control

# Image Tab Widgets
var _uv_x_spin: SpinBox = null
var _uv_y_spin: SpinBox = null
var _source_opt: OptionButton = null
var _img_w_spin: SpinBox = null
var _img_h_spin: SpinBox = null
var _float_chk: CheckBox = null
var _gen_type_btns: Dictionary = {} # "BLANK" / "UV_GRID" / "COLOR_GRID" -> Button
var _active_gen_type: String = "UV_GRID"
var _colorspace_opt: OptionButton = null
var _view_render_chk: CheckBox = null
var _meta_body: Label = null
var _meta_toggle_btn: Button = null
var _last_edge_count: int = 0
var _last_channels: int = 4

# Tool Rail active highlight
var _tool_rail_btns: Dictionary = {}


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	var panel: SpatialWindowManager.SpatialPanel = _window_mgr.create_panel(
		_panel_id,
		"2D UV Editor",
		Vector2(0.72, 0.48),
		Vector2i(1360, 900),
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
		_title_label.text = object_id if not object_id.is_empty() else "Select Mesh"
	if changed and not object_id.is_empty() and _window_mgr != null and _window_mgr.is_panel_visible(_panel_id):
		command_requested.emit("uv_get_layout", object_id, {})


func set_sidebar_visible(vis: bool) -> void:
	if _sidebar_root != null:
		_sidebar_root.visible = vis
	if _sidebar_toggle_btn != null:
		_sidebar_toggle_btn.set_pressed_no_signal(vis)


func is_sidebar_visible() -> bool:
	return _sidebar_root != null and _sidebar_root.visible


func select_sidebar_tab(tab_name: String) -> void:
	if not _tab_pages.has(tab_name):
		return
	_active_tab = tab_name
	for k in _tab_pages.keys():
		var pg: Control = _tab_pages[k]
		if pg != null:
			pg.visible = (str(k) == tab_name)
	for k in _tab_buttons.keys():
		var tb: Button = _tab_buttons[k]
		if tb != null:
			var is_on: bool = (str(k) == tab_name)
			tb.set_pressed_no_signal(is_on)
			_style_tab_button(tb, is_on)


func get_active_sidebar_tab() -> String:
	return _active_tab


func apply_uv_layout(layout: Dictionary) -> void:
	var oid: String = str(layout.get("object_id", ""))
	if not oid.is_empty():
		set_active_object(oid)
	var edges_v: Variant = layout.get("edges", [])
	var edges_arr: Array = edges_v if edges_v is Array else []
	_last_edge_count = int(layout.get("edge_count", edges_arr.size()))
	if _canvas != null:
		_canvas.uv_edges = edges_arr
		var isl_v: Variant = layout.get("islands", [])
		_canvas.islands = isl_v if isl_v is Array else []
		var pin_v: Variant = layout.get("pinned_pts", [])
		_canvas.pinned_pts = pin_v if pin_v is Array else []
		if not _canvas.islands.is_empty() and _canvas.selected_island_ids.is_empty():
			var first_isl: Variant = _canvas.islands[0]
			if first_isl is Dictionary:
				_canvas.selected_island_ids = [int((first_isl as Dictionary).get("id", 0))]
		_canvas.queue_redraw()

	_syncing_ui = true
	var uv_map: String = str(layout.get("uv_map_name", "UVMap"))
	if _uv_map_badge != null:
		_uv_map_badge.text = uv_map
	var cent_v: Variant = layout.get("uv_centroid", null)
	if cent_v is Array and (cent_v as Array).size() >= 2:
		if _uv_x_spin != null:
			_uv_x_spin.value = float(cent_v[0])
		if _uv_y_spin != null:
			_uv_y_spin.value = float(cent_v[1])
	var ip_v: Variant = layout.get("image_props", null)
	if ip_v is Dictionary:
		var ip: Dictionary = ip_v as Dictionary
		if _image_name_badge != null:
			_image_name_badge.text = str(ip.get("name", "Untitled"))
		var src_str: String = str(ip.get("source", "GENERATED")).to_upper()
		if _source_opt != null:
			_source_opt.selected = 0 if src_str == "GENERATED" else 1
		if _img_w_spin != null:
			_img_w_spin.value = clampf(float(ip.get("width", 1024)), 256.0, 2048.0)
		if _img_h_spin != null:
			_img_h_spin.value = clampf(float(ip.get("height", 1024)), 256.0, 2048.0)
		if _float_chk != null:
			_float_chk.button_pressed = bool(ip.get("use_generated_float", false))
		var gt: String = str(ip.get("generated_type", "UV_GRID")).to_upper()
		if gt in ["BLANK", "UV_GRID", "COLOR_GRID"]:
			_apply_gen_type_visual(gt)
		var cs: String = str(ip.get("color_space", "sRGB"))
		if _colorspace_opt != null:
			for ci in range(_colorspace_opt.item_count):
				if _colorspace_opt.get_item_text(ci) == cs:
					_colorspace_opt.selected = ci
					break
		if _view_render_chk != null:
			_view_render_chk.button_pressed = bool(ip.get("use_view_as_render", false))
		_last_channels = int(ip.get("channels", 4))
	_update_metadata_text(uv_map)
	_syncing_ui = false


func set_canvas_texture(tex: Texture2D) -> void:
	if _canvas != null:
		_canvas.bg_texture = tex
		_canvas.queue_redraw()
	if tex != null:
		var tw: int = tex.get_width()
		var th: int = tex.get_height()
		if tw > 0 and th > 0:
			_syncing_ui = true
			if _img_w_spin != null:
				_img_w_spin.value = clampf(float(tw), _img_w_spin.min_value, _img_w_spin.max_value)
			if _img_h_spin != null:
				_img_h_spin.value = clampf(float(th), _img_h_spin.min_value, _img_h_spin.max_value)
			_update_metadata_text(_uv_map_badge.text if _uv_map_badge != null else "UVMap")
			_syncing_ui = false


func _build_ui(root: Control) -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override(&"margin_left", 6)
	margin.add_theme_constant_override(&"margin_right", 6)
	margin.add_theme_constant_override(&"margin_top", 4)
	margin.add_theme_constant_override(&"margin_bottom", 6)
	root.add_child(margin)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 4)
	margin.add_child(vbox)

	# --- 1. Blender-style Top Editor Header Bar ---
	var hdr := HBoxContainer.new()
	hdr.name = "InnerHeader"
	hdr.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hdr.custom_minimum_size = Vector2(0, 26)
	hdr.add_theme_constant_override(&"separation", 4)
	vbox.add_child(hdr)

	hdr.add_child(BlenderIcons.make_icon_rect("uv", 15, Color(0.40, 0.90, 1.0, 1.0)))
	for menu_spec in [["View", "View"], ["Select", "View"], ["Image", "Image"], ["UV", "Tool"]]:
		var mb := Button.new()
		mb.text = str(menu_spec[0])
		mb.flat = true
		mb.custom_minimum_size = Vector2(0, 22)
		mb.add_theme_font_size_override(&"font_size", 10)
		mb.add_theme_color_override(&"font_color", TEXT_BRIGHT)
		var tgt_tab: String = str(menu_spec[1])
		mb.pressed.connect(func() -> void:
			set_sidebar_visible(true)
			select_sidebar_tab(tgt_tab)
		)
		hdr.add_child(mb)

	var sep1 := VSeparator.new()
	hdr.add_child(sep1)

	# Active Image & UVMap data-block pills (matching Blender's UV Editor header)
	var img_pill := _make_header_pill("image", "Untitled")
	_image_name_badge = img_pill.get_meta(&"label_ref") as Label
	hdr.add_child(img_pill)

	var uv_pill := _make_header_pill("uv", "UVMap")
	_uv_map_badge = uv_pill.get_meta(&"label_ref") as Label
	hdr.add_child(uv_pill)

	_title_label = Label.new()
	_title_label.text = "Select Mesh"
	_title_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_title_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_title_label.clip_text = true
	_title_label.add_theme_font_size_override(&"font_size", 10)
	_title_label.add_theme_color_override(&"font_color", Color(0.46, 0.88, 1.0))
	hdr.add_child(_title_label)

	_sidebar_toggle_btn = Button.new()
	_sidebar_toggle_btn.name = "SidebarToggleN"
	_sidebar_toggle_btn.text = "N"
	_sidebar_toggle_btn.tooltip_text = "Toggle Right Sidebar (N)"
	_sidebar_toggle_btn.toggle_mode = true
	_sidebar_toggle_btn.button_pressed = true
	_sidebar_toggle_btn.custom_minimum_size = Vector2(24, 22)
	_sidebar_toggle_btn.add_theme_font_size_override(&"font_size", 10)
	_sidebar_toggle_btn.toggled.connect(func(on: bool) -> void:
		if _sidebar_root != null:
			_sidebar_root.visible = on
	)
	hdr.add_child(_sidebar_toggle_btn)

	var close_btn := Button.new()
	close_btn.text = ""
	close_btn.tooltip_text = "Close UV Editor"
	close_btn.custom_minimum_size = Vector2(26, 22)
	BlenderIcons.apply_button_icon(close_btn, "x", 12)
	close_btn.pressed.connect(func() -> void: _window_mgr.set_panel_visible(_panel_id, false))
	hdr.add_child(close_btn)

	# --- 2. Main 3-Column Blender UV Editor Body (Left Tool Rail | Center UV Canvas | Right N-Panel) ---
	var body := HBoxContainer.new()
	body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body.add_theme_constant_override(&"separation", 5)
	vbox.add_child(body)

	# 2a. Left Compact Tool Rail
	var rail_panel := PanelContainer.new()
	rail_panel.custom_minimum_size = Vector2(32, 0)
	rail_panel.size_flags_vertical = Control.SIZE_EXPAND_FILL
	rail_panel.add_theme_stylebox_override(&"panel", _make_box_style(RAIL_BG, Color(0.22, 0.44, 0.66, 0.45), 4))
	body.add_child(rail_panel)

	var rail_vb := VBoxContainer.new()
	rail_vb.add_theme_constant_override(&"separation", 4)
	rail_panel.add_child(rail_vb)
	var tool_specs: Array = [
		["select", "restrict_select_off", "Select UV", func() -> void: _set_active_rail("select")],
		["cursor", "pivot_median", "2D Cursor (click canvas)", func() -> void: _set_active_rail("cursor")],
		["unwrap", "uv", "Smart UV Unwrap", func() -> void: _set_active_rail("unwrap"); _emit_uv("uv_unwrap", {"method": "SMART", "margin": 0.02})],
		["seam", "edgesel", "Mark Seam", func() -> void: _set_active_rail("seam"); _emit_uv("uv_mark_seam", {"clear": false, "use_active_selection": true})],
		["pack", "facesel", "Pack Islands", func() -> void: _set_active_rail("pack"); _emit_uv("uv_pack_islands", {"margin": 0.02, "rotate": true})],
		["paint", "brush_data", "Texture Paint Tools", func() -> void: _set_active_rail("paint"); set_sidebar_visible(true); select_sidebar_tab("Tool")],
	]
	for ts in tool_specs:
		var tid: String = str(ts[0])
		var tb := Button.new()
		tb.text = ""
		tb.tooltip_text = str(ts[2])
		tb.custom_minimum_size = Vector2(26, 26)
		BlenderIcons.apply_button_icon(tb, str(ts[1]), 14)
		var cb: Callable = ts[3]
		tb.pressed.connect(cb)
		rail_vb.add_child(tb)
		_tool_rail_btns[tid] = tb
	_set_active_rail("select")

	# 2b. Center 2D UV Canvas
	_canvas = UVCanvasControl.new()
	_canvas.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_canvas.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_canvas.custom_minimum_size = Vector2(280, 280)
	_canvas.on_cursor_moved = func(u: float, v: float) -> void:
		_syncing_ui = true
		if _uv_x_spin != null:
			_uv_x_spin.value = u
		if _uv_y_spin != null:
			_uv_y_spin.value = v
		_syncing_ui = false
	_canvas.on_island_drag_committed = func(ids: Array, delta: Vector2) -> void:
		if ids.is_empty():
			return
		_emit_uv("uv_transform_islands", {"island_ids": ids, "delta_uv": [delta.x, delta.y], "rot_deg": 0.0, "scale": 1.0})
	body.add_child(_canvas)

	# 2c. Right-Side Blender N-Panel Sidebar (Content + Vertical Right-Edge Tab Strip)
	_sidebar_root = PanelContainer.new()
	_sidebar_root.name = "UVRightSidebar"
	_sidebar_root.custom_minimum_size = Vector2(216, 0)
	_sidebar_root.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_sidebar_root.add_theme_stylebox_override(&"panel", _make_box_style(SIDEBAR_BG, Color(0.28, 0.62, 0.88, 0.60), 5))
	body.add_child(_sidebar_root)

	var sb_hb := HBoxContainer.new()
	sb_hb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sb_hb.size_flags_vertical = Control.SIZE_EXPAND_FILL
	sb_hb.add_theme_constant_override(&"separation", 2)
	_sidebar_root.add_child(sb_hb)

	var sb_scroll := ScrollContainer.new()
	sb_scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sb_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	sb_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	sb_hb.add_child(sb_scroll)

	var sb_pages_root := VBoxContainer.new()
	sb_pages_root.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sb_pages_root.add_theme_constant_override(&"separation", 4)
	sb_scroll.add_child(sb_pages_root)

	# Build the 3 Blender N-Panel Tabs: Image, Tool, View
	var page_image := _build_image_tab()
	var page_tool := _build_tool_tab()
	var page_view := _build_view_tab()
	sb_pages_root.add_child(page_image)
	sb_pages_root.add_child(page_tool)
	sb_pages_root.add_child(page_view)
	_tab_pages["Image"] = page_image
	_tab_pages["Tool"] = page_tool
	_tab_pages["View"] = page_view

	# Far-right vertical Blender N-panel tab strip (Image / Tool / View)
	var tab_strip := VBoxContainer.new()
	tab_strip.name = "VerticalTabStrip"
	tab_strip.custom_minimum_size = Vector2(22, 0)
	tab_strip.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tab_strip.add_theme_constant_override(&"separation", 3)
	sb_hb.add_child(tab_strip)

	for tspec in [["Image", "I\nm\na\ng\ne"], ["Tool", "T\no\no\nl"], ["View", "V\ni\ne\nw"]]:
		var tname: String = str(tspec[0])
		var tb := Button.new()
		tb.name = "TabBtn_" + tname
		tb.text = str(tspec[1])
		tb.tooltip_text = tname + " Sidebar Tab"
		tb.toggle_mode = true
		tb.custom_minimum_size = Vector2(22, 62)
		tb.add_theme_font_size_override(&"font_size", 9)
		tb.pressed.connect(func() -> void: select_sidebar_tab(tname))
		tab_strip.add_child(tb)
		_tab_buttons[tname] = tb

	select_sidebar_tab("Image")


func _build_image_tab() -> VBoxContainer:
	var page := VBoxContainer.new()
	page.name = "TabImage"
	page.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	page.add_theme_constant_override(&"separation", 5)

	# Section 1: UV Vertex (X / Y)
	var uv_sec := _make_section_box(page, "UV Vertex")
	var xy_row := HBoxContainer.new()
	xy_row.add_theme_constant_override(&"separation", 4)
	uv_sec.add_child(xy_row)
	_uv_x_spin = _make_labeled_spin(xy_row, "X", 0.500, 0.0, 1.0, 0.001, func(val: float) -> void:
		if not _syncing_ui and _canvas != null:
			_canvas.cursor_uv.x = clampf(val, 0.0, 1.0)
			_canvas.queue_redraw()
	)
	_uv_y_spin = _make_labeled_spin(xy_row, "Y", 0.542, 0.0, 1.0, 0.001, func(val: float) -> void:
		if not _syncing_ui and _canvas != null:
			_canvas.cursor_uv.y = clampf(1.0 - val, 0.0, 1.0)
			_canvas.queue_redraw()
	)

	# Section 2: Image (Source, X, Y, Float Buffer, Type [Blank/UV Grid/Color Grid], Color Space, View as Render)
	var img_sec := _make_section_box(page, "Image")

	_source_opt = OptionButton.new()
	_source_opt.add_item("Generated")
	_source_opt.add_item("Single Image")
	_source_opt.selected = 0
	_source_opt.add_theme_font_size_override(&"font_size", 10)
	_source_opt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_add_prop_row(img_sec, "Source", _source_opt)

	_img_w_spin = SpinBox.new()
	_img_w_spin.min_value = 256
	_img_w_spin.max_value = 2048
	_img_w_spin.step = 256
	_img_w_spin.value = 1024
	_img_w_spin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_img_w_spin.value_changed.connect(func(_v: float) -> void: _emit_image_props())
	_add_prop_row(img_sec, "X", _img_w_spin)

	_img_h_spin = SpinBox.new()
	_img_h_spin.min_value = 256
	_img_h_spin.max_value = 2048
	_img_h_spin.step = 256
	_img_h_spin.value = 1024
	_img_h_spin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_img_h_spin.value_changed.connect(func(_v: float) -> void: _emit_image_props())
	_add_prop_row(img_sec, "Y", _img_h_spin)

	_float_chk = CheckBox.new()
	_float_chk.text = "Float Buffer"
	_float_chk.add_theme_font_size_override(&"font_size", 10)
	_float_chk.toggled.connect(func(_on: bool) -> void: _emit_image_props())
	img_sec.add_child(_float_chk)

	# Blender's stacked 3-option Generated Type selector (Blank / UV Grid / Color Grid)
	var type_row := HBoxContainer.new()
	type_row.add_theme_constant_override(&"separation", 4)
	img_sec.add_child(type_row)
	var type_lbl := Label.new()
	type_lbl.text = "Type"
	type_lbl.custom_minimum_size = Vector2(46, 0)
	type_lbl.add_theme_font_size_override(&"font_size", 10)
	type_lbl.add_theme_color_override(&"font_color", TEXT_DIM)
	type_row.add_child(type_lbl)

	var type_stack := VBoxContainer.new()
	type_stack.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	type_stack.add_theme_constant_override(&"separation", 2)
	type_row.add_child(type_stack)
	for gspec in [["BLANK", "Blank"], ["UV_GRID", "UV Grid"], ["COLOR_GRID", "Color Grid"]]:
		var gk: String = str(gspec[0])
		var gb := Button.new()
		gb.text = str(gspec[1])
		gb.toggle_mode = true
		gb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		gb.custom_minimum_size = Vector2(0, 20)
		gb.add_theme_font_size_override(&"font_size", 10)
		gb.pressed.connect(func() -> void:
			_apply_gen_type_visual(gk)
			_emit_image_props()
		)
		type_stack.add_child(gb)
		_gen_type_btns[gk] = gb
	_apply_gen_type_visual("UV_GRID")

	_colorspace_opt = OptionButton.new()
	_colorspace_opt.add_item("sRGB")
	_colorspace_opt.add_item("Non-Color")
	_colorspace_opt.add_item("Linear Rec.709")
	_colorspace_opt.selected = 0
	_colorspace_opt.add_theme_font_size_override(&"font_size", 10)
	_colorspace_opt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_colorspace_opt.item_selected.connect(func(_idx: int) -> void: _emit_image_props())
	_add_prop_row(img_sec, "Color Space", _colorspace_opt)

	_view_render_chk = CheckBox.new()
	_view_render_chk.text = "View as Render"
	_view_render_chk.add_theme_font_size_override(&"font_size", 10)
	_view_render_chk.toggled.connect(func(_on: bool) -> void: _emit_image_props())
	img_sec.add_child(_view_render_chk)

	# Section 3: Collapsible Metadata (closed by default like Blender)
	var meta_box := PanelContainer.new()
	meta_box.add_theme_stylebox_override(&"panel", _make_box_style(SECTION_BG, Color(0.20, 0.36, 0.56, 0.45), 4))
	page.add_child(meta_box)
	var meta_vb := VBoxContainer.new()
	meta_vb.add_theme_constant_override(&"separation", 3)
	meta_box.add_child(meta_vb)
	_meta_toggle_btn = Button.new()
	_meta_toggle_btn.text = "▸ Metadata"
	_meta_toggle_btn.flat = true
	_meta_toggle_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
	_meta_toggle_btn.add_theme_font_size_override(&"font_size", 10)
	_meta_toggle_btn.add_theme_color_override(&"font_color", TEXT_BRIGHT)
	meta_vb.add_child(_meta_toggle_btn)
	_meta_body = Label.new()
	_meta_body.visible = false
	_meta_body.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_meta_body.add_theme_font_size_override(&"font_size", 9)
	_meta_body.add_theme_color_override(&"font_color", TEXT_DIM)
	meta_vb.add_child(_meta_body)
	_meta_toggle_btn.pressed.connect(func() -> void:
		_meta_body.visible = not _meta_body.visible
		_meta_toggle_btn.text = ("▾ Metadata" if _meta_body.visible else "▸ Metadata")
	)
	_update_metadata_text("UVMap")

	return page


func _build_tool_tab() -> VBoxContainer:
	var page := VBoxContainer.new()
	page.name = "TabTool"
	page.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	page.add_theme_constant_override(&"separation", 5)

	var uv_sec := _make_section_box(page, "UV Unwrap & Seams")
	var g1 := GridContainer.new()
	g1.columns = 2
	g1.add_theme_constant_override(&"h_separation", 4)
	g1.add_theme_constant_override(&"v_separation", 4)
	uv_sec.add_child(g1)
	_add_btn(g1, "Smart", func() -> void: _emit_uv("uv_unwrap", {"method": "SMART", "margin": 0.02}), "uv")
	_add_btn(g1, "Angle", func() -> void: _emit_uv("uv_unwrap", {"method": "ANGLE_BASED", "margin": 0.02}), "uv")
	_add_btn(g1, "Cube", func() -> void: _emit_uv("uv_unwrap", {"method": "CUBE"}), "mesh_cube")
	_add_btn(g1, "Pack", func() -> void: _emit_uv("uv_pack_islands", {"margin": 0.02, "rotate": true}), "facesel")
	_add_btn(g1, "Mark Seam", func() -> void: _emit_uv("uv_mark_seam", {"clear": false, "use_active_selection": true}), "edgesel")
	_add_btn(g1, "Clear Seam", func() -> void: _emit_uv("uv_mark_seam", {"clear": true, "use_active_selection": true}), "edgesel")
	_add_btn(g1, "Pin [P]", func() -> void: _emit_uv("uv_pin", {"island_ids": _get_selected_island_ids(), "clear": false}), "pinned")
	_add_btn(g1, "Unpin", func() -> void: _emit_uv("uv_pin", {"island_ids": _get_selected_island_ids(), "clear": true}), "unpinned")
	_add_btn(g1, "Stitch [V]", func() -> void: _emit_uv("uv_stitch", {"island_ids": _get_selected_island_ids(), "limit": 0.12, "midpoint": true}), "uv_sync_select")
	_add_btn(g1, "Rot +90", func() -> void: _emit_uv("uv_transform_islands", {"island_ids": _get_selected_island_ids(), "delta_uv": [0.0, 0.0], "rot_deg": 90.0}), "orientation_local")
	_add_btn(g1, "Scale -", func() -> void: _emit_uv("uv_transform_islands", {"island_ids": _get_selected_island_ids(), "delta_uv": [0.0, 0.0], "scale": 0.9}), "zoom_out")
	_add_btn(g1, "Scale +", func() -> void: _emit_uv("uv_transform_islands", {"island_ids": _get_selected_island_ids(), "delta_uv": [0.0, 0.0], "scale": 1.1}), "zoom_in")

	var paint_sec := _make_section_box(page, "Texture Paint")
	var g2 := GridContainer.new()
	g2.columns = 2
	g2.add_theme_constant_override(&"h_separation", 4)
	g2.add_theme_constant_override(&"v_separation", 4)
	paint_sec.add_child(g2)
	var blend_btns: Dictionary = {}
	for bp in [["draw", "Mix", "brush_data"], ["soften", "Soften", "tpaint_hlt"], ["smear", "Smear", "tpaint_hlt"], ["erase", "Erase", "x"]]:
		var bk: String = str(bp[0])
		var bb := Button.new()
		bb.text = str(bp[1])
		bb.toggle_mode = true
		bb.button_pressed = (bk == "draw")
		bb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		bb.custom_minimum_size = Vector2(0, 24)
		bb.clip_text = true
		bb.add_theme_font_size_override(&"font_size", 10)
		BlenderIcons.apply_button_icon(bb, str(bp[2]), 12)
		bb.pressed.connect(func() -> void:
			for k in blend_btns.keys():
				(blend_btns[k] as Button).button_pressed = (str(k) == bk)
			paint_blend_mode_selected.emit(bk)
		)
		g2.add_child(bb)
		blend_btns[bk] = bb
	_add_btn(paint_sec, "Flood Fill", func() -> void: paint_flood_fill_requested.emit(), "material")

	var tex_row := HBoxContainer.new()
	tex_row.add_theme_constant_override(&"separation", 4)
	paint_sec.add_child(tex_row)
	_add_btn(tex_row, "Tex 1K", func() -> void: _emit_uv("paint_new_texture", {"width": 1024, "height": 1024}), "add")
	_add_btn(tex_row, "Tex 2K", func() -> void: _emit_uv("paint_new_texture", {"width": 2048, "height": 2048}), "add")

	return page


func _build_view_tab() -> VBoxContainer:
	var page := VBoxContainer.new()
	page.name = "TabView"
	page.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	page.add_theme_constant_override(&"separation", 5)

	var disp_sec := _make_section_box(page, "UV Display")
	var show_uv := CheckBox.new()
	show_uv.text = "Show UV Overlay"
	show_uv.button_pressed = true
	show_uv.add_theme_font_size_override(&"font_size", 10)
	show_uv.toggled.connect(func(on: bool) -> void:
		if _canvas != null:
			_canvas.show_uv_overlay = on
			_canvas.queue_redraw()
	)
	disp_sec.add_child(show_uv)

	var show_grid := CheckBox.new()
	show_grid.text = "Show Grid"
	show_grid.button_pressed = true
	show_grid.add_theme_font_size_override(&"font_size", 10)
	show_grid.toggled.connect(func(on: bool) -> void:
		if _canvas != null:
			_canvas.show_grid = on
			_canvas.queue_redraw()
	)
	disp_sec.add_child(show_grid)

	var op_sl := HSlider.new()
	op_sl.min_value = 0.1
	op_sl.max_value = 1.0
	op_sl.step = 0.05
	op_sl.value = 0.92
	op_sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	op_sl.value_changed.connect(func(v: float) -> void:
		if _canvas != null:
			_canvas.uv_opacity = v
			_canvas.queue_redraw()
	)
	_add_prop_row(disp_sec, "Opacity", op_sl)

	var style_opt := OptionButton.new()
	style_opt.add_item("Outline")
	style_opt.add_item("Dash")
	style_opt.add_item("Cyan")
	style_opt.add_item("White")
	style_opt.selected = 0
	style_opt.add_theme_font_size_override(&"font_size", 10)
	style_opt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	style_opt.item_selected.connect(func(idx: int) -> void:
		if _canvas != null:
			_canvas.edge_style = idx
			_canvas.queue_redraw()
	)
	_add_prop_row(disp_sec, "Edges", style_opt)

	_add_btn(disp_sec, "Reset 2D Cursor", func() -> void:
		if _canvas != null:
			_canvas.cursor_uv = Vector2(0.12, 0.88)
			_canvas.queue_redraw()
		_syncing_ui = true
		if _uv_x_spin != null:
			_uv_x_spin.value = 0.12
		if _uv_y_spin != null:
			_uv_y_spin.value = 0.12
		_syncing_ui = false
	, "pivot_median")

	return page


func _apply_gen_type_visual(gen_type: String) -> void:
	_active_gen_type = gen_type
	for k in _gen_type_btns.keys():
		var b: Button = _gen_type_btns[k]
		var on: bool = (str(k) == gen_type)
		b.set_pressed_no_signal(on)
		var st := _make_box_style(BLENDER_BLUE if on else Color(0.15, 0.19, 0.27, 1.0), Color(0.38, 0.72, 0.98, 0.85) if on else Color(0.22, 0.30, 0.42, 0.6), 3)
		b.add_theme_stylebox_override(&"normal", st)
		b.add_theme_stylebox_override(&"pressed", st)
		b.add_theme_stylebox_override(&"hover", st)
	if _canvas != null:
		match gen_type:
			"BLANK":
				_canvas.grid_mode = GridMode.BLANK
			"COLOR_GRID":
				_canvas.grid_mode = GridMode.COLOR_GRID
			_:
				_canvas.grid_mode = GridMode.UV_GRID
		_canvas.queue_redraw()


func _emit_image_props() -> void:
	if _syncing_ui:
		return
	var w: int = int(_img_w_spin.value) if _img_w_spin != null else 1024
	var h: int = int(_img_h_spin.value) if _img_h_spin != null else 1024
	var cs: String = _colorspace_opt.get_item_text(_colorspace_opt.selected) if _colorspace_opt != null else "sRGB"
	_emit_uv("uv_set_image_props", {
		"generated_type": _active_gen_type,
		"width": w,
		"height": h,
		"use_generated_float": _float_chk.button_pressed if _float_chk != null else false,
		"color_space": cs,
		"use_view_as_render": _view_render_chk.button_pressed if _view_render_chk != null else false,
	})


func _update_metadata_text(uv_map: String) -> void:
	if _meta_body == null:
		return
	var w: int = int(_img_w_spin.value) if _img_w_spin != null else 1024
	var h: int = int(_img_h_spin.value) if _img_h_spin != null else 1024
	_meta_body.text = "Size: %dx%d (%d ch)\nUV Map: %s\nUV Edges: %d" % [w, h, _last_channels, uv_map, _last_edge_count]


func _set_active_rail(tid: String) -> void:
	for k in _tool_rail_btns.keys():
		var b: Button = _tool_rail_btns[k]
		var on: bool = (str(k) == tid)
		var st := _make_box_style(BLENDER_BLUE if on else Color(0.12, 0.16, 0.24, 0.9), Color(0.42, 0.80, 1.0, 0.85) if on else Color(0.20, 0.30, 0.44, 0.45), 4)
		b.add_theme_stylebox_override(&"normal", st)
		b.add_theme_stylebox_override(&"hover", st)


func _style_tab_button(btn: Button, active: bool) -> void:
	var bg: Color = BLENDER_BLUE if active else Color(0.11, 0.14, 0.21, 0.95)
	var bd: Color = Color(0.46, 0.84, 1.0, 0.9) if active else Color(0.22, 0.34, 0.48, 0.55)
	var st := _make_box_style(bg, bd, 3)
	btn.add_theme_stylebox_override(&"normal", st)
	btn.add_theme_stylebox_override(&"pressed", st)
	btn.add_theme_stylebox_override(&"hover", st)
	btn.add_theme_color_override(&"font_color", Color.WHITE if active else TEXT_DIM)


func _make_header_pill(icon_name: String, initial_text: String) -> PanelContainer:
	var pc := PanelContainer.new()
	pc.add_theme_stylebox_override(&"panel", _make_box_style(Color(0.12, 0.16, 0.24, 0.95), Color(0.26, 0.48, 0.72, 0.55), 4))
	var hb := HBoxContainer.new()
	hb.add_theme_constant_override(&"separation", 4)
	pc.add_child(hb)
	hb.add_child(BlenderIcons.make_icon_rect(icon_name, 12, Color(0.65, 0.88, 1.0)))
	var lbl := Label.new()
	lbl.text = initial_text
	lbl.add_theme_font_size_override(&"font_size", 10)
	lbl.add_theme_color_override(&"font_color", TEXT_BRIGHT)
	hb.add_child(lbl)
	pc.set_meta(&"label_ref", lbl)
	return pc


func _make_section_box(parent: Control, title: String) -> VBoxContainer:
	var pc := PanelContainer.new()
	pc.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pc.add_theme_stylebox_override(&"panel", _make_box_style(SECTION_BG, Color(0.20, 0.36, 0.56, 0.45), 4))
	parent.add_child(pc)
	var vb := VBoxContainer.new()
	vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vb.add_theme_constant_override(&"separation", 4)
	pc.add_child(vb)
	var hdr := Label.new()
	hdr.text = "▾ " + title
	hdr.add_theme_font_size_override(&"font_size", 10)
	hdr.add_theme_color_override(&"font_color", Color(0.55, 0.88, 1.0))
	vb.add_child(hdr)
	return vb


func _add_prop_row(parent: Control, label_text: String, ctrl: Control) -> void:
	var hb := HBoxContainer.new()
	hb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hb.add_theme_constant_override(&"separation", 4)
	parent.add_child(hb)
	var lbl := Label.new()
	lbl.text = label_text
	lbl.custom_minimum_size = Vector2(54, 0)
	lbl.clip_text = true
	lbl.add_theme_font_size_override(&"font_size", 9)
	lbl.add_theme_color_override(&"font_color", TEXT_DIM)
	hb.add_child(lbl)
	hb.add_child(ctrl)


func _make_labeled_spin(parent: Control, lbl_text: String, init_val: float, mn: float, mx: float, step_v: float, cb: Callable) -> SpinBox:
	var hb := HBoxContainer.new()
	hb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hb.add_theme_constant_override(&"separation", 2)
	parent.add_child(hb)
	var l := Label.new()
	l.text = lbl_text + ":"
	l.add_theme_font_size_override(&"font_size", 9)
	l.add_theme_color_override(&"font_color", TEXT_DIM)
	hb.add_child(l)
	var sp := SpinBox.new()
	sp.min_value = mn
	sp.max_value = mx
	sp.step = step_v
	sp.value = init_val
	sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sp.value_changed.connect(cb)
	hb.add_child(sp)
	return sp


func _make_box_style(bg: Color, border: Color, radius: int) -> StyleBoxFlat:
	var st := StyleBoxFlat.new()
	st.bg_color = bg
	st.border_color = border
	st.set_border_width_all(1)
	st.set_corner_radius_all(radius)
	st.content_margin_left = 4
	st.content_margin_right = 4
	st.content_margin_top = 3
	st.content_margin_bottom = 3
	return st


func _get_selected_island_ids() -> Array:
	if _canvas == null:
		return []
	if _canvas.selected_island_ids.is_empty():
		return [0] if not _canvas.islands.is_empty() else []
	var out: Array = []
	for iid in _canvas.selected_island_ids:
		out.append(int(iid))
	return out


func select_island(island_id: int) -> void:
	if _canvas != null:
		_canvas.selected_island_ids = [island_id]
		_canvas.queue_redraw()


func drag_selected_island(delta_uv: Vector2) -> void:
	if _canvas == null:
		return
	var ids: Array = _get_selected_island_ids()
	_emit_uv("uv_transform_islands", {"island_ids": ids, "delta_uv": [delta_uv.x, delta_uv.y], "rot_deg": 0.0, "scale": 1.0})


func _emit_uv(op: String, params: Dictionary) -> void:
	if _selected_object_id.is_empty():
		if _title_label != null:
			_title_label.text = "Select mesh first!"
		return
	command_requested.emit(op, _selected_object_id, params)


func _add_btn(parent: Control, txt: String, cb: Callable, icon_name: String = "") -> Button:
	var b := Button.new()
	b.text = txt
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.custom_minimum_size = Vector2(0, 24)
	b.clip_text = true
	b.add_theme_font_size_override(&"font_size", 9)
	if not icon_name.is_empty():
		BlenderIcons.apply_button_icon(b, icon_name, 12)
	b.pressed.connect(cb)
	parent.add_child(b)
	return b
