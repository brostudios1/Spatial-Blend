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

const SBTX_HEADER_SIZE: int = 32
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

# Pinnable High-Res VR Render Result Quad
var _result_quad_root: Node3D = null
var _result_quad_mesh: MeshInstance3D = null
var _result_quad_label: Label3D = null
var _result_hide_area: Area3D = null
var _last_render_image: Image = null

# Async SBTX Decode Worker (zero dropped frames!)
var _mutex: Mutex = Mutex.new()
var _queue: Array[PackedByteArray] = []
var _thread: Thread = null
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


func toggle_visible(anchor_xform: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p: SpatialWindowManager.SpatialPanel = _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	var show_now: bool = not p.visible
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
	env.ambient_light_energy = clampf(float(wdata.get("strength", 1.0)) * 0.65, 0.1, 4.0)

	if mode == "NISHITA":
		var sky := Sky.new()
		var psky := PhysicalSkyMaterial.new()
		psky.rayleigh_coefficient = clampf(float(wdata.get("air_density", 1.0)) * 2.0, 0.2, 8.0)
		psky.mie_coefficient = clampf(float(wdata.get("dust_density", 1.0)) * 0.005, 0.001, 0.05)
		sky.sky_material = psky
		env.background_mode = Environment.BG_SKY
		env.sky = sky
	elif mode == "SOLID":
		var c_arr: Array = wdata.get("solid_color", [0.14, 0.17, 0.24]) if wdata.get("solid_color") is Array else [0.14, 0.17, 0.24]
		if c_arr.size() >= 3:
			env.background_mode = Environment.BG_COLOR
			env.background_color = Color(float(c_arr[0]), float(c_arr[1]), float(c_arr[2]), 1.0)


func apply_compositor_state(cdata: Dictionary) -> void:
	if _world_env == null or _world_env.environment == null:
		return
	var env: Environment = _world_env.environment
	env.glow_enabled = bool(cdata.get("glare_enabled", false))
	env.glow_hdr_threshold = clampf(float(cdata.get("glare_threshold", 1.0)), 0.1, 4.0)
	env.tonemap_exposure = clampf(pow(2.0, float(cdata.get("exposure", 0.0))), 0.1, 8.0)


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


func _decode_loop() -> void:
	while true:
		_mutex.lock()
		if _queue.is_empty():
			_running = false
			_mutex.unlock()
			return
		var pkt: PackedByteArray = _queue.pop_front()
		_mutex.unlock()

		var flags: int = pkt.decode_u16(4)
		var enc: int = pkt.decode_u16(6)
		var rw: int = pkt.decode_u32(24)
		var rh: int = pkt.decode_u32(28)
		var payload: PackedByteArray = pkt.slice(SBTX_HEADER_SIZE)

		var img: Image = Image.new()
		var ok: bool = false
		if enc == SBTX_ENC_PNG:
			ok = (img.load_png_from_buffer(payload) == OK)
		elif enc == SBTX_ENC_RAW_RGBA8 and rw > 0 and rh > 0 and payload.size() >= rw * rh * 4:
			img = Image.create_from_data(rw, rh, false, Image.FORMAT_RGBA8, payload.slice(0, rw * rh * 4))
			ok = true

		if ok:
			call_deferred("_apply_decoded_image_on_main", flags, img)


func _apply_decoded_image_on_main(flags: int, img: Image) -> void:
	var tex: ImageTexture = ImageTexture.create_from_image(img)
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
		_last_render_image = img
		if _result_quad_mesh != null:
			var mat: StandardMaterial3D = _result_quad_mesh.material_override as StandardMaterial3D
			if mat != null:
				mat.albedo_texture = tex
			var aspect: float = float(maxi(1, img.get_width())) / float(maxi(1, img.get_height()))
			var qm := QuadMesh.new()
			qm.size = Vector2(clampf(0.46 * aspect, 0.42, 0.92), 0.46)
			_result_quad_mesh.mesh = qm
		if _result_quad_label != null:
			_result_quad_label.text = "RENDER RESULT (%dx%d) — %s" % [img.get_width(), img.get_height(), _last_render_path.get_file()]
		set_result_quad_visible(true)
		status_toast.emit("Render Result Ready (%dx%d)" % [img.get_width(), img.get_height()], Color(0.28, 0.98, 0.68))


func display_base64_preview(png_b64: String, saved_path: String, anchor_xform: Transform3D) -> void:
	if png_b64.is_empty():
		return
	var raw: PackedByteArray = Marshalls.base64_to_raw(png_b64)
	var img := Image.new()
	if img.load_png_from_buffer(raw) != OK:
		return
	_last_render_path = saved_path
	_position_result_quad_in_front(anchor_xform)
	_apply_decoded_image_on_main(SBTX_FLAG_RENDER_RESULT, img)


func set_result_quad_visible(vis: bool) -> void:
	if _result_quad_root != null:
		_result_quad_root.visible = vis
	if _result_hide_area != null:
		_result_hide_area.collision_layer = 16 if vis else 0
		for ch in _result_hide_area.get_children():
			if ch is CollisionShape3D:
				(ch as CollisionShape3D).disabled = not vis


func _save_local_render_copy() -> void:
	if _last_render_image == null:
		status_toast.emit("No rendered image yet", Color(1.0, 0.72, 0.28))
		return
	var out_dir: String = ProjectSettings.globalize_path("res://../renders")
	DirAccess.make_dir_recursive_absolute(out_dir)
	var out_path: String = out_dir.path_join("vr_copy_%d.png" % int(Time.get_unix_time_from_system()))
	var err: Error = _last_render_image.save_png(out_path)
	if err == OK:
		status_toast.emit("Saved copy -> " + out_path.get_file(), Color(0.28, 0.96, 0.68))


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

	_hdri_path_edit = LineEdit.new()
	_hdri_path_edit.placeholder_text = "Path to .hdr / .exr file..."
	vbox.add_child(_hdri_path_edit)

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
	_add_btn(eng_row, "EEVEE", func() -> void: _engine = "BLENDER_EEVEE")
	_add_btn(eng_row, "CYCLES", func() -> void: _engine = "CYCLES")
	_add_btn(eng_row, "720p", func() -> void: _res_w = 1280; _res_h = 720)
	_add_btn(eng_row, "1080p", func() -> void: _res_w = 1920; _res_h = 1080)
	_add_btn(eng_row, "1024 Sq", func() -> void: _res_w = 1024; _res_h = 1024)
	_add_btn(eng_row, "Alpha BG", func() -> void: _transparent_bg = not _transparent_bg)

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
	_result_quad_label.pixel_size = 0.0011
	_result_quad_label.font_size = 22
	_result_quad_label.position = Vector3(0.0, 0.26, 0.004)
	_result_quad_label.modulate = Color(0.32, 0.96, 0.72)
	_result_quad_label.no_depth_test = true
	_result_quad_label.render_priority = 86
	_result_quad_root.add_child(_result_quad_label)

	# Clickable 3D "[X] HIDE" dismiss button on top-right of floating render result
	_result_hide_area = Area3D.new()
	_result_hide_area.name = "RenderHideButton"
	_result_hide_area.collision_layer = 0
	_result_hide_area.collision_mask = 0
	_result_hide_area.position = Vector3(0.36, 0.26, 0.01)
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
