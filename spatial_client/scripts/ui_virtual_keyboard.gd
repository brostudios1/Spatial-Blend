class_name UIVirtualKeyboard
extends Node3D

## SpatialBlend v2 — Tactile VR QWERTY Keyboard & Numeric Numpad.
## Used for Rename, Save As, F3 Universal Search, and exact numeric transform entry.

signal submitted(purpose: String, text: String)
signal cancelled()

var _window_mgr: SpatialWindowManager = null
var _panel_id: String = "virtual_keyboard"
var _purpose: String = "search"
var _input_line: LineEdit = null
var _title_label: Label = null
var _shift_on: bool = false


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	var panel := _window_mgr.create_panel(_panel_id, "Spatial Keyboard", Vector2(0.62, 0.34), Vector2i(1240, 660), false)
	_build_keyboard_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


func open_for(purpose: String, prompt_title: String, initial_text: String, anchor_xform: Transform3D) -> void:
	_purpose = purpose
	if _title_label != null:
		_title_label.text = prompt_title
	if _input_line != null:
		_input_line.text = initial_text
	if _window_mgr != null:
		var p := _window_mgr.get_panel(_panel_id)
		if p != null:
			var fwd: Vector3 = -anchor_xform.basis.z
			fwd.y = 0.0
			fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
			p.global_position = anchor_xform.origin + fwd * 0.72 + Vector3(0.0, -0.10, 0.0)
			p.look_at(anchor_xform.origin, Vector3.UP)
			p.rotate_object_local(Vector3.UP, PI)
			p.is_pinned = true
		_window_mgr.set_panel_visible(_panel_id, true)
	if _input_line != null and _window_mgr != null and not _window_mgr._is_vr_mode:
		_input_line.call_deferred(&"grab_focus")
		_input_line.call_deferred(&"select_all")


func close() -> void:
	if _input_line != null and _input_line.has_focus():
		_input_line.release_focus()
	if _window_mgr != null:
		_window_mgr.set_panel_visible(_panel_id, false)


func _build_keyboard_ui(root: Control) -> void:
	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override(&"separation", 5)
	root.add_child(vbox)

	var top := HBoxContainer.new()
	top.name = "InnerHeader"
	vbox.add_child(top)
	_title_label = Label.new()
	_title_label.text = "VR Keyboard"
	_title_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_title_label.add_theme_font_size_override(&"font_size", 12)
	_title_label.add_theme_color_override(&"font_color", Color(0.40, 0.88, 1.0))
	top.add_child(_title_label)

	var cancel_btn := Button.new()
	cancel_btn.text = "Close"
	cancel_btn.pressed.connect(func() -> void:
		close()
		cancelled.emit()
	)
	top.add_child(cancel_btn)

	_input_line = LineEdit.new()
	_input_line.placeholder_text = "Type or tap keys..."
	_input_line.text_submitted.connect(func(txt: String) -> void: _commit(txt))
	vbox.add_child(_input_line)

	var rows: Array[Array] = [
		["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "."],
		["q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "_"],
		["a", "s", "d", "f", "g", "h", "j", "k", "l", "/"],
		["SHIFT", "z", "x", "c", "v", "b", "n", "m", "BKSP"],
		["SPACE", "CLEAR", "ENTER"],
	]

	for row in rows:
		var hb := HBoxContainer.new()
		hb.add_theme_constant_override(&"separation", 3)
		vbox.add_child(hb)
		for key_str in row:
			var k: String = str(key_str)
			var btn := Button.new()
			btn.text = k
			btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			btn.add_theme_font_size_override(&"font_size", 11)
			btn.pressed.connect(func() -> void: _on_key(k))
			hb.add_child(btn)


func _on_key(k: String) -> void:
	if _input_line == null:
		return
	match k:
		"SHIFT":
			_shift_on = not _shift_on
		"BKSP":
			if _input_line.text.length() > 0:
				_input_line.text = _input_line.text.substr(0, _input_line.text.length() - 1)
		"SPACE":
			_input_line.text += " "
		"CLEAR":
			_input_line.text = ""
		"ENTER":
			_commit(_input_line.text)
		_:
			var ch: String = k.to_upper() if _shift_on else k
			_input_line.text += ch
			_shift_on = false


func _commit(txt: String) -> void:
	close()
	submitted.emit(_purpose, txt.strip_edges())
