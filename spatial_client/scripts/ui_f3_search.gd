class_name UIF3SearchPanel
extends Node3D

## SpatialBlend v2 — F3 Operator Search & Blender 5.3 Tools spatial panel.
## Curated local catalog + live host search; category tabs; click emits command_requested.

signal command_requested(op: String, object_id: String, params: Dictionary)
signal action_triggered(action_id: String)

const PANEL_ID: String = "f3_search"
const PANEL_TITLE: String = "F3 Operator Search & Blender 5.3 Tools"
const PANEL_SIZE: Vector2i = Vector2i(1060, 740)
const PANEL_ANCHOR: Vector2 = Vector2(0.68, 0.48)
const RESULT_LIMIT: int = 120

const CATEGORIES: Array[String] = [
	"All", "Add Objects", "Mesh/UV", "GP3", "Sculpt/Hair",
	"Anim/Rig/F-Mod", "Physics", "Render/Freestyle", "VSE/Clip/Mask", "Scene/Files",
]

# op, label, category, params
const CATALOG: Array = [
	# --- Add Objects ---
	["object.hair_curves_add", "Add Hair Curves", "Add Objects", {}],
	["object.nurbs_surface_add", "Add NURBS Surface", "Add Objects", {}],
	["object.metaball_add", "Add Metaball", "Add Objects", {}],
	["object.text_add", "Add 3D Text", "Add Objects", {}],
	["object.pointcloud_add", "Add Point Cloud", "Add Objects", {}],
	["object.volume_add", "Add Volume", "Add Objects", {}],
	["object.lattice_add", "Add Lattice", "Add Objects", {}],
	["object.empty_add", "Add Empty", "Add Objects", {}],
	["object.lightprobe_add", "Add Light Probe", "Add Objects", {}],
	["object.speaker_add", "Add Speaker", "Add Objects", {}],
	# --- Mesh/UV ---
	["mesh.cleanup", "Mesh Clean Up", "Mesh/UV", {}],
	["mesh.convex_hull", "Convex Hull", "Mesh/UV", {}],
	["mesh.symmetrize", "Symmetrize", "Mesh/UV", {}],
	["mesh.grid_fill", "Grid Fill", "Mesh/UV", {}],
	["mesh.poke", "Poke Faces", "Mesh/UV", {}],
	["mesh.tris_to_quads", "Tris to Quads", "Mesh/UV", {}],
	["mesh.spin", "Spin", "Mesh/UV", {}],
	["mesh.shrink_fatten", "Shrink / Fatten", "Mesh/UV", {}],
	["uv.relax", "UV Relax", "Mesh/UV", {}],
	["uv.udim_tile", "UV UDIM Tile", "Mesh/UV", {}],
	# --- GP3 ---
	["gp3.line", "GP3 Line", "GP3", {}],
	["gp3.box", "GP3 Box", "GP3", {}],
	["gp3.circle", "GP3 Circle", "GP3", {}],
	["gp3.arc", "GP3 Arc", "GP3", {}],
	["gp3.trace_image", "GP3 Trace Image", "GP3", {}],
	["gp3.outline", "GP3 Outline", "GP3", {}],
	["gp3.simplify", "GP3 Simplify", "GP3", {}],
	# --- Sculpt/Hair ---
	["sculpt.mesh_filter", "Sculpt Mesh Filter", "Sculpt/Hair", {}],
	["sculpt.cloth_filter", "Sculpt Cloth Filter", "Sculpt/Hair", {}],
	["sculpt.multires", "Sculpt Multires", "Sculpt/Hair", {}],
	["sculpt.hair_comb", "Hair Comb", "Sculpt/Hair", {}],
	# --- Anim/Rig/F-Mod ---
	["armature.bendy_bones", "Bendy Bones", "Anim/Rig/F-Mod", {}],
	["anim.breakdowner", "Breakdowner", "Anim/Rig/F-Mod", {}],
	["fmod.fcurve_envelope_add", "Add F-Curve Envelope Modifier", "Anim/Rig/F-Mod", {}],
	["anim.marker_add", "Add Marker", "Anim/Rig/F-Mod", {}],
	# --- Physics ---
	["physics.fluid_liquid", "Mantaflow Fluid (Liquid)", "Physics", {}],
	["physics.fluid_gas", "Mantaflow Fluid (Gas)", "Physics", {}],
	["physics.dynamic_paint", "Dynamic Paint", "Physics", {}],
	["physics.force_wind", "Wind Force Field", "Physics", {}],
	["physics.force_vortex", "Vortex Force Field", "Physics", {}],
	["physics.hair_particles", "Hair Particles", "Physics", {}],
	["physics.rigidbody_hinge", "Hinge RB Constraint", "Physics", {}],
	# --- Render/Freestyle ---
	["render.cycles_bake_ao", "Cycles Bake AO", "Render/Freestyle", {}],
	["render.freestyle_enable", "Freestyle Enable", "Render/Freestyle", {}],
	["render.color_mgmt_agx", "Color Mgmt AgX", "Render/Freestyle", {}],
	["render.light_linking", "Light Linking", "Render/Freestyle", {}],
	# --- VSE/Clip/Mask ---
	["vse.add_glow", "VSE Add Glow", "VSE/Clip/Mask", {}],
	["vse.crossfade", "VSE Crossfade", "VSE/Clip/Mask", {}],
	["vse.strip_modifier", "VSE Strip Modifier", "VSE/Clip/Mask", {}],
	["vse.preview", "VSE Preview", "VSE/Clip/Mask", {}],
	["clip.solve_camera", "Clip Solve Camera", "VSE/Clip/Mask", {}],
	["clip.stabilize_2d", "Clip 2D Stabilize", "VSE/Clip/Mask", {}],
	["clip.create_mask", "Clip Create Mask", "VSE/Clip/Mask", {}],
	# --- Scene/Files ---
	["file.link", "Link", "Scene/Files", {}],
	["file.append", "Append", "Scene/Files", {}],
	["rig.rigify_human_metarig", "Rigify Human Meta-Rig", "Scene/Files", {}],
]

var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _active_object_id: String = ""
var _category: String = "All"
var _query: String = ""
var _help_open: bool = false
var _cat_buttons: Dictionary = {}
var _result_list: VBoxContainer = null
var _search_edit: LineEdit = null
var _status_lbl: Label = null
var _help_box: RichTextLabel = null


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_router = router
	var panel := _window_mgr.create_panel(PANEL_ID, PANEL_TITLE, PANEL_ANCHOR, PANEL_SIZE, false)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(PANEL_ID, false)


func set_active_object(oid: String) -> void:
	_active_object_id = oid
	_update_status()


func open_panel(cam_xf: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p := _window_mgr.get_panel(PANEL_ID)
	if p == null:
		return
	var fwd: Vector3 = -cam_xf.basis.z
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
	p.global_position = cam_xf.origin + fwd * 0.92 + Vector3(0.0, 0.04, 0.0)
	p.look_at(cam_xf.origin, Vector3.UP)
	p.rotate_object_local(Vector3.UP, PI)
	p.is_pinned = true
	_window_mgr.set_panel_visible(PANEL_ID, true)
	_window_mgr.bring_panel_to_front(PANEL_ID)
	if _search_edit != null:
		_search_edit.grab_focus()


func apply_f3_results(data: Dictionary) -> void:
	var rv: Variant = data.get("items", data.get("results", data.get("operators", [])))
	var host: Array = rv if rv is Array else []
	_rebuild_results(host)
	_update_status(host.size())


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

	var top := HBoxContainer.new()
	top.name = "F3SearchBar"
	top.add_theme_constant_override(&"separation", 4)
	vbox.add_child(top)

	_search_edit = LineEdit.new()
	_search_edit.placeholder_text = "Search operators, tools, Blender 5.3 actions…"
	_search_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_search_edit.custom_minimum_size = Vector2(0, 30)
	_search_edit.add_theme_font_size_override(&"font_size", 13)
	_search_edit.text_changed.connect(_on_search_changed)
	top.add_child(_search_edit)

	var help_b := _make_btn("Help", "help", func() -> void: _toggle_help())
	help_b.toggle_mode = true
	top.add_child(help_b)

	var tabs := HFlowContainer.new()
	tabs.name = "F3CategoryTabs"
	tabs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tabs.add_theme_constant_override(&"h_separation", 3)
	tabs.add_theme_constant_override(&"v_separation", 3)
	vbox.add_child(tabs)
	for c in CATEGORIES:
		var b := Button.new()
		b.text = c
		b.toggle_mode = true
		b.focus_mode = Control.FOCUS_NONE
		b.custom_minimum_size = Vector2(0, 26)
		b.add_theme_font_size_override(&"font_size", 11)
		b.button_pressed = (c == _category)
		b.pressed.connect(func() -> void: _set_category(c))
		_cat_buttons[c] = b
		tabs.add_child(b)

	_help_box = RichTextLabel.new()
	_help_box.bbcode_enabled = true
	_help_box.fit_content = true
	_help_box.custom_minimum_size = Vector2(0, 0)
	_help_box.visible = false
	_help_box.add_theme_font_size_override(&"normal_font_size", 11)
	_help_box.text = "[b]F3 Search[/b] — type to filter the curated Blender 5.3 catalog; the query is also forwarded to the host.\n[b]Diagnostics[/b] — host results merge into the list. Click any row to run it on the active object."
	vbox.add_child(_help_box)

	_status_lbl = Label.new()
	_status_lbl.text = "Object: — | Category: All | 0 results"
	_status_lbl.add_theme_font_size_override(&"font_size", 11)
	_status_lbl.add_theme_color_override(&"font_color", Color(0.55, 0.88, 1.0))
	vbox.add_child(_status_lbl)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	vbox.add_child(scroll)

	_result_list = VBoxContainer.new()
	_result_list.name = "F3Results"
	_result_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_result_list.add_theme_constant_override(&"separation", 2)
	scroll.add_child(_result_list)

	_rebuild_results([])


func _on_search_changed(new_text: String) -> void:
	_query = new_text.strip_edges()
	_rebuild_results([])
	command_requested.emit("f3_search", _active_object_id, {"query": _query, "category": _category})


func _set_category(c: String) -> void:
	_category = c
	for k in _cat_buttons.keys():
		var b: Button = _cat_buttons[k] as Button
		if b != null:
			b.button_pressed = (str(k) == c)
	_rebuild_results([])


func _toggle_help() -> void:
	_help_open = not _help_open
	if _help_box != null:
		_help_box.visible = _help_open


func _rebuild_results(host: Array) -> void:
	if _result_list == null:
		return
	for ch in _result_list.get_children():
		ch.queue_free()
	var shown: int = 0
	for entry_v in CATALOG:
		if shown >= RESULT_LIMIT:
			break
		var entry: Array = entry_v as Array
		var op: String = str(entry[0])
		var label: String = str(entry[1])
		var cat: String = str(entry[2])
		var params: Dictionary = entry[3] as Dictionary
		if _category != "All" and cat != _category:
			continue
		if not _query.is_empty() and not _matches(label, op, _query):
			continue
		_result_list.add_child(_make_row(op, label, cat, params))
		shown += 1
	for hv in host:
		if shown >= RESULT_LIMIT:
			break
		if not (hv is Dictionary):
			continue
		var hd: Dictionary = hv as Dictionary
		var hop: String = str(hd.get("op", hd.get("id", "")))
		if hop.is_empty():
			continue
		var hlabel: String = str(hd.get("label", hd.get("name", hop)))
		var hcat: String = str(hd.get("category", "Host"))
		if _category != "All" and hcat != _category:
			continue
		if not _query.is_empty() and not _matches(hlabel, hop, _query):
			continue
		var hparams: Dictionary = hd.get("params", {}) as Dictionary
		_result_list.add_child(_make_row(hop, hlabel, hcat, hparams))
		shown += 1
	_update_status(shown)


func _matches(label: String, op: String, q: String) -> bool:
	var lq: String = q.to_lower()
	return label.to_lower().contains(lq) or op.to_lower().contains(lq)


func _make_row(op: String, label: String, cat: String, params: Dictionary) -> Control:
	var b := Button.new()
	b.text = "%s   ·   %s" % [label, cat]
	b.alignment = HORIZONTAL_ALIGNMENT_LEFT
	b.focus_mode = Control.FOCUS_NONE
	b.custom_minimum_size = Vector2(0, 26)
	b.add_theme_font_size_override(&"font_size", 12)
	b.tooltip_text = op
	b.pressed.connect(func() -> void:
		if op.contains("."):
			command_requested.emit("dispatch_f3_op", _active_object_id, {"f3_op": op, "params": params})
		else:
			command_requested.emit(op, _active_object_id, params)
		action_triggered.emit(op)
	)
	return b


func _update_status(shown: int = -1) -> void:
	if _status_lbl == null:
		return
	var oid: String = _active_object_id if not _active_object_id.is_empty() else "—"
	var n: int = shown if shown >= 0 else _result_list.get_child_count() if _result_list != null else 0
	_status_lbl.text = "Object: %s | Category: %s | %d results" % [oid, _category, n]


func _make_btn(txt: String, icon_name: String, cb: Callable) -> Button:
	var b := Button.new()
	b.text = txt
	b.focus_mode = Control.FOCUS_NONE
	b.custom_minimum_size = Vector2(0, 30)
	b.add_theme_font_size_override(&"font_size", 11)
	if not icon_name.is_empty():
		BlenderIcons.apply_button_icon(b, icon_name, 13)
	b.pressed.connect(cb)
	return b
