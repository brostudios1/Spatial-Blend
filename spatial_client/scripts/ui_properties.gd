class_name UIPropertiesPanel
extends Node3D

const UIBlenderWidgets = preload("res://scripts/ui_blender_widgets.gd")
const UIPropertiesStacks = preload("res://scripts/ui_properties_stacks.gd")
const UIPropertiesContexts = preload("res://scripts/ui_properties_contexts.gd")

## SpatialBlend v2 — Phase 5 Properties Inspector:
##   - Modifiers Stack (with Spatial Drag-to-Slot target binding) & Material Swatches
##   - Shape Keys (Add / From Mix / Active / Value / Keyframe / Pin to RadialPuppet)
##   - Vertex Groups (auto-populates Armature bone groups for Weight Paint)
##   - Object & Bone Constraints (with Spatial Drag-to-Slot binding Object + Bone subtarget)
##   - Physics Tab (Rigid Body, Cloth presets + Pin Group, Soft Body, Collision, Stepped Bake Progress, Free Bakes)
##
## Strictly Router-Governed: zero raw Input/button polling!

signal command_requested(op: String, object_id: String, params: Dictionary)
signal drag_to_slot_bound(owner_id: String, slot_name: String, dropped_object_id: String)
signal shape_key_pinned_to_puppet(object_id: String, key_name: String)
signal weight_group_selected(object_id: String, group_name: String)
signal weight_mode_selected(mode_name: String)
signal active_color_changed(col: Color)
signal gp3_width_changed(radius: float)

var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _panel_id: String = "properties"
var _selected_id: String = ""
var _last_meta: Dictionary = {}
var _scene_object_names: Array[String] = []

var _header_label: Label = null
var _xfm_label: Label = null
var _slot_highlight_banner: Label = null
var _tabs: TabContainer = null

var _mod_box: VBoxContainer = null
var _mod_menu_host: VBoxContainer = null
var _con_menu_host: VBoxContainer = null
var _btn_add_fx: Button = null
var _catalog_cache: Dictionary = {}
var _light_cam_box: VBoxContainer = null
var _shape_box: VBoxContainer = null
var _vgroup_box: VBoxContainer = null
var _constraint_box: VBoxContainer = null
var _physics_status_lbl: Label = null
var _physics_bar: ProgressBar = null
var _cloth_pin_opt: OptionButton = null

var _active_slot_modifier: String = ""
var _active_slot_constraint: Dictionary = {} # {owner_type, bone_name, name}

# Full Blender Material & Grease Pencil / Paint Color Studio state
var _mat_color: Color = Color(0.82, 0.84, 0.88, 1.0)
var _mat_metallic: float = 0.05
var _mat_roughness: float = 0.42
var _mat_emission: float = 0.0
var _mat_transmission: float = 0.0
var _mat_tex_type: String = "solid"
var _mat_tex_scale: float = 5.0
var _gp3_width: float = 0.018
var _mat_preview_rect: ColorRect = null
var _sl_r: HSlider = null
var _sl_g: HSlider = null
var _sl_b: HSlider = null
var _sl_met: HSlider = null
var _sl_rgh: HSlider = null
var _sl_emi: HSlider = null
var _sl_trans: HSlider = null
var _sl_tscale: HSlider = null
var _mat_syncing_ui: bool = false
var _mat_slots_box: HBoxContainer = null
var _is_dragging_slider: bool = false
var _pending_refresh_meta: Dictionary = {}
var _context_rail_buttons: Dictionary = {}
var _context_rna_scroll: ScrollContainer = null
var _context_rna_box: VBoxContainer = null
var _active_context_id: String = "material"
var _context_host_cache: Dictionary = {}
var _freestyle_state: Dictionary = {}


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter = null) -> void:
	_window_mgr = window_mgr
	_router = router
	var panel: SpatialWindowManager.SpatialPanel = _window_mgr.create_panel(
		_panel_id,
		"Properties",
		Vector2(0.54, 0.58),
		Vector2i(1120, 1200),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)

	if _router != null:
		_router.drag_to_slot_dropped.connect(_on_router_drag_to_slot_dropped)


func bind_router(router: VRInputRouter) -> void:
	_router = router
	if _router != null and not _router.drag_to_slot_dropped.is_connected(_on_router_drag_to_slot_dropped):
		_router.drag_to_slot_dropped.connect(_on_router_drag_to_slot_dropped)


var _active_bone_name: String = ""


func set_active_bone_name(bname: String) -> void:
	_active_bone_name = bname


func set_scene_object_names(names: Array[String]) -> void:
	var cleaned: Array[String] = []
	for n in names:
		var s: String = str(n).strip_edges()
		if not s.is_empty() and not (s in cleaned):
			cleaned.append(s)
	cleaned.sort()
	if cleaned == _scene_object_names:
		return
	_scene_object_names = cleaned
	if not _last_meta.is_empty() and not _is_dragging_slider:
		_refresh_modifiers(_last_meta)


func open_at_tab(tab_idx: int, anchor_xform: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p: SpatialWindowManager.SpatialPanel = _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	var was_open_on_tab: bool = _window_mgr.is_panel_visible(_panel_id) and _tabs != null and _tabs.visible and _tabs.current_tab == tab_idx
	if was_open_on_tab:
		_window_mgr.set_panel_visible(_panel_id, false)
		return
	var fwd: Vector3 = -anchor_xform.basis.z
	fwd.y = 0.0
	fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
	p.global_position = anchor_xform.origin + fwd * 0.90 + Vector3(0.0, 0.04, 0.0)
	p.look_at(anchor_xform.origin, Vector3.UP)
	p.rotate_object_local(Vector3.UP, PI)
	p.is_pinned = true
	if _tabs != null:
		_tabs.visible = true
		if tab_idx >= 0 and tab_idx < _tabs.get_tab_count():
			_tabs.current_tab = tab_idx
	if _context_rna_scroll != null:
		_context_rna_scroll.visible = false
	var legacy_ctx: String = ""
	match tab_idx:
		0:
			legacy_ctx = "material"
		1:
			legacy_ctx = "modifier"
		3:
			legacy_ctx = "constraint"
		_:
			legacy_ctx = ""
	for k in _context_rail_buttons.keys():
		var b: Button = _context_rail_buttons[k] as Button
		if b != null:
			b.button_pressed = (not legacy_ctx.is_empty() and str(k) == legacy_ctx)
	_window_mgr.set_panel_visible(_panel_id, true)


## Highlight the Spatial Drag-to-Slot drop target whenever the user holds a 3D object or Bone handle.
func set_drag_target_highlighted(active: bool, held_label: String) -> void:
	if _slot_highlight_banner == null:
		return
	_slot_highlight_banner.visible = active and not _selected_id.is_empty()
	if active:
		var slot_hint: String = _active_slot_modifier
		if not _active_slot_constraint.is_empty():
			slot_hint = "Constraint '%s'.target" % str(_active_slot_constraint.get("name", ""))
		elif slot_hint.is_empty():
			slot_hint = "Target Slot"
		_slot_highlight_banner.text = "DROP '%s' -> Bind to %s" % [held_label, slot_hint]


func _on_router_drag_to_slot_dropped(dropped_object_id: String, subtarget_bone: String, world_pos: Vector3) -> void:
	try_drop_object_onto_slot(dropped_object_id, world_pos, subtarget_bone)


## Complete a Spatial Drag-to-Slot reference drop (supports both Modifier targets AND Constraint Object+Bone).
func try_drop_object_onto_slot(dropped_object_id: String, controller_world_pos: Vector3, subtarget_bone: String = "") -> bool:
	if _window_mgr == null or _selected_id.is_empty():
		return false
	var p: SpatialWindowManager.SpatialPanel = _window_mgr.get_panel(_panel_id)
	if p == null or not _window_mgr.is_panel_visible(_panel_id):
		return false
	if p.global_position.distance_to(controller_world_pos) > 0.48:
		return false

	# Prefer Constraint target slot when Constraints tab is open or active constraint exists
	var on_constraints_tab: bool = (_tabs != null and _tabs.current_tab == 3)
	if (on_constraints_tab or _active_slot_modifier.is_empty()) and not _active_slot_constraint.is_empty():
		var cname: String = str(_active_slot_constraint.get("name", ""))
		command_requested.emit("constraint_set_target", _selected_id, {
			"owner_type": str(_active_slot_constraint.get("owner_type", "OBJECT")),
			"bone_name": str(_active_slot_constraint.get("bone_name", "")),
			"name": cname,
			"slot": "target",
			"target_obj": dropped_object_id,
			"subtarget_bone": subtarget_bone,
		})
		drag_to_slot_bound.emit(_selected_id, cname, dropped_object_id + (":" + subtarget_bone if not subtarget_bone.is_empty() else ""))
		set_drag_target_highlighted(false, "")
		return true

	if not _active_slot_modifier.is_empty() and dropped_object_id != _selected_id:
		command_requested.emit("set_modifier_target", _selected_id, {
			"modifier_name": _active_slot_modifier,
			"prop": "object",
			"target_object_id": dropped_object_id,
		})
		drag_to_slot_bound.emit(_selected_id, _active_slot_modifier, dropped_object_id)
		set_drag_target_highlighted(false, "")
		return true

	return false


func update_physics_progress(prog: Dictionary) -> void:
	if _physics_status_lbl != null:
		_physics_status_lbl.text = str(prog.get("status", "Idle"))
	if _physics_bar != null:
		_physics_bar.value = clampf(float(prog.get("progress", 0.0)) * 100.0, 0.0, 100.0)


func select_properties_context(context_id: String, legacy_tab: int = -1) -> void:
	_active_context_id = context_id.to_lower()
	for k in _context_rail_buttons.keys():
		var b: Button = _context_rail_buttons[k] as Button
		if b != null:
			b.button_pressed = (str(k) == _active_context_id)
	if legacy_tab >= 0 and _tabs != null:
		_tabs.visible = true
		if _context_rna_scroll != null:
			_context_rna_scroll.visible = false
		_tabs.current_tab = legacy_tab
		return
	if _tabs != null:
		_tabs.visible = false
	if _context_rna_scroll != null:
		_context_rna_scroll.visible = true
	_rebuild_context_rna_view()
	command_requested.emit("get_properties_context", _selected_id, {"context": _active_context_id})


func apply_properties_context_state(data: Dictionary) -> void:
	var ctx: String = str(data.get("context", _active_context_id)).to_lower()
	_context_host_cache[ctx] = data.duplicate(true)
	if ctx == _active_context_id and _context_rna_scroll != null and _context_rna_scroll.visible:
		_rebuild_context_rna_view()


func apply_freestyle_state(st: Dictionary) -> void:
	var raw: Variant = st.get("state", st.get("data", st))
	var src: Dictionary = raw as Dictionary if raw is Dictionary else st
	var enabled: bool = bool(src.get("enabled", st.get("enabled", false)))
	var vls_v: Variant = src.get("view_layers", st.get("view_layers", []))
	var view_layers: Array = (vls_v as Array).duplicate(true) if vls_v is Array else []
	_freestyle_state = {"enabled": enabled, "view_layers": view_layers}
	if _context_rna_scroll != null and _context_rna_scroll.visible and (_active_context_id == "view_layer" or _active_context_id == "render"):
		_rebuild_context_rna_view()


func get_freestyle_state() -> Dictionary:
	return _freestyle_state.duplicate(true)


func _rebuild_context_rna_view() -> void:
	if _context_rna_box == null:
		return
	var host_data: Dictionary = _context_host_cache.get(_active_context_id, {}) as Dictionary
	UIPropertiesContexts.render_context_body(
		_context_rna_box,
		_active_context_id,
		host_data,
		func(rna_path: String, prop_id: String, val: Variant, _rec: bool) -> void:
			if not rna_path.is_empty():
				command_requested.emit("set_panel_rna_prop", _selected_id, {"rna_path": rna_path, "prop": prop_id, "value": val}),
		func(rna_path: String, prop_id: String) -> void:
			command_requested.emit("toggle_rna_keyframe", _selected_id, {"rna_path": rna_path, "prop": prop_id}),
		func(act: Dictionary) -> void:
			var op_name: String = str(act.get("op", ""))
			if not op_name.is_empty():
				command_requested.emit(op_name, _selected_id, act.get("params", {}) as Dictionary)
	)
	if (_active_context_id == "view_layer" or _active_context_id == "render") and not _freestyle_state.is_empty():
		var fs_panel := PanelContainer.new()
		fs_panel.name = "FreestyleStateSummary"
		var fs_vbox := VBoxContainer.new()
		fs_vbox.add_theme_constant_override(&"separation", 3)
		fs_panel.add_child(fs_vbox)
		var fs_title := Label.new()
		fs_title.text = "Freestyle NPR (%s)" % ("ON" if bool(_freestyle_state.get("enabled", false)) else "OFF")
		fs_title.add_theme_font_size_override(&"font_size", 11)
		fs_title.add_theme_color_override(&"font_color", Color(0.55, 0.88, 1.0))
		fs_vbox.add_child(fs_title)
		var vls: Array = _freestyle_state.get("view_layers", []) if _freestyle_state.get("view_layers") is Array else []
		if vls.is_empty():
			var none_lbl := Label.new()
			none_lbl.text = "View Layers: None"
			none_lbl.add_theme_font_size_override(&"font_size", 10)
			fs_vbox.add_child(none_lbl)
		else:
			for vl_v in vls:
				if not (vl_v is Dictionary):
					continue
				var vl: Dictionary = vl_v as Dictionary
				var vl_name: String = str(vl.get("name", "ViewLayer"))
				var linesets: Array = vl.get("linesets", []) if vl.get("linesets") is Array else []
				var ls_names: PackedStringArray = PackedStringArray()
				for ls_v in linesets:
					if ls_v is Dictionary:
						ls_names.append(str((ls_v as Dictionary).get("name", "LineSet")))
				var vl_lbl := Label.new()
				vl_lbl.text = "%s: %s" % [vl_name, ", ".join(ls_names) if not ls_names.is_empty() else "No LineSets"]
				vl_lbl.add_theme_font_size_override(&"font_size", 10)
				fs_vbox.add_child(vl_lbl)
		_context_rna_box.add_child(fs_panel)


func _bind_drag_guard(sl: HSlider) -> void:
	sl.drag_started.connect(func() -> void:
		_is_dragging_slider = true
	)
	sl.drag_ended.connect(func(_value_changed: bool) -> void:
		_is_dragging_slider = false
		if not _pending_refresh_meta.is_empty():
			var deferred: Dictionary = _pending_refresh_meta
			_pending_refresh_meta = {}
			refresh_for_object(deferred)
	)


func refresh_for_object(obj_meta: Dictionary) -> void:
	_last_meta = obj_meta
	_selected_id = str(obj_meta.get("object_id", ""))
	if _header_label != null:
		_header_label.text = ("PROPERTIES: " + _selected_id) if not _selected_id.is_empty() else "PROPERTIES (No Selection)"
	if _xfm_label != null:
		var p: Array = obj_meta.get("pos", [0.0, 0.0, 0.0]) if obj_meta.get("pos") is Array else [0.0, 0.0, 0.0]
		var s: Array = obj_meta.get("scale", [1.0, 1.0, 1.0]) if obj_meta.get("scale") is Array else [1.0, 1.0, 1.0]
		if p.size() == 3 and s.size() == 3:
			_xfm_label.text = "Pos (%.2f, %.2f, %.2f) | Scale (%.2f, %.2f, %.2f)" % [float(p[0]), float(p[1]), float(p[2]), float(s[0]), float(s[1]), float(s[2])]

	if _is_dragging_slider:
		_pending_refresh_meta = obj_meta
		return

	_context_host_cache.clear()

	_refresh_light_camera_inspector(obj_meta)
	_sync_material_sliders_from_meta(obj_meta)
	_refresh_material_slots(obj_meta)
	_refresh_modifiers(obj_meta)
	_refresh_shape_keys_and_vgroups(obj_meta)
	_refresh_constraints(obj_meta)
	_refresh_cloth_pin_dropdown(obj_meta)
	_refresh_physics_summary(obj_meta)

	if _context_rna_scroll != null and _context_rna_scroll.visible:
		_rebuild_context_rna_view()
		command_requested.emit("get_properties_context", _selected_id, {"context": _active_context_id})


func _refresh_material_slots(obj_meta: Dictionary) -> void:
	if _mat_slots_box == null:
		return
	for ch in _mat_slots_box.get_children():
		ch.queue_free()
	var slots: Array = obj_meta.get("material_slots", []) if obj_meta.get("material_slots") is Array else []
	var act_idx: int = int(obj_meta.get("active_material_index", 0))
	for s in slots:
		if not (s is Dictionary):
			continue
		var sidx: int = int(s.get("index", 0))
		var sname: String = str(s.get("name", "Slot %d" % (sidx + 1)))
		var sb := _mini_toggle(("%d:%s" % [sidx + 1, sname]).left(14), sidx == act_idx, func() -> void:
			if not _selected_id.is_empty():
				command_requested.emit("set_active_material_slot", _selected_id, {"slot_index": sidx})
				var pnode: Node = get_parent()
				var ng: Node = pnode.get_node_or_null("SpatialNodeGraph") if pnode != null else null
				var should_refresh_nodes: bool = (ng == null) or (ng is Node3D and (ng as Node3D).visible and not bool(ng.get("is_packed")) and str(ng.get("tree_kind")).to_upper() == "SHADER")
				if should_refresh_nodes:
					command_requested.emit("unpack_node_tree", _selected_id, {"tree_kind": "SHADER"})
		)
		_mat_slots_box.add_child(sb)
	_add_mini(_mat_slots_box, "+Slot", func() -> void:
		if not _selected_id.is_empty():
			command_requested.emit("add_material_slot", _selected_id, {})
	)
	_add_mini(_mat_slots_box, "-Slot", func() -> void:
		if not _selected_id.is_empty():
			command_requested.emit("remove_material_slot", _selected_id, {})
	)
	_add_mini(_mat_slots_box, "Assign", func() -> void:
		if not _selected_id.is_empty():
			command_requested.emit("assign_material_slot", _selected_id, {})
	)


func _refresh_physics_summary(obj_meta: Dictionary) -> void:
	if _physics_status_lbl == null:
		return
	var ph: Variant = obj_meta.get("physics", null)
	if not (ph is Dictionary) or (ph as Dictionary).is_empty():
		_physics_status_lbl.text = "Active: None"
		return
	var tags: Array[String] = []
	var pd: Dictionary = ph as Dictionary
	var rb_v: Variant = pd.get("rigid_body", null)
	if (rb_v is Dictionary and bool((rb_v as Dictionary).get("enabled", false))) or (rb_v is bool and rb_v):
		var rb_t: String = str((rb_v as Dictionary).get("rb_type", "ACTIVE")) if rb_v is Dictionary else str(pd.get("rb_type", "ACTIVE"))
		tags.append("RB:%s" % rb_t)
	var cl_v: Variant = pd.get("cloth", null)
	if (cl_v is Dictionary and bool((cl_v as Dictionary).get("enabled", false))) or (cl_v is bool and cl_v):
		tags.append("Cloth")
	var sb_v: Variant = pd.get("soft_body", null)
	if (sb_v is Dictionary and bool((sb_v as Dictionary).get("enabled", false))) or (sb_v is bool and sb_v):
		tags.append("SoftBody")
	var col_v: Variant = pd.get("collision", null)
	if (col_v is Dictionary and bool((col_v as Dictionary).get("enabled", false))) or (col_v is bool and col_v):
		tags.append("Collision")
	_physics_status_lbl.text = ("Active: " + ", ".join(tags)) if not tags.is_empty() else "Physics Idle"


func _sync_material_sliders_from_meta(obj_meta: Dictionary) -> void:
	var mat_d: Variant = obj_meta.get("material", null)
	if not (mat_d is Dictionary):
		return
	_mat_syncing_ui = true
	var c_arr: Variant = (mat_d as Dictionary).get("color", null)
	if c_arr is Array and (c_arr as Array).size() >= 3:
		_mat_color = Color(float(c_arr[0]), float(c_arr[1]), float(c_arr[2]), 1.0)
	_mat_metallic = clampf(float((mat_d as Dictionary).get("metallic", _mat_metallic)), 0.0, 1.0)
	_mat_roughness = clampf(float((mat_d as Dictionary).get("roughness", _mat_roughness)), 0.02, 1.0)
	_mat_emission = clampf(float((mat_d as Dictionary).get("emission", _mat_emission)), 0.0, 8.0)
	_mat_transmission = clampf(float((mat_d as Dictionary).get("transmission", _mat_transmission)), 0.0, 1.0)
	_mat_tex_type = str((mat_d as Dictionary).get("texture_type", _mat_tex_type))
	_mat_tex_scale = clampf(float((mat_d as Dictionary).get("texture_scale", _mat_tex_scale)), 0.5, 20.0)
	if _mat_preview_rect != null:
		_mat_preview_rect.color = _mat_color
	if _sl_r != null:
		_sl_r.set_value_no_signal(_mat_color.r)
	if _sl_g != null:
		_sl_g.set_value_no_signal(_mat_color.g)
	if _sl_b != null:
		_sl_b.set_value_no_signal(_mat_color.b)
	if _sl_met != null:
		_sl_met.set_value_no_signal(_mat_metallic)
	if _sl_rgh != null:
		_sl_rgh.set_value_no_signal(_mat_roughness)
	if _sl_emi != null:
		_sl_emi.set_value_no_signal(_mat_emission)
	if _sl_trans != null:
		_sl_trans.set_value_no_signal(_mat_transmission)
	if _sl_tscale != null:
		_sl_tscale.set_value_no_signal(_mat_tex_scale)
	_mat_syncing_ui = false


func _apply_material_and_brush_color(send_to_object: bool = true) -> void:
	if _mat_preview_rect != null:
		_mat_preview_rect.color = _mat_color
	active_color_changed.emit(_mat_color)
	if send_to_object and not _selected_id.is_empty():
		var otype: String = str(_last_meta.get("obj_type", "MESH")).to_upper()
		if otype == "LIGHT":
			command_requested.emit("set_light_props", _selected_id, {"color": [_mat_color.r, _mat_color.g, _mat_color.b]})
		elif otype != "CAMERA" and otype != "ARMATURE":
			command_requested.emit("set_material", _selected_id, {
				"color": [_mat_color.r, _mat_color.g, _mat_color.b, 1.0],
				"metallic": _mat_metallic,
				"roughness": _mat_roughness,
				"emission": _mat_emission,
				"transmission": _mat_transmission,
				"texture_type": _mat_tex_type,
				"texture_scale": _mat_tex_scale,
			})


func _refresh_light_camera_inspector(obj_meta: Dictionary) -> void:
	if _light_cam_box == null:
		return
	for ch in _light_cam_box.get_children():
		ch.queue_free()
	var otype: String = str(obj_meta.get("obj_type", "MESH")).to_upper()
	if _selected_id.is_empty() or (otype != "LIGHT" and otype != "CAMERA"):
		_light_cam_box.visible = false
		return
	_light_cam_box.visible = true

	if otype == "LIGHT":
		var hdr := Label.new()
		hdr.text = "LIGHT SETTINGS (%s)" % str(obj_meta.get("light_type", "POINT"))
		hdr.add_theme_font_size_override(&"font_size", 10)
		hdr.add_theme_color_override(&"font_color", Color(1.0, 0.86, 0.34))
		_light_cam_box.add_child(hdr)

		var type_row := HBoxContainer.new()
		type_row.add_theme_constant_override(&"separation", 4)
		_light_cam_box.add_child(type_row)
		for lt in [["POINT", "light_point"], ["AREA", "light_area"], ["SPOT", "light_data"], ["SUN", "light_sun"]]:
			var lt_str: String = str(lt[0])
			_add_mini(type_row, lt_str, func() -> void:
				command_requested.emit("set_light_props", _selected_id, {"light_type": lt_str})
			, str(lt[1]))

		var erow := HBoxContainer.new()
		_light_cam_box.add_child(erow)
		var elbl := Label.new()
		elbl.text = "Energy"
		elbl.custom_minimum_size = Vector2(56, 0)
		elbl.add_theme_font_size_override(&"font_size", 9)
		erow.add_child(elbl)
		var esl := HSlider.new()
		esl.min_value = 0.0
		esl.max_value = 1000.0
		esl.step = 5.0
		esl.value = clampf(float(obj_meta.get("energy", 150.0)), 0.0, 1000.0)
		esl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_bind_drag_guard(esl)
		esl.value_changed.connect(func(v: float) -> void:
			command_requested.emit("set_light_props", _selected_id, {"energy": v})
		)
		erow.add_child(esl)

		var crow := HBoxContainer.new()
		crow.add_theme_constant_override(&"separation", 3)
		_light_cam_box.add_child(crow)
		for preset in [
			["Warm", [1.0, 0.88, 0.72]],
			["White", [1.0, 1.0, 1.0]],
			["Cool", [0.76, 0.88, 1.0]],
			["Cyan", [0.25, 0.92, 1.0]],
			["Amber", [1.0, 0.62, 0.18]],
			["Red", [1.0, 0.25, 0.25]],
		]:
			var rgb: Array = preset[1]
			_add_mini(crow, str(preset[0]), func() -> void:
				command_requested.emit("set_light_props", _selected_id, {"color": rgb})
			)

	elif otype == "CAMERA":
		var hdr := Label.new()
		hdr.text = "CAMERA SETTINGS (%dmm)" % int(obj_meta.get("lens", 35))
		hdr.add_theme_font_size_override(&"font_size", 10)
		hdr.add_theme_color_override(&"font_color", Color(1.0, 0.86, 0.34))
		_light_cam_box.add_child(hdr)

		var lrow := HBoxContainer.new()
		_light_cam_box.add_child(lrow)
		var llbl := Label.new()
		llbl.text = "Lens mm"
		llbl.custom_minimum_size = Vector2(58, 0)
		llbl.add_theme_font_size_override(&"font_size", 9)
		lrow.add_child(llbl)
		var lsl := HSlider.new()
		lsl.min_value = 14.0
		lsl.max_value = 135.0
		lsl.step = 1.0
		lsl.value = clampf(float(obj_meta.get("lens", 35.0)), 14.0, 135.0)
		lsl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		_bind_drag_guard(lsl)
		lsl.value_changed.connect(func(v: float) -> void:
			command_requested.emit("set_camera_props", _selected_id, {"lens": v})
		)
		lrow.add_child(lsl)

		var cam_btns := HBoxContainer.new()
		cam_btns.add_theme_constant_override(&"separation", 4)
		_light_cam_box.add_child(cam_btns)
		_add_mini(cam_btns, "Set Active Camera", func() -> void:
			command_requested.emit("set_camera_props", _selected_id, {"set_active": true})
		, "camera_data")
		_add_mini(cam_btns, "Live Viewfinder", func() -> void:
			command_requested.emit("camera_preview", _selected_id, {})
		, "view_camera")


func set_catalog_items(data: Dictionary) -> void:
	var cat_name: String = str(data.get("catalog", ""))
	var items: Variant = data.get("items", [])
	if not cat_name.is_empty() and items is Array:
		_catalog_cache[cat_name + ":" + str(data.get("obj_type", ""))] = items
		_catalog_cache[cat_name] = items


func _toggle_inline_catalog(host: VBoxContainer, title: String, catalog_items: Array, on_pick: Callable) -> void:
	if host == null:
		return
	if host.get_child_count() > 0:
		for ch in host.get_children():
			ch.queue_free()
		host.visible = false
		return
	var close_cb := func() -> void:
		for ch in host.get_children():
			ch.queue_free()
		host.visible = false
	var pick_cb := func(item: Dictionary) -> void:
		close_cb.call()
		if on_pick.is_valid():
			on_pick.call(item)
	var menu: PanelContainer = UIBlenderWidgets.build_categorized_search_menu(title, catalog_items, pick_cb, close_cb)
	host.add_child(menu)
	host.visible = true


func _refresh_modifiers(obj_meta: Dictionary) -> void:
	_active_slot_modifier = ""
	if _mod_box == null:
		return
	var otype: String = str(obj_meta.get("obj_type", "MESH")).to_upper()
	if _btn_add_fx != null:
		_btn_add_fx.visible = (otype == "GREASEPENCIL")
	var emit_cb := func(op: String, oid: String, params: Dictionary) -> void:
		command_requested.emit(op, oid, params)
	var slot_cb := func(mname: String) -> void:
		_active_slot_modifier = mname
	_active_slot_modifier = UIPropertiesStacks.populate_modifiers_and_fx(_mod_box, obj_meta, _selected_id, _scene_object_names, emit_cb, slot_cb)


func _refresh_shape_keys_and_vgroups(obj_meta: Dictionary) -> void:
	if _shape_box != null:
		for ch in _shape_box.get_children():
			ch.queue_free()
		var active_sk: String = str(obj_meta.get("active_shape_key", ""))
		var skeys: Array = obj_meta.get("shape_keys", []) if obj_meta.get("shape_keys") is Array else []
		for sk in skeys:
			if not (sk is Dictionary):
				continue
			var kname: String = str(sk.get("name", ""))
			var srow := HBoxContainer.new()
			srow.add_theme_constant_override(&"separation", 3)
			_shape_box.add_child(srow)

			var act_btn := _mini_toggle(("*" if kname == active_sk else "") + kname, kname == active_sk, func() -> void:
				command_requested.emit("shapekey_set_active", _selected_id, {"name": kname})
			)
			act_btn.custom_minimum_size = Vector2(76, 0)
			srow.add_child(act_btn)

			if kname != "Basis":
				var sl := HSlider.new()
				sl.min_value = 0.0
				sl.max_value = 1.0
				sl.step = 0.02
				sl.value = float(sk.get("value", 0.0))
				sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				_bind_drag_guard(sl)
				sl.value_changed.connect(func(v: float) -> void:
					command_requested.emit("shapekey_set_value", _selected_id, {"name": kname, "value": v})
				)
				srow.add_child(sl)
				_add_mini(srow, "Puppet", func() -> void: shape_key_pinned_to_puppet.emit(_selected_id, kname), "armature_data")
				_add_mini(srow, "Key", func() -> void: command_requested.emit("shapekey_keyframe", _selected_id, {"name": kname}), "keyframe_hlt")
				_add_mini(srow, "X", func() -> void: command_requested.emit("shapekey_remove", _selected_id, {"name": kname}), "trash")

	if _vgroup_box != null:
		for ch in _vgroup_box.get_children():
			ch.queue_free()
		var active_vg: String = str(obj_meta.get("active_vertex_group", ""))
		var vgroups: Array = obj_meta.get("vertex_groups", []) if obj_meta.get("vertex_groups") is Array else []
		for vg in vgroups:
			var gname: String = str(vg)
			var b := _mini_toggle(gname, gname == active_vg, func() -> void:
				weight_group_selected.emit(_selected_id, gname)
			)
			b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			_vgroup_box.add_child(b)


func _refresh_constraints(obj_meta: Dictionary) -> void:
	_active_slot_constraint.clear()
	if _constraint_box == null:
		return
	var emit_cb := func(op: String, oid: String, params: Dictionary) -> void:
		command_requested.emit(op, oid, params)
	var slot_cb := func(info: Dictionary) -> void:
		_active_slot_constraint = info
	_active_slot_constraint = UIPropertiesStacks.populate_constraints(_constraint_box, obj_meta, _selected_id, _scene_object_names, emit_cb, slot_cb)


func _refresh_cloth_pin_dropdown(obj_meta: Dictionary) -> void:
	if _cloth_pin_opt == null:
		return
	_cloth_pin_opt.clear()
	_cloth_pin_opt.add_item("(No Pin Group)")
	var vgroups: Array = obj_meta.get("vertex_groups", []) if obj_meta.get("vertex_groups") is Array else []
	for vg in vgroups:
		_cloth_pin_opt.add_item(str(vg))


func _build_ui(root: Control) -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	for side in ["margin_left", "margin_right", "margin_top", "margin_bottom"]:
		margin.add_theme_constant_override(side, 8)
	root.add_child(margin)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 4)
	margin.add_child(vbox)

	var top_hdr := HBoxContainer.new()
	top_hdr.name = "InnerHeader"
	top_hdr.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.add_child(top_hdr)

	_header_label = Label.new()
	_header_label.text = "PROPERTIES INSPECTOR"
	_header_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_header_label.clip_text = true
	_header_label.add_theme_font_size_override(&"font_size", 12)
	_header_label.add_theme_color_override(&"font_color", Color(0.40, 0.88, 1.0))
	top_hdr.add_child(_header_label)

	var close_btn := Button.new()
	close_btn.text = "X"
	close_btn.add_theme_font_size_override(&"font_size", 10)
	close_btn.pressed.connect(func() -> void: _window_mgr.set_panel_visible(_panel_id, false))
	top_hdr.add_child(close_btn)

	_xfm_label = Label.new()
	_xfm_label.text = "Pos (0, 0, 0) | Scale (1, 1, 1)"
	_xfm_label.clip_text = true
	_xfm_label.add_theme_font_size_override(&"font_size", 9)
	vbox.add_child(_xfm_label)

	_light_cam_box = VBoxContainer.new()
	_light_cam_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_light_cam_box.add_theme_constant_override(&"separation", 3)
	_light_cam_box.visible = false
	vbox.add_child(_light_cam_box)

	_slot_highlight_banner = Label.new()
	_slot_highlight_banner.text = "DROP 3D OBJECT / BONE HERE TO BIND SLOT"
	_slot_highlight_banner.add_theme_font_size_override(&"font_size", 10)
	_slot_highlight_banner.add_theme_color_override(&"font_color", Color(0.24, 1.0, 0.78))
	_slot_highlight_banner.visible = false
	vbox.add_child(_slot_highlight_banner)

	var props_split := HBoxContainer.new()
	props_split.name = "PropertiesContextSplit"
	props_split.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	props_split.size_flags_vertical = Control.SIZE_EXPAND_FILL
	props_split.add_theme_constant_override(&"separation", 4)
	vbox.add_child(props_split)

	var rail_res: Dictionary = UIPropertiesContexts.build_context_rail(func(cid: String, legacy_tab: int) -> void:
		select_properties_context(cid, legacy_tab)
	)
	_context_rail_buttons = rail_res["buttons"] as Dictionary
	props_split.add_child(rail_res["root"] as Control)

	var right_stack := VBoxContainer.new()
	right_stack.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	right_stack.size_flags_vertical = Control.SIZE_EXPAND_FILL
	right_stack.add_theme_constant_override(&"separation", 0)
	props_split.add_child(right_stack)

	_tabs = TabContainer.new()
	_tabs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_tabs.size_flags_vertical = Control.SIZE_EXPAND_FILL
	right_stack.add_child(_tabs)

	_context_rna_scroll = ScrollContainer.new()
	_context_rna_scroll.name = "PropertiesContextRNAScroll"
	_context_rna_scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_context_rna_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_context_rna_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_context_rna_scroll.visible = false
	right_stack.add_child(_context_rna_scroll)

	_context_rna_box = VBoxContainer.new()
	_context_rna_box.name = "PropertiesContextRNABox"
	_context_rna_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_context_rna_box.add_theme_constant_override(&"separation", 5)
	_context_rna_scroll.add_child(_context_rna_box)

	# TAB 0: Full Blender-Style Material, Color & Grease Pencil Ink Palette
	var tab_mat_scroll := ScrollContainer.new()
	tab_mat_scroll.name = "Material"
	_tabs.add_child(tab_mat_scroll)
	var tab_mat := VBoxContainer.new()
	tab_mat.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tab_mat.add_theme_constant_override(&"separation", 4)
	tab_mat_scroll.add_child(tab_mat)

	var mat_hdr := HBoxContainer.new()
	mat_hdr.add_theme_constant_override(&"separation", 6)
	tab_mat.add_child(mat_hdr)
	var col_lbl := Label.new()
	col_lbl.text = "COLOR (Mesh Material + GP3 Ink + Paint Brush)"
	col_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	col_lbl.clip_text = true
	col_lbl.add_theme_font_size_override(&"font_size", 10)
	col_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.84, 0.34))
	mat_hdr.add_child(col_lbl)
	_mat_preview_rect = ColorRect.new()
	_mat_preview_rect.color = _mat_color
	_mat_preview_rect.custom_minimum_size = Vector2(56, 20)
	mat_hdr.add_child(_mat_preview_rect)

	_mat_slots_box = HBoxContainer.new()
	_mat_slots_box.add_theme_constant_override(&"separation", 3)
	tab_mat.add_child(_mat_slots_box)

	# 18-Color Full Studio Swatch Palette (6x3)
	var pal_grid := GridContainer.new()
	pal_grid.columns = 6
	pal_grid.add_theme_constant_override(&"h_separation", 3)
	pal_grid.add_theme_constant_override(&"v_separation", 3)
	tab_mat.add_child(pal_grid)
	var studio_colors: Array[Array] = [
		["White", Color(0.96, 0.96, 0.96)],
		["Warm", Color(0.96, 0.88, 0.76)],
		["Gray", Color(0.55, 0.58, 0.62)],
		["Dark", Color(0.20, 0.22, 0.26)],
		["Black", Color(0.06, 0.06, 0.08)],
		["Red", Color(0.92, 0.20, 0.22)],
		["Coral", Color(0.98, 0.42, 0.34)],
		["Orange", Color(0.98, 0.56, 0.14)],
		["Gold", Color(0.96, 0.78, 0.22)],
		["Yellow", Color(0.98, 0.92, 0.24)],
		["Lime", Color(0.54, 0.92, 0.24)],
		["Green", Color(0.18, 0.76, 0.38)],
		["Teal", Color(0.14, 0.76, 0.72)],
		["Cyan", Color(0.22, 0.86, 0.98)],
		["Blue", Color(0.22, 0.48, 0.96)],
		["Indigo", Color(0.38, 0.30, 0.92)],
		["Purple", Color(0.68, 0.30, 0.94)],
		["Pink", Color(0.96, 0.36, 0.72)],
	]
	for sc in studio_colors:
		var cname: String = str(sc[0])
		var cval: Color = sc[1]
		var cb := Button.new()
		cb.text = cname
		cb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		cb.clip_text = true
		cb.add_theme_font_size_override(&"font_size", 9)
		var cst := StyleBoxFlat.new()
		cst.bg_color = cval
		cst.set_corner_radius_all(4)
		cst.set_border_width_all(1)
		cst.border_color = Color(1.0, 1.0, 1.0, 0.35)
		cb.add_theme_stylebox_override(&"normal", cst)
		var luma: float = cval.r * 0.299 + cval.g * 0.587 + cval.b * 0.114
		cb.add_theme_color_override(&"font_color", Color(0.05, 0.06, 0.08) if luma > 0.55 else Color(0.96, 0.98, 1.0))
		cb.pressed.connect(func() -> void:
			_mat_color = cval
			if _sl_r != null:
				_sl_r.set_value_no_signal(cval.r)
			if _sl_g != null:
				_sl_g.set_value_no_signal(cval.g)
			if _sl_b != null:
				_sl_b.set_value_no_signal(cval.b)
			_apply_material_and_brush_color(true)
		)
		pal_grid.add_child(cb)

	# Fine RGB Color Mixers
	_sl_r = _add_mat_slider(tab_mat, "Red", 0.0, 1.0, _mat_color.r, func(v: float) -> void:
		if _mat_syncing_ui:
			return
		_mat_color.r = v
		_apply_material_and_brush_color(true)
	)
	_sl_g = _add_mat_slider(tab_mat, "Green", 0.0, 1.0, _mat_color.g, func(v: float) -> void:
		if _mat_syncing_ui:
			return
		_mat_color.g = v
		_apply_material_and_brush_color(true)
	)
	_sl_b = _add_mat_slider(tab_mat, "Blue", 0.0, 1.0, _mat_color.b, func(v: float) -> void:
		if _mat_syncing_ui:
			return
		_mat_color.b = v
		_apply_material_and_brush_color(true)
	)

	# Principled BSDF Sliders
	var pbr_lbl := Label.new()
	pbr_lbl.text = "PRINCIPLED BSDF SURFACE & PROCEDURAL TEXTURE"
	pbr_lbl.add_theme_font_size_override(&"font_size", 9)
	pbr_lbl.add_theme_color_override(&"font_color", Color(0.45, 0.90, 1.0))
	tab_mat.add_child(pbr_lbl)

	_sl_met = _add_mat_slider(tab_mat, "Metallic", 0.0, 1.0, _mat_metallic, func(v: float) -> void:
		if _mat_syncing_ui:
			return
		_mat_metallic = v
		_apply_material_and_brush_color(true)
	)
	_sl_rgh = _add_mat_slider(tab_mat, "Roughness", 0.02, 1.0, _mat_roughness, func(v: float) -> void:
		if _mat_syncing_ui:
			return
		_mat_roughness = v
		_apply_material_and_brush_color(true)
	)
	_sl_emi = _add_mat_slider(tab_mat, "Emission", 0.0, 8.0, _mat_emission, func(v: float) -> void:
		if _mat_syncing_ui:
			return
		_mat_emission = v
		_apply_material_and_brush_color(true)
	)
	_sl_trans = _add_mat_slider(tab_mat, "Transmiss", 0.0, 1.0, _mat_transmission, func(v: float) -> void:
		if _mat_syncing_ui:
			return
		_mat_transmission = v
		_apply_material_and_brush_color(true)
	)

	var tex_row := HBoxContainer.new()
	tex_row.add_theme_constant_override(&"separation", 3)
	tab_mat.add_child(tex_row)
	for tt in [["solid", "Solid"], ["checker", "Checker"], ["brick", "Brick"], ["voronoi", "Voronoi"], ["noise", "Noise"]]:
		var tk: String = str(tt[0])
		_add_mini(tex_row, str(tt[1]), func() -> void:
			_mat_tex_type = tk
			_apply_material_and_brush_color(true)
		)
	_sl_tscale = _add_mat_slider(tab_mat, "Tex Scale", 0.5, 20.0, _mat_tex_scale, func(v: float) -> void:
		if _mat_syncing_ui:
			return
		_mat_tex_scale = v
		_apply_material_and_brush_color(true)
	)

	var pres_row := HBoxContainer.new()
	pres_row.add_theme_constant_override(&"separation", 3)
	tab_mat.add_child(pres_row)
	for sw in [["clay", "Clay"], ["chrome", "Chrome"], ["gold", "Gold"], ["plastic_cyan", "Plastic"], ["glass", "Glass"], ["neon_glow", "Neon"]]:
		var sk: String = str(sw[0])
		_add_mini(pres_row, str(sw[1]), func() -> void:
			if not _selected_id.is_empty():
				command_requested.emit("apply_swatch", _selected_id, {"swatch": sk})
		)

	# Grease Pencil 3 Stroke Width & Ink Controls
	var gp_lbl := Label.new()
	gp_lbl.text = "GREASE PENCIL 3 INK (Uses Selected Color Above)"
	gp_lbl.add_theme_font_size_override(&"font_size", 9)
	gp_lbl.add_theme_color_override(&"font_color", Color(0.95, 0.78, 0.30))
	tab_mat.add_child(gp_lbl)
	_add_mat_slider(tab_mat, "GP3 Width", 0.004, 0.08, _gp3_width, func(v: float) -> void:
		_gp3_width = v
		gp3_width_changed.emit(v)
	)

	# TAB 1: Modifiers & Swatches
	var tab_mod := VBoxContainer.new()
	tab_mod.name = "Mods"
	_tabs.add_child(tab_mod)

	var mod_top_bar := HBoxContainer.new()
	mod_top_bar.add_theme_constant_override(&"separation", 4)
	tab_mod.add_child(mod_top_bar)
	var add_mod_menu_btn := Button.new()
	add_mod_menu_btn.name = "PropsAddModifierMenuBtn"
	add_mod_menu_btn.text = "Add Modifier ▾"
	add_mod_menu_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	add_mod_menu_btn.add_theme_font_size_override(&"font_size", 10)
	BlenderIcons.apply_button_icon(add_mod_menu_btn, "modifier", 14)
	add_mod_menu_btn.pressed.connect(func() -> void:
		var otype: String = str(_last_meta.get("obj_type", "MESH")).to_upper()
		if not _selected_id.is_empty():
			command_requested.emit("get_modifier_catalog", _selected_id, {"obj_type": otype})
		var items: Array = _catalog_cache.get("modifier:" + otype, UIPropertiesStacks.get_fallback_modifier_catalog(otype))
		_toggle_inline_catalog(_mod_menu_host, "Add Modifier (%s)" % otype, items, func(it: Dictionary) -> void:
			if not _selected_id.is_empty():
				command_requested.emit("add_modifier", _selected_id, {"mod_type": str(it.get("type", "SOLIDIFY"))})
		)
	)
	mod_top_bar.add_child(add_mod_menu_btn)

	_btn_add_fx = Button.new()
	_btn_add_fx.name = "PropsAddShaderFxMenuBtn"
	_btn_add_fx.text = "Add Effect ▾"
	_btn_add_fx.visible = false
	_btn_add_fx.add_theme_font_size_override(&"font_size", 10)
	BlenderIcons.apply_button_icon(_btn_add_fx, "shaderfx", 14)
	_btn_add_fx.pressed.connect(func() -> void:
		var items: Array = _catalog_cache.get("shader_fx", UIPropertiesStacks.get_fallback_shader_fx_catalog())
		_toggle_inline_catalog(_mod_menu_host, "Add Visual Effect", items, func(it: Dictionary) -> void:
			if not _selected_id.is_empty():
				command_requested.emit("add_shader_fx", _selected_id, {"fx_type": str(it.get("type", "FX_GLOW"))})
		)
	)
	mod_top_bar.add_child(_btn_add_fx)

	_mod_menu_host = VBoxContainer.new()
	_mod_menu_host.visible = false
	tab_mod.add_child(_mod_menu_host)

	var add_mod_row := HBoxContainer.new()
	add_mod_row.add_theme_constant_override(&"separation", 3)
	tab_mod.add_child(add_mod_row)
	for mt in [["SUBSURF", "+Sub", "mod_subsurf"], ["BEVEL", "+Bev", "mod_bevel"], ["MIRROR", "+Mir", "mod_mirror"], ["SOLIDIFY", "+Sol", "mod_solidify"], ["BOOLEAN", "+Bool", "mod_boolean"], ["ARRAY", "+Arr", "mod_array"]]:
		var mtype: String = str(mt[0])
		_add_mini(add_mod_row, str(mt[1]), func() -> void:
			if not _selected_id.is_empty():
				command_requested.emit("add_modifier", _selected_id, {"mod_type": mtype})
		, str(mt[2]))

	var add_mod_row2 := HBoxContainer.new()
	add_mod_row2.add_theme_constant_override(&"separation", 3)
	tab_mod.add_child(add_mod_row2)
	var bool_cut_btn := Button.new()
	bool_cut_btn.name = "PropsAddBoolCutterBtn"
	bool_cut_btn.text = "+Bool Cutter"
	bool_cut_btn.tooltip_text = "Spawn wireframe cutting cylinder & wire live Boolean Difference on selected mesh"
	bool_cut_btn.add_theme_font_size_override(&"font_size", 9)
	BlenderIcons.apply_button_icon(bool_cut_btn, "mod_boolean", 13)
	bool_cut_btn.pressed.connect(func() -> void:
		command_requested.emit("add_boolean_cutter", _selected_id, {"primitive": "cylinder", "operation": "DIFFERENCE"})
	)
	add_mod_row2.add_child(bool_cut_btn)
	for mt2 in [["SHRINKWRAP", "+Shrinkwrap", "mod_shrinkwrap"], ["DECIMATE", "+Decimate", "modifier"], ["NODES", "+GeoNodes", "geometry_nodes"], ["REMESH", "+Remesh", "mod_remesh"]]:
		var mtype2: String = str(mt2[0])
		_add_mini(add_mod_row2, str(mt2[1]), func() -> void:
			if not _selected_id.is_empty():
				command_requested.emit("add_modifier", _selected_id, {"mod_type": mtype2})
		, str(mt2[2]))

	var sw_row := HBoxContainer.new()
	sw_row.add_theme_constant_override(&"separation", 3)
	tab_mod.add_child(sw_row)
	for sw in [["clay", "Clay"], ["chrome", "Chr"], ["gold", "Gold"], ["plastic_cyan", "Cyan"], ["coral_red", "Red"], ["emerald", "Grn"], ["neon_glow", "Glow"]]:
		var sk: String = str(sw[0])
		_add_mini(sw_row, str(sw[1]), func() -> void:
			if not _selected_id.is_empty():
				command_requested.emit("apply_swatch", _selected_id, {"swatch": sk})
		)

	var m_scroll := ScrollContainer.new()
	m_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tab_mod.add_child(m_scroll)
	_mod_box = VBoxContainer.new()
	_mod_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	m_scroll.add_child(_mod_box)

	# TAB 2: Shape Keys & Vertex Groups
	var tab_sk := VBoxContainer.new()
	tab_sk.name = "Keys/Wgt"
	_tabs.add_child(tab_sk)

	var sk_bar := HBoxContainer.new()
	tab_sk.add_child(sk_bar)
	_add_mini(sk_bar, "+ Shape Key", func() -> void:
		if not _selected_id.is_empty():
			command_requested.emit("shapekey_add", _selected_id, {"from_mix": false})
	, "add")
	_add_mini(sk_bar, "+ From Mix", func() -> void:
		if not _selected_id.is_empty():
			command_requested.emit("shapekey_add", _selected_id, {"from_mix": true})
	, "mesh_data")
	_add_mini(sk_bar, "+ Weight Group", func() -> void:
		if not _selected_id.is_empty():
			command_requested.emit("weight_set_active_group", _selected_id, {"group_name": "PinGroup"})
	, "group_vertex")

	var wmode_bar := HFlowContainer.new()
	wmode_bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	wmode_bar.add_theme_constant_override(&"h_separation", 4)
	wmode_bar.add_theme_constant_override(&"v_separation", 4)
	tab_sk.add_child(wmode_bar)
	for wm in [["MIX", "Set Weight"], ["ADD", "Add Weight"], ["SUB", "Sub Weight"], ["BLUR", "Blur"]]:
		var wm_str: String = str(wm[0])
		_add_mini(wmode_bar, str(wm[1]), func() -> void:
			weight_mode_selected.emit(wm_str)
		)
	_add_mini(wmode_bar, "Clean Wts", func() -> void:
		if not _selected_id.is_empty():
			command_requested.emit("weight_clean", _selected_id, {"limit": 0.01, "keep_single": false})
	)
	_add_mini(wmode_bar, "Limit 4", func() -> void:
		if not _selected_id.is_empty():
			command_requested.emit("weight_limit_total", _selected_id, {"limit": 4, "normalize": true})
	)

	var sk_scroll := ScrollContainer.new()
	sk_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tab_sk.add_child(sk_scroll)
	var sk_inner := VBoxContainer.new()
	sk_inner.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sk_scroll.add_child(sk_inner)
	_shape_box = VBoxContainer.new()
	sk_inner.add_child(_shape_box)
	var vg_lbl := Label.new()
	vg_lbl.text = "VERTEX GROUPS (Weight Paint)"
	vg_lbl.add_theme_font_size_override(&"font_size", 9)
	vg_lbl.add_theme_color_override(&"font_color", Color(0.95, 0.78, 0.30))
	sk_inner.add_child(vg_lbl)
	_vgroup_box = VBoxContainer.new()
	sk_inner.add_child(_vgroup_box)

	# TAB 3: Constraints (with Spatial Drag-to-Slot)
	var tab_con := VBoxContainer.new()
	tab_con.name = "Constr"
	_tabs.add_child(tab_con)

	var c_row1 := HBoxContainer.new()
	tab_con.add_child(c_row1)
	for ct in [["TRACK_TO", "+Track"], ["DAMPED_TRACK", "+Damp"], ["COPY_LOCATION", "+Loc"], ["COPY_ROTATION", "+Rot"], ["COPY_TRANSFORMS", "+Xfm"]]:
		var ctype: String = str(ct[0])
		_add_mini(c_row1, str(ct[1]), func() -> void:
			if not _selected_id.is_empty():
				command_requested.emit("constraint_add", _selected_id, {"owner_type": "OBJECT", "ctype": ctype})
		)
	var con_menu_btn := Button.new()
	con_menu_btn.name = "PropsAddConstraintMenuBtn"
	con_menu_btn.text = "Add Object Constraint ▾"
	con_menu_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	con_menu_btn.add_theme_font_size_override(&"font_size", 10)
	BlenderIcons.apply_button_icon(con_menu_btn, "constraint", 14)
	con_menu_btn.pressed.connect(func() -> void:
		var items: Array = _catalog_cache.get("constraint", UIPropertiesStacks.get_fallback_constraint_catalog())
		_toggle_inline_catalog(_con_menu_host, "Add Constraint (All 29)", items, func(it: Dictionary) -> void:
			if not _selected_id.is_empty():
				command_requested.emit("constraint_add", _selected_id, {"owner_type": "OBJECT", "ctype": str(it.get("type", "TRACK_TO"))})
		)
	)
	tab_con.add_child(con_menu_btn)
	_con_menu_host = VBoxContainer.new()
	_con_menu_host.visible = false
	tab_con.add_child(_con_menu_host)

	var c_row2 := HBoxContainer.new()
	tab_con.add_child(c_row2)
	for ct in [["CHILD_OF", "+ChildOf"], ["SHRINKWRAP", "+Shrink"], ["FLOOR", "+Floor"]]:
		var ctype: String = str(ct[0])
		_add_mini(c_row2, str(ct[1]), func() -> void:
			if not _selected_id.is_empty():
				command_requested.emit("constraint_add", _selected_id, {"owner_type": "OBJECT", "ctype": ctype})
		)
	_add_mini(c_row2, "+IK (Bone)", func() -> void:
		if not _selected_id.is_empty():
			var bone_choice: String = _active_bone_name if not _active_bone_name.is_empty() else "Forearm.L"
			var bones_v: Variant = _last_meta.get("bones", [])
			if bones_v is Array and not (bones_v as Array).is_empty():
				var names: Array[String] = []
				for b in bones_v:
					if b is Dictionary:
						names.append(str(b.get("name", "")))
				if not _active_bone_name.is_empty() and _active_bone_name in names:
					bone_choice = _active_bone_name
				elif "LowerBone" in names:
					bone_choice = "LowerBone"
				elif "Forearm.L" in names:
					bone_choice = "Forearm.L"
				elif not names.is_empty():
					bone_choice = names[0]
			command_requested.emit("constraint_add", _selected_id, {
				"owner_type": "BONE",
				"bone_name": bone_choice,
				"ctype": "IK",
				"chain_count": 2,
			})
	)

	var c_scroll := ScrollContainer.new()
	c_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tab_con.add_child(c_scroll)
	_constraint_box = VBoxContainer.new()
	_constraint_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	c_scroll.add_child(_constraint_box)

	# TAB 4: Physics (Rigid Body, Cloth Presets + Pin Group, Soft Body, Collision, Stepped Bake!)
	var tab_phys := VBoxContainer.new()
	tab_phys.name = "Physics"
	tab_phys.add_theme_constant_override(&"separation", 4)
	_tabs.add_child(tab_phys)

	var rb_row := HBoxContainer.new()
	tab_phys.add_child(rb_row)
	_add_mini(rb_row, "RB Active", func() -> void: _emit_phys("physics_set_rigidbody", {"enabled": true, "rb_type": "ACTIVE", "mass": 1.5, "collision_shape": "CONVEX_HULL"}))
	_add_mini(rb_row, "RB Passive", func() -> void: _emit_phys("physics_set_rigidbody", {"enabled": true, "rb_type": "PASSIVE", "collision_shape": "MESH"}))
	_add_mini(rb_row, "RB Off", func() -> void: _emit_phys("physics_set_rigidbody", {"enabled": false}))
	_add_mini(rb_row, "Collision", func() -> void: _emit_phys("physics_set_collision", {"enabled": true}))
	_add_mini(rb_row, "Coll Off", func() -> void: _emit_phys("physics_set_collision", {"enabled": false}))

	var sb_row := HBoxContainer.new()
	tab_phys.add_child(sb_row)
	_add_mini(sb_row, "SoftBody On", func() -> void: _emit_phys("physics_set_softbody", {"enabled": true}))
	_add_mini(sb_row, "SoftBody Off", func() -> void: _emit_phys("physics_set_softbody", {"enabled": false}))
	_add_mini(sb_row, "Cloth Off", func() -> void: _emit_phys("physics_set_cloth", {"enabled": false}))

	var cl_row := HBoxContainer.new()
	tab_phys.add_child(cl_row)
	for preset in ["cotton", "silk", "leather", "rubber"]:
		var pr: String = str(preset)
		_add_mini(cl_row, "Cloth:" + pr.capitalize(), func() -> void:
			var pin_g: String = ""
			if _cloth_pin_opt != null and _cloth_pin_opt.selected > 0:
				pin_g = _cloth_pin_opt.get_item_text(_cloth_pin_opt.selected)
			_emit_phys("physics_set_cloth", {"enabled": true, "preset": pr, "pin_vertex_group": pin_g, "use_self_collision": true})
		)

	var pin_row := HBoxContainer.new()
	tab_phys.add_child(pin_row)
	var pin_lbl := Label.new()
	pin_lbl.text = "Cloth Pin Group:"
	pin_lbl.add_theme_font_size_override(&"font_size", 9)
	pin_row.add_child(pin_lbl)
	_cloth_pin_opt = OptionButton.new()
	_cloth_pin_opt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_cloth_pin_opt.add_item("(No Pin Group)")
	_style_option_popup(_cloth_pin_opt)
	pin_row.add_child(_cloth_pin_opt)

	var bake_row := HBoxContainer.new()
	tab_phys.add_child(bake_row)
	_add_mini(bake_row, "Bake Sim (1-120)", func() -> void: command_requested.emit("physics_bake_start", "", {"start_frame": 1, "end_frame": 120, "frames_per_tick": 2}))
	_add_mini(bake_row, "Cancel", func() -> void: command_requested.emit("physics_bake_cancel", "", {}))
	_add_mini(bake_row, "Free All Bakes", func() -> void: command_requested.emit("physics_free_bake", "", {}))

	_physics_status_lbl = Label.new()
	_physics_status_lbl.text = "Physics Idle"
	_physics_status_lbl.add_theme_font_size_override(&"font_size", 9)
	tab_phys.add_child(_physics_status_lbl)

	_physics_bar = ProgressBar.new()
	_physics_bar.min_value = 0.0
	_physics_bar.max_value = 100.0
	_physics_bar.value = 0.0
	tab_phys.add_child(_physics_bar)

	_apply_tab_icons()


func _apply_tab_icons() -> void:
	if _tabs == null:
		return
	var tab_icons: Array[String] = ["material", "modifier", "mesh_data", "constraint", "physics"]
	for i in range(mini(_tabs.get_tab_count(), tab_icons.size())):
		var tex: Texture2D = BlenderIcons.get_icon(tab_icons[i], 14)
		if tex != null:
			_tabs.set_tab_icon(i, tex)


func _modifier_icon_name(mtype: String) -> String:
	match mtype.to_upper():
		"SUBSURF": return "mod_subsurf"
		"BEVEL": return "mod_bevel"
		"MIRROR": return "mod_mirror"
		"SOLIDIFY": return "mod_solidify"
		"BOOLEAN": return "mod_boolean"
		"ARRAY": return "mod_array"
		"SHRINKWRAP": return "mod_shrinkwrap"
		"NODES": return "geometry_nodes"
		"REMESH": return "mod_remesh"
		"ARMATURE": return "armature_data"
		_: return "modifier"


func _emit_phys(op: String, params: Dictionary) -> void:
	if not _selected_id.is_empty():
		command_requested.emit(op, _selected_id, params)


func _add_mat_slider(parent: Control, lbl_txt: String, min_v: float, max_v: float, init_v: float, cb: Callable) -> HSlider:
	var row := HBoxContainer.new()
	parent.add_child(row)
	var lbl := Label.new()
	lbl.text = lbl_txt
	lbl.custom_minimum_size = Vector2(68, 0)
	lbl.add_theme_font_size_override(&"font_size", 9)
	row.add_child(lbl)
	var sl := HSlider.new()
	sl.min_value = min_v
	sl.max_value = max_v
	sl.step = (max_v - min_v) / 60.0
	sl.value = init_v
	sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_bind_drag_guard(sl)
	sl.value_changed.connect(cb)
	row.add_child(sl)
	return sl


func _style_option_popup(opt: OptionButton) -> void:
	if opt == null:
		return
	var popup: PopupMenu = opt.get_popup()
	if popup == null:
		return
	var panel_sb := StyleBoxFlat.new()
	panel_sb.bg_color = Color(0.06, 0.10, 0.17, 0.98)
	panel_sb.border_color = Color(0.32, 0.82, 1.0, 0.92)
	panel_sb.set_border_width_all(2)
	panel_sb.set_corner_radius_all(6)
	panel_sb.content_margin_left = 6.0
	panel_sb.content_margin_right = 6.0
	panel_sb.content_margin_top = 4.0
	panel_sb.content_margin_bottom = 4.0

	var hover_sb := StyleBoxFlat.new()
	hover_sb.bg_color = Color(0.14, 0.44, 0.68, 0.98)
	hover_sb.border_color = Color(0.45, 0.96, 1.0, 1.0)
	hover_sb.set_border_width_all(2)
	hover_sb.set_corner_radius_all(4)

	popup.add_theme_stylebox_override(&"panel", panel_sb)
	popup.add_theme_stylebox_override(&"hover", hover_sb)
	popup.add_theme_color_override(&"font_color", Color(0.84, 0.92, 1.0))
	popup.add_theme_color_override(&"font_hover_color", Color(1.0, 1.0, 1.0))
	popup.add_theme_font_size_override(&"font_size", 13)
	popup.add_theme_constant_override(&"v_separation", 6)


func _add_mini(parent: Control, txt: String, cb: Callable, icon_name: String = "") -> Button:
	var b := Button.new()
	b.text = txt
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.clip_text = true
	b.add_theme_font_size_override(&"font_size", 9)
	if not icon_name.is_empty():
		BlenderIcons.apply_button_icon(b, icon_name, 13)
	b.pressed.connect(cb)
	parent.add_child(b)
	return b


func _mini_toggle(txt: String, is_on: bool, cb: Callable) -> Button:
	var b := Button.new()
	b.text = txt
	b.toggle_mode = true
	b.set_pressed_no_signal(is_on)
	b.add_theme_font_size_override(&"font_size", 9)
	b.pressed.connect(cb)
	return b
