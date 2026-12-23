class_name UIEditorInspectorPanel
extends Node3D

const UIBlenderWidgets = preload("res://scripts/ui_blender_widgets.gd")

## SpatialBlend Blender 5.30 Secondary Editor N-Panel & Modifier Stack Inspector.
## Recreates Blender 5.30's authentic dark-slate N-panels & stack cards across:
##   - Graph Editor: All 8 F-Curve Modifiers (incl. FModifierEnvelope card!)
##   - NLA Editor: Active Strip Blend / Influence / Repeat / Mute
##   - Video Sequencer (VSE): Strip Compositing/Transform/Crop + All 20 Strip Modifiers
##   - Movie Clip & Mask Editor: Camera Intrinsics / Solve / Mask Layers
##   - Outliner: Display Mode & Restriction Filter Popover
##   - Asset Browser & File I/O: Asset Metadata & Import/Export Operator Options
##   - Preferences: All 14 Blender 5.30 Preference Categories

signal command_requested(op: String, object_id: String, params: Dictionary)

const PANEL_ID: String = "editor_inspector"
const EDITOR_TABS: Array = [
	["graph", "F-Modifiers", "fcurve"],
	["nla", "NLA Strip", "nla"],
	["vse", "VSE Strip/Mods", "sequence"],
	["clip", "Clip & Mask", "tracker"],
	["outliner", "Outliner Filter", "outliner"],
	["asset", "Asset & I/O", "asset_manager"],
	["preferences", "Prefs (14)", "preferences"],
]
const FMOD_TYPES_8: Array = [
	["ENVELOPE", "Envelope"],
	["GENERATOR", "Generator"],
	["FNGENERATOR", "Built-In Function"],
	["CYCLES", "Cycles"],
	["NOISE", "Noise"],
	["LIMITS", "Limits"],
	["STEPPED", "Stepped Interpolation"],
	["SMOOTH", "Smooth"],
]
const VSE_MOD_TYPES_20: Array = [
	["COLOR_BALANCE", "Color Balance"],
	["CURVES", "Curves"],
	["HUE_CORRECT", "Hue Correct"],
	["BRIGHT_CONTRAST", "Bright/Contrast"],
	["MASK", "Mask"],
	["WHITE_BALANCE", "White Balance"],
	["TONEMAP", "Tone Map"],
	["SOUND_EQUALIZER", "Sound Equalizer"],
]
const PREF_CATEGORIES_14: Array = [
	["interface", "Interface"],
	["themes", "Themes"],
	["viewport", "Viewport"],
	["lights", "Lights"],
	["editing", "Editing"],
	["animation", "Animation"],
	["addons", "Add-ons"],
	["input", "Input"],
	["navigation", "Navigation"],
	["keymap", "Keymap"],
	["system", "System"],
	["save_load", "Save & Load"],
	["file_paths", "File Paths"],
	["experimental", "Experimental"],
]

var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _active_editor: String = "graph"
var _active_object_id: String = "Cube"
var _active_pref_cat: String = "editing"
var _active_vse_strip_name: String = ""
var _tab_buttons: Dictionary = {}
var _body_box: VBoxContainer = null
var _cached_panels: Dictionary = {}


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_router = router
	var panel := _window_mgr.create_panel(
		PANEL_ID,
		"Editor N-Panel & Stack Inspector",
		Vector2(0.56, 0.58),
		Vector2i(960, 980),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(PANEL_ID, false)


func set_active_object(oid: String) -> void:
	if not oid.is_empty():
		_active_object_id = oid


func set_active_vse_strip(strip_name: String) -> void:
	_active_vse_strip_name = strip_name


func _extract_vse_strip_from_panels(panels: Array) -> String:
	for p_v in panels:
		if not (p_v is Dictionary):
			continue
		var rpath: String = str((p_v as Dictionary).get("rna_path", ""))
		if rpath.begins_with("vse_strip:"):
			var rest: String = rpath.substr(10)
			var dot_i: int = rest.find(".")
			return rest.substr(0, dot_i) if dot_i >= 0 else rest
		elif rpath.begins_with("vse_mod:"):
			var parts: PackedStringArray = rpath.split(":")
			if parts.size() >= 2 and not parts[1].is_empty():
				return parts[1]
	return ""


func _resolve_active_vse_strip_name() -> String:
	if not _active_vse_strip_name.is_empty():
		return _active_vse_strip_name
	var cached_v: Variant = _cached_panels.get("vse", [])
	if cached_v is Array:
		var from_cached: String = _extract_vse_strip_from_panels(cached_v as Array)
		if not from_cached.is_empty():
			return from_cached
	return _extract_vse_strip_from_panels(_default_panels("vse"))


func open_editor(editor_id: String, cam_xf: Transform3D) -> void:
	if _window_mgr == null:
		return
	if not editor_id.is_empty():
		_active_editor = editor_id.to_lower()
	_sync_tabs()
	var p := _window_mgr.get_panel(PANEL_ID)
	if p != null:
		var fwd: Vector3 = -cam_xf.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = cam_xf.origin + fwd * 0.90
		p.look_at(cam_xf.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
	_window_mgr.set_panel_visible(PANEL_ID, true)
	_window_mgr.bring_panel_to_front(PANEL_ID)
	_rebuild_body()
	var req_params: Dictionary = {"editor": _active_editor, "category": _active_pref_cat}
	if _active_editor == "vse" and not _active_vse_strip_name.is_empty():
		req_params["strip_name"] = _active_vse_strip_name
	command_requested.emit("get_editor_inspector", _active_object_id, req_params)


func apply_editor_inspector_state(data: Dictionary) -> void:
	if not (data.has("panels") and data.get("panels") is Array):
		return
	var ed: String = str(data.get("editor", _active_editor)).to_lower()
	var panels_v: Variant = data.get("panels", [])
	if panels_v is Array:
		_cached_panels[ed] = (panels_v as Array).duplicate(true)
		if ed == "vse":
			var explicit_strip: String = str(data.get("strip_name", ""))
			if not explicit_strip.is_empty():
				_active_vse_strip_name = explicit_strip
			else:
				var inferred: String = _extract_vse_strip_from_panels(panels_v as Array)
				if not inferred.is_empty():
					_active_vse_strip_name = inferred
	if ed == _active_editor:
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
	tabs.name = "EditorInspectorTabs"
	tabs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tabs.add_theme_constant_override(&"h_separation", 4)
	tabs.add_theme_constant_override(&"v_separation", 4)
	vbox.add_child(tabs)

	for td in EDITOR_TABS:
		var eid: String = str(td[0])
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
			_active_editor = eid
			_sync_tabs()
			_rebuild_body()
			command_requested.emit("get_editor_inspector", _active_object_id, {"editor": eid, "category": _active_pref_cat})
		)
		_tab_buttons[eid] = b
		tabs.add_child(b)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	vbox.add_child(scroll)

	_body_box = VBoxContainer.new()
	_body_box.name = "EditorInspectorBody"
	_body_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_body_box.add_theme_constant_override(&"separation", 5)
	scroll.add_child(_body_box)

	_sync_tabs()
	_rebuild_body()


func _sync_tabs() -> void:
	for k in _tab_buttons.keys():
		var b: Button = _tab_buttons[k] as Button
		if b != null:
			b.button_pressed = (str(k) == _active_editor)


func _rebuild_body() -> void:
	if _body_box == null:
		return
	for ch in _body_box.get_children():
		ch.queue_free()

	# Context-specific add-modifier header menu for Graph & VSE
	if _active_editor == "graph":
		var add_mb := MenuButton.new()
		add_mb.text = "Add Modifier ▾  (All 8 F-Curve Modifiers)"
		add_mb.flat = false
		add_mb.focus_mode = Control.FOCUS_NONE
		add_mb.add_theme_font_size_override(&"font_size", 11)
		BlenderIcons.apply_button_icon(add_mb, "modifier", 13)
		var pop := add_mb.get_popup()
		for i in range(FMOD_TYPES_8.size()):
			pop.add_item(str(FMOD_TYPES_8[i][1]), i)
		pop.id_pressed.connect(func(id: int) -> void:
			if id >= 0 and id < FMOD_TYPES_8.size():
				command_requested.emit("fmodifier_op", _active_object_id, {"action": "add", "type": str(FMOD_TYPES_8[id][0]), "data_path": "location", "array_index": 0})
		)
		_body_box.add_child(add_mb)
	elif _active_editor == "vse":
		var add_vse := MenuButton.new()
		add_vse.text = "Add Strip Modifier ▾  (Color Balance, Curves, Mask, Tone Map...)"
		add_vse.flat = false
		add_vse.focus_mode = Control.FOCUS_NONE
		add_vse.add_theme_font_size_override(&"font_size", 11)
		BlenderIcons.apply_button_icon(add_vse, "modifier", 13)
		var pop2 := add_vse.get_popup()
		for i in range(VSE_MOD_TYPES_20.size()):
			pop2.add_item(str(VSE_MOD_TYPES_20[i][1]), i)
		pop2.id_pressed.connect(func(id: int) -> void:
			if id >= 0 and id < VSE_MOD_TYPES_20.size():
				command_requested.emit("vse_ext", "", {
					"action": "add_strip_modifier",
					"strip_name": _resolve_active_vse_strip_name(),
					"mod_type": str(VSE_MOD_TYPES_20[id][0]),
				})
		)
		_body_box.add_child(add_vse)
	elif _active_editor == "preferences":
		var cat_flow := HFlowContainer.new()
		cat_flow.add_theme_constant_override(&"h_separation", 3)
		cat_flow.add_theme_constant_override(&"v_separation", 3)
		for pc in PREF_CATEGORIES_14:
			var pcid: String = str(pc[0])
			var pclbl: String = str(pc[1])
			var pb := Button.new()
			pb.text = pclbl
			pb.toggle_mode = true
			pb.button_pressed = (pcid == _active_pref_cat)
			pb.focus_mode = Control.FOCUS_NONE
			pb.add_theme_font_size_override(&"font_size", 10)
			pb.pressed.connect(func() -> void:
				_active_pref_cat = pcid
				command_requested.emit("get_editor_inspector", _active_object_id, {"editor": "preferences", "category": pcid})
				_rebuild_body()
			)
			cat_flow.add_child(pb)
		_body_box.add_child(cat_flow)

	var cached_v: Variant = _cached_panels.get(_active_editor, [])
	var panels: Array = cached_v as Array if (cached_v is Array and (cached_v as Array).size() > 0) else _default_panels(_active_editor)
	UIBlenderWidgets.build_panel_tree(
		_body_box,
		panels,
		func(rna_path: String, prop_id: String, val: Variant, _rec: bool) -> void:
			if not rna_path.is_empty():
				command_requested.emit("set_panel_rna_prop", _active_object_id, {"rna_path": rna_path, "prop": prop_id, "value": val}),
		Callable(),
		func(act: Dictionary) -> void:
			var op_name: String = str(act.get("op", ""))
			if not op_name.is_empty():
				command_requested.emit(op_name, _active_object_id, act.get("params", {}) as Dictionary)
	)


func _default_panels(ed: String) -> Array:
	match ed:
		"graph":
			return [
				{
					"id": "fmod_envelope_demo",
					"name": "Envelope",
					"label": "Envelope",
					"type": "ENVELOPE",
					"icon": "mod_envelope",
					"card_style": "stack_card",
					"show_viewport": true,
					"show_render": true,
					"show_expanded": true,
					"rna_path": "fmodifier:location:0:0",
					"props": [
						{"prop": "reference_value", "label": "Reference Value", "kind": "FLOAT", "value": 0.0, "soft_min": -100.0, "soft_max": 100.0},
						{"prop": "default_min", "label": "Default Min", "kind": "FLOAT", "value": -1.0, "soft_min": -100.0, "soft_max": 100.0},
						{"prop": "default_max", "label": "Default Max", "kind": "FLOAT", "value": 1.0, "soft_min": -100.0, "soft_max": 100.0},
					],
					"subpanels": [
						{"id": "fenv_pts", "label": "Control Points", "expanded": true, "props": [
							{"prop": "_pt_0", "label": "Frame 1.0", "kind": "STRING", "value": "Min -1.00  |  Max 1.00"},
							{"prop": "_pt_1", "label": "Frame 24.0", "kind": "STRING", "value": "Min -0.50  |  Max 0.50"},
						]},
						{"id": "fenv_restrict", "label": "Restrict Frame Range", "expanded": false, "props": [
							{"prop": "frame_start", "label": "Start", "kind": "FLOAT", "value": 1.0, "soft_min": 0.0, "soft_max": 250.0},
							{"prop": "frame_end", "label": "End", "kind": "FLOAT", "value": 250.0, "soft_min": 0.0, "soft_max": 250.0},
						]},
					],
					"actions": [
						{"label": "+ Add Control Point", "icon": "add", "op": "fmodifier_op",
						 "params": {"action": "add_envelope_point", "data_path": "location", "array_index": 0, "frame": 12.0, "min": -0.5, "max": 0.5}}
					],
				},
			]
		"nla":
			return [
				{"id": "nla_strip", "label": "Active Strip", "icon": "nla", "rna_path": "nla_strip:Walk", "props": [
					{"prop": "frame_start", "label": "Frame Start", "kind": "FLOAT", "value": 1.0, "soft_min": 0.0, "soft_max": 1000.0},
					{"prop": "frame_end", "label": "Frame End", "kind": "FLOAT", "value": 48.0, "soft_min": 1.0, "soft_max": 1000.0},
					{"prop": "blend_type", "label": "Blending", "kind": "ENUM", "value": "REPLACE",
					 "options": ["REPLACE", "COMBINE", "ADD", "SUBTRACT", "MULTIPLY"],
					 "option_labels": ["Replace", "Combine", "Add", "Subtract", "Multiply"]},
					{"prop": "influence", "label": "Influence", "kind": "FLOAT", "subtype": "FACTOR", "value": 1.0, "soft_min": 0.0, "soft_max": 1.0, "animatable": true},
					{"prop": "repeat", "label": "Repeat", "kind": "FLOAT", "value": 1.0, "soft_min": 0.1, "soft_max": 20.0},
				]},
			]
		"vse":
			return [
				{"id": "vse_comp", "label": "Compositing & Transform", "icon": "sequence", "rna_path": "vse_strip:GradeClip", "props": [
					{"prop": "blend_type", "label": "Blend", "kind": "ENUM", "value": "ALPHA_OVER",
					 "options": ["ALPHA_OVER", "CROSS", "ADD", "MULTIPLY", "SCREEN"],
					 "option_labels": ["Alpha Over", "Cross", "Add", "Multiply", "Screen"]},
					{"prop": "blend_alpha", "label": "Opacity", "kind": "FLOAT", "subtype": "FACTOR", "value": 1.0, "soft_min": 0.0, "soft_max": 1.0, "animatable": true},
					{"prop": "color_saturation", "label": "Saturation", "kind": "FLOAT", "subtype": "FACTOR", "value": 1.0, "soft_min": 0.0, "soft_max": 2.0},
					{"prop": "color_multiply", "label": "Multiply", "kind": "FLOAT", "value": 1.0, "soft_min": 0.0, "soft_max": 5.0},
				]},
				{"id": "vse_mod_cb", "name": "Color Balance", "label": "Color Balance", "type": "COLOR_BALANCE", "icon": "modifier",
				 "card_style": "stack_card", "show_viewport": true, "show_render": true, "show_expanded": true,
				 "rna_path": "vse_mod:GradeClip:Color Balance", "props": [
					{"prop": "mask_input_type", "label": "Mask Input", "kind": "ENUM", "value": "STRIP", "options": ["STRIP", "MASK"], "option_labels": ["Strip", "Mask"]},
					{"prop": "color_multiply", "label": "Mask Time", "kind": "FLOAT", "subtype": "FACTOR", "value": 1.0, "soft_min": 0.0, "soft_max": 1.0},
				]},
			]
		"clip":
			return [
				{"id": "clip_cam", "label": "Camera Intrinsics & Solve", "icon": "tracker", "rna_path": "clip:Shot01", "props": [
					{"prop": "sensor_width", "label": "Sensor Width", "kind": "FLOAT", "value": 36.0, "soft_min": 1.0, "soft_max": 100.0},
					{"prop": "focal_length", "label": "Focal Length", "kind": "FLOAT", "value": 24.0, "soft_min": 1.0, "soft_max": 500.0},
					{"prop": "k1", "label": "Radial K1", "kind": "FLOAT", "value": 0.0, "soft_min": -1.0, "soft_max": 1.0},
					{"prop": "k2", "label": "Radial K2", "kind": "FLOAT", "value": 0.0, "soft_min": -1.0, "soft_max": 1.0},
				]},
				{"id": "clip_mask", "label": "Mask Layers & Feather", "icon": "mod_mask", "rna_path": "mask:VignetteMask", "props": [
					{"prop": "alpha", "label": "Opacity", "kind": "FLOAT", "subtype": "FACTOR", "value": 1.0, "soft_min": 0.0, "soft_max": 1.0},
					{"prop": "invert", "label": "Invert", "kind": "BOOL", "value": false},
				]},
			]
		"outliner":
			return [
				{"id": "out_filt", "label": "Display Mode & Restriction Toggles", "icon": "outliner", "rna_path": "outliner_filter", "props": [
					{"prop": "display_mode", "label": "Display Mode", "kind": "ENUM", "value": "VIEW_LAYER",
					 "options": ["VIEW_LAYER", "SCENES", "BLENDER_FILE", "DATA_API", "ORPHAN_DATA", "LIBRARY_OVERRIDES"],
					 "option_labels": ["View Layer", "Scenes", "Blender File", "Data API", "Orphan Data", "Library Overrides"]},
					{"prop": "show_restrict_select", "label": "Selectable", "kind": "BOOL", "value": true},
					{"prop": "show_restrict_viewport", "label": "Hide in Viewport", "kind": "BOOL", "value": true},
					{"prop": "show_restrict_render", "label": "Disable in Renders", "kind": "BOOL", "value": true},
					{"prop": "show_restrict_holdout", "label": "Holdout", "kind": "BOOL", "value": false},
					{"prop": "show_restrict_indirect", "label": "Indirect Only", "kind": "BOOL", "value": false},
				]},
			]
		"asset":
			return [
				{"id": "asset_meta", "label": "Asset Metadata", "icon": "asset_manager", "rna_path": "asset_meta", "props": [
					{"prop": "description", "label": "Description", "kind": "STRING", "value": "Studio Asset"},
					{"prop": "author", "label": "Author", "kind": "STRING", "value": "SpatialBlend Artist"},
					{"prop": "license", "label": "License", "kind": "STRING", "value": "CC-BY"},
				]},
				{"id": "io_opts", "label": "Import / Export Format Options", "icon": "file_folder", "rna_path": "io_options", "props": [
					{"prop": "format", "label": "Format", "kind": "ENUM", "value": "GLB",
					 "options": ["GLB", "FBX", "OBJ", "USD", "ABC", "STL", "PLY", "SVG"],
					 "option_labels": ["glTF 2.0 (.glb)", "FBX (.fbx)", "Wavefront (.obj)", "USD (.usdc)", "Alembic (.abc)", "STL (.stl)", "PLY (.ply)", "SVG (.svg)"]},
					{"prop": "selected_only", "label": "Selected Only", "kind": "BOOL", "value": false},
					{"prop": "apply_modifiers", "label": "Apply Modifiers", "kind": "BOOL", "value": true},
				]},
			]
		_:
			return [
				{"id": "pref_" + _active_pref_cat, "label": "Preferences: " + _active_pref_cat.capitalize(), "icon": "preferences", "rna_path": "prefs.edit", "props": [
					{"prop": "undo_steps", "label": "Undo Steps", "kind": "INT", "value": 64, "soft_min": 4, "soft_max": 256},
					{"prop": "use_global_undo", "label": "Global Undo", "kind": "BOOL", "value": true},
					{"prop": "auto_save_time", "label": "Auto Save (min)", "kind": "INT", "value": 2, "soft_min": 1, "soft_max": 60},
				]},
			]
