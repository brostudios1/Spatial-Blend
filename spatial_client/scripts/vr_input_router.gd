class_name VRInputRouter
extends Node

## SpatialBlend v2 — Conflict-Free Unified VR Input Engine.
##
## Ergonomic VR control scheme without button collisions:
##   - Deterministic Tap (<0.25s) vs Hold (>=0.25s) timing + <=150ms Eyes-Free Flick-and-Release
##   - OpenXR haptic pulses (`trigger_haptic_pulse`) + Left-Handed Swap toggle
##   - Capacitive Touch Tooltips (`ax_touch`, `by_touch`, `trigger_touch`, `primary_touch`)
##   - Two-Hand World Grab / Orbit / Pinch-Scale (haptic tick at 1:1)
##   - Dominant B/Y Tap: Deselect (Clear Selection) | Dominant B/Y Hold: Spawn/Toggle Floating F9 Adjust Window (cancellable)
##   - Support Y/B Tap: Workspace Palette Toggle | Support Y/B Hold or Stick Click: 8-Way Shading Radial
##   - Support X Tap: Isolate Scope In / Out | Support X Hold: Universal Modifier (Clone-Pull / Multi-Select)
##   - Support Stick L/R: Instant Undo/Redo (or Walk Locomotion in 1:1 Architectural Walk Mode)
##   - Support Stick U/D: Live Brush / Selection Sphere / Proportional Radius resize
##   - Support Grip + Wrist-Flick: Spatial Panel Summon
##   - Support Trigger: Axis/Snap Lock during transforms; Wire Slicing in 3D Node Graph
##   - Dominant A Hold-Flick-Release: Spring-Loaded Context Radial Menu (<=0.15s eyes-free flick, >0.15s visual ring)
##   - Dominant Grip: Quasimodal Free Transform / Direct Grab / Drag-to-Slot Reference Binding
##   - Dominant Trigger: Primary UI Click / Tool Apply / Pressure Sculpt / Stroke / Radial Hold-Repeat
##   - Back of Support Hand Diegetic HUD (Mode, Snap, Symmetry X/Y/Z, Scale, MR Passthrough)
##   - Strict Pointer Priority: Radial / Two-Hand Nav > Direct Touch (<0.16m) > UI Panel > 3D Gizmo > Quasimodal Grip / Laser

signal palette_toggle_requested()
signal clear_selection_requested()
signal deep_options_opened(anchor_xform: Transform3D)
signal deep_options_scrubbed(stick: Vector2)
signal deep_options_closed(is_flick: bool, stick: Vector2)
signal scope_toggle_requested()
signal undo_requested()
signal redo_requested()
signal radius_adjusted(delta: float)
signal panel_summon_requested(controller: XRController3D)
signal context_radial_requested(anchor_xform: Transform3D)
signal context_radial_flicked(open_xform: Transform3D, release_xform: Transform3D, stick_peak: Vector2)
signal context_radial_closed(is_flick: bool, stick: Vector2)
signal shading_radial_requested(anchor_xform: Transform3D)
signal shading_radial_flicked(open_xform: Transform3D, release_xform: Transform3D, stick_peak: Vector2)
signal shading_radial_closed(is_flick: bool, stick: Vector2)
signal bone_snap_cycle_requested()
signal wire_slice_toggled(active: bool)
signal passthrough_toggle_requested()
signal two_hand_scale_crossed_one_to_one()
signal walk_locomotion_input(move_vec: Vector2)

# Phase 5 Strict Router Governance Semantic Signals (NO Phase 5 script polls raw Input/buttons!)
signal primary_stroke_started(origin: Vector3, dir: Vector3, pressure: float, mode_name: String)
signal primary_stroke_moved(origin: Vector3, dir: Vector3, pressure: float, mode_name: String)
signal primary_stroke_ended(mode_name: String)
signal secondary_context_triggered(anchor_xform: Transform3D, mode_name: String)
signal radial_puppet_changed(param_name: String, normalized_val: float, mode_name: String)
signal drag_to_slot_dropped(object_id: String, subtarget_bone: String, world_pos: Vector3)
signal scope_toggled()
signal camera_shutter_triggered()
signal swatch_orb_picked(color: Color)

# Unified Conflict-Free Master VR Control Schema (Overnight Batch 4)
signal secondary_radial_requested(anchor_xform: Transform3D)
signal repeat_last_requested()
signal quick_favorites_requested()
signal cursor_snap_requested(aim_origin: Vector3, aim_dir: Vector3)
signal dom_stick_clicked()
signal modal_step_delta(delta: int)

const HOLD_THRESHOLD: float = 0.25
const FLICK_MAX_DURATION: float = 0.15
## Most time one frame may add to a press timer, so a single slow frame can't turn a tap into a hold.
const MAX_PRESS_STEP: float = 0.05
const DIRECT_TOUCH_RADIUS: float = 0.16
const SUMMON_FLICK_SPEED: float = 1.45
const UNDO_REPEAT_DELAY: float = 0.42
const UNDO_REPEAT_RATE: float = 0.16

enum PointerLayer {
	NONE = 0,
	DIRECT_TOUCH = 1,
	UI_PANEL = 2,
	GIZMO_HANDLE = 3,
	MODELING_LASER = 4,
}

var left_ctrl: XRController3D = null
var right_ctrl: XRController3D = null
var xr_camera: XRCamera3D = null

var _active: bool = false
var left_handed: bool = false
var capacitive_tooltips_enabled: bool = true
var walk_mode_enabled: bool = false
var radial_tap_toggle_mode: bool = false
var haptics_enabled: bool = true

# Phase 5 Mode Registry & Semantic Stroke State
var active_interaction_mode: String = "object" # object | edit | texture_paint | weight_paint | sculpt | uv_seam
var _mode_handlers: Dictionary = {}
var _stroke_active: bool = false
var _ui_pointer_blocked: bool = false
var _puppet_param_override: String = ""
var dominant_aim_override_active: bool = false
var dominant_aim_origin: Vector3 = Vector3.ZERO
var dominant_aim_dir: Vector3 = Vector3.FORWARD

# Tap/Hold state machines
var _dom_by_pressed: bool = false
var _dom_by_press_time: float = 0.0
var _dom_by_hold_fired: bool = false
var _dom_by_stick_peak: Vector2 = Vector2.ZERO
var _dom_b_consumed: bool = false

var _sup_shade_pressed: bool = false
var _sup_shade_from_by: bool = false
var _sup_shade_press_time: float = 0.0
var _sup_shade_visual_open: bool = false
var _sup_shade_open_xform: Transform3D = Transform3D.IDENTITY
var _sup_shade_stick_peak: Vector2 = Vector2.ZERO
var _sup_by_consumed_by_chord: bool = false
var _sup_trig_consumed_by_chord: bool = false

var _x_pressed: bool = false
var _x_press_time: float = 0.0
var _x_hold_active: bool = false

var _a_pressed: bool = false
var _a_press_time: float = 0.0
var _a_radial_armed: bool = false
var _a_radial_visual_open: bool = false
var _a_toggle_open: bool = false
var _a_open_xform: Transform3D = Transform3D.IDENTITY
var _a_stick_peak: Vector2 = Vector2.ZERO

var _support_trigger_active: bool = false
var _undo_dir_held: int = 0
var _undo_timer: float = 0.0
var _a_last_tap_ms: int = 0
var _a_secondary_active: bool = false
var _is_secondary_flick_dispatching: bool = false
var _dom_stick_click_pressed: bool = false
var _quick_fav_chord_fired: bool = false
var _cursor_chord_fired: bool = false
var _modal_step_dir: int = 0
var _modal_step_timer: float = 0.0

# Wrist-flick panel summon velocity tracker
var _prev_support_pos: Vector3 = Vector3.ZERO
var _has_prev_support_pos: bool = false
var _summon_cooldown: float = 0.0

# Two-hand 1:1 haptic crossing tracker
var _last_world_scale: float = 1.0

# Capacitive touch tooltip labels (parented to controllers)
var _tooltip_support: Label3D = null
var _tooltip_dominant: Label3D = null

# Back-of-Support-Hand Diegetic HUD
var _diegetic_root: Node3D = null
var _diegetic_label: Label3D = null
var _diegetic_mode: String = "OBJECT"
var _diegetic_snap: bool = false
var _diegetic_sym: String = "OFF"
var _diegetic_scale_label: String = "Diorama"
var _diegetic_passthrough: bool = false


func setup(p_left: XRController3D, p_right: XRController3D, p_cam: XRCamera3D) -> void:
	left_ctrl = p_left
	right_ctrl = p_right
	xr_camera = p_cam
	_build_capacitive_tooltips()
	_build_diegetic_hand_hud()
	_attach_hand_visuals()
	set_active(_active)


func set_active(enabled: bool) -> void:
	if not enabled:
		flush_active_stroke()
		if _support_trigger_active:
			_support_trigger_active = false
			wire_slice_toggled.emit(false)
	_active = enabled
	_stroke_active = false
	_ui_pointer_blocked = false
	_dom_by_pressed = false
	_dom_by_hold_fired = false
	_dom_b_consumed = false
	_sup_shade_pressed = false
	_sup_shade_from_by = false
	_sup_shade_visual_open = false
	_sup_by_consumed_by_chord = false
	_sup_trig_consumed_by_chord = false
	_x_pressed = false
	_x_hold_active = false
	_a_pressed = false
	_a_radial_armed = false
	_a_radial_visual_open = false
	_a_toggle_open = false
	_a_secondary_active = false
	_is_secondary_flick_dispatching = false
	_dom_stick_click_pressed = false
	_quick_fav_chord_fired = false
	_cursor_chord_fired = false
	_support_trigger_active = false
	_undo_dir_held = 0
	_modal_step_dir = 0
	_modal_step_timer = 0.0
	_has_prev_support_pos = false
	_prev_support_pos = Vector3.ZERO
	if _diegetic_root != null:
		_diegetic_root.visible = enabled
	if not enabled:
		if _tooltip_support != null:
			_tooltip_support.visible = false
		if _tooltip_dominant != null:
			_tooltip_dominant.visible = false
	else:
		_attach_hand_visuals()


func flush_active_stroke() -> void:
	if _stroke_active:
		_stroke_active = false
		primary_stroke_ended.emit(active_interaction_mode)


func consume_dominant_b_press() -> void:
	_dom_b_consumed = true
	_dom_by_hold_fired = true


func consume_x_as_modifier() -> void:
	_x_hold_active = true


func is_x_pressed_or_held() -> bool:
	return _x_hold_active or _x_pressed


func notify_radial_closed() -> void:
	_a_toggle_open = false
	_a_radial_visual_open = false
	_a_radial_armed = false
	_a_secondary_active = false
	_sup_shade_visual_open = false


func is_secondary_radial_active() -> bool:
	return _a_secondary_active or _is_secondary_flick_dispatching


func is_secondary_radial_flick_active() -> bool:
	return _is_secondary_flick_dispatching


func on_tracker_removed(tracker_name: StringName) -> void:
	var sup: XRController3D = get_support_ctrl()
	var dom: XRController3D = get_dominant_ctrl()
	if sup != null and sup.tracker == tracker_name:
		_has_prev_support_pos = false
		_prev_support_pos = Vector3.ZERO
		_x_pressed = false
		_x_hold_active = false
		_sup_shade_pressed = false
		_sup_shade_from_by = false
		_sup_shade_visual_open = false
		_sup_by_consumed_by_chord = false
		_sup_trig_consumed_by_chord = false
		_quick_fav_chord_fired = false
		_cursor_chord_fired = false
		_undo_dir_held = 0
		_modal_step_dir = 0
		if _support_trigger_active:
			_support_trigger_active = false
			wire_slice_toggled.emit(false)
	if dom != null and dom.tracker == tracker_name:
		flush_active_stroke()
		_dom_by_pressed = false
		_dom_by_hold_fired = false
		_dom_b_consumed = false
		_a_pressed = false
		_a_radial_armed = false
		_a_radial_visual_open = false
		_a_secondary_active = false
		_is_secondary_flick_dispatching = false
		_dom_stick_click_pressed = false


func _is_ctrl_pose_valid(ctrl: XRController3D) -> bool:
	if ctrl == null or not is_instance_valid(ctrl):
		return false
	if not ctrl.get_has_tracking_data():
		return false
	var xf: Transform3D = ctrl.global_transform
	if not xf.is_finite() or absf(xf.basis.determinant()) < 1e-6:
		return false
	return true


func is_active() -> bool:
	return _active


func get_support_ctrl() -> XRController3D:
	return right_ctrl if left_handed else left_ctrl


func get_dominant_ctrl() -> XRController3D:
	return left_ctrl if left_handed else right_ctrl


func set_left_handed(enabled: bool) -> void:
	left_handed = enabled
	_attach_hand_visuals()


func set_capacitive_tooltips_enabled(enabled: bool) -> void:
	capacitive_tooltips_enabled = enabled
	if not enabled:
		if _tooltip_support != null:
			_tooltip_support.visible = false
		if _tooltip_dominant != null:
			_tooltip_dominant.visible = false


func set_walk_mode(enabled: bool) -> void:
	walk_mode_enabled = enabled
	_diegetic_scale_label = "1:1 Walk" if enabled else "Diorama"
	_refresh_diegetic_text()


## Phase 5 Mode Handler Registry (ensures zero button collisions across all tools).
func register_mode_handler(mode_name: String, handler: Object) -> void:
	_mode_handlers[mode_name] = handler


func set_active_interaction_mode(mode_name: String) -> void:
	if _stroke_active:
		_stroke_active = false
		primary_stroke_ended.emit(active_interaction_mode)
	active_interaction_mode = mode_name
	_diegetic_mode = mode_name.to_upper()
	_refresh_diegetic_text()


func set_ui_pointer_blocked(blocked: bool) -> void:
	_ui_pointer_blocked = blocked


func set_puppet_param_override(param_name: String) -> void:
	_puppet_param_override = param_name


func set_dominant_aim_ray(origin: Vector3, dir: Vector3) -> void:
	dominant_aim_override_active = true
	dominant_aim_origin = origin
	dominant_aim_dir = dir.normalized() if dir.length_squared() > 1e-8 else Vector3.FORWARD


func clear_dominant_aim_ray() -> void:
	dominant_aim_override_active = false


func emit_drag_to_slot(object_id: String, subtarget_bone: String, world_pos: Vector3) -> void:
	trigger_haptic(true, 260.0, 0.55, 0.04)
	drag_to_slot_dropped.emit(object_id, subtarget_bone, world_pos)


func emit_swatch_orb_pick(col: Color) -> void:
	trigger_haptic(true, 210.0, 0.35, 0.025)
	swatch_orb_picked.emit(col)


func update_diegetic_status(mode_name: String, snap_on: bool, sym_text: String, passthrough_on: bool) -> void:
	_diegetic_mode = mode_name.to_upper()
	_diegetic_snap = snap_on
	_diegetic_sym = sym_text
	_diegetic_passthrough = passthrough_on
	_refresh_diegetic_text()


func is_modifier_held() -> bool:
	return _x_hold_active or (_x_pressed and _x_press_time >= HOLD_THRESHOLD)


func is_axis_lock_held() -> bool:
	return _support_trigger_active


func is_both_grips_held() -> bool:
	if left_ctrl == null or right_ctrl == null:
		return false
	return left_ctrl.get_float(&"grip") > 0.65 and right_ctrl.get_float(&"grip") > 0.65


func get_dominant_trigger_pressure() -> float:
	var dom: XRController3D = get_dominant_ctrl()
	if dom == null:
		return 0.0
	return clampf(dom.get_float(&"trigger"), 0.0, 1.0)


func get_dominant_grip_pressure() -> float:
	var dom: XRController3D = get_dominant_ctrl()
	if dom == null:
		return 0.0
	return clampf(dom.get_float(&"grip"), 0.0, 1.0)


func get_support_grip_pressure() -> float:
	var sup: XRController3D = get_support_ctrl()
	if sup == null:
		return 0.0
	return clampf(sup.get_float(&"grip"), 0.0, 1.0)


func get_dominant_stick() -> Vector2:
	var dom: XRController3D = get_dominant_ctrl()
	return dom.get_vector2(&"primary") if dom != null else Vector2.ZERO


func get_support_stick() -> Vector2:
	var sup: XRController3D = get_support_ctrl()
	return sup.get_vector2(&"primary") if sup != null else Vector2.ZERO


func trigger_haptic(is_dominant: bool, freq: float = 160.0, amplitude: float = 0.35, duration: float = 0.03) -> void:
	if not haptics_enabled:
		return
	var ctrl: XRController3D = get_dominant_ctrl() if is_dominant else get_support_ctrl()
	if ctrl == null:
		return
	ctrl.trigger_haptic_pulse(&"haptic", freq, amplitude, duration, 0.0)


func trigger_haptic_both(freq: float = 180.0, amplitude: float = 0.45, duration: float = 0.04) -> void:
	trigger_haptic(true, freq, amplitude, duration)
	trigger_haptic(false, freq, amplitude, duration)


func check_world_scale_haptic(current_scale: float) -> void:
	var crossed: bool = (_last_world_scale < 1.0 and current_scale >= 1.0) or (_last_world_scale > 1.0 and current_scale <= 1.0)
	_last_world_scale = current_scale
	if crossed:
		trigger_haptic_both(220.0, 0.65, 0.05)
		two_hand_scale_crossed_one_to_one.emit()


## Resolve strict pointer priority: Direct Touch (<0.16m) > UI Panel > 3D Gizmo > 3D Modeling Laser.
func resolve_pointer_priority(
	has_direct_touch: bool,
	has_ui_ray_hit: bool,
	has_gizmo_hit: bool,
	has_modeling_hit: bool
) -> int:
	if has_direct_touch:
		return PointerLayer.DIRECT_TOUCH
	if has_ui_ray_hit:
		return PointerLayer.UI_PANEL
	if has_gizmo_hit:
		return PointerLayer.GIZMO_HANDLE
	if has_modeling_hit:
		return PointerLayer.MODELING_LASER
	return PointerLayer.NONE


func is_context_radial_spring_held() -> bool:
	return (not radial_tap_toggle_mode) and (_a_radial_visual_open or _sup_shade_visual_open)


func is_precision_modifier_held() -> bool:
	return _x_hold_active or _x_pressed


func is_shift_modifier_held() -> bool:
	return _support_trigger_active


func is_secondary_radial_modifier_held() -> bool:
	return _support_trigger_active


func set_radial_tap_toggle_mode(enabled: bool) -> void:
	radial_tap_toggle_mode = enabled
	_a_toggle_open = false


func process_frame(
	delta: float,
	is_holding_prop_near_armature: bool = false,
	is_gripping_camera: bool = false,
	is_radial_open: bool = false,
	is_single_shot_active: bool = false
) -> void:
	if not _active:
		return
	var sup: XRController3D = get_support_ctrl()
	var dom: XRController3D = get_dominant_ctrl()
	if sup == null or dom == null:
		return

	_summon_cooldown = maxf(0.0, _summon_cooldown - delta)
	var dom_pose_ok: bool = _is_ctrl_pose_valid(dom)
	var sup_pose_ok: bool = _is_ctrl_pose_valid(sup)

	# 1a. Dominant B/Y button: Tap (<0.25s) = Deselect (Clear Selection),
	#     Hold (>=0.25s) = Spawn/Toggle Floating F9 Adjust Last Op Window (explicit Apply / Cancel / Undo; no flick-commit on release)
	#     When Single-Shot Modal is active, Dom B cancels the modal and MUST NOT fire clear_selection_requested on release!
	var dom_by_now: bool = dom.is_button_pressed(&"by_button")
	if is_single_shot_active:
		if dom_by_now:
			_dom_by_pressed = true
			_dom_by_hold_fired = true
			_dom_b_consumed = true
		else:
			_dom_by_pressed = false
			_dom_by_hold_fired = false
			_dom_b_consumed = false
	elif _dom_b_consumed:
		if not dom_by_now:
			_dom_b_consumed = false
			_dom_by_pressed = false
			_dom_by_hold_fired = false
	elif dom_by_now and not _dom_by_pressed:
		_dom_by_pressed = true
		_dom_by_press_time = 0.0
		_dom_by_hold_fired = false
		_dom_by_stick_peak = Vector2.ZERO
	elif dom_by_now and _dom_by_pressed:
		_dom_by_press_time += delta
		if not _dom_by_hold_fired and _dom_by_press_time >= HOLD_THRESHOLD:
			_dom_by_hold_fired = true
			trigger_haptic(true, 180.0, 0.35, 0.025)
			deep_options_opened.emit(dom.global_transform)
	elif not dom_by_now and _dom_by_pressed:
		_dom_by_pressed = false
		if not _dom_by_hold_fired:
			trigger_haptic(false, 150.0, 0.25, 0.02)
			clear_selection_requested.emit()
		_dom_by_hold_fired = false

	# 2. Support X button & Chords evaluated BEFORE Support B/Y Shading Radial so same-frame chords
	#    (`Sup X + Sup Y` = Quick Favorites, `Sup X + Sup Trig` = 3D Cursor Snap) NEVER leak Scope Toggle or Shading Radial!
	var x_now: bool = sup.is_button_pressed(&"ax_button")
	var sup_by_now: bool = sup.is_button_pressed(&"by_button")
	var sup_stick_click: bool = sup.is_button_pressed(&"primary_click")
	var sup_trig_chord: bool = sup.get_float(&"trigger") > 0.55

	# Edge detection for Support X FIRST so chord suppression below is never overwritten on same-frame press!
	if x_now and not _x_pressed:
		_x_pressed = true
		_x_press_time = 0.0
		_x_hold_active = false
	elif x_now and _x_pressed:
		_x_press_time += delta
		if not _x_hold_active and _x_press_time >= HOLD_THRESHOLD:
			_x_hold_active = true
			trigger_haptic(false, 120.0, 0.22, 0.02)

	if x_now and sup_by_now:
		_x_hold_active = true
		_sup_by_consumed_by_chord = true
		_sup_shade_pressed = false
		_sup_shade_from_by = false
		_sup_shade_visual_open = false
		if not _quick_fav_chord_fired:
			_quick_fav_chord_fired = true
			trigger_haptic(false, 220.0, 0.32, 0.025)
			quick_favorites_requested.emit()
	else:
		_quick_fav_chord_fired = false

	if x_now and sup_trig_chord:
		_x_hold_active = true
		_sup_trig_consumed_by_chord = true
		if not _cursor_chord_fired:
			_cursor_chord_fired = true
			var c_orig: Vector3 = dominant_aim_origin if dominant_aim_override_active else dom.global_position
			var c_dir: Vector3 = dominant_aim_dir if dominant_aim_override_active else (-dom.global_transform.basis.z).normalized()
			trigger_haptic(true, 210.0, 0.30, 0.025)
			cursor_snap_requested.emit(c_orig, c_dir)
	else:
		_cursor_chord_fired = false

	if not x_now and _x_pressed:
		_x_pressed = false
		if not _x_hold_active:
			trigger_haptic(false, 175.0, 0.30, 0.025)
			scope_toggle_requested.emit()
			scope_toggled.emit()
		_x_hold_active = false

	# 1b. Support B/Y Hold OR Support Stick Click (`primary_click`):
	#     - Suppressed while Support X is held or consumed by Sup X + Sup Y chord!
	if not sup_by_now:
		_sup_by_consumed_by_chord = false
	var eff_sup_by: bool = sup_by_now and (not x_now) and (not _sup_by_consumed_by_chord)
	var shade_now: bool = eff_sup_by or sup_stick_click
	if shade_now and not _sup_shade_pressed:
		_sup_shade_pressed = true
		_sup_shade_from_by = eff_sup_by and not sup_stick_click
		_sup_shade_press_time = 0.0
		_sup_shade_visual_open = false
		_sup_shade_open_xform = dom.global_transform
		_sup_shade_stick_peak = Vector2.ZERO
	elif shade_now and _sup_shade_pressed:
		_sup_shade_press_time += minf(delta, MAX_PRESS_STEP)
		var s_ds: Vector2 = get_dominant_stick()
		if s_ds.length() > _sup_shade_stick_peak.length():
			_sup_shade_stick_peak = s_ds
		# Y/B also closes the hand menu on tap, so it gets the longer hold time that X and dominant B/Y use.
		var shade_hold: float = HOLD_THRESHOLD if _sup_shade_from_by else FLICK_MAX_DURATION
		if not _sup_shade_visual_open and _sup_shade_press_time > shade_hold:
			_sup_shade_visual_open = true
			trigger_haptic(true, 170.0, 0.26, 0.02)
			shading_radial_requested.emit(_sup_shade_open_xform)
	elif not shade_now and _sup_shade_pressed:
		_sup_shade_pressed = false
		if _sup_shade_visual_open:
			_sup_shade_visual_open = false
			shading_radial_closed.emit(false, _sup_shade_stick_peak)
		else:
			var disp_m: float = dom.global_position.distance_to(_sup_shade_open_xform.origin) if dom_pose_ok else 0.0
			if disp_m > ContextRadialMenu.RADIAL_DEADZONE_M or _sup_shade_stick_peak.length() >= 0.45:
				shading_radial_flicked.emit(_sup_shade_open_xform, dom.global_transform, _sup_shade_stick_peak)
			elif _sup_shade_from_by:
				trigger_haptic(false, 150.0, 0.25, 0.02)
				palette_toggle_requested.emit()
		_sup_shade_from_by = false

	# 2b. Dominant Stick Click: Cycle / Confirm Modal Axis or Mode Pie
	var dom_stick_click_now: bool = dom.is_button_pressed(&"primary_click")
	if dom_stick_click_now and not _dom_stick_click_pressed:
		_dom_stick_click_pressed = true
		trigger_haptic(true, 200.0, 0.28, 0.02)
		dom_stick_clicked.emit()
	elif not dom_stick_click_now:
		_dom_stick_click_pressed = false

	# 3. Dominant A button:
	#    - If gripping a Camera -> VR Camera Render Shutter
	#    - If holding a prop near an Armature -> Bone Parenting Snap cycle/lock
	#    - Default (Spring-Loaded Hold-Flick-Release):
	#        * Hold > 0.15s -> opens visual ContextRadialMenu ring; executes slice on A release
	#        * Release <= 0.15s with displacement > 0.064m -> Eyes-Free Flick execution (ring never rendered!)
	#    - Accessibility Option (`radial_tap_toggle_mode == true`): tap toggles ring open/closed
	var a_now: bool = dom.is_button_pressed(&"ax_button")
	if a_now and not _a_pressed:
		_a_pressed = true
		_a_press_time = 0.0
		_a_stick_peak = Vector2.ZERO
		_a_radial_armed = false
		if is_gripping_camera:
			trigger_haptic(true, 300.0, 0.65, 0.05)
			camera_shutter_triggered.emit()
		elif is_holding_prop_near_armature:
			trigger_haptic(true, 260.0, 0.50, 0.035)
			bone_snap_cycle_requested.emit()
		elif radial_tap_toggle_mode:
			if _a_toggle_open:
				_a_toggle_open = false
				_a_secondary_active = false
				context_radial_closed.emit(false, Vector2.ZERO)
			else:
				_a_toggle_open = true
				_a_secondary_active = _support_trigger_active
				trigger_haptic(true, 160.0, 0.24, 0.02)
				if _a_secondary_active:
					secondary_radial_requested.emit(dom.global_transform)
				else:
					context_radial_requested.emit(dom.global_transform)
				secondary_context_triggered.emit(dom.global_transform, active_interaction_mode)
		else:
			_a_radial_armed = true
			_a_radial_visual_open = false
			_a_secondary_active = _support_trigger_active
			_a_open_xform = dom.global_transform
	elif a_now and _a_pressed:
		_a_press_time += delta
		var ds: Vector2 = get_dominant_stick()
		if ds.length() > _a_stick_peak.length():
			_a_stick_peak = ds
		if _a_radial_armed and not _a_radial_visual_open and _a_press_time > FLICK_MAX_DURATION:
			_a_radial_visual_open = true
			trigger_haptic(true, 160.0, 0.24, 0.02)
			if _a_secondary_active:
				secondary_radial_requested.emit(_a_open_xform)
			else:
				context_radial_requested.emit(_a_open_xform)
			secondary_context_triggered.emit(_a_open_xform, active_interaction_mode)
	elif not a_now and _a_pressed:
		_a_pressed = false
		if _a_radial_armed:
			_a_radial_armed = false
			if _a_radial_visual_open:
				_a_radial_visual_open = false
				_a_secondary_active = false
				context_radial_closed.emit(false, _a_stick_peak)
			else:
				var a_disp: float = dom.global_position.distance_to(_a_open_xform.origin) if dom_pose_ok else 0.0
				if a_disp <= ContextRadialMenu.RADIAL_DEADZONE_M and _a_stick_peak.length() < 0.45:
					var now_ms: int = Time.get_ticks_msec()
					if _a_last_tap_ms > 0 and (now_ms - _a_last_tap_ms) <= 280:
						_a_last_tap_ms = 0
						trigger_haptic(true, 230.0, 0.34, 0.025)
						repeat_last_requested.emit()
					else:
						_a_last_tap_ms = now_ms
				else:
					_a_last_tap_ms = 0
					# Eyes-Free Flick Mode (duration <= FLICK_MAX_DURATION): keep _a_secondary_active live during dispatch!
					_is_secondary_flick_dispatching = _a_secondary_active
					context_radial_flicked.emit(_a_open_xform, dom.global_transform, _a_stick_peak)
					_is_secondary_flick_dispatching = false
				_a_secondary_active = false

	var radial_open_now: bool = is_radial_open or _a_radial_visual_open or _sup_shade_visual_open or _a_toggle_open

	# 3b. Phase 5 Semantic Primary Stroke Routing (Texture Paint / Weight Paint — analog trigger pressure)
	if active_interaction_mode in ["texture_paint", "weight_paint"]:
		var pressure: float = get_dominant_trigger_pressure()
		var ray_orig: Vector3 = dominant_aim_origin if dominant_aim_override_active else dom.global_position
		var ray_dir: Vector3 = dominant_aim_dir if dominant_aim_override_active else (-dom.global_transform.basis.z).normalized()
		var aim_ok: bool = dom_pose_ok and ray_orig.is_finite() and ray_dir.is_finite() and ray_dir.length_squared() > 1e-8
		if aim_ok and pressure > 0.12 and not _ui_pointer_blocked and not radial_open_now and not is_single_shot_active and not is_both_grips_held():
			if not _stroke_active:
				_stroke_active = true
				primary_stroke_started.emit(ray_orig, ray_dir, pressure, active_interaction_mode)
			else:
				primary_stroke_moved.emit(ray_orig, ray_dir, pressure, active_interaction_mode)
		elif _stroke_active:
			_stroke_active = false
			primary_stroke_ended.emit(active_interaction_mode)

	# 4. Support Trigger: Axis/Snap Lock + Wire Slicing in 3D Node Graph
	var sup_trig_now: bool = sup.get_float(&"trigger") > 0.55
	if not sup_trig_now:
		_sup_trig_consumed_by_chord = false
	if sup_trig_now != _support_trigger_active:
		_support_trigger_active = sup_trig_now
		if not is_single_shot_active and not _sup_trig_consumed_by_chord:
			wire_slice_toggled.emit(sup_trig_now)

	# 5. Support Thumbstick:
	#    - L/R: Instant Undo / Redo (suppressed whenever a radial menu is open!)
	#    - U/D: Live Brush / Selection Sphere / Proportional Radius resize (suppressed while radial open!)
	if radial_open_now:
		_undo_dir_held = 0
		_modal_step_dir = 0
	else:
		var s_stick: Vector2 = get_support_stick()
		var req_dir: int = -1 if s_stick.x < -0.62 else (1 if s_stick.x > 0.62 else 0)
		if req_dir != 0:
			if req_dir != _undo_dir_held:
				_undo_dir_held = req_dir
				_undo_timer = UNDO_REPEAT_DELAY
				trigger_haptic(false, 190.0 if req_dir < 0 else 240.0, 0.30, 0.025)
				if req_dir < 0:
					undo_requested.emit()
				else:
					redo_requested.emit()
			else:
				_undo_timer -= delta
				if _undo_timer <= 0.0:
					_undo_timer = UNDO_REPEAT_RATE
					trigger_haptic(false, 180.0, 0.22, 0.018)
					if req_dir < 0:
						undo_requested.emit()
					else:
						redo_requested.emit()
		else:
			_undo_dir_held = 0

		if absf(s_stick.y) > 0.22:
			radius_adjusted.emit(s_stick.y * delta * 0.45)
		var step_dir: int = 1 if s_stick.y > 0.65 else (-1 if s_stick.y < -0.65 else 0)
		if step_dir != 0:
			if step_dir != _modal_step_dir:
				_modal_step_dir = step_dir
				_modal_step_timer = UNDO_REPEAT_DELAY
				modal_step_delta.emit(step_dir)
			else:
				_modal_step_timer -= delta
				if _modal_step_timer <= 0.0:
					_modal_step_timer = UNDO_REPEAT_RATE
					modal_step_delta.emit(step_dir)
		else:
			_modal_step_dir = 0

	# 6. Support Grip + Wrist-Flick Spatial Panel Summon (strictly guarded against tracking loss & snap-back!)
	if not sup_pose_ok:
		_has_prev_support_pos = false
	else:
		var cur_sup_pos: Vector3 = sup.global_position
		if not _has_prev_support_pos:
			_prev_support_pos = cur_sup_pos
			_has_prev_support_pos = true
		else:
			var disp_sup: float = cur_sup_pos.distance_to(_prev_support_pos)
			if delta > 0.0001 and disp_sup < 0.75 and xr_camera != null and xr_camera.global_transform.is_finite():
				var vel: Vector3 = (cur_sup_pos - _prev_support_pos) / delta
				var to_head_raw: Vector3 = xr_camera.global_position - cur_sup_pos
				if vel.is_finite() and to_head_raw.length_squared() > 1e-6:
					var to_head: Vector3 = to_head_raw.normalized()
					var pull_speed: float = vel.dot(to_head)
					if get_support_grip_pressure() > 0.70 and not is_both_grips_held() and pull_speed >= SUMMON_FLICK_SPEED and _summon_cooldown <= 0.0:
						_summon_cooldown = 0.55
						trigger_haptic(false, 250.0, 0.55, 0.04)
						panel_summon_requested.emit(sup)
			_prev_support_pos = cur_sup_pos

	# 7. Capacitive Touch Tooltips
	_update_capacitive_tooltips(sup, dom)

	# 8. Keep Diegetic Hand HUD gently visible only when looking at back of support hand
	if _diegetic_root != null and xr_camera != null and sup_pose_ok and xr_camera.global_transform.is_finite():
		var back_dir: Vector3 = sup.global_transform.basis.y
		var to_eye_raw: Vector3 = xr_camera.global_position - sup.global_position
		if to_eye_raw.length_squared() > 1e-6:
			_diegetic_root.visible = back_dir.dot(to_eye_raw.normalized()) > 0.25


# ---------------------------------------------------------------------------
# Capacitive Touch Tooltips & Back-of-Hand Diegetic HUD Construction
# ---------------------------------------------------------------------------

func _build_capacitive_tooltips() -> void:
	_tooltip_support = _make_tooltip_label("SupportTooltip")
	_tooltip_dominant = _make_tooltip_label("DominantTooltip")


func _make_tooltip_label(lbl_name: String) -> Label3D:
	var lbl := Label3D.new()
	lbl.name = lbl_name
	lbl.pixel_size = 0.0014
	lbl.font_size = 24
	lbl.outline_size = 6
	lbl.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	lbl.modulate = Color(0.76, 0.96, 1.0, 0.96)
	lbl.position = Vector3(0.0, 0.065, -0.02)
	lbl.visible = false
	return lbl


func _build_diegetic_hand_hud() -> void:
	_diegetic_root = Node3D.new()
	_diegetic_root.name = "DiegeticHandHUD"
	_diegetic_root.position = Vector3(0.0, 0.032, 0.035)
	_diegetic_root.rotation_degrees = Vector3(-68.0, 0.0, 0.0)

	var strip := MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = Vector2(0.115, 0.036)
	strip.mesh = quad
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color(0.05, 0.08, 0.13, 0.84)
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	strip.material_override = mat
	_diegetic_root.add_child(strip)

	_diegetic_label = Label3D.new()
	_diegetic_label.pixel_size = 0.00085
	_diegetic_label.font_size = 22
	_diegetic_label.outline_size = 4
	_diegetic_label.modulate = Color(0.75, 0.95, 1.0)
	_diegetic_label.position = Vector3(0.0, 0.0, 0.002)
	_diegetic_root.add_child(_diegetic_label)
	_refresh_diegetic_text()


func _attach_hand_visuals() -> void:
	var sup: XRController3D = get_support_ctrl()
	var dom: XRController3D = get_dominant_ctrl()
	if sup != null:
		if _tooltip_support.get_parent() != sup:
			if _tooltip_support.get_parent() != null:
				_tooltip_support.get_parent().remove_child(_tooltip_support)
			sup.add_child(_tooltip_support)
		if _diegetic_root.get_parent() != sup:
			if _diegetic_root.get_parent() != null:
				_diegetic_root.get_parent().remove_child(_diegetic_root)
			sup.add_child(_diegetic_root)
	if dom != null and _tooltip_dominant.get_parent() != dom:
		if _tooltip_dominant.get_parent() != null:
			_tooltip_dominant.get_parent().remove_child(_tooltip_dominant)
		dom.add_child(_tooltip_dominant)


func _refresh_diegetic_text() -> void:
	if _diegetic_label == null:
		return
	var snap_s: String = "SNAP" if _diegetic_snap else "FREE"
	var mr_s: String = "MR" if _diegetic_passthrough else "VR"
	_diegetic_label.text = "%s | %s | SYM:%s\n%s | %s" % [_diegetic_mode, snap_s, _diegetic_sym, _diegetic_scale_label, mr_s]


func _update_capacitive_tooltips(sup: XRController3D, dom: XRController3D) -> void:
	if not capacitive_tooltips_enabled:
		return
	if _tooltip_support != null:
		var sup_txt: String = ""
		if sup.is_button_pressed(&"by_touch"):
			sup_txt = "Y/B: Tap Palette / Hold Shading Radial"
		elif sup.is_button_pressed(&"ax_touch"):
			sup_txt = "X: Tap Scope In-Out / Hold Mod"
		elif sup.is_button_pressed(&"primary_touch"):
			sup_txt = "Stick: L/R Undo-Redo | Click Shading"
		elif sup.is_button_pressed(&"trigger_touch"):
			sup_txt = "Trig: Axis Lock / Slice Wire"
		_tooltip_support.text = sup_txt
		_tooltip_support.visible = not sup_txt.is_empty()

	if _tooltip_dominant != null:
		var dom_txt: String = ""
		if dom.is_button_pressed(&"ax_touch"):
			dom_txt = "A: Hold-Flick Context Radial"
		elif dom.is_button_pressed(&"by_touch"):
			dom_txt = "B: Tap Deselect / Hold F9 Adjust Window"
		elif dom.is_button_pressed(&"primary_touch"):
			dom_txt = "Stick: Push-Pull / Twist / Scale"
		elif dom.is_button_pressed(&"trigger_touch"):
			dom_txt = "Trig: Select / Repeat Radial / Apply"
		_tooltip_dominant.text = dom_txt
		_tooltip_dominant.visible = not dom_txt.is_empty()
