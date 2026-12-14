class_name UINetworkPanel
extends Node3D

## SpatialBlend v2 — Spatial VR Network & Secure Session Panel.
##
## Exposes full multiplayer host/client configuration, session credentials
## (Share URL, Host Password Show/Generate/Copy, TLS wss:// toggles),
## Host Studio lifecycle (Start/Stop Relay + Blender), Connect/Disconnect,
## and an always-accessible VR <-> Desktop [F9] toggle directly inside VR.

signal role_changed(is_host: bool)
signal host_mode_changed(mode_idx: int)
signal local_only_toggled(local_only: bool)
signal url_changed(url: String)
signal room_changed(room: String)
signal display_name_changed(display_name: String)
signal password_changed(password: String)
signal generate_password_requested()
signal copy_password_requested()
signal copy_share_url_requested()
signal tls_encrypt_toggled(enabled: bool)
signal tls_self_signed_toggled(enabled: bool)
signal paste_invite_requested()
signal start_stop_host_requested()
signal connect_toggle_requested()
signal vr_mode_toggle_requested()
signal keyboard_requested(purpose: String, prompt: String, initial_text: String)
signal self_mute_toggled(muted: bool)
signal peer_ui_hidden_toggled(peer_id: String, hidden: bool)
signal peer_voice_mute_toggled(peer_id: String, muted: bool)
signal avatar_scale_changed(scale: float)
signal kick_peer_requested(peer_id: String)

const AVATAR_SCALE_PRESETS: Array[float] = [0.25, 0.5, 1.0, 2.0, 5.0]

var _window_mgr: SpatialWindowManager = null
var _panel_id: String = "network_panel"

var _status_lbl: Label = null
var _vr_toggle_btn: Button = null
var _host_role_btn: Button = null
var _cloud_host_role_btn: Button = null
var _client_role_btn: Button = null
var _local_only_check: CheckBox = null
var _share_box: PanelContainer = null
var _share_url_lbl: Label = null
var _copy_url_btn: Button = null
var _dep_lbl: Label = null

var _url_edit: LineEdit = null
var _room_edit: LineEdit = null
var _name_edit: LineEdit = null
var _password_edit: LineEdit = null
var _pw_show_btn: Button = null
var _pw_gen_btn: Button = null
var _tls_encrypt_check: CheckBox = null
var _tls_self_signed_check: CheckBox = null
var _sec_status_lbl: Label = null
var _paste_invite_btn: Button = null
var _host_stack_btn: Button = null
var _connect_btn: Button = null

var _users_count_lbl: Label = null
var _self_user_lbl: Label = null
var _self_mute_btn: Button = null
var _users_list_box: VBoxContainer = null
var _avatar_scale_lbl: Label = null
var _avatar_scale_slider: HSlider = null
var _kicked_banner: PanelContainer = null
var _kicked_lbl: Label = null
var _last_users_sig: String = ""
var _kick_confirm_deadline: Dictionary = {} # peer_id -> msec deadline

var _syncing: bool = false
var _client_only: bool = false
var _role_mode: int = 0 # 0=Host Local, 1=Host via Cloud Relay, 2=Client
var _is_host: bool = true
var _local_session_host: bool = false
var _is_vr_mode: bool = false


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	var panel := _window_mgr.create_panel(
		_panel_id,
		"Network & Session Security",
		Vector2(0.68, 0.54),
		Vector2i(1440, 1140),
		false
	)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


func is_panel_visible() -> bool:
	if _window_mgr == null:
		return false
	var p := _window_mgr.get_panel(_panel_id)
	return p != null and p.visible


func toggle_visible(anchor_xform: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p := _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	var show_now: bool = not p.visible
	if show_now:
		var fwd: Vector3 = -anchor_xform.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = anchor_xform.origin + fwd * 0.94 + Vector3(0.0, 0.02, 0.0)
		p.look_at(anchor_xform.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
		_window_mgr.set_panel_visible(_panel_id, true)
		_window_mgr.bring_panel_to_front(_panel_id)
	else:
		_window_mgr.set_panel_visible(_panel_id, false)


func set_panel_visible(vis: bool) -> void:
	if _window_mgr != null:
		_window_mgr.set_panel_visible(_panel_id, vis)


func sync_state(state: Dictionary) -> void:
	_syncing = true
	_client_only = bool(state.get("client_only", false))
	_role_mode = 2 if _client_only else int(state.get("role_mode", 0 if bool(state.get("is_host", true)) else 2))
	_is_host = (not _client_only) and (_role_mode != 2)
	var is_cloud_host: bool = (not _client_only) and (_role_mode == 1)
	_local_session_host = bool(state.get("is_session_host", false))
	_is_vr_mode = bool(state.get("is_vr_mode", false))
	var local_only: bool = bool(state.get("local_only", true))
	var connected: bool = bool(state.get("connected", false))
	var connecting: bool = bool(state.get("connecting", false))
	var stack_running: bool = bool(state.get("stack_running", false))
	var stack_available: bool = bool(state.get("stack_available", true))
	var stack_ready: bool = bool(state.get("stack_ready", false))
	var status_text: String = str(state.get("status_text", "Offline"))
	var dep_text: String = str(state.get("dep_text", ""))
	var share_url: String = str(state.get("share_url", "wss://127.0.0.1:8765"))
	var relay_url: String = str(state.get("relay_url", "ws://127.0.0.1:8765"))
	var room_name: String = str(state.get("room", "studio"))
	var display_name: String = str(state.get("display_name", "Artist"))
	var password: String = str(state.get("password", ""))
	var tls_encrypt: bool = bool(state.get("tls_encrypt", true))
	var tls_self_signed: bool = bool(state.get("tls_self_signed", true))

	if _status_lbl != null:
		_status_lbl.text = status_text
		_status_lbl.add_theme_color_override(
			&"font_color",
			Color(0.32, 0.96, 0.72) if connected else Color(1.0, 0.78, 0.34)
		)
	if _vr_toggle_btn != null:
		_vr_toggle_btn.text = "Exit VR -> Desktop [F9]" if _is_vr_mode else "Enter VR (OpenXR) [F9]"
	if _host_role_btn != null:
		_host_role_btn.visible = not _client_only
		_host_role_btn.set_pressed_no_signal((not _client_only) and _role_mode == 0)
	if _cloud_host_role_btn != null:
		_cloud_host_role_btn.visible = not _client_only
		_cloud_host_role_btn.set_pressed_no_signal((not _client_only) and _role_mode == 1)
	if _client_role_btn != null:
		_client_role_btn.text = "Client (Join Only)" if _client_only else "Client"
		_client_role_btn.disabled = _client_only
		_client_role_btn.set_pressed_no_signal(_client_only or _role_mode == 2)
	if _local_only_check != null:
		_local_only_check.visible = (not _client_only) and (_role_mode == 0)
		_local_only_check.set_pressed_no_signal(local_only)
	if _share_box != null:
		_share_box.visible = (not _client_only) and _is_host
	if _share_url_lbl != null:
		if is_cloud_host:
			_share_url_lbl.text = "Cloud Invite: %s • Room: %s" % [share_url, room_name]
		elif local_only:
			_share_url_lbl.text = "Local Only: %s (Use 'Cloud Host' for internet)" % share_url
		else:
			_share_url_lbl.text = "LAN URL (Same Wi-Fi Only): %s" % share_url
	if _copy_url_btn != null:
		_copy_url_btn.text = "Copy Invite" if is_cloud_host else "Copy URL"
	if _dep_lbl != null:
		_dep_lbl.visible = _is_host and not dep_text.is_empty()
		_dep_lbl.text = dep_text
	if _url_edit != null:
		if _url_edit.text != relay_url:
			_url_edit.text = relay_url
		_url_edit.editable = (_role_mode != 0) or (not local_only)
		_url_edit.placeholder_text = "wss://spatialblend-relay.fly.dev" if _role_mode != 0 else "wss://127.0.0.1:8765"
	if _room_edit != null and _room_edit.text != room_name:
		_room_edit.text = room_name
	if _name_edit != null and _name_edit.text != display_name:
		_name_edit.text = display_name
	if _password_edit != null:
		if _password_edit.text != password:
			_password_edit.text = password
		_password_edit.placeholder_text = "Room Password (recommended for Cloud)" if _is_host else "Enter Host's Room Password"
	if _pw_gen_btn != null:
		_pw_gen_btn.visible = not _client_only
	if _tls_encrypt_check != null:
		_tls_encrypt_check.visible = (not _client_only) and (_role_mode == 0)
		_tls_encrypt_check.set_pressed_no_signal(tls_encrypt)
	var is_local_url: bool = LocalStackManager.is_local_relay_url(relay_url)
	if _tls_self_signed_check != null:
		_tls_self_signed_check.visible = is_local_url or tls_self_signed
		_tls_self_signed_check.set_pressed_no_signal(tls_self_signed)
	if _paste_invite_btn != null:
		_paste_invite_btn.visible = _client_only or (_role_mode == 2)
	if _sec_status_lbl != null:
		_sec_status_lbl.text = str(state.get("security_status", ""))
	if _host_stack_btn != null:
		_host_stack_btn.visible = (not _client_only) and _is_host and stack_available
		_host_stack_btn.disabled = (not stack_ready) and (not stack_running)
		if stack_running:
			_host_stack_btn.text = "Stop Cloud Host" if is_cloud_host else "Stop Host Studio"
		else:
			_host_stack_btn.text = "Start Cloud Host (Blender -> Relay)" if is_cloud_host else "Start Host Studio (Relay + Blender)"
	if _connect_btn != null:
		_connect_btn.text = "Disconnect" if connected else ("Cancel Connect" if connecting else "Connect")

	var self_muted: bool = bool(state.get("self_muted", true))
	var self_speaking: bool = bool(state.get("self_speaking", false))
	var av_scale: float = clampf(float(state.get("avatar_scale", 1.0)), 0.1, 10.0)
	if _avatar_scale_lbl != null:
		_avatar_scale_lbl.text = "Avatar Scale: %.2fx" % av_scale
	if _avatar_scale_slider != null:
		_avatar_scale_slider.set_value_no_signal(av_scale)
	var users_raw: Variant = state.get("users", [])
	var users_arr: Array = users_raw if (users_raw is Array) else []
	_sync_users_section(display_name, connected, self_muted, self_speaking, users_arr)
	_syncing = false


func show_kicked_banner(reason: String) -> void:
	if _kicked_banner != null and _kicked_lbl != null:
		_kicked_lbl.text = "Removed by session host: %s" % reason
		_kicked_banner.visible = true


func clear_kicked_banner() -> void:
	if _kicked_banner != null:
		_kicked_banner.visible = false


func _build_ui(root: Control) -> void:
	var margin := MarginContainer.new()
	margin.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	margin.add_theme_constant_override(&"margin_left", 12)
	margin.add_theme_constant_override(&"margin_right", 12)
	margin.add_theme_constant_override(&"margin_top", 8)
	margin.add_theme_constant_override(&"margin_bottom", 10)
	root.add_child(margin)

	var outer_vbox := VBoxContainer.new()
	outer_vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	outer_vbox.size_flags_vertical = Control.SIZE_EXPAND_FILL
	outer_vbox.add_theme_constant_override(&"separation", 6)
	margin.add_child(outer_vbox)

	# Row 0 (Fixed Header): Title + Status + VR <-> Desktop [F9] Toggle + Close (X) Button
	var top_row := HBoxContainer.new()
	top_row.add_theme_constant_override(&"separation", 8)
	outer_vbox.add_child(top_row)

	var hdr_title := Label.new()
	hdr_title.text = "Network & Session"
	hdr_title.add_theme_font_size_override(&"font_size", 14)
	hdr_title.add_theme_color_override(&"font_color", Color(0.45, 0.92, 1.0))
	top_row.add_child(hdr_title)

	_status_lbl = Label.new()
	_status_lbl.text = "Offline"
	_status_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_status_lbl.clip_text = true
	_status_lbl.add_theme_font_size_override(&"font_size", 12)
	_status_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.78, 0.34))
	top_row.add_child(_status_lbl)

	_vr_toggle_btn = Button.new()
	_vr_toggle_btn.name = "VRDesktopModeToggleBtn"
	_vr_toggle_btn.text = "Exit VR -> Desktop [F9]"
	_vr_toggle_btn.custom_minimum_size = Vector2(150, 30)
	_vr_toggle_btn.add_theme_font_size_override(&"font_size", 11)
	var st_vr := StyleBoxFlat.new()
	st_vr.bg_color = Color(0.10, 0.34, 0.44, 0.98)
	st_vr.border_color = Color(0.32, 0.94, 1.0, 0.98)
	st_vr.set_border_width_all(2)
	st_vr.set_corner_radius_all(6)
	st_vr.content_margin_left = 8
	st_vr.content_margin_right = 8
	_vr_toggle_btn.add_theme_stylebox_override(&"normal", st_vr)
	_vr_toggle_btn.pressed.connect(func() -> void: vr_mode_toggle_requested.emit())
	top_row.add_child(_vr_toggle_btn)

	var x_close_btn := Button.new()
	x_close_btn.name = "CloseNetworkPanelBtn"
	x_close_btn.text = "X"
	x_close_btn.custom_minimum_size = Vector2(34, 30)
	x_close_btn.tooltip_text = "Close Network Panel"
	x_close_btn.add_theme_font_size_override(&"font_size", 13)
	var st_x := StyleBoxFlat.new()
	st_x.bg_color = Color(0.34, 0.12, 0.14, 0.98)
	st_x.border_color = Color(0.96, 0.36, 0.36, 0.95)
	st_x.set_border_width_all(2)
	st_x.set_corner_radius_all(6)
	x_close_btn.add_theme_stylebox_override(&"normal", st_x)
	x_close_btn.pressed.connect(func() -> void: set_panel_visible(false))
	top_row.add_child(x_close_btn)

	var scroll := ScrollContainer.new()
	scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	outer_vbox.add_child(scroll)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 6)
	scroll.add_child(vbox)

	# Kicked Banner (visible only after host removal)
	_kicked_banner = PanelContainer.new()
	_kicked_banner.name = "VRKickedBanner"
	_kicked_banner.visible = false
	var kb_st := StyleBoxFlat.new()
	kb_st.bg_color = Color(0.36, 0.10, 0.12, 0.96)
	kb_st.border_color = Color(1.0, 0.36, 0.36, 0.96)
	kb_st.set_border_width_all(2)
	kb_st.set_corner_radius_all(6)
	kb_st.content_margin_left = 8
	kb_st.content_margin_right = 8
	kb_st.content_margin_top = 6
	kb_st.content_margin_bottom = 6
	_kicked_banner.add_theme_stylebox_override(&"panel", kb_st)
	vbox.add_child(_kicked_banner)

	_kicked_lbl = Label.new()
	_kicked_lbl.text = ""
	_kicked_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_kicked_lbl.add_theme_font_size_override(&"font_size", 12)
	_kicked_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.85, 0.85))
	_kicked_banner.add_child(_kicked_lbl)

	# Row 2: Role Selector (Host Server / Client) + Local-Only Checkbox
	var role_row := HBoxContainer.new()
	role_row.add_theme_constant_override(&"separation", 6)
	vbox.add_child(role_row)

	var role_lbl := Label.new()
	role_lbl.text = "Role:"
	role_lbl.custom_minimum_size = Vector2(42, 0)
	role_lbl.add_theme_font_size_override(&"font_size", 12)
	role_row.add_child(role_lbl)

	_host_role_btn = Button.new()
	_host_role_btn.name = "RoleHostBtn"
	_host_role_btn.text = "Host Local"
	_host_role_btn.toggle_mode = true
	_host_role_btn.button_pressed = true
	_host_role_btn.custom_minimum_size = Vector2(90, 30)
	_host_role_btn.add_theme_font_size_override(&"font_size", 12)
	_host_role_btn.pressed.connect(func() -> void:
		if not _syncing and not _client_only:
			host_mode_changed.emit(0)
			role_changed.emit(true)
	)
	role_row.add_child(_host_role_btn)

	_cloud_host_role_btn = Button.new()
	_cloud_host_role_btn.name = "RoleCloudHostBtn"
	_cloud_host_role_btn.text = "Cloud Host"
	_cloud_host_role_btn.toggle_mode = true
	_cloud_host_role_btn.custom_minimum_size = Vector2(96, 30)
	_cloud_host_role_btn.add_theme_font_size_override(&"font_size", 12)
	_cloud_host_role_btn.pressed.connect(func() -> void:
		if not _syncing and not _client_only:
			host_mode_changed.emit(1)
			role_changed.emit(true)
	)
	role_row.add_child(_cloud_host_role_btn)

	_client_role_btn = Button.new()
	_client_role_btn.name = "RoleClientBtn"
	_client_role_btn.text = "Client"
	_client_role_btn.toggle_mode = true
	_client_role_btn.custom_minimum_size = Vector2(72, 30)
	_client_role_btn.add_theme_font_size_override(&"font_size", 12)
	_client_role_btn.pressed.connect(func() -> void:
		if not _syncing:
			host_mode_changed.emit(2)
			role_changed.emit(false)
	)
	role_row.add_child(_client_role_btn)

	_local_only_check = CheckBox.new()
	_local_only_check.name = "LocalOnlyCheck"
	_local_only_check.text = "Local Only (127.0.0.1)"
	_local_only_check.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_local_only_check.clip_text = true
	_local_only_check.button_pressed = true
	_local_only_check.add_theme_font_size_override(&"font_size", 12)
	_local_only_check.toggled.connect(func(on: bool) -> void:
		if not _syncing:
			local_only_toggled.emit(on)
	)
	role_row.add_child(_local_only_check)

	# Row 3: Shareable Host Credentials Banner
	_share_box = PanelContainer.new()
	var sh_st := StyleBoxFlat.new()
	sh_st.bg_color = Color(0.06, 0.14, 0.22, 0.96)
	sh_st.border_color = Color(0.28, 0.92, 0.78, 0.85)
	sh_st.set_border_width_all(1)
	sh_st.set_corner_radius_all(6)
	sh_st.content_margin_left = 8
	sh_st.content_margin_right = 8
	sh_st.content_margin_top = 5
	sh_st.content_margin_bottom = 5
	_share_box.add_theme_stylebox_override(&"panel", sh_st)
	vbox.add_child(_share_box)

	var share_h := HBoxContainer.new()
	share_h.add_theme_constant_override(&"separation", 8)
	_share_box.add_child(share_h)

	_share_url_lbl = Label.new()
	_share_url_lbl.text = "Share URL: wss://127.0.0.1:8765"
	_share_url_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_share_url_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_share_url_lbl.add_theme_font_size_override(&"font_size", 11)
	_share_url_lbl.add_theme_color_override(&"font_color", Color(0.45, 0.95, 1.0))
	share_h.add_child(_share_url_lbl)

	_copy_url_btn = Button.new()
	_copy_url_btn.text = "Copy URL"
	_copy_url_btn.custom_minimum_size = Vector2(82, 28)
	_copy_url_btn.add_theme_font_size_override(&"font_size", 11)
	_copy_url_btn.pressed.connect(func() -> void: copy_share_url_requested.emit())
	share_h.add_child(_copy_url_btn)

	_dep_lbl = Label.new()
	_dep_lbl.text = ""
	_dep_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_dep_lbl.add_theme_font_size_override(&"font_size", 11)
	_dep_lbl.add_theme_color_override(&"font_color", Color(0.76, 0.88, 0.96))
	vbox.add_child(_dep_lbl)

	# Row 4: Relay Server URL (+ VR Keyboard button)
	var url_row := HBoxContainer.new()
	url_row.add_theme_constant_override(&"separation", 6)
	vbox.add_child(url_row)

	var url_lbl := Label.new()
	url_lbl.text = "URL:"
	url_lbl.custom_minimum_size = Vector2(46, 0)
	url_lbl.add_theme_font_size_override(&"font_size", 12)
	url_row.add_child(url_lbl)

	_url_edit = LineEdit.new()
	_url_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_url_edit.custom_minimum_size = Vector2(0, 30)
	_url_edit.add_theme_font_size_override(&"font_size", 12)
	_url_edit.placeholder_text = "wss://192.168.1.50:8765 or ws://127.0.0.1:8765"
	_url_edit.text_changed.connect(func(txt: String) -> void:
		if not _syncing:
			url_changed.emit(txt)
	)
	url_row.add_child(_url_edit)

	var url_kb := Button.new()
	url_kb.text = "KB"
	url_kb.custom_minimum_size = Vector2(40, 30)
	url_kb.add_theme_font_size_override(&"font_size", 11)
	url_kb.pressed.connect(func() -> void:
		keyboard_requested.emit("net_url", "Relay Server URL (wss://host:8765):", _url_edit.text)
	)
	url_row.add_child(url_kb)

	# Row 5: Room + Display Name (+ VR Keyboard buttons)
	var id_row := HBoxContainer.new()
	id_row.add_theme_constant_override(&"separation", 6)
	vbox.add_child(id_row)

	var rm_lbl := Label.new()
	rm_lbl.text = "Room:"
	rm_lbl.custom_minimum_size = Vector2(46, 0)
	rm_lbl.add_theme_font_size_override(&"font_size", 12)
	id_row.add_child(rm_lbl)

	_room_edit = LineEdit.new()
	_room_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_room_edit.custom_minimum_size = Vector2(0, 30)
	_room_edit.add_theme_font_size_override(&"font_size", 12)
	_room_edit.placeholder_text = "studio"
	_room_edit.text_changed.connect(func(txt: String) -> void:
		if not _syncing:
			room_changed.emit(txt)
	)
	id_row.add_child(_room_edit)

	var rm_kb := Button.new()
	rm_kb.text = "KB"
	rm_kb.custom_minimum_size = Vector2(36, 30)
	rm_kb.add_theme_font_size_override(&"font_size", 11)
	rm_kb.pressed.connect(func() -> void:
		keyboard_requested.emit("net_room", "Room Name:", _room_edit.text)
	)
	id_row.add_child(rm_kb)

	var nm_lbl := Label.new()
	nm_lbl.text = "Name:"
	nm_lbl.custom_minimum_size = Vector2(46, 0)
	nm_lbl.add_theme_font_size_override(&"font_size", 12)
	id_row.add_child(nm_lbl)

	_name_edit = LineEdit.new()
	_name_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_name_edit.custom_minimum_size = Vector2(0, 30)
	_name_edit.add_theme_font_size_override(&"font_size", 12)
	_name_edit.placeholder_text = "Display Name"
	_name_edit.text_changed.connect(func(txt: String) -> void:
		if not _syncing:
			display_name_changed.emit(txt)
	)
	id_row.add_child(_name_edit)

	var nm_kb := Button.new()
	nm_kb.text = "KB"
	nm_kb.custom_minimum_size = Vector2(36, 30)
	nm_kb.add_theme_font_size_override(&"font_size", 11)
	nm_kb.pressed.connect(func() -> void:
		keyboard_requested.emit("net_name", "Display Name:", _name_edit.text)
	)
	id_row.add_child(nm_kb)

	# Row 6: Secure Session Password + Show + Gen + Copy + KB
	var pw_row := HBoxContainer.new()
	pw_row.add_theme_constant_override(&"separation", 5)
	vbox.add_child(pw_row)

	var pw_lbl := Label.new()
	pw_lbl.text = "Pass:"
	pw_lbl.custom_minimum_size = Vector2(46, 0)
	pw_lbl.add_theme_font_size_override(&"font_size", 12)
	pw_row.add_child(pw_lbl)

	_password_edit = LineEdit.new()
	_password_edit.secret = true
	_password_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_password_edit.custom_minimum_size = Vector2(0, 30)
	_password_edit.add_theme_font_size_override(&"font_size", 12)
	_password_edit.placeholder_text = "Host Session Password"
	_password_edit.text_changed.connect(func(txt: String) -> void:
		if not _syncing:
			password_changed.emit(txt)
	)
	pw_row.add_child(_password_edit)

	_pw_show_btn = Button.new()
	_pw_show_btn.text = "Show"
	_pw_show_btn.toggle_mode = true
	_pw_show_btn.custom_minimum_size = Vector2(52, 30)
	_pw_show_btn.add_theme_font_size_override(&"font_size", 11)
	_pw_show_btn.toggled.connect(func(on: bool) -> void:
		_password_edit.secret = not on
		_pw_show_btn.text = "Hide" if on else "Show"
	)
	pw_row.add_child(_pw_show_btn)

	_pw_gen_btn = Button.new()
	_pw_gen_btn.text = "Gen"
	_pw_gen_btn.tooltip_text = "Generate random host password"
	_pw_gen_btn.custom_minimum_size = Vector2(48, 30)
	_pw_gen_btn.add_theme_font_size_override(&"font_size", 11)
	_pw_gen_btn.pressed.connect(func() -> void:
		if _client_only:
			return
		_password_edit.secret = false
		_pw_show_btn.set_pressed_no_signal(true)
		_pw_show_btn.text = "Hide"
		generate_password_requested.emit()
	)
	pw_row.add_child(_pw_gen_btn)

	var pw_copy_btn := Button.new()
	pw_copy_btn.text = "Copy"
	pw_copy_btn.custom_minimum_size = Vector2(52, 30)
	pw_copy_btn.add_theme_font_size_override(&"font_size", 11)
	pw_copy_btn.pressed.connect(func() -> void: copy_password_requested.emit())
	pw_row.add_child(pw_copy_btn)

	var pw_kb := Button.new()
	pw_kb.text = "KB"
	pw_kb.custom_minimum_size = Vector2(36, 30)
	pw_kb.add_theme_font_size_override(&"font_size", 11)
	pw_kb.pressed.connect(func() -> void:
		keyboard_requested.emit("net_password", "Session Password:", _password_edit.text)
	)
	pw_row.add_child(pw_kb)

	# Row 7: TLS Encryption Checkboxes
	var tls_row := HBoxContainer.new()
	tls_row.add_theme_constant_override(&"separation", 12)
	vbox.add_child(tls_row)

	_tls_encrypt_check = CheckBox.new()
	_tls_encrypt_check.text = "Encrypt Traffic (TLS wss://)"
	_tls_encrypt_check.button_pressed = true
	_tls_encrypt_check.add_theme_font_size_override(&"font_size", 12)
	_tls_encrypt_check.toggled.connect(func(on: bool) -> void:
		if not _syncing:
			tls_encrypt_toggled.emit(on)
	)
	tls_row.add_child(_tls_encrypt_check)

	_tls_self_signed_check = CheckBox.new()
	_tls_self_signed_check.text = "Self-Signed Cert (LAN)"
	_tls_self_signed_check.button_pressed = true
	_tls_self_signed_check.add_theme_font_size_override(&"font_size", 12)
	_tls_self_signed_check.toggled.connect(func(on: bool) -> void:
		if not _syncing:
			tls_self_signed_toggled.emit(on)
	)
	tls_row.add_child(_tls_self_signed_check)

	_paste_invite_btn = Button.new()
	_paste_invite_btn.name = "VRPasteInviteBtn"
	_paste_invite_btn.text = "Paste Invite"
	_paste_invite_btn.custom_minimum_size = Vector2(96, 28)
	_paste_invite_btn.add_theme_font_size_override(&"font_size", 11)
	_paste_invite_btn.visible = false
	_paste_invite_btn.pressed.connect(func() -> void: paste_invite_requested.emit())
	tls_row.add_child(_paste_invite_btn)

	_sec_status_lbl = Label.new()
	_sec_status_lbl.name = "VRSecurityStatusLabel"
	_sec_status_lbl.text = ""
	_sec_status_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_sec_status_lbl.add_theme_font_size_override(&"font_size", 11)
	_sec_status_lbl.add_theme_color_override(&"font_color", Color(0.54, 0.88, 0.78))
	vbox.add_child(_sec_status_lbl)

	# Row 8: Primary Action Buttons (Start/Stop Host, Connect/Disconnect, Close)
	var act_row := HBoxContainer.new()
	act_row.add_theme_constant_override(&"separation", 8)
	vbox.add_child(act_row)

	_host_stack_btn = Button.new()
	_host_stack_btn.name = "VRStartHostBtn"
	_host_stack_btn.text = "Start Host Studio (Relay + Blender)"
	_host_stack_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_host_stack_btn.custom_minimum_size = Vector2(0, 36)
	_host_stack_btn.add_theme_font_size_override(&"font_size", 12)
	var st_host := StyleBoxFlat.new()
	st_host.bg_color = Color(0.10, 0.42, 0.34, 0.98)
	st_host.border_color = Color(0.28, 0.96, 0.72, 0.95)
	st_host.set_border_width_all(1)
	st_host.set_corner_radius_all(6)
	_host_stack_btn.add_theme_stylebox_override(&"normal", st_host)
	_host_stack_btn.pressed.connect(func() -> void: start_stop_host_requested.emit())
	act_row.add_child(_host_stack_btn)

	_connect_btn = Button.new()
	_connect_btn.name = "VRConnectToggleBtn"
	_connect_btn.text = "Connect"
	_connect_btn.custom_minimum_size = Vector2(112, 36)
	_connect_btn.add_theme_font_size_override(&"font_size", 12)
	_connect_btn.pressed.connect(func() -> void: connect_toggle_requested.emit())
	act_row.add_child(_connect_btn)

	var close_btn := Button.new()
	close_btn.text = "Close"
	close_btn.custom_minimum_size = Vector2(74, 36)
	close_btn.add_theme_font_size_override(&"font_size", 12)
	close_btn.pressed.connect(func() -> void: set_panel_visible(false))
	act_row.add_child(close_btn)

	# Row 9: Collaboration / Avatar Scale Controls
	vbox.add_child(HSeparator.new())

	var scale_hdr := HBoxContainer.new()
	scale_hdr.add_theme_constant_override(&"separation", 8)
	vbox.add_child(scale_hdr)

	_avatar_scale_lbl = Label.new()
	_avatar_scale_lbl.name = "VRAvatarScaleLabel"
	_avatar_scale_lbl.text = "Avatar Scale: 1.00x"
	_avatar_scale_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_avatar_scale_lbl.add_theme_font_size_override(&"font_size", 12)
	_avatar_scale_lbl.add_theme_color_override(&"font_color", Color(0.45, 0.92, 1.0))
	scale_hdr.add_child(_avatar_scale_lbl)

	var scale_reset_btn := Button.new()
	scale_reset_btn.name = "VRAvatarScaleResetBtn"
	scale_reset_btn.text = "Reset"
	scale_reset_btn.custom_minimum_size = Vector2(68, 28)
	scale_reset_btn.add_theme_font_size_override(&"font_size", 11)
	scale_reset_btn.pressed.connect(func() -> void: avatar_scale_changed.emit(1.0))
	scale_hdr.add_child(scale_reset_btn)

	_avatar_scale_slider = HSlider.new()
	_avatar_scale_slider.name = "VRAvatarScaleSlider"
	_avatar_scale_slider.min_value = 0.1
	_avatar_scale_slider.max_value = 10.0
	_avatar_scale_slider.step = 0.05
	_avatar_scale_slider.value = 1.0
	_avatar_scale_slider.custom_minimum_size = Vector2(0, 26)
	_avatar_scale_slider.value_changed.connect(func(v: float) -> void:
		if not _syncing:
			avatar_scale_changed.emit(float(v))
	)
	vbox.add_child(_avatar_scale_slider)

	var preset_row := HBoxContainer.new()
	preset_row.add_theme_constant_override(&"separation", 5)
	vbox.add_child(preset_row)
	for preset_val in AVATAR_SCALE_PRESETS:
		var p_btn := Button.new()
		p_btn.name = "VRAvatarPreset_%s" % str(preset_val).replace(".", "_")
		p_btn.text = "%.2fx" % preset_val if preset_val < 0.4 else "%.1fx" % preset_val
		p_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		p_btn.custom_minimum_size = Vector2(0, 28)
		p_btn.add_theme_font_size_override(&"font_size", 11)
		p_btn.pressed.connect(func(pv: float = preset_val) -> void:
			avatar_scale_changed.emit(pv)
		)
		preset_row.add_child(p_btn)

	# Row 10: Logged-In Users, Host Kick, UI Visibility & Built-In Voice Chat Controls
	vbox.add_child(HSeparator.new())

	var users_hdr := HBoxContainer.new()
	users_hdr.add_theme_constant_override(&"separation", 8)
	vbox.add_child(users_hdr)

	var users_title := Label.new()
	users_title.text = "Logged-In Users & Voice Chat"
	users_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	users_title.add_theme_font_size_override(&"font_size", 12)
	users_title.add_theme_color_override(&"font_color", Color(0.45, 0.92, 1.0))
	users_hdr.add_child(users_title)

	_users_count_lbl = Label.new()
	_users_count_lbl.text = "1 online"
	_users_count_lbl.add_theme_font_size_override(&"font_size", 11)
	_users_count_lbl.add_theme_color_override(&"font_color", Color(0.70, 0.84, 0.94))
	users_hdr.add_child(_users_count_lbl)

	var self_row := HBoxContainer.new()
	self_row.add_theme_constant_override(&"separation", 8)
	vbox.add_child(self_row)

	_self_user_lbl = Label.new()
	_self_user_lbl.text = "You (Artist)"
	_self_user_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_self_user_lbl.clip_text = true
	_self_user_lbl.add_theme_font_size_override(&"font_size", 12)
	_self_user_lbl.add_theme_color_override(&"font_color", Color(0.86, 0.96, 1.0))
	self_row.add_child(_self_user_lbl)

	_self_mute_btn = Button.new()
	_self_mute_btn.name = "VRVoiceSelfMuteBtn"
	_self_mute_btn.text = "Mic: Muted"
	_self_mute_btn.toggle_mode = true
	_self_mute_btn.button_pressed = true
	_self_mute_btn.custom_minimum_size = Vector2(118, 30)
	_self_mute_btn.add_theme_font_size_override(&"font_size", 11)
	_self_mute_btn.toggled.connect(func(on: bool) -> void:
		if not _syncing:
			self_mute_toggled.emit(on)
	)
	self_row.add_child(_self_mute_btn)

	_users_list_box = VBoxContainer.new()
	_users_list_box.name = "VRLoggedInUsersList"
	_users_list_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_users_list_box.add_theme_constant_override(&"separation", 5)
	vbox.add_child(_users_list_box)


func _apply_voice_btn_style(btn: Button, active_green: bool, danger_red: bool = false) -> void:
	if btn == null:
		return
	var st := StyleBoxFlat.new()
	if danger_red:
		st.bg_color = Color(0.36, 0.14, 0.16, 0.95)
		st.border_color = Color(0.95, 0.42, 0.42, 0.92)
	elif active_green:
		st.bg_color = Color(0.10, 0.38, 0.28, 0.96)
		st.border_color = Color(0.30, 0.94, 0.68, 0.95)
	else:
		st.bg_color = Color(0.14, 0.18, 0.26, 0.95)
		st.border_color = Color(0.42, 0.56, 0.72, 0.85)
	st.set_border_width_all(1)
	st.set_corner_radius_all(5)
	btn.add_theme_stylebox_override(&"normal", st)
	btn.add_theme_stylebox_override(&"pressed", st)


func _sync_users_section(display_name: String, _connected: bool, self_muted: bool, self_speaking: bool, users: Array) -> void:
	if _users_count_lbl != null:
		_users_count_lbl.text = "%d remote • %d total" % [users.size(), users.size() + 1]
	if _self_user_lbl != null:
		var spk_tag: String = " • LIVE" if (self_speaking and not self_muted) else ""
		_self_user_lbl.text = "You (%s)%s" % [display_name, spk_tag]
	if _self_mute_btn != null:
		_self_mute_btn.set_pressed_no_signal(self_muted)
		_self_mute_btn.text = "Mic: Muted" if self_muted else "Mic: LIVE"
		_apply_voice_btn_style(_self_mute_btn, not self_muted, false)

	if _users_list_box == null:
		return
	var sig_parts: Array[String] = []
	for u in users:
		if not (u is Dictionary):
			continue
		var ud: Dictionary = u
		sig_parts.append("%s|%s|%s|%s|%s|%s|%s|%s|%s|%.2f" % [
			str(ud.get("peer_id", "")),
			str(ud.get("name", "Peer")),
			str(ud.get("mode", "DESKTOP")),
			str(ud.get("color", "#4CC9F0")),
			"1" if bool(ud.get("is_host", false)) else "0",
			"1" if _local_session_host else "0",
			"1" if bool(ud.get("ui_hidden", false)) else "0",
			"1" if bool(ud.get("voice_muted", false)) else "0",
			"1" if bool(ud.get("speaking", false)) else "0",
			float(ud.get("avatar_scale", 1.0)),
		])
	var sig: String = ";".join(sig_parts)
	if sig == _last_users_sig:
		return
	_last_users_sig = sig

	for ch in _users_list_box.get_children():
		_users_list_box.remove_child(ch)
		ch.queue_free()

	if users.is_empty():
		var empty_lbl := Label.new()
		empty_lbl.name = "VREmptyUsersLabel"
		empty_lbl.text = "No other users currently in room"
		empty_lbl.add_theme_font_size_override(&"font_size", 11)
		empty_lbl.add_theme_color_override(&"font_color", Color(0.64, 0.74, 0.84))
		_users_list_box.add_child(empty_lbl)
		return

	for u in users:
		if not (u is Dictionary):
			continue
		var ud: Dictionary = u
		var pid: String = str(ud.get("peer_id", ""))
		if pid.is_empty():
			continue
		var safe_pid: String = pid.validate_node_name()
		var uname: String = str(ud.get("name", "Peer"))
		var peer_is_host: bool = bool(ud.get("is_host", false))
		var p_scale: float = float(ud.get("avatar_scale", 1.0))
		var mode_tag: String = "VR" if str(ud.get("mode", "DESKTOP")).to_upper() == "VR" else "PC"
		var host_tag: String = " [HOST]" if peer_is_host else ""
		var ucol: Color = Color.from_string(str(ud.get("color", "#4CC9F0")), Color(0.3, 0.8, 1.0))
		var ui_hidden: bool = bool(ud.get("ui_hidden", false))
		var v_muted: bool = bool(ud.get("voice_muted", false))
		var speaking: bool = bool(ud.get("speaking", false)) and (not v_muted)

		var row := HBoxContainer.new()
		row.name = "VRUserRow_" + safe_pid
		row.add_theme_constant_override(&"separation", 6)
		_users_list_box.add_child(row)

		var swatch := ColorRect.new()
		swatch.color = ucol
		swatch.custom_minimum_size = Vector2(10, 22)
		row.add_child(swatch)

		var info_lbl := Label.new()
		info_lbl.text = "%s%s [%s] • %.2fx%s" % [uname, host_tag, mode_tag, p_scale, " • Speaking" if speaking else ""]
		info_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		info_lbl.clip_text = true
		info_lbl.add_theme_font_size_override(&"font_size", 11)
		info_lbl.add_theme_color_override(&"font_color", Color(0.32, 0.98, 0.72) if speaking else Color(0.88, 0.94, 1.0))
		row.add_child(info_lbl)

		var ui_btn := Button.new()
		ui_btn.name = "VRUserUIBtn_" + safe_pid
		ui_btn.toggle_mode = true
		ui_btn.button_pressed = ui_hidden
		ui_btn.text = "UI: Hidden" if ui_hidden else "UI: Shown"
		ui_btn.custom_minimum_size = Vector2(88, 28)
		ui_btn.add_theme_font_size_override(&"font_size", 11)
		_apply_voice_btn_style(ui_btn, not ui_hidden, ui_hidden)
		ui_btn.toggled.connect(_on_vr_user_ui_toggled.bind(pid))
		row.add_child(ui_btn)

		var mute_btn := Button.new()
		mute_btn.name = "VRUserMuteBtn_" + safe_pid
		mute_btn.toggle_mode = true
		mute_btn.button_pressed = v_muted
		mute_btn.text = "Muted" if v_muted else "Mute"
		mute_btn.custom_minimum_size = Vector2(72, 28)
		mute_btn.add_theme_font_size_override(&"font_size", 11)
		_apply_voice_btn_style(mute_btn, not v_muted, v_muted)
		mute_btn.toggled.connect(_on_vr_user_mute_toggled.bind(pid))
		row.add_child(mute_btn)

		if _local_session_host and not peer_is_host:
			var kick_btn := Button.new()
			kick_btn.name = "VRUserKickBtn_" + safe_pid
			kick_btn.text = "Kick"
			kick_btn.custom_minimum_size = Vector2(74, 28)
			kick_btn.add_theme_font_size_override(&"font_size", 11)
			_apply_voice_btn_style(kick_btn, false, true)
			kick_btn.pressed.connect(_on_vr_user_kick_pressed.bind(pid, kick_btn))
			row.add_child(kick_btn)


func _on_vr_user_ui_toggled(on: bool, target_pid: String) -> void:
	if not _syncing:
		peer_ui_hidden_toggled.emit(target_pid, on)


func _on_vr_user_mute_toggled(on: bool, target_pid: String) -> void:
	if not _syncing:
		peer_voice_mute_toggled.emit(target_pid, on)


func _on_vr_user_kick_pressed(target_pid: String, btn: Button) -> void:
	if _syncing:
		return
	var now_ms: int = Time.get_ticks_msec()
	var deadline: int = int(_kick_confirm_deadline.get(target_pid, 0))
	if now_ms <= deadline:
		_kick_confirm_deadline.erase(target_pid)
		kick_peer_requested.emit(target_pid)
	else:
		_kick_confirm_deadline[target_pid] = now_ms + 3500
		if is_instance_valid(btn):
			btn.text = "Confirm?"
