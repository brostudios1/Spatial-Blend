class_name SpatialWindowManager
extends Node3D

## SpatialBlend v2 — OpenXR Composition Layer Panel Manager & Progressive Workspaces.
##
## Features:
##   - Renders crisp 2D SubViewport panels via `OpenXRCompositionLayerQuad` in VR
##     (with automatic `MeshInstance3D` + `Area3D` fallback for Desktop & spectator view)
##   - Accurate 3D world-hit UV -> SubViewport mouse coordinate forwarding
##   - Grabbable Top Handle Bar on every panel to detach & pin in world space + 1-tap Re-Dock
##   - Wrist-Flick Summon smoothly zips any distant pinned panel into your hand
##   - Progressive Disclosure Workspaces: Simple Mode -> Layout / Modeling / Sculpt / Shading / GeoNodes / Animation

signal panel_pin_changed(panel_id: String, pinned: bool)
signal workspace_changed(workspace_name: String)

const HANDLE_HEIGHT_M: float = 0.036

class SpatialPanel extends Node3D:
	var panel_id: String = ""
	var title: String = ""
	var size_m: Vector2 = Vector2(0.56, 0.36)
	var viewport_px: Vector2i = Vector2i(1024, 680)
	var sub_viewport: SubViewport = null
	var root_control: Control = null
	var cursor_dot: ColorRect = null
	var xr_quad: Node3D = null
	var mesh_quad: MeshInstance3D = null
	var hit_area: Area3D = null
	var handle_area: Area3D = null
	var handle_mesh: MeshInstance3D = null
	var desktop_frame: PanelContainer = null
	var desktop_content_host: Control = null
	var logical_visible: bool = false
	var owner_peer_id: String = ""
	var _drag_active: bool = false
	var _drag_offset: Vector2 = Vector2.ZERO
	var is_pinned: bool = false
	var is_hand_docked: bool = false
	var dock_controller: XRController3D = null
	var dock_offset: Transform3D = Transform3D.IDENTITY
	var summon_active: bool = false
	var summon_target_ctrl: XRController3D = null
	var summon_t: float = 0.0
	var summon_start_pos: Vector3 = Vector3.ZERO
	var last_cursor_uv: Vector2 = Vector2(0.5, 0.5)
	var last_vp_pos: Vector2 = Vector2.ZERO
	var pointer_down: bool = false

const DESKTOP_EXCLUDED_PANELS: Array[String] = ["workspace_palette", "network_panel"]

var _panels: Dictionary = {} # panel_id -> SpatialPanel
var _is_vr_mode: bool = false
var _active_workspace: String = "Simple"
var _dock_hand: XRController3D = null
var _dock_on_right: bool = false
var _desktop_overlay_layer: CanvasLayer = null
var _local_peer_id: String = ""
var _hidden_peer_ids: Dictionary = {}
var _3d_overlay_active: bool = false


func set_3d_overlay_active(active: bool) -> void:
	if _3d_overlay_active == active:
		return
	_3d_overlay_active = active
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if not is_instance_valid(p):
			continue
		_apply_panel_render_mode(p)


func is_3d_overlay_active() -> bool:
	return _3d_overlay_active


func _process(delta: float) -> void:
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if not is_instance_valid(p):
			continue
		if p.summon_active and p.summon_target_ctrl != null:
			p.summon_t = minf(1.0, p.summon_t + delta * 3.8)
			var ease_t: float = 1.0 - pow(1.0 - p.summon_t, 3.0)
			var dest: Vector3 = p.summon_target_ctrl.global_position - p.summon_target_ctrl.global_transform.basis.z * 0.34 + Vector3(0.0, 0.08, 0.0)
			p.global_position = p.summon_start_pos.lerp(dest, ease_t)
			if p.summon_t >= 1.0:
				p.summon_active = false
				p.is_pinned = true
		elif p.is_hand_docked and not p.is_pinned and p.dock_controller != null:
			p.global_transform = p.dock_controller.global_transform * p.dock_offset


func set_vr_mode(enabled: bool) -> void:
	_is_vr_mode = enabled
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		_apply_panel_render_mode(p)


func set_desktop_overlay_layer(layer: CanvasLayer) -> void:
	_desktop_overlay_layer = layer
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		_apply_panel_render_mode(p)


func set_local_peer_id(peer_id: String) -> void:
	_local_peer_id = peer_id
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if p != null and p.logical_visible and p.owner_peer_id.is_empty():
			p.owner_peer_id = _local_peer_id
		_apply_panel_render_mode(p)


func set_panel_owner(panel_id: String, peer_id: String) -> void:
	var p: SpatialPanel = get_panel(panel_id)
	if p == null:
		return
	p.owner_peer_id = peer_id
	_apply_panel_render_mode(p)


func set_peer_ui_hidden(peer_id: String, hidden: bool) -> void:
	if peer_id.is_empty():
		return
	if hidden:
		_hidden_peer_ids[peer_id] = true
	else:
		_hidden_peer_ids.erase(peer_id)
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if p != null and p.owner_peer_id == peer_id:
			_apply_panel_render_mode(p)


func is_peer_ui_hidden(peer_id: String) -> bool:
	return _hidden_peer_ids.has(peer_id)


func clear_hidden_peers() -> void:
	if _hidden_peer_ids.is_empty():
		return
	_hidden_peer_ids.clear()
	for pid in _panels.keys():
		_apply_panel_render_mode(_panels[pid])


func is_panel_owned_by_local(panel_id: String) -> bool:
	var p: SpatialPanel = get_panel(panel_id)
	if p == null:
		return false
	return p.owner_peer_id.is_empty() or _local_peer_id.is_empty() or p.owner_peer_id == _local_peer_id


func get_open_local_panel_ids() -> Array[String]:
	var out: Array[String] = []
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if p != null and p.logical_visible and is_panel_owned_by_local(p.panel_id) and (not p.is_hand_docked) and not (p.panel_id in DESKTOP_EXCLUDED_PANELS):
			out.append(p.panel_id)
	return out


func is_panel_visible(panel_id: String) -> bool:
	var p: SpatialPanel = get_panel(panel_id)
	return p != null and p.logical_visible


func get_desktop_panel_frame(panel_id: String) -> PanelContainer:
	var p: SpatialPanel = get_panel(panel_id)
	return p.desktop_frame if p != null else null


func close_top_desktop_panel() -> bool:
	if _is_vr_mode or _desktop_overlay_layer == null:
		return false
	var top_pid: String = ""
	var top_idx: int = -1
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if p != null and p.logical_visible and p.desktop_frame != null and p.desktop_frame.visible:
			var idx: int = p.desktop_frame.get_index()
			if idx >= top_idx:
				top_idx = idx
				top_pid = str(pid)
	if top_pid.is_empty():
		return false
	set_panel_visible(top_pid, false)
	return true


func _should_flatten_in_desktop(p: SpatialPanel) -> bool:
	if p == null or _is_vr_mode or _desktop_overlay_layer == null:
		return false
	if p.is_hand_docked or (p.panel_id in DESKTOP_EXCLUDED_PANELS):
		return false
	if not is_panel_owned_by_local(p.panel_id):
		return false
	return true


func set_dock_hand(ctrl: XRController3D, on_right: bool) -> void:
	_dock_hand = ctrl
	_dock_on_right = on_right
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if p.is_hand_docked and not p.is_pinned:
			p.dock_controller = ctrl
			p.dock_offset = _compute_hand_dock_offset(on_right)


func create_panel(
	panel_id: String,
	title: String,
	size_m: Vector2,
	viewport_px: Vector2i,
	hand_docked: bool = false
) -> SpatialPanel:
	if _panels.has(panel_id):
		return _panels[panel_id]

	var p := SpatialPanel.new()
	p.name = "Panel_" + panel_id
	p.panel_id = panel_id
	p.title = title
	p.size_m = size_m
	p.viewport_px = viewport_px
	p.is_hand_docked = hand_docked
	p.is_pinned = not hand_docked
	p.dock_controller = _dock_hand if hand_docked else null
	p.dock_offset = _compute_hand_dock_offset(_dock_on_right)
	add_child(p)

	# SubViewport (Vulkan/VirtualDesktop safe: disable_3d=true, MSAA_DISABLED, crisp 2x virtual override)
	var sv := SubViewport.new()
	sv.name = "VP_" + panel_id
	sv.size = viewport_px
	sv.size_2d_override = Vector2i(maxi(320, viewport_px.x / 2), maxi(200, viewport_px.y / 2))
	sv.size_2d_override_stretch = true
	sv.disable_3d = true
	sv.msaa_2d = Viewport.MSAA_DISABLED
	sv.msaa_3d = Viewport.MSAA_DISABLED
	sv.transparent_bg = true
	sv.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	sv.canvas_item_default_texture_filter = Viewport.DEFAULT_CANVAS_ITEM_TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	sv.gui_embed_subwindows = true
	sv.handle_input_locally = true
	p.add_child(sv)
	p.sub_viewport = sv

	var root_ctrl := PanelContainer.new()
	root_ctrl.set_anchors_preset(Control.PRESET_FULL_RECT)
	root_ctrl.clip_contents = true
	var st := StyleBoxFlat.new()
	st.bg_color = Color(0.06, 0.08, 0.13, 0.94)
	st.border_color = Color(0.28, 0.72, 0.96, 0.80)
	st.set_border_width_all(2)
	st.set_corner_radius_all(10)
	st.content_margin_left = 8
	st.content_margin_right = 8
	st.content_margin_top = 8
	st.content_margin_bottom = 8
	root_ctrl.add_theme_stylebox_override(&"panel", st)
	sv.add_child(root_ctrl)
	p.root_control = root_ctrl

	# Crisp 2D cursor dot on top-layer CanvasLayer (layer=128) so it ALWAYS renders above dropdown menus & overlays!
	var cursor_layer := CanvasLayer.new()
	cursor_layer.name = "VRCursorLayer"
	cursor_layer.layer = 128
	sv.add_child(cursor_layer)
	var cdot := ColorRect.new()
	cdot.name = "VRCursorDot"
	cdot.color = Color(0.24, 0.96, 1.0, 0.95)
	cdot.size = Vector2(10.0, 10.0)
	cdot.mouse_filter = Control.MOUSE_FILTER_IGNORE
	cdot.z_index = 200
	cdot.visible = false
	cursor_layer.add_child(cdot)
	p.cursor_dot = cdot

	# OpenXRCompositionLayerQuad for razor-sharp VR rendering (created only when OpenXR is active)
	_ensure_panel_xr_quad(p)

	# Desktop & Spectator MeshInstance3D fallback (explicit render_priority so floating UI never z-fights!)
	var mi := MeshInstance3D.new()
	mi.name = "FallbackMesh_" + panel_id
	var qm := QuadMesh.new()
	qm.size = size_m
	mi.mesh = qm
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.render_priority = 40 + _panels.size() * 2
	mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
	mat.albedo_texture = sv.get_texture()
	mi.material_override = mat
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	p.add_child(mi)
	p.mesh_quad = mi

	# Panel Hit Area3D (generous volumetric padding for forgiving VR & flatscreen hits!)
	var area := Area3D.new()
	area.name = "HitArea_" + panel_id
	area.collision_layer = 16 # Layer 5 dedicated to UI Panels
	area.collision_mask = 0
	area.set_meta(&"sb_panel_id", panel_id)
	var col := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(size_m.x + 0.024, size_m.y + 0.024, 0.032)
	col.shape = box
	area.add_child(col)
	p.add_child(area)
	p.hit_area = area

	# Top Grabbable Handle Bar (offset cleanly above padded panel hitbox -> zero collider overlap!)
	var h_area := Area3D.new()
	h_area.name = "HandleArea_" + panel_id
	h_area.collision_layer = 16
	h_area.collision_mask = 0
	h_area.position = Vector3(0.0, size_m.y * 0.5 + 0.016 + HANDLE_HEIGHT_M * 0.60, 0.0)
	h_area.set_meta(&"sb_panel_handle_id", panel_id)
	var h_col := CollisionShape3D.new()
	var h_box := BoxShape3D.new()
	h_box.size = Vector3(size_m.x * 0.76, HANDLE_HEIGHT_M + 0.008, 0.036)
	h_col.shape = h_box
	h_area.add_child(h_col)
	p.add_child(h_area)
	p.handle_area = h_area

	var h_mi := MeshInstance3D.new()
	var h_bm := BoxMesh.new()
	h_bm.size = Vector3(size_m.x * 0.64, HANDLE_HEIGHT_M * 0.45, 0.012)
	h_mi.mesh = h_bm
	var h_mat := StandardMaterial3D.new()
	h_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	h_mat.albedo_color = Color(0.28, 0.76, 0.98, 0.88)
	h_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	h_mat.render_priority = 41 + _panels.size() * 2
	h_mi.material_override = h_mat
	h_area.add_child(h_mi)
	p.handle_mesh = h_mi

	_panels[panel_id] = p
	_apply_panel_render_mode(p)
	return p


func get_panel(panel_id: String) -> SpatialPanel:
	return _panels.get(panel_id, null)


func set_panel_visible(panel_id: String, vis: bool) -> void:
	var p: SpatialPanel = get_panel(panel_id)
	if p == null:
		return
	p.logical_visible = vis
	if vis and p.owner_peer_id.is_empty() and not _local_peer_id.is_empty():
		p.owner_peer_id = _local_peer_id
	if not vis:
		var vp: Viewport = get_viewport()
		var fo: Control = vp.gui_get_focus_owner() if vp != null else null
		if fo != null and (
			(p.root_control != null and (fo == p.root_control or p.root_control.is_ancestor_of(fo)))
			or (p.desktop_frame != null and (fo == p.desktop_frame or p.desktop_frame.is_ancestor_of(fo)))
		):
			fo.release_focus()
	_apply_panel_render_mode(p)


func resize_panel(panel_id: String, new_size_m: Vector2, new_viewport_px: Vector2i = Vector2i.ZERO) -> bool:
	var p: SpatialPanel = get_panel(panel_id)
	if p == null:
		return false
	var clamped_m := Vector2(clampf(new_size_m.x, 0.36, 1.45), clampf(new_size_m.y, 0.22, 0.85))
	p.size_m = clamped_m
	if new_viewport_px.x > 0 and new_viewport_px.y > 0:
		p.viewport_px = Vector2i(clampi(new_viewport_px.x, 640, 2200), clampi(new_viewport_px.y, 320, 1280))
	if p.sub_viewport != null:
		p.sub_viewport.size = p.viewport_px
		p.sub_viewport.size_2d_override = Vector2i(maxi(320, p.viewport_px.x / 2), maxi(200, p.viewport_px.y / 2))
	if p.mesh_quad != null and p.mesh_quad.mesh is QuadMesh:
		(p.mesh_quad.mesh as QuadMesh).size = clamped_m
	if p.xr_quad != null:
		p.xr_quad.set(&"quad_size", clamped_m)
	if p.hit_area != null:
		for ch in p.hit_area.get_children():
			if ch is CollisionShape3D and (ch as CollisionShape3D).shape is BoxShape3D:
				((ch as CollisionShape3D).shape as BoxShape3D).size = Vector3(clamped_m.x + 0.024, clamped_m.y + 0.024, 0.032)
	if p.handle_area != null:
		p.handle_area.position = Vector3(0.0, clamped_m.y * 0.5 + 0.016 + HANDLE_HEIGHT_M * 0.60, 0.0)
		for ch in p.handle_area.get_children():
			if ch is CollisionShape3D and (ch as CollisionShape3D).shape is BoxShape3D:
				((ch as CollisionShape3D).shape as BoxShape3D).size = Vector3(clamped_m.x * 0.76, HANDLE_HEIGHT_M + 0.008, 0.036)
	if p.handle_mesh != null and p.handle_mesh.mesh is BoxMesh:
		(p.handle_mesh.mesh as BoxMesh).size = Vector3(clamped_m.x * 0.72, HANDLE_HEIGHT_M, 0.012)
	if p.desktop_frame != null:
		var desk_w: float = clampf(float(p.viewport_px.x) * 0.52, 420.0, 1120.0)
		var desk_h: float = clampf(float(p.viewport_px.y) * 0.54 + 34.0, 220.0, 620.0)
		p.desktop_frame.size = Vector2(desk_w, desk_h)
		p.desktop_frame.custom_minimum_size = Vector2(minf(desk_w, 420.0), minf(desk_h, 220.0))
		_clamp_desktop_frame_position(p.desktop_frame)
	return true


func pin_panel_in_world(panel_id: String, world_xform: Transform3D) -> void:
	var p: SpatialPanel = get_panel(panel_id)
	if p == null:
		return
	p.is_pinned = true
	p.is_hand_docked = false
	p.global_transform = world_xform
	panel_pin_changed.emit(panel_id, true)


func redock_panel_to_hand(panel_id: String) -> void:
	var p: SpatialPanel = get_panel(panel_id)
	if p == null:
		return
	p.is_pinned = false
	p.is_hand_docked = true
	p.dock_controller = _dock_hand
	p.dock_offset = _compute_hand_dock_offset(_dock_on_right)
	panel_pin_changed.emit(panel_id, false)


## Wrist-Flick Summon: smoothly zips the aimed pinned panel to the controller.
func summon_panel_along_ray(controller: XRController3D) -> String:
	if controller == null:
		return ""
	var ray_orig: Vector3 = controller.global_position
	var ray_dir: Vector3 = -controller.global_transform.basis.z.normalized()
	var best_id: String = ""
	var best_dot: float = 0.78 # within ~38 degree cone

	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if not p.visible or not p.is_pinned:
			continue
		var to_p: Vector3 = (p.global_position - ray_orig)
		var dist: float = to_p.length()
		if dist < 0.35 or dist > 12.0:
			continue
		var d: float = to_p.normalized().dot(ray_dir)
		if d > best_dot:
			best_dot = d
			best_id = pid

	if not best_id.is_empty():
		var target: SpatialPanel = _panels[best_id]
		target.summon_active = true
		target.summon_target_ctrl = controller
		target.summon_t = 0.0
		target.summon_start_pos = target.global_position
	return best_id


## Hide all panel 2D hover cursor dots when pointer moves off UI panels.
func hide_all_cursors() -> void:
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if is_instance_valid(p) and p.cursor_dot != null:
			p.cursor_dot.visible = false


## Clear any held pointer/summon state across all spatial panels (called during VR <-> Desktop switches).
func reset_all_pointers() -> void:
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if not is_instance_valid(p):
			continue
		p.pointer_down = false
		p.summon_active = false
		if p.cursor_dot != null:
			p.cursor_dot.visible = false


## Forward a 3D world hit point on a panel accurately into its SubViewport as mouse events.
func forward_pointer_event(panel_id: String, world_hit: Vector3, pressed: bool, just_pressed: bool, just_released: bool) -> bool:
	var p: SpatialPanel = get_panel(panel_id)
	if p == null or not p.visible or p.sub_viewport == null:
		return false

	var local_hit: Vector3 = p.to_local(world_hit)
	var u: float = clampf((local_hit.x / p.size_m.x) + 0.5, 0.0, 1.0)
	var v: float = clampf(0.5 - (local_hit.y / p.size_m.y), 0.0, 1.0)
	p.last_cursor_uv = Vector2(u, v)

	if p.cursor_dot != null:
		var ui_sz: Vector2 = Vector2(p.sub_viewport.size_2d_override)
		p.cursor_dot.position = Vector2(u * ui_sz.x - 5.0, v * ui_sz.y - 5.0)
		p.cursor_dot.color = Color(1.0, 0.88, 0.22, 1.0) if pressed else Color(0.24, 0.96, 1.0, 0.95)
		p.cursor_dot.visible = true

	# SubViewport.push_input expects coordinates in physical SubViewport.size pixels!
	var vp_pos := Vector2(u * float(p.sub_viewport.size.x), v * float(p.sub_viewport.size.y))
	var rel_delta: Vector2 = vp_pos - p.last_vp_pos
	p.last_vp_pos = vp_pos

	var motion := InputEventMouseMotion.new()
	motion.position = vp_pos
	motion.global_position = vp_pos
	motion.relative = rel_delta
	motion.button_mask = MOUSE_BUTTON_MASK_LEFT if pressed else 0
	p.sub_viewport.push_input(motion)

	if just_pressed:
		p.pointer_down = true
		var down := InputEventMouseButton.new()
		down.position = vp_pos
		down.global_position = vp_pos
		down.button_index = MOUSE_BUTTON_LEFT
		down.pressed = true
		down.button_mask = MOUSE_BUTTON_MASK_LEFT
		p.sub_viewport.push_input(down)
	elif just_released or (p.pointer_down and not pressed):
		p.pointer_down = false
		var up := InputEventMouseButton.new()
		up.position = vp_pos
		up.global_position = vp_pos
		up.button_index = MOUSE_BUTTON_LEFT
		up.pressed = false
		p.sub_viewport.push_input(up)

	return true


## Check Direct Touch (<0.16m) against all visible panels (Pointer Priority #1).
func find_direct_touch_panel(finger_world_pos: Vector3, max_dist: float = 0.16) -> Dictionary:
	for pid in _panels.keys():
		var p: SpatialPanel = _panels[pid]
		if not p.visible:
			continue
		var lp: Vector3 = p.to_local(finger_world_pos)
		if absf(lp.z) <= max_dist and absf(lp.x) <= p.size_m.x * 0.52 and absf(lp.y) <= p.size_m.y * 0.52:
			return {"panel_id": pid, "world_hit": p.to_global(Vector3(lp.x, lp.y, 0.0)), "distance": absf(lp.z)}
	return {}


## Ergonomic Cockpit Auto-Arrange: positions all currently visible floating panels
## (`outliner`, `uv_editor`, `properties`, `render_lookdev`, `file_menu`) in a clean non-overlapping
## curved arc around the DioramaTurntable at comfortable chest/reading distance.
func arrange_cockpit_arc(anchor_transform: Transform3D) -> Array[String]:
	var cockpit_order: Array[String] = ["outliner", "uv_editor", "properties", "render_lookdev", "file_menu"]
	var visible_panels: Array[SpatialPanel] = []
	for pid in cockpit_order:
		var p: SpatialPanel = get_panel(pid)
		if p != null and p.visible:
			visible_panels.append(p)
	if visible_panels.is_empty():
		return []

	var fwd: Vector3 = -anchor_transform.basis.z
	fwd.y = 0.0
	if fwd.length_squared() < 0.0001:
		fwd = Vector3(0.0, 0.0, -1.0)
	fwd = fwd.normalized()
	var right: Vector3 = fwd.cross(Vector3.UP).normalized()
	var base_pos: Vector3 = anchor_transform.origin
	var chest_y: float = maxf(0.92, base_pos.y - 0.14)
	var arc_radius: float = 1.24

	# Compute angular placement around the center turntable so panels NEVER overlap
	# and leave the central diorama sightline clear whenever <= 2 panels are open!
	var n: int = visible_panels.size()
	var angles_deg: Array[float] = []
	if n == 1:
		angles_deg = [30.0]
	elif n == 2:
		angles_deg = [-34.0, 34.0]
	else:
		# Calculate minimum safe angular stride from max panel width + 0.12m margin
		var max_w: float = 0.54
		for vp in visible_panels:
			max_w = maxf(max_w, vp.size_m.x)
		var min_step_deg: float = rad_to_deg(atan2(max_w + 0.12, arc_radius))
		var total_span: float = min_step_deg * float(n - 1)
		var start_deg: float = -total_span * 0.5
		for i in range(n):
			angles_deg.append(start_deg + min_step_deg * float(i))

	var arranged_ids: Array[String] = []
	for i in range(n):
		var p: SpatialPanel = visible_panels[i]
		var rad: float = deg_to_rad(angles_deg[i])
		var dir_xz: Vector3 = (fwd * cos(rad) + right * sin(rad)).normalized()
		var pos := Vector3(base_pos.x + dir_xz.x * arc_radius, chest_y + 0.03 * absf(sin(rad)), base_pos.z + dir_xz.z * arc_radius)
		_place_floating(p.panel_id, pos, base_pos)
		arranged_ids.append(p.panel_id)
	return arranged_ids


## Progressive Disclosure Workspace Switcher: arranges panels around the user in a cockpit arc.
func apply_workspace_layout(workspace_name: String, anchor_transform: Transform3D) -> void:
	_active_workspace = workspace_name

	# Hide optional secondary panels first; then reveal workspace-relevant panels
	for opt_id in ["outliner", "properties", "uv_editor", "render_lookdev", "file_menu"]:
		set_panel_visible(opt_id, false)

	match workspace_name:
		"Simple":
			pass
		"Layout":
			set_panel_visible("outliner", true)
			set_panel_visible("properties", true)
		"Modeling":
			set_panel_visible("properties", true)
		"Sculpt & Draw":
			set_panel_visible("properties", true)
		"Shading":
			set_panel_visible("properties", true)
			set_panel_visible("render_lookdev", true)
		"GeoNodes":
			set_panel_visible("outliner", true)
		"Animation":
			set_panel_visible("outliner", true)
			set_panel_visible("properties", true)

	arrange_cockpit_arc(anchor_transform)
	workspace_changed.emit(workspace_name)


func _place_floating(panel_id: String, pos: Vector3, look_at_origin: Vector3) -> void:
	var p: SpatialPanel = get_panel(panel_id)
	if p == null:
		return
	p.is_pinned = true
	p.is_hand_docked = false
	p.global_position = pos
	var look_target := Vector3(look_at_origin.x, pos.y, look_at_origin.z)
	if pos.distance_to(look_target) > 0.05:
		p.look_at(look_target, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
	set_panel_visible(panel_id, true)


func _clamp_desktop_frame_position(frame: PanelContainer) -> void:
	if frame == null or _desktop_overlay_layer == null:
		return
	var vp: Viewport = _desktop_overlay_layer.get_viewport()
	var vp_sz: Vector2 = vp.get_visible_rect().size if vp != null else Vector2(1440.0, 900.0)
	if vp_sz.x < 320.0 or vp_sz.y < 240.0:
		vp_sz = Vector2(1440.0, 900.0)
	var max_w: float = maxf(280.0, vp_sz.x - 32.0)
	var max_h: float = maxf(180.0, vp_sz.y - 76.0)
	frame.custom_minimum_size = Vector2(minf(frame.custom_minimum_size.x, max_w), minf(frame.custom_minimum_size.y, max_h))
	if frame.size.x > max_w or frame.size.y > max_h:
		frame.size = Vector2(minf(frame.size.x, max_w), minf(frame.size.y, max_h))
	var max_x: float = maxf(16.0, vp_sz.x - frame.size.x - 16.0)
	var max_y: float = maxf(58.0, vp_sz.y - frame.size.y - 16.0)
	frame.position = Vector2(
		clampf(frame.position.x, 16.0, max_x),
		clampf(frame.position.y, 58.0, max_y)
	)


func _ensure_desktop_frame(p: SpatialPanel) -> void:
	if p == null or _desktop_overlay_layer == null or p.desktop_frame != null:
		return
	var min_h: float = 240.0 if p.panel_id == "virtual_keyboard" else 360.0
	var win_w: float = clampf(float(p.viewport_px.x) * 0.5, 420.0, 680.0)
	var win_h: float = clampf(float(p.viewport_px.y) * 0.5, min_h, 620.0) + 34.0
	var stagger_idx: int = maxi(0, _desktop_overlay_layer.get_child_count()) % 6

	var frame := PanelContainer.new()
	frame.name = "DesktopPanel_" + p.panel_id
	frame.size = Vector2(win_w, win_h)
	frame.custom_minimum_size = Vector2(win_w, win_h)
	frame.position = Vector2(400.0 + float(stagger_idx) * 34.0, 64.0 + float(stagger_idx) * 28.0)
	frame.mouse_filter = Control.MOUSE_FILTER_STOP
	frame.visible = false
	var f_st := StyleBoxFlat.new()
	f_st.bg_color = Color(0.05, 0.07, 0.12, 0.96)
	f_st.border_color = Color(0.28, 0.78, 1.0, 0.92)
	f_st.set_border_width_all(2)
	f_st.set_corner_radius_all(8)
	f_st.content_margin_left = 4
	f_st.content_margin_right = 4
	f_st.content_margin_top = 4
	f_st.content_margin_bottom = 4
	frame.add_theme_stylebox_override(&"panel", f_st)
	frame.gui_input.connect(func(ev: InputEvent) -> void:
		if ev is InputEventMouseButton and (ev as InputEventMouseButton).pressed:
			frame.move_to_front()
			frame.accept_event()
	)
	_desktop_overlay_layer.add_child(frame)

	var vbox := VBoxContainer.new()
	vbox.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	vbox.add_theme_constant_override(&"separation", 4)
	vbox.mouse_filter = Control.MOUSE_FILTER_STOP
	frame.add_child(vbox)

	var hdr := PanelContainer.new()
	hdr.custom_minimum_size = Vector2(0, 30)
	hdr.mouse_filter = Control.MOUSE_FILTER_STOP
	var hdr_st := StyleBoxFlat.new()
	hdr_st.bg_color = Color(0.10, 0.16, 0.25, 0.98)
	hdr_st.set_corner_radius_all(6)
	hdr_st.content_margin_left = 10
	hdr_st.content_margin_right = 6
	hdr_st.content_margin_top = 2
	hdr_st.content_margin_bottom = 2
	hdr.add_theme_stylebox_override(&"panel", hdr_st)
	hdr.gui_input.connect(func(ev: InputEvent) -> void:
		if ev is InputEventMouseButton:
			var bev: InputEventMouseButton = ev
			if bev.button_index == MOUSE_BUTTON_LEFT:
				frame.move_to_front()
				p._drag_active = bev.pressed
				if bev.pressed:
					p._drag_offset = frame.get_global_mouse_position() - frame.position
				hdr.accept_event()
		elif ev is InputEventMouseMotion and p._drag_active:
			frame.position = frame.get_global_mouse_position() - p._drag_offset
			_clamp_desktop_frame_position(frame)
			hdr.accept_event()
	)
	vbox.add_child(hdr)

	var hrow := HBoxContainer.new()
	hrow.add_theme_constant_override(&"separation", 6)
	hdr.add_child(hrow)

	var title_lbl := Label.new()
	title_lbl.text = p.title if not p.title.is_empty() else p.panel_id
	title_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title_lbl.clip_text = true
	title_lbl.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	title_lbl.add_theme_font_size_override(&"font_size", 12)
	title_lbl.add_theme_color_override(&"font_color", Color(0.45, 0.90, 1.0))
	hrow.add_child(title_lbl)

	var close_btn := Button.new()
	close_btn.name = "DesktopPanelCloseBtn_" + p.panel_id
	close_btn.text = "X"
	close_btn.tooltip_text = "Close %s (Esc)" % title_lbl.text
	close_btn.custom_minimum_size = Vector2(28, 24)
	close_btn.add_theme_font_size_override(&"font_size", 12)
	var x_norm := StyleBoxFlat.new()
	x_norm.bg_color = Color(0.54, 0.14, 0.18, 0.96)
	x_norm.border_color = Color(1.0, 0.42, 0.46, 0.92)
	x_norm.set_border_width_all(1)
	x_norm.set_corner_radius_all(4)
	close_btn.add_theme_stylebox_override(&"normal", x_norm)
	close_btn.pressed.connect(func() -> void: set_panel_visible(p.panel_id, false))
	hrow.add_child(close_btn)

	var host := Control.new()
	host.name = "DesktopPanelContent_" + p.panel_id
	host.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	host.size_flags_vertical = Control.SIZE_EXPAND_FILL
	host.clip_contents = true
	host.mouse_filter = Control.MOUSE_FILTER_STOP
	vbox.add_child(host)

	p.desktop_frame = frame
	p.desktop_content_host = host
	_clamp_desktop_frame_position(frame)


func _reparent_panel_content(p: SpatialPanel, target_parent: Node, is_desktop_flattened: bool = false) -> void:
	if p == null or p.root_control == null or target_parent == null:
		return
	if p.root_control.get_parent() != target_parent:
		if p.root_control.get_parent() != null:
			p.root_control.get_parent().remove_child(p.root_control)
		target_parent.add_child(p.root_control)
	p.root_control.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	p.root_control.mouse_filter = Control.MOUSE_FILTER_STOP
	var inner_hdr: Node = p.root_control.find_child("InnerHeader", true, false)
	if inner_hdr is CanvasItem:
		(inner_hdr as CanvasItem).visible = not is_desktop_flattened


func _ensure_panel_xr_quad(p: SpatialPanel) -> void:
	if p == null or p.xr_quad != null or p.sub_viewport == null or not p.is_inside_tree():
		return
	var xr_iface: XRInterface = XRServer.primary_interface
	if xr_iface == null or not xr_iface.is_initialized() or not ClassDB.class_exists(&"OpenXRCompositionLayerQuad"):
		return
	var q_obj: Object = ClassDB.instantiate(&"OpenXRCompositionLayerQuad")
	if q_obj is Node3D:
		var qn: Node3D = q_obj
		qn.name = "XRQuad_" + p.panel_id
		p.add_child(qn)
		p.xr_quad = qn
		qn.set(&"layer_viewport", p.sub_viewport)
		qn.set(&"quad_size", p.size_m)
		qn.set(&"alpha_blend", true)
		qn.set(&"enable_hole_punch", true)
		qn.set(&"sort_order", -2)


func _set_3d_panel_state(p: SpatialPanel, vis_3d: bool) -> void:
	p.visible = vis_3d
	if vis_3d and _is_vr_mode:
		_ensure_panel_xr_quad(p)
	if p.xr_quad != null:
		p.xr_quad.visible = vis_3d and _is_vr_mode and (not _3d_overlay_active)
	if p.mesh_quad != null:
		p.mesh_quad.visible = vis_3d and (_3d_overlay_active or not _is_vr_mode or p.xr_quad == null)
	if p.hit_area != null:
		p.hit_area.collision_layer = 16 if vis_3d else 0
		p.hit_area.monitorable = vis_3d
		p.hit_area.monitoring = vis_3d
		for ch in p.hit_area.get_children():
			if ch is CollisionShape3D:
				(ch as CollisionShape3D).disabled = not vis_3d
	if p.handle_area != null:
		p.handle_area.collision_layer = 16 if vis_3d else 0
		p.handle_area.monitorable = vis_3d
		p.handle_area.monitoring = vis_3d
		for ch in p.handle_area.get_children():
			if ch is CollisionShape3D:
				(ch as CollisionShape3D).disabled = not vis_3d


func _apply_panel_render_mode(p: SpatialPanel) -> void:
	if p == null:
		return
	var peer_hidden: bool = (not p.owner_peer_id.is_empty()) and (p.owner_peer_id != _local_peer_id) and _hidden_peer_ids.has(p.owner_peer_id)
	var eff_vis: bool = p.logical_visible and (not peer_hidden)
	if _should_flatten_in_desktop(p):
		_set_3d_panel_state(p, false)
		if eff_vis:
			_ensure_desktop_frame(p)
			_reparent_panel_content(p, p.desktop_content_host, true)
			if p.desktop_frame != null:
				_clamp_desktop_frame_position(p.desktop_frame)
				p.desktop_frame.visible = true
				p.desktop_frame.move_to_front()
		else:
			p._drag_active = false
			if p.desktop_frame != null:
				p.desktop_frame.visible = false
			_reparent_panel_content(p, p.sub_viewport, false)
	else:
		p._drag_active = false
		if p.desktop_frame != null:
			p.desktop_frame.visible = false
		_reparent_panel_content(p, p.sub_viewport, false)
		_set_3d_panel_state(p, eff_vis)


## Non-dominant palm/wrist context dock tilted 36° toward the user (ergonomic sweet spot: 30–45°).
func _compute_hand_dock_offset(on_right: bool) -> Transform3D:
	var x_off: float = -0.17 if on_right else 0.17
	var basis := Basis.from_euler(Vector3(deg_to_rad(-36.0), deg_to_rad(-18.0 if on_right else 18.0), 0.0))
	return Transform3D(basis, Vector3(x_off, 0.14, -0.11))


## Bring a floating panel cleanly to the top of the render priority stack without z-fighting.
func bring_panel_to_front(panel_id: String) -> void:
	var p: SpatialPanel = get_panel(panel_id)
	if p == null:
		return
	var max_rp: int = 40
	for pid in _panels.keys():
		var op: SpatialPanel = _panels[pid]
		if op != null and op.mesh_quad != null and op.mesh_quad.material_override is StandardMaterial3D:
			max_rp = maxi(max_rp, (op.mesh_quad.material_override as StandardMaterial3D).render_priority)
	var next_rp: int = mini(104, max_rp + 2)
	if p.mesh_quad != null and p.mesh_quad.material_override is StandardMaterial3D:
		(p.mesh_quad.material_override as StandardMaterial3D).render_priority = next_rp
	if p.handle_mesh != null and p.handle_mesh.material_override is StandardMaterial3D:
		(p.handle_mesh.material_override as StandardMaterial3D).render_priority = next_rp + 1
	for pid in _panels.keys():
		var op: SpatialPanel = _panels[pid]
		if op == null or op == p or op.xr_quad == null:
			continue
		op.xr_quad.set(&"sort_order", -2)
	if p.xr_quad != null:
		p.xr_quad.set(&"sort_order", -1)
