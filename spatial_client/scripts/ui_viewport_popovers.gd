class_name UIViewportPopovers
extends Node3D

const UIBlenderWidgets = preload("res://scripts/ui_blender_widgets.gd")

## SpatialBlend Blender 5.30 3D Viewport Header Popovers Window.
## Recreates all 8 canonical Blender 5.30 3D Viewport header popovers:
##   1. Transform Orientations   2. Transform Pivot Point   3. Snapping
##   4. Proportional Editing     5. Viewport Overlays       6. Viewport Shading
##   7. Viewport Gizmos          8. Object Type Visibility (all 16 object types)

signal command_requested(op: String, object_id: String, params: Dictionary)
signal local_viewport_option_changed(popover: String, key: String, value: Variant)

const PANEL_ID: String = "viewport_popovers"
const POPOVER_TABS: Array = [
	["orientations", "Orient", "view3d"],
	["pivot", "Pivot", "pivot_median"],
	["snapping", "Snap", "snap_on"],
	["proportional", "Prop", "xray"],
	["overlays", "Overlays", "view_ortho"],
	["shading", "Shading", "shading_solid"],
	["gizmos", "Gizmos", "gizmo"],
	["object_visibility", "Visibility", "hide_off"],
]
const OBJECT_TYPES_16: Array = [
	["MESH", "Mesh", "outliner_ob_mesh"],
	["CURVE", "Curve", "outliner_ob_curve"],
	["SURFACE", "Surface", "outliner_ob_surface"],
	["META", "Metaball", "outliner_ob_meta"],
	["FONT", "Text", "outliner_ob_font"],
	["CURVES", "Hair Curves", "outliner_ob_curves"],
	["POINTCLOUD", "Point Cloud", "outliner_ob_pointcloud"],
	["VOLUME", "Volume", "outliner_ob_volume"],
	["GREASEPENCIL", "Grease Pencil", "outliner_ob_greasepencil"],
	["ARMATURE", "Armature", "outliner_ob_armature"],
	["LATTICE", "Lattice", "outliner_ob_lattice"],
	["EMPTY", "Empty", "outliner_ob_empty"],
	["LIGHT", "Light", "outliner_ob_light"],
	["LIGHT_PROBE", "Light Probe", "outliner_ob_lightprobe"],
	["CAMERA", "Camera", "outliner_ob_camera"],
	["SPEAKER", "Speaker", "outliner_ob_speaker"],
]

var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _active_popover: String = "snapping"
var _tab_buttons: Dictionary = {}
var _body_box: VBoxContainer = null
var _title_lbl: Label = null
var _cached_states: Dictionary = {}
var _vis_state: Dictionary = {}


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_router = router
	for ot in OBJECT_TYPES_16:
		_vis_state[str(ot[0])] = {"visible": true, "selectable": true}
	var panel := _window_mgr.create_panel(
		PANEL_ID,
		"3D Viewport Popovers",
		Vector2(0.50, 0.56),
		Vector2i(860, 960),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(PANEL_ID, false)


func open_popover(popover_id: String, cam_xf: Transform3D) -> void:
	if _window_mgr == null:
		return
	if not popover_id.is_empty():
		_active_popover = popover_id.to_lower()
	_sync_tab_buttons()
	var p := _window_mgr.get_panel(PANEL_ID)
	if p != null:
		var fwd: Vector3 = -cam_xf.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = cam_xf.origin + fwd * 0.85 + Vector3(0.0, 0.04, 0.0)
		p.look_at(cam_xf.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
	_window_mgr.set_panel_visible(PANEL_ID, true)
	_window_mgr.bring_panel_to_front(PANEL_ID)
	_rebuild_body()
	command_requested.emit("get_viewport_popover", "", {"popover": _active_popover})


func apply_popover_state(data: Dictionary) -> void:
	var pop: String = str(data.get("popover", _active_popover)).to_lower()
	_cached_states[pop] = data.duplicate(true)
	if pop == _active_popover:
		_rebuild_body()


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
	vbox.add_theme_constant_override(&"separation", 6)
	margin.add_child(vbox)

	var tabs := HFlowContainer.new()
	tabs.name = "ViewportPopoverTabs"
	tabs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tabs.add_theme_constant_override(&"h_separation", 4)
	tabs.add_theme_constant_override(&"v_separation", 4)
	vbox.add_child(tabs)

	for td in POPOVER_TABS:
		var pid: String = str(td[0])
		var lbl: String = str(td[1])
		var ic: String = str(td[2])
		var b := Button.new()
		b.text = lbl
		b.toggle_mode = true
		b.focus_mode = Control.FOCUS_NONE
		b.custom_minimum_size = Vector2(0.0, 28.0)
		b.add_theme_font_size_override(&"font_size", 11)
		BlenderIcons.apply_button_icon(b, ic, 13)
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
		b.add_theme_stylebox_override(&"normal", sb_n)
		b.add_theme_stylebox_override(&"hover", sb_n)
		b.add_theme_stylebox_override(&"pressed", sb_p)
		b.pressed.connect(func() -> void:
			_active_popover = pid
			_sync_tab_buttons()
			_rebuild_body()
			command_requested.emit("get_viewport_popover", "", {"popover": pid})
		)
		_tab_buttons[pid] = b
		tabs.add_child(b)

	_title_lbl = Label.new()
	_title_lbl.text = "Snapping"
	_title_lbl.add_theme_font_size_override(&"font_size", 12)
	_title_lbl.add_theme_color_override(&"font_color", Color(0.70, 0.90, 1.0))
	vbox.add_child(_title_lbl)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	vbox.add_child(scroll)

	_body_box = VBoxContainer.new()
	_body_box.name = "ViewportPopoverBody"
	_body_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_body_box.add_theme_constant_override(&"separation", 5)
	scroll.add_child(_body_box)

	_sync_tab_buttons()
	_rebuild_body()


func _sync_tab_buttons() -> void:
	for k in _tab_buttons.keys():
		var b: Button = _tab_buttons[k] as Button
		if b != null:
			b.button_pressed = (str(k) == _active_popover)


func _rebuild_body() -> void:
	if _body_box == null:
		return
	for ch in _body_box.get_children():
		ch.queue_free()

	var state: Dictionary = _cached_states.get(_active_popover, {}) as Dictionary
	if _title_lbl != null:
		_title_lbl.text = str(state.get("title", _default_title(_active_popover)))

	if _active_popover == "object_visibility":
		_build_object_visibility_table(state)
		return

	var panels_v: Variant = state.get("panels", [])
	var panels: Array = panels_v as Array if (panels_v is Array and (panels_v as Array).size() > 0) else _default_panels(_active_popover)
	UIBlenderWidgets.build_panel_tree(
		_body_box,
		panels,
		func(rna_path: String, prop_id: String, val: Variant, _rec: bool) -> void:
			local_viewport_option_changed.emit(_active_popover, prop_id, val)
			if not rna_path.begins_with("viewport_"):
				command_requested.emit("set_panel_rna_prop", "", {"rna_path": rna_path, "prop": prop_id, "value": val}),
		Callable(),
		func(act: Dictionary) -> void:
			var op_name: String = str(act.get("op", ""))
			if not op_name.is_empty():
				command_requested.emit(op_name, "", act.get("params", {}) as Dictionary)
	)


func _build_object_visibility_table(state: Dictionary) -> void:
	var card := PanelContainer.new()
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var sb := StyleBoxFlat.new()
	sb.bg_color = UIBlenderWidgets.COLOR_CARD
	sb.border_color = UIBlenderWidgets.COLOR_BORDER
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(4)
	sb.content_margin_left = 8.0
	sb.content_margin_right = 8.0
	sb.content_margin_top = 6.0
	sb.content_margin_bottom = 6.0
	card.add_theme_stylebox_override(&"panel", sb)
	_body_box.add_child(card)

	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override(&"separation", 3)
	card.add_child(vbox)

	var hdr := HBoxContainer.new()
	var hl := Label.new()
	hl.text = "Object Type"
	hl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hl.add_theme_font_size_override(&"font_size", 11)
	hl.add_theme_color_override(&"font_color", UIBlenderWidgets.COLOR_TEXT_DIM)
	hdr.add_child(hl)
	for col_t in ["View", "Select"]:
		var cl := Label.new()
		cl.text = col_t
		cl.custom_minimum_size = Vector2(54.0, 20.0)
		cl.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		cl.add_theme_font_size_override(&"font_size", 10)
		cl.add_theme_color_override(&"font_color", UIBlenderWidgets.COLOR_TEXT_DIM)
		hdr.add_child(cl)
	vbox.add_child(hdr)

	var host_rows_v: Variant = state.get("header_toggles", [])
	var rows: Array = host_rows_v as Array if (host_rows_v is Array and (host_rows_v as Array).size() > 0) else []
	if rows.is_empty():
		for ot in OBJECT_TYPES_16:
			var oid: String = str(ot[0])
			var st: Dictionary = _vis_state.get(oid, {"visible": true, "selectable": true}) as Dictionary
			rows.append({"id": oid, "label": str(ot[1]), "icon": str(ot[2]), "visible": st["visible"], "selectable": st["selectable"]})

	for rv in rows:
		if not (rv is Dictionary):
			continue
		var rd: Dictionary = rv as Dictionary
		var oid: String = str(rd.get("id", ""))
		var rbox := HBoxContainer.new()
		rbox.add_theme_constant_override(&"separation", 4)
		var lbl_btn := Button.new()
		lbl_btn.text = str(rd.get("label", oid))
		lbl_btn.flat = true
		lbl_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		lbl_btn.focus_mode = Control.FOCUS_NONE
		lbl_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		lbl_btn.add_theme_font_size_override(&"font_size", 11)
		BlenderIcons.apply_button_icon(lbl_btn, str(rd.get("icon", "object_data")), 13)
		rbox.add_child(lbl_btn)

		var vbtn := Button.new()
		vbtn.toggle_mode = true
		vbtn.button_pressed = bool(rd.get("visible", true))
		vbtn.focus_mode = Control.FOCUS_NONE
		vbtn.custom_minimum_size = Vector2(48.0, 22.0)
		BlenderIcons.apply_button_icon(vbtn, "hide_off", 13)
		vbtn.toggled.connect(func(p: bool) -> void:
			_vis_state[oid] = {"visible": p, "selectable": bool((_vis_state.get(oid, {}) as Dictionary).get("selectable", true))}
			local_viewport_option_changed.emit("object_visibility", oid + ":visible", p)
		)
		rbox.add_child(vbtn)

		var sbtn := Button.new()
		sbtn.toggle_mode = true
		sbtn.button_pressed = bool(rd.get("selectable", true))
		sbtn.focus_mode = Control.FOCUS_NONE
		sbtn.custom_minimum_size = Vector2(48.0, 22.0)
		BlenderIcons.apply_button_icon(sbtn, "restrict_select_off", 13)
		sbtn.toggled.connect(func(p: bool) -> void:
			_vis_state[oid] = {"visible": bool((_vis_state.get(oid, {}) as Dictionary).get("visible", true)), "selectable": p}
			local_viewport_option_changed.emit("object_visibility", oid + ":selectable", p)
		)
		rbox.add_child(sbtn)
		vbox.add_child(rbox)


func _default_title(pop: String) -> String:
	match pop:
		"orientations": return "Transform Orientations"
		"pivot": return "Transform Pivot Point"
		"snapping": return "Snapping"
		"proportional": return "Proportional Editing"
		"overlays": return "Viewport Overlays"
		"shading": return "Viewport Shading"
		"gizmos": return "Viewport Gizmos"
		"object_visibility": return "Object Type Visibility"
	return "3D Viewport Popover"


func _default_panels(pop: String) -> Array:
	match pop:
		"orientations":
			return [{"id": "pop_orient", "label": "Transform Orientations", "icon": "orientation_global", "rna_path": "orientation_slot", "props": [
				{"prop": "type", "label": "Orientation", "kind": "ENUM", "value": "GLOBAL",
				 "options": ["GLOBAL", "LOCAL", "NORMAL", "GIMBAL", "VIEW", "CURSOR"],
				 "option_labels": ["Global", "Local", "Normal", "Gimbal", "View", "Cursor"]}
			]}]
		"pivot":
			return [{"id": "pop_pivot", "label": "Pivot Point", "icon": "pivot_median", "rna_path": "scene.tool_settings", "props": [
				{"prop": "transform_pivot_point", "label": "Pivot Point", "kind": "ENUM", "value": "MEDIAN_POINT",
				 "options": ["BOUNDING_BOX_CENTER", "CURSOR", "INDIVIDUAL_ORIGINS", "MEDIAN_POINT", "ACTIVE_ELEMENT"],
				 "option_labels": ["Bounding Box Center", "3D Cursor", "Individual Origins", "Median Point", "Active Element"]},
				{"prop": "use_transform_pivot_point_align", "label": "Only Locations", "kind": "BOOL", "value": false}
			]}]
		"snapping":
			return [{"id": "pop_snap", "label": "Snapping", "icon": "snap_on", "rna_path": "scene.tool_settings", "props": [
				{"prop": "use_snap", "label": "Snap Enabled", "kind": "BOOL", "value": false},
				{"prop": "snap_elements_base", "label": "Snap Target", "kind": "ENUM_FLAG", "value": ["INCREMENT"],
				 "options": ["INCREMENT", "GRID", "VERTEX", "EDGE", "FACE", "FACE_NEAREST", "VOLUME", "EDGE_MIDPOINT", "EDGE_PERPENDICULAR"],
				 "option_labels": ["Increment", "Grid", "Vertex", "Edge", "Face Project", "Face Nearest", "Volume", "Edge Center", "Edge Perp"]},
				{"prop": "snap_target", "label": "Snap Base", "kind": "ENUM", "value": "CLOSEST",
				 "options": ["CLOSEST", "CENTER", "MEDIAN", "ACTIVE"],
				 "option_labels": ["Closest", "Center", "Median", "Active"]},
				{"prop": "use_snap_align_rotation", "label": "Align Rotation", "kind": "BOOL", "value": false},
				{"prop": "use_snap_translate", "label": "Affect Move", "kind": "BOOL", "value": true},
				{"prop": "use_snap_rotate", "label": "Affect Rotate", "kind": "BOOL", "value": false},
				{"prop": "use_snap_scale", "label": "Affect Scale", "kind": "BOOL", "value": false},
			]}]
		"proportional":
			return [{"id": "pop_prop", "label": "Proportional Editing", "icon": "proportional_on", "rna_path": "scene.tool_settings", "props": [
				{"prop": "use_proportional_edit", "label": "Enabled", "kind": "BOOL", "value": false},
				{"prop": "use_proportional_connected", "label": "Connected Only", "kind": "BOOL", "value": false},
				{"prop": "use_proportional_projected", "label": "Projected (2D)", "kind": "BOOL", "value": false},
				{"prop": "proportional_edit_falloff", "label": "Falloff", "kind": "ENUM", "value": "SMOOTH",
				 "options": ["SMOOTH", "SPHERE", "ROOT", "INVERSE_SQUARE", "SHARP", "LINEAR", "CONSTANT", "RANDOM"],
				 "option_labels": ["Smooth", "Sphere", "Root", "Inverse Square", "Sharp", "Linear", "Constant", "Random"]},
				{"prop": "proportional_size", "label": "Size", "kind": "FLOAT", "subtype": "FACTOR", "value": 1.0, "soft_min": 0.01, "soft_max": 5.0},
			]}]
		"overlays":
			return [
				{"id": "pop_ov_guides", "label": "Guides", "icon": "overlay", "rna_path": "viewport_overlay", "props": [
					{"prop": "show_floor", "label": "Floor", "kind": "BOOL", "value": true},
					{"prop": "show_axis_x", "label": "Axes X", "kind": "BOOL", "value": true},
					{"prop": "show_axis_y", "label": "Axes Y", "kind": "BOOL", "value": true},
					{"prop": "show_axis_z", "label": "Axes Z", "kind": "BOOL", "value": false},
					{"prop": "grid_scale", "label": "Grid Scale", "kind": "FLOAT", "value": 1.0, "soft_min": 0.01, "soft_max": 10.0},
				]},
				{"id": "pop_ov_geo", "label": "Geometry & Edit Mesh", "rna_path": "viewport_overlay", "props": [
					{"prop": "show_wireframes", "label": "Wireframe", "kind": "BOOL", "value": false},
					{"prop": "show_face_orientation", "label": "Face Orientation", "kind": "BOOL", "value": false},
					{"prop": "show_stats", "label": "Statistics", "kind": "BOOL", "value": true},
					{"prop": "show_object_origins", "label": "Origins", "kind": "BOOL", "value": true},
					{"prop": "show_mesh_normals", "label": "Normals", "kind": "BOOL", "value": false},
				]}
			]
		"shading":
			return [{"id": "pop_shading", "label": "Viewport Shading", "icon": "shading_solid", "rna_path": "viewport_shading", "props": [
				{"prop": "type", "label": "Mode", "kind": "ENUM", "value": "MATERIAL",
				 "options": ["WIREFRAME", "SOLID", "MATERIAL", "RENDERED"],
				 "option_labels": ["Wireframe", "Solid", "Material Preview", "Rendered"]},
				{"prop": "light", "label": "Lighting", "kind": "ENUM", "value": "STUDIO",
				 "options": ["STUDIO", "MATCAP", "FLAT"], "option_labels": ["Studio", "MatCap", "Flat"]},
				{"prop": "color_type", "label": "Color", "kind": "ENUM", "value": "MATERIAL",
				 "options": ["MATERIAL", "OBJECT", "ATTRIBUTE", "SINGLE", "RANDOM"],
				 "option_labels": ["Material", "Object", "Attribute", "Single", "Random"]},
				{"prop": "show_backface_culling", "label": "Backface Culling", "kind": "BOOL", "value": false},
				{"prop": "show_xray", "label": "X-Ray", "kind": "BOOL", "value": false},
				{"prop": "xray_alpha", "label": "X-Ray Alpha", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.5, "soft_min": 0.0, "soft_max": 1.0},
				{"prop": "show_shadows", "label": "Shadow", "kind": "BOOL", "value": true},
				{"prop": "show_cavity", "label": "Cavity", "kind": "BOOL", "value": false},
			]}]
		"gizmos":
			return [{"id": "pop_gizmos", "label": "Viewport Gizmos", "icon": "gizmo", "rna_path": "viewport_gizmos", "props": [
				{"prop": "show_gizmo", "label": "Show Gizmos", "kind": "BOOL", "value": true},
				{"prop": "show_gizmo_navigate", "label": "Navigate", "kind": "BOOL", "value": true},
				{"prop": "show_gizmo_tool", "label": "Active Tool", "kind": "BOOL", "value": true},
				{"prop": "show_gizmo_object_translate", "label": "Move", "kind": "BOOL", "value": true},
				{"prop": "show_gizmo_object_rotate", "label": "Rotate", "kind": "BOOL", "value": true},
				{"prop": "show_gizmo_object_scale", "label": "Scale", "kind": "BOOL", "value": true},
				{"prop": "show_gizmo_empty", "label": "Empty", "kind": "BOOL", "value": true},
				{"prop": "show_gizmo_light", "label": "Light", "kind": "BOOL", "value": true},
				{"prop": "show_gizmo_camera", "label": "Camera", "kind": "BOOL", "value": true},
			]}]
	return []
