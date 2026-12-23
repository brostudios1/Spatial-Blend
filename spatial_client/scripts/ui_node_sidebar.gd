class_name UINodeSidebarPanel
extends Node3D

## SpatialBlend v2 — Blender-Parity Right-Side Node Editor N-Panel (`Item / Tool / View / Options`).
##
## Docks automatically to the right of the unpacked 3D SpatialNodeGraph in VR and Desktop space:
##   - Header: Tree kind switcher (Geometry / Shader), tree name pill, close button
##   - Vertical right-edge tab strip matching Blender 5.3: Item | Tool | View | Options
##   - Item tab: Active Node selector, Name, Label, Custom Color toggle + picker, Mute, Delete,
##     and live editable Properties for every input socket on the selected node
##   - Tool tab: + Add Node, Reroute, Frame, Group, Pack Orb, Quick-Add catalog buttons
##   - View tab: Use Nodes, Show Wire Colors, Graph stats, Pack / Hide actions
##   - Options tab: Geometry / Shader context switcher, target object & tree summary
##
## Strictly ZERO raw Input/button polling (100% UI button callbacks & signals).

signal command_requested(op: String, object_id: String, params: Dictionary)
signal node_picked_from_sidebar(node_name: String)
signal add_node_browser_requested()
signal pack_toggle_requested()
signal hide_graph_requested()
signal wire_colors_toggled(enabled: bool)

const BLENDER_BLUE: Color = Color(0.24, 0.52, 0.86, 1.0)
const SECTION_BG: Color = Color(0.11, 0.14, 0.21, 0.96)
const SIDEBAR_BG: Color = Color(0.08, 0.10, 0.15, 0.98)
const TEXT_DIM: Color = Color(0.72, 0.80, 0.90, 1.0)
const TEXT_BRIGHT: Color = Color(0.90, 0.96, 1.0, 1.0)

var _window_mgr: SpatialWindowManager = null
var _panel_id: String = "node_sidebar"
var _syncing_ui: bool = false

var _owner_object_id: String = ""
var _tree_kind: String = "GEOMETRY"
var _tree_name: String = "GeometryNodes"
var _nodes_data: Array = []
var _links_count: int = 0
var _catalog_data: Array = []
var _selected_node_name: String = ""

# Tabs
var _active_tab: String = "Item"
var _tab_buttons: Dictionary = {}
var _tab_pages: Dictionary = {}

# Header widgets
var _tree_kind_opt: OptionButton = null
var _tree_name_lbl: Label = null

# Item tab widgets
var _node_select_opt: OptionButton = null
var _node_name_lbl: Label = null
var _node_label_edit: LineEdit = null
var _custom_color_chk: CheckBox = null
var _node_color_picker: ColorPickerButton = null
var _mute_chk: CheckBox = null
var _props_container: VBoxContainer = null

# Tool / View / Options widgets
var _quick_add_grid: GridContainer = null
var _use_nodes_chk: CheckBox = null
var _view_stats_lbl: Label = null
var _options_info_lbl: Label = null


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	var panel: SpatialWindowManager.SpatialPanel = _window_mgr.create_panel(
		_panel_id,
		"Node Sidebar (N)",
		Vector2(0.36, 0.48),
		Vector2i(680, 900),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


func is_sidebar_visible() -> bool:
	return _window_mgr != null and _window_mgr.is_panel_visible(_panel_id)


func set_sidebar_visible(vis: bool) -> void:
	if _window_mgr != null:
		_window_mgr.set_panel_visible(_panel_id, vis)


func toggle_sidebar_visible() -> bool:
	var next_vis: bool = not is_sidebar_visible()
	set_sidebar_visible(next_vis)
	return next_vis


func dock_beside_graph(graph_node: Node3D) -> void:
	if _window_mgr == null or graph_node == null:
		return
	var p: SpatialWindowManager.SpatialPanel = _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	# Place cleanly to the right of the 3D Node Graph arc, slightly angled inward for ergonomic VR reading
	p.global_position = graph_node.global_position + graph_node.global_basis * Vector3(0.66, 0.04, 0.05)
	p.global_basis = graph_node.global_basis * Basis(Vector3.UP, deg_to_rad(-10.0))
	p.is_pinned = true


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


func get_selected_node_name() -> String:
	return _selected_node_name


func _can_edit_tree() -> bool:
	return (not _owner_object_id.is_empty()) or _tree_kind == "COMPOSITOR"


func sync_tree_state(state: Dictionary, active_node_name: String = "") -> void:
	_tree_kind = str(state.get("tree_kind", "GEOMETRY")).to_upper()
	if state.has("object_id"):
		_owner_object_id = str(state.get("object_id", ""))
	elif _tree_kind == "COMPOSITOR":
		_owner_object_id = ""
	var default_tree_name: String = "Compositor" if _tree_kind == "COMPOSITOR" else ("GeoNodes" if _tree_kind == "GEOMETRY" else ("Texture" if _tree_kind == "TEXTURE" else "Material"))
	_tree_name = str(state.get("tree_name", default_tree_name))
	_nodes_data = state.get("nodes", []) if state.get("nodes") is Array else []
	var links_v: Variant = state.get("links", [])
	_links_count = (links_v as Array).size() if links_v is Array else 0
	_catalog_data = state.get("catalog", []) if state.get("catalog") is Array else []

	_syncing_ui = true
	if _tree_kind_opt != null:
		_tree_kind_opt.selected = 2 if _tree_kind == "COMPOSITOR" else (1 if _tree_kind == "SHADER" else 0)
	if _tree_name_lbl != null:
		_tree_name_lbl.text = _tree_name
	if _use_nodes_chk != null:
		_use_nodes_chk.button_pressed = bool(state.get("use_nodes", true))

	if _node_select_opt != null:
		_node_select_opt.clear()
		for n_item in _nodes_data:
			if n_item is Dictionary:
				var nn: String = str(n_item.get("name", "Node"))
				var nl: String = str(n_item.get("label", nn))
				_node_select_opt.add_item(nl if nl == nn else "%s (%s)" % [nl, nn])
				_node_select_opt.set_item_metadata(_node_select_opt.item_count - 1, nn)

	# Resolve active selected node
	var chosen: String = active_node_name if not active_node_name.is_empty() else _selected_node_name
	var exists: bool = false
	for n_item in _nodes_data:
		if n_item is Dictionary and str(n_item.get("name", "")) == chosen:
			exists = true
			break
	if not exists:
		chosen = ""
		for n_item in _nodes_data:
			if n_item is Dictionary:
				var nm: String = str(n_item.get("name", ""))
				if nm not in ["Group Input", "GroupInput", "Group Output", "GroupOutput", "Material Output"]:
					chosen = nm
					break
		if chosen.is_empty() and _nodes_data.size() > 0 and _nodes_data[0] is Dictionary:
			chosen = str(_nodes_data[0].get("name", ""))

	_syncing_ui = false
	set_selected_node(chosen)
	_rebuild_quick_add()
	_update_summary_labels()


func set_selected_node(node_name: String) -> void:
	_selected_node_name = node_name
	var nd: Dictionary = {}
	var sel_idx: int = -1
	for i in range(_nodes_data.size()):
		if _nodes_data[i] is Dictionary and str(_nodes_data[i].get("name", "")) == node_name:
			nd = _nodes_data[i]
			sel_idx = i
			break

	_syncing_ui = true
	if _node_select_opt != null and sel_idx >= 0 and sel_idx < _node_select_opt.item_count:
		_node_select_opt.selected = sel_idx
	if _node_name_lbl != null:
		_node_name_lbl.text = str(nd.get("name", "No Node Selected")) if not nd.is_empty() else "No Node Selected"
	if _node_label_edit != null:
		_node_label_edit.text = str(nd.get("custom_label", nd.get("label", ""))) if not nd.is_empty() else ""
	if _custom_color_chk != null:
		_custom_color_chk.button_pressed = bool(nd.get("use_custom_color", false))
	if _node_color_picker != null:
		var col_v: Variant = nd.get("color", [0.22, 0.34, 0.50])
		if col_v is Array and (col_v as Array).size() >= 3:
			_node_color_picker.color = Color(float(col_v[0]), float(col_v[1]), float(col_v[2]), 1.0)
	if _mute_chk != null:
		_mute_chk.button_pressed = bool(nd.get("mute", false))
	_syncing_ui = false

	_rebuild_properties_list(nd)


func _build_ui(root: Control) -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override(&"margin_left", 5)
	margin.add_theme_constant_override(&"margin_right", 5)
	margin.add_theme_constant_override(&"margin_top", 4)
	margin.add_theme_constant_override(&"margin_bottom", 5)
	root.add_child(margin)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 4)
	margin.add_child(vbox)

	# --- 1. Blender Node Sidebar Header ---
	var hdr := HBoxContainer.new()
	hdr.name = "NodeSidebarHeader"
	hdr.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hdr.custom_minimum_size = Vector2(0, 24)
	hdr.add_theme_constant_override(&"separation", 4)
	vbox.add_child(hdr)

	hdr.add_child(BlenderIcons.make_icon_rect("nodetree", 14, Color(0.40, 0.90, 1.0)))

	_tree_kind_opt = OptionButton.new()
	_tree_kind_opt.add_item("Geo")
	_tree_kind_opt.add_item("Shader")
	_tree_kind_opt.add_item("Compositor")
	_tree_kind_opt.selected = 0
	_tree_kind_opt.add_theme_font_size_override(&"font_size", 10)
	_tree_kind_opt.item_selected.connect(func(idx: int) -> void:
		if _syncing_ui:
			return
		if idx == 2:
			command_requested.emit("unpack_node_tree", "", {"tree_kind": "COMPOSITOR"})
			return
		if _owner_object_id.is_empty():
			return
		var next_kind: String = "SHADER" if idx == 1 else "GEOMETRY"
		command_requested.emit("unpack_node_tree", _owner_object_id, {"tree_kind": next_kind})
	)
	hdr.add_child(_tree_kind_opt)

	_tree_name_lbl = Label.new()
	_tree_name_lbl.text = "GeometryNodes"
	_tree_name_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_tree_name_lbl.clip_text = true
	_tree_name_lbl.add_theme_font_size_override(&"font_size", 10)
	_tree_name_lbl.add_theme_color_override(&"font_color", Color(0.55, 0.90, 1.0))
	hdr.add_child(_tree_name_lbl)

	var close_btn := Button.new()
	close_btn.text = ""
	close_btn.tooltip_text = "Hide Node Sidebar (N)"
	close_btn.custom_minimum_size = Vector2(24, 22)
	BlenderIcons.apply_button_icon(close_btn, "x", 12)
	close_btn.pressed.connect(func() -> void: set_sidebar_visible(false))
	hdr.add_child(close_btn)

	# --- 2. Sidebar Content + Far-Right Vertical Tabs (Item / Tool / View / Options) ---
	var body := HBoxContainer.new()
	body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body.add_theme_constant_override(&"separation", 3)
	vbox.add_child(body)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	body.add_child(scroll)

	var pages_vb := VBoxContainer.new()
	pages_vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pages_vb.add_theme_constant_override(&"separation", 5)
	scroll.add_child(pages_vb)

	var p_item := _build_item_tab()
	var p_tool := _build_tool_tab()
	var p_view := _build_view_tab()
	var p_opts := _build_options_tab()
	pages_vb.add_child(p_item)
	pages_vb.add_child(p_tool)
	pages_vb.add_child(p_view)
	pages_vb.add_child(p_opts)
	_tab_pages["Item"] = p_item
	_tab_pages["Tool"] = p_tool
	_tab_pages["View"] = p_view
	_tab_pages["Options"] = p_opts

	# Vertical Tab Strip matching Blender's Node Editor N-panel (Item / Tool / View / Options)
	var tab_strip := VBoxContainer.new()
	tab_strip.name = "NodeVerticalTabStrip"
	tab_strip.custom_minimum_size = Vector2(22, 0)
	tab_strip.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tab_strip.add_theme_constant_override(&"separation", 3)
	body.add_child(tab_strip)

	for tspec in [
		["Item", "I\nt\ne\nm"],
		["Tool", "T\no\no\nl"],
		["View", "V\ni\ne\nw"],
		["Options", "O\np\nt\ns"],
	]:
		var tname: String = str(tspec[0])
		var tb := Button.new()
		tb.name = "NodeTabBtn_" + tname
		tb.text = str(tspec[1])
		tb.tooltip_text = tname + " Sidebar Tab"
		tb.toggle_mode = true
		tb.custom_minimum_size = Vector2(22, 54)
		tb.add_theme_font_size_override(&"font_size", 9)
		tb.pressed.connect(func() -> void: select_sidebar_tab(tname))
		tab_strip.add_child(tb)
		_tab_buttons[tname] = tb

	select_sidebar_tab("Item")


func _build_item_tab() -> VBoxContainer:
	var page := VBoxContainer.new()
	page.name = "TabItem"
	page.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	page.add_theme_constant_override(&"separation", 5)

	# Section 1: Node (Selector, Name, Label, Color, Mute/Delete)
	var node_sec := _make_section_box(page, "Node")

	_node_select_opt = OptionButton.new()
	_node_select_opt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_node_select_opt.add_theme_font_size_override(&"font_size", 10)
	_node_select_opt.item_selected.connect(func(idx: int) -> void:
		if _syncing_ui:
			return
		var nm: String = str(_node_select_opt.get_item_metadata(idx))
		set_selected_node(nm)
		node_picked_from_sidebar.emit(nm)
	)
	_add_prop_row(node_sec, "Active", _node_select_opt)

	var name_box := PanelContainer.new()
	name_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	name_box.add_theme_stylebox_override(&"panel", _make_box_style(Color(0.08, 0.11, 0.17, 1.0), Color(0.22, 0.38, 0.56, 0.55), 3))
	var name_hb := HBoxContainer.new()
	name_hb.add_theme_constant_override(&"separation", 4)
	name_box.add_child(name_hb)
	name_hb.add_child(BlenderIcons.make_icon_rect("node", 12, Color(0.65, 0.88, 1.0)))
	_node_name_lbl = Label.new()
	_node_name_lbl.text = "Transform"
	_node_name_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_node_name_lbl.clip_text = true
	_node_name_lbl.add_theme_font_size_override(&"font_size", 10)
	_node_name_lbl.add_theme_color_override(&"font_color", TEXT_BRIGHT)
	name_hb.add_child(_node_name_lbl)
	_add_prop_row(node_sec, "Name:", name_box)

	_node_label_edit = LineEdit.new()
	_node_label_edit.placeholder_text = "Custom Label"
	_node_label_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_node_label_edit.add_theme_font_size_override(&"font_size", 10)
	_node_label_edit.text_submitted.connect(func(txt: String) -> void:
		if not _syncing_ui and not _selected_node_name.is_empty():
			_emit_node_props({"label": txt})
	)
	_add_prop_row(node_sec, "Label:", _node_label_edit)

	# Color row (checkbox + swatch, matching Blender's Node -> Color)
	var col_row := HBoxContainer.new()
	col_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	col_row.add_theme_constant_override(&"separation", 4)
	node_sec.add_child(col_row)
	_custom_color_chk = CheckBox.new()
	_custom_color_chk.text = "Color"
	_custom_color_chk.add_theme_font_size_override(&"font_size", 10)
	_custom_color_chk.toggled.connect(func(on: bool) -> void:
		if not _syncing_ui and not _selected_node_name.is_empty():
			var c: Color = _node_color_picker.color if _node_color_picker != null else Color(0.24, 0.44, 0.68)
			_emit_node_props({"use_custom_color": on, "color": [c.r, c.g, c.b]})
	)
	col_row.add_child(_custom_color_chk)

	_node_color_picker = ColorPickerButton.new()
	_node_color_picker.color = Color(0.24, 0.44, 0.68, 1.0)
	_node_color_picker.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_node_color_picker.custom_minimum_size = Vector2(0, 22)
	_node_color_picker.color_changed.connect(func(c: Color) -> void:
		if not _syncing_ui and not _selected_node_name.is_empty():
			if _custom_color_chk != null:
				_custom_color_chk.set_pressed_no_signal(true)
			_emit_node_props({"use_custom_color": true, "color": [c.r, c.g, c.b]})
	)
	col_row.add_child(_node_color_picker)

	# Mute / Delete quick row
	var act_row := HBoxContainer.new()
	act_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	act_row.add_theme_constant_override(&"separation", 4)
	node_sec.add_child(act_row)
	_mute_chk = CheckBox.new()
	_mute_chk.text = "Mute [M]"
	_mute_chk.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_mute_chk.add_theme_font_size_override(&"font_size", 10)
	_mute_chk.toggled.connect(func(on: bool) -> void:
		if not _syncing_ui and not _selected_node_name.is_empty():
			_emit_node_props({"mute": on})
	)
	act_row.add_child(_mute_chk)

	var del_btn := Button.new()
	del_btn.text = "Delete"
	del_btn.custom_minimum_size = Vector2(68, 22)
	del_btn.add_theme_font_size_override(&"font_size", 9)
	BlenderIcons.apply_button_icon(del_btn, "trash", 12)
	del_btn.pressed.connect(func() -> void:
		if not _selected_node_name.is_empty() and _can_edit_tree():
			command_requested.emit("remove_node", _owner_object_id, {
				"tree_kind": _tree_kind,
				"node_name": _selected_node_name,
			})
	)
	act_row.add_child(del_btn)

	# Section 2: Properties (Dynamic socket controls for the active node!)
	_props_container = _make_section_box(page, "Properties")
	var ph := Label.new()
	ph.text = "Select a node to edit inputs"
	ph.add_theme_font_size_override(&"font_size", 9)
	ph.add_theme_color_override(&"font_color", TEXT_DIM)
	_props_container.add_child(ph)

	return page


func _build_tool_tab() -> VBoxContainer:
	var page := VBoxContainer.new()
	page.name = "TabTool"
	page.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	page.add_theme_constant_override(&"separation", 5)

	var act_sec := _make_section_box(page, "Node Tools")
	var g := GridContainer.new()
	g.columns = 2
	g.add_theme_constant_override(&"h_separation", 4)
	g.add_theme_constant_override(&"v_separation", 4)
	act_sec.add_child(g)
	_add_btn(g, "Add Node", func() -> void: add_node_browser_requested.emit(), "add")
	_add_btn(g, "Reroute", func() -> void: _emit_tree_op("node_reroute", {}), "nodetree")
	_add_btn(g, "Frame", func() -> void: _emit_tree_op("node_frame", {}), "node")
	_add_btn(g, "Group", func() -> void: _emit_tree_op("node_group", {}), "node_material")
	_add_btn(g, "Mute [M]", func() -> void: _emit_tree_op("node_mute", {"node_name": _selected_node_name}), "hide_off")
	_add_btn(g, "Pack Orb", func() -> void: pack_toggle_requested.emit(), "mesh_uvsphere")

	var cat_sec := _make_section_box(page, "Quick Add")
	_quick_add_grid = GridContainer.new()
	_quick_add_grid.columns = 2
	_quick_add_grid.add_theme_constant_override(&"h_separation", 4)
	_quick_add_grid.add_theme_constant_override(&"v_separation", 4)
	cat_sec.add_child(_quick_add_grid)
	return page


func _build_view_tab() -> VBoxContainer:
	var page := VBoxContainer.new()
	page.name = "TabView"
	page.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	page.add_theme_constant_override(&"separation", 5)

	var v_sec := _make_section_box(page, "View & Display")
	_use_nodes_chk = CheckBox.new()
	_use_nodes_chk.text = "Use Nodes"
	_use_nodes_chk.button_pressed = true
	_use_nodes_chk.add_theme_font_size_override(&"font_size", 10)
	v_sec.add_child(_use_nodes_chk)

	var wire_chk := CheckBox.new()
	wire_chk.text = "Show Socket Wire Colors"
	wire_chk.button_pressed = true
	wire_chk.add_theme_font_size_override(&"font_size", 10)
	wire_chk.toggled.connect(func(on: bool) -> void: wire_colors_toggled.emit(on))
	v_sec.add_child(wire_chk)

	_view_stats_lbl = Label.new()
	_view_stats_lbl.text = "Nodes: 0 | Links: 0"
	_view_stats_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_view_stats_lbl.add_theme_font_size_override(&"font_size", 9)
	_view_stats_lbl.add_theme_color_override(&"font_color", TEXT_DIM)
	v_sec.add_child(_view_stats_lbl)

	_add_btn(v_sec, "Pack into Node Orb", func() -> void: pack_toggle_requested.emit(), "mesh_uvsphere")
	_add_btn(v_sec, "Hide 3D Node Graph", func() -> void: hide_graph_requested.emit(), "x")
	return page


func _build_options_tab() -> VBoxContainer:
	var page := VBoxContainer.new()
	page.name = "TabOptions"
	page.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	page.add_theme_constant_override(&"separation", 5)

	var opt_sec := _make_section_box(page, "Tree Options")
	var sw_row := HBoxContainer.new()
	sw_row.add_theme_constant_override(&"separation", 4)
	opt_sec.add_child(sw_row)
	_add_btn(sw_row, "Geometry", func() -> void:
		if not _owner_object_id.is_empty():
			command_requested.emit("unpack_node_tree", _owner_object_id, {"tree_kind": "GEOMETRY"})
	, "geometry_nodes")
	_add_btn(sw_row, "Shader", func() -> void:
		if not _owner_object_id.is_empty():
			command_requested.emit("unpack_node_tree", _owner_object_id, {"tree_kind": "SHADER"})
	, "node_material")
	_add_btn(sw_row, "Compositor", func() -> void:
		command_requested.emit("unpack_node_tree", "", {"tree_kind": "COMPOSITOR"})
	, "nodetree")

	_options_info_lbl = Label.new()
	_options_info_lbl.text = "Object: -\nTree: -\nMode: GEOMETRY"
	_options_info_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_options_info_lbl.add_theme_font_size_override(&"font_size", 9)
	_options_info_lbl.add_theme_color_override(&"font_color", TEXT_DIM)
	opt_sec.add_child(_options_info_lbl)
	return page


func _rebuild_properties_list(nd: Dictionary) -> void:
	if _props_container == null:
		return
	# Keep index 0 (section header label), free the rest
	for i in range(_props_container.get_child_count() - 1, 0, -1):
		_props_container.get_child(i).queue_free()

	if nd.is_empty():
		var empty_l := Label.new()
		empty_l.text = "No active node"
		empty_l.add_theme_font_size_override(&"font_size", 9)
		empty_l.add_theme_color_override(&"font_color", TEXT_DIM)
		_props_container.add_child(empty_l)
		return

	var shown: int = 0
	# 1. Node-level Blender 5.3 Enum Dropdowns (e.g., Distribution: Multiscatter GGX, Subsurface Method, Target)
	var enums: Array = nd.get("enum_props", []) if nd.get("enum_props") is Array else []
	for ep_v in enums:
		if not (ep_v is Dictionary):
			continue
		var ep: Dictionary = ep_v as Dictionary
		var ep_id: String = str(ep.get("identifier", ""))
		var ep_name: String = str(ep.get("name", ep_id))
		var ep_val: String = str(ep.get("value", ""))
		var ep_items: Array = ep.get("items", []) if ep.get("items") is Array else []
		if ep_id.is_empty() or ep_items.is_empty():
			continue
		shown += 1
		var opt := OptionButton.new()
		opt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		opt.add_theme_font_size_override(&"font_size", 9)
		var sel_i: int = 0
		for ii in range(ep_items.size()):
			var it_v: Variant = ep_items[ii]
			if it_v is Dictionary:
				var iid: String = str(it_v.get("id", ""))
				opt.add_item(str(it_v.get("name", iid)))
				opt.set_item_metadata(opt.item_count - 1, iid)
				if iid == ep_val:
					sel_i = opt.item_count - 1
		opt.selected = sel_i
		var cap_ep_id: String = ep_id
		opt.item_selected.connect(func(idx: int) -> void:
			if not _syncing_ui:
				_emit_node_props({"enum_prop": {"identifier": cap_ep_id, "value": str(opt.get_item_metadata(idx))}})
		)
		_add_prop_row(_props_container, ep_name, opt)

	# 2. All Node Input Sockets (scrollable, zero truncation!)
	var inputs: Array = nd.get("inputs", []) if nd.get("inputs") is Array else []
	for s_v in inputs:
		if not (s_v is Dictionary):
			continue
		var s: Dictionary = s_v as Dictionary
		var sname: String = str(s.get("name", "Input"))
		var sid: String = str(s.get("identifier", sname))
		var stype: String = str(s.get("type", "VALUE")).to_upper()
		var linked: bool = bool(s.get("is_linked", false))
		var val: Variant = s.get("value", null)
		shown += 1

		if linked or stype in ["GEOMETRY", "SHADER"]:
			var badge := Label.new()
			badge.text = ("Linked" if linked else stype.capitalize())
			badge.add_theme_font_size_override(&"font_size", 9)
			badge.add_theme_color_override(&"font_color", Color(0.42, 0.90, 0.78) if linked else TEXT_DIM)
			_add_prop_row(_props_container, sname, badge)
		elif stype == "VALUE" or stype == "INT":
			var sp := SpinBox.new()
			var smin: float = float(s.get("min", -100.0))
			var smax: float = float(s.get("max", 100.0))
			sp.min_value = minf(smin, -100.0) if smin < 0.0 else smin
			sp.max_value = maxf(smax, 100.0) if smax > 1.0 else smax
			sp.step = 1.0 if stype == "INT" else 0.05
			sp.value = float(val) if (val is float or val is int) else 0.0
			sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			var capture_sid: String = sid
			var is_int: bool = (stype == "INT")
			sp.value_changed.connect(func(v: float) -> void:
				_emit_socket_value(capture_sid, int(roundf(v)) if is_int else v)
			)
			_add_prop_row(_props_container, sname, sp)
		elif stype == "BOOLEAN":
			var cb := CheckBox.new()
			cb.text = sname
			cb.button_pressed = bool(val) if val != null else false
			cb.add_theme_font_size_override(&"font_size", 9)
			var capture_sid: String = sid
			cb.toggled.connect(func(on: bool) -> void: _emit_socket_value(capture_sid, on))
			_props_container.add_child(cb)
		elif stype == "RGBA":
			var cp := ColorPickerButton.new()
			if val is Array and (val as Array).size() >= 3:
				var a: float = float(val[3]) if (val as Array).size() >= 4 else 1.0
				cp.color = Color(float(val[0]), float(val[1]), float(val[2]), a)
			else:
				cp.color = Color(0.8, 0.8, 0.8, 1.0)
			cp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			cp.custom_minimum_size = Vector2(0, 20)
			var capture_sid: String = sid
			cp.color_changed.connect(func(c: Color) -> void:
				_emit_socket_value(capture_sid, [c.r, c.g, c.b, c.a])
			)
			_add_prop_row(_props_container, sname, cp)
		elif stype == "VECTOR":
			var vec_arr: Array = val if (val is Array and (val as Array).size() >= 3) else [1.0, 1.0, 1.0]
			var vrow := HBoxContainer.new()
			vrow.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			vrow.add_theme_constant_override(&"separation", 2)
			var cur_vec: Array = [float(vec_arr[0]), float(vec_arr[1]), float(vec_arr[2])]
			var capture_sid: String = sid
			for axis_i in range(3):
				var asp := SpinBox.new()
				asp.min_value = -50.0
				asp.max_value = 50.0
				asp.step = 0.1
				asp.value = cur_vec[axis_i]
				asp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				var ci: int = axis_i
				asp.value_changed.connect(func(nv: float) -> void:
					cur_vec[ci] = nv
					_emit_socket_value(capture_sid, [cur_vec[0], cur_vec[1], cur_vec[2]])
				)
				vrow.add_child(asp)
			_add_prop_row(_props_container, sname, vrow)
		else:
			var vl := Label.new()
			vl.text = str(val) if val != null else "-"
			vl.clip_text = true
			vl.add_theme_font_size_override(&"font_size", 9)
			vl.add_theme_color_override(&"font_color", TEXT_DIM)
			_add_prop_row(_props_container, sname, vl)

	if shown == 0:
		var none_l := Label.new()
		none_l.text = "No editable inputs"
		none_l.add_theme_font_size_override(&"font_size", 9)
		none_l.add_theme_color_override(&"font_color", TEXT_DIM)
		_props_container.add_child(none_l)


func _rebuild_quick_add() -> void:
	if _quick_add_grid == null:
		return
	for ch in _quick_add_grid.get_children():
		ch.queue_free()
	var cap: int = mini(6, _catalog_data.size())
	for i in range(cap):
		var item: Variant = _catalog_data[i]
		if not (item is Dictionary):
			continue
		var idn: String = str(item.get("idname", ""))
		var lbl: String = str(item.get("label", idn))
		_add_btn(_quick_add_grid, lbl, func() -> void:
			_emit_tree_op("add_node", {"idname": idn})
		, "add")


func _update_summary_labels() -> void:
	var owner_display: String = "Scene" if (_owner_object_id.is_empty() and _tree_kind == "COMPOSITOR") else _owner_object_id
	if _view_stats_lbl != null:
		_view_stats_lbl.text = "Object: %s\nNodes: %d | Links: %d" % [owner_display, _nodes_data.size(), _links_count]
	if _options_info_lbl != null:
		_options_info_lbl.text = "Object: %s\nTree: %s\nKind: %s" % [owner_display, _tree_name, _tree_kind]


func _emit_node_props(extra: Dictionary) -> void:
	if not _can_edit_tree() or _selected_node_name.is_empty():
		return
	var payload: Dictionary = {
		"tree_kind": _tree_kind,
		"node_name": _selected_node_name,
	}
	for k in extra.keys():
		payload[k] = extra[k]
	command_requested.emit("set_node_props", _owner_object_id, payload)


func _emit_socket_value(socket_id: String, val: Variant) -> void:
	if _syncing_ui or not _can_edit_tree() or _selected_node_name.is_empty():
		return
	command_requested.emit("set_node_input", _owner_object_id, {
		"tree_kind": _tree_kind,
		"node_name": _selected_node_name,
		"socket": socket_id,
		"value": val,
	})


func _emit_tree_op(op: String, extra: Dictionary) -> void:
	if not _can_edit_tree():
		return
	var payload: Dictionary = {"tree_kind": _tree_kind}
	for k in extra.keys():
		payload[k] = extra[k]
	command_requested.emit(op, _owner_object_id, payload)


func _style_tab_button(btn: Button, active: bool) -> void:
	var bg: Color = BLENDER_BLUE if active else Color(0.11, 0.14, 0.21, 0.95)
	var bd: Color = Color(0.46, 0.84, 1.0, 0.9) if active else Color(0.22, 0.34, 0.48, 0.55)
	var st := _make_box_style(bg, bd, 3)
	btn.add_theme_stylebox_override(&"normal", st)
	btn.add_theme_stylebox_override(&"pressed", st)
	btn.add_theme_stylebox_override(&"hover", st)
	btn.add_theme_color_override(&"font_color", Color.WHITE if active else TEXT_DIM)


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
	lbl.custom_minimum_size = Vector2(46, 0)
	lbl.clip_text = true
	lbl.add_theme_font_size_override(&"font_size", 9)
	lbl.add_theme_color_override(&"font_color", TEXT_DIM)
	hb.add_child(lbl)
	hb.add_child(ctrl)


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
