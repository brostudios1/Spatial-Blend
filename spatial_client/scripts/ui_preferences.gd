class_name UIPreferencesPanel
extends Node3D

## SpatialBlend v2 — Blender 5.3 Preferences & Add-ons Spatial Panel.
## Tabs: General & Units, Add-ons & Rigify, Info Log, Text Data-Blocks.

signal command_requested(op: String, object_id: String, params: Dictionary)

const PANEL_ID: String = "preferences"
const UNIT_SYSTEMS: Array[String] = ["METRIC", "IMPERIAL", "NONE"]
const RIGIFY_TEMPLATES: Array[String] = [
	"human", "basic_human", "basic_quadruped", "bird", "cat", "horse", "shark", "wolf"
]
const RIGIFY_LABELS: Dictionary = {
	"human": "+Human", "basic_human": "+Basic Human", "basic_quadruped": "+Quadruped",
	"bird": "+Bird", "cat": "+Cat", "horse": "+Horse", "shark": "+Shark", "wolf": "+Wolf",
}
const LOG_LIMIT: int = 128
const TEXT_COL: Color = Color(0.82, 0.90, 0.98)
const HEADER_COL: Color = Color(0.62, 0.86, 1.0)
const OK_COL: Color = Color(0.55, 0.92, 0.62)
const WARN_COL: Color = Color(0.95, 0.78, 0.42)

var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _panel_id: String = PANEL_ID
var _unit_system: String = "METRIC"
var _undo_steps: int = 32
var _auto_save: bool = true
var _unit_buttons: Dictionary = {}
var _undo_spin: SpinBox = null
var _auto_save_check: CheckBox = null
var _addon_list: VBoxContainer = null
var _addon_states: Dictionary = {}
var _rigify_enabled: bool = false
var _rigify_status: Label = null
var _log_list: VBoxContainer = null
var _log_count: int = 0
var _text_list: ItemList = null
var _text_edit: TextEdit = null
var _text_status: Label = null
var _active_text: String = ""


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_router = router
	var panel := _window_mgr.create_panel(
		_panel_id,
		"Blender Preferences & Add-ons",
		Vector2(0.72, 0.48),
		Vector2i(1120, 740),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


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
	_request_prefs()
	_request_log()
	_request_texts()


func apply_prefs_state(data: Dictionary) -> void:
	if data.has("unit_system"):
		_unit_system = str(data.get("unit_system", _unit_system)).to_upper()
		for k in _unit_buttons.keys():
			var b: Button = _unit_buttons[k] as Button
			if b != null:
				b.button_pressed = (str(k) == _unit_system)
	if data.has("undo_steps") and _undo_spin != null:
		_undo_steps = int(data.get("undo_steps", _undo_steps))
		_undo_spin.value = float(_undo_steps)
	if (data.has("use_autosave") or data.has("auto_save")) and _auto_save_check != null:
		_auto_save = bool(data.get("use_autosave", data.get("auto_save", _auto_save)))
		_auto_save_check.button_pressed = _auto_save
	var av: Variant = data.get("addons", [])
	var addons: Array = av if av is Array else []
	if data.has("rigify_enabled"):
		_rigify_enabled = bool(data.get("rigify_enabled", _rigify_enabled))
	else:
		for a_item in addons:
			if a_item is Dictionary and str((a_item as Dictionary).get("name", "")) == "rigify":
				_rigify_enabled = bool((a_item as Dictionary).get("enabled", false))
				break
	_update_rigify_status()
	_rebuild_addons(addons)


func apply_info_log(data: Dictionary) -> void:
	if _log_list == null:
		return
	for c in _log_list.get_children():
		c.queue_free()
	_log_count = 0
	var lv: Variant = data.get("entries", data.get("log", []))
	var entries: Array = lv if lv is Array else []
	var start: int = maxi(0, entries.size() - LOG_LIMIT)
	for i in range(start, entries.size()):
		var e: Variant = entries[i]
		var line: String = ""
		var ok: bool = true
		if e is Dictionary:
			line = str(e.get("op", e.get("name", e.get("text", ""))))
			var st: String = str(e.get("status", "FINISHED")).to_upper()
			ok = st.is_empty() or st == "FINISHED" or st == "OK"
			var detail: String = str(e.get("detail", e.get("message", "")))
			if not detail.is_empty():
				line += "  —  " + detail
		else:
			line = str(e)
		_add_log_row(line, ok)
		_log_count += 1


func apply_text_blocks(data: Dictionary) -> void:
	if _text_list == null:
		return
	_text_list.clear()
	var tv: Variant = data.get("texts", data.get("blocks", []))
	var texts: Array = tv if tv is Array else []
	for t in texts:
		var name: String = str(t) if not (t is Dictionary) else str((t as Dictionary).get("name", ""))
		if name.is_empty():
			continue
		_text_list.add_item(name)
		if name == _active_text:
			_text_list.select(_text_list.item_count - 1)
	if data.has("content") and _text_edit != null:
		_text_edit.text = str(data.get("content", ""))
	_update_text_status()


func _request_prefs() -> void:
	command_requested.emit("preferences_and_addons", "", {"action": "get_prefs"})


func _request_log() -> void:
	command_requested.emit("info_and_text_blocks", "", {"action": "get_info_log", "limit": LOG_LIMIT})


func _request_texts() -> void:
	command_requested.emit("info_and_text_blocks", "", {"action": "text_list"})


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
	bar.name = "PreferencesToolbar"
	bar.add_theme_constant_override(&"separation", 4)
	vbox.add_child(bar)

	var title := Label.new()
	title.text = "Blender Preferences & Add-ons"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override(&"font_size", 13)
	title.add_theme_color_override(&"font_color", HEADER_COL)
	bar.add_child(title)

	var close_b := _make_btn("", "x", func() -> void:
		if _window_mgr != null:
			_window_mgr.set_panel_visible(_panel_id, false)
	)
	close_b.tooltip_text = "Close Preferences"
	close_b.custom_minimum_size = Vector2(30, 28)
	bar.add_child(close_b)

	var tabs := TabContainer.new()
	tabs.name = "PreferencesTabs"
	tabs.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tabs.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_child(tabs)

	tabs.add_child(_build_general_tab())
	tabs.add_child(_build_addons_tab())
	tabs.add_child(_build_log_tab())
	tabs.add_child(_build_text_tab())


func _build_general_tab() -> Control:
	var tab := VBoxContainer.new()
	tab.name = "General & Units"
	tab.add_theme_constant_override(&"separation", 8)

	var units_row := HBoxContainer.new()
	units_row.add_theme_constant_override(&"separation", 4)
	tab.add_child(_section_label("Unit System"))
	tab.add_child(units_row)
	for u in UNIT_SYSTEMS:
		var b := Button.new()
		b.text = u.capitalize()
		b.toggle_mode = true
		b.focus_mode = Control.FOCUS_NONE
		b.custom_minimum_size = Vector2(0, 28)
		b.add_theme_font_size_override(&"font_size", 11)
		b.button_pressed = (u == _unit_system)
		b.pressed.connect(func() -> void: _set_unit_system(u))
		_unit_buttons[u] = b
		units_row.add_child(b)

	tab.add_child(_section_label("Undo Steps"))
	var undo_row := HBoxContainer.new()
	undo_row.add_theme_constant_override(&"separation", 4)
	tab.add_child(undo_row)
	_undo_spin = SpinBox.new()
	_undo_spin.min_value = 0.0
	_undo_spin.max_value = 256.0
	_undo_spin.step = 1.0
	_undo_spin.value = float(_undo_steps)
	_undo_spin.custom_minimum_size = Vector2(120, 28)
	_undo_spin.value_changed.connect(func(v: float) -> void: _set_undo_steps(int(v)))
	undo_row.add_child(_undo_spin)
	undo_row.add_child(_make_btn("-", "", func() -> void: _set_undo_steps(_undo_steps - 1)))
	undo_row.add_child(_make_btn("+", "", func() -> void: _set_undo_steps(_undo_steps + 1)))

	_auto_save_check = CheckBox.new()
	_auto_save_check.text = "Auto-Save"
	_auto_save_check.button_pressed = _auto_save
	_auto_save_check.focus_mode = Control.FOCUS_NONE
	_auto_save_check.add_theme_font_size_override(&"font_size", 12)
	_auto_save_check.toggled.connect(func(on: bool) -> void: _set_auto_save(on))
	tab.add_child(_auto_save_check)

	var refresh_row := HBoxContainer.new()
	refresh_row.add_theme_constant_override(&"separation", 4)
	tab.add_child(refresh_row)
	refresh_row.add_child(_make_btn("Refresh OCIO", "file_refresh", func() -> void:
		command_requested.emit("project_settings", "", {"action": "refresh_ocio"})
	))
	refresh_row.add_child(_make_btn("Refresh Variables", "file_refresh", func() -> void:
		command_requested.emit("project_settings", "", {"action": "refresh_variables"})
	))
	return tab


func _build_addons_tab() -> Control:
	var tab := VBoxContainer.new()
	tab.name = "Add-ons & Rigify"
	tab.add_theme_constant_override(&"separation", 8)

	tab.add_child(_section_label("Add-ons"))
	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.custom_minimum_size = Vector2(0, 180)
	tab.add_child(scroll)
	_addon_list = VBoxContainer.new()
	_addon_list.name = "AddonList"
	_addon_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_addon_list.add_theme_constant_override(&"separation", 2)
	scroll.add_child(_addon_list)

	tab.add_child(_section_label("Rigify Meta-Rig Creator"))
	var rig_row := HBoxContainer.new()
	rig_row.add_theme_constant_override(&"separation", 4)
	tab.add_child(rig_row)
	rig_row.add_child(_make_btn("Enable Rigify", "", func() -> void:
		command_requested.emit("preferences_and_addons", "", {"action": "rigify_op", "sub": "enable_rigify"})
	))
	for t in RIGIFY_TEMPLATES:
		rig_row.add_child(_make_btn(str(RIGIFY_LABELS.get(t, t)), "", func() -> void:
			command_requested.emit("preferences_and_addons", "", {"action": "rigify_op", "sub": "add_metarig", "template": t})
		))
	rig_row.add_child(_make_btn("Generate Rig", "", func() -> void:
		command_requested.emit("preferences_and_addons", "", {"action": "rigify_op", "sub": "generate_rig"})
	))

	_rigify_status = Label.new()
	_rigify_status.add_theme_font_size_override(&"font_size", 11)
	tab.add_child(_rigify_status)
	_update_rigify_status()
	return tab


func _build_log_tab() -> Control:
	var tab := VBoxContainer.new()
	tab.name = "Info Log"
	tab.add_theme_constant_override(&"separation", 6)

	var bar := HBoxContainer.new()
	bar.add_theme_constant_override(&"separation", 4)
	tab.add_child(bar)
	bar.add_child(_make_btn("Refresh Log", "file_refresh", func() -> void: _request_log()))

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tab.add_child(scroll)
	_log_list = VBoxContainer.new()
	_log_list.name = "InfoLogList"
	_log_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_log_list.add_theme_constant_override(&"separation", 1)
	scroll.add_child(_log_list)
	return tab


func _build_text_tab() -> Control:
	var tab := VBoxContainer.new()
	tab.name = "Text Data-Blocks"
	tab.add_theme_constant_override(&"separation", 6)

	var bar := HBoxContainer.new()
	bar.add_theme_constant_override(&"separation", 4)
	tab.add_child(bar)
	bar.add_child(_make_btn("+ New", "", func() -> void:
		command_requested.emit("info_and_text_blocks", "", {"action": "text_create", "name": "Text"})
	))
	bar.add_child(_make_btn("Save Block", "", func() -> void: _save_text()))
	bar.add_child(_make_btn("Refresh", "file_refresh", func() -> void: _request_texts()))

	var split := HSplitContainer.new()
	split.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	split.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tab.add_child(split)

	_text_list = ItemList.new()
	_text_list.custom_minimum_size = Vector2(220, 0)
	_text_list.item_selected.connect(func(idx: int) -> void: _select_text(idx))
	split.add_child(_text_list)

	_text_edit = TextEdit.new()
	_text_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_text_edit.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_text_edit.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	_text_edit.add_theme_font_size_override(&"font_size", 12)
	split.add_child(_text_edit)

	_text_status = Label.new()
	_text_status.add_theme_font_size_override(&"font_size", 11)
	tab.add_child(_text_status)
	_update_text_status()
	return tab


func _set_unit_system(u: String) -> void:
	_unit_system = u
	for k in _unit_buttons.keys():
		var b: Button = _unit_buttons[k] as Button
		if b != null:
			b.button_pressed = (str(k) == u)
	command_requested.emit("scene_object_ext", "", {"action": "set_scene_units", "system": u})


func _set_undo_steps(v: int) -> void:
	_undo_steps = clampi(v, 0, 256)
	if _undo_spin != null:
		_undo_spin.value = float(_undo_steps)
	command_requested.emit("preferences_and_addons", "", {"action": "set_pref", "key": "undo_steps", "value": _undo_steps})


func _set_auto_save(on: bool) -> void:
	_auto_save = on
	if _auto_save_check != null:
		_auto_save_check.button_pressed = on
	command_requested.emit("preferences_and_addons", "", {"action": "set_pref", "key": "use_auto_save_temporary_files", "value": on})


func _update_rigify_status() -> void:
	if _rigify_status != null:
		_rigify_status.text = "Rigify: %s" % ("Enabled" if _rigify_enabled else "Disabled (Click Enable Rigify)")


func _rebuild_addons(addons: Array = []) -> void:
	if _addon_list == null:
		return
	for ch in _addon_list.get_children():
		ch.queue_free()
	for a in addons:
		if not (a is Dictionary):
			continue
		var ad: Dictionary = a as Dictionary
		var mod_name: String = str(ad.get("module", ad.get("name", "")))
		var is_on: bool = bool(ad.get("enabled", false))
		var row := HBoxContainer.new()
		var cb := CheckBox.new()
		cb.text = mod_name
		cb.button_pressed = is_on
		cb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		cb.toggled.connect(func(on: bool) -> void:
			command_requested.emit("preferences_and_addons", "", {"action": "addon_toggle", "module": mod_name, "enable": on})
		)
		row.add_child(cb)
		_addon_list.add_child(row)


func _add_log_row(entry: Variant, ok: bool = true) -> void:
	if _log_list == null:
		return
	var lbl := Label.new()
	lbl.text = str(entry)
	lbl.add_theme_font_size_override(&"font_size", 11)
	lbl.add_theme_color_override(&"font_color", OK_COL if ok else WARN_COL)
	_log_list.add_child(lbl)


func _select_text(idx: int) -> void:
	if _text_list == null or idx < 0 or idx >= _text_list.item_count:
		return
	_active_text = _text_list.get_item_text(idx)
	_update_text_status()
	command_requested.emit("info_and_text_blocks", "", {"action": "text_read", "name": _active_text})


func _save_text() -> void:
	if _active_text.is_empty() or _text_edit == null:
		return
	command_requested.emit("info_and_text_blocks", "", {"action": "text_write", "name": _active_text, "content": _text_edit.text})


func _update_text_status() -> void:
	if _text_status != null:
		_text_status.text = "Active Text Data-Block: %s (Safe viewer/editor — no remote RCE)" % (_active_text if not _active_text.is_empty() else "—")


func _section_label(txt: String) -> Label:
	var l := Label.new()
	l.text = txt
	l.add_theme_font_size_override(&"font_size", 12)
	l.add_theme_color_override(&"font_color", Color(0.55, 0.88, 1.0))
	return l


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
