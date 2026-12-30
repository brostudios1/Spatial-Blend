class_name UIOutlinerPanel
extends Node3D

## SpatialBlend v2 — Hierarchical Outliner Spatial Panel (Collections, Eye, Lock, Parent, Rename, Reorder).

signal object_selected(object_id: String)
signal command_requested(op: String, object_id: String, params: Dictionary)
signal rename_requested(object_id: String)
signal parent_selected_requested(parent_id: String)

var _window_mgr: SpatialWindowManager = null
var _panel_id: String = "outliner"
var _list_box: VBoxContainer = null
var _selected_id: String = ""
var _rows_signature: int = 0
var _row_select_btns: Dictionary = {} # object_id -> Button

const _DISPLAY_MODE_IDS: Array[String] = [
	"VIEW_LAYER", "SCENES", "BLENDER_FILE", "DATA_API", "ORPHAN_DATA", "LIBRARY_OVERRIDES",
]
const _DISPLAY_MODE_LABELS: Array[String] = [
	"View Layer", "Scenes", "Blender File", "Data API", "Orphan Data", "Library Overrides",
]
var _display_mode_opt: OptionButton = null
var _outliner_data_lbl: Label = null
var _outliner_data_mode: String = "VIEW_LAYER"


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	var panel := _window_mgr.create_panel(_panel_id, "Outliner", Vector2(0.48, 0.52), Vector2i(1040, 1080), false)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


func refresh(outliner_entries: Array, collections: Array, selected_id: String) -> void:
	_selected_id = selected_id
	if _list_box == null:
		return
	# scene_state arrives after every command. Only rebuild the rows when their contents changed.
	var signature: int = [outliner_entries, collections].hash()
	if signature == _rows_signature and _list_box.get_child_count() > 0:
		for row_id: String in _row_select_btns:
			(_row_select_btns[row_id] as Button).set_pressed_no_signal(row_id == _selected_id)
		return
	_rows_signature = signature
	_row_select_btns.clear()
	for ch in _list_box.get_children():
		ch.queue_free()

	if not collections.is_empty():
		var col_row := HFlowContainer.new()
		col_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		col_row.add_theme_constant_override(&"h_separation", 4)
		col_row.add_theme_constant_override(&"v_separation", 4)
		_list_box.add_child(col_row)
		var col_hdr := Label.new()
		col_hdr.text = "Collections (%d):" % collections.size()
		col_hdr.add_theme_font_size_override(&"font_size", 10)
		col_hdr.add_theme_color_override(&"font_color", Color(0.55, 0.78, 0.96))
		col_row.add_child(col_hdr)
		for c_item in collections:
			var cname: String = str(c_item.get("name", "")) if c_item is Dictionary else str(c_item)
			if cname.is_empty():
				continue
			var mv_btn := _mini_btn("-> " + cname, func() -> void:
				if not _selected_id.is_empty():
					command_requested.emit("move_to_collection", _selected_id, {"collection": cname})
			)
			BlenderIcons.apply_button_icon(mv_btn, "outliner_collection", 12)
			col_row.add_child(mv_btn)

	for item in outliner_entries:
		if not (item is Dictionary):
			continue
		var oid: String = str(item.get("id", item.get("name", "")))
		var otype: String = str(item.get("type", "MESH"))
		var vis: bool = bool(item.get("visible", true))
		var locked: bool = bool(item.get("locked", false))
		var parent_name: String = str(item.get("parent", ""))
		var pbone: String = str(item.get("parent_bone", ""))

		var row := HBoxContainer.new()
		row.add_theme_constant_override(&"separation", 3)
		_list_box.add_child(row)

		var prefix: String = ("  └ " if not parent_name.is_empty() else "")
		var icon_name: String = "outliner_ob_mesh"
		match otype.to_upper():
			"ARMATURE":
				icon_name = "outliner_ob_armature"
			"CAMERA":
				icon_name = "outliner_ob_camera"
			"LIGHT":
				icon_name = "outliner_ob_light"
			"CURVE":
				icon_name = "outliner_ob_curve"
			"GPENCIL", "GREASEPENCIL":
				icon_name = "outliner_ob_greasepencil"
			"EMPTY":
				icon_name = "outliner_ob_empty"
			_:
				icon_name = "outliner_ob_mesh"
		var sel_btn := Button.new()
		sel_btn.text = "%s%s%s" % [prefix, oid, (" -> " + pbone if not pbone.is_empty() else "")]
		sel_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		sel_btn.clip_text = true
		sel_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		sel_btn.toggle_mode = true
		sel_btn.set_pressed_no_signal(oid == _selected_id)
		sel_btn.add_theme_font_size_override(&"font_size", 10)
		sel_btn.pressed.connect(func() -> void: object_selected.emit(oid))
		BlenderIcons.apply_button_icon(sel_btn, icon_name, 14)
		row.add_child(sel_btn)
		_row_select_btns[oid] = sel_btn

		var eye_btn := _mini_btn("" if BlenderIcons.get_icon("hide_off") != null else ("Eye" if vis else "Off"), func() -> void:
			command_requested.emit("set_visibility", oid, {"visible": not vis})
		)
		eye_btn.tooltip_text = "Hide in Viewport" if vis else "Show in Viewport"
		BlenderIcons.apply_button_icon(eye_btn, "hide_off" if vis else "hide_on", 13)
		row.add_child(eye_btn)

		var lock_btn := _mini_btn("" if BlenderIcons.get_icon("restrict_select_off") != null else ("Lck" if locked else "Unl"), func() -> void:
			command_requested.emit("set_lock", oid, {"locked": not locked})
		)
		lock_btn.tooltip_text = "Unlock Selection" if locked else "Lock Selection"
		BlenderIcons.apply_button_icon(lock_btn, "restrict_select_on" if locked else "restrict_select_off", 13)
		row.add_child(lock_btn)

		var up_btn := _mini_btn("^", func() -> void:
			command_requested.emit("reorder_outliner", oid, {"direction": "up"})
		)
		row.add_child(up_btn)

		var dn_btn := _mini_btn("v", func() -> void:
			command_requested.emit("reorder_outliner", oid, {"direction": "down"})
		)
		row.add_child(dn_btn)

		var ren_btn := _mini_btn("Ren", func() -> void: rename_requested.emit(oid))
		row.add_child(ren_btn)

		var del_btn := _mini_btn("" if BlenderIcons.get_icon("trash") != null else "Del", func() -> void:
			command_requested.emit("delete", oid, {"selection_mode": "object"})
		)
		del_btn.tooltip_text = "Delete Object"
		BlenderIcons.apply_button_icon(del_btn, "trash", 13)
		row.add_child(del_btn)


func _build_ui(root: Control) -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	for side in ["margin_left", "margin_right", "margin_top", "margin_bottom"]:
		margin.add_theme_constant_override(side, 8)
	root.add_child(margin)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 5)
	margin.add_child(vbox)

	var hdr := HBoxContainer.new()
	hdr.name = "InnerHeader"
	vbox.add_child(hdr)
	var lbl := Label.new()
	lbl.text = "OUTLINER & COLLECTIONS"
	lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	lbl.add_theme_font_size_override(&"font_size", 12)
	lbl.add_theme_color_override(&"font_color", Color(0.40, 0.88, 1.0))
	hdr.add_child(lbl)

	var close_btn := _mini_btn("X", func() -> void:
		_window_mgr.set_panel_visible(_panel_id, false)
	)
	close_btn.tooltip_text = "Close Outliner panel"
	hdr.add_child(close_btn)

	var act_row := HBoxContainer.new()
	act_row.name = "OutlinerActions"
	act_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	act_row.add_theme_constant_override(&"separation", 4)
	vbox.add_child(act_row)

	var add_col := _mini_btn("New Collection", func() -> void:
		command_requested.emit("create_collection", "", {"name": "Collection"})
	)
	add_col.tooltip_text = "Create a new scene Collection"
	BlenderIcons.apply_button_icon(add_col, "collection_new", 13)
	act_row.add_child(add_col)

	var parent_btn := _mini_btn("Parent", func() -> void:
		if not _selected_id.is_empty():
			parent_selected_requested.emit(_selected_id)
	)
	parent_btn.tooltip_text = "Parent selected objects to the active object"
	BlenderIcons.apply_button_icon(parent_btn, "outliner_ob_empty", 13)
	act_row.add_child(parent_btn)

	var unparent_btn := _mini_btn("Unparent", func() -> void:
		if not _selected_id.is_empty():
			command_requested.emit("parent_object", _selected_id, {"parent_id": ""})
	)
	unparent_btn.tooltip_text = "Detach selected object from its parent"
	BlenderIcons.apply_button_icon(unparent_btn, "x", 13)
	act_row.add_child(unparent_btn)

	var unhide_btn := _mini_btn("Unhide All", func() -> void:
		command_requested.emit("unhide_elements", _selected_id, {"unhide_all": true})
	)
	unhide_btn.name = "OutlinerUnhideAllBtn"
	unhide_btn.tooltip_text = "Unhide all hidden objects (or hidden Edit Mode elements)"
	BlenderIcons.apply_button_icon(unhide_btn, "hide_off", 13)
	act_row.add_child(unhide_btn)

	var mode_row := HBoxContainer.new()
	mode_row.name = "OutlinerDisplayModeRow"
	mode_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	mode_row.add_theme_constant_override(&"separation", 4)
	vbox.add_child(mode_row)

	var mode_lbl := Label.new()
	mode_lbl.text = "Display"
	mode_lbl.add_theme_font_size_override(&"font_size", 10)
	mode_lbl.add_theme_color_override(&"font_color", Color(0.55, 0.78, 0.96))
	mode_row.add_child(mode_lbl)

	_display_mode_opt = OptionButton.new()
	_display_mode_opt.name = "OutlinerDisplayModeOption"
	_display_mode_opt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_display_mode_opt.add_theme_font_size_override(&"font_size", 10)
	for i in range(_DISPLAY_MODE_IDS.size()):
		_display_mode_opt.add_item(_DISPLAY_MODE_LABELS[i], i)
	_display_mode_opt.select(0)
	_display_mode_opt.item_selected.connect(func(idx: int) -> void:
		if idx >= 0 and idx < _DISPLAY_MODE_IDS.size():
			command_requested.emit("outliner_ext", "", {"mode": _DISPLAY_MODE_IDS[idx]})
	)
	mode_row.add_child(_display_mode_opt)

	_outliner_data_lbl = Label.new()
	_outliner_data_lbl.name = "OutlinerDataStatus"
	_outliner_data_lbl.add_theme_font_size_override(&"font_size", 10)
	_outliner_data_lbl.add_theme_color_override(&"font_color", Color(0.78, 0.85, 0.92))
	_outliner_data_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_outliner_data_lbl.visible = false
	vbox.add_child(_outliner_data_lbl)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_child(scroll)

	_list_box = VBoxContainer.new()
	_list_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_list_box.add_theme_constant_override(&"separation", 3)
	scroll.add_child(_list_box)


func _mini_btn(txt: String, cb: Callable) -> Button:
	var b := Button.new()
	b.text = txt
	b.add_theme_font_size_override(&"font_size", 9)
	b.pressed.connect(cb)
	return b


func apply_outliner_data(data: Dictionary) -> void:
	var mode: String = str(data.get("mode", _outliner_data_mode)).to_upper()
	_outliner_data_mode = mode
	if _display_mode_opt != null:
		var mi: int = _DISPLAY_MODE_IDS.find(mode)
		if mi >= 0 and _display_mode_opt.selected != mi:
			_display_mode_opt.select(mi)
	if _outliner_data_lbl == null:
		return
	if mode == "VIEW_LAYER":
		_outliner_data_lbl.visible = false
		_outliner_data_lbl.text = ""
		return
	var entries_v: Variant = data.get("entries", [])
	var entries: Array = entries_v if entries_v is Array else []
	var lines: Array[String] = ["%s (%d items)" % [mode, entries.size()]]
	for i in range(mini(entries.size(), 12)):
		var e: Variant = entries[i]
		if e is Dictionary:
			var ed: Dictionary = e as Dictionary
			lines.append("  • %s" % str(ed.get("name", ed.get("data_type", ed.get("type", str(ed))))))
	_outliner_data_lbl.text = "\n".join(lines)
	_outliner_data_lbl.visible = true
