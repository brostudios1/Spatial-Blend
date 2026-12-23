class_name UIRenderLookDevPanel
extends Node3D

## SpatialBlend v2 — Phase 5.5 World Environment (HDRI/Nishita), Blender 5.3 Compositor
## & Non-Blocking Subprocess Render Queue + Pinnable High-Res Render Result Quad.
##
## Strictly Router-Governed (ZERO raw Input/button polling!):
##   - Listens to `vr_input_router.camera_shutter_triggered` for VR Camera Shutter
##   - Decodes incoming `SBTX` (`RENDER_RESULT` PNG & `HDRI_PREVIEW` RAW_RGBA8) asynchronously
##     on a worker `Thread` + `call_deferred` so VR headset frame pacing never drops!

signal command_requested(op: String, object_id: String, params: Dictionary)
signal status_toast(message: String, color: Color)
signal keyboard_requested(purpose: String, prompt: String, initial_text: String)

const SBTX_HEADER_SIZE: int = 32
const SBTX_MAX_DIM: int = 8192
const SBTX_FLAG_RENDER_RESULT: int = 0x04
const SBTX_FLAG_HDRI_PREVIEW: int = 0x08
const SBTX_ENC_RAW_RGBA8: int = 0
const SBTX_ENC_PNG: int = 1

var _window_mgr: SpatialWindowManager = null
var _world_env: WorldEnvironment = null
var _router: VRInputRouter = null
var _panel_id: String = "render_lookdev"

# Render settings state
var _engine: String = "BLENDER_EEVEE"
var _res_w: int = 1280
var _res_h: int = 720
var _samples: int = 32
var _transparent_bg: bool = false
var _last_render_path: String = ""

# World & Compositor UI widgets
var _hdri_path_edit: LineEdit = null
var _render_status_lbl: Label = null
var _render_bar: ProgressBar = null

# Pinnable High-Res VR Render Result Quad + Desktop Flattened Window
var _result_quad_root: Node3D = null
var _result_quad_mesh: MeshInstance3D = null
var _result_quad_label: Label3D = null
var _result_hide_area: Area3D = null
var _last_render_image: Image = null
var _last_render_texture: ImageTexture = null
var _is_vr_mode: bool = false
var _result_visible: bool = false
var _desktop_overlay_layer: CanvasLayer = null
var _desktop_result_win: PanelContainer = null
var _desktop_result_title: Label = null
var _desktop_result_tex_rect: TextureRect = null
var _desktop_result_footer: Label = null
var _desktop_result_dragging: bool = false
var _desktop_result_drag_offset: Vector2 = Vector2.ZERO
var _local_peer_id: String = ""
var _result_owner_peer_id: String = ""
var _pending_sbtx_render_owner: String = ""
var _hidden_peer_ids: Dictionary = {}

# Async SBTX Decode Worker (zero dropped frames!)
var _mutex: Mutex = Mutex.new()
var _queue: Array[PackedByteArray] = []
var _thread: Thread = null
var _last_decoded_png_bytes: int = 0
var _last_decoded_png_msec: int = 0
var _running: bool = false


func _exit_tree() -> void:
	_running = false
	if _thread != null and _thread.is_started():
		_thread.wait_to_finish()


func setup(window_mgr: SpatialWindowManager, world_env: WorldEnvironment, router: VRInputRouter) -> void:
	_window_mgr = window_mgr
	_world_env = world_env
	_router = router
	var panel: SpatialWindowManager.SpatialPanel = _window_mgr.create_panel(
		_panel_id,
		"Look-Dev & Render Queue",
		Vector2(0.56, 0.58),
		Vector2i(1160, 1220),
		false
	)
	_build_ui(panel.root_control)
	_build_result_quad_3d()
	_window_mgr.set_panel_visible(_panel_id, false)

	if _router != null:
		_router.camera_shutter_triggered.connect(trigger_render_shutter)


func set_desktop_overlay_layer(layer: CanvasLayer) -> void:
	_desktop_overlay_layer = layer
	set_result_quad_visible(_result_visible)


func set_vr_mode(enabled: bool) -> void:
	_is_vr_mode = enabled
	set_result_quad_visible(_result_visible)


func set_local_peer_id(peer_id: String) -> void:
	_local_peer_id = peer_id
	if _result_visible and _result_owner_peer_id.is_empty() and not _local_peer_id.is_empty():
		_result_owner_peer_id = _local_peer_id
	set_result_quad_visible(_result_visible)


func set_pending_render_owner(peer_id: String) -> void:
	_pending_sbtx_render_owner = peer_id


func set_peer_ui_hidden(peer_id: String, hidden: bool) -> void:
	if peer_id.is_empty():
		return
	if hidden:
		_hidden_peer_ids[peer_id] = true
	else:
		_hidden_peer_ids.erase(peer_id)
	set_result_quad_visible(_result_visible)


func is_peer_ui_hidden(peer_id: String) -> bool:
	return _hidden_peer_ids.has(peer_id)


func clear_hidden_peers() -> void:
	if _hidden_peer_ids.is_empty():
		return
	_hidden_peer_ids.clear()
	set_result_quad_visible(_result_visible)


func get_result_owner_peer_id() -> String:
	return _result_owner_peer_id


func is_result_owned_by_local() -> bool:
	return _result_owner_peer_id.is_empty() or _local_peer_id.is_empty() or _result_owner_peer_id == _local_peer_id


func is_result_visible() -> bool:
	return _result_visible


func get_desktop_result_window() -> PanelContainer:
	return _desktop_result_win


func toggle_visible(anchor_xform: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p: SpatialWindowManager.SpatialPanel = _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	var show_now: bool = not _window_mgr.is_panel_visible(_panel_id)
	if show_now:
		var fwd: Vector3 = -anchor_xform.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = anchor_xform.origin + fwd * 0.96 + Vector3(0.0, 0.05, 0.0)
		p.look_at(anchor_xform.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
	_window_mgr.set_panel_visible(_panel_id, show_now)


func trigger_render_shutter() -> void:
	command_requested.emit("render_queue_start", "", {
		"engine": _engine,
		"width": _res_w,
		"height": _res_h,
		"samples": _samples,
		"transparent_bg": _transparent_bg,
	})
	status_toast.emit("Render Shutter Fired (%s %dx%d)..." % [_engine, _res_w, _res_h], Color(0.38, 0.90, 1.0))


func apply_render_progress(prog: Dictionary) -> void:
	var st: String = str(prog.get("status", ""))
	var pval: float = clampf(float(prog.get("progress", 0.0)) * 100.0, 0.0, 100.0)
	if prog.has("path"):
		_last_render_path = str(prog.get("path", ""))
	if _render_status_lbl != null:
		_render_status_lbl.text = st
	if _render_bar != null:
		_render_bar.value = pval


## Mirror Blender World Environment state (Solid / Nishita Physical Sky) directly into Godot WorldEnvironment!
func apply_world_state(wdata: Dictionary) -> void:
	if _world_env == null or _world_env.environment == null:
		return
	var mode: String = str(wdata.get("mode", "SOLID")).to_upper()
	var env: Environment = _world_env.environment
	var w_str: float = float(wdata.get("strength", 1.0))
	env.ambient_light_energy = clampf((w_str if is_finite(w_str) else 1.0) * 0.65, 0.1, 4.0)

	if mode == "NISHITA":
		var sky := Sky.new()
		var psky := PhysicalSkyMaterial.new()
		var air_d: float = float(wdata.get("air_density", 1.0))
		var dust_d: float = float(wdata.get("dust_density", 1.0))
		psky.rayleigh_coefficient = clampf((air_d if is_finite(air_d) else 1.0) * 2.0, 0.2, 8.0)
		psky.mie_coefficient = clampf((dust_d if is_finite(dust_d) else 1.0) * 0.005, 0.001, 0.05)
		sky.sky_material = psky
		env.background_mode = Environment.BG_SKY
		env.sky = sky
	elif mode == "SOLID":
		var c_arr: Array = wdata.get("solid_color", [0.14, 0.17, 0.24]) if wdata.get("solid_color") is Array else [0.14, 0.17, 0.24]
		if c_arr.size() >= 3:
			var cr: float = float(c_arr[0])
			var cg: float = float(c_arr[1])
			var cb: float = float(c_arr[2])
			env.background_mode = Environment.BG_COLOR
			env.background_color = Color(
				clampf(cr if is_finite(cr) else 0.14, 0.0, 1.0),
				clampf(cg if is_finite(cg) else 0.17, 0.0, 1.0),
				clampf(cb if is_finite(cb) else 0.24, 0.0, 1.0),
				1.0
			)


func apply_compositor_state(cdata: Dictionary) -> void:
	if _world_env == null or _world_env.environment == null:
		return
	var env: Environment = _world_env.environment
	env.glow_enabled = bool(cdata.get("glare_enabled", false))
	var gt: float = float(cdata.get("glare_threshold", 1.0))
	var ex: float = float(cdata.get("exposure", 0.0))
	env.glow_hdr_threshold = clampf(gt if is_finite(gt) else 1.0, 0.1, 4.0)
	env.tonemap_exposure = clampf(pow(2.0, clampf(ex if is_finite(ex) else 0.0, -6.0, 6.0)), 0.1, 8.0)


func _position_result_quad_in_front(anchor_xform: Transform3D) -> void:
	if _result_quad_root == null:
		return
	var fwd: Vector3 = -anchor_xform.basis.z
	if fwd.length_squared() < 1e-4:
		fwd = Vector3(0.0, 0.0, -1.0)
	else:
		fwd = fwd.normalized()
	# Keep quad upright in front of the user at eye level (even when looking slightly down at diorama!)
	var flat_fwd := Vector3(fwd.x, 0.0, fwd.z)
	if flat_fwd.length_squared() > 0.04:
		flat_fwd = flat_fwd.normalized()
	else:
		flat_fwd = fwd
	_result_quad_root.global_position = anchor_xform.origin + flat_fwd * 1.05 + Vector3(0.0, 0.04, 0.0)
	if _result_quad_root.global_position.distance_to(anchor_xform.origin) > 0.05:
		_result_quad_root.look_at(anchor_xform.origin, Vector3.UP)
		_result_quad_root.rotate_object_local(Vector3.UP, PI)


func show_rendering_placeholder(anchor_xform: Transform3D, engine_name: String = "EEVEE") -> void:
	_position_result_quad_in_front(anchor_xform)
	if _result_quad_label != null:
		_result_quad_label.text = "RENDERING (%s)..." % engine_name
	set_result_quad_visible(true)


func is_result_quad_visible() -> bool:
	return _result_quad_root != null and _result_quad_root.visible


func get_result_quad_world_position() -> Vector3:
	return _result_quad_root.global_position if _result_quad_root != null else Vector3.ZERO


## Offload SBTX RENDER_RESULT (PNG) & HDRI_PREVIEW (RAW_RGBA8) decoding to background Thread!
func enqueue_sbtx_packet(packet: PackedByteArray, anchor_xform: Transform3D) -> void:
	if packet.size() < SBTX_HEADER_SIZE:
		return
	var flags: int = packet.decode_u16(4)
	if (flags & (SBTX_FLAG_RENDER_RESULT | SBTX_FLAG_HDRI_PREVIEW)) == 0:
		return
	if (flags & SBTX_FLAG_RENDER_RESULT) != 0 and _result_quad_root != null:
		_position_result_quad_in_front(anchor_xform)
		var enc_check: int = packet.decode_u16(6)
		var payload_len: int = packet.size() - SBTX_HEADER_SIZE
		var now_ms: int = Time.get_ticks_msec()
		if enc_check == SBTX_ENC_PNG and payload_len == _last_decoded_png_bytes and (now_ms - _last_decoded_png_msec) < 3000 and _result_visible:
			return
		if enc_check == SBTX_ENC_PNG:
			_last_decoded_png_bytes = payload_len
			_last_decoded_png_msec = now_ms

	_mutex.lock()
	_queue.append(packet)
	var should_start: bool = not _running
	if should_start:
		_running = true
	_mutex.unlock()
	if should_start:
		if _thread != null and _thread.is_started():
			_thread.wait_to_finish()
		_thread = Thread.new()
		_thread.start(_decode_loop)


## Bounds-validated synchronous SBTX decoder (immune to signed-64 overflow and null/empty images).
static func decode_sbtx_packet(pkt: PackedByteArray) -> Dictionary:
	if pkt.size() < SBTX_HEADER_SIZE:
		return {"ok": false}
	var flags: int = pkt.decode_u16(4)
	var enc: int = pkt.decode_u16(6)
	var rx: int = pkt.decode_u32(16)
	var ry: int = pkt.decode_u32(20)
	var rw: int = pkt.decode_u32(24)
	var rh: int = pkt.decode_u32(28)
	if rx < 0 or ry < 0 or rx > SBTX_MAX_DIM or ry > SBTX_MAX_DIM:
		return {"ok": false}
	var payload: PackedByteArray = pkt.slice(SBTX_HEADER_SIZE)
	if payload.is_empty():
		return {"ok": false}

	var img: Image = null
	if enc == SBTX_ENC_PNG:
		var png_img := Image.new()
		if png_img.load_png_from_buffer(payload) != OK or png_img.is_empty():
			return {"ok": false}
		var pw: int = png_img.get_width()
		var ph: int = png_img.get_height()
		if pw <= 0 or ph <= 0 or pw > SBTX_MAX_DIM or ph > SBTX_MAX_DIM:
			return {"ok": false}
		img = png_img
	elif enc == SBTX_ENC_RAW_RGBA8:
		# Enforce strict dimension & offset bounds BEFORE any multiplication to prevent 64-bit signed overflow!
		if rw <= 0 or rh <= 0 or rw > SBTX_MAX_DIM or rh > SBTX_MAX_DIM:
			return {"ok": false}
		if rx + rw > SBTX_MAX_DIM or ry + rh > SBTX_MAX_DIM:
			return {"ok": false}
		var expected_bytes: int = rw * rh * 4
		if expected_bytes <= 0 or payload.size() < expected_bytes:
			return {"ok": false}
		var raw_img: Image = Image.create_from_data(rw, rh, false, Image.FORMAT_RGBA8, payload.slice(0, expected_bytes))
		if raw_img == null or raw_img.is_empty() or raw_img.get_width() != rw or raw_img.get_height() != rh:
			return {"ok": false}
		img = raw_img
	else:
		return {"ok": false}

	if img == null or img.is_empty():
		return {"ok": false}
	return {"ok": true, "flags": flags, "image": img}


func _decode_loop() -> void:
	while true:
		_mutex.lock()
		if _queue.is_empty():
			_running = false
			_mutex.unlock()
			return
		var pkt: PackedByteArray = _queue.pop_front()
		_mutex.unlock()

		var res: Dictionary = decode_sbtx_packet(pkt)
		if bool(res.get("ok", false)):
			var img: Image = res.get("image", null) as Image
			if img != null and not img.is_empty():
				call_deferred("_apply_decoded_image_on_main", int(res["flags"]), img)


func _apply_decoded_image_on_main(flags: int, img: Image) -> void:
	if img == null or img.is_empty():
		return
	if img.get_width() <= 0 or img.get_height() <= 0 or img.get_width() > SBTX_MAX_DIM or img.get_height() > SBTX_MAX_DIM:
		return
	var tex: ImageTexture = ImageTexture.create_from_image(img)
	if tex == null:
		return
	if (flags & SBTX_FLAG_HDRI_PREVIEW) != 0:
		if _world_env != null and _world_env.environment != null:
			var sky := Sky.new()
			var pmat := PanoramaSkyMaterial.new()
			pmat.panorama = tex
			sky.sky_material = pmat
			_world_env.environment.background_mode = Environment.BG_SKY
			_world_env.environment.sky = sky
		status_toast.emit("Synced HDRI Panorama into VR WorldEnvironment", Color(0.32, 0.94, 0.80))
	elif (flags & SBTX_FLAG_RENDER_RESULT) != 0:
		if not _pending_sbtx_render_owner.is_empty() and not _local_peer_id.is_empty() and _pending_sbtx_render_owner != _local_peer_id:
			if _result_visible and is_result_owned_by_local():
				_pending_sbtx_render_owner = ""
				return
			_result_owner_peer_id = _pending_sbtx_render_owner
		elif not _pending_sbtx_render_owner.is_empty():
			_result_owner_peer_id = _pending_sbtx_render_owner
		elif _result_owner_peer_id.is_empty():
			_result_owner_peer_id = _local_peer_id
		_pending_sbtx_render_owner = ""
		_last_render_image = img
		_last_render_texture = tex
		var quad_w: float = 0.82
		if _result_quad_mesh != null:
			var mat: StandardMaterial3D = _result_quad_mesh.material_override as StandardMaterial3D
			if mat != null:
				mat.albedo_texture = tex
			var aspect: float = float(maxi(1, img.get_width())) / float(maxi(1, img.get_height()))
			quad_w = clampf(0.46 * aspect, 0.42, 0.92)
			var qm := QuadMesh.new()
			qm.size = Vector2(quad_w, 0.46)
			_result_quad_mesh.mesh = qm
		var fname: String = _last_render_path.get_file()
		var header_txt: String = "Render Result (%dx%d)%s" % [
			img.get_width(),
			img.get_height(),
			(" — " + fname) if not fname.is_empty() else "",
		]
		if _result_quad_label != null:
			_result_quad_label.text = header_txt
			_result_quad_label.position = Vector3(-0.085, 0.265, 0.004)
		if _result_hide_area != null:
			_result_hide_area.position = Vector3(maxf(0.14, quad_w * 0.5 - 0.075), 0.265, 0.01)
		_refresh_desktop_result_contents(header_txt)
		set_result_quad_visible(true)
		status_toast.emit("Render Result Ready (%dx%d)" % [img.get_width(), img.get_height()], Color(0.28, 0.98, 0.68))


func display_base64_preview(png_b64: String, saved_path: String, anchor_xform: Transform3D, owner_peer_id: String = "") -> void:
	if png_b64.is_empty():
		return
	var eff_owner: String = owner_peer_id if not owner_peer_id.is_empty() else _local_peer_id
	if _result_visible and is_result_owned_by_local() and not owner_peer_id.is_empty() and not _local_peer_id.is_empty() and owner_peer_id != _local_peer_id:
		return
	var raw: PackedByteArray = Marshalls.base64_to_raw(png_b64)
	var now_ms: int = Time.get_ticks_msec()
	if raw.size() == _last_decoded_png_bytes and (now_ms - _last_decoded_png_msec) < 3000 and _result_visible:
		_last_render_path = saved_path
		var header_txt: String = "Render Result (%dx%d)%s" % [
			_last_render_image.get_width() if _last_render_image != null else 0,
			_last_render_image.get_height() if _last_render_image != null else 0,
			(" — " + saved_path.get_file()) if not saved_path.is_empty() else "",
		]
		if _result_quad_label != null:
			_result_quad_label.text = header_txt
		_refresh_desktop_result_contents(header_txt)
		set_result_quad_visible(true)
		return
	var img := Image.new()
	if raw.is_empty() or img.load_png_from_buffer(raw) != OK or img.is_empty():
		return
	if img.get_width() <= 0 or img.get_height() <= 0 or img.get_width() > SBTX_MAX_DIM or img.get_height() > SBTX_MAX_DIM:
		return
	_last_decoded_png_bytes = raw.size()
	_last_decoded_png_msec = now_ms
	_result_owner_peer_id = eff_owner
	_pending_sbtx_render_owner = ""
	_last_render_path = saved_path
	_position_result_quad_in_front(anchor_xform)
	_apply_decoded_image_on_main(SBTX_FLAG_RENDER_RESULT, img)


func set_result_quad_visible(vis: bool) -> void:
	_result_visible = vis
	var peer_hidden: bool = (not _result_owner_peer_id.is_empty()) and (_result_owner_peer_id != _local_peer_id) and _hidden_peer_ids.has(_result_owner_peer_id)
	var eff_vis: bool = vis and (not peer_hidden)
	var use_desktop_2d: bool = eff_vis and (not _is_vr_mode) and (_desktop_overlay_layer != null) and is_result_owned_by_local()
	if use_desktop_2d:
		_set_3d_result_state(false)
		_ensure_desktop_result_window()
		if _desktop_result_win != null:
			var first_open: bool = not _desktop_result_win.has_meta(&"positioned_once")
			_desktop_result_win.visible = true
			if first_open:
				_center_desktop_result_window()
				_desktop_result_win.set_meta(&"positioned_once", true)
			else:
				_clamp_desktop_result_window()
			_desktop_result_win.move_to_front()
	else:
		_desktop_result_dragging = false
		if _desktop_result_win != null:
			_desktop_result_win.visible = false
		var show_3d: bool = eff_vis and (not use_desktop_2d)
		_set_3d_result_state(show_3d)


func _set_3d_result_state(vis_3d: bool) -> void:
	if _result_quad_root != null:
		_result_quad_root.visible = vis_3d
	if _result_hide_area != null:
		_result_hide_area.collision_layer = 16 if vis_3d else 0
		for ch in _result_hide_area.get_children():
			if ch is CollisionShape3D:
				(ch as CollisionShape3D).disabled = not vis_3d


func _refresh_desktop_result_contents(header_txt: String) -> void:
	if _desktop_result_win == null and _desktop_overlay_layer != null:
		_ensure_desktop_result_window()
	if _desktop_result_title != null:
		_desktop_result_title.text = header_txt
	if _desktop_result_tex_rect != null:
		_desktop_result_tex_rect.texture = _last_render_texture
	if _desktop_result_footer != null:
		if not _last_render_path.is_empty():
			_desktop_result_footer.text = "Saved: %s • Drag header to move • Click X or press Esc to close" % _last_render_path
		else:
			_desktop_result_footer.text = "Drag header to move • Click X or press Esc to close"


func _clamp_desktop_result_window() -> void:
	if _desktop_result_win == null or _desktop_overlay_layer == null:
		return
	var vp: Viewport = _desktop_overlay_layer.get_viewport()
	var vp_sz: Vector2 = vp.get_visible_rect().size if vp != null else Vector2(1440.0, 900.0)
	if vp_sz.x < 320.0 or vp_sz.y < 240.0:
		vp_sz = Vector2(1440.0, 900.0)
	var max_x: float = maxf(16.0, vp_sz.x - _desktop_result_win.size.x - 16.0)
	var max_y: float = maxf(60.0, vp_sz.y - _desktop_result_win.size.y - 16.0)
	_desktop_result_win.position = Vector2(
		clampf(_desktop_result_win.position.x, 16.0, max_x),
		clampf(_desktop_result_win.position.y, 58.0, max_y)
	)


func _center_desktop_result_window() -> void:
	if _desktop_result_win == null or _desktop_overlay_layer == null:
		return
	var vp: Viewport = _desktop_overlay_layer.get_viewport()
	var vp_sz: Vector2 = vp.get_visible_rect().size if vp != null else Vector2(1440.0, 900.0)
	if vp_sz.x < 320.0 or vp_sz.y < 240.0:
		vp_sz = Vector2(1440.0, 900.0)
	_desktop_result_win.position = Vector2(
		maxf(16.0, (vp_sz.x - _desktop_result_win.size.x) * 0.5),
		maxf(64.0, (vp_sz.y - _desktop_result_win.size.y) * 0.5)
	)
	_clamp_desktop_result_window()


func _ensure_desktop_result_window() -> void:
	if _desktop_overlay_layer == null or _desktop_result_win != null:
		return
	var win := PanelContainer.new()
	win.name = "DesktopRenderResultWindow"
	win.size = Vector2(760.0, 500.0)
	win.custom_minimum_size = Vector2(760.0, 500.0)
	win.mouse_filter = Control.MOUSE_FILTER_STOP
	win.visible = false
	var wst := StyleBoxFlat.new()
	wst.bg_color = Color(0.05, 0.07, 0.11, 0.97)
	wst.border_color = Color(0.28, 0.94, 0.72, 0.94)
	wst.set_border_width_all(2)
	wst.set_corner_radius_all(8)
	wst.content_margin_left = 8
	wst.content_margin_right = 8
	wst.content_margin_top = 6
	wst.content_margin_bottom = 6
	win.add_theme_stylebox_override(&"panel", wst)
	win.gui_input.connect(func(ev: InputEvent) -> void:
		if ev is InputEventMouseButton and (ev as InputEventMouseButton).pressed:
			win.move_to_front()
			win.accept_event()
	)
	_desktop_overlay_layer.add_child(win)
	_desktop_result_win = win

	var outer := VBoxContainer.new()
	outer.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	outer.add_theme_constant_override(&"separation", 6)
	outer.mouse_filter = Control.MOUSE_FILTER_STOP
	win.add_child(outer)

	var hdr := PanelContainer.new()
	hdr.custom_minimum_size = Vector2(0, 32)
	hdr.mouse_filter = Control.MOUSE_FILTER_STOP
	var hdr_st := StyleBoxFlat.new()
	hdr_st.bg_color = Color(0.09, 0.15, 0.22, 0.98)
	hdr_st.set_corner_radius_all(6)
	hdr_st.content_margin_left = 10
	hdr_st.content_margin_right = 6
	hdr_st.content_margin_top = 3
	hdr_st.content_margin_bottom = 3
	hdr.add_theme_stylebox_override(&"panel", hdr_st)
	hdr.gui_input.connect(func(ev: InputEvent) -> void:
		if ev is InputEventMouseButton:
			var bev: InputEventMouseButton = ev
			if bev.button_index == MOUSE_BUTTON_LEFT:
				win.move_to_front()
				_desktop_result_dragging = bev.pressed
				if bev.pressed:
					_desktop_result_drag_offset = win.get_global_mouse_position() - win.position
				hdr.accept_event()
		elif ev is InputEventMouseMotion and _desktop_result_dragging:
			win.position = win.get_global_mouse_position() - _desktop_result_drag_offset
			_clamp_desktop_result_window()
			hdr.accept_event()
	)
	outer.add_child(hdr)

	var hrow := HBoxContainer.new()
	hrow.add_theme_constant_override(&"separation", 8)
	hdr.add_child(hrow)

	_desktop_result_title = Label.new()
	_desktop_result_title.text = "Render Result"
	_desktop_result_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_desktop_result_title.clip_text = true
	_desktop_result_title.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_desktop_result_title.add_theme_font_size_override(&"font_size", 13)
	_desktop_result_title.add_theme_color_override(&"font_color", Color(0.32, 0.96, 0.72))
	hrow.add_child(_desktop_result_title)

	var save_btn := Button.new()
	save_btn.text = "Save Copy"
	save_btn.custom_minimum_size = Vector2(82, 24)
	save_btn.add_theme_font_size_override(&"font_size", 11)
	save_btn.pressed.connect(_save_local_render_copy)
	hrow.add_child(save_btn)

	var close_btn := Button.new()
	close_btn.name = "DesktopRenderCloseBtn"
	close_btn.text = "X"
	close_btn.tooltip_text = "Close Render Result window (Esc)"
	close_btn.custom_minimum_size = Vector2(32, 26)
	close_btn.add_theme_font_size_override(&"font_size", 12)
	var x_norm := StyleBoxFlat.new()
	x_norm.bg_color = Color(0.54, 0.14, 0.18, 0.96)
	x_norm.border_color = Color(1.0, 0.42, 0.46, 0.92)
	x_norm.set_border_width_all(1)
	x_norm.set_corner_radius_all(4)
	close_btn.add_theme_stylebox_override(&"normal", x_norm)
	close_btn.pressed.connect(func() -> void: set_result_quad_visible(false))
	hrow.add_child(close_btn)

	var tex_rect := TextureRect.new()
	tex_rect.name = "DesktopRenderImage"
	tex_rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	tex_rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	tex_rect.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	tex_rect.size_flags_vertical = Control.SIZE_EXPAND_FILL
	tex_rect.mouse_filter = Control.MOUSE_FILTER_STOP
	tex_rect.texture = _last_render_texture
	outer.add_child(tex_rect)
	_desktop_result_tex_rect = tex_rect

	_desktop_result_footer = Label.new()
	_desktop_result_footer.text = "Drag header to move • Click X or press Esc to close"
	_desktop_result_footer.clip_text = true
	_desktop_result_footer.add_theme_font_size_override(&"font_size", 10)
	_desktop_result_footer.add_theme_color_override(&"font_color", Color(0.68, 0.80, 0.92))
	outer.add_child(_desktop_result_footer)


func _save_local_render_copy() -> void:
	if _last_render_image == null:
		status_toast.emit("No rendered image yet", Color(1.0, 0.72, 0.28))
		return
	var out_dir: String = UIFileMenu.resolve_writable_subdir("renders")
	_save_local_render_copy_to_dir(out_dir)


func _save_local_render_copy_to_dir(out_dir: String) -> Error:
	if _last_render_image == null:
		status_toast.emit("No rendered image yet", Color(1.0, 0.72, 0.28))
		return ERR_UNAVAILABLE
	var mk_err: Error = DirAccess.make_dir_recursive_absolute(out_dir)
	if mk_err != OK and not DirAccess.dir_exists_absolute(out_dir):
		status_toast.emit("Failed to save render copy (err %d)" % int(mk_err), Color(1.0, 0.36, 0.36))
		return mk_err
	var out_path: String = out_dir.path_join("vr_copy_%d.png" % int(Time.get_unix_time_from_system()))
	var err: Error = _last_render_image.save_png(out_path)
	if err == OK:
		status_toast.emit("Saved copy -> " + out_path.get_file(), Color(0.28, 0.96, 0.68))
	else:
		status_toast.emit("Failed to save render copy (err %d)" % int(err), Color(1.0, 0.36, 0.36))
	return err


# ---------------------------------------------------------------------------
# UI & Render Result Quad Construction
# ---------------------------------------------------------------------------

func _build_ui(root: Control) -> void:
	var outer := VBoxContainer.new()
	outer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	outer.size_flags_vertical = Control.SIZE_EXPAND_FILL
	outer.add_theme_constant_override(&"separation", 4)
	root.add_child(outer)

	var hdr := HBoxContainer.new()
	hdr.name = "InnerHeader"
	hdr.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	outer.add_child(hdr)
	var title := Label.new()
	title.text = "LOOK-DEV: WORLD HDRI, COMPOSITOR 5.3 & RENDER QUEUE"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.clip_text = true
	title.add_theme_font_size_override(&"font_size", 11)
	title.add_theme_color_override(&"font_color", Color(0.42, 0.90, 1.0))
	hdr.add_child(title)
	var close_b := Button.new()
	close_b.text = "X"
	close_b.pressed.connect(func() -> void: _window_mgr.set_panel_visible(_panel_id, false))
	hdr.add_child(close_b)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	outer.add_child(scroll)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 5)
	scroll.add_child(vbox)

	# 1. World Environment Controls
	var w_lbl := Label.new()
	w_lbl.text = "WORLD LIGHTING & HDRI"
	w_lbl.add_theme_font_size_override(&"font_size", 10)
	w_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.82, 0.30))
	vbox.add_child(w_lbl)

	var w_row := HBoxContainer.new()
	vbox.add_child(w_row)
	_add_btn(w_row, "Studio Solid", func() -> void: command_requested.emit("world_set_mode", "", {"mode": "SOLID", "strength": 1.0}))
	_add_btn(w_row, "Nishita Sky", func() -> void: command_requested.emit("world_set_mode", "", {"mode": "NISHITA", "sun_elevation": 0.45, "sun_rotation": 0.8, "strength": 1.0}))
	_add_btn(w_row, "Load HDRI", func() -> void:
		if _hdri_path_edit != null and not _hdri_path_edit.text.strip_edges().is_empty():
			command_requested.emit("world_set_mode", "", {"mode": "HDRI", "hdri_path": _hdri_path_edit.text.strip_edges(), "strength": 1.0})
	)

	var hdri_row := HBoxContainer.new()
	hdri_row.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.add_child(hdri_row)
	_hdri_path_edit = LineEdit.new()
	_hdri_path_edit.placeholder_text = "Path to .hdr / .exr file..."
	_hdri_path_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hdri_row.add_child(_hdri_path_edit)
	var hdri_kb_btn := Button.new()
	hdri_kb_btn.name = "HdriKBBtn"
	hdri_kb_btn.text = "KB"
	hdri_kb_btn.tooltip_text = "Open VR Virtual Keyboard to enter HDRI file path"
	hdri_kb_btn.add_theme_font_size_override(&"font_size", 10)
	hdri_kb_btn.pressed.connect(func() -> void:
		keyboard_requested.emit("hdri_path", "Enter HDRI (.hdr / .exr) Path:", _hdri_path_edit.text)
	)
	hdri_row.add_child(hdri_kb_btn)

	_add_slider(vbox, "Sun Elev", 0.0, 1.5, 0.45, func(v: float) -> void:
		command_requested.emit("world_set_mode", "", {"mode": "NISHITA", "sun_elevation": v})
	)
	_add_slider(vbox, "HDRI/Sun Rot", 0.0, 6.28, 0.8, func(v: float) -> void:
		command_requested.emit("world_set_mode", "", {"sun_rotation": v, "hdri_rotation": v})
	)
	_add_slider(vbox, "World Strength", 0.1, 5.0, 1.0, func(v: float) -> void:
		command_requested.emit("world_set_mode", "", {"strength": v})
	)

	# 2. Blender 5.3 Compositor Controls
	var c_lbl := Label.new()
	c_lbl.text = "BLENDER 5.3 COMPOSITOR & COLOR MANAGEMENT"
	c_lbl.add_theme_font_size_override(&"font_size", 10)
	c_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.82, 0.30))
	vbox.add_child(c_lbl)

	var c_row := HBoxContainer.new()
	vbox.add_child(c_row)
	_add_btn(c_row, "Glare ON", func() -> void: command_requested.emit("compositor_update", "", {"glare_enabled": true, "glare_threshold": 0.85, "glare_mix": 0.35}))
	_add_btn(c_row, "Glare OFF", func() -> void: command_requested.emit("compositor_update", "", {"glare_enabled": false}))
	_add_btn(c_row, "Denoise ON", func() -> void: command_requested.emit("compositor_update", "", {"denoise_enabled": true}))
	_add_btn(c_row, "AgX", func() -> void: command_requested.emit("compositor_update", "", {"view_transform": "AgX"}))
	_add_btn(c_row, "Filmic", func() -> void: command_requested.emit("compositor_update", "", {"view_transform": "Filmic"}))

	_add_slider(vbox, "Exposure", -3.0, 3.0, 0.0, func(v: float) -> void:
		command_requested.emit("compositor_update", "", {"exposure": v})
	)
	_add_slider(vbox, "Glare Thresh", 0.1, 4.0, 1.0, func(v: float) -> void:
		command_requested.emit("compositor_update", "", {"glare_enabled": true, "glare_threshold": v})
	)

	# 3. Non-Blocking Subprocess Render Queue
	var r_lbl := Label.new()
	r_lbl.text = "NON-BLOCKING SUBPROCESS RENDER QUEUE"
	r_lbl.add_theme_font_size_override(&"font_size", 10)
	r_lbl.add_theme_color_override(&"font_color", Color(0.36, 0.96, 0.72))
	vbox.add_child(r_lbl)

	var eng_row := HBoxContainer.new()
	vbox.add_child(eng_row)
	var eng_btns: Dictionary = {}
	var res_btns: Dictionary = {}
	var sync_render_toggles := func() -> void:
		if eng_btns.has("BLENDER_EEVEE"):
			(eng_btns["BLENDER_EEVEE"] as Button).button_pressed = (_engine == "BLENDER_EEVEE")
		if eng_btns.has("CYCLES"):
			(eng_btns["CYCLES"] as Button).button_pressed = (_engine == "CYCLES")
		if res_btns.has("720p"):
			(res_btns["720p"] as Button).button_pressed = (_res_w == 1280 and _res_h == 720)
		if res_btns.has("1080p"):
			(res_btns["1080p"] as Button).button_pressed = (_res_w == 1920 and _res_h == 1080)
		if res_btns.has("1024 Sq"):
			(res_btns["1024 Sq"] as Button).button_pressed = (_res_w == 1024 and _res_h == 1024)
	for ep in [["BLENDER_EEVEE", "EEVEE"], ["CYCLES", "CYCLES"]]:
		var ek: String = str(ep[0])
		var eb := Button.new()
		eb.text = str(ep[1])
		eb.toggle_mode = true
		eb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		eb.add_theme_font_size_override(&"font_size", 10)
		eb.pressed.connect(func() -> void:
			_engine = ek
			sync_render_toggles.call()
		)
		eng_row.add_child(eb)
		eng_btns[ek] = eb
	for rp in [["720p", 1280, 720], ["1080p", 1920, 1080], ["1024 Sq", 1024, 1024]]:
		var rk: String = str(rp[0])
		var rw: int = int(rp[1])
		var rh: int = int(rp[2])
		var rb := Button.new()
		rb.text = rk
		rb.toggle_mode = true
		rb.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		rb.add_theme_font_size_override(&"font_size", 10)
		rb.pressed.connect(func() -> void:
			_res_w = rw
			_res_h = rh
			sync_render_toggles.call()
		)
		eng_row.add_child(rb)
		res_btns[rk] = rb
	var alpha_btn := Button.new()
	alpha_btn.text = "Alpha BG"
	alpha_btn.toggle_mode = true
	alpha_btn.button_pressed = _transparent_bg
	alpha_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	alpha_btn.add_theme_font_size_override(&"font_size", 10)
	alpha_btn.toggled.connect(func(on: bool) -> void: _transparent_bg = on)
	eng_row.add_child(alpha_btn)
	sync_render_toggles.call()

	_add_slider(vbox, "Samples", 8.0, 256.0, 32.0, func(v: float) -> void: _samples = int(round(v)))

	var act_row := HBoxContainer.new()
	vbox.add_child(act_row)
	_add_btn(act_row, "RENDER SHUTTER", trigger_render_shutter)
	_add_btn(act_row, "Cancel Render", func() -> void: command_requested.emit("render_cancel", "", {}))
	_add_btn(act_row, "Save Copy", _save_local_render_copy)
	_add_btn(act_row, "Hide Result", func() -> void:
		set_result_quad_visible(false)
	)

	_render_status_lbl = Label.new()
	_render_status_lbl.text = "Render Queue Idle"
	_render_status_lbl.add_theme_font_size_override(&"font_size", 10)
	vbox.add_child(_render_status_lbl)

	_render_bar = ProgressBar.new()
	_render_bar.min_value = 0.0
	_render_bar.max_value = 100.0
	_render_bar.value = 0.0
	vbox.add_child(_render_bar)


func _build_result_quad_3d() -> void:
	_result_quad_root = Node3D.new()
	_result_quad_root.name = "RenderResultQuad3D"
	_result_quad_root.top_level = true
	_result_quad_root.visible = false
	add_child(_result_quad_root)

	_result_quad_mesh = MeshInstance3D.new()
	var qm := QuadMesh.new()
	qm.size = Vector2(0.82, 0.46)
	_result_quad_mesh.mesh = qm
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	mat.no_depth_test = true
	mat.render_priority = 80
	_result_quad_mesh.material_override = mat
	_result_quad_root.add_child(_result_quad_mesh)

	_result_quad_label = Label3D.new()
	_result_quad_label.pixel_size = 0.00088
	_result_quad_label.font_size = 20
	_result_quad_label.position = Vector3(-0.085, 0.265, 0.004)
	_result_quad_label.modulate = Color(0.32, 0.96, 0.72)
	_result_quad_label.no_depth_test = true
	_result_quad_label.render_priority = 86
	_result_quad_root.add_child(_result_quad_label)

	# Clickable 3D "[X] HIDE" dismiss button on top-right of floating render result
	_result_hide_area = Area3D.new()
	_result_hide_area.name = "RenderHideButton"
	_result_hide_area.collision_layer = 0
	_result_hide_area.collision_mask = 0
	_result_hide_area.position = Vector3(0.335, 0.265, 0.01)
	_result_hide_area.set_meta(&"sb_render_hide_btn", self)
	var hmi := MeshInstance3D.new()
	var hbm := BoxMesh.new()
	hbm.size = Vector3(0.14, 0.044, 0.014)
	hmi.mesh = hbm
	var hmat := StandardMaterial3D.new()
	hmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	hmat.albedo_color = Color(0.68, 0.16, 0.20, 0.96)
	hmat.no_depth_test = true
	hmat.render_priority = 84
	hmi.material_override = hmat
	_result_hide_area.add_child(hmi)
	var hcs := CollisionShape3D.new()
	var hbox := BoxShape3D.new()
	hbox.size = Vector3(0.15, 0.054, 0.024)
	hcs.shape = hbox
	hcs.disabled = true
	_result_hide_area.add_child(hcs)
	var hlbl := Label3D.new()
	hlbl.text = "[X] HIDE"
	hlbl.pixel_size = 0.0009
	hlbl.font_size = 20
	hlbl.position = Vector3(0.0, 0.0, 0.010)
	hlbl.modulate = Color.WHITE
	hlbl.no_depth_test = true
	hlbl.render_priority = 88
	_result_hide_area.add_child(hlbl)
	_result_quad_root.add_child(_result_hide_area)


func _add_btn(parent: Control, txt: String, cb: Callable) -> void:
	var b := Button.new()
	b.text = txt
	b.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	b.clip_text = true
	b.add_theme_font_size_override(&"font_size", 9)
	b.pressed.connect(cb)
	parent.add_child(b)


func _add_slider(parent: Control, label_txt: String, min_v: float, max_v: float, init_v: float, cb: Callable) -> void:
	var row := HBoxContainer.new()
	parent.add_child(row)
	var lbl := Label.new()
	lbl.text = label_txt
	lbl.custom_minimum_size = Vector2(88, 0)
	lbl.add_theme_font_size_override(&"font_size", 9)
	row.add_child(lbl)
	var sl := HSlider.new()
	sl.min_value = min_v
	sl.max_value = max_v
	sl.step = (max_v - min_v) / 80.0
	sl.value = init_v
	sl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	sl.value_changed.connect(cb)
	row.add_child(sl)
