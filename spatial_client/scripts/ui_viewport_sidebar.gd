class_name UIViewportSidebar
extends Node3D

const UIBlenderWidgets = preload("res://scripts/ui_blender_widgets.gd")

## SpatialBlend Blender 5.30 3D Viewport N-Panel Sidebar (Item / Tool / View).
## Dynamically reflects Active Object Transform + Padlocks, Active Tool & Brush
## Settings (Sculpt / GP3 / Paint / Edit / Pose), and View / 3D Cursor settings.

signal command_requested(op: String, object_id: String, params: Dictionary)
signal local_view_setting_changed(key: String, value: Variant)

const PANEL_ID: String = "viewport_sidebar"
const SIDEBAR_TABS: Array = [
	["item", "Item", "object_data"],
	["tool", "Tool", "tool_settings"],
	["view", "View", "camera_data"],
]

var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _active_tab: String = "tool"
var _active_object_id: String = ""
var _active_mode: String = "object"
var _active_tool: String = "Select Box"
var _tab_buttons: Dictionary = {}
var _body_box: VBoxContainer = null
var _ctx_badge: Label = null
var _cached_panels: Dictionary = {}


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_router = router
	var panel := _window_mgr.create_panel(
		PANEL_ID,
		"3D Viewport Sidebar [N]",
		Vector2(0.46, 0.62),
		Vector2i(780, 1060),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(PANEL_ID, false)


func set_active_context(object_id: String, mode: String, active_tool: String = "") -> void:
	_active_object_id = object_id
	_active_mode = mode
	if not active_tool.is_empty():
		_active_tool = active_tool
	_update_badge()
	_rebuild_body()


func open_tab(tab_id: String, cam_xf: Transform3D) -> void:
	if _window_mgr == null:
		return
	if not tab_id.is_empty():
		_active_tab = tab_id.to_lower()
	_sync_tabs()
	var p := _window_mgr.get_panel(PANEL_ID)
	if p != null:
		var fwd: Vector3 = -cam_xf.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = cam_xf.origin + fwd * 0.88 + cam_xf.basis.x * 0.28
		p.look_at(cam_xf.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
	_window_mgr.set_panel_visible(PANEL_ID, true)
	_window_mgr.bring_panel_to_front(PANEL_ID)
	_rebuild_body()
	command_requested.emit("get_viewport_sidebar", _active_object_id, {"tab": _active_tab})


func toggle_panel(cam_xf: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p := _window_mgr.get_panel(PANEL_ID)
	if p != null and p.logical_visible:
		_window_mgr.set_panel_visible(PANEL_ID, false)
	else:
		open_tab(_active_tab, cam_xf)


func apply_sidebar_state(data: Dictionary) -> void:
	var tab: String = str(data.get("tab", _active_tab)).to_lower()
	var panels_v: Variant = data.get("panels", [])
	if panels_v is Array:
		_cached_panels[tab] = (panels_v as Array).duplicate(true)
	if data.has("object_id"):
		_active_object_id = str(data.get("object_id", _active_object_id))
	_update_badge()
	if tab == _active_tab:
		_rebuild_body()


func _build_ui(root: Control) -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override(&"margin_left", 6)
	margin.add_theme_constant_override(&"margin_right", 6)
	margin.add_theme_constant_override(&"margin_top", 6)
	margin.add_theme_constant_override(&"margin_bottom", 6)
	root.add_child(margin)

	var hbox := HBoxContainer.new()
	hbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	hbox.add_theme_constant_override(&"separation", 6)
	margin.add_child(hbox)

	# Left main scrollable panel area
	var main_col := VBoxContainer.new()
	main_col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	main_col.size_flags_vertical = Control.SIZE_EXPAND_FILL
	main_col.add_theme_constant_override(&"separation", 5)
	hbox.add_child(main_col)

	_ctx_badge = Label.new()
	_ctx_badge.text = "Object: — · Mode: OBJECT · Tool: Select Box"
	_ctx_badge.add_theme_font_size_override(&"font_size", 11)
	_ctx_badge.add_theme_color_override(&"font_color", Color(0.68, 0.90, 1.0))
	main_col.add_child(_ctx_badge)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	main_col.add_child(scroll)

	_body_box = VBoxContainer.new()
	_body_box.name = "ViewportSidebarBody"
	_body_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_body_box.add_theme_constant_override(&"separation", 5)
	scroll.add_child(_body_box)

	# Right vertical Blender N-Panel tab rail (Item / Tool / View)
	var rail := VBoxContainer.new()
	rail.name = "ViewportSidebarRail"
	rail.custom_minimum_size = Vector2(56.0, 0.0)
	rail.add_theme_constant_override(&"separation", 3)
	hbox.add_child(rail)

	for td in SIDEBAR_TABS:
		var tid: String = str(td[0])
		var lbl: String = str(td[1])
		var ic: String = str(td[2])
		var tb := Button.new()
		tb.text = lbl
		tb.toggle_mode = true
		tb.focus_mode = Control.FOCUS_NONE
		tb.custom_minimum_size = Vector2(54.0, 42.0)
		tb.add_theme_font_size_override(&"font_size", 11)
		BlenderIcons.apply_button_icon(tb, ic, 13)
		var sb_n := StyleBoxFlat.new()
		sb_n.bg_color = UIBlenderWidgets.COLOR_HEADER
		sb_n.border_color = UIBlenderWidgets.COLOR_BORDER
		sb_n.set_border_width_all(1)
		sb_n.set_corner_radius_all(3)
		var sb_p := StyleBoxFlat.new()
		sb_p.bg_color = UIBlenderWidgets.COLOR_ACCENT
		sb_p.border_color = UIBlenderWidgets.COLOR_ACCENT.lightened(0.2)
		sb_p.set_border_width_all(1)
		sb_p.set_corner_radius_all(3)
		tb.add_theme_stylebox_override(&"normal", sb_n)
		tb.add_theme_stylebox_override(&"hover", sb_n)
		tb.add_theme_stylebox_override(&"pressed", sb_p)
		tb.pressed.connect(func() -> void:
			_active_tab = tid
			_sync_tabs()
			_rebuild_body()
			command_requested.emit("get_viewport_sidebar", _active_object_id, {"tab": tid})
		)
		_tab_buttons[tid] = tb
		rail.add_child(tb)

	_sync_tabs()
	_rebuild_body()


func _sync_tabs() -> void:
	for k in _tab_buttons.keys():
		var b: Button = _tab_buttons[k] as Button
		if b != null:
			b.button_pressed = (str(k) == _active_tab)


func _update_badge() -> void:
	if _ctx_badge != null:
		var oid: String = _active_object_id if not _active_object_id.is_empty() else "—"
		_ctx_badge.text = "Object: %s · Mode: %s · Tool: %s" % [oid, _active_mode.to_upper(), _active_tool]


func _rebuild_body() -> void:
	if _body_box == null:
		return
	for ch in _body_box.get_children():
		ch.queue_free()

	var cached_v: Variant = _cached_panels.get(_active_tab, [])
	var panels: Array = cached_v as Array if (cached_v is Array and (cached_v as Array).size() > 0) else _default_panels(_active_tab)
	UIBlenderWidgets.build_panel_tree(
		_body_box,
		panels,
		func(rna_path: String, prop_id: String, val: Variant, _rec: bool) -> void:
			local_view_setting_changed.emit(prop_id, val)
			if not rna_path.is_empty():
				command_requested.emit("set_panel_rna_prop", _active_object_id, {"rna_path": rna_path, "prop": prop_id, "value": val}),
		func(rna_path: String, prop_id: String) -> void:
			command_requested.emit("toggle_rna_keyframe", _active_object_id, {"rna_path": rna_path, "prop": prop_id}),
		func(act: Dictionary) -> void:
			var op_name: String = str(act.get("op", ""))
			if not op_name.is_empty():
				command_requested.emit(op_name, _active_object_id, act.get("params", {}) as Dictionary)
	)
	if _active_tab == "tool":
		var falloff_sub := UIBlenderWidgets.build_collapsible_subpanel("Falloff Curve", false)
		var curve := UIBlenderWidgets.BlenderCurveControl.new()
		curve.custom_minimum_size = Vector2(0.0, 96.0)
		falloff_sub["content"].add_child(curve)
		_body_box.add_child(falloff_sub["root"])


func _default_panels(tab: String) -> Array:
	if tab == "item":
		return [
			{"id": "n_item_tf", "label": "Transform", "icon": "object_data", "rna_path": "object", "props": [
				{"prop": "location", "label": "Location", "kind": "VEC3", "value": [0.0, 0.0, 0.0], "lock_prop": "lock_location", "locks": [false, false, false], "animatable": true},
				{"prop": "rotation_euler", "label": "Rotation", "kind": "VEC3", "value": [0.0, 0.0, 0.0], "lock_prop": "lock_rotation", "locks": [false, false, false], "animatable": true},
				{"prop": "scale", "label": "Scale", "kind": "VEC3", "value": [1.0, 1.0, 1.0], "lock_prop": "lock_scale", "locks": [false, false, false], "animatable": true},
				{"prop": "dimensions", "label": "Dimensions", "kind": "VEC3", "value": [2.0, 2.0, 2.0]},
			]},
		]
	if tab == "view":
		return [
			{"id": "n_view_lens", "label": "View", "icon": "camera_data", "rna_path": "object.data", "props": [
				{"prop": "lens", "label": "Focal Length", "kind": "FLOAT", "value": 50.0, "soft_min": 10.0, "soft_max": 250.0},
				{"prop": "clip_start", "label": "Clip Start", "kind": "FLOAT", "value": 0.01, "soft_min": 0.001, "soft_max": 10.0},
				{"prop": "clip_end", "label": "End", "kind": "FLOAT", "value": 1000.0, "soft_min": 10.0, "soft_max": 10000.0},
			]},
			{"id": "n_view_cursor", "label": "3D Cursor", "icon": "cursor", "rna_path": "scene.cursor", "props": [
				{"prop": "location", "label": "Location", "kind": "VEC3", "value": [0.0, 0.0, 0.0]},
				{"prop": "rotation_euler", "label": "Rotation", "kind": "VEC3", "value": [0.0, 0.0, 0.0]},
			]},
		]
	# Default: Tool tab (Active Tool / Brush / Stroke / Symmetry / Auto-Masking / DynTopo / Options)
	return [
		{"id": "n_tool_brush", "label": "Brush Settings", "icon": "sculptmode_hlt", "rna_path": "scene.tool_settings.sculpt", "props": [
			{"prop": "radius", "label": "Radius", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.35, "soft_min": 0.01, "soft_max": 2.0, "animatable": true},
			{"prop": "strength", "label": "Strength", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.65, "soft_min": 0.0, "soft_max": 1.0, "animatable": true},
			{"prop": "hardness", "label": "Hardness", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.25, "soft_min": 0.0, "soft_max": 1.0},
			{"prop": "direction", "label": "Direction", "kind": "ENUM", "value": "ADD", "options": ["ADD", "SUBTRACT"], "option_labels": ["+ Add", "- Subtract"]},
		]},
		{"id": "n_tool_stroke", "label": "Stroke & Stabilize", "expanded": false, "rna_path": "scene.tool_settings", "props": [
			{"prop": "stroke_method", "label": "Stroke Method", "kind": "ENUM", "value": "SPACE", "options": ["SPACE", "DOTS", "DRAG_DOT", "ANCHORED", "LINE", "CURVE"], "option_labels": ["Space", "Dots", "Drag Dot", "Anchored", "Line", "Curve"]},
			{"prop": "stabilize_factor", "label": "Stabilize Factor", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.5, "soft_min": 0.0, "soft_max": 1.0},
		]},
		{"id": "n_tool_sym", "label": "Symmetry & Auto-Masking", "icon": "mod_mirror", "rna_path": "scene.tool_settings.sculpt", "props": [
			{"prop": "use_symmetry_x", "label": "Mirror X", "kind": "BOOL", "value": false},
			{"prop": "use_symmetry_y", "label": "Mirror Y", "kind": "BOOL", "value": false},
			{"prop": "use_symmetry_z", "label": "Mirror Z", "kind": "BOOL", "value": false},
			{"prop": "auto_mask_topology", "label": "Topology Auto-Mask", "kind": "BOOL", "value": false},
			{"prop": "auto_mask_face_sets", "label": "Face Sets Auto-Mask", "kind": "BOOL", "value": false},
		]},
		{"id": "n_tool_opts", "label": "Options & Remesh", "icon": "tool_settings", "expanded": false, "rna_path": "scene.tool_settings", "props": [
			{"prop": "use_mesh_automerge", "label": "Auto Merge", "kind": "BOOL", "value": false},
			{"prop": "use_transform_correct_face_attributes", "label": "Correct Face Attrs", "kind": "BOOL", "value": true},
			{"prop": "remesh_voxel_size", "label": "Voxel Size", "kind": "FLOAT", "value": 0.05, "soft_min": 0.005, "soft_max": 1.0},
		]},
	]
