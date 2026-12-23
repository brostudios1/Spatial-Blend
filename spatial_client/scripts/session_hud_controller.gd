extends RefCounted
class_name SpatialSessionHUDController

## Manages session connection HUD, invite parsing, role toggles, peer list, and relay lifecycle.

var m: Node = null
var _last_connected_session_key: String = ""


func _init(main_node: Node) -> void:
	m = main_node


func _refresh_local_stack_ui(deps: Dictionary) -> void:
	if m._dep_status_lbl == null:
		return
	var b_ok: bool = bool(deps.get("blender_found", false))
	var p_ok: bool = bool(deps.get("python_found", false))
	var s_ok: bool = bool(deps.get("scripts_found", false))
	var b_tag: String = "Blender: Found (%s)" % str(deps.get("blender_path", "")).get_file() if b_ok else "Blender: Missing (5.3+ required)"
	var p_src: String = "Bundled w/ Blender" if str(deps.get("python_source", "")) == "blender_bundled" else "System Python"
	var p_tag: String = "Relay Runtime: %s" % p_src if p_ok else "Relay Runtime: Python Missing"
	if not s_ok:
		m._dep_status_lbl.text = "Remote-Only Client Mode (local relay_server/ not bundled here)"
		m._dep_status_lbl.add_theme_color_override(&"font_color", Color(0.82, 0.80, 0.62))
	elif b_ok and p_ok:
		m._dep_status_lbl.text = "%s • %s" % [b_tag, p_tag]
		m._dep_status_lbl.add_theme_color_override(&"font_color", Color(0.32, 0.94, 0.68))
	else:
		m._dep_status_lbl.text = "%s • %s\n%s" % [b_tag, p_tag, m.local_stack.get_install_hint_text()]
		m._dep_status_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.72, 0.30))
	if m._dep_setup_row != null:
		m._dep_setup_row.visible = s_ok and (not b_ok or not p_ok)
	if m._local_start_btn != null:
		m._local_start_btn.visible = s_ok
		m._local_start_btn.disabled = not (b_ok and p_ok and s_ok)
	m._refresh_connection_role_ui()


func _is_client_only_build() -> bool:
	return m._client_only_override or LocalStackManager.is_standalone_vr_client()


func _get_role_mode() -> int:
	if m._is_client_only_build():
		return 2
	return m._role_option.selected if m._role_option != null else 0


func _is_cloud_host_role() -> bool:
	return m._get_role_mode() == 1


func _is_host_role_selected() -> bool:
	return m._get_role_mode() != 2


func _get_share_relay_url() -> String:
	if m._is_cloud_host_role():
		var cloud_u: String = m._url_edit.text.strip_edges() if m._url_edit != null else ""
		return cloud_u if not cloud_u.is_empty() else "wss://spatialblend-relay.fly.dev"
	var port: int = m.local_stack.parse_port_from_url(m._url_edit.text) if (m.local_stack != null and m._url_edit != null) else 8765
	var scheme: String = "wss" if (m._tls_encrypt_check == null or m._tls_encrypt_check.button_pressed) else "ws"
	var ip: String = "127.0.0.1" if (m._local_only_check != null and m._local_only_check.button_pressed) else LocalStackManager.get_primary_lan_ip()
	return "%s://%s:%d" % [scheme, ip, port]


func _get_share_invite_text() -> String:
	var u: String = m._get_share_relay_url()
	var rm: String = m._room_edit.text.strip_edges() if m._room_edit != null else m.DEFAULT_ROOM
	var pw: String = m._password_edit.text.strip_edges() if m._password_edit != null else ""
	if pw.is_empty():
		return "Relay: %s | Room: %s" % [u, rm]
	return "Relay: %s | Room: %s | Password: %s" % [u, rm, pw]


func _get_security_status_text() -> String:
	var u: String = m._url_edit.text.strip_edges().to_lower() if m._url_edit != null else m.DEFAULT_RELAY_URL
	var is_local: bool = LocalStackManager.is_local_relay_url(u)
	var pw_on: bool = (m._password_edit != null and not m._password_edit.text.strip_edges().is_empty())
	var auth_tag: String = " + HMAC Room Password" if pw_on else " (add a Room Password)"
	if u.begins_with("wss://"):
		if is_local:
			return "Encryption: Local Self-Signed TLS (wss://)%s" % auth_tag
		return "Encryption: Cloud TLS (port 443)%s" % auth_tag
	if is_local:
		return "Encryption: Off (127.0.0.1 loopback only)%s" % auth_tag
	return "Warning: Unencrypted ws:// — use wss:// over the internet"


func _parse_and_apply_invite_text(raw_text: String) -> bool:
	var txt: String = raw_text.strip_edges()
	if txt.is_empty():
		return false
	txt = txt.replace("`", "").replace("\r", "\n").replace("\n", "|")
	var parsed_url: String = ""
	var parsed_room: String = ""
	var parsed_pw: String = ""
	for seg in txt.split("|"):
		var s: String = seg.strip_edges()
		if s.is_empty():
			continue
		var sl: String = s.to_lower()
		if sl.begins_with("relay:"):
			parsed_url = s.substr(6).strip_edges()
		elif sl.begins_with("url:"):
			parsed_url = s.substr(4).strip_edges()
		elif sl.begins_with("room:"):
			parsed_room = s.substr(5).strip_edges()
		elif sl.begins_with("password:"):
			parsed_pw = s.substr(9).strip_edges()
		elif sl.begins_with("pass:"):
			parsed_pw = s.substr(5).strip_edges()
		elif parsed_url.is_empty() and (sl.begins_with("wss://") or sl.begins_with("ws://") or sl.begins_with("https://") or sl.begins_with("http://")):
			parsed_url = s
	if parsed_url.is_empty():
		return false
	if parsed_url.to_lower().begins_with("https://"):
		parsed_url = "wss://" + parsed_url.substr(8)
	elif parsed_url.to_lower().begins_with("http://"):
		parsed_url = "ws://" + parsed_url.substr(7)
	parsed_url = parsed_url.rstrip("/")
	if m._url_edit != null:
		m._url_edit.text = parsed_url
	if not parsed_room.is_empty() and m._room_edit != null:
		m._room_edit.text = parsed_room
	if not parsed_pw.is_empty() and m._password_edit != null:
		m._password_edit.text = parsed_pw
	if m._tls_self_signed_check != null and not LocalStackManager.is_local_relay_url(parsed_url):
		m._tls_self_signed_check.set_pressed_no_signal(false)
	m._refresh_connection_role_ui()
	return true


func _refresh_connection_role_ui() -> void:
	var client_only: bool = m._is_client_only_build()
	if client_only and m._role_option != null and m._role_option.item_count >= 3:
		m._role_option.select(2)
		m._role_option.disabled = true
	elif m._role_option != null:
		m._role_option.disabled = false
	var mode_idx: int = m._get_role_mode()
	var is_host: bool = (mode_idx != 2)
	var is_local_host: bool = (mode_idx == 0)
	var is_cloud_host: bool = (mode_idx == 1)
	var local_only: bool = m._local_only_check != null and m._local_only_check.button_pressed
	var running: bool = m.local_stack != null and m.local_stack.is_stack_running()

	if mode_idx != m._prev_role_mode:
		m._prev_role_mode = mode_idx
		if m._url_edit != null:
			if (is_cloud_host or not is_host) and LocalStackManager.is_local_relay_url(m._url_edit.text):
				m._url_edit.text = "wss://spatialblend-relay.fly.dev"
			elif is_local_host and not LocalStackManager.is_local_relay_url(m._url_edit.text):
				m._url_edit.text = m.DEFAULT_RELAY_URL
		if m._tls_self_signed_check != null:
			m._tls_self_signed_check.set_pressed_no_signal(is_local_host)

	var url_now: String = m._url_edit.text.strip_edges() if m._url_edit != null else m.DEFAULT_RELAY_URL
	var is_local_url: bool = LocalStackManager.is_local_relay_url(url_now)
	if m._local_only_check != null:
		m._local_only_check.visible = is_local_host
	if m._local_row != null:
		m._local_row.visible = is_host
	if m._local_start_btn != null:
		if running:
			m._local_start_btn.text = "Stop Cloud Host" if is_cloud_host else "Stop Host Studio"
		else:
			m._local_start_btn.text = "Start Cloud Host (Blender -> Relay)" if is_cloud_host else "Start Host Studio (Relay + Blender)"
	if m._share_url_row != null:
		m._share_url_row.visible = (is_local_host and not local_only) or is_cloud_host
	if m._share_url_lbl != null:
		if is_cloud_host:
			var rm_txt: String = m._room_edit.text.strip_edges() if m._room_edit != null else m.DEFAULT_ROOM
			m._share_url_lbl.text = "Cloud Invite: %s • %s" % [m._get_share_relay_url(), rm_txt]
		else:
			m._share_url_lbl.text = "LAN URL (Same Wi-Fi Only): %s" % m._get_share_relay_url()
	if m._copy_url_btn != null:
		m._copy_url_btn.text = "Copy Invite" if is_cloud_host else "Copy LAN URL"
	if m._paste_invite_btn != null:
		m._paste_invite_btn.visible = (mode_idx == 2)
	if m._url_edit != null:
		m._url_edit.editable = (not is_local_host) or (not local_only)
		m._url_edit.placeholder_text = "wss://spatialblend-relay.fly.dev" if not is_local_host else "wss://127.0.0.1:8765"
	if m._password_edit != null:
		m._password_edit.placeholder_text = "Room Password (auto)" if is_cloud_host else ("Host Password (opt)" if is_local_host else "Enter Room Password")
	if m._tls_encrypt_check != null:
		m._tls_encrypt_check.visible = is_local_host
	if m._tls_self_signed_check != null:
		m._tls_self_signed_check.visible = is_local_url or m._tls_self_signed_check.button_pressed
		if not is_local_url and url_now.to_lower().begins_with("wss://"):
			m._tls_self_signed_check.set_pressed_no_signal(false)
			m._tls_self_signed_check.visible = false
	if m._sec_status_lbl != null:
		m._sec_status_lbl.text = m._get_security_status_text()
		var warn_ws: bool = (not is_local_url) and (not url_now.to_lower().begins_with("wss://"))
		m._sec_status_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.70, 0.28) if warn_ws else Color(0.54, 0.88, 0.78))
	m._sync_network_panel_ui()
	_refresh_blender_gui_ui()


func _sync_network_panel_ui() -> void:
	if m.network_panel == null:
		return
	var deps: Dictionary = m.local_stack.get_last_dependencies() if m.local_stack != null else {}
	var status_txt: String = m._status_pill.text if m._status_pill != null else "Offline"
	var dep_txt: String = m._dep_status_lbl.text if m._dep_status_lbl != null else ""
	var client_only: bool = m._is_client_only_build()
	m.network_panel.sync_state({
		"client_only": client_only,
		"role_mode": m._get_role_mode(),
		"is_host": m._is_host_role_selected(),
		"is_session_host": m.network != null and m.network.is_session_host,
		"is_vr_mode": m._is_vr_mode,
		"local_only": m._local_only_check != null and m._local_only_check.button_pressed,
		"connected": m.network != null and m.network.is_connected_and_ready(),
		"connecting": m.network != null and m.network.is_active_or_connecting() and not m.network.is_connected_and_ready(),
		"security_status": m._get_security_status_text(),
		"stack_running": (not client_only) and m.local_stack != null and m.local_stack.is_stack_running(),
		"stack_available": (not client_only) and bool(deps.get("scripts_found", false)),
		"stack_ready": (not client_only) and bool(deps.get("ready", false)),
		"status_text": status_txt,
		"dep_text": dep_txt,
		"share_url": m._get_share_relay_url(),
		"relay_url": m._url_edit.text if m._url_edit != null else m.DEFAULT_RELAY_URL,
		"room": m._room_edit.text if m._room_edit != null else m.DEFAULT_ROOM,
		"display_name": m._name_edit.text if m._name_edit != null else "Artist",
		"password": m._password_edit.text if m._password_edit != null else "",
		"tls_encrypt": m._tls_encrypt_check == null or m._tls_encrypt_check.button_pressed,
		"tls_self_signed": m._tls_self_signed_check == null or m._tls_self_signed_check.button_pressed,
		"self_muted": m.voice_chat.is_self_muted() if m.voice_chat != null else true,
		"self_speaking": m.voice_chat.is_self_speaking() if m.voice_chat != null else false,
		"avatar_scale": m._local_avatar_scale,
		"users": m._build_logged_in_users_snapshot(),
	})


func _build_logged_in_users_snapshot() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if m.peer_presence == null:
		return out
	for u in m.peer_presence.get_peer_list():
		var pid: String = str(u.get("peer_id", ""))
		if pid.is_empty():
			continue
		var entry: Dictionary = u.duplicate()
		entry["ui_hidden"] = m._hidden_peer_ui.has(pid)
		entry["voice_muted"] = m.voice_chat.is_peer_muted(pid) if m.voice_chat != null else false
		entry["speaking"] = m.voice_chat.is_peer_speaking(pid) if m.voice_chat != null else false
		out.append(entry)
	return out


func _set_self_voice_muted(muted: bool) -> void:
	if m.voice_chat != null:
		m.voice_chat.set_self_muted(muted)
	m._refresh_logged_in_users_ui(true)
	m._show_toast("Voice Mic: Muted" if muted else "Voice Mic: LIVE", Color(0.70, 0.80, 0.90) if muted else Color(0.30, 0.96, 0.70))


func _set_peer_ui_hidden(peer_id: String, hidden: bool) -> void:
	if peer_id.is_empty():
		return
	if hidden:
		m._hidden_peer_ui[peer_id] = true
	else:
		m._hidden_peer_ui.erase(peer_id)
	if m.peer_presence != null:
		m.peer_presence.set_peer_ui_hidden(peer_id, hidden)
	if m.window_mgr != null:
		m.window_mgr.set_peer_ui_hidden(peer_id, hidden)
	if m.render_lookdev != null:
		m.render_lookdev.set_peer_ui_hidden(peer_id, hidden)
	if m.spatial_env != null:
		m.spatial_env.set_peer_ui_hidden(peer_id, hidden)
	m._refresh_logged_in_users_ui(true)
	var pname: String = m.peer_presence.get_peer_name(peer_id) if m.peer_presence != null else peer_id
	m._show_toast("%s UI: %s" % [pname, "Hidden" if hidden else "Shown"], Color(0.84, 0.88, 0.96))


func _set_peer_voice_muted(peer_id: String, muted: bool) -> void:
	if peer_id.is_empty():
		return
	if m.voice_chat != null:
		m.voice_chat.set_peer_muted(peer_id, muted)
	m._refresh_logged_in_users_ui(true)
	var pname: String = m.peer_presence.get_peer_name(peer_id) if m.peer_presence != null else peer_id
	m._show_toast("%s Voice: %s" % [pname, "Muted" if muted else "Unmuted"], Color(0.84, 0.88, 0.96))


func _apply_desktop_voice_btn_style(btn: Button, active_green: bool, danger_red: bool = false) -> void:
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
	st.set_corner_radius_all(4)
	btn.add_theme_stylebox_override(&"normal", st)
	btn.add_theme_stylebox_override(&"pressed", st)


func _refresh_logged_in_users_ui(force: bool = false) -> void:
	var users: Array[Dictionary] = m._build_logged_in_users_snapshot()
	var self_muted: bool = m.voice_chat.is_self_muted() if m.voice_chat != null else true
	var self_speaking: bool = m.voice_chat.is_self_speaking() if m.voice_chat != null else false
	var my_name: String = m._name_edit.text if m._name_edit != null else "Artist"

	if m._desktop_users_count_lbl != null:
		m._desktop_users_count_lbl.text = "%d remote • %d total" % [users.size(), users.size() + 1]
	if m._desktop_self_user_lbl != null:
		var spk_tag: String = " • LIVE" if (self_speaking and not self_muted) else ""
		m._desktop_self_user_lbl.text = "You (%s)%s" % [my_name, spk_tag]
	if m._desktop_self_mute_btn != null:
		m._desktop_self_mute_btn.set_pressed_no_signal(self_muted)
		m._desktop_self_mute_btn.text = "Mic: Muted" if self_muted else "Mic: LIVE"
		m._apply_desktop_voice_btn_style(m._desktop_self_mute_btn, not self_muted, false)

	var sig_parts: Array[String] = []
	var local_is_host: bool = m.network != null and m.network.is_session_host
	sig_parts.append("self|%s|%s" % [
		"1" if self_muted else "0",
		"1" if self_speaking else "0",
	])
	for u in users:
		sig_parts.append("%s|%s|%s|%s|%s|%s|%s|%s|%s|%.2f" % [
			str(u.get("peer_id", "")),
			str(u.get("name", "Peer")),
			str(u.get("mode", "DESKTOP")),
			str(u.get("color", "#4CC9F0")),
			"1" if bool(u.get("is_host", false)) else "0",
			"1" if local_is_host else "0",
			"1" if bool(u.get("ui_hidden", false)) else "0",
			"1" if bool(u.get("voice_muted", false)) else "0",
			"1" if bool(u.get("speaking", false)) else "0",
			float(u.get("avatar_scale", 1.0)),
		])
	var sig: String = ";".join(sig_parts)
	var list_changed: bool = force or (sig != m._last_users_ui_sig)
	m._last_users_ui_sig = sig

	if list_changed and m._desktop_users_list_box != null:
		for ch in m._desktop_users_list_box.get_children():
			m._desktop_users_list_box.remove_child(ch)
			ch.queue_free()
		if users.is_empty():
			var empty_lbl := Label.new()
			empty_lbl.name = "DesktopEmptyUsersLabel"
			empty_lbl.text = "No other users currently in room"
			empty_lbl.add_theme_font_size_override(&"font_size", 11)
			empty_lbl.add_theme_color_override(&"font_color", Color(0.60, 0.70, 0.82))
			m._desktop_users_list_box.add_child(empty_lbl)
		else:
			for u in users:
				var pid: String = str(u.get("peer_id", ""))
				if pid.is_empty():
					continue
				var safe_pid: String = pid.validate_node_name()
				var uname: String = str(u.get("name", "Peer"))
				var peer_is_host: bool = bool(u.get("is_host", false))
				var p_scale: float = float(u.get("avatar_scale", 1.0))
				var mode_tag: String = "VR" if str(u.get("mode", "DESKTOP")).to_upper() == "VR" else "PC"
				var host_tag: String = " [HOST]" if peer_is_host else ""
				var ucol: Color = Color.from_string(str(u.get("color", "#4CC9F0")), Color(0.3, 0.8, 1.0))
				var ui_hidden: bool = bool(u.get("ui_hidden", false))
				var v_muted: bool = bool(u.get("voice_muted", false))
				var speaking: bool = bool(u.get("speaking", false)) and (not v_muted)

				var row := HBoxContainer.new()
				row.name = "DesktopUserRow_" + safe_pid
				row.add_theme_constant_override(&"separation", 5)
				m._desktop_users_list_box.add_child(row)

				var sw := ColorRect.new()
				sw.color = ucol
				sw.custom_minimum_size = Vector2(8, 20)
				row.add_child(sw)

				var ulbl := Label.new()
				ulbl.text = "%s%s [%s] • %.2fx%s" % [uname, host_tag, mode_tag, p_scale, " • Speaking" if speaking else ""]
				ulbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				ulbl.clip_text = true
				ulbl.add_theme_font_size_override(&"font_size", 11)
				ulbl.add_theme_color_override(&"font_color", Color(0.32, 0.98, 0.72) if speaking else Color(0.88, 0.94, 1.0))
				row.add_child(ulbl)

				var ui_btn := Button.new()
				ui_btn.name = "DesktopUserUIBtn_" + safe_pid
				ui_btn.toggle_mode = true
				ui_btn.button_pressed = ui_hidden
				ui_btn.text = "UI: Hidden" if ui_hidden else "UI: Shown"
				ui_btn.custom_minimum_size = Vector2(76, 24)
				ui_btn.add_theme_font_size_override(&"font_size", 10)
				m._apply_desktop_voice_btn_style(ui_btn, not ui_hidden, ui_hidden)
				ui_btn.toggled.connect(m._on_desktop_user_ui_toggled.bind(pid))
				row.add_child(ui_btn)

				var mute_btn := Button.new()
				mute_btn.name = "DesktopUserMuteBtn_" + safe_pid
				mute_btn.toggle_mode = true
				mute_btn.button_pressed = v_muted
				mute_btn.text = "Muted" if v_muted else "Mute"
				mute_btn.custom_minimum_size = Vector2(54, 24)
				mute_btn.add_theme_font_size_override(&"font_size", 10)
				m._apply_desktop_voice_btn_style(mute_btn, not v_muted, v_muted)
				mute_btn.toggled.connect(m._on_desktop_user_mute_toggled.bind(pid))
				row.add_child(mute_btn)

				if local_is_host and not peer_is_host:
					var kick_btn := Button.new()
					kick_btn.name = "DesktopUserKickBtn_" + safe_pid
					kick_btn.text = "Kick"
					kick_btn.custom_minimum_size = Vector2(54, 24)
					kick_btn.add_theme_font_size_override(&"font_size", 10)
					m._apply_desktop_voice_btn_style(kick_btn, false, true)
					kick_btn.pressed.connect(m._on_desktop_user_kick_pressed.bind(pid, kick_btn))
					row.add_child(kick_btn)

	if list_changed:
		m._sync_network_panel_ui()


func _on_desktop_user_ui_toggled(on: bool, target_pid: String) -> void:
	m._set_peer_ui_hidden(target_pid, on)


func _on_desktop_user_mute_toggled(on: bool, target_pid: String) -> void:
	m._set_peer_voice_muted(target_pid, on)


func _on_desktop_user_kick_pressed(target_pid: String, btn: Button) -> void:
	var now_ms: int = Time.get_ticks_msec()
	var deadline: int = int(m._desktop_kick_confirm_deadline.get(target_pid, 0))
	if now_ms <= deadline:
		m._desktop_kick_confirm_deadline.erase(target_pid)
		m._on_kick_peer_requested(target_pid)
	else:
		m._desktop_kick_confirm_deadline[target_pid] = now_ms + 3500
		if is_instance_valid(btn):
			btn.text = "Confirm?"


func _on_kick_peer_requested(target_pid: String) -> void:
	if m.network == null or not m.network.is_session_host or target_pid == m.network.peer_id:
		return
	var pname: String = m.peer_presence.get_peer_name(target_pid) if m.peer_presence != null else target_pid
	m.network.send_kick_peer(target_pid, "Removed by session host")
	m._show_toast("Kicking %s..." % pname, Color(1.0, 0.52, 0.32))


func set_local_avatar_scale(new_scale: float) -> void:
	var safe_scale: float = new_scale if is_finite(new_scale) else 1.0
	var clamped: float = clampf(safe_scale, 0.1, 10.0)
	m._local_avatar_scale = clamped
	if m._is_vr_mode and m.vr_rig != null:
		m.vr_rig.set_avatar_scale(clamped)
	if m._desktop_avatar_scale_lbl != null:
		m._desktop_avatar_scale_lbl.text = "Avatar Scale: %.2fx" % clamped
	if m._desktop_avatar_scale_slider != null:
		m._desktop_avatar_scale_slider.set_value_no_signal(clamped)
	m._sync_network_panel_ui()
	m._publish_local_presence(true)


func _on_presence_received(presence: Dictionary) -> void:
	m.peer_presence.update_presence(presence)
	m._refresh_logged_in_users_ui(false)


func _on_start_local_studio_pressed() -> void:
	if m._is_client_only_build():
		m._show_toast("Standalone VR builds are Client-only — join a PC Host.", Color(1.0, 0.78, 0.34))
		return
	if m.local_stack == null:
		return
	if m.local_stack.is_stack_running():
		m._local_stack_launch_seq += 1
		if m.network.is_active_or_connecting():
			m.network.disconnect_from_relay()
			if m._connect_btn != null:
				m._connect_btn.text = "Connect"
		m.local_stack.stop_local_stack()
		return
	var show_gui: bool = m._local_gui_check != null and m._local_gui_check.button_pressed
	var pw: String = m._password_edit.text.strip_edges() if m._password_edit != null else ""

	var res: Dictionary
	var is_cloud: bool = m._is_cloud_host_role()
	if is_cloud:
		var cloud_url: String = m._url_edit.text.strip_edges() if m._url_edit != null else ""
		if cloud_url.is_empty() or LocalStackManager.is_local_relay_url(cloud_url):
			m._show_toast("Enter your Fly.io wss:// relay URL first (e.g. wss://spatialblend-relay.fly.dev)", Color(1.0, 0.72, 0.25))
			return
		if pw.is_empty():
			pw = LocalStackManager.generate_random_password(12)
			if m._password_edit != null:
				m._password_edit.text = pw
		var allow_ss_c: bool = m._tls_self_signed_check != null and m._tls_self_signed_check.button_pressed
		res = m.local_stack.start_remote_host_blender(cloud_url, m._room_edit.text, show_gui, pw, allow_ss_c)
	else:
		var use_tls: bool = m._tls_encrypt_check == null or m._tls_encrypt_check.button_pressed
		var local_only: bool = m._local_only_check != null and m._local_only_check.button_pressed
		res = m.local_stack.start_local_stack(m._url_edit.text, m._room_edit.text, show_gui, pw, use_tls, local_only)

	if not bool(res.get("ok", false)):
		m._refresh_local_stack_ui(m.local_stack.get_last_dependencies())
		return
	var target_ws: String = str(res.get("relay_url", m.DEFAULT_RELAY_URL))
	m._active_tls_cert_path = str(res.get("tls_cert", ""))
	m._active_host_token = str(res.get("host_token", ""))
	m._url_edit.text = target_ws
	m._refresh_connection_role_ui()
	# Wait briefly for relay/host registration before connecting Godot client cleanly.
	m._local_stack_launch_seq += 1
	var launch_seq_id: int = m._local_stack_launch_seq
	var timer: SceneTreeTimer = m.get_tree().create_timer(1.5 if is_cloud else 1.1)
	timer.timeout.connect(func() -> void:
		if launch_seq_id != m._local_stack_launch_seq or m.local_stack == null or not m.local_stack.is_stack_running():
			return
		var target_url_now: String = m._url_edit.text.strip_edges()
		var target_room_now: String = m._room_edit.text.strip_edges()
		if m._should_reconnect_to_target(target_url_now, target_room_now, m._is_host_role_selected()):
			if m.peer_presence != null:
				m.peer_presence.clear_all()
			var allow_ss: bool = (m._tls_self_signed_check != null and m._tls_self_signed_check.button_pressed) and LocalStackManager.is_local_relay_url(target_url_now)
			var cert_arg: String = m._active_tls_cert_path if LocalStackManager.is_local_relay_url(target_url_now) else ""
			var err: Error = m.network.connect_to_room(target_url_now, target_room_now, m._name_edit.text, "", pw, cert_arg, allow_ss, m._is_host_role_selected(), m._active_host_token)
			if err == OK and m._connect_btn != null:
				m._connect_btn.text = "Cancel Connect"
	)


func _should_reconnect_to_target(target_url: String, target_room: String, want_host: bool) -> bool:
	if m.network == null or not m.network.is_active_or_connecting():
		return true
	var cur_url: String = m.network.relay_url.strip_edges()
	var cur_room: String = m.network.room_name.strip_edges()
	if cur_url != target_url.strip_edges() or cur_room != target_room.strip_edges():
		return true
	if want_host and not m.network.claim_host:
		return true
	return false


func _on_connect_button_pressed() -> void:
	if m._desktop_kicked_banner != null:
		m._desktop_kicked_banner.visible = false
	if m.network_panel != null:
		m.network_panel.clear_kicked_banner()
	if m.network.is_active_or_connecting():
		m.network.disconnect_from_relay()
		if m._connect_btn != null:
			m._connect_btn.text = "Connect"
		m.peer_presence.clear_all()
		m._hidden_peer_ui.clear()
		if m.mesh_builder != null:
			m.mesh_builder.clear_all_leases()
		if m.voice_chat != null:
			m.voice_chat.clear_all()
		if m.window_mgr != null:
			m.window_mgr.clear_hidden_peers()
		if m.render_lookdev != null:
			m.render_lookdev.clear_hidden_peers()
		if m.spatial_env != null:
			m.spatial_env.clear_hidden_peers()
		m._refresh_logged_in_users_ui(true)
		m._sync_network_panel_ui()
		return
	var target_u: String = m._url_edit.text.strip_edges() if m._url_edit != null else m.DEFAULT_RELAY_URL
	var is_local_u: bool = LocalStackManager.is_local_relay_url(target_u)
	if not is_local_u:
		m._active_tls_cert_path = ""
	var pw: String = m._password_edit.text.strip_edges() if m._password_edit != null else ""
	var allow_ss: bool = (m._tls_self_signed_check != null and m._tls_self_signed_check.button_pressed) and is_local_u
	var err: Error = m.network.connect_to_room(target_u, m._room_edit.text, m._name_edit.text, "", pw, m._active_tls_cert_path, allow_ss, m._is_host_role_selected(), m._active_host_token)
	if err == OK and m._connect_btn != null:
		m._connect_btn.text = "Cancel Connect"
	m._sync_network_panel_ui()


func _on_connection_state_changed(label: String) -> void:
	if m._connect_btn != null:
		if m.network.is_connected_and_ready():
			m._connect_btn.text = "Disconnect"
		elif m.network.is_active_or_connecting():
			m._connect_btn.text = "Cancel Connect"
		else:
			m._connect_btn.text = "Connect"
	if m._status_pill == null:
		return
	var host_tag: String = " • Host Online" if m.network.host_connected else " • No Host"
	var full_status: String = label + (host_tag if m.network.is_connected_and_ready() else "")
	m._status_pill.tooltip_text = full_status
	if m.network.is_connected_and_ready():
		m._status_pill.text = "Host: Live" if m.network.host_connected else "No Host"
	else:
		m._status_pill.text = label
	m._status_pill.add_theme_color_override(
		&"font_color",
		Color(0.32, 0.94, 0.68) if m.network.is_connected_and_ready() else Color(0.95, 0.72, 0.30)
	)
	m.spatial_palette.set_status_text(full_status)
	m._sync_network_panel_ui()


func _cleanup_session_interaction_state() -> void:
	if m.mesh_builder != null:
		m.mesh_builder.clear_all_leases()
	if m.blender_portal != null and m.blender_portal.is_portal_open:
		m.blender_portal.close_portal()
	if m.vr_rig != null:
		if m.vr_rig.has_method(&"cancel_active_interaction"):
			m.vr_rig.call(&"cancel_active_interaction")
		if m.vr_rig.has_method(&"cancel_active_grab"):
			m.vr_rig.cancel_active_grab()
		if m.vr_rig.has_method(&"cancel_single_shot_modal"):
			m.vr_rig.cancel_single_shot_modal()
	if m.desktop_ctrl != null:
		if m.desktop_ctrl.has_method(&"cancel_active_modal"):
			m.desktop_ctrl.call(&"cancel_active_modal")
		if m.desktop_ctrl.has_method(&"_cancel_desktop_gizmo_drag"):
			m.desktop_ctrl._cancel_desktop_gizmo_drag()
		if m.desktop_ctrl.has_method(&"_cancel_modal_transform"):
			m.desktop_ctrl._cancel_modal_transform()
	if m._modal_banner != null:
		m._modal_banner.text = ""
		m._modal_banner.visible = false
	if m.workspace_palette != null:
		if m.workspace_palette.has_method(&"clear_modal_prompt"):
			m.workspace_palette.call(&"clear_modal_prompt")
		if m.workspace_palette.has_method(&"set_status_idle"):
			m.workspace_palette.call(&"set_status_idle")
	if m._blender_gui_swap_pending:
		m._blender_gui_swap_pending = false
		m._blender_gui_swap_open_portal = false
		m._blender_gui_swap_seq += 1
		_refresh_blender_gui_ui()


func _on_connected_to_relay(welcome: Dictionary) -> void:
	var cur_relay: String = m.network.relay_url.strip_edges() if m.network != null else ""
	var new_room: String = str(welcome.get("room", m.network.room_name if m.network != null else "")).strip_edges()
	var session_key: String = "%s|%s" % [cur_relay, new_room]
	var switched_room: bool = not _last_connected_session_key.is_empty() and not new_room.is_empty() and session_key != _last_connected_session_key
	if not new_room.is_empty():
		_last_connected_session_key = session_key
	if m.mesh_builder != null:
		m.mesh_builder.clear_all_leases()
		if switched_room and m.mesh_builder.has_method("clear_all"):
			m.mesh_builder.clear_all()
	if switched_room:
		if m.topo_overlay != null:
			if m.topo_overlay.has_method("set_active_target"):
				m.topo_overlay.set_active_target("", null)
			if m.topo_overlay.has_method("clear_all"):
				m.topo_overlay.clear_all()
		m._selected_object_id = ""
		m._selected_object_ids.clear()
		if m.transform_gizmo != null:
			if m.transform_gizmo.has_method("attach_to"):
				m.transform_gizmo.attach_to(null, "")
			m.transform_gizmo.visible = false
	m.peer_presence.clear_all()
	m._hidden_peer_ui.clear()
	if m.voice_chat != null:
		m.voice_chat.clear_all()
		m.voice_chat.set_local_peer_id(m.network.peer_id)
	if m.window_mgr != null:
		m.window_mgr.clear_hidden_peers()
	if m.render_lookdev != null:
		m.render_lookdev.clear_hidden_peers()
	if m.spatial_env != null:
		m.spatial_env.clear_hidden_peers()
	var peers: Variant = welcome.get("peers", [])
	if peers is Array:
		for p in peers:
			if p is Dictionary:
				m.peer_presence.upsert_peer_info(p)

	var leases: Variant = welcome.get("leases", {})
	if leases is Dictionary:
		for oid in leases.keys():
			var l: Variant = leases[oid]
			if l is Dictionary:
				m.mesh_builder.set_lease_visual(
					str(oid), str(l.get("owner_id", "")), str(l.get("owner_name", "")),
					str(l.get("owner_color", "#FFFFFF")), m.network.peer_id
				)

	m._connect_btn.text = "Disconnect"
	if m.window_mgr != null:
		m.window_mgr.set_local_peer_id(m.network.peer_id)
	if m.render_lookdev != null:
		m.render_lookdev.set_local_peer_id(m.network.peer_id)
	if m.spatial_env != null:
		m.spatial_env.set_local_peer_id(m.network.peer_id)
	m._on_connection_state_changed("Connected (%s)" % m.network.room_name)
	m._refresh_logged_in_users_ui(true)
	print("[SpatialBlend] Joined room '%s' as '%s' (host_connected=%s)" % [
		m.network.room_name, m.network.display_name, str(m.network.host_connected)
	])
	m._show_toast("Joined room '%s' as %s" % [m.network.room_name, m.network.display_name], Color(0.30, 0.92, 0.68))


func _on_disconnected_from_relay(reason: String) -> void:
	m.peer_presence.clear_all()
	m._hidden_peer_ui.clear()
	m._desktop_kick_confirm_deadline.clear()
	_cleanup_session_interaction_state()
	if m.voice_chat != null:
		m.voice_chat.clear_all()
	if m.window_mgr != null:
		m.window_mgr.clear_hidden_peers()
	if m.render_lookdev != null:
		m.render_lookdev.clear_hidden_peers()
	if m.spatial_env != null:
		m.spatial_env.clear_hidden_peers()
	m._refresh_logged_in_users_ui(true)
	m._show_toast("Disconnected: %s" % reason, Color(1.0, 0.62, 0.28))


func _on_kicked_from_session(reason: String) -> void:
	var clean_reason: String = reason if not reason.strip_edges().is_empty() else "Removed by session host"
	m.peer_presence.clear_all()
	m._hidden_peer_ui.clear()
	m._desktop_kick_confirm_deadline.clear()
	_cleanup_session_interaction_state()
	if m.voice_chat != null:
		m.voice_chat.clear_all()
	if m.window_mgr != null:
		m.window_mgr.clear_hidden_peers()
	if m.render_lookdev != null:
		m.render_lookdev.clear_hidden_peers()
	if m.spatial_env != null:
		m.spatial_env.clear_hidden_peers()
	if m._connect_btn != null:
		m._connect_btn.text = "Connect"
	if m._desktop_kicked_banner != null and m._desktop_kicked_lbl != null:
		m._desktop_kicked_lbl.text = "Removed by session host: %s" % clean_reason
		m._desktop_kicked_banner.visible = true
	if m._connect_card != null and not m._is_vr_mode:
		m._connect_card.visible = true
	if m._network_config_btn != null and not m._is_vr_mode:
		m._network_config_btn.set_pressed_no_signal(true)
	if m.network_panel != null:
		m.network_panel.show_kicked_banner(clean_reason)
		if m._is_vr_mode and not m.network_panel.is_panel_visible():
			m.network_panel.toggle_visible(m.vr_rig.get_camera_world_transform())
	if m._kicked_dialog != null and not m._is_vr_mode and DisplayServer.get_name() != "headless":
		m._kicked_dialog.dialog_text = "You were removed from room '%s':\n%s" % [m.network.room_name, clean_reason]
		m._kicked_dialog.popup_centered()
	m._refresh_logged_in_users_ui(true)
	m._show_toast("Removed by session host: %s" % clean_reason, Color(1.0, 0.36, 0.36))


func _on_peer_joined(peer_info: Dictionary) -> void:
	var role: String = str(peer_info.get("role", "client"))
	var pname: String = str(peer_info.get("name", "Peer"))
	if role == "host":
		m._on_connection_state_changed("Connected (%s)" % m.network.room_name)
		m._show_toast("Blender host '%s' connected" % pname, Color(0.30, 0.92, 0.68))
	else:
		m.peer_presence.upsert_peer_info(peer_info)
		m._refresh_logged_in_users_ui(true)
		m._show_toast("%s joined the studio" % pname, Color.from_string(str(peer_info.get("color", "#4CC9F0")), Color.CYAN))


func _on_peer_left(left_id: String, _host_connected: bool) -> void:
	m._hidden_peer_ui.erase(left_id)
	if m.voice_chat != null:
		m.voice_chat.remove_peer(left_id)
	if m.window_mgr != null:
		m.window_mgr.set_peer_ui_hidden(left_id, false)
	if m.render_lookdev != null:
		m.render_lookdev.set_peer_ui_hidden(left_id, false)
	if m.spatial_env != null:
		m.spatial_env.set_peer_ui_hidden(left_id, false)
	if m.peer_presence.has_peer(left_id):
		var pname: String = m.peer_presence.get_peer_name(left_id)
		m.peer_presence.remove_peer(left_id)
		m._show_toast("%s left the studio" % pname, Color(0.70, 0.76, 0.85))
	m._on_connection_state_changed("Connected (%s)" % m.network.room_name if m.network.is_connected_and_ready() else "Offline")
	m._refresh_logged_in_users_ui(true)


func _refresh_blender_gui_ui() -> void:
	var is_gui: bool = false
	if m.network != null and m.network.is_connected_and_ready() and m.network.host_connected:
		is_gui = not m._blender_host_is_background
	elif m.local_stack != null and m.local_stack.is_blender_running():
		is_gui = m.local_stack.is_blender_gui_active()
	else:
		is_gui = m._local_gui_check != null and m._local_gui_check.button_pressed
	if m._local_gui_check != null and not m._blender_gui_swap_pending:
		m._local_gui_check.set_pressed_no_signal(is_gui)
	if m._blender_gui_btn != null:
		m._blender_gui_btn.visible = not m._is_client_only_build()
		m._blender_gui_btn.disabled = m._blender_gui_swap_pending
		if m._blender_gui_swap_pending:
			m._blender_gui_btn.text = "Swap..."
		else:
			m._blender_gui_btn.text = "Hide [F7]" if is_gui else "GUI [F7]"
		m._blender_gui_btn.tooltip_text = "Return Blender to Headless --background to free GPU/VRAM [F7]" if is_gui else "Hot-swap headless Blender to Desktop GUI window [F7]"
	if m.workspace_palette != null and m.workspace_palette.has_method("set_blender_gui_state"):
		m.workspace_palette.set_blender_gui_state(is_gui, m._blender_gui_swap_pending)


func _on_host_background_state_updated(is_background: bool) -> void:
	m._blender_host_is_background = is_background
	if m._local_gui_check != null and not m._blender_gui_swap_pending:
		m._local_gui_check.set_pressed_no_signal(not is_background)
	if m._blender_gui_swap_pending and is_background == (not m._blender_gui_swap_target):
		m._blender_gui_swap_pending = false
		m._blender_gui_swap_seq += 1
		var open_portal: bool = m._blender_gui_swap_open_portal
		m._blender_gui_swap_open_portal = false
		m._show_toast(
			"Blender Headless Active [F7] — GPU/VRAM freed" if is_background else "Blender GUI Window Ready [F7]",
			Color(0.28, 0.96, 0.72)
		)
		if open_portal and not is_background:
			m._open_live_blender_portal_now()
	_refresh_blender_gui_ui()


func _request_toggle_blender_gui(target_gui_override: int = -1, open_portal_after: bool = false) -> void:
	if m._is_client_only_build():
		m._show_toast("Standalone VR builds are Client-only — join a PC Host.", Color(1.0, 0.78, 0.34))
		return
	if m._blender_gui_swap_pending:
		m._show_toast("Blender GUI swap already in progress...", Color(1.0, 0.72, 0.30))
		return
	var live_connected: bool = m.network != null and m.network.is_connected_and_ready() and m.network.host_connected
	var currently_gui: bool = false
	if live_connected:
		currently_gui = not m._blender_host_is_background
	elif m.local_stack != null and m.local_stack.is_blender_running():
		currently_gui = m.local_stack.is_blender_gui_active()
	else:
		currently_gui = m._local_gui_check != null and m._local_gui_check.button_pressed
	var target_gui: bool = (target_gui_override == 1) if target_gui_override >= 0 else (not currently_gui)
	if target_gui == currently_gui:
		if open_portal_after and target_gui:
			m._open_live_blender_portal_now()
		else:
			m._show_toast("Blender is already in %s mode [F7]" % ("GUI" if target_gui else "Headless"), Color(0.55, 0.85, 1.0))
		return
	if live_connected:
		if not m.network.is_session_host:
			m._show_toast("Only the session host can toggle Blender GUI [F7]", Color(1.0, 0.72, 0.30))
			return
		if m.local_stack == null or not m.local_stack.has_blender_launch_config():
			m._show_toast("Blender host was started externally — use Local Studio to hot-swap GUI [F7]", Color(1.0, 0.72, 0.30))
			return
		m._blender_gui_swap_pending = true
		m._blender_gui_swap_target = target_gui
		m._blender_gui_swap_open_portal = open_portal_after
		m._blender_gui_swap_seq += 1
		var seq_id: int = m._blender_gui_swap_seq
		_refresh_blender_gui_ui()
		m._show_toast(
			"Saving scene & launching Blender GUI [F7]..." if target_gui else "Saving scene & returning Blender to Headless [F7]...",
			Color(0.45, 0.88, 1.0)
		)
		m.network.send_command("prepare_gui_handoff", "", {"target_gui": target_gui, "shutdown": true})
		var timer: SceneTreeTimer = m.get_tree().create_timer(8.0)
		timer.timeout.connect(func() -> void:
			if not m._blender_gui_swap_pending or seq_id != m._blender_gui_swap_seq:
				return
			m._blender_gui_swap_pending = false
			m._blender_gui_swap_open_portal = false
			_refresh_blender_gui_ui()
			m._show_toast("Blender GUI handoff timed out — no response from host [F7]", Color(1.0, 0.44, 0.36))
		)
	elif m.local_stack != null and m.local_stack.has_blender_launch_config():
		var swap_res: Dictionary = m.local_stack.swap_blender_gui_mode(target_gui, "")
		var ok: bool = bool(swap_res.get("ok", false))
		if ok:
			m._blender_host_is_background = not target_gui
		_refresh_blender_gui_ui()
		m._show_toast(
			str(swap_res.get("message", "Blender GUI mode updated")) if ok else str(swap_res.get("message", "Failed to swap Blender GUI mode")),
			Color(0.45, 0.88, 1.0) if ok else Color(1.0, 0.44, 0.36)
		)
	else:
		if m._local_gui_check != null:
			m._local_gui_check.button_pressed = target_gui
		m._blender_host_is_background = not target_gui
		_refresh_blender_gui_ui()
		m._show_toast(
			"Blender launch mode set to %s [F7] (applies when Local Studio starts)" % ("GUI" if target_gui else "Headless"),
			Color(0.55, 0.85, 1.0)
		)


func _on_prepare_gui_handoff_ack(ack: Dictionary) -> void:
	var ok: bool = bool(ack.get("ok", false))
	var msg: String = str(ack.get("message", ""))
	if not ok:
		m._blender_gui_swap_pending = false
		m._blender_gui_swap_open_portal = false
		m._blender_gui_swap_seq += 1
		_refresh_blender_gui_ui()
		m._show_toast(msg if not msg.is_empty() else "Blender GUI handoff rejected", Color(1.0, 0.44, 0.36))
		return
	if not m._blender_gui_swap_pending:
		return
	var data_v: Variant = ack.get("data", {})
	var handoff_path: String = str((data_v as Dictionary).get("handoff_path", "")) if data_v is Dictionary else ""
	var original_filepath: String = str((data_v as Dictionary).get("original_filepath", "")) if data_v is Dictionary else ""
	m._blender_gui_swap_seq += 1
	var seq_id: int = m._blender_gui_swap_seq
	var target_gui: bool = m._blender_gui_swap_target
	var timer: SceneTreeTimer = m.get_tree().create_timer(0.35)
	timer.timeout.connect(func() -> void:
		if seq_id != m._blender_gui_swap_seq or m.local_stack == null:
			return
		var swap_res: Dictionary = m.local_stack.swap_blender_gui_mode(target_gui, handoff_path, original_filepath)
		if not bool(swap_res.get("ok", false)):
			m._blender_gui_swap_pending = false
			m._blender_gui_swap_open_portal = false
			_refresh_blender_gui_ui()
			m._show_toast(str(swap_res.get("message", "Failed to relaunch Blender")), Color(1.0, 0.44, 0.36))
			return
		m._show_toast(
			"Relaunching Blender (%s) & reconnecting..." % ("GUI" if target_gui else "Headless"),
			Color(0.45, 0.88, 1.0)
		)
		var safety: SceneTreeTimer = m.get_tree().create_timer(12.0)
		safety.timeout.connect(func() -> void:
			if not m._blender_gui_swap_pending or seq_id != m._blender_gui_swap_seq:
				return
			m._blender_gui_swap_pending = false
			m._blender_gui_swap_open_portal = false
			_refresh_blender_gui_ui()
			m._show_toast("Blender GUI switch timed out", Color(1.0, 0.44, 0.36))
		)
	)
