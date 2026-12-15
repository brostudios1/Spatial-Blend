class_name UIWorkspacePalette
extends Node3D

## SpatialBlend v2 — Compact 3-Band Hand Palette, ContextRadialMenu & RadialPuppet Host.
##
## Compact 3-Band Architecture (~0.38 x 0.24 m):
##   - Band 1 (Header): Mode Status Pill, [Tab] Mode Switch, Workspace Selector, Swap L/R, Re-Dock
##   - Band 2 (Dynamic Context Dock): Mode x Selection controls (Object / Edit / Weight / Anim / Nodes)
##   - Band 3 (Core Action Grid + Bottom Strip): 4x2 selection-guarded grid (with Add Shape / Windows / Settings
##     sub-pages) + Point Select, Orb Select, Clear Sel, + Shape, Windows, Quick Render [F12], Selected readout.
##
## Viewport Shading [Z] lives in the dedicated 8-Way Shading Radial Menu (Support B Hold / Stick Click).

signal workspace_selected(workspace_name: String)
signal tool_selected(tool_name: String)
signal action_requested(action_id: String)
signal primitive_requested(prim_name: String)
signal swatch_requested(swatch_name: String)
signal redock_requested()
signal hand_swap_requested()
signal f9_parameter_adjusted(param_name: String, value: float)
signal context_radial_action(action_id: String)
signal context_radial_flick_confirmed(action_id: String)
signal radial_slice_hovered(slice_index: int)
signal dock_slider_changed(slider_id: String, value: float)
signal paint_color_selected(col: Color)
signal keyboard_requested(purpose: String, prompt: String, initial_text: String)
signal settings_changed(setting_key: String, value: Variant)
signal button_hovered()

const RADIAL_COLLISION_LAYER: int = ContextRadialMenu.RADIAL_COLLISION_LAYER
const WORKSPACES: Array[String] = ["Simple", "Layout", "Modeling", "Sculpt & Draw", "Shading", "GeoNodes", "Animation"]
const WORKSPACE_SHORT_LABELS: Dictionary = {
	"Simple": "Simple",
	"Layout": "Layout",
	"Modeling": "Model",
	"Sculpt & Draw": "Sculpt",
	"Shading": "Shade",
	"GeoNodes": "Nodes",
	"Animation": "Anim",
}
const PANEL_SIZE_M: Vector2 = Vector2(0.38, 0.24)
const PANEL_RES_PX: Vector2i = Vector2i(1160, 720)
const HOVER_SCALE_FACTOR: float = 1.08

var context_radial: ContextRadialMenu = null
var radial_puppet: RadialPuppet = null

var _window_mgr: SpatialWindowManager = null
var _panel_id: String = "workspace_palette"
var _workspace_dropdown_btn: Button = null
var _workspace_dropdown_popup: PanelContainer = null
var _workspace_dropdown_items: Dictionary = {} # workspace_name -> Button
var _tool_buttons: Dictionary = {}
var _quick_tool_buttons: Dictionary = {}
var _active_shading_mode: String = "material"
var _selection_guarded_buttons: Array[Dictionary] = [] # [{btn: Button, needs_sub: bool}]
var _last_has_obj: bool = false
var _last_sel_mode: String = "object"
var _last_sub_count: int = 0
var _last_selected_name: String = ""
var _mode_status_pill: Label = null
var _mode_switch_btn: Button = null
var _pose_mode_btn: Button = null
var _vr_mode_header_btn: Button = null
var _is_vr_mode_active: bool = false
var _selection_target_badge: Label = null
var _bottom_status_bar: PanelContainer = null
var _bottom_status_hbox: HBoxContainer = null
var _status_sep_label: Label = null
var _bottom_status_label: Label = null
var _scene_budget_label: Label = null
var _windows_btn: Button = null
var _has_bound_armature: bool = false
var _enter_pose_prompt_active: bool = false
var _active_context_mode: String = "object" # object | edit | pose | weight_paint | animation | nodes
var _active_selection_type: String = "MESH"
var _active_edit_comp: String = "vertex"
var _active_bone_part: String = "body" # body | head | tail
var _armature_x_mirror: bool = false
var _transform_space_local: bool = false
var _prop_edit_enabled: bool = false
var _prop_radius_val: float = 0.45
var _weight_brush_mode: String = "MIX"
var _weight_val: float = 1.0
var _weight_rad: float = 0.25
var _weight_str: float = 0.85
var _sculpt_rad: float = 0.18
var _sculpt_str: float = 0.50
var _ui_sfx_enabled: bool = true
var _haptics_enabled: bool = true
var _ui_sfx_player: AudioStreamPlayer = null
var _ui_sfx_click: AudioStreamWAV = null
var _ui_sfx_hover: AudioStreamWAV = null
var _anim_frame_val: int = 1
var _anim_frame_max: int = 120
var _anim_auto_key: bool = false
var _nodes_preview_on: bool = true
var _mode_dock_panel: PanelContainer = null
var _mode_dock_hbox: HBoxContainer = null
var _mode_dock_badge: Label = null
var _action_grid: GridContainer = null
var _settings_box: VBoxContainer = null
var _subpage_bar: HBoxContainer = null
var _subpage_back_btn: Button = null
var _subpage_title: Label = null
var _context_strip: HBoxContainer = null
var _status_text_cache: String = ""
var _active_workspace: String = "Simple"
var _subpage: String = ""
var _active_tool: String = "select"
var _nodes_currently_visible: bool = false

# Ergonomic Settings state (mirrored to VRInputRouter & VRRigController)
var _radial_tap_toggle_mode: bool = false
var _lap_rest_offset_enabled: bool = false
var _lap_rest_pitch_deg: float = 22.0
var _lap_rest_height_m: float = 0.24
var _orb_brush_active: bool = false
var _orb_brush_remove: bool = false
var _multi_select_active: bool = false
var _multi_selected_names: Array[String] = []

# Customizable Texture Paint swatches + Hold-Trigger Color Picker state
var _paint_swatches: Array[Array] = [
	[Color(0.20, 0.92, 0.98), "Cyan"],
	[Color(0.98, 0.42, 0.32), "Coral"],
	[Color(0.98, 0.82, 0.24), "Gold"],
	[Color(0.96, 0.96, 0.96), "White"],
	[Color(0.24, 0.92, 0.52), "Emerald"],
	[Color(0.18, 0.20, 0.25), "Dark"],
]
var _active_paint_swatch_idx: int = 0
var _paint_swatch_btns: Array[Button] = []
var _swatch_hold_timer: Timer = null
var _swatch_hold_idx: int = -1
var _swatch_hold_triggered: bool = false
var _paint_color_picker_node: ColorPicker = null
var _paint_hex_edit: LineEdit = null
var _paint_apply_col_cb: Callable = Callable()

# Floating F9 Adjust Last Op Window (replaces Hold-B flick puppet so user can Apply, Reset, Undo, or Cancel)
var _f9_panel_id: String = "f9_adjust_panel"
var _f9_op_name: String = "extrude"
var _f9_param_name: String = "amount"
var _f9_initial_val: float = 0.25
var _f9_current_val: float = 0.25
var _f9_min_val: float = 0.01
var _f9_max_val: float = 1.50
var _f9_title_lbl: Label = null
var _f9_val_lbl: Label = null
var _f9_slider: HSlider = null
var _f9_syncing: bool = false


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	_swatch_hold_timer = Timer.new()
	_swatch_hold_timer.name = "PaintSwatchHoldTimer"
	_swatch_hold_timer.one_shot = true
	_swatch_hold_timer.wait_time = 0.35
	_swatch_hold_timer.timeout.connect(_on_paint_swatch_hold_timeout)
	add_child(_swatch_hold_timer)
	var panel := _window_mgr.create_panel(_panel_id, "SpatialBlend Studio", PANEL_SIZE_M, PANEL_RES_PX, true)
	_build_palette_ui(panel.root_control)

	radial_puppet = RadialPuppet.new()
	add_child(radial_puppet)
	radial_puppet.parameter_adjusted.connect(func(pname: String, val: float) -> void:
		f9_parameter_adjusted.emit(pname, val)
	)
	_build_f9_adjust_window()

	context_radial = ContextRadialMenu.new()
	add_child(context_radial)
	context_radial.radial_action_triggered.connect(func(act_id: String, from_flick: bool) -> void:
		if from_flick:
			context_radial_flick_confirmed.emit(act_id)
		context_radial_action.emit(act_id)
	)
	context_radial.radial_slice_hovered.connect(func(idx: int) -> void:
		radial_slice_hovered.emit(idx)
	)


func set_status_text(txt: String) -> void:
	_status_text_cache = txt.strip_edges()
	_refresh_bottom_status_line()


func get_bottom_status_line_text() -> String:
	var sel_t: String = _selection_target_badge.text if _selection_target_badge != null else ""
	if _status_text_cache.is_empty():
		return sel_t
	return "%s  |  %s" % [sel_t, _status_text_cache]


func set_has_bound_armature(has_arm: bool) -> void:
	var changed: bool = (_has_bound_armature != has_arm)
	_has_bound_armature = has_arm
	if changed:
		_refresh_mode_and_selection_badges()
		_rebuild_mode_context_dock()


func set_enter_pose_prompt(active: bool) -> void:
	var changed: bool = (_enter_pose_prompt_active != active)
	_enter_pose_prompt_active = active
	if changed:
		_rebuild_mode_context_dock()


func _refresh_bottom_status_line() -> void:
	var has_status: bool = not _status_text_cache.is_empty()
	if _status_sep_label != null:
		_status_sep_label.visible = has_status
	if _bottom_status_label != null:
		_bottom_status_label.visible = has_status
		_bottom_status_label.text = _status_text_cache


func set_scene_budget_text(budget_txt: String) -> void:
	if _scene_budget_label != null:
		_scene_budget_label.text = budget_txt
		_scene_budget_label.visible = not budget_txt.is_empty()


func set_last_op_meta(op_name: String, param_name: String, cur_val: float, min_v: float, max_v: float) -> void:
	_f9_op_name = op_name
	_f9_param_name = param_name
	_f9_initial_val = cur_val
	_f9_current_val = cur_val
	_f9_min_val = min_v
	_f9_max_val = max_v
	_sync_f9_window_ui()
	if radial_puppet != null:
		radial_puppet.set_last_op_meta(op_name, param_name, cur_val, min_v, max_v)


func set_active_tool(tool_name: String) -> void:
	_active_tool = tool_name
	for tid in _tool_buttons.keys():
		var b: Button = _tool_buttons[tid]
		if is_instance_valid(b):
			b.set_pressed_no_signal(str(tid) == tool_name)
	for qtid in _quick_tool_buttons.keys():
		var qb: Button = _quick_tool_buttons[qtid]
		if is_instance_valid(qb):
			qb.set_pressed_no_signal(str(qtid) == tool_name)


func set_active_shading_mode(mode_name: String) -> void:
	_active_shading_mode = mode_name.to_lower().strip_edges()


func set_nodes_view_active(vis: bool) -> void:
	_nodes_currently_visible = vis


func set_vr_mode_active(is_vr: bool) -> void:
	_is_vr_mode_active = is_vr
	if _vr_mode_header_btn != null:
		_vr_mode_header_btn.text = "Flat [F9]" if is_vr else "VR [F9]"


func update_selection_availability(
	has_obj: bool,
	sel_mode: String,
	sub_count: int,
	selected_name: String = "",
	obj_type: String = ""
) -> void:
	_last_has_obj = has_obj
	_last_sel_mode = sel_mode
	_last_sub_count = sub_count
	if not selected_name.is_empty() or not has_obj:
		_last_selected_name = selected_name if has_obj else ""
	if not obj_type.is_empty():
		_active_selection_type = obj_type.to_upper()
	var ready_for_edit: bool = has_obj and (sel_mode == "object" or sub_count > 0)
	for rec in _selection_guarded_buttons:
		var btn: Button = rec.get("btn", null) as Button
		if btn == null or not is_instance_valid(btn):
			continue
		var needs_sub: bool = bool(rec.get("needs_sub", false))
		btn.disabled = (not ready_for_edit) if needs_sub else (not has_obj)
	_refresh_mode_and_selection_badges()


func _refresh_mode_and_selection_badges() -> void:
	var in_edit: bool = (_active_context_mode == "edit") or (_last_sel_mode != "object")
	if _mode_status_pill != null:
		if in_edit:
			_mode_status_pill.text = "EDIT RIG" if _active_selection_type == "ARMATURE" else "EDIT"
			_mode_status_pill.add_theme_color_override(&"font_color", Color(1.0, 0.86, 0.28))
		elif _active_context_mode == "pose":
			_mode_status_pill.text = "POSE"
			_mode_status_pill.add_theme_color_override(&"font_color", Color(0.24, 0.96, 1.0))
		elif _active_context_mode == "weight_paint":
			_mode_status_pill.text = "WEIGHT"
			_mode_status_pill.add_theme_color_override(&"font_color", Color(1.0, 0.56, 0.30))
		elif _active_context_mode == "animation":
			_mode_status_pill.text = "ANIM"
			_mode_status_pill.add_theme_color_override(&"font_color", Color(0.42, 0.96, 0.68))
		elif _active_context_mode == "sculpt":
			_mode_status_pill.text = "SCULPT"
			_mode_status_pill.add_theme_color_override(&"font_color", Color(0.98, 0.44, 0.68))
		elif _active_context_mode == "gp3_draw":
			_mode_status_pill.text = "DRAW GP3"
			_mode_status_pill.add_theme_color_override(&"font_color", Color(1.0, 0.84, 0.28))
		elif _active_context_mode == "nodes":
			_mode_status_pill.text = "NODES"
			_mode_status_pill.add_theme_color_override(&"font_color", Color(0.76, 0.58, 1.0))
		else:
			_mode_status_pill.text = "OBJECT"
			_mode_status_pill.add_theme_color_override(&"font_color", Color(0.36, 0.92, 1.0))

	var in_pose: bool = (_active_context_mode == "pose")
	var show_arm_modes: bool = (_active_selection_type == "ARMATURE") or _has_bound_armature or in_pose
	if _mode_switch_btn != null:
		if in_pose:
			_mode_switch_btn.text = "Edit Bones"
		elif in_edit:
			_mode_switch_btn.text = "Object [Tab]"
		elif _active_selection_type == "ARMATURE":
			_mode_switch_btn.text = "Edit Bones"
		else:
			_mode_switch_btn.text = "Edit [Tab]"
		var m_st := StyleBoxFlat.new()
		m_st.bg_color = Color(0.42, 0.24, 0.08, 0.96) if in_edit else Color(0.10, 0.26, 0.42, 0.96)
		m_st.border_color = Color(1.0, 0.78, 0.26, 0.98) if in_edit else Color(0.34, 0.88, 1.0, 0.96)
		m_st.set_border_width_all(2)
		m_st.set_corner_radius_all(5)
		m_st.content_margin_left = 7
		m_st.content_margin_right = 7
		_mode_switch_btn.add_theme_stylebox_override(&"normal", m_st)

	if _pose_mode_btn != null:
		_pose_mode_btn.visible = show_arm_modes
		_pose_mode_btn.text = "Object" if in_pose else "Pose Mode"
		var p_st := StyleBoxFlat.new()
		p_st.bg_color = Color(0.08, 0.36, 0.34, 0.98) if not in_pose else Color(0.12, 0.22, 0.36, 0.96)
		p_st.border_color = Color(0.26, 0.96, 0.84, 1.0) if not in_pose else Color(0.36, 0.86, 1.0, 0.96)
		p_st.set_border_width_all(2)
		p_st.set_corner_radius_all(5)
		p_st.content_margin_left = 7
		p_st.content_margin_right = 7
		_pose_mode_btn.add_theme_stylebox_override(&"normal", p_st)

	if _selection_target_badge != null:
		if not _last_has_obj:
			_selection_target_badge.text = "Selected: None"
			_selection_target_badge.add_theme_color_override(&"font_color", Color(0.62, 0.70, 0.80))
		elif _last_sel_mode == "object" and _active_context_mode == "object" and _multi_selected_names.size() > 1:
			var disp_names: String = " + ".join(_multi_selected_names.slice(0, 2))
			if _multi_selected_names.size() > 2:
				disp_names += " + ..."
			_selection_target_badge.text = "Selected: %s (%d Objects)" % [disp_names, _multi_selected_names.size()]
			_selection_target_badge.add_theme_color_override(&"font_color", Color(1.0, 0.68, 0.14))
		elif _active_selection_type == "ARMATURE":
			var arm_nm: String = _last_selected_name if not _last_selected_name.is_empty() else "Armature"
			if _active_context_mode == "edit":
				_selection_target_badge.text = "Selected: %s (Edit Bones)" % arm_nm
				_selection_target_badge.add_theme_color_override(&"font_color", Color(1.0, 0.78, 0.24))
			elif _active_context_mode == "pose":
				_selection_target_badge.text = "Selected: %s (Pose)" % arm_nm
				_selection_target_badge.add_theme_color_override(&"font_color", Color(0.32, 0.96, 0.88))
			else:
				_selection_target_badge.text = "Selected: %s (Armature)" % arm_nm
				_selection_target_badge.add_theme_color_override(&"font_color", Color(1.0, 0.55, 0.10))
		elif _last_sel_mode != "object":
			var nm: String = _last_selected_name if not _last_selected_name.is_empty() else "Mesh"
			if _last_sub_count > 0:
				_selection_target_badge.text = "Selected: %s • %d %s" % [nm, _last_sub_count, _last_sel_mode.capitalize()]
				_selection_target_badge.add_theme_color_override(&"font_color", Color(0.32, 0.98, 0.74))
			else:
				_selection_target_badge.text = "Selected: %s (0 %s)" % [nm, _last_sel_mode]
				_selection_target_badge.add_theme_color_override(&"font_color", Color(1.0, 0.78, 0.34))
		else:
			var nm2: String = _last_selected_name if not _last_selected_name.is_empty() else "Object"
			_selection_target_badge.text = "Selected: %s" % nm2
			_selection_target_badge.add_theme_color_override(&"font_color", Color(0.38, 0.94, 1.0))
	_refresh_bottom_status_line()


func set_workspace(ws_name: String) -> void:
	_active_workspace = ws_name
	_subpage = ""
	if _subpage_bar != null:
		_subpage_bar.visible = false
	if _settings_box != null:
		_settings_box.visible = false
	if _action_grid != null:
		_action_grid.visible = true
	if _windows_btn != null:
		_windows_btn.set_pressed_no_signal(false)
	if _workspace_dropdown_btn != null:
		_workspace_dropdown_btn.text = "WS: %s ▾" % str(WORKSPACE_SHORT_LABELS.get(ws_name, ws_name))
		_workspace_dropdown_btn.set_pressed_no_signal(false)
	if _workspace_dropdown_popup != null:
		_workspace_dropdown_popup.visible = false
	for w_key in _workspace_dropdown_items.keys():
		var wb: Button = _workspace_dropdown_items[w_key]
		if is_instance_valid(wb):
			wb.set_pressed_no_signal(str(w_key) == ws_name)
	_rebuild_action_tiles(ws_name)


func set_workspace_dropdown_open(open_now: bool) -> void:
	if _workspace_dropdown_popup != null:
		_workspace_dropdown_popup.visible = open_now
	if _workspace_dropdown_btn != null:
		_workspace_dropdown_btn.set_pressed_no_signal(open_now)
		var short_lbl: String = str(WORKSPACE_SHORT_LABELS.get(_active_workspace, _active_workspace))
		_workspace_dropdown_btn.text = "WS: %s %s" % [short_lbl, "▴" if open_now else "▾"]


func is_workspace_dropdown_open() -> bool:
	return _workspace_dropdown_popup != null and _workspace_dropdown_popup.visible


func open_add_primitives_page() -> void:
	_subpage = "add_primitives"
	if _subpage_bar != null:
		_subpage_bar.visible = true
	if _subpage_back_btn != null:
		_subpage_back_btn.text = "← %s" % str(WORKSPACE_SHORT_LABELS.get(_active_workspace, _active_workspace))
	if _subpage_title != null:
		_subpage_title.text = "ADD 3D SHAPE [Shift+A]"
	if _settings_box != null:
		_settings_box.visible = false
	if _action_grid != null:
		_action_grid.visible = true
	if _windows_btn != null:
		_windows_btn.set_pressed_no_signal(false)
	_rebuild_primitives_tiles()


func open_windows_page() -> void:
	_subpage = "windows"
	if _subpage_bar != null:
		_subpage_bar.visible = true
	if _subpage_back_btn != null:
		_subpage_back_btn.text = "← %s" % str(WORKSPACE_SHORT_LABELS.get(_active_workspace, _active_workspace))
	if _subpage_title != null:
		_subpage_title.text = "Windows & Options"
	if _settings_box != null:
		_settings_box.visible = false
	if _action_grid != null:
		_action_grid.visible = true
	if _windows_btn != null:
		_windows_btn.set_pressed_no_signal(true)
	_rebuild_windows_tiles()


func open_settings_page() -> void:
	_subpage = "settings"
	if _subpage_bar != null:
		_subpage_bar.visible = true
	if _subpage_back_btn != null:
		_subpage_back_btn.text = "← Windows / Options"
	if _subpage_title != null:
		_subpage_title.text = "ERGONOMICS & INPUT SETTINGS"
	if _action_grid != null:
		_action_grid.visible = false
	if _settings_box != null:
		_settings_box.visible = true
		_rebuild_settings_controls()


func open_paint_color_picker(swatch_idx: int = -1) -> void:
	if swatch_idx >= 0 and swatch_idx < _paint_swatches.size():
		_active_paint_swatch_idx = swatch_idx
	_subpage = "paint_color"
	if _subpage_bar != null:
		_subpage_bar.visible = true
	if _subpage_back_btn != null:
		_subpage_back_btn.text = "← Back to Paint"
	if _subpage_title != null:
		_subpage_title.text = "PAINT COLOR PICKER (HSV WHEEL)"
	if _action_grid != null:
		_action_grid.visible = false
	if _settings_box != null:
		_settings_box.visible = true
		_rebuild_paint_color_picker()


func is_paint_color_picker_open() -> bool:
	return _subpage == "paint_color" and _settings_box != null and _settings_box.visible


func set_paint_swatch_color(swatch_idx: int, col: Color) -> void:
	if swatch_idx < 0 or swatch_idx >= _paint_swatches.size():
		return
	_paint_swatches[swatch_idx][0] = col
	_refresh_paint_swatch_buttons()
	paint_color_selected.emit(col)
	action_requested.emit("paint_color:%s" % col.to_html(false))


func apply_paint_hex_color(raw_hex: String) -> bool:
	var cleaned: String = raw_hex.strip_edges().to_upper()
	if not cleaned.begins_with("#"):
		cleaned = "#" + cleaned
	if not Color.html_is_valid(cleaned):
		if _paint_hex_edit != null and _active_paint_swatch_idx >= 0 and _active_paint_swatch_idx < _paint_swatches.size():
			_paint_hex_edit.text = "#" + (_paint_swatches[_active_paint_swatch_idx][0] as Color).to_html(false).to_upper()
		return false
	var nc: Color = Color.html(cleaned)
	nc.a = 1.0
	if _paint_apply_col_cb.is_valid():
		_paint_apply_col_cb.call(nc, false)
	else:
		set_paint_swatch_color(_active_paint_swatch_idx, nc)
	if _paint_hex_edit != null:
		_paint_hex_edit.text = "#" + nc.to_html(false).to_upper()
	return true


func _on_paint_swatch_hold_timeout() -> void:
	if _swatch_hold_idx < 0 or _swatch_hold_idx >= _paint_swatches.size():
		return
	_swatch_hold_triggered = true
	open_paint_color_picker(_swatch_hold_idx)


func _refresh_paint_swatch_buttons() -> void:
	for i in range(mini(_paint_swatch_btns.size(), _paint_swatches.size())):
		var btn: Button = _paint_swatch_btns[i]
		if not is_instance_valid(btn):
			continue
		var sw_col: Color = _paint_swatches[i][0]
		var is_act: bool = (i == _active_paint_swatch_idx)
		var sw_st := StyleBoxFlat.new()
		sw_st.bg_color = sw_col
		sw_st.set_corner_radius_all(4)
		sw_st.set_border_width_all(2)
		sw_st.border_color = Color(0.95, 0.98, 1.0, 1.0) if is_act else Color(0.08, 0.12, 0.18, 0.95)
		btn.add_theme_stylebox_override(&"normal", sw_st)
		btn.add_theme_stylebox_override(&"hover", sw_st)
		btn.add_theme_stylebox_override(&"pressed", sw_st)


func close_subpage() -> void:
	if _subpage == "settings":
		open_windows_page()
		return
	_subpage = ""
	if _subpage_bar != null:
		_subpage_bar.visible = false
	if _settings_box != null:
		_settings_box.visible = false
	if _action_grid != null:
		_action_grid.visible = true
	if _windows_btn != null:
		_windows_btn.set_pressed_no_signal(false)
	_rebuild_action_tiles(_active_workspace)


# ---------------------------------------------------------------------------
# RadialPuppet & ContextRadialMenu Facade (Clean Delegation)
# ---------------------------------------------------------------------------

func is_context_radial_open() -> bool:
	return context_radial != null and context_radial.is_open()


func is_f9_window_open() -> bool:
	return _window_mgr != null and _window_mgr.is_panel_visible(_f9_panel_id)


func open_f9_window(anchor: Transform3D, cam_pos: Vector3 = Vector3.ZERO) -> void:
	if _window_mgr == null:
		return
	var p := _window_mgr.get_panel(_f9_panel_id)
	if p == null:
		return
	_f9_current_val = _f9_initial_val
	_sync_f9_window_ui()
	if cam_pos != Vector3.ZERO and cam_pos.distance_to(anchor.origin) > 0.05:
		var look_dir: Vector3 = (anchor.origin - cam_pos).normalized()
		p.global_position = anchor.origin + look_dir * 0.06 + Vector3(0.0, 0.04, 0.0)
		p.look_at(cam_pos, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
	else:
		var fwd: Vector3 = -anchor.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = anchor.origin + fwd * 0.65 + Vector3(0.0, 0.04, 0.0)
		p.look_at(anchor.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
	p.is_pinned = true
	_window_mgr.set_panel_visible(_f9_panel_id, true)
	_window_mgr.bring_panel_to_front(_f9_panel_id)


func close_f9_window() -> void:
	if _window_mgr != null:
		_window_mgr.set_panel_visible(_f9_panel_id, false)


func toggle_f9_window(anchor: Transform3D, cam_pos: Vector3 = Vector3.ZERO) -> void:
	if is_f9_window_open():
		close_f9_window()
	else:
		open_f9_window(anchor, cam_pos)


func _sync_f9_window_ui() -> void:
	_f9_syncing = true
	if _f9_title_lbl != null:
		_f9_title_lbl.text = "%s — %s" % [_f9_op_name.to_upper(), _f9_param_name]
	if _f9_slider != null:
		_f9_slider.min_value = _f9_min_val
		_f9_slider.max_value = maxf(_f9_max_val, _f9_min_val + 0.001)
		_f9_slider.step = maxf((_f9_max_val - _f9_min_val) / 200.0, 0.001)
		_f9_slider.set_value_no_signal(clampf(_f9_current_val, _f9_min_val, _f9_max_val))
	if _f9_val_lbl != null:
		_f9_val_lbl.text = "%.3f" % _f9_current_val
	_f9_syncing = false


func _build_f9_adjust_window() -> void:
	if _window_mgr == null:
		return
	var panel := _window_mgr.create_panel(
		_f9_panel_id,
		"Adjust Last Op [F9]",
		Vector2(0.36, 0.22),
		Vector2i(760, 460),
		false
	)
	_window_mgr.set_panel_visible(_f9_panel_id, false)

	var margin := MarginContainer.new()
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override(&"margin_left", 16)
	margin.add_theme_constant_override(&"margin_right", 16)
	margin.add_theme_constant_override(&"margin_top", 12)
	margin.add_theme_constant_override(&"margin_bottom", 14)
	panel.root_control.add_child(margin)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 12)
	margin.add_child(vbox)

	# Header Row
	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override(&"separation", 8)
	vbox.add_child(hdr)

	_f9_title_lbl = Label.new()
	_f9_title_lbl.name = "F9TitleLabel"
	_f9_title_lbl.text = "EXTRUDE — amount"
	_f9_title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_f9_title_lbl.add_theme_font_size_override(&"font_size", 20)
	_f9_title_lbl.add_theme_color_override(&"font_color", Color(0.45, 0.92, 1.0))
	hdr.add_child(_f9_title_lbl)

	var close_x := Button.new()
	close_x.name = "F9CloseBtn"
	close_x.text = "X"
	close_x.custom_minimum_size = Vector2(44, 40)
	close_x.add_theme_font_size_override(&"font_size", 18)
	close_x.pressed.connect(close_f9_window)
	hdr.add_child(close_x)

	var hint_lbl := Label.new()
	hint_lbl.text = "Adjust value below, then press Apply — or Cancel to bail with zero changes."
	hint_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint_lbl.add_theme_font_size_override(&"font_size", 14)
	hint_lbl.add_theme_color_override(&"font_color", Color(0.74, 0.84, 0.94))
	vbox.add_child(hint_lbl)

	# Slider + Step Buttons + Value Readout Row
	var val_row := HBoxContainer.new()
	val_row.add_theme_constant_override(&"separation", 8)
	vbox.add_child(val_row)

	var dec_btn := Button.new()
	dec_btn.name = "F9DecBtn"
	dec_btn.text = "-"
	dec_btn.custom_minimum_size = Vector2(46, 44)
	dec_btn.add_theme_font_size_override(&"font_size", 20)
	dec_btn.pressed.connect(func() -> void:
		var step_v: float = maxf((_f9_max_val - _f9_min_val) * 0.05, 0.01)
		_f9_current_val = clampf(_f9_current_val - step_v, _f9_min_val, _f9_max_val)
		_sync_f9_window_ui()
	)
	val_row.add_child(dec_btn)

	_f9_slider = HSlider.new()
	_f9_slider.name = "F9ValueSlider"
	_f9_slider.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_f9_slider.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	_f9_slider.custom_minimum_size = Vector2(0, 40)
	_f9_slider.value_changed.connect(func(v: float) -> void:
		if not _f9_syncing:
			_f9_current_val = v
			if _f9_val_lbl != null:
				_f9_val_lbl.text = "%.3f" % _f9_current_val
	)
	val_row.add_child(_f9_slider)

	var inc_btn := Button.new()
	inc_btn.name = "F9IncBtn"
	inc_btn.text = "+"
	inc_btn.custom_minimum_size = Vector2(46, 44)
	inc_btn.add_theme_font_size_override(&"font_size", 20)
	inc_btn.pressed.connect(func() -> void:
		var step_v: float = maxf((_f9_max_val - _f9_min_val) * 0.05, 0.01)
		_f9_current_val = clampf(_f9_current_val + step_v, _f9_min_val, _f9_max_val)
		_sync_f9_window_ui()
	)
	val_row.add_child(inc_btn)

	_f9_val_lbl = Label.new()
	_f9_val_lbl.name = "F9ValueLabel"
	_f9_val_lbl.text = "0.250"
	_f9_val_lbl.custom_minimum_size = Vector2(82, 0)
	_f9_val_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_f9_val_lbl.add_theme_font_size_override(&"font_size", 18)
	_f9_val_lbl.add_theme_color_override(&"font_color", Color(0.95, 0.98, 1.0))
	val_row.add_child(_f9_val_lbl)

	# Action Row: Apply | Reset | Undo | Cancel
	var act_row := HBoxContainer.new()
	act_row.add_theme_constant_override(&"separation", 10)
	vbox.add_child(act_row)

	var apply_btn := Button.new()
	apply_btn.name = "F9ApplyBtn"
	apply_btn.text = "Apply"
	apply_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	apply_btn.custom_minimum_size = Vector2(0, 48)
	apply_btn.add_theme_font_size_override(&"font_size", 17)
	var st_apply := StyleBoxFlat.new()
	st_apply.bg_color = Color(0.10, 0.42, 0.56, 0.98)
	st_apply.border_color = Color(0.32, 0.94, 1.0, 0.98)
	st_apply.set_border_width_all(2)
	st_apply.set_corner_radius_all(8)
	apply_btn.add_theme_stylebox_override(&"normal", st_apply)
	apply_btn.pressed.connect(func() -> void:
		_f9_initial_val = _f9_current_val
		f9_parameter_adjusted.emit(_f9_param_name, _f9_current_val)
		close_f9_window()
	)
	act_row.add_child(apply_btn)

	var reset_btn := Button.new()
	reset_btn.name = "F9ResetBtn"
	reset_btn.text = "Reset"
	reset_btn.custom_minimum_size = Vector2(104, 48)
	reset_btn.add_theme_font_size_override(&"font_size", 16)
	reset_btn.pressed.connect(func() -> void:
		_f9_current_val = _f9_initial_val
		_sync_f9_window_ui()
	)
	act_row.add_child(reset_btn)

	var undo_btn := Button.new()
	undo_btn.name = "F9UndoBtn"
	undo_btn.text = "Undo"
	undo_btn.custom_minimum_size = Vector2(104, 48)
	undo_btn.add_theme_font_size_override(&"font_size", 16)
	undo_btn.pressed.connect(func() -> void:
		tool_selected.emit("undo")
		close_f9_window()
	)
	act_row.add_child(undo_btn)

	var cancel_btn := Button.new()
	cancel_btn.name = "F9CancelBtn"
	cancel_btn.text = "Cancel"
	cancel_btn.custom_minimum_size = Vector2(110, 48)
	cancel_btn.add_theme_font_size_override(&"font_size", 16)
	var st_cancel := StyleBoxFlat.new()
	st_cancel.bg_color = Color(0.32, 0.12, 0.14, 0.98)
	st_cancel.border_color = Color(0.92, 0.36, 0.36, 0.95)
	st_cancel.set_border_width_all(2)
	st_cancel.set_corner_radius_all(8)
	cancel_btn.add_theme_stylebox_override(&"normal", st_cancel)
	cancel_btn.pressed.connect(close_f9_window)
	act_row.add_child(cancel_btn)

	_sync_f9_window_ui()


func is_radial_puppet_open() -> bool:
	return is_f9_window_open() or (radial_puppet != null and radial_puppet.is_open())


func open_radial_puppet(anchor: Transform3D, cam_pos: Vector3 = Vector3.ZERO) -> void:
	if radial_puppet != null:
		radial_puppet.open_puppet(anchor, cam_pos)


func update_radial_puppet_hand(hand_xform: Transform3D, alt_stick: Vector2 = Vector2.ZERO) -> float:
	if radial_puppet == null:
		return -1.0
	return radial_puppet.update_hand(hand_xform, alt_stick)


func scrub_radial_puppet(stick: Vector2) -> void:
	if radial_puppet != null:
		radial_puppet.scrub_stick(stick)


func close_radial_puppet(is_flick: bool = false, stick: Vector2 = Vector2.ZERO) -> void:
	if radial_puppet != null:
		radial_puppet.close_puppet(is_flick, stick)


func open_context_radial(anchor: Transform3D, target_kind: String, cam_pos: Vector3 = Vector3.ZERO) -> void:
	if context_radial == null:
		return
	var resolved_kind: String = target_kind.to_lower().strip_edges()
	if resolved_kind.is_empty():
		resolved_kind = _active_context_mode
	context_radial.set_context_metadata(_active_selection_type, _active_edit_comp)
	context_radial.open_radial(anchor, resolved_kind, cam_pos)


func resolve_eyes_free_flick(
	open_xform: Transform3D,
	release_xform: Transform3D,
	target_kind: String,
	cam_pos: Vector3 = Vector3.ZERO,
	stick_peak: Vector2 = Vector2.ZERO
) -> String:
	if context_radial == null:
		return ""
	var resolved_kind: String = target_kind.to_lower().strip_edges()
	if resolved_kind.is_empty():
		resolved_kind = _active_context_mode
	context_radial.set_context_metadata(_active_selection_type, _active_edit_comp)
	return context_radial.resolve_eyes_free_flick(open_xform, release_xform, resolved_kind, cam_pos, stick_peak)


func update_context_radial_hand(hand_xform: Transform3D, alt_stick: Vector2 = Vector2.ZERO) -> void:
	if context_radial != null:
		context_radial.update_hand(hand_xform, alt_stick)


func hover_radial_slice_by_index(idx: int) -> void:
	if context_radial != null:
		context_radial.hover_slice_by_index(idx)


func execute_hovered_radial_slice_keep_open() -> String:
	if context_radial == null:
		return ""
	return context_radial.execute_hovered_slice_keep_open()


func activate_hovered_radial_slice() -> String:
	if context_radial == null:
		return ""
	return context_radial.activate_hovered_slice()


func close_context_radial(_is_flick: bool = false, _stick: Vector2 = Vector2.ZERO) -> String:
	if context_radial == null:
		return ""
	return context_radial.close_radial(true)


func abort_context_radial() -> void:
	if context_radial != null:
		context_radial.abort_radial()


func get_active_radial_items() -> Array[Dictionary]:
	if context_radial == null:
		return []
	return context_radial.get_active_items()


# ---------------------------------------------------------------------------
# Compact 3-Band Hand Palette UI Construction (~0.38 x 0.24 m)
# ---------------------------------------------------------------------------

func _build_palette_ui(root: Control) -> void:
	var vbox := VBoxContainer.new()
	vbox.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	vbox.add_theme_constant_override(&"separation", 4)
	root.add_child(vbox)

	# =========================================================================
	# BAND 1: Compact Header (Mode Pill + [Tab] Switch + Workspace Dropdown + Swap L/R + Re-Dock)
	# =========================================================================
	var band1 := HBoxContainer.new()
	band1.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	band1.add_theme_constant_override(&"separation", 4)
	vbox.add_child(band1)

	var pill_wrap := PanelContainer.new()
	var pill_st := StyleBoxFlat.new()
	pill_st.bg_color = Color(0.06, 0.14, 0.24, 0.98)
	pill_st.border_color = Color(0.32, 0.88, 1.0, 0.94)
	pill_st.set_border_width_all(2)
	pill_st.set_corner_radius_all(5)
	pill_st.content_margin_left = 6
	pill_st.content_margin_right = 6
	pill_st.content_margin_top = 2
	pill_st.content_margin_bottom = 2
	pill_wrap.add_theme_stylebox_override(&"panel", pill_st)
	band1.add_child(pill_wrap)

	_mode_status_pill = Label.new()
	_mode_status_pill.text = "OBJECT"
	_mode_status_pill.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_mode_status_pill.add_theme_font_size_override(&"font_size", 11)
	_mode_status_pill.add_theme_color_override(&"font_color", Color(0.36, 0.92, 1.0))
	pill_wrap.add_child(_mode_status_pill)

	_mode_switch_btn = _make_animated_button("Edit [Tab]", false)
	_mode_switch_btn.custom_minimum_size = Vector2(78, 26)
	_mode_switch_btn.clip_text = true
	_mode_switch_btn.add_theme_font_size_override(&"font_size", 10)
	_mode_switch_btn.pressed.connect(func() -> void:
		if _active_context_mode == "pose":
			action_requested.emit("mode:edit")
		else:
			action_requested.emit("mode_edit")
	)
	band1.add_child(_mode_switch_btn)

	_pose_mode_btn = _make_animated_button("Pose Mode", false)
	_pose_mode_btn.name = "PoseModeHeaderBtn"
	_pose_mode_btn.custom_minimum_size = Vector2(74, 26)
	_pose_mode_btn.clip_text = true
	_pose_mode_btn.visible = false
	_pose_mode_btn.add_theme_font_size_override(&"font_size", 10)
	_pose_mode_btn.pressed.connect(func() -> void:
		if _active_context_mode == "pose":
			action_requested.emit("mode:object")
		else:
			action_requested.emit("mode:pose")
	)
	band1.add_child(_pose_mode_btn)

	_workspace_dropdown_btn = _make_animated_button("WS: Simple ▾", true)
	_workspace_dropdown_btn.name = "WorkspaceDropdownBtn"
	_workspace_dropdown_btn.tooltip_text = "Switch VR Workspace (Simple, Layout, Modeling, Sculpt & Draw, Shading, GeoNodes, Animation)"
	_workspace_dropdown_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_workspace_dropdown_btn.custom_minimum_size = Vector2(110, 26)
	_workspace_dropdown_btn.clip_text = true
	_workspace_dropdown_btn.add_theme_font_size_override(&"font_size", 10)
	_workspace_dropdown_btn.pressed.connect(func() -> void:
		set_workspace_dropdown_open(not is_workspace_dropdown_open())
	)
	band1.add_child(_workspace_dropdown_btn)

	var net_hdr_btn := _make_animated_button("Session", false)
	net_hdr_btn.name = "NetworkHeaderBtn"
	net_hdr_btn.tooltip_text = "Open Session, Host/Client Setup, Avatar Scale & Peer List"
	net_hdr_btn.custom_minimum_size = Vector2(56, 26)
	net_hdr_btn.clip_text = true
	net_hdr_btn.add_theme_font_size_override(&"font_size", 10)
	var net_st := StyleBoxFlat.new()
	net_st.bg_color = Color(0.08, 0.28, 0.26, 0.96)
	net_st.border_color = Color(0.28, 0.94, 0.72, 0.92)
	net_st.set_border_width_all(1)
	net_st.set_corner_radius_all(5)
	net_st.content_margin_left = 5
	net_st.content_margin_right = 5
	net_hdr_btn.add_theme_stylebox_override(&"normal", net_st)
	net_hdr_btn.pressed.connect(func() -> void: action_requested.emit("open_network"))
	band1.add_child(net_hdr_btn)

	_vr_mode_header_btn = _make_animated_button("Flat [F9]" if _is_vr_mode_active else "VR [F9]", false)
	_vr_mode_header_btn.name = "VRModeHeaderBtn"
	_vr_mode_header_btn.tooltip_text = "Switch between OpenXR VR and Desktop Flatscreen mode"
	_vr_mode_header_btn.custom_minimum_size = Vector2(64, 26)
	_vr_mode_header_btn.clip_text = true
	_vr_mode_header_btn.add_theme_font_size_override(&"font_size", 10)
	var vr_st := StyleBoxFlat.new()
	vr_st.bg_color = Color(0.12, 0.24, 0.38, 0.96)
	vr_st.border_color = Color(0.36, 0.84, 1.0, 0.94)
	vr_st.set_border_width_all(1)
	vr_st.set_corner_radius_all(5)
	vr_st.content_margin_left = 5
	vr_st.content_margin_right = 5
	_vr_mode_header_btn.add_theme_stylebox_override(&"normal", vr_st)
	_vr_mode_header_btn.pressed.connect(func() -> void: action_requested.emit("toggle_vr_mode"))
	band1.add_child(_vr_mode_header_btn)

	var swap_btn := _make_animated_button("Swap L/R", false)
	swap_btn.tooltip_text = "Swap Dominant / Support Hand Palette"
	swap_btn.custom_minimum_size = Vector2(62, 26)
	swap_btn.clip_text = true
	swap_btn.add_theme_font_size_override(&"font_size", 10)
	swap_btn.pressed.connect(func() -> void: hand_swap_requested.emit())
	band1.add_child(swap_btn)

	var redock_btn := _make_animated_button("Re-Dock", false)
	redock_btn.tooltip_text = "Re-Dock Hand Palette back to Support Wrist"
	redock_btn.custom_minimum_size = Vector2(58, 26)
	redock_btn.clip_text = true
	redock_btn.add_theme_font_size_override(&"font_size", 10)
	redock_btn.pressed.connect(func() -> void: redock_requested.emit())
	band1.add_child(redock_btn)

	# =========================================================================
	# BAND 2: Dynamic Context Dock (Mode x Selection)
	# =========================================================================
	_mode_dock_panel = PanelContainer.new()
	_mode_dock_panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var dock_st := StyleBoxFlat.new()
	dock_st.bg_color = Color(0.08, 0.14, 0.24, 0.96)
	dock_st.border_color = Color(0.30, 0.78, 0.96, 0.86)
	dock_st.set_border_width_all(1)
	dock_st.set_corner_radius_all(6)
	dock_st.content_margin_left = 8
	dock_st.content_margin_right = 8
	dock_st.content_margin_top = 4
	dock_st.content_margin_bottom = 4
	_mode_dock_panel.add_theme_stylebox_override(&"panel", dock_st)
	vbox.add_child(_mode_dock_panel)

	_mode_dock_hbox = HBoxContainer.new()
	_mode_dock_hbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_mode_dock_hbox.add_theme_constant_override(&"separation", 5)
	_mode_dock_panel.add_child(_mode_dock_hbox)

	# =========================================================================
	# BAND 3: Core 4x2 Action Grid (with Sub-Pages) + Compact Bottom Selection Strip
	# =========================================================================
	_subpage_bar = HBoxContainer.new()
	_subpage_bar.visible = false
	_subpage_bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_subpage_bar.add_theme_constant_override(&"separation", 8)
	vbox.add_child(_subpage_bar)

	_subpage_back_btn = _make_animated_button("← Back", false)
	_subpage_back_btn.custom_minimum_size = Vector2(80, 24)
	_subpage_back_btn.add_theme_font_size_override(&"font_size", 10)
	_subpage_back_btn.pressed.connect(close_subpage)
	_subpage_bar.add_child(_subpage_back_btn)

	_subpage_title = Label.new()
	_subpage_title.text = "ADD 3D SHAPE"
	_subpage_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_subpage_title.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_subpage_title.add_theme_font_size_override(&"font_size", 10)
	_subpage_title.add_theme_color_override(&"font_color", Color(0.45, 0.94, 1.0))
	_subpage_bar.add_child(_subpage_title)

	_action_grid = GridContainer.new()
	_action_grid.columns = 4
	_action_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_action_grid.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_action_grid.add_theme_constant_override(&"h_separation", 4)
	_action_grid.add_theme_constant_override(&"v_separation", 4)
	vbox.add_child(_action_grid)

	_settings_box = VBoxContainer.new()
	_settings_box.visible = false
	_settings_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_settings_box.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_settings_box.add_theme_constant_override(&"separation", 6)
	vbox.add_child(_settings_box)

	# Compact Bottom Studio Tool Strip (Full Width for 6 Core Controls — no cramped selection pill!)
	_context_strip = HBoxContainer.new()
	_context_strip.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_context_strip.custom_minimum_size = Vector2(0, 26)
	_context_strip.add_theme_constant_override(&"separation", 3)
	vbox.add_child(_context_strip)

	for item in [
		["undo", "Undo", "", "Undo last Blender action"],
		["redo", "Redo", "", "Redo undone Blender action"],
		["tool_select", "Point Select", "select", "Ray / Point Select tool"],
		["tool_orb_select", "Orb Select", "orb_select", "Volumetric Sphere Selection Orb"],
		["clear_selection", "Clear Sel", "", "Deselect all objects or elements"],
		["open_add_primitives", "+ Shape", "", "Add 3D Meshes, Rigs, Lights, Camera, Splats"],
		["open_windows", "Windows / Options", "", "Open Properties, Outliner, UV, LookDev, Files, Search, Settings"],
		["render_eevee", "Render [F12]", "", "Render still frame from active Blender camera"],
	]:
		var aid: String = str(item[0])
		var tool_key: String = str(item[2])
		var is_tog: bool = (not tool_key.is_empty()) or (aid == "open_windows")
		var b := _make_animated_button(str(item[1]), is_tog)
		b.tooltip_text = str(item[3])
		b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		if aid == "undo" or aid == "redo":
			b.size_flags_stretch_ratio = 0.68
		elif aid == "open_windows":
			b.size_flags_stretch_ratio = 1.55
		b.clip_text = true
		b.add_theme_font_size_override(&"font_size", 9)
		if aid == "clear_selection":
			var clr_st := StyleBoxFlat.new()
			clr_st.bg_color = Color(0.28, 0.16, 0.10, 0.96)
			clr_st.border_color = Color(1.0, 0.72, 0.28, 0.95)
			clr_st.set_border_width_all(1)
			clr_st.set_corner_radius_all(5)
			b.add_theme_stylebox_override(&"normal", clr_st)
		elif aid == "render_eevee":
			var ren_st := StyleBoxFlat.new()
			ren_st.bg_color = Color(0.10, 0.30, 0.24, 0.96)
			ren_st.border_color = Color(0.26, 0.94, 0.70, 0.95)
			ren_st.set_border_width_all(1)
			ren_st.set_corner_radius_all(5)
			b.add_theme_stylebox_override(&"normal", ren_st)
		b.pressed.connect(func() -> void:
			if aid == "open_add_primitives":
				if _subpage == "add_primitives":
					close_subpage()
				else:
					open_add_primitives_page()
			elif aid == "open_windows":
				if _subpage == "windows" or _subpage == "settings":
					_subpage = ""
					close_subpage()
				else:
					open_windows_page()
			else:
				action_requested.emit(aid)
		)
		_context_strip.add_child(b)
		if not tool_key.is_empty():
			_quick_tool_buttons[tool_key] = b
		elif aid == "open_windows":
			_windows_btn = b

	# Single-Line Full-Width Selection & Status Bar Across Entire Bottom Edge of Hand Palette
	_bottom_status_bar = PanelContainer.new()
	_bottom_status_bar.name = "BottomStatusBar"
	_bottom_status_bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_bottom_status_bar.custom_minimum_size = Vector2(0, 20)
	var sb_st := StyleBoxFlat.new()
	sb_st.bg_color = Color(0.05, 0.08, 0.14, 0.96)
	sb_st.border_color = Color(0.22, 0.38, 0.56, 0.85)
	sb_st.set_border_width_all(1)
	sb_st.set_corner_radius_all(4)
	sb_st.content_margin_left = 8
	sb_st.content_margin_right = 8
	sb_st.content_margin_top = 1
	sb_st.content_margin_bottom = 1
	_bottom_status_bar.add_theme_stylebox_override(&"panel", sb_st)
	vbox.add_child(_bottom_status_bar)

	_bottom_status_hbox = HBoxContainer.new()
	_bottom_status_hbox.name = "BottomStatusLine"
	_bottom_status_hbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_bottom_status_hbox.add_theme_constant_override(&"separation", 4)
	_bottom_status_bar.add_child(_bottom_status_hbox)

	_selection_target_badge = Label.new()
	_selection_target_badge.name = "SelectionStatusLabel"
	_selection_target_badge.text = "Selected: None"
	_selection_target_badge.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_selection_target_badge.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_selection_target_badge.size_flags_stretch_ratio = 1.0
	_selection_target_badge.clip_text = true
	_selection_target_badge.max_lines_visible = 1
	_selection_target_badge.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_selection_target_badge.add_theme_font_size_override(&"font_size", 10)
	_selection_target_badge.add_theme_color_override(&"font_color", Color(0.62, 0.70, 0.80))
	_bottom_status_hbox.add_child(_selection_target_badge)

	_status_sep_label = Label.new()
	_status_sep_label.text = "|"
	_status_sep_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_status_sep_label.visible = false
	_status_sep_label.add_theme_font_size_override(&"font_size", 10)
	_status_sep_label.add_theme_color_override(&"font_color", Color(0.45, 0.56, 0.68))
	_bottom_status_hbox.add_child(_status_sep_label)

	_bottom_status_label = Label.new()
	_bottom_status_label.name = "ActionFeedbackLabel"
	_bottom_status_label.text = ""
	_bottom_status_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_bottom_status_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_bottom_status_label.size_flags_stretch_ratio = 1.4
	_bottom_status_label.clip_text = true
	_bottom_status_label.max_lines_visible = 1
	_bottom_status_label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	_bottom_status_label.visible = false
	_bottom_status_label.add_theme_font_size_override(&"font_size", 10)
	_bottom_status_label.add_theme_color_override(&"font_color", Color(0.76, 0.90, 1.0))
	_bottom_status_hbox.add_child(_bottom_status_label)

	_scene_budget_label = Label.new()
	_scene_budget_label.name = "SceneBudgetLabel"
	_scene_budget_label.text = ""
	_scene_budget_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_scene_budget_label.visible = false
	_scene_budget_label.add_theme_font_size_override(&"font_size", 9)
	_scene_budget_label.add_theme_color_override(&"font_color", Color(0.42, 0.88, 0.78))
	_bottom_status_hbox.add_child(_scene_budget_label)

	# In-Panel VR Workspace Dropdown Overlay (ordinary Controls below VRCursorLayer -> 100% hover + visible cursor!)
	var overlay_layer := Control.new()
	overlay_layer.name = "DropdownOverlayLayer"
	overlay_layer.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	overlay_layer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	overlay_layer.z_index = 60
	root.add_child(overlay_layer)

	_workspace_dropdown_popup = PanelContainer.new()
	_workspace_dropdown_popup.name = "WorkspaceDropdownPopup"
	_workspace_dropdown_popup.visible = false
	_workspace_dropdown_popup.mouse_filter = Control.MOUSE_FILTER_STOP
	_workspace_dropdown_popup.position = Vector2(158.0, 32.0)
	_workspace_dropdown_popup.custom_minimum_size = Vector2(215.0, 210.0)
	var dd_st := StyleBoxFlat.new()
	dd_st.bg_color = Color(0.05, 0.09, 0.16, 0.99)
	dd_st.border_color = Color(0.32, 0.92, 1.0, 0.98)
	dd_st.set_border_width_all(2)
	dd_st.set_corner_radius_all(8)
	dd_st.content_margin_left = 6
	dd_st.content_margin_right = 6
	dd_st.content_margin_top = 6
	dd_st.content_margin_bottom = 6
	_workspace_dropdown_popup.add_theme_stylebox_override(&"panel", dd_st)
	overlay_layer.add_child(_workspace_dropdown_popup)

	var dd_vbox := VBoxContainer.new()
	dd_vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	dd_vbox.add_theme_constant_override(&"separation", 4)
	_workspace_dropdown_popup.add_child(dd_vbox)

	_workspace_dropdown_items.clear()
	for ws in WORKSPACES:
		var ws_id: String = ws
		var item_btn := _make_animated_button(ws_id, true)
		item_btn.custom_minimum_size = Vector2(196.0, 26.0)
		item_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		item_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		item_btn.add_theme_font_size_override(&"font_size", 11)
		item_btn.pressed.connect(func() -> void:
			set_workspace(ws_id)
			workspace_selected.emit(ws_id)
		)
		dd_vbox.add_child(item_btn)
		_workspace_dropdown_items[ws_id] = item_btn

	set_workspace("Simple")
	set_active_tool("select")
	set_active_shading_mode("material")
	set_blender_context_mode("object", "MESH", "vertex")


## Dynamically rebind Band 2 Context Dock and ContextRadialMenu metadata to Blender's active mode & selection.
func set_blender_context_mode(context_mode: String, selection_type: String = "MESH", edit_comp: String = "vertex") -> void:
	var m: String = context_mode.to_lower().strip_edges()
	if not (m in ["object", "edit", "pose", "sculpt", "gp3_draw", "texture_paint", "weight_paint", "animation", "nodes"]):
		m = "object"
	_active_context_mode = m
	if not selection_type.is_empty():
		_active_selection_type = selection_type.to_upper()
	if not edit_comp.is_empty():
		_active_edit_comp = edit_comp.to_lower()
	if context_radial != null:
		context_radial.set_context_metadata(_active_selection_type, _active_edit_comp)
	_rebuild_mode_context_dock()
	_refresh_mode_and_selection_badges()


func sync_armature_dock_state(bone_part: String, x_mirror: bool) -> void:
	var changed: bool = (_active_bone_part != bone_part) or (_armature_x_mirror != x_mirror)
	_active_bone_part = bone_part
	_armature_x_mirror = x_mirror
	if changed and _active_selection_type == "ARMATURE":
		_rebuild_mode_context_dock()


func sync_dock_state(
	space_local: bool,
	prop_on: bool,
	prop_rad: float,
	wt_mode: String,
	wt_val: float,
	wt_rad: float,
	wt_str: float,
	frame_cur: int,
	frame_max: int,
	auto_key: bool
) -> void:
	var changed: bool = (
		_transform_space_local != space_local
		or _prop_edit_enabled != prop_on
		or _weight_brush_mode != wt_mode
		or _anim_auto_key != auto_key
		or absf(_prop_radius_val - prop_rad) > 0.02
		or _anim_frame_val != frame_cur
	)
	_transform_space_local = space_local
	_prop_edit_enabled = prop_on
	_prop_radius_val = prop_rad
	_weight_brush_mode = wt_mode
	_weight_val = wt_val
	_weight_rad = wt_rad
	_weight_str = wt_str
	_anim_frame_val = frame_cur
	_anim_frame_max = maxi(10, frame_max)
	_anim_auto_key = auto_key
	if changed:
		_rebuild_mode_context_dock()


func set_orb_brush_active(active: bool, remove_mode: bool) -> void:
	var changed: bool = (_orb_brush_active != active) or (_orb_brush_remove != remove_mode)
	_orb_brush_active = active
	_orb_brush_remove = remove_mode
	if changed:
		_rebuild_mode_context_dock()


func set_multi_select_active(enabled: bool) -> void:
	var changed: bool = (_multi_select_active != enabled)
	_multi_select_active = enabled
	if changed:
		_rebuild_mode_context_dock()


func set_multi_selection_names(names: Array[String]) -> void:
	_multi_selected_names = names.duplicate()


func _rebuild_mode_context_dock() -> void:
	if _mode_dock_hbox == null:
		return
	for ch in _mode_dock_hbox.get_children():
		ch.queue_free()

	_mode_dock_badge = Label.new()
	_mode_dock_badge.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_mode_dock_badge.add_theme_font_size_override(&"font_size", 11)
	_mode_dock_badge.add_theme_color_override(&"font_color", Color(1.0, 0.86, 0.30))
	_mode_dock_hbox.add_child(_mode_dock_badge)

	match _active_context_mode:
		"edit":
			if _active_selection_type == "ARMATURE":
				_mode_dock_badge.text = "EDIT BONES ▸"
				for bp in [["bone_part:body", "Body", "body"], ["bone_part:head", "Head", "head"], ["bone_part:tail", "Tail", "tail"]]:
					var bpb := _make_animated_button(str(bp[1]), true)
					bpb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					bpb.clip_text = true
					bpb.set_pressed_no_signal(_active_bone_part == str(bp[2]))
					var bpact: String = str(bp[0])
					bpb.pressed.connect(func() -> void: action_requested.emit(bpact))
					_mode_dock_hbox.add_child(bpb)
				for ri in [["extrude_bone", "Ext [E]"], ["subdivide_bone", "Subdiv"], ["symmetrize_armature", "Sym"], ["clear_selection", "Clear Sel [Alt+A]"], ["mode:pose", "Pose Bones"]]:
					var rb := _make_animated_button(str(ri[1]), false)
					rb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					rb.clip_text = true
					var ract: String = str(ri[0])
					rb.pressed.connect(func() -> void: action_requested.emit(ract))
					_mode_dock_hbox.add_child(rb)
				var xm_btn := _make_animated_button("X-Mir", true)
				xm_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				xm_btn.clip_text = true
				xm_btn.set_pressed_no_signal(_armature_x_mirror)
				xm_btn.pressed.connect(func() -> void: action_requested.emit("toggle_armature_x_mirror"))
				_mode_dock_hbox.add_child(xm_btn)
				if _orb_brush_active:
					var orb_arm_b := _make_animated_button("Orb: -" if _orb_brush_remove else "Orb: +", true)
					orb_arm_b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					orb_arm_b.clip_text = true
					orb_arm_b.set_pressed_no_signal(_orb_brush_remove)
					orb_arm_b.pressed.connect(func() -> void: action_requested.emit("orb_toggle_mode"))
					_mode_dock_hbox.add_child(orb_arm_b)
			elif _active_selection_type == "CURVE":
				_mode_dock_badge.text = "EDIT CURVE ▸"
				for cui in [["sel_vert", "Control Points"], ["smooth", "Smooth Curve"], ["clear_selection", "Clear Sel [Alt+A]"]]:
					var cub := _make_animated_button(str(cui[1]), false)
					cub.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					cub.clip_text = true
					var cuact: String = str(cui[0])
					cub.pressed.connect(func() -> void: action_requested.emit(cuact))
					_mode_dock_hbox.add_child(cub)
			else:
				_mode_dock_badge.text = "EDIT ▸"
				for ci in [["sel_vert", "Vertex [1]", "vertex"], ["sel_edge", "Edge [2]", "edge"], ["sel_face", "Face [3]", "face"]]:
					var cb := _make_animated_button(str(ci[1]), true)
					cb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					cb.clip_text = true
					cb.set_pressed_no_signal(_active_edit_comp == str(ci[2]))
					var act_c: String = str(ci[0])
					cb.pressed.connect(func() -> void: action_requested.emit(act_c))
					_mode_dock_hbox.add_child(cb)
				for lti in [["flatten_elements", "Flatten"], ["space_edge_loops", "Space"], ["separate_selected", "Sep [P]"], ["rip_selected", "Rip [V]"], ["toggle_lasso_select", "Lasso"]]:
					var ltb := _make_animated_button(str(lti[1]), false)
					ltb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					ltb.clip_text = true
					var lt_act: String = str(lti[0])
					ltb.pressed.connect(func() -> void: action_requested.emit(lt_act))
					_mode_dock_hbox.add_child(ltb)
				var prop_btn := _make_animated_button("Proportional (O): %s" % ("ON" if _prop_edit_enabled else "OFF"), true)
				prop_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				prop_btn.clip_text = true
				prop_btn.set_pressed_no_signal(_prop_edit_enabled)
				prop_btn.pressed.connect(func() -> void: action_requested.emit("toggle_proportional"))
				_mode_dock_hbox.add_child(prop_btn)
				if _orb_brush_active:
					var orb_ed_b := _make_animated_button("Orb: -" if _orb_brush_remove else "Orb: +", true)
					orb_ed_b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					orb_ed_b.clip_text = true
					orb_ed_b.set_pressed_no_signal(_orb_brush_remove)
					orb_ed_b.pressed.connect(func() -> void: action_requested.emit("orb_toggle_mode"))
					_mode_dock_hbox.add_child(orb_ed_b)
				_add_dock_slider("prop_radius", "Rad", 0.08, 2.50, 0.02, _prop_radius_val)
		"pose":
			_mode_dock_badge.text = "POSE ▸"
			for pi_pose in [
				["tool:rotate", "Rot [R]"],
				["tool:move", "Move [G]"],
				["insert_keyframe", "Key [I]"],
				["copy_pose", "Copy"],
				["paste_pose_mirror", "Paste Mir"],
				["paste_pose_world", "Paste W"],
				["convert_rotation_mode", "Conv Rot"],
				["reset_pose", "Reset"],
				["mode:edit", "Edit Bones"],
			]:
				var pb_pose := _make_animated_button(str(pi_pose[1]), false)
				pb_pose.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				pb_pose.clip_text = true
				var pact: String = str(pi_pose[0])
				pb_pose.pressed.connect(func() -> void:
					if pact.begins_with("tool:"):
						var tn: String = pact.substr(5)
						set_active_tool(tn)
						tool_selected.emit(tn)
					else:
						action_requested.emit(pact)
				)
				_mode_dock_hbox.add_child(pb_pose)
		"weight_paint":
			_mode_dock_badge.text = "WEIGHT ▸"
			for wm in [["ADD", "Add Wt"], ["SUB", "Sub Wt"], ["MIX", "Set Wt"], ["BLUR", "Blur"]]:
				var wb := _make_animated_button(str(wm[1]), true)
				wb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				wb.clip_text = true
				var wkey: String = str(wm[0])
				wb.set_pressed_no_signal(_weight_brush_mode.to_upper() == wkey)
				wb.pressed.connect(func() -> void:
					_weight_brush_mode = wkey
					action_requested.emit("weight_mode:%s" % wkey)
					_rebuild_mode_context_dock()
				)
				_mode_dock_hbox.add_child(wb)
			for wop in [["weight_clean", "Clean"], ["weight_limit_total", "Limit 4"]]:
				var wob := _make_animated_button(str(wop[1]), false)
				wob.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				wob.clip_text = true
				var wo_act: String = str(wop[0])
				wob.pressed.connect(func() -> void: action_requested.emit(wo_act))
				_mode_dock_hbox.add_child(wob)
			_add_dock_slider("weight_value", "Wt", 0.0, 1.0, 0.05, _weight_val)
			_add_dock_slider("weight_radius", "Rad", 0.05, 0.80, 0.02, _weight_rad)
			_add_dock_slider("weight_strength", "Str", 0.05, 1.0, 0.05, _weight_str)
		"animation":
			_mode_dock_badge.text = "ANIM ▸"
			for ai in [
				["play_pause", "▶ Play/Pause", false, false],
				["step_frame_prev", "◀ -1", false, false],
				["step_frame_next", "+1 ▶", false, false],
				["toggle_autokey", "Auto-Key", true, _anim_auto_key],
				["mode:pose", "Pose Bones", false, false],
			]:
				var ab := _make_animated_button(str(ai[1]), bool(ai[2]))
				ab.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				ab.clip_text = true
				if bool(ai[2]):
					ab.set_pressed_no_signal(bool(ai[3]))
				var aact: String = str(ai[0])
				ab.pressed.connect(func() -> void: action_requested.emit(aact))
				_mode_dock_hbox.add_child(ab)
			_add_dock_slider("anim_frame", "Fr %d" % _anim_frame_val, 1.0, float(_anim_frame_max), 1.0, float(_anim_frame_val))
		"sculpt":
			_mode_dock_badge.text = "SCULPT ▸"
			for si in [
				["sculpt_brush:draw", "Draw"],
				["sculpt_brush:clay_strips", "Clay"],
				["sculpt_brush:inflate", "Infl"],
				["sculpt_brush:smooth", "Smth"],
				["sculpt_brush:pinch", "Pnch"],
				["sculpt_brush:mask", "Mask"],
				["sculpt_mask_clear", "ClrMsk"],
				["sculpt_brush:face_set", "FaceSet"],
				["sculpt_face_set:init_normals", "FS Init"],
				["sculpt_face_set:isolate", "FS Iso"],
				["sculpt_face_set:extract", "FS Ext"],
				["sculpt_face_set:clear", "FS Clr"],
				["toggle_dyntopo", "DynT"],
				["toggle_sym_x", "SymX"],
				["mode:object", "Obj"],
			]:
				var sb := _make_animated_button(str(si[1]), false)
				sb.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
				sb.custom_minimum_size = Vector2(36, 24)
				sb.add_theme_font_size_override(&"font_size", 10)
				var sact: String = str(si[0])
				sb.pressed.connect(func() -> void: action_requested.emit(sact))
				_mode_dock_hbox.add_child(sb)
			_add_dock_slider("sculpt_radius", "R", 0.04, 0.75, 0.01, _sculpt_rad)
			_add_dock_slider("sculpt_strength", "S", 0.05, 1.0, 0.05, _sculpt_str)
		"gp3_draw":
			_mode_dock_badge.text = "GP3 DRAW ▸"
			for gi in [
				["open_materials", "Ink"],
				["gp3_fill_stroke", "Fill"],
				["gp3_sculpt:smooth", "Smth"],
				["gp3_sculpt:thickness", "Thick"],
				["gp3_edit:subdivide", "Subdiv"],
				["gp3_add_layer", "+Layer"],
				["gp3_toggle_onion", "Onion"],
				["toggle_sym_x", "Sym X"],
				["mode:object", "Obj"],
			]:
				var gb := _make_animated_button(str(gi[1]), false)
				gb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				gb.clip_text = true
				var gact: String = str(gi[0])
				gb.pressed.connect(func() -> void: action_requested.emit(gact))
				_mode_dock_hbox.add_child(gb)
		"texture_paint":
			_mode_dock_badge.text = "PAINT ▸"
			_paint_swatch_btns.clear()
			for si in range(_paint_swatches.size()):
				var sw: Array = _paint_swatches[si]
				var sw_name: String = str(sw[1])
				var sw_btn := Button.new()
				sw_btn.name = "PaintSwatch_%s" % sw_name
				sw_btn.custom_minimum_size = Vector2(20, 22)
				sw_btn.tooltip_text = "Tap: Swatch %d | Hold Trigger: Full Color Picker" % (si + 1)
				sw_btn.focus_mode = Control.FOCUS_NONE
				var cap_idx: int = si
				sw_btn.button_down.connect(func() -> void:
					_swatch_hold_idx = cap_idx
					_swatch_hold_triggered = false
					if _swatch_hold_timer != null:
						_swatch_hold_timer.start(0.35)
				)
				sw_btn.button_up.connect(func() -> void:
					if _swatch_hold_timer != null:
						_swatch_hold_timer.stop()
					if not _swatch_hold_triggered:
						_active_paint_swatch_idx = cap_idx
						_refresh_paint_swatch_buttons()
						var cur_c: Color = _paint_swatches[cap_idx][0]
						paint_color_selected.emit(cur_c)
						action_requested.emit("paint_color:%s" % cur_c.to_html(false))
					_swatch_hold_idx = -1
				)
				_mode_dock_hbox.add_child(sw_btn)
				_paint_swatch_btns.append(sw_btn)
			_refresh_paint_swatch_buttons()
			for tpi in [["paint_blend_toggle", "Mix"], ["paint_flood_fill", "Fill"], ["paint_new_texture", "New"], ["mode:object", "Obj"]]:
				var tpb := _make_animated_button(str(tpi[1]), false)
				tpb.size_flags_horizontal = Control.SIZE_SHRINK_CENTER
				tpb.custom_minimum_size = Vector2(36, 24)
				tpb.add_theme_font_size_override(&"font_size", 10)
				var tp_act: String = str(tpi[0])
				tpb.pressed.connect(func() -> void: action_requested.emit(tp_act))
				_mode_dock_hbox.add_child(tpb)
			_add_dock_slider("paint_radius", "R", 0.01, 0.15, 0.005, 0.035)
			_add_dock_slider("paint_strength", "S", 0.05, 1.0, 0.05, 0.85)
		"nodes":
			_mode_dock_badge.text = "NODES ▸"
			for ni in [
				["node_cat_input", "Input"],
				["node_cat_shader", "Shader"],
				["node_cat_texture", "Texture"],
				["node_cat_math", "Math"],
			]:
				var nb := _make_animated_button(str(ni[1]), false)
				nb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				nb.clip_text = true
				var nact: String = str(ni[0])
				nb.pressed.connect(func() -> void: action_requested.emit(nact))
				_mode_dock_hbox.add_child(nb)
			var prev_btn := _make_animated_button("Preview: %s" % ("ON" if _nodes_preview_on else "OFF"), true)
			prev_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			prev_btn.clip_text = true
			prev_btn.set_pressed_no_signal(_nodes_preview_on)
			prev_btn.pressed.connect(func() -> void:
				_nodes_preview_on = not _nodes_preview_on
				action_requested.emit("toggle_nodes_view")
				_rebuild_mode_context_dock()
			)
			_mode_dock_hbox.add_child(prev_btn)
		_:
			if _active_selection_type == "ARMATURE" and _last_has_obj:
				_mode_dock_badge.text = "RIG ▸"
				if _enter_pose_prompt_active:
					var ep_rig := _make_animated_button("★ Enter Pose Mode", false)
					ep_rig.name = "EnterPosePromptBtn"
					ep_rig.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					ep_rig.size_flags_stretch_ratio = 1.5
					ep_rig.clip_text = true
					var ep_st := StyleBoxFlat.new()
					ep_st.bg_color = Color(0.08, 0.44, 0.36, 0.98)
					ep_st.border_color = Color(0.28, 1.0, 0.80, 1.0)
					ep_st.set_border_width_all(2)
					ep_st.set_corner_radius_all(5)
					ep_rig.add_theme_stylebox_override(&"normal", ep_st)
					ep_rig.pressed.connect(func() -> void: action_requested.emit("mode:pose"))
					_mode_dock_hbox.add_child(ep_rig)
				for ari in [
					["mode_edit", "Edit Bones [Tab]"],
					["mode:pose", "Pose Bones"],
					["add_single_bone", "+ Single Bone"],
					["bind_auto_weights", "Bind Auto-Wts"],
					["toggle_outliner", "Outliner"],
				]:
					var arb := _make_animated_button(str(ari[1]), false)
					arb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					arb.clip_text = true
					var a_id: String = str(ari[0])
					arb.pressed.connect(func() -> void: action_requested.emit(a_id))
					_mode_dock_hbox.add_child(arb)
				var ms_rig := _make_animated_button("Multi-Sel", true)
				ms_rig.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				ms_rig.clip_text = true
				ms_rig.set_pressed_no_signal(_multi_select_active)
				ms_rig.pressed.connect(func() -> void: action_requested.emit("toggle_multi_select"))
				_mode_dock_hbox.add_child(ms_rig)
			else:
				_mode_dock_badge.text = "OBJECT ▸"
				if _enter_pose_prompt_active:
					var ep_obj := _make_animated_button("★ Enter Pose Mode", false)
					ep_obj.name = "EnterPosePromptBtn"
					ep_obj.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					ep_obj.size_flags_stretch_ratio = 1.65
					ep_obj.clip_text = true
					var ep_ost := StyleBoxFlat.new()
					ep_ost.bg_color = Color(0.08, 0.44, 0.36, 0.98)
					ep_ost.border_color = Color(0.28, 1.0, 0.80, 1.0)
					ep_ost.set_border_width_all(2)
					ep_ost.set_corner_radius_all(5)
					ep_obj.add_theme_stylebox_override(&"normal", ep_ost)
					ep_obj.pressed.connect(func() -> void: action_requested.emit("mode:pose"))
					_mode_dock_hbox.add_child(ep_obj)
				elif _has_bound_armature and _last_has_obj:
					var pb_obj := _make_animated_button("Pose Bones", false)
					pb_obj.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					pb_obj.clip_text = true
					pb_obj.pressed.connect(func() -> void: action_requested.emit("mode:pose"))
					_mode_dock_hbox.add_child(pb_obj)
				for pi in [["cube", "+Cube"], ["sphere", "+Sphere"], ["cylinder", "+Cyl"], ["plane", "+Plane"]]:
					var pb := _make_animated_button(str(pi[1]), false)
					pb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					pb.clip_text = true
					var pkey: String = str(pi[0])
					pb.pressed.connect(func() -> void: primitive_requested.emit(pkey))
					_mode_dock_hbox.add_child(pb)
				var ms_obj := _make_animated_button("Multi-Sel", true)
				ms_obj.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				ms_obj.clip_text = true
				ms_obj.set_pressed_no_signal(_multi_select_active)
				ms_obj.pressed.connect(func() -> void: action_requested.emit("toggle_multi_select"))
				_mode_dock_hbox.add_child(ms_obj)
				var out_btn := _make_animated_button("Outliner", false)
				out_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				out_btn.clip_text = true
				out_btn.pressed.connect(func() -> void: action_requested.emit("toggle_outliner"))
				_mode_dock_hbox.add_child(out_btn)
				var sp_btn := _make_animated_button("Space: %s" % ("Local" if _transform_space_local else "Global"), true)
				sp_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				sp_btn.clip_text = true
				sp_btn.set_pressed_no_signal(_transform_space_local)
				sp_btn.pressed.connect(func() -> void: action_requested.emit("toggle_transform_space"))
				_mode_dock_hbox.add_child(sp_btn)


func _add_dock_slider(slider_id: String, short_name: String, min_v: float, max_v: float, step_v: float, init_v: float) -> void:
	var wrap := HBoxContainer.new()
	wrap.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	wrap.add_theme_constant_override(&"separation", 4)
	var lbl := Label.new()
	lbl.text = "%s:%.2f" % [short_name, init_v] if step_v < 1.0 else "%s" % short_name
	lbl.add_theme_font_size_override(&"font_size", 10)
	lbl.add_theme_color_override(&"font_color", Color(0.76, 0.92, 1.0))
	wrap.add_child(lbl)
	var sl := HSlider.new()
	sl.min_value = min_v
	sl.max_value = max_v
	sl.step = step_v
	sl.value = clampf(init_v, min_v, max_v)
	sl.custom_minimum_size = Vector2(64, 20)
	sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sl.value_changed.connect(func(v: float) -> void:
		lbl.text = "%s:%.2f" % [short_name, v] if step_v < 1.0 else "Fr %d" % int(round(v))
		dock_slider_changed.emit(slider_id, v)
	)
	wrap.add_child(sl)
	_mode_dock_hbox.add_child(wrap)


func _rebuild_action_tiles(ws_name: String) -> void:
	if _action_grid == null:
		return
	for ch in _action_grid.get_children():
		ch.queue_free()
	_tool_buttons.clear()
	_selection_guarded_buttons.clear()

	var tiles: Array[Array] = []
	match ws_name:
		"Simple":
			tiles = [
				["page:add_primitives", "+ Add 3D Shape", "(Primitives)"],
				["tool:move", "Move / Grab", "[G]"],
				["tool:rotate", "Rotate", "[R]"],
				["tool:scale", "Scale", "[S]"],
				["act:duplicate", "Duplicate", "[Shift+D]"],
				["act:extrude", "Extrude", "[E]"],
				["act:bevel", "Bevel", "[Ctrl+B]"],
				["act:delete", "Delete", "[X]"],
			]
		"Layout":
			tiles = [
				["page:add_primitives", "+ Add 3D Shape", "(Primitives)"],
				["act:add_bool_cyl", "+ Bool Cutter", "[Live Cut]"],
				["act:parent_selected", "Parent Objs", "[2+ Sel]"],
				["act:clear_parent", "Unparent", "[Alt+P]"],
				["act:join_objects", "Join Meshes", "[2+ Sel]"],
				["act:toggle_snap", "Grid Snap", "[Snap]"],
				["act:select_all", "Select All", "[A]"],
				["act:hide_selected", "Hide Sel", "[H]"],
				["act:unhide_all", "Unhide All", "[Show]"],
				["act:toggle_measure", "Tape Measure", "[3D Dist]"],
				["act:add_single_bone", "+ Single Bone", "[Armature]"],
				["act:add_armature", "+ Humanoid Rig", "[Rig]"],
				["act:bind_auto_weights", "Bind Auto-Wts", "[2+ Sel]"],
				["act:mode:pose", "Pose Bones", "[Pose]"],
				["act:add_area_light", "+ Area Light", "[Area]"],
				["act:place_camera", "+ Camera", "[Cam]"],
			]
		"Modeling":
			tiles = [
				["act:extrude", "Extrude", "[E]"],
				["act:inset", "Inset", "[I]"],
				["act:bevel", "Bevel", "[Ctrl+B]"],
				["act:subdivide", "Subdivide", "[Sub]"],
				["act:loop_cut", "Loop Cut", "[Ctrl+R]"],
				["act:smooth", "Smooth Verts", "[Smooth]"],
				["act:add_bool_cyl", "+ Bool Cutter", "[Live Cut]"],
				["act:duplicate_elements", "Dup Elements", "[Shift+D]"],
				["act:separate_selection", "Separate", "[P]"],
				["act:knife_bisect", "Knife Bisect", "[K]"],
				["act:bridge_loops", "Bridge Loops", "[Brdg]"],
				["act:merge_verts", "Merge Verts", "[M]"],
				["act:fill_face", "Fill Face", "[F]"],
				["act:select_edge_loop", "Loop Select", "[Alt+Clk]"],
				["act:select_linked", "Select Linked", "[L]"],
				["act:relax_loops", "Relax Loops", "[Relax]"],
				["act:select_non_manifold", "Non-Manifold", "[Sel]"],
				["act:select_checker", "Checker Desel", "[Sel]"],
				["act:add_uv_layer", "+ UV Map", "[Data]"],
				["act:add_color_attr", "+ Color Attr", "[Data]"],
				["act:delete_elements_faces", "Del Faces", "[X]"],
				["act:edit_text_bold", "3D Text Edit", "[Font]"],
				["act:edit_lattice_subdiv", "Lattice Subdiv", "[Lat]"],
				["act:edit_metaball_add", "+ Metaball El", "[Meta]"],
				["act:edit_point_cloud_add", "+ Point Cloud", "[Pts]"],
				["act:move_curve_pt", "Nudge Curve Pt", "[Crv]"],
				["act:hide_selected", "Hide Sel", "[H]"],
				["act:unhide_all", "Unhide All", "[Show]"],
			]
		"Sculpt & Draw":
			tiles = [
				["tool:sculpt_draw", "Draw Brush", "[D]"],
				["tool:sculpt_clay", "Clay Strips", "[C]"],
				["tool:sculpt_inflate", "Inflate", "[Inf]"],
				["tool:sculpt_grab", "Grab Brush", "[G]"],
				["tool:sculpt_smooth", "Smooth", "[Sm]"],
				["tool:sculpt_crease", "Crease", "[Cr]"],
				["tool:sculpt_pinch", "Pinch", "[Pn]"],
				["tool:gp3_draw", "Grease Pencil 3", "[GP3]"],
				["act:gp3_vertex_paint", "GP3 Vert Paint", "[GP3]"],
				["act:add_ribbon_stroke", "+ 3D Ribbon", "[Stroke]"],
				["tool:curve_draw", "3D Curve Tube", "[Curve]"],
				["act:mode:paint", "Texture Paint", "[Tex]"],
				["act:mode:weight_paint", "Weight Paint", "[Wts]"],
				["act:voxel_remesh", "Voxel Remesh", "[Ctrl+R]"],
				["act:toggle_sym_x", "Symmetry X", "[Sym X]"],
				["act:toggle_sym_y", "Symmetry Y", "[Sym Y]"],
				["act:toggle_sym_z", "Symmetry Z", "[Sym Z]"],
			]
		"Shading":
			tiles = [
				["swatch:clay", "Clay Matte", "[Mat]"],
				["swatch:chrome", "Chrome", "[Met]"],
				["swatch:gold", "Gold", "[Met]"],
				["swatch:plastic_cyan", "Cyan Gloss", "[PBR]"],
				["swatch:emerald", "Emerald", "[PBR]"],
				["swatch:neon_glow", "Neon Glow", "[Emit]"],
				["swatch:glass", "Glass", "[Trans]"],
				["act:mode:paint", "Texture Paint", "[Paint]"],
				["act:open_uv_editor", "UV Editor", "[UV]"],
				["act:unpack_shader", "3D Shader Nodes", "[Nodes]"],
				["act:open_texture_nodes", "Texture Nodes", "[Tex]"],
				["act:nw_texture_setup", "Tex Setup", "[Ctrl+T]"],
				["act:nw_swap_links", "Swap Links", "[Alt+S]"],
				["act:nw_delete_reconnect", "Del+Reconn", "[Ctrl+X]"],
				["act:render_workbench", "Workbench", "[Render]"],
				["act:cycles_bake_diffuse", "Cycles Bake", "[Bake]"],
				["act:toggle_freestyle", "Freestyle NPR", "[Lines]"],
				["act:light_link_receiver", "Light Linking", "[Light]"],
				["act:view_layer_crypto", "Cryptomatte/AOV", "[Passes]"],
			]
		"GeoNodes":
			tiles = [
				["act:toggle_nodes_view", "Show / Hide Nodes", "[Toggle]"],
				["act:unpack_geonodes", "Unpack GeoNodes", "[3D]"],
				["act:pack_geonodes", "Pack Node Orb", "[Orb]"],
				["act:add_gn_distribute", "+ Distribute Pts", "[Pts]"],
				["act:add_gn_instance", "+ Instance Pts", "[Inst]"],
				["act:add_gn_join", "+ Join Geo", "[Join]"],
				["act:add_gn_objinfo", "+ Object Info", "[Slot]"],
				["act:add_gn_subsurf", "+ Subdiv Node", "[Mesh]"],
				["act:node_group_wrap", "Group Wrap", "[Ctrl+G]"],
				["act:node_group_enter", "Enter Group", "[Tab]"],
				["act:node_frame_sel", "Frame Nodes", "[Ctrl+J]"],
				["act:refresh_node_catalogs", "Node Catalog", "[400+]"],
			]
		"Animation":
			tiles = [
				["act:toggle_timeline", "Spatial Timeline", "[Timeline]"],
				["act:toggle_camera_monitor", "Camera Monitor", "[Live 2D]"],
				["act:play_pause", "Play / Pause", "[Space]"],
				["act:insert_keyframe", "Insert Key", "[I]"],
				["act:insert_keyframe_keyingset", "Key w/ Set", "[K]"],
				["act:toggle_autokey", "Auto-Key Puppet", "[Rec]"],
				["act:toggle_onion", "Onion Skin +/-1", "[Ghost]"],
				["act:mode:weight_paint", "Weight Paint", "[Wts]"],
				["act:add_armature", "+ Avatar Rig", "[Rig]"],
				["act:armature_auto_ik", "Auto-IK", "[Rig]"],
				["act:bone_roll_step", "Roll Bone", "[Ctrl+R]"],
				["act:bone_rename_active", "Rename Bone", "[F2]"],
				["act:pose_bone_nudge", "Pose Bone", "[Pose]"],
				["act:shapekey_manage", "ShapeKey Ops", "[Keys]"],
				["act:driver_add_var", "Driver Var", "[Ctrl+D]"],
				["act:nla_slide_clip", "Slide NLA Clip", "[NLA]"],
				["act:reset_pose", "Reset Pose", "[Alt+R]"],
				["act:render_still", "Render Frame", "[F12]"],
			]

	_populate_tile_grid(tiles)


func _rebuild_primitives_tiles() -> void:
	if _action_grid == null:
		return
	for ch in _action_grid.get_children():
		ch.queue_free()
	_tool_buttons.clear()
	_selection_guarded_buttons.clear()

	var prim_tiles: Array[Array] = [
		["prim:cube", "+ Cube", "[Mesh]"],
		["prim:quad_sphere", "+ Quad-Sphere", "[Mesh]"],
		["prim:sphere", "+ UV Sphere", "[Mesh]"],
		["prim:cylinder", "+ Cylinder", "[Mesh]"],
		["prim:cone", "+ Cone", "[Mesh]"],
		["prim:torus", "+ Torus", "[Mesh]"],
		["prim:plane", "+ Plane", "[Mesh]"],
		["prim:monkey", "+ Suzanne", "[Mesh]"],
		["act:add_single_bone", "+ Single Bone", "[Armature]"],
		["act:add_armature", "+ Humanoid Rig", "[Rig]"],
		["act:add_area_light", "+ Area Light", "[Light]"],
		["act:add_point_light", "+ Point Light", "[Light]"],
		["act:add_sun_light", "+ Sun Light", "[Light]"],
		["act:place_camera", "+ Camera", "[Cam]"],
		["prim:gaussian_splat", "+ 3DGS Splat", "[Splat]"],
		["act:add_obj_curve", "+ Bezier Curve", "[Curve]"],
		["act:add_obj_curves", "+ Hair Curves", "[Hair]"],
		["act:add_obj_surface", "+ NURBS Surf", "[Surf]"],
		["act:add_obj_font", "+ 3D Text", "[Font]"],
		["act:add_obj_meta", "+ Metaball", "[Meta]"],
		["act:add_obj_pointcloud", "+ Point Cloud", "[Pts]"],
		["act:add_obj_lattice", "+ Lattice", "[Lat]"],
		["act:add_obj_volume", "+ Volume", "[Vol]"],
		["act:add_obj_empty", "+ Empty", "[Empty]"],
		["act:add_obj_lightprobe", "+ Light Probe", "[Probe]"],
		["act:add_obj_speaker", "+ Speaker", "[Audio]"],
	]
	_populate_tile_grid(prim_tiles)


func _rebuild_windows_tiles() -> void:
	if _action_grid == null:
		return
	for ch in _action_grid.get_children():
		ch.queue_free()
	_tool_buttons.clear()
	_selection_guarded_buttons.clear()

	var win_tiles: Array[Array] = [
		["act:open_network", "Network / Host", "[TLS/Auth]"],
		["act:toggle_vr_mode", "VR <-> Desktop", "[F8]"],
		["act:toggle_properties", "Properties", "[Panel]"],
		["act:toggle_outliner", "Outliner", "[Panel]"],
		["act:open_uv_editor", "UV Editor", "[Panel]"],
		["act:open_lookdev", "LookDev", "[Panel]"],
		["act:toggle_camera_monitor", "Camera Monitor", "[Live 2D]"],
		["act:open_files", "Files / I/O", "[F4]"],
		["act:open_search", "Command Search", "[F3]"],
		["act:open_spreadsheet", "Spreadsheet", "[Data]"],
		["act:open_image_editor", "Image Editor", "[Scopes]"],
		["act:open_asset_browser", "Asset Browser", "[Catalog]"],
		["act:open_preferences", "Preferences", "[Add-ons]"],
		["act:open_viewport_popovers", "Popovers", "[Snap/Ov]"],
		["act:open_viewport_sidebar", "N-Sidebar", "[Item/Vw]"],
		["act:open_editor_inspector", "Inspector", "[F-Mod]"],
		["act:open_vse", "Sequencer VSE", "[Strips]"],
		["act:open_motion_track", "Clip / Track", "[Mask]"],
		["act:open_quick_favorites", "Favorites", "[Q]"],
		["act:repeat_last", "Repeat Last", "[Shift+R]"],
		["act:toggle_lock_object_modes", "Lock Modes", "[Edit]"],
		["act:arrange_cockpit", "Arrange Cockpit", "[Arc]"],
		["act:toggle_nodes_view", "3D Nodes", "[Graph]"],
		["act:toggle_portal", "Blender Portal", "[Live]"],
		["page:settings", "Settings", "[Ergonomics]"],
	]
	_populate_tile_grid(win_tiles)


func _rebuild_settings_controls() -> void:
	if _settings_box == null:
		return
	for ch in _settings_box.get_children():
		ch.queue_free()

	# 1. Radial Menu Tap-Toggle Accessibility Option
	var tap_cb := CheckButton.new()
	tap_cb.text = "Radial Tap-Toggle Mode (A taps open/closed instead of Hold-Flick-Release)"
	tap_cb.button_pressed = _radial_tap_toggle_mode
	tap_cb.add_theme_font_size_override(&"font_size", 13)
	tap_cb.add_theme_color_override(&"font_color", Color(0.92, 0.96, 1.0))
	tap_cb.toggled.connect(func(on: bool) -> void:
		_radial_tap_toggle_mode = on
		settings_changed.emit("radial_tap_toggle_mode", on)
	)
	_settings_box.add_child(tap_cb)

	# 2. Lap-Rest Controller Aim Offset
	var lap_cb := CheckButton.new()
	lap_cb.text = "Lap-Rest Controller Aim Offset (raises virtual cursor for seated precision)"
	lap_cb.button_pressed = _lap_rest_offset_enabled
	lap_cb.add_theme_font_size_override(&"font_size", 13)
	lap_cb.add_theme_color_override(&"font_color", Color(0.92, 0.96, 1.0))
	lap_cb.toggled.connect(func(on: bool) -> void:
		_lap_rest_offset_enabled = on
		settings_changed.emit("lap_rest_offset_enabled", on)
	)
	_settings_box.add_child(lap_cb)

	# 2b. UI Sound Effects & Controller Vibration (Haptics) Toggles
	var feedback_row := HBoxContainer.new()
	feedback_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	feedback_row.add_theme_constant_override(&"separation", 12)
	_settings_box.add_child(feedback_row)

	var sfx_cb := CheckButton.new()
	sfx_cb.name = "SettingsUiSfxToggle"
	sfx_cb.text = "UI Sound Effects"
	sfx_cb.button_pressed = _ui_sfx_enabled
	sfx_cb.add_theme_font_size_override(&"font_size", 12)
	sfx_cb.add_theme_color_override(&"font_color", Color(0.92, 0.96, 1.0))
	sfx_cb.toggled.connect(func(on: bool) -> void:
		_ui_sfx_enabled = on
		settings_changed.emit("ui_sfx_enabled", on)
	)
	feedback_row.add_child(sfx_cb)

	var hap_cb := CheckButton.new()
	hap_cb.name = "SettingsHapticsToggle"
	hap_cb.text = "Controller Vibration (Haptics)"
	hap_cb.button_pressed = _haptics_enabled
	hap_cb.add_theme_font_size_override(&"font_size", 12)
	hap_cb.add_theme_color_override(&"font_color", Color(0.92, 0.96, 1.0))
	hap_cb.toggled.connect(func(on: bool) -> void:
		_haptics_enabled = on
		settings_changed.emit("haptics_enabled", on)
	)
	feedback_row.add_child(hap_cb)

	# Spatial Studio Comfort & Precision Shortcuts (Viewpoints, Puppeteer, Eyedropper, Turntable, Symmetry, Curves)
	var qol_hdr := Label.new()
	qol_hdr.text = "VR STUDIO COMFORT & PRECISION TOOLS"
	qol_hdr.add_theme_font_size_override(&"font_size", 11)
	qol_hdr.add_theme_color_override(&"font_color", Color(0.36, 0.92, 1.0))
	_settings_box.add_child(qol_hdr)

	var qol_grid := GridContainer.new()
	qol_grid.name = "SettingsQoLGrid"
	qol_grid.columns = 5
	qol_grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	qol_grid.add_theme_constant_override(&"h_separation", 4)
	qol_grid.add_theme_constant_override(&"v_separation", 4)
	_settings_box.add_child(qol_grid)

	var qol_actions: Array[Array] = [
		["qol_view_1", "View 1", "view_camera"],
		["qol_save_view_1", "Save V1", "file_tick"],
		["qol_view_2", "View 2", "view_camera"],
		["qol_save_view_2", "Save V2", "file_tick"],
		["qol_scale_1to1", "1:1 Scale", "view_ortho"],
		["qol_recenter_eye", "Eye Recenter", "pivot_median"],
		["qol_cycle_snap_turn", "Snap-Turn", "snap_on"],
		["qol_toggle_puppeteer", "Puppeteer", "rec"],
		["qol_toggle_gp3_loop", "GP3 Loop", "loop_forwards"],
		["qol_eyedropper", "Pick Color", "eyedropper"],
		["qol_toggle_turntable", "Turntable", "play"],
		["qol_mirror_plane", "Mirror+Clip", "mod_mirror"],
		["qol_stamp_copy", "Stamp Copy", "duplicate"],
		["qol_curve_spin", "Curve Spin", "curve_data"],
		["qol_curve_loft", "Curve Loft", "curve_data"],
		["qol_snap_floor", "Snap Floor", "snap_on"],
		["qol_lock_ref_board", "Lock Ref", "locked"],
	]
	for qa in qol_actions:
		var qbtn := _make_animated_button(str(qa[1]), false)
		qbtn.name = "QoLBtn_" + str(qa[0])
		qbtn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		qbtn.custom_minimum_size = Vector2(0, 28)
		qbtn.clip_text = true
		qbtn.add_theme_font_size_override(&"font_size", 10)
		BlenderIcons.apply_button_icon(qbtn, str(qa[2]), 13)
		var qact: String = str(qa[0])
		qbtn.pressed.connect(func() -> void: action_requested.emit(qact))
		qol_grid.add_child(qbtn)

	# 3. Lap-Rest Pitch & Height Sliders
	var sl_row := HBoxContainer.new()
	sl_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sl_row.add_theme_constant_override(&"separation", 12)
	_settings_box.add_child(sl_row)

	var p_lbl := Label.new()
	p_lbl.text = "Lap Pitch: %.0f°" % _lap_rest_pitch_deg
	p_lbl.add_theme_font_size_override(&"font_size", 12)
	p_lbl.add_theme_color_override(&"font_color", Color(0.76, 0.92, 1.0))
	sl_row.add_child(p_lbl)

	var p_sl := HSlider.new()
	p_sl.min_value = 8.0
	p_sl.max_value = 38.0
	p_sl.step = 1.0
	p_sl.value = _lap_rest_pitch_deg
	p_sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	p_sl.value_changed.connect(func(v: float) -> void:
		_lap_rest_pitch_deg = v
		p_lbl.text = "Lap Pitch: %.0f°" % v
		settings_changed.emit("lap_rest_pitch_deg", v)
	)
	sl_row.add_child(p_sl)

	var h_lbl := Label.new()
	h_lbl.text = "Lap Height: %.2fm" % _lap_rest_height_m
	h_lbl.add_theme_font_size_override(&"font_size", 12)
	h_lbl.add_theme_color_override(&"font_color", Color(0.76, 0.92, 1.0))
	sl_row.add_child(h_lbl)

	var h_sl := HSlider.new()
	h_sl.min_value = 0.08
	h_sl.max_value = 0.42
	h_sl.step = 0.02
	h_sl.value = _lap_rest_height_m
	h_sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	h_sl.value_changed.connect(func(v: float) -> void:
		_lap_rest_height_m = v
		h_lbl.text = "Lap Height: %.2fm" % v
		settings_changed.emit("lap_rest_height_m", v)
	)
	sl_row.add_child(h_sl)

	# 4. Quick Studio Mode & Session Toggles
	var extra_row := HBoxContainer.new()
	extra_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	extra_row.add_theme_constant_override(&"separation", 8)
	_settings_box.add_child(extra_row)
	for ex in [
		["open_network", "Network / Host"],
		["toggle_vr_mode", "VR <-> Desktop [F9]"],
		["toggle_tex_paint", "3D Tex Paint"],
		["toggle_weight_paint", "Weight Paint"],
		["toggle_timeline", "3D Timeline"],
		["level_horizon", "Level Horizon"],
	]:
		var eb := _make_animated_button(str(ex[1]), false)
		eb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		eb.custom_minimum_size = Vector2(0, 38)
		var eact: String = str(ex[0])
		eb.pressed.connect(func() -> void: action_requested.emit(eact))
		extra_row.add_child(eb)


func _rebuild_paint_color_picker() -> void:
	if _settings_box == null:
		return
	for ch in _settings_box.get_children():
		ch.queue_free()

	var idx: int = clampi(_active_paint_swatch_idx, 0, _paint_swatches.size() - 1)
	var start_col: Color = _paint_swatches[idx][0]

	var layout := HBoxContainer.new()
	layout.name = "PaintColorPickerLayout"
	layout.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	layout.size_flags_vertical = Control.SIZE_EXPAND_FILL
	layout.add_theme_constant_override(&"separation", 14)
	_settings_box.add_child(layout)

	# Left: Full Blender-style HSV Color Wheel (SHAPE_VHS_CIRCLE)
	var wheel_box := PanelContainer.new()
	wheel_box.custom_minimum_size = Vector2(210, 210)
	wheel_box.size_flags_vertical = Control.SIZE_EXPAND_FILL
	var wb_st := StyleBoxFlat.new()
	wb_st.bg_color = Color(0.08, 0.11, 0.17, 0.96)
	wb_st.border_color = Color(0.28, 0.68, 0.94, 0.65)
	wb_st.set_border_width_all(1)
	wb_st.set_corner_radius_all(8)
	wb_st.set_content_margin_all(6)
	wheel_box.add_theme_stylebox_override(&"panel", wb_st)
	layout.add_child(wheel_box)

	var cp := ColorPicker.new()
	cp.name = "PaintHSVColorWheel"
	cp.color = start_col
	cp.picker_shape = ColorPicker.SHAPE_VHS_CIRCLE
	cp.edit_alpha = false
	cp.can_add_swatches = false
	cp.presets_visible = false
	cp.sliders_visible = false
	cp.hex_visible = false
	cp.sampler_visible = false
	cp.color_modes_visible = false
	cp.custom_minimum_size = Vector2(190, 190)
	cp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	cp.size_flags_vertical = Control.SIZE_EXPAND_FILL
	wheel_box.add_child(cp)
	_paint_color_picker_node = cp

	# Right: Active Preview + Hex + RGB/HSV Sliders + Swatch Slot Switcher
	var right_vb := VBoxContainer.new()
	right_vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	right_vb.size_flags_vertical = Control.SIZE_EXPAND_FILL
	right_vb.clip_contents = true
	right_vb.add_theme_constant_override(&"separation", 5)
	layout.add_child(right_vb)

	var top_prev := HBoxContainer.new()
	top_prev.add_theme_constant_override(&"separation", 8)
	right_vb.add_child(top_prev)
	var preview_rect := ColorRect.new()
	preview_rect.name = "PaintColorPreview"
	preview_rect.color = start_col
	preview_rect.custom_minimum_size = Vector2(54, 30)
	top_prev.add_child(preview_rect)

	var info_vb := VBoxContainer.new()
	info_vb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	top_prev.add_child(info_vb)
	var slot_lbl := Label.new()
	slot_lbl.text = "Swatch %d" % (idx + 1)
	slot_lbl.clip_text = true
	slot_lbl.add_theme_font_size_override(&"font_size", 12)
	slot_lbl.add_theme_color_override(&"font_color", Color(0.50, 0.90, 1.0))
	info_vb.add_child(slot_lbl)
	var hex_row := HBoxContainer.new()
	hex_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hex_row.add_theme_constant_override(&"separation", 4)
	info_vb.add_child(hex_row)

	var hex_edit := LineEdit.new()
	hex_edit.name = "PaintHexEdit"
	hex_edit.text = "#" + start_col.to_html(false).to_upper()
	hex_edit.placeholder_text = "#RRGGBB"
	hex_edit.max_length = 7
	hex_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hex_edit.custom_minimum_size = Vector2(78, 22)
	hex_edit.add_theme_font_size_override(&"font_size", 11)
	hex_row.add_child(hex_edit)
	_paint_hex_edit = hex_edit

	var kb_btn := _make_animated_button("KB", false)
	kb_btn.name = "PaintHexKBButton"
	kb_btn.tooltip_text = "Type Hex Color with VR Virtual Keyboard"
	kb_btn.custom_minimum_size = Vector2(34, 22)
	kb_btn.add_theme_font_size_override(&"font_size", 10)
	kb_btn.pressed.connect(func() -> void:
		keyboard_requested.emit("paint_hex", "Enter Hex Color (#RRGGBB):", hex_edit.text)
	)
	hex_row.add_child(kb_btn)

	var syncing_sliders: Array[bool] = [false]
	var r_sl := HSlider.new()
	var g_sl := HSlider.new()
	var b_sl := HSlider.new()
	var v_sl := HSlider.new()
	var r_val := Label.new()
	var g_val := Label.new()
	var b_val := Label.new()
	var v_val := Label.new()

	var apply_col := func(nc: Color, from_wheel: bool) -> void:
		syncing_sliders[0] = true
		preview_rect.color = nc
		if is_instance_valid(hex_edit) and not hex_edit.has_focus():
			hex_edit.text = "#" + nc.to_html(false).to_upper()
		if not from_wheel:
			cp.color = nc
		r_sl.value = nc.r
		g_sl.value = nc.g
		b_sl.value = nc.b
		v_sl.value = nc.v
		r_val.text = "%.2f" % nc.r
		g_val.text = "%.2f" % nc.g
		b_val.text = "%.2f" % nc.b
		v_val.text = "%.2f" % nc.v
		syncing_sliders[0] = false
		set_paint_swatch_color(_active_paint_swatch_idx, nc)
	_paint_apply_col_cb = apply_col
	hex_edit.text_submitted.connect(func(txt: String) -> void: apply_paint_hex_color(txt))
	hex_edit.focus_exited.connect(func() -> void:
		if is_instance_valid(hex_edit):
			apply_paint_hex_color(hex_edit.text)
	)

	for spec in [
		["R", r_sl, r_val, Color(1.0, 0.45, 0.45), start_col.r],
		["G", g_sl, g_val, Color(0.45, 0.95, 0.55), start_col.g],
		["B", b_sl, b_val, Color(0.45, 0.78, 1.0), start_col.b],
		["Val", v_sl, v_val, Color(0.92, 0.94, 0.98), start_col.v],
	]:
		var row := HBoxContainer.new()
		row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_theme_constant_override(&"separation", 6)
		right_vb.add_child(row)
		var lb := Label.new()
		lb.text = str(spec[0])
		lb.custom_minimum_size = Vector2(28, 0)
		lb.add_theme_font_size_override(&"font_size", 11)
		lb.add_theme_color_override(&"font_color", spec[3] as Color)
		row.add_child(lb)
		var sl: HSlider = spec[1] as HSlider
		sl.min_value = 0.0
		sl.max_value = 1.0
		sl.step = 0.01
		sl.value = float(spec[4])
		sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(sl)
		var vl: Label = spec[2] as Label
		vl.text = "%.2f" % float(spec[4])
		vl.custom_minimum_size = Vector2(36, 0)
		vl.add_theme_font_size_override(&"font_size", 10)
		vl.add_theme_color_override(&"font_color", Color(0.84, 0.90, 0.98))
		row.add_child(vl)

	r_sl.value_changed.connect(func(_v: float) -> void:
		if not syncing_sliders[0]:
			apply_col.call(Color(r_sl.value, g_sl.value, b_sl.value, 1.0), false)
	)
	g_sl.value_changed.connect(func(_v: float) -> void:
		if not syncing_sliders[0]:
			apply_col.call(Color(r_sl.value, g_sl.value, b_sl.value, 1.0), false)
	)
	b_sl.value_changed.connect(func(_v: float) -> void:
		if not syncing_sliders[0]:
			apply_col.call(Color(r_sl.value, g_sl.value, b_sl.value, 1.0), false)
	)
	v_sl.value_changed.connect(func(nv: float) -> void:
		if not syncing_sliders[0]:
			var cur: Color = _paint_swatches[_active_paint_swatch_idx][0]
			apply_col.call(Color.from_hsv(cur.h, cur.s, nv, 1.0), false)
	)
	cp.color_changed.connect(func(nc: Color) -> void:
		if not syncing_sliders[0]:
			apply_col.call(nc, true)
	)

	# Bottom Rows: Quick 6-slot switcher + full-width Apply & Close
	var foot := HBoxContainer.new()
	foot.add_theme_constant_override(&"separation", 5)
	right_vb.add_child(foot)
	for si in range(_paint_swatches.size()):
		var sb := Button.new()
		sb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		sb.custom_minimum_size = Vector2(24, 24)
		sb.tooltip_text = "Edit Swatch %d" % (si + 1)
		var sst := StyleBoxFlat.new()
		sst.bg_color = _paint_swatches[si][0]
		sst.set_corner_radius_all(4)
		sst.set_border_width_all(2)
		sst.border_color = Color.WHITE if si == idx else Color(0.12, 0.18, 0.26)
		sb.add_theme_stylebox_override(&"normal", sst)
		sb.add_theme_stylebox_override(&"hover", sst)
		var cap_si: int = si
		sb.pressed.connect(func() -> void: open_paint_color_picker(cap_si))
		foot.add_child(sb)

	var done_btn := _make_animated_button("Apply & Close", false)
	done_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	done_btn.custom_minimum_size = Vector2(0, 28)
	done_btn.pressed.connect(func() -> void: close_subpage())
	right_vb.add_child(done_btn)


func _icon_for_tile(cmd_key: String) -> String:
	var k: String = cmd_key.to_lower().strip_edges()
	if k == "page:add_primitives": return "add"
	if k == "page:settings": return "preferences"
	if k.begins_with("prim:"):
		match k.substr(5):
			"cube": return "mesh_cube"
			"sphere", "uv_sphere", "quad_sphere": return "mesh_uvsphere"
			"cylinder": return "mesh_cylinder"
			"plane": return "mesh_plane"
			"cone": return "mesh_cone"
			"torus": return "mesh_torus"
			"armature": return "armature_data"
			"camera": return "camera_data"
			"light": return "light_point"
			"curve": return "curve_data"
			_: return "mesh_cube"
	if k.begins_with("tool:"):
		var t: String = k.substr(5)
		if t.begins_with("sculpt"): return "sculptmode_hlt"
		if t == "gp3_draw": return "greasepencil"
		if t == "tex_paint": return "tpaint_hlt"
		if t == "weight_paint": return "wpaint_hlt"
		if t in ["move", "rotate", "scale"]: return "gizmo"
		if t == "select": return "object_datamode"
		if t == "curve_draw": return "curve_data"
		return "tool_settings"
	if k.begins_with("swatch:"):
		return "material"
	if k.begins_with("act:"):
		var a: String = k.substr(4)
		if a in ["extrude", "inset", "bevel", "subdivide", "loop_cut", "knife_bisect", "bridge_loops", "relax_loops", "curve_loops"]: return "editmode_hlt"
		if a == "voxel_remesh": return "mod_remesh"
		if a == "add_boolean_cutter": return "mod_boolean"
		if a in ["unpack_geonodes", "toggle_nodes_view"]: return "geometry_nodes"
		if a == "unpack_shader": return "node_material"
		if a in ["insert_keyframe", "toggle_timeline", "play_pause"]: return "time"
		if a in ["open_uv_editor", "uv_smart_unwrap", "uv_checker_toggle"]: return "uv"
		if a == "toggle_tex_paint": return "tpaint_hlt"
		if a == "toggle_weight_paint": return "wpaint_hlt"
		if a == "open_files": return "file_folder"
		if a == "open_properties": return "properties"
		if a == "open_outliner": return "outliner_collection"
		if a == "open_lookdev": return "render_still"
		if a == "toggle_camera_monitor": return "view_camera"
		if a == "snap_to_grid" or a == "toggle_grid_snap": return "snap_on"
		if a == "duplicate": return "duplicate"
		if a == "delete": return "trash"
		if a == "mode:pose": return "pose_hlt"
		if a == "mode:sculpt": return "sculptmode_hlt"
		if a == "mode:edit": return "editmode_hlt"
		if a == "mode:object": return "object_datamode"
	return ""


func _populate_tile_grid(tiles: Array[Array]) -> void:
	for entry in tiles:
		var cmd_key: String = str(entry[0])
		var title_txt: String = str(entry[1])
		var label_txt: String = "%s\n%s" % [title_txt, str(entry[2])]
		var is_tool: bool = cmd_key.begins_with("tool:")
		var btn := _make_animated_button(label_txt, is_tool)
		var tile_ico: String = _icon_for_tile(cmd_key)
		if not tile_ico.is_empty():
			BlenderIcons.apply_button_icon(btn, tile_ico, 14)
		btn.tooltip_text = "%s (%s)" % [title_txt, str(entry[2])]
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		btn.size_flags_vertical = Control.SIZE_EXPAND_FILL
		btn.clip_text = true
		btn.add_theme_font_size_override(&"font_size", 10)
		btn.pressed.connect(func() -> void:
			if cmd_key == "page:add_primitives":
				open_add_primitives_page()
			elif cmd_key == "page:settings":
				open_settings_page()
			elif cmd_key.begins_with("tool:"):
				var t: String = cmd_key.substr(5)
				if t == "sculpt" or t.begins_with("sculpt_"):
					action_requested.emit("mode:sculpt")
				elif t == "gp3_draw":
					action_requested.emit("mode:draw")
				set_active_tool(t)
				tool_selected.emit(t)
			elif cmd_key.begins_with("prim:"):
				primitive_requested.emit(cmd_key.substr(5))
			elif cmd_key.begins_with("swatch:"):
				swatch_requested.emit(cmd_key.substr(7))
			elif cmd_key.begins_with("act:"):
				action_requested.emit(cmd_key.substr(4))
		)
		_action_grid.add_child(btn)
		if is_tool:
			var tkey: String = cmd_key.substr(5)
			_tool_buttons[tkey] = btn
			btn.set_pressed_no_signal(tkey == _active_tool)
			if tkey in ["move", "rotate", "scale"]:
				_selection_guarded_buttons.append({"btn": btn, "needs_sub": true})
		elif cmd_key.begins_with("swatch:"):
			_selection_guarded_buttons.append({"btn": btn, "needs_sub": false})
		elif cmd_key.begins_with("act:"):
			var aid_chk: String = cmd_key.substr(4)
			if aid_chk in ["extrude", "inset", "bevel", "subdivide", "loop_cut", "knife_bisect", "bridge_loops", "relax_loops", "curve_loops"]:
				_selection_guarded_buttons.append({"btn": btn, "needs_sub": true})
			elif aid_chk in ["voxel_remesh", "unpack_shader", "unpack_geonodes", "insert_keyframe"]:
				_selection_guarded_buttons.append({"btn": btn, "needs_sub": false})
	update_selection_availability(_last_has_obj, _last_sel_mode, _last_sub_count)


func _make_animated_button(text: String, is_toggle: bool) -> Button:
	var btn := Button.new()
	btn.text = text
	btn.toggle_mode = is_toggle
	btn.add_theme_font_size_override(&"font_size", 10)
	btn.add_theme_color_override(&"font_color", Color(0.95, 0.98, 1.0))
	btn.add_theme_color_override(&"font_hover_color", Color(1.0, 1.0, 1.0))
	btn.add_theme_color_override(&"font_pressed_color", Color(0.98, 1.0, 1.0))
	var norm_st := StyleBoxFlat.new()
	norm_st.bg_color = Color(0.11, 0.16, 0.25, 0.96)
	norm_st.border_color = Color(0.24, 0.44, 0.66, 0.88)
	norm_st.set_border_width_all(1)
	norm_st.set_corner_radius_all(5)
	norm_st.content_margin_left = 5
	norm_st.content_margin_right = 5
	btn.add_theme_stylebox_override(&"normal", norm_st)
	var press_st := StyleBoxFlat.new()
	press_st.bg_color = Color(0.14, 0.44, 0.60, 0.98)
	press_st.border_color = Color(0.34, 0.94, 1.0, 1.0)
	press_st.set_border_width_all(2)
	press_st.set_corner_radius_all(5)
	press_st.content_margin_left = 5
	press_st.content_margin_right = 5
	btn.add_theme_stylebox_override(&"pressed", press_st)
	var hover_st := StyleBoxFlat.new()
	hover_st.bg_color = Color(0.16, 0.30, 0.46, 0.98)
	hover_st.border_color = Color(0.32, 0.94, 1.0, 1.0)
	hover_st.set_border_width_all(2)
	hover_st.set_corner_radius_all(5)
	hover_st.content_margin_left = 5
	hover_st.content_margin_right = 5
	btn.add_theme_stylebox_override(&"hover", hover_st)
	# SpatialBlend ergonomic hover elevation (1.08x scale + highlight rim + haptic/audio tick hook)
	btn.mouse_entered.connect(func() -> void:
		btn.pivot_offset = btn.size * 0.5
		var tw: Tween = btn.create_tween()
		tw.tween_property(btn, "scale", Vector2(HOVER_SCALE_FACTOR, HOVER_SCALE_FACTOR), 0.07)
		play_ui_sfx(false)
		button_hovered.emit()
	)
	btn.mouse_exited.connect(func() -> void:
		var tw: Tween = btn.create_tween()
		tw.tween_property(btn, "scale", Vector2.ONE, 0.07)
	)
	btn.pressed.connect(func() -> void:
		play_ui_sfx(true)
	)
	return btn


func _ensure_ui_sfx() -> void:
	if _ui_sfx_player != null or DisplayServer.get_name() == "headless":
		return
	_ui_sfx_player = AudioStreamPlayer.new()
	_ui_sfx_player.name = "UISfxPlayer"
	add_child(_ui_sfx_player)
	_ui_sfx_click = _synth_ui_tone(880.0, 0.040, 0.30, 0.001)
	_ui_sfx_hover = _synth_ui_tone(1320.0, 0.022, 0.14, 0.001)


func _synth_ui_tone(freq: float, dur: float, amp: float, attack: float) -> AudioStreamWAV:
	var sr: int = 22050
	var n: int = maxi(1, int(sr * dur))
	var data := PackedByteArray()
	data.resize(n * 2)
	for i in range(n):
		var t: float = float(i) / float(sr)
		var env: float = clampf(t / maxf(attack, 1e-5) if t < attack else 1.0 - (t - attack) / maxf(dur - attack, 1e-5), 0.0, 1.0)
		var v: int = int(clampf(sin(TAU * freq * t) * amp * env, -1.0, 1.0) * 32767.0)
		data[i * 2] = v & 0xFF
		data[i * 2 + 1] = (v >> 8) & 0xFF
	var wav := AudioStreamWAV.new()
	wav.format = AudioStreamWAV.FORMAT_16_BITS
	wav.mix_rate = sr
	wav.stereo = false
	wav.data = data
	return wav


func play_ui_sfx(is_click: bool) -> void:
	if not _ui_sfx_enabled or DisplayServer.get_name() == "headless":
		return
	_ensure_ui_sfx()
	if _ui_sfx_player == null:
		return
	var stream: AudioStreamWAV = _ui_sfx_click if is_click else _ui_sfx_hover
	if stream != null:
		_ui_sfx_player.stream = stream
		_ui_sfx_player.play()
