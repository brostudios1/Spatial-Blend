class_name UIAdjustLastOpPanel
extends Node3D

const UIBlenderWidgets = preload("res://scripts/ui_blender_widgets.gd")

## SpatialBlend Blender 5.30 Dynamic Adjust Last Operation (F9 Redo Panel).
## Renders every parameter of the last executed Blender operator using authentic
## Blender Property Split controls (blue FACTOR bars, < val > steppers, enums,
## checkboxes) with safe Apply and Cancel / Revert controls.

signal command_requested(op: String, object_id: String, params: Dictionary)
signal adjust_committed(op: String, params: Dictionary)
signal adjust_cancelled()

const PANEL_ID: String = "adjust_last_op"

var _window_mgr: SpatialWindowManager = null
var _router: VRInputRouter = null
var _header_lbl: Label = null
var _props_box: VBoxContainer = null
var _current_schema: Dictionary = {}
var _edited_params: Dictionary = {}
var _live_applied: bool = false

const DEFAULT_SCHEMA: Dictionary = {
	"op": "bevel",
	"label": "Bevel",
	"object_id": "Cube",
	"props": [
		{"prop": "width", "label": "Width", "kind": "FLOAT", "subtype": "DISTANCE", "value": 0.08, "soft_min": 0.0, "soft_max": 2.0},
		{"prop": "segments", "label": "Segments", "kind": "INT", "value": 2, "soft_min": 1, "soft_max": 16},
		{"prop": "profile", "label": "Profile", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.5, "soft_min": 0.0, "soft_max": 1.0},
		{"prop": "clamp_overlap", "label": "Clamp Overlap", "kind": "BOOL", "value": true},
		{"prop": "affect", "label": "Affect", "kind": "ENUM", "value": "EDGES", "options": ["VERTICES", "EDGES"], "option_labels": ["Vertices", "Edges"]},
	]
}


func setup(window_mgr: SpatialWindowManager, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_router = router
	var panel := _window_mgr.create_panel(
		PANEL_ID,
		"Adjust Last Operation [F9]",
		Vector2(0.42, 0.44),
		Vector2i(740, 760),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(PANEL_ID, false)


func open_panel(cam_xf: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p := _window_mgr.get_panel(PANEL_ID)
	if p != null:
		var fwd: Vector3 = -cam_xf.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = cam_xf.origin + fwd * 0.80 - cam_xf.basis.x * 0.24 - Vector3(0.0, 0.10, 0.0)
		p.look_at(cam_xf.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
	if _current_schema.is_empty():
		apply_last_op_schema(DEFAULT_SCHEMA)
	_window_mgr.set_panel_visible(PANEL_ID, true)
	_window_mgr.bring_panel_to_front(PANEL_ID)
	command_requested.emit("get_last_op_schema", "", {})


func apply_last_op_schema(data: Dictionary) -> void:
	_current_schema = data.duplicate(true)
	_edited_params.clear()
	_live_applied = false
	var op_label: String = str(_current_schema.get("label", _current_schema.get("op", "Last Operation")))
	if _header_lbl != null:
		_header_lbl.text = "v  %s" % op_label
	if _props_box == null:
		return
	for ch in _props_box.get_children():
		ch.queue_free()
	var props_v: Variant = _current_schema.get("props", [])
	var props: Array = props_v as Array if (props_v is Array and (props_v as Array).size() > 0) else (DEFAULT_SCHEMA["props"] as Array)
	for pv in props:
		if not (pv is Dictionary):
			continue
		var pd: Dictionary = pv as Dictionary
		var pid: String = str(pd.get("prop", pd.get("id", "")))
		_edited_params[pid] = pd.get("value", null)
		var row := UIBlenderWidgets.build_property_split_row(
			pd,
			func(p_id: String, val: Variant, _rec: bool = true) -> void:
				_edited_params[p_id] = val
				_live_applied = true
				command_requested.emit("adjust_last_op", str(_current_schema.get("object_id", "")), _edited_params.duplicate())
		)
		_props_box.add_child(row)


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

	var card := PanelContainer.new()
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	card.size_flags_vertical = Control.SIZE_EXPAND_FILL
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
	vbox.add_child(card)

	var card_v := VBoxContainer.new()
	card_v.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	card_v.size_flags_vertical = Control.SIZE_EXPAND_FILL
	card_v.add_theme_constant_override(&"separation", 5)
	card.add_child(card_v)

	_header_lbl = Label.new()
	_header_lbl.text = "v  Bevel"
	_header_lbl.add_theme_font_size_override(&"font_size", 12)
	_header_lbl.add_theme_color_override(&"font_color", UIBlenderWidgets.COLOR_TEXT)
	card_v.add_child(_header_lbl)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	card_v.add_child(scroll)

	_props_box = VBoxContainer.new()
	_props_box.name = "AdjustLastOpProps"
	_props_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_props_box.add_theme_constant_override(&"separation", 4)
	scroll.add_child(_props_box)

	var footer := HBoxContainer.new()
	footer.alignment = BoxContainer.ALIGNMENT_END
	footer.add_theme_constant_override(&"separation", 8)
	vbox.add_child(footer)

	var cancel_btn := Button.new()
	cancel_btn.name = "F9CancelBtn"
	cancel_btn.text = "Cancel / Revert"
	cancel_btn.focus_mode = Control.FOCUS_NONE
	cancel_btn.custom_minimum_size = Vector2(120.0, 30.0)
	cancel_btn.pressed.connect(func() -> void:
		if _live_applied:
			command_requested.emit("undo", "", {})
			_live_applied = false
		adjust_cancelled.emit()
		if _window_mgr != null:
			_window_mgr.set_panel_visible(PANEL_ID, false)
	)
	footer.add_child(cancel_btn)

	var apply_btn := Button.new()
	apply_btn.name = "F9ApplyBtn"
	apply_btn.text = "Apply"
	apply_btn.focus_mode = Control.FOCUS_NONE
	apply_btn.custom_minimum_size = Vector2(96.0, 30.0)
	var sb_ok := StyleBoxFlat.new()
	sb_ok.bg_color = UIBlenderWidgets.COLOR_ACCENT
	sb_ok.set_corner_radius_all(3)
	apply_btn.add_theme_stylebox_override(&"normal", sb_ok)
	apply_btn.add_theme_stylebox_override(&"hover", sb_ok)
	apply_btn.pressed.connect(func() -> void:
		var op_name: String = str(_current_schema.get("op", DEFAULT_SCHEMA["op"]))
		if not _live_applied:
			command_requested.emit("adjust_last_op", str(_current_schema.get("object_id", "")), _edited_params.duplicate())
		_live_applied = false
		adjust_committed.emit(op_name, _edited_params.duplicate())
		if _window_mgr != null:
			_window_mgr.set_panel_visible(PANEL_ID, false)
	)
	footer.add_child(apply_btn)
