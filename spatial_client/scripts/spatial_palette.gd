class_name SpatialPalette
extends Node3D

## Detachable, Hand-Swappable, Open/Close VR Blender Production Workstation Palette.
##
## Tabs:
##   1. Model        — Select/Move/Scale/Rotate/Extrude/Inset/Bevel/LoopCut/EdgeLoop/Fill/Dissolve/Merge/BoolCut
##   2. Sculpt/Curve — 3D Mid-Air Tubes, 6-DoF Sculpt Brushes + Voxel Remesh, 6-DoF Bone Pose & Shape Keys
##   3. Modifiers    — Dynamic Blender RNA Inspector (auto-generated sliders/toggles/enums from live bl_rna!)
##   4. Outliner     — Live Blender scene tree (Select, Hide/Show, Solo, Unhide All, Save .blend, Export .glb)
##   5. Add / Mat    — Primitives, Cameras, Lights, Avatar Rig + Color Swatches & Procedural Shader Nodes
##   6. Render       — Snap Camera, EEVEE/Cycles Still Render, Live PNG Preview & Live Blender Window Portal

signal selection_mode_selected(mode_name: String)
signal tool_selected(tool_name: String)
signal primitive_requested(primitive_name: String)
signal action_requested(action_name: String)
signal material_changed(mat_params: Dictionary)
signal parameter_changed(value: float)
signal pin_toggled(pinned: bool)
signal hand_swap_requested()
signal menu_open_changed(is_open: bool)
signal proportional_toggled(enabled: bool)
signal modifier_added(mod_type: String)
signal modifier_action_requested(action: String, modifier_name: String)
signal rna_prop_changed(modifier_name: String, prop: String, value: Variant)
signal outliner_select_requested(obj_name: String)
signal outliner_visibility_requested(obj_name: String)
signal sculpt_brush_selected(brush_name: String)
signal symmetry_x_toggled(enabled: bool)
signal shape_key_changed(key_name: String, value: float)

const QUAD_SIZE: Vector2 = Vector2(0.42, 0.36)
const VIEWPORT_SIZE: Vector2i = Vector2i(1520, 1280) # 2x Retina DPI (content_scale_factor = 2.0)
const SLIDER_HALF_WIDTH: float = 0.185
const SLIDER_Y_OFFSET: float = -0.208

const RADIAL_TOOLS: Array[String] = [
	"select",
	"move",
	"scale",
	"rotate",
	"sculpt",
	"curve_draw",
]

var active_tool: String = "select"
var selection_mode: String = "object"
var param_value: float = 0.28
var is_pinned: bool = false
var is_vr_active: bool = false
var is_menu_open: bool = true
var _outliner_signature: int = 0
var on_right_hand: bool = false
var multi_select_enabled: bool = true # Default ON so clicking 4 verts easily builds a quad selection!
var proportional_enabled: bool = false
var sculpt_brush: String = "clay"
var sculpt_radius: float = 0.22
var sculpt_strength: float = 0.45
var sculpt_invert: bool = false
var symmetry_x: bool = false

var _sub_viewport: SubViewport
var _xr_quad_layer: Node3D = null
var _fallback_quad: MeshInstance3D
var _pointer_dot: MeshInstance3D

var _slider_root: Node3D
var _slider_fill: MeshInstance3D
var _slider_knob: MeshInstance3D
var _slider_label: Label3D
var _dragging_slider: bool = false
var _radial_root: Node3D
var _radial_wedges: Dictionary = {}

# UI Controls
var _mode_buttons: Dictionary = {}
var _tool_buttons: Dictionary = {}
var _action_buttons: Dictionary = {} # op_id -> Button (for context-sensitive dimming!)
var _brush_buttons: Dictionary = {}
var _tab_container: TabContainer
var _pin_button: Button
var _hand_button: Button
var _multi_button: Button
var _prop_button: Button
var _sculpt_size_slider: HSlider
var _sculpt_size_label: Label
var _sculpt_str_slider: HSlider
var _sculpt_str_label: Label
var _param_readout: Label
var _status_label: Label
var _render_preview: TextureRect
var _render_path_label: Label
var _modifiers_vbox: VBoxContainer
var _outliner_vbox: VBoxContainer
var _shape_keys_vbox: VBoxContainer

# Material state
var _mat_color: Color = Color(0.78, 0.82, 0.88, 1.0)
var _mat_texture: String = "solid"
var _mat_metallic: float = 0.05
var _mat_roughness: float = 0.45
var _mat_emission: float = 0.0

var _last_trigger_pressed: bool = false
var _attached_hand: Node3D = null


func _ready() -> void:
	_build_subviewport_ui()
	_build_quad_surfaces()
	_build_3d_parameter_slider()
	_build_3d_radial_ring()
	_build_pointer_dot()
	set_selection_mode(selection_mode)
	set_active_tool(active_tool)
	set_parameter_value(param_value)
	update_selection_availability(false, selection_mode, 0)


func set_vr_mode(vr_enabled: bool) -> void:
	is_vr_active = vr_enabled
	if vr_enabled and _xr_quad_layer == null:
		_ensure_xr_quad_layer()
	var use_xr_layer: bool = vr_enabled and _xr_quad_layer != null
	if _xr_quad_layer != null:
		_xr_quad_layer.visible = use_xr_layer and is_menu_open
	_fallback_quad.visible = (not use_xr_layer) and is_menu_open


func set_menu_open(open_state: bool) -> void:
	is_menu_open = open_state
	visible = open_state
	set_vr_mode(is_vr_active)
	menu_open_changed.emit(is_menu_open)


func toggle_menu_open() -> void:
	set_menu_open(not is_menu_open)


func attach_to_hand(hand_node: Node3D, is_right: bool = false) -> void:
	_attached_hand = hand_node
	on_right_hand = is_right
	if _hand_button != null:
		_hand_button.text = "-> LEFT" if on_right_hand else "-> RIGHT"
	if not is_pinned and is_instance_valid(hand_node):
		if get_parent() != hand_node:
			if get_parent() != null:
				get_parent().remove_child(self)
			hand_node.add_child(self)
		var x_sign: float = -1.0 if on_right_hand else 1.0
		position = Vector3(0.065 * x_sign, 0.12, -0.06)
		rotation_degrees = Vector3(-40.0, 18.0 * x_sign, 0.0)


func set_pinned(pinned: bool, world_parent: Node3D) -> void:
	if is_pinned == pinned:
		return
	is_pinned = pinned
	var saved_global: Transform3D = global_transform
	if is_pinned:
		if get_parent() != world_parent and is_instance_valid(world_parent):
			if get_parent() != null:
				get_parent().remove_child(self)
			world_parent.add_child(self)
		global_transform = saved_global
	else:
		if is_instance_valid(_attached_hand):
			attach_to_hand(_attached_hand, on_right_hand)
	if _pin_button != null:
		_pin_button.text = "UNPIN" if is_pinned else "PIN"
	pin_toggled.emit(is_pinned)


func set_selection_mode(mode_name: String) -> void:
	selection_mode = mode_name
	for m in _mode_buttons.keys():
		var btn: Button = _mode_buttons[m]
		btn.set_pressed_no_signal(str(m) == mode_name)


func set_proportional_enabled(enabled: bool) -> void:
	proportional_enabled = enabled
	if _prop_button != null:
		_prop_button.set_pressed_no_signal(enabled)
		_prop_button.text = "Prop: ON" if enabled else "Prop: OFF"


func is_multi_select_enabled() -> bool:
	return multi_select_enabled


func set_multi_select_enabled(enabled: bool) -> void:
	multi_select_enabled = enabled
	if _multi_button != null:
		_multi_button.set_pressed_no_signal(enabled)
		_multi_button.text = "Multi: ON" if enabled else "Multi: OFF"


func is_proportional_enabled() -> bool:
	return proportional_enabled


func get_sculpt_brush() -> String:
	return sculpt_brush


func get_sculpt_radius() -> float:
	return sculpt_radius


func set_sculpt_radius(r: float) -> void:
	sculpt_radius = clampf(r, 0.05, 0.80)
	if _sculpt_size_slider != null:
		_sculpt_size_slider.set_value_no_signal(sculpt_radius)
	if _sculpt_size_label != null:
		_sculpt_size_label.text = "Brush Size: %.2fm" % sculpt_radius
	_update_param_labels()


func get_sculpt_strength() -> float:
	return sculpt_strength


func set_sculpt_strength(s: float) -> void:
	sculpt_strength = clampf(s, 0.05, 1.50)
	if _sculpt_str_slider != null:
		_sculpt_str_slider.set_value_no_signal(sculpt_strength)
	if _sculpt_str_label != null:
		_sculpt_str_label.text = "Intensity: %.0f%%" % (sculpt_strength * 100.0)
	_update_param_labels()


func is_sculpt_invert_enabled() -> bool:
	return sculpt_invert


func is_symmetry_x_enabled() -> bool:
	return symmetry_x


func set_active_tool(tool_name: String) -> void:
	active_tool = tool_name
	for t in _tool_buttons.keys():
		var btn: Button = _tool_buttons[t]
		btn.set_pressed_no_signal(str(t) == tool_name)

	for t in _radial_wedges.keys():
		var wedge: MeshInstance3D = _radial_wedges[t]
		var mat: StandardMaterial3D = wedge.material_override as StandardMaterial3D
		if mat != null:
			var selected: bool = (str(t) == tool_name)
			mat.albedo_color = Color(0.28, 0.82, 1.0, 0.92) if selected else Color(0.14, 0.19, 0.27, 0.55)
			mat.emission_enabled = selected
			mat.emission = Color(0.25, 0.80, 1.0)
			mat.emission_energy_multiplier = 0.8 if selected else 0.0
		wedge.position.z = 0.008 if (str(t) == tool_name) else 0.0

	_update_param_labels()


func set_parameter_value(val: float) -> void:
	param_value = clampf(val, 0.0, 1.0)
	var x_pos: float = lerpf(-SLIDER_HALF_WIDTH, SLIDER_HALF_WIDTH, param_value)
	if _slider_knob != null:
		_slider_knob.position.x = x_pos
	if _slider_fill != null:
		var fill_len: float = maxf(0.005, param_value * (SLIDER_HALF_WIDTH * 2.0))
		_slider_fill.scale.x = fill_len / (SLIDER_HALF_WIDTH * 2.0)
		_slider_fill.position.x = -SLIDER_HALF_WIDTH + fill_len * 0.5
	_update_param_labels()


func get_parameter_value() -> float:
	return param_value


func get_tool_mapped_amount() -> float:
	match active_tool:
		"extrude":
			return lerpf(0.05, 1.20, param_value)
		"inset":
			return lerpf(0.01, 0.35, param_value)
		"bevel":
			return lerpf(0.01, 0.25, param_value)
		"smooth":
			return lerpf(0.10, 1.00, param_value)
		"subdivide", "loop_cut":
			return float(clampi(int(round(lerpf(1.0, 4.0, param_value))), 1, 4))
		"scale":
			return lerpf(0.50, 2.00, param_value)
		"curve_draw":
			return lerpf(0.01, 0.14, param_value)
		"sculpt":
			return lerpf(0.08, 0.55, param_value)
		_:
			return param_value


func set_shading_button_label(mode_label: String) -> void:
	if _action_buttons.has("toggle_wireframe"):
		(_action_buttons["toggle_wireframe"] as Button).text = mode_label


func set_status_text(text: String) -> void:
	if _status_label != null:
		_status_label.text = text


func display_render_preview(png_base64: String, saved_path: String) -> void:
	if _render_path_label != null:
		_render_path_label.text = "Saved: %s" % saved_path
	if png_base64.is_empty() or _render_preview == null:
		return
	var bytes: PackedByteArray = Marshalls.base64_to_raw(png_base64)
	var img := Image.new()
	if img.load_png_from_buffer(bytes) == OK:
		_render_preview.texture = ImageTexture.create_from_image(img)
		if _tab_container != null:
			_tab_container.current_tab = 6


func update_selection_availability(has_object: bool, sel_mode: String, subobj_count: int) -> void:
	## Dim every modeling/transform action until an explicit valid selection is made!
	var is_obj: bool = (sel_mode == "object")
	var is_vert: bool = (sel_mode == "vertex")
	var is_edge: bool = (sel_mode == "edge")
	var is_face: bool = (sel_mode == "face")
	var has_sub: bool = has_object and (not is_obj) and subobj_count > 0
	var has_any_sel: bool = (has_object and is_obj) or has_sub

	var rules: Dictionary = {
		# Transform modes (require an object in Object mode, or 1+ picked elements in Vert/Edge/Face)
		"move": has_any_sel,
		"scale": has_any_sel,
		"rotate": has_any_sel and (is_obj or subobj_count >= 2 or is_edge or is_face),
		# Explicit sub-object / topology actions (never auto-run on click; require explicit selection!)
		"extrude": has_sub,
		"inset": has_object and ((is_face and subobj_count >= 1) or (is_vert and subobj_count >= 3)),
		"bevel": (has_object and is_obj) or has_sub,
		"loop_cut": has_object and is_edge and subobj_count >= 1,
		"select_edge_loop": has_object and is_edge and subobj_count >= 1,
		"fill_face": has_object and ((is_vert and subobj_count >= 2) or (is_edge and subobj_count >= 1)),
		"dissolve_elements": has_sub,
		"merge_verts": has_object and ((is_vert and subobj_count >= 2) or (is_edge and subobj_count >= 1)),
		"subdivide": (has_object and is_obj) or (has_object and ((is_vert and subobj_count >= 2) or ((is_edge or is_face) and subobj_count >= 1))),
		"smooth": has_any_sel,
		"delete": has_any_sel,
		# Object-level modifiers & utilities
		"duplicate": has_object,
		"add_bool_cyl": has_object,
		"mirror_x": has_object,
		"subsurf": has_object,
		"shade_smooth": has_object,
		"voxel_remesh": has_object,
		"parent_to_armature": has_object,
		"add_shape_key": has_object,
		"solo_object": has_object,
	}

	for key in rules.keys():
		var enabled: bool = bool(rules[key])
		if _action_buttons.has(key):
			var abtn: Button = _action_buttons[key]
			abtn.disabled = not enabled
			abtn.modulate = Color(1.0, 1.0, 1.0, 1.0) if enabled else Color(0.55, 0.58, 0.65, 0.45)
		if _tool_buttons.has(key):
			var tbtn: Button = _tool_buttons[key]
			tbtn.disabled = not enabled
			tbtn.modulate = Color(1.0, 1.0, 1.0, 1.0) if enabled else Color(0.55, 0.58, 0.65, 0.45)

	# Clear, helpful guidance in the footer so the user always knows what is selected.
	if not has_object:
		set_status_text("No object selected — click a mesh or use the Add tab")
	elif is_obj:
		set_status_text("Object selected — switch to Vert/Edge/Face to edit topology")
	elif subobj_count == 0:
		set_status_text("Tap %s(s) on mesh to select (Multi=%s) before editing" % [sel_mode, "ON" if multi_select_enabled else "OFF"])
	else:
		set_status_text("%d %s(s) selected — click Extrude / Fill / Merge / Scale / Grip to edit" % [subobj_count, sel_mode.capitalize()])


# ---------------------------------------------------------------------------
# Dynamic Blender RNA Inspector, Outliner, & Shape Keys Rebuild (Milestone 1 & 3)
# ---------------------------------------------------------------------------

func refresh_dynamic_panels(
	outliner: Array,
	modifiers_rna: Array,
	shape_keys: Array,
	selected_obj_id: String
) -> void:
	_rebuild_outliner_list(outliner, selected_obj_id)
	_rebuild_modifiers_rna_inspector(modifiers_rna, selected_obj_id)
	_rebuild_shape_keys_list(shape_keys)


func _rebuild_outliner_list(outliner: Array, selected_obj_id: String) -> void:
	if _outliner_vbox == null:
		return
	var signature: int = [outliner, selected_obj_id].hash()
	if signature == _outliner_signature and _outliner_vbox.get_child_count() > 0:
		return
	_outliner_signature = signature
	for ch in _outliner_vbox.get_children():
		ch.queue_free()

	if outliner.is_empty():
		var empty := Label.new()
		empty.text = "No Blender scene objects synced yet."
		_outliner_vbox.add_child(empty)
		return

	for item in outliner:
		if not (item is Dictionary):
			continue
		var oname: String = str(item.get("name", ""))
		var otype: String = str(item.get("type", "MESH"))
		var vis: bool = bool(item.get("visible", true))
		var is_cut: bool = bool(item.get("is_cutter", false))
		var mod_cnt: int = int(item.get("modifier_count", 0))

		var row := HBoxContainer.new()
		row.add_theme_constant_override(&"separation", 6)
		_outliner_vbox.add_child(row)

		var tag: String = "CUT" if is_cut else otype.substr(0, 4)
		var sel_btn := Button.new()
		sel_btn.text = "[%s] %s%s" % [tag, oname, (" (%d mod)" % mod_cnt) if mod_cnt > 0 else ""]
		sel_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		sel_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		sel_btn.toggle_mode = true
		sel_btn.set_pressed_no_signal(oname == selected_obj_id)
		sel_btn.pressed.connect(func() -> void: outliner_select_requested.emit(oname))
		row.add_child(sel_btn)

		var eye_btn := Button.new()
		eye_btn.text = "VIS" if vis else "HID"
		eye_btn.custom_minimum_size = Vector2(54, 30)
		eye_btn.pressed.connect(func() -> void: outliner_visibility_requested.emit(oname))
		row.add_child(eye_btn)


func _rebuild_modifiers_rna_inspector(modifiers_rna: Array, selected_obj_id: String) -> void:
	if _modifiers_vbox == null:
		return
	for ch in _modifiers_vbox.get_children():
		ch.queue_free()

	if selected_obj_id.is_empty():
		var lbl := Label.new()
		lbl.text = "Select a mesh or curve to inspect its live Blender Modifiers & RNA properties."
		_modifiers_vbox.add_child(lbl)
		return

	if modifiers_rna.is_empty():
		var lbl := Label.new()
		lbl.text = "No modifiers on '%s'. Click a modifier button above to add one." % selected_obj_id
		_modifiers_vbox.add_child(lbl)
		return

	for m_item in modifiers_rna:
		if not (m_item is Dictionary):
			continue
		var mname: String = str(m_item.get("name", "Modifier"))
		var mtype: String = str(m_item.get("type", ""))
		var show_vp: bool = bool(m_item.get("show_viewport", true))

		var card := PanelContainer.new()
		var cstyle := StyleBoxFlat.new()
		cstyle.bg_color = Color(0.11, 0.14, 0.21, 0.90)
		cstyle.border_color = Color(0.28, 0.65, 0.92, 0.6)
		cstyle.set_border_width_all(1)
		cstyle.set_corner_radius_all(8)
		cstyle.content_margin_left = 8
		cstyle.content_margin_right = 8
		cstyle.content_margin_top = 6
		cstyle.content_margin_bottom = 6
		card.add_theme_stylebox_override(&"panel", cstyle)
		_modifiers_vbox.add_child(card)

		var mvbox := VBoxContainer.new()
		mvbox.add_theme_constant_override(&"separation", 4)
		card.add_child(mvbox)

		var mhdr := HBoxContainer.new()
		mhdr.add_theme_constant_override(&"separation", 4)
		mvbox.add_child(mhdr)

		var mlbl := Label.new()
		mlbl.text = "%s [%s]" % [mname, mtype]
		mlbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		mlbl.add_theme_font_size_override(&"font_size", 14)
		mlbl.add_theme_color_override(&"font_color", Color(0.95, 0.82, 0.35))
		mhdr.add_child(mlbl)

		for mact in [
			["toggle", "ON" if show_vp else "OFF"],
			["up", "^"],
			["down", "v"],
			["apply", "Apply"],
			["remove", "X"],
		]:
			var act_id: String = str(mact[0])
			var b := Button.new()
			b.text = str(mact[1])
			b.custom_minimum_size = Vector2(36, 26)
			b.pressed.connect(func() -> void: modifier_action_requested.emit(act_id, mname))
			mhdr.add_child(b)

		# Auto-generate native VR controls directly from Blender's live bl_rna schema!
		var props: Variant = m_item.get("props", [])
		if props is Array:
			for p in props:
				if not (p is Dictionary):
					continue
				var pid: String = str(p.get("prop", ""))
				var plabel: String = str(p.get("label", pid))
				var kind: String = str(p.get("kind", "FLOAT"))

				var prow := HBoxContainer.new()
				prow.add_theme_constant_override(&"separation", 6)
				mvbox.add_child(prow)

				if kind == "BOOL":
					var cb := CheckBox.new()
					cb.text = plabel
					cb.button_pressed = bool(p.get("value", false))
					cb.toggled.connect(func(v: bool) -> void: rna_prop_changed.emit(mname, pid, v))
					prow.add_child(cb)
				elif kind == "ENUM":
					var elbl := Label.new()
					elbl.text = plabel
					elbl.custom_minimum_size = Vector2(150, 0)
					prow.add_child(elbl)
					var opt := OptionButton.new()
					opt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					var items: Variant = p.get("items", [])
					var cur_s: String = str(p.get("value", ""))
					var sel_idx: int = 0
					if items is Array:
						for ii in range(items.size()):
							var iv: String = str(items[ii])
							opt.add_item(iv, ii)
							if iv == cur_s:
								sel_idx = ii
						opt.selected = sel_idx
						opt.item_selected.connect(func(ix: int) -> void:
							if ix >= 0 and ix < items.size():
								rna_prop_changed.emit(mname, pid, str(items[ix]))
						)
					prow.add_child(opt)
				else:
					var val_f: float = float(p.get("value", 0.0))
					var slbl := Label.new()
					slbl.text = "%s: %.2f" % [plabel, val_f]
					slbl.custom_minimum_size = Vector2(170, 0)
					prow.add_child(slbl)
					var sl := HSlider.new()
					sl.min_value = float(p.get("min", 0.0))
					sl.max_value = float(p.get("max", 10.0))
					sl.step = 1.0 if kind == "INT" else float(p.get("step", 0.02))
					sl.value = val_f
					sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
					sl.value_changed.connect(func(v: float) -> void:
						slbl.text = "%s: %.2f" % [plabel, v]
						rna_prop_changed.emit(mname, pid, int(round(v)) if kind == "INT" else v)
					)
					prow.add_child(sl)


func _rebuild_shape_keys_list(shape_keys: Array) -> void:
	if _shape_keys_vbox == null:
		return
	for ch in _shape_keys_vbox.get_children():
		ch.queue_free()
	for sk in shape_keys:
		if not (sk is Dictionary):
			continue
		var kname: String = str(sk.get("name", ""))
		if kname == "Basis":
			continue
		var val: float = float(sk.get("value", 0.0))
		var row := HBoxContainer.new()
		row.add_theme_constant_override(&"separation", 6)
		_shape_keys_vbox.add_child(row)
		var lbl := Label.new()
		lbl.text = "%s: %.2f" % [kname, val]
		lbl.custom_minimum_size = Vector2(140, 0)
		row.add_child(lbl)
		var sl := HSlider.new()
		sl.min_value = 0.0
		sl.max_value = 1.0
		sl.step = 0.02
		sl.value = val
		sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		sl.value_changed.connect(func(v: float) -> void:
			lbl.text = "%s: %.2f" % [kname, v]
			shape_key_changed.emit(kname, v)
		)
		row.add_child(sl)


# ---------------------------------------------------------------------------
# Pointer Ray Processing
# ---------------------------------------------------------------------------

func process_pointer_ray(
	ray_origin: Vector3,
	ray_dir: Vector3,
	trigger_pressed: bool,
	grip_pressed: bool
) -> Dictionary:
	if not visible or not is_menu_open:
		return {"hit": false, "hit_pos": Vector3.ZERO, "consuming_input": false}

	var dir_norm: Vector3 = ray_dir.normalized()
	var inv_xform: Transform3D = global_transform.affine_inverse()
	var local_orig: Vector3 = inv_xform * ray_origin
	var local_dir: Vector3 = (inv_xform.basis * dir_norm).normalized()

	if absf(local_dir.z) < 0.001:
		_finish_pointer_miss(trigger_pressed)
		return {"hit": false, "hit_pos": Vector3.ZERO, "consuming_input": false}

	var t_hit: float = -local_orig.z / local_dir.z
	if t_hit <= 0.0 or t_hit > 3.5:
		_finish_pointer_miss(trigger_pressed)
		return {"hit": false, "hit_pos": Vector3.ZERO, "consuming_input": false}

	var local_hit: Vector3 = local_orig + local_dir * t_hit
	var world_hit: Vector3 = global_transform * local_hit

	var over_slider: bool = absf(local_hit.x) <= SLIDER_HALF_WIDTH + 0.035 and absf(local_hit.y - SLIDER_Y_OFFSET) <= 0.036
	if _dragging_slider and (trigger_pressed or grip_pressed):
		var norm_x: float = clampf((local_hit.x + SLIDER_HALF_WIDTH) / (SLIDER_HALF_WIDTH * 2.0), 0.0, 1.0)
		set_parameter_value(norm_x)
		parameter_changed.emit(param_value)
		_show_pointer_dot(local_hit)
		_last_trigger_pressed = trigger_pressed
		return {"hit": true, "hit_pos": world_hit, "consuming_input": true}
	else:
		_dragging_slider = false

	if over_slider:
		_show_pointer_dot(local_hit)
		if trigger_pressed or grip_pressed:
			_dragging_slider = true
			var norm_x: float = clampf((local_hit.x + SLIDER_HALF_WIDTH) / (SLIDER_HALF_WIDTH * 2.0), 0.0, 1.0)
			set_parameter_value(norm_x)
			parameter_changed.emit(param_value)
		_last_trigger_pressed = trigger_pressed
		return {"hit": true, "hit_pos": world_hit, "consuming_input": true}

	var uv := Vector2(-1.0, -1.0)
	if is_vr_active and _xr_quad_layer != null and _xr_quad_layer.has_method(&"intersects_ray"):
		var xr_uv: Variant = _xr_quad_layer.call(&"intersects_ray", ray_origin, dir_norm)
		if xr_uv is Vector2 and xr_uv.x >= 0.0 and xr_uv.y >= 0.0:
			uv = xr_uv
	if uv.x < 0.0:
		var half_w: float = QUAD_SIZE.x * 0.5
		var half_h: float = QUAD_SIZE.y * 0.5
		if absf(local_hit.x) <= half_w and absf(local_hit.y) <= half_h:
			uv = Vector2((local_hit.x + half_w) / QUAD_SIZE.x, 1.0 - ((local_hit.y + half_h) / QUAD_SIZE.y))

	if uv.x >= 0.0 and uv.x <= 1.0 and uv.y >= 0.0 and uv.y <= 1.0:
		_show_pointer_dot(local_hit)
		# push_input() expects physical SubViewport pixels; Godot applies content_scale_factor internally.
		_dispatch_viewport_pointer(uv * Vector2(VIEWPORT_SIZE), trigger_pressed)
		_last_trigger_pressed = trigger_pressed
		return {"hit": true, "hit_pos": world_hit, "consuming_input": true}

	var radial_dist: float = Vector2(local_hit.x, local_hit.y).length()
	if radial_dist >= 0.220 and radial_dist <= 0.282:
		_show_pointer_dot(local_hit)
		if trigger_pressed and not _last_trigger_pressed:
			var angle: float = fposmod(atan2(local_hit.y, local_hit.x), TAU)
			var idx: int = int(floor(angle / (TAU / float(RADIAL_TOOLS.size())))) % RADIAL_TOOLS.size()
			var picked_tool: String = RADIAL_TOOLS[idx]
			set_active_tool(picked_tool)
			tool_selected.emit(picked_tool)
		_last_trigger_pressed = trigger_pressed
		return {"hit": true, "hit_pos": world_hit, "consuming_input": true}

	_finish_pointer_miss(trigger_pressed)
	return {"hit": false, "hit_pos": Vector3.ZERO, "consuming_input": false}


func _finish_pointer_miss(trigger_pressed: bool) -> void:
	_dragging_slider = false
	if _pointer_dot != null:
		_pointer_dot.visible = false
	_last_trigger_pressed = trigger_pressed


func _show_pointer_dot(local_pt: Vector3) -> void:
	if _pointer_dot != null:
		_pointer_dot.visible = true
		_pointer_dot.position = Vector3(local_pt.x, local_pt.y, 0.008)


func _dispatch_viewport_pointer(px_pos: Vector2, trigger_pressed: bool) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = px_pos
	motion.global_position = px_pos
	_sub_viewport.push_input(motion)
	if trigger_pressed and not _last_trigger_pressed:
		var press := InputEventMouseButton.new()
		press.position = px_pos
		press.global_position = px_pos
		press.button_index = MOUSE_BUTTON_LEFT
		press.pressed = true
		_sub_viewport.push_input(press)
	elif not trigger_pressed and _last_trigger_pressed:
		var release := InputEventMouseButton.new()
		release.position = px_pos
		release.global_position = px_pos
		release.button_index = MOUSE_BUTTON_LEFT
		release.pressed = false
		_sub_viewport.push_input(release)


# ---------------------------------------------------------------------------
# Programmatic Workstation UI Construction
# ---------------------------------------------------------------------------

func _build_subviewport_ui() -> void:
	_sub_viewport = SubViewport.new()
	_sub_viewport.name = "PaletteViewport"
	_sub_viewport.size = VIEWPORT_SIZE
	_sub_viewport.size_2d_override = VIEWPORT_SIZE / 2
	_sub_viewport.size_2d_override_stretch = true
	_sub_viewport.canvas_item_default_texture_filter = Viewport.DEFAULT_CANVAS_ITEM_TEXTURE_FILTER_LINEAR
	_sub_viewport.disable_3d = true
	_sub_viewport.msaa_2d = Viewport.MSAA_DISABLED
	_sub_viewport.msaa_3d = Viewport.MSAA_DISABLED
	_sub_viewport.transparent_bg = true
	_sub_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	_sub_viewport.gui_embed_subwindows = true
	add_child(_sub_viewport)

	var panel := PanelContainer.new()
	panel.set_anchors_preset(Control.PRESET_FULL_RECT)
	var style := StyleBoxFlat.new()
	style.bg_color = Color(0.06, 0.08, 0.13, 0.96)
	style.border_color = Color(0.28, 0.76, 0.98, 0.88)
	style.set_border_width_all(3)
	style.set_corner_radius_all(16)
	style.content_margin_left = 12
	style.content_margin_right = 12
	style.content_margin_top = 10
	style.content_margin_bottom = 10
	panel.add_theme_stylebox_override(&"panel", style)
	_sub_viewport.add_child(panel)

	var root_vbox := VBoxContainer.new()
	root_vbox.add_theme_constant_override(&"separation", 7)
	panel.add_child(root_vbox)

	# --- Header ---
	var hdr := HBoxContainer.new()
	hdr.add_theme_constant_override(&"separation", 5)
	root_vbox.add_child(hdr)

	var title := Label.new()
	title.text = "SPATIALBLEND PRO"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override(&"font_size", 17)
	title.add_theme_color_override(&"font_color", Color(0.42, 0.88, 1.0))
	hdr.add_child(title)

	var portal_btn := Button.new()
	portal_btn.text = "LIVE PORTAL"
	portal_btn.custom_minimum_size = Vector2(106, 32)
	portal_btn.pressed.connect(func() -> void: action_requested.emit("toggle_portal"))
	hdr.add_child(portal_btn)

	var quick_render := Button.new()
	quick_render.text = "RENDER"
	quick_render.custom_minimum_size = Vector2(82, 32)
	quick_render.pressed.connect(func() -> void: action_requested.emit("render_still"))
	hdr.add_child(quick_render)

	_hand_button = Button.new()
	_hand_button.text = "-> RIGHT"
	_hand_button.custom_minimum_size = Vector2(82, 32)
	_hand_button.pressed.connect(func() -> void: hand_swap_requested.emit())
	hdr.add_child(_hand_button)

	_pin_button = Button.new()
	_pin_button.text = "PIN"
	_pin_button.custom_minimum_size = Vector2(56, 32)
	_pin_button.pressed.connect(func() -> void: action_requested.emit("toggle_pin"))
	hdr.add_child(_pin_button)

	var close_btn := Button.new()
	close_btn.text = "X"
	close_btn.custom_minimum_size = Vector2(34, 32)
	close_btn.pressed.connect(func() -> void: set_menu_open(false))
	hdr.add_child(close_btn)

	# --- Selection Mode + Proportional Editing Strip ---
	var mode_row := HBoxContainer.new()
	mode_row.add_theme_constant_override(&"separation", 5)
	root_vbox.add_child(mode_row)

	for mdef in [["object", "Object"], ["vertex", "Vertex"], ["edge", "Edge"], ["face", "Face"]]:
		var mid: String = str(mdef[0])
		var mbtn := Button.new()
		mbtn.text = str(mdef[1])
		mbtn.toggle_mode = true
		mbtn.custom_minimum_size = Vector2(0, 34)
		mbtn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		mbtn.pressed.connect(func() -> void:
			set_selection_mode(mid)
			selection_mode_selected.emit(mid)
		)
		mode_row.add_child(mbtn)
		_mode_buttons[mid] = mbtn

	_multi_button = Button.new()
	_multi_button.text = "Multi: ON"
	_multi_button.toggle_mode = true
	_multi_button.button_pressed = true
	_multi_button.custom_minimum_size = Vector2(96, 34)
	_multi_button.toggled.connect(func(on: bool) -> void:
		set_multi_select_enabled(on)
	)
	mode_row.add_child(_multi_button)

	var clear_sel_btn := Button.new()
	clear_sel_btn.text = "Clear Sel"
	clear_sel_btn.custom_minimum_size = Vector2(82, 34)
	clear_sel_btn.pressed.connect(func() -> void: action_requested.emit("clear_selection"))
	mode_row.add_child(clear_sel_btn)

	_prop_button = Button.new()
	_prop_button.text = "Prop: OFF"
	_prop_button.toggle_mode = true
	_prop_button.custom_minimum_size = Vector2(92, 34)
	_prop_button.toggled.connect(func(on: bool) -> void:
		set_proportional_enabled(on)
		proportional_toggled.emit(on)
	)
	mode_row.add_child(_prop_button)

	# --- 7-Tab Blender Pipeline Workstation (Dedicated Add + Material Tabs!) ---
	_tab_container = TabContainer.new()
	_tab_container.size_flags_vertical = Control.SIZE_EXPAND_FILL
	root_vbox.add_child(_tab_container)

	_build_tab_model()
	_build_tab_add()
	_build_tab_sculpt_curve()
	_build_tab_modifiers()
	_build_tab_material()
	_build_tab_outliner()
	_build_tab_render()

	var foot := HBoxContainer.new()
	root_vbox.add_child(foot)
	_param_readout = Label.new()
	_param_readout.text = "Strength: 28%"
	_param_readout.add_theme_font_size_override(&"font_size", 14)
	_param_readout.add_theme_color_override(&"font_color", Color(1.0, 0.80, 0.28))
	foot.add_child(_param_readout)

	_status_label = Label.new()
	_status_label.text = "Ready"
	_status_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_status_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_status_label.add_theme_font_size_override(&"font_size", 12)
	_status_label.add_theme_color_override(&"font_color", Color(0.65, 0.76, 0.88))
	foot.add_child(_status_label)


func _build_tab_model() -> void:
	var box := VBoxContainer.new()
	box.name = "Model"
	box.add_theme_constant_override(&"separation", 7)
	_tab_container.add_child(box)

	var grid := GridContainer.new()
	grid.columns = 4
	grid.add_theme_constant_override(&"h_separation", 6)
	grid.add_theme_constant_override(&"v_separation", 6)
	box.add_child(grid)

	# Row 1: Transform Modes (toggles)
	for titem in [
		["select", "Select"],
		["move", "Move/Grab"],
		["scale", "Scale Pts"],
		["rotate", "Rotate"],
	]:
		var tid: String = str(titem[0])
		var tbtn := Button.new()
		tbtn.text = str(titem[1])
		tbtn.toggle_mode = true
		tbtn.custom_minimum_size = Vector2(0, 42)
		tbtn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		tbtn.pressed.connect(func() -> void:
			set_active_tool(tid)
			tool_selected.emit(tid)
		)
		grid.add_child(tbtn)
		_tool_buttons[tid] = tbtn

	# Rows 2-4: Explicit Selection Actions (dimmed until a valid selection exists; fire immediately on click!)
	for aitem in [
		["extrude", "Extrude"],
		["inset", "Inset"],
		["bevel", "Bevel"],
		["loop_cut", "Loop Cut"],
		["select_edge_loop", "Edge Loop"],
		["fill_face", "Fill (F)"],
		["dissolve_elements", "Dissolve"],
		["merge_verts", "Merge Pts"],
		["subdivide", "Subdiv"],
		["smooth", "Smooth"],
		["duplicate", "Duplicate"],
		["delete", "Delete"],
	]:
		var aid: String = str(aitem[0])
		var abtn := Button.new()
		abtn.text = str(aitem[1])
		abtn.custom_minimum_size = Vector2(0, 42)
		abtn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		abtn.pressed.connect(func() -> void: action_requested.emit(aid))
		grid.add_child(abtn)
		_action_buttons[aid] = abtn

	var row2 := GridContainer.new()
	row2.columns = 4
	row2.add_theme_constant_override(&"h_separation", 6)
	row2.add_theme_constant_override(&"v_separation", 6)
	box.add_child(row2)

	for act in [
		["add_bool_cyl", "+ Bool Cutter"],
		["mirror_x", "Mirror X"],
		["subsurf", "Subsurf"],
		["shade_smooth", "Shade Smooth"],
		["undo", "Undo"],
		["redo", "Redo"],
		["toggle_wireframe", "Wireframe"],
		["toggle_vr_mode", "VR <-> Desktop [F8]"],
	]:
		var aid: String = str(act[0])
		var abtn := Button.new()
		abtn.text = str(act[1])
		abtn.custom_minimum_size = Vector2(0, 38)
		abtn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		abtn.pressed.connect(func() -> void: action_requested.emit(aid))
		row2.add_child(abtn)
		_action_buttons[aid] = abtn


func _build_tab_add() -> void:
	var box := VBoxContainer.new()
	box.name = "Add"
	box.add_theme_constant_override(&"separation", 8)
	_tab_container.add_child(box)

	var plbl := Label.new()
	plbl.text = "ADD MESH PRIMITIVES (SPAWNS IN FRONT OF VIEW)"
	plbl.add_theme_font_size_override(&"font_size", 12)
	plbl.add_theme_color_override(&"font_color", Color(0.55, 0.76, 0.92))
	box.add_child(plbl)

	var prim_grid := GridContainer.new()
	prim_grid.columns = 4
	prim_grid.add_theme_constant_override(&"h_separation", 6)
	prim_grid.add_theme_constant_override(&"v_separation", 6)
	box.add_child(prim_grid)

	for p in [
		["cube", "+ Cube"],
		["sphere", "+ Sphere"],
		["cylinder", "+ Cylinder"],
		["cone", "+ Cone"],
		["torus", "+ Torus"],
		["plane", "+ Plane"],
		["icosphere", "+ Icosphere"],
		["monkey", "+ Suzanne"],
	]:
		var pid: String = str(p[0])
		var b := Button.new()
		b.text = str(p[1])
		b.custom_minimum_size = Vector2(0, 48)
		b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		b.pressed.connect(func() -> void: primitive_requested.emit(pid))
		prim_grid.add_child(b)

	var slbl := Label.new()
	slbl.text = "SCENE CAMERAS, LIGHTS, BOOLEANS & AVATAR RIG"
	slbl.add_theme_font_size_override(&"font_size", 12)
	slbl.add_theme_color_override(&"font_color", Color(0.55, 0.76, 0.92))
	box.add_child(slbl)

	var scene_grid := GridContainer.new()
	scene_grid.columns = 3
	scene_grid.add_theme_constant_override(&"h_separation", 6)
	scene_grid.add_theme_constant_override(&"v_separation", 6)
	box.add_child(scene_grid)

	for sact in [
		["place_camera", "+ Camera at View"],
		["add_point_light", "+ Point Light"],
		["add_area_light", "+ Area Light"],
		["add_sun_light", "+ Sun Light"],
		["add_armature", "+ Avatar Rig (19 Bones)"],
		["parent_to_armature", "Bind Mesh -> Rig"],
	]:
		var sid: String = str(sact[0])
		var sb := Button.new()
		sb.text = str(sact[1])
		sb.custom_minimum_size = Vector2(0, 46)
		sb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		sb.pressed.connect(func() -> void: action_requested.emit(sid))
		scene_grid.add_child(sb)
		if sid == "parent_to_armature":
			_action_buttons[sid] = sb


func _build_tab_sculpt_curve() -> void:
	var box := VBoxContainer.new()
	box.name = "Sculpt / Rig"
	box.add_theme_constant_override(&"separation", 7)
	_tab_container.add_child(box)

	var r1 := HBoxContainer.new()
	r1.add_theme_constant_override(&"separation", 6)
	box.add_child(r1)

	var curve_btn := Button.new()
	curve_btn.text = "Draw 3D Tube (Curve)"
	curve_btn.toggle_mode = true
	curve_btn.custom_minimum_size = Vector2(0, 42)
	curve_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	curve_btn.pressed.connect(func() -> void:
		set_active_tool("curve_draw")
		tool_selected.emit("curve_draw")
	)
	r1.add_child(curve_btn)
	_tool_buttons["curve_draw"] = curve_btn

	var sym_btn := Button.new()
	sym_btn.text = "Symmetry X"
	sym_btn.toggle_mode = true
	sym_btn.custom_minimum_size = Vector2(120, 42)
	sym_btn.toggled.connect(func(on: bool) -> void:
		symmetry_x = on
		symmetry_x_toggled.emit(on)
	)
	r1.add_child(sym_btn)

	var remesh_btn := Button.new()
	remesh_btn.text = "Voxel Remesh"
	remesh_btn.custom_minimum_size = Vector2(130, 42)
	remesh_btn.pressed.connect(func() -> void: action_requested.emit("voxel_remesh"))
	r1.add_child(remesh_btn)
	_action_buttons["voxel_remesh"] = remesh_btn

	var slbl := Label.new()
	slbl.text = "6-DOF SCULPT BRUSHES (Stick Up/Dn = Size • Stick L/R = Intensity)"
	slbl.add_theme_font_size_override(&"font_size", 12)
	slbl.add_theme_color_override(&"font_color", Color(0.55, 0.76, 0.92))
	box.add_child(slbl)

	var bgrid := GridContainer.new()
	bgrid.columns = 3
	bgrid.add_theme_constant_override(&"h_separation", 6)
	bgrid.add_theme_constant_override(&"v_separation", 6)
	box.add_child(bgrid)

	for br in [["clay", "Clay Strips"], ["inflate", "Inflate"], ["grab", "Sculpt Grab"], ["crease", "Crease"], ["pinch", "Pinch"], ["smooth", "Smooth Brush"]]:
		var bid: String = str(br[0])
		var bb := Button.new()
		bb.text = str(br[1])
		bb.toggle_mode = true
		bb.custom_minimum_size = Vector2(0, 36)
		bb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		bb.pressed.connect(func() -> void:
			sculpt_brush = bid
			for k in _brush_buttons.keys():
				(_brush_buttons[k] as Button).set_pressed_no_signal(str(k) == bid)
			set_active_tool("sculpt")
			tool_selected.emit("sculpt")
			sculpt_brush_selected.emit(bid)
		)
		bgrid.add_child(bb)
		_brush_buttons[bid] = bb

	# Explicit Sculpt Size, Intensity (Strength), & Invert Controls
	var sz_row := HBoxContainer.new()
	sz_row.add_theme_constant_override(&"separation", 6)
	box.add_child(sz_row)
	_sculpt_size_label = Label.new()
	_sculpt_size_label.text = "Brush Size: %.2fm" % sculpt_radius
	_sculpt_size_label.custom_minimum_size = Vector2(146, 0)
	sz_row.add_child(_sculpt_size_label)
	_sculpt_size_slider = HSlider.new()
	_sculpt_size_slider.min_value = 0.05
	_sculpt_size_slider.max_value = 0.80
	_sculpt_size_slider.step = 0.01
	_sculpt_size_slider.value = sculpt_radius
	_sculpt_size_slider.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_sculpt_size_slider.value_changed.connect(func(v: float) -> void: set_sculpt_radius(v))
	sz_row.add_child(_sculpt_size_slider)

	var st_row := HBoxContainer.new()
	st_row.add_theme_constant_override(&"separation", 6)
	box.add_child(st_row)
	_sculpt_str_label = Label.new()
	_sculpt_str_label.text = "Intensity: %.0f%%" % (sculpt_strength * 100.0)
	_sculpt_str_label.custom_minimum_size = Vector2(146, 0)
	st_row.add_child(_sculpt_str_label)
	_sculpt_str_slider = HSlider.new()
	_sculpt_str_slider.min_value = 0.05
	_sculpt_str_slider.max_value = 1.50
	_sculpt_str_slider.step = 0.05
	_sculpt_str_slider.value = sculpt_strength
	_sculpt_str_slider.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_sculpt_str_slider.value_changed.connect(func(v: float) -> void: set_sculpt_strength(v))
	st_row.add_child(_sculpt_str_slider)

	var inv_btn := Button.new()
	inv_btn.text = "Carve (-)"
	inv_btn.toggle_mode = true
	inv_btn.custom_minimum_size = Vector2(90, 28)
	inv_btn.toggled.connect(func(on: bool) -> void:
		sculpt_invert = on
		_update_param_labels()
	)
	st_row.add_child(inv_btn)

	var rlbl := Label.new()
	rlbl.text = "6-DOF AVATAR POSE MODE & SHAPE KEYS"
	rlbl.add_theme_font_size_override(&"font_size", 12)
	rlbl.add_theme_color_override(&"font_color", Color(0.55, 0.76, 0.92))
	box.add_child(rlbl)

	var pose_row := HBoxContainer.new()
	pose_row.add_theme_constant_override(&"separation", 6)
	box.add_child(pose_row)

	var pose_btn := Button.new()
	pose_btn.text = "Pose Bone Tool"
	pose_btn.toggle_mode = true
	pose_btn.custom_minimum_size = Vector2(0, 38)
	pose_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	pose_btn.pressed.connect(func() -> void:
		set_active_tool("pose")
		tool_selected.emit("pose")
	)
	pose_row.add_child(pose_btn)
	_tool_buttons["pose"] = pose_btn

	for pa in [["add_armature", "+ Avatar Rig"], ["parent_to_armature", "Bind Mesh"], ["reset_pose", "Reset Pose"], ["add_shape_key", "+ Shape Key"]]:
		var paid: String = str(pa[0])
		var pab := Button.new()
		pab.text = str(pa[1])
		pab.custom_minimum_size = Vector2(0, 38)
		pab.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		pab.pressed.connect(func() -> void: action_requested.emit(paid))
		pose_row.add_child(pab)
		if paid in ["parent_to_armature", "add_shape_key"]:
			_action_buttons[paid] = pab

	var sk_scroll := ScrollContainer.new()
	sk_scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	box.add_child(sk_scroll)
	_shape_keys_vbox = VBoxContainer.new()
	_shape_keys_vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sk_scroll.add_child(_shape_keys_vbox)


func _build_tab_modifiers() -> void:
	var box := VBoxContainer.new()
	box.name = "Modifiers (RNA)"
	box.add_theme_constant_override(&"separation", 6)
	_tab_container.add_child(box)

	var add_grid := GridContainer.new()
	add_grid.columns = 5
	add_grid.add_theme_constant_override(&"h_separation", 4)
	add_grid.add_theme_constant_override(&"v_separation", 4)
	box.add_child(add_grid)

	for md in [
		["MIRROR", "+Mirror"],
		["SUBSURF", "+Subsurf"],
		["SOLIDIFY", "+Solidify"],
		["BEVEL", "+Bevel"],
		["ARRAY", "+Array"],
		["DECIMATE", "+Decimate"],
		["REMESH", "+Remesh"],
		["WIREFRAME", "+Wire"],
		["SIMPLE_DEFORM", "+Twist"],
		["SKIN", "+Skin"],
	]:
		var mtype: String = str(md[0])
		var b := Button.new()
		b.text = str(md[1])
		b.custom_minimum_size = Vector2(0, 32)
		b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		b.pressed.connect(func() -> void: modifier_added.emit(mtype))
		add_grid.add_child(b)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	box.add_child(scroll)

	_modifiers_vbox = VBoxContainer.new()
	_modifiers_vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_modifiers_vbox.add_theme_constant_override(&"separation", 6)
	scroll.add_child(_modifiers_vbox)


func _build_tab_outliner() -> void:
	var box := VBoxContainer.new()
	box.name = "Outliner / IO"
	box.add_theme_constant_override(&"separation", 6)
	_tab_container.add_child(box)

	var io_row := HBoxContainer.new()
	io_row.add_theme_constant_override(&"separation", 6)
	box.add_child(io_row)

	for act in [["solo_object", "Solo (/)"], ["unhide_all", "Unhide All"], ["save_blend", "Save .blend"], ["export_glb", "Export .glb"]]:
		var aid: String = str(act[0])
		var b := Button.new()
		b.text = str(act[1])
		b.custom_minimum_size = Vector2(0, 36)
		b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		b.pressed.connect(func() -> void: action_requested.emit(aid))
		io_row.add_child(b)

	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	box.add_child(scroll)

	_outliner_vbox = VBoxContainer.new()
	_outliner_vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_outliner_vbox.add_theme_constant_override(&"separation", 4)
	scroll.add_child(_outliner_vbox)


func _build_tab_material() -> void:
	var box := VBoxContainer.new()
	box.name = "Material"
	box.add_theme_constant_override(&"separation", 8)
	_tab_container.add_child(box)

	var clbl := Label.new()
	clbl.text = "BASE COLOR SWATCHES (APPLIES TO SELECTED OBJECT)"
	clbl.add_theme_font_size_override(&"font_size", 12)
	clbl.add_theme_color_override(&"font_color", Color(0.55, 0.76, 0.92))
	box.add_child(clbl)

	var sw_grid := GridContainer.new()
	sw_grid.columns = 4
	sw_grid.add_theme_constant_override(&"h_separation", 6)
	sw_grid.add_theme_constant_override(&"v_separation", 6)
	box.add_child(sw_grid)

	for sw in [
		["Clay", Color(0.78, 0.80, 0.84)],
		["Charcoal", Color(0.18, 0.20, 0.24)],
		["Crimson", Color(0.86, 0.20, 0.24)],
		["Cobalt", Color(0.18, 0.48, 0.92)],
		["Gold", Color(0.95, 0.72, 0.20)],
		["Emerald", Color(0.16, 0.76, 0.48)],
		["Ivory", Color(0.96, 0.94, 0.88)],
		["Skin", Color(0.88, 0.68, 0.56)],
	]:
		var scol: Color = sw[1]
		var btn := Button.new()
		btn.text = str(sw[0])
		btn.custom_minimum_size = Vector2(0, 38)
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		btn.modulate = scol.lightened(0.18)
		btn.pressed.connect(func() -> void:
			_mat_color = scol
			_emit_material_update()
		)
		sw_grid.add_child(btn)

	var tlbl := Label.new()
	tlbl.text = "BLENDER PROCEDURAL SHADER NODES"
	tlbl.add_theme_font_size_override(&"font_size", 12)
	tlbl.add_theme_color_override(&"font_color", Color(0.55, 0.76, 0.92))
	box.add_child(tlbl)

	var tex_row := HBoxContainer.new()
	tex_row.add_theme_constant_override(&"separation", 6)
	box.add_child(tex_row)
	for tx in [["solid", "Solid"], ["checker", "Checker"], ["noise", "Noise"], ["brick", "Brick"], ["voronoi", "Voronoi"]]:
		var tid: String = str(tx[0])
		var tb := Button.new()
		tb.text = str(tx[1])
		tb.custom_minimum_size = Vector2(0, 36)
		tb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		tb.pressed.connect(func() -> void:
			_mat_texture = tid
			_emit_material_update()
		)
		tex_row.add_child(tb)

	_add_mat_slider(box, "Roughness", 0.05, 1.0, _mat_roughness, func(v: float) -> void:
		_mat_roughness = v
		_emit_material_update()
	)
	_add_mat_slider(box, "Metallic", 0.0, 1.0, _mat_metallic, func(v: float) -> void:
		_mat_metallic = v
		_emit_material_update()
	)
	_add_mat_slider(box, "Emission", 0.0, 4.0, _mat_emission, func(v: float) -> void:
		_mat_emission = v
		_emit_material_update()
	)


func _add_mat_slider(parent: VBoxContainer, label_txt: String, min_v: float, max_v: float, init_v: float, on_change: Callable) -> void:
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 6)
	parent.add_child(row)
	var lbl := Label.new()
	lbl.text = "%s: %.2f" % [label_txt, init_v]
	lbl.custom_minimum_size = Vector2(128, 0)
	row.add_child(lbl)
	var sl := HSlider.new()
	sl.min_value = min_v
	sl.max_value = max_v
	sl.step = 0.05
	sl.value = init_v
	sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sl.value_changed.connect(func(v: float) -> void:
		lbl.text = "%s: %.2f" % [label_txt, v]
		on_change.call(v)
	)
	row.add_child(sl)


func _emit_material_update() -> void:
	material_changed.emit({
		"color": [_mat_color.r, _mat_color.g, _mat_color.b, 1.0],
		"texture_type": _mat_texture,
		"metallic": _mat_metallic,
		"roughness": _mat_roughness,
		"emission": _mat_emission,
		"texture_scale": 5.0,
	})


func _build_tab_render() -> void:
	var box := VBoxContainer.new()
	box.name = "Render"
	box.add_theme_constant_override(&"separation", 8)
	_tab_container.add_child(box)

	var btn_row := HBoxContainer.new()
	btn_row.add_theme_constant_override(&"separation", 6)
	box.add_child(btn_row)
	for ract in [["place_camera", "Snap Cam"], ["render_still", "EEVEE Still"], ["render_cycles", "Cycles Still"], ["toggle_portal", "Live Portal"], ["sync", "Sync"]]:
		var rid: String = str(ract[0])
		var rbtn := Button.new()
		rbtn.text = str(ract[1])
		rbtn.custom_minimum_size = Vector2(0, 40)
		rbtn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		rbtn.pressed.connect(func() -> void: action_requested.emit(rid))
		btn_row.add_child(rbtn)

	_render_preview = TextureRect.new()
	_render_preview.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_render_preview.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_render_preview.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_render_preview.custom_minimum_size = Vector2(0, 260)
	box.add_child(_render_preview)

	_render_path_label = Label.new()
	_render_path_label.text = "Click EEVEE/Cycles Still or Live Portal to stream Blender's real UI right beside you"
	_render_path_label.add_theme_font_size_override(&"font_size", 12)
	_render_path_label.add_theme_color_override(&"font_color", Color(0.68, 0.78, 0.88))
	box.add_child(_render_path_label)


# ---------------------------------------------------------------------------
# 3D Quad, Slider, Radial Ring, & Pointer Dot
# ---------------------------------------------------------------------------

func _ensure_xr_quad_layer() -> void:
	if _xr_quad_layer != null:
		return
	var xr_iface: XRInterface = XRServer.primary_interface
	if xr_iface == null or not xr_iface.is_initialized():
		return
	if ClassDB.class_exists(&"OpenXRCompositionLayerQuad"):
		var layer_obj: Object = ClassDB.instantiate(&"OpenXRCompositionLayerQuad")
		if layer_obj is Node3D:
			_xr_quad_layer = layer_obj as Node3D
			_xr_quad_layer.name = "OpenXRPaletteQuad"
			_xr_quad_layer.visible = false
			add_child(_xr_quad_layer)
			_xr_quad_layer.set(&"layer_viewport", _sub_viewport)
			_xr_quad_layer.set(&"quad_size", QUAD_SIZE)
			_xr_quad_layer.set(&"alpha_blend", true)
			_xr_quad_layer.set(&"sort_order", 1)
			_xr_quad_layer.set(&"enable_hole_punch", false)


func _build_quad_surfaces() -> void:
	_ensure_xr_quad_layer()

	_fallback_quad = MeshInstance3D.new()
	_fallback_quad.name = "FallbackPaletteQuad"
	var quad_mesh := QuadMesh.new()
	quad_mesh.size = QUAD_SIZE
	_fallback_quad.mesh = quad_mesh
	_fallback_quad.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var quad_mat := StandardMaterial3D.new()
	quad_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	quad_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	quad_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	quad_mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS_ANISOTROPIC
	quad_mat.albedo_texture = _sub_viewport.get_texture()
	_fallback_quad.material_override = quad_mat
	add_child(_fallback_quad)


func _build_3d_parameter_slider() -> void:
	_slider_root = Node3D.new()
	_slider_root.name = "ParameterSlider3D"
	_slider_root.position = Vector3(0.0, SLIDER_Y_OFFSET, 0.008)
	add_child(_slider_root)

	var rail := MeshInstance3D.new()
	var rail_mesh := BoxMesh.new()
	rail_mesh.size = Vector3(SLIDER_HALF_WIDTH * 2.0, 0.012, 0.010)
	rail.mesh = rail_mesh
	var rail_mat := StandardMaterial3D.new()
	rail_mat.albedo_color = Color(0.14, 0.18, 0.24)
	rail.material_override = rail_mat
	_slider_root.add_child(rail)

	_slider_fill = MeshInstance3D.new()
	var fill_mesh := BoxMesh.new()
	fill_mesh.size = Vector3(SLIDER_HALF_WIDTH * 2.0, 0.014, 0.012)
	_slider_fill.mesh = fill_mesh
	var fill_mat := StandardMaterial3D.new()
	fill_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	fill_mat.albedo_color = Color(0.28, 0.80, 1.0)
	_slider_fill.material_override = fill_mat
	_slider_root.add_child(_slider_fill)

	_slider_knob = MeshInstance3D.new()
	var knob_mesh := SphereMesh.new()
	knob_mesh.radius = 0.017
	knob_mesh.height = 0.034
	_slider_knob.mesh = knob_mesh
	var knob_mat := StandardMaterial3D.new()
	knob_mat.albedo_color = Color(1.0, 0.72, 0.22)
	knob_mat.emission_enabled = true
	knob_mat.emission = Color(1.0, 0.65, 0.15)
	knob_mat.emission_energy_multiplier = 0.45
	_slider_knob.material_override = knob_mat
	_slider_root.add_child(_slider_knob)

	_slider_label = Label3D.new()
	_slider_label.position = Vector3(0.0, -0.028, 0.004)
	_slider_label.font_size = 20
	_slider_label.pixel_size = 0.0012
	_slider_label.modulate = Color(0.86, 0.92, 1.0)
	_slider_root.add_child(_slider_label)


func _build_3d_radial_ring() -> void:
	_radial_root = Node3D.new()
	_radial_root.name = "RadialToolRing3D"
	_radial_root.position = Vector3(0.0, 0.0, -0.012)
	add_child(_radial_root)

	var count: int = RADIAL_TOOLS.size()
	var step: float = TAU / float(count)
	var gap: float = 0.06
	var r_inner: float = 0.224
	var r_outer: float = 0.272

	for i in range(count):
		var tname: String = RADIAL_TOOLS[i]
		var a0: float = float(i) * step + gap * 0.5
		var a1: float = float(i + 1) * step - gap * 0.5
		var wedge := MeshInstance3D.new()
		wedge.name = "Wedge_%s" % tname
		wedge.mesh = _build_ring_sector_mesh(r_inner, r_outer, a0, a1, 10)
		wedge.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		mat.albedo_color = Color(0.14, 0.19, 0.27, 0.55)
		wedge.material_override = mat
		_radial_root.add_child(wedge)

		var mid_a: float = (a0 + a1) * 0.5
		var mid_r: float = (r_inner + r_outer) * 0.5
		var lbl := Label3D.new()
		lbl.text = tname.replace("_", "").to_upper().substr(0, 6)
		lbl.position = Vector3(cos(mid_a) * mid_r, sin(mid_a) * mid_r, 0.006)
		lbl.font_size = 18
		lbl.pixel_size = 0.0011
		lbl.modulate = Color(0.95, 0.98, 1.0)
		wedge.add_child(lbl)
		_radial_wedges[tname] = wedge


func _build_ring_sector_mesh(r_in: float, r_out: float, a_start: float, a_end: float, steps: int) -> ArrayMesh:
	var verts := PackedVector3Array()
	var indices := PackedInt32Array()
	for s in range(steps + 1):
		var a: float = lerpf(a_start, a_end, float(s) / float(steps))
		verts.append(Vector3(cos(a) * r_in, sin(a) * r_in, 0.0))
		verts.append(Vector3(cos(a) * r_out, sin(a) * r_out, 0.0))
	for s in range(steps):
		var b: int = s * 2
		indices.append(b)
		indices.append(b + 1)
		indices.append(b + 3)
		indices.append(b)
		indices.append(b + 3)
		indices.append(b + 2)
	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


func _build_pointer_dot() -> void:
	_pointer_dot = MeshInstance3D.new()
	var sphere := SphereMesh.new()
	sphere.radius = 0.006
	sphere.height = 0.012
	_pointer_dot.mesh = sphere
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(1.0, 0.85, 0.25)
	_pointer_dot.material_override = mat
	_pointer_dot.visible = false
	add_child(_pointer_dot)


func _update_param_labels() -> void:
	var mapped: float = get_tool_mapped_amount()
	var text: String = ""
	match active_tool:
		"extrude":
			text = "Extrude: %.2fm" % mapped
		"inset":
			text = "Inset: %.3fm" % mapped
		"bevel":
			text = "Bevel: %.3fm" % mapped
		"smooth":
			text = "Smooth: %.2f" % mapped
		"subdivide", "loop_cut":
			text = "Cuts: %d" % int(mapped)
		"curve_draw":
			text = "Tube Radius: %.3fm" % mapped
		"sculpt":
			text = "Sculpt [%s%s] Size: %.2fm • Int: %.0f%%" % [
				sculpt_brush,
				" -" if sculpt_invert else "",
				sculpt_radius,
				sculpt_strength * 100.0,
			]
		_:
			text = "Strength: %.0f%%" % (param_value * 100.0)
	if _param_readout != null:
		_param_readout.text = text
	if _slider_label != null:
		_slider_label.text = text
