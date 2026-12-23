class_name SpatialNetworkClient
extends Node

## Binary + JSON WebSocket client for SpatialBlend.
## Supports any LAN, Tailscale, or VPS ws:// / wss:// relay_server URL.
## Never blocks the 90-120Hz render loop: polls WebSocketPeer non-blockingly each frame.

signal connected_to_relay(welcome_data: Dictionary)
signal disconnected_from_relay(reason: String)
signal kicked_from_session(reason: String)
signal auth_failed(message: String)
signal connection_state_changed(state_label: String)
signal peer_joined(peer_info: Dictionary)
signal peer_left(peer_id: String, host_connected: bool)
signal presence_received(presence: Dictionary)
signal scene_state_received(state: Dictionary)
signal mesh_packet_received(packet: PackedByteArray)
signal topology_packet_received(packet: PackedByteArray)
signal texture_packet_received(packet: PackedByteArray)
signal voice_packet_received(packet: PackedByteArray)
signal lease_updated(object_id: String, owner_id: String, owner_name: String, owner_color: String, expires_at: float)
signal lease_denied(object_id: String, owner_name: String)
signal cmd_ack_received(ack: Dictionary)
signal render_result_received(result: Dictionary)
signal edge_loop_result_received(result: Dictionary)
signal portal_frame_received(packet: PackedByteArray)
signal node_tree_state_received(state: Dictionary)
signal node_catalog_received(catalog: Dictionary)
signal timeline_state_received(state: Dictionary)
signal onion_skin_received(state: Dictionary)
signal motion_path_received(state: Dictionary)
signal camera_preview_received(preview: Dictionary)
signal file_list_received(listing: Dictionary)
signal file_saved_received(info: Dictionary)
signal file_exported_received(info: Dictionary)
signal gui_handoff_ready_received(info: Dictionary)
signal reference_image_received(ref_data: Dictionary)
signal sbtx_meta_received(meta: Dictionary)
signal uv_layout_received(layout: Dictionary)
signal physics_progress_received(progress: Dictionary)
signal render_progress_received(progress: Dictionary)
signal world_state_received(world_data: Dictionary)
signal compositor_state_received(comp_data: Dictionary)
signal fcurve_state_received(state: Dictionary)
signal nla_state_received(state: Dictionary)
signal driver_state_received(state: Dictionary)
signal vse_state_received(state: Dictionary)
signal clip_tracking_state_received(state: Dictionary)
signal catalog_result_received(data: Dictionary)
signal spreadsheet_state_received(data: Dictionary)
signal vse_preview_received(data: Dictionary)
signal clip_preview_received(data: Dictionary)
signal image_state_received(data: Dictionary)
signal asset_browser_state_received(data: Dictionary)
signal outliner_data_received(data: Dictionary)
signal prefs_state_received(data: Dictionary)
signal f3_search_result_received(data: Dictionary)
signal info_log_state_received(data: Dictionary)
signal text_blocks_state_received(data: Dictionary)
signal fmodifier_state_received(data: Dictionary)
signal freestyle_state_received(data: Dictionary)
signal compositor_preview_received(data: Dictionary)
signal properties_context_state_received(data: Dictionary)
signal viewport_popover_state_received(data: Dictionary)
signal viewport_sidebar_state_received(data: Dictionary)
signal editor_inspector_state_received(data: Dictionary)
signal last_op_schema_state_received(data: Dictionary)
signal gp3_layers_state_received(data: Dictionary)
signal mask_list_received(data: Dictionary)
signal light_linking_state_received(data: Dictionary)
signal bake_result_received(data: Dictionary)
signal blend_contents_state_received(data: Dictionary)
signal bone_collections_state_received(data: Dictionary)
signal pose_assets_state_received(data: Dictionary)
signal keying_sets_state_received(data: Dictionary)
signal timeline_markers_received(data: Dictionary)
signal reload_strips_received(data: Dictionary)
signal host_event_received(event_type: String, data: Dictionary)
signal error_received(code: String, message: String)

const PROTOCOL_VERSION: int = 1
const WS_BUFFER_BYTES: int = 33 * 1024 * 1024 # 33 MiB for 2048x2048 SBTX and up-to-32 MiB SBMS frames
const PRESENCE_INTERVAL_SEC: float = 0.04 # 25 Hz presence updates
const PING_INTERVAL_SEC: float = 15.0
const RX_IDLE_TIMEOUT_SEC: float = 35.0
const CONNECT_TIMEOUT_SEC: float = 10.0
const MAX_PACKETS_PER_FRAME: int = 32

var peer_id: String = ""
var room_name: String = "studio-1"
var display_name: String = "Guest"
var peer_color: String = "#4CC9F0"
var host_connected: bool = false
var is_session_host: bool = false
var claim_host: bool = false
var host_token: String = ""
var local_mode: String = "DESKTOP"
var local_avatar_scale: float = 1.0
var relay_url: String = "ws://127.0.0.1:8765"
var auth_password: String = ""
var tls_cert_path: String = ""
var allow_self_signed_tls: bool = false

var _ws: WebSocketPeer = WebSocketPeer.new()
var _want_connected: bool = false
var _handshake_sent: bool = false
var _welcome_received: bool = false
var _reconnect_timer: float = 0.0
var _reconnect_delay: float = 1.5
var _presence_accum: float = 0.0
var _ping_accum: float = 0.0
var _req_counter: int = 0
var _last_state: int = WebSocketPeer.STATE_CLOSED
var _last_rx_time: float = 0.0
var _connect_started_time: float = 0.0
var _kicked_pending_close: bool = false
var _auth_failed_pending_close: bool = false


func _now_sec() -> float:
	return Time.get_ticks_msec() / 1000.0


func _ready() -> void:
	_configure_ws_buffers()


func _exit_tree() -> void:
	disconnect_from_relay(false)


func _configure_ws_buffers() -> void:
	_ws.inbound_buffer_size = WS_BUFFER_BYTES
	_ws.outbound_buffer_size = WS_BUFFER_BYTES
	_ws.max_queued_packets = 2048


func connect_to_room(
	url: String,
	room: String,
	user_name: String,
	preferred_color: String = "",
	password: String = "",
	cert_path: String = "",
	allow_self_signed: bool = false,
	is_host_claim: bool = false,
	session_host_token: String = ""
) -> Error:
	disconnect_from_relay(false)
	relay_url = url.strip_edges()
	room_name = room.strip_edges()
	if room_name.is_empty():
		room_name = "studio-1"
	display_name = user_name.strip_edges().substr(0, 24).strip_edges()
	if display_name.is_empty():
		display_name = "Artist"
	peer_color = preferred_color
	auth_password = password
	tls_cert_path = cert_path.strip_edges()
	allow_self_signed_tls = allow_self_signed
	claim_host = is_host_claim
	host_token = session_host_token.strip_edges()
	is_session_host = false

	_want_connected = true
	_reconnect_delay = 1.5
	return _begin_connect()


func disconnect_from_relay(emit_signal: bool = true) -> void:
	var was_active: bool = is_active_or_connecting()
	_want_connected = false
	_handshake_sent = false
	_welcome_received = false
	_reconnect_timer = 0.0
	host_connected = false
	is_session_host = false
	peer_id = ""
	var st: int = _ws.get_ready_state()
	if st == WebSocketPeer.STATE_OPEN or st == WebSocketPeer.STATE_CONNECTING:
		_ws.close(1000, "Client disconnect")
		_ws.poll()
	_ws = WebSocketPeer.new()
	_configure_ws_buffers()
	_last_state = WebSocketPeer.STATE_CLOSED
	_kicked_pending_close = false
	_auth_failed_pending_close = false
	_connect_started_time = 0.0
	_last_rx_time = 0.0
	connection_state_changed.emit("Disconnected")
	if emit_signal and was_active:
		disconnected_from_relay.emit("Disconnected by user")


func is_active_or_connecting() -> bool:
	if _want_connected or _welcome_received:
		return true
	var st: int = _ws.get_ready_state()
	return st == WebSocketPeer.STATE_CONNECTING or st == WebSocketPeer.STATE_OPEN or st == WebSocketPeer.STATE_CLOSING


func is_connected_and_ready() -> bool:
	return _welcome_received and _ws.get_ready_state() == WebSocketPeer.STATE_OPEN


static func compute_auth_proof(password: String, nonce: String, room: String, role: String = "client") -> String:
	var hmac := HMACContext.new()
	if hmac.start(HashingContext.HASH_SHA256, password.to_utf8_buffer()) != OK:
		return ""
	var challenge: String = "%s:%s:%s" % [nonce, room, role]
	hmac.update(challenge.to_utf8_buffer())
	return hmac.finish().hex_encode()


func _begin_connect() -> Error:
	_ws = WebSocketPeer.new()
	_configure_ws_buffers()
	_handshake_sent = false
	_welcome_received = false
	_ping_accum = 0.0
	_kicked_pending_close = false
	_auth_failed_pending_close = false
	_connect_started_time = 0.0
	_last_rx_time = 0.0

	var err: Error = OK
	if relay_url.to_lower().begins_with("wss://"):
		var tls_opts: TLSOptions = null
		var is_local_url: bool = LocalStackManager.is_local_relay_url(relay_url)
		if is_local_url and not tls_cert_path.is_empty() and FileAccess.file_exists(tls_cert_path):
			var cert := X509Certificate.new()
			if cert.load(tls_cert_path) == OK:
				tls_opts = TLSOptions.client(cert, "SpatialBlend")
		if tls_opts == null:
			tls_opts = TLSOptions.client_unsafe() if (allow_self_signed_tls and is_local_url) else TLSOptions.client()
		err = _ws.connect_to_url(relay_url, tls_opts)
	else:
		err = _ws.connect_to_url(relay_url)
	if err != OK:
		print("[SpatialBlend] WebSocket connect_to_url('%s') failed: %s" % [relay_url, error_string(err)])
		connection_state_changed.emit("Connect Failed (%s)" % error_string(err))
		_schedule_reconnect()
		return err

	_last_state = WebSocketPeer.STATE_CONNECTING
	_connect_started_time = _now_sec()
	_last_rx_time = _now_sec()
	print("[SpatialBlend] Connecting WebSocket to %s (room='%s')..." % [relay_url, room_name])
	connection_state_changed.emit("Connecting...")
	return OK


func _schedule_reconnect() -> void:
	if not _want_connected:
		return
	_reconnect_timer = _reconnect_delay
	_reconnect_delay = minf(_reconnect_delay * 1.6, 12.0)


func _process(delta: float) -> void:
	if _reconnect_timer > 0.0:
		_reconnect_timer -= delta
		if _reconnect_timer <= 0.0 and _want_connected:
			_begin_connect()
		return

	if not _want_connected and _ws.get_ready_state() == WebSocketPeer.STATE_CLOSED:
		return

	_ws.poll()
	var state: int = _ws.get_ready_state()

	if state == WebSocketPeer.STATE_CONNECTING:
		if _want_connected and _connect_started_time > 0.0 and (_now_sec() - _connect_started_time) >= CONNECT_TIMEOUT_SEC:
			_ws.close(1000, "Connect timeout")
			_ws.poll()
			_ws = WebSocketPeer.new()
			_configure_ws_buffers()
			_last_state = WebSocketPeer.STATE_CLOSED
			_connect_started_time = 0.0
			_last_rx_time = 0.0
			connection_state_changed.emit("Reconnecting...")
			_schedule_reconnect()
			return

	elif state == WebSocketPeer.STATE_OPEN:
		if not _handshake_sent:
			_last_rx_time = _now_sec()
			_connect_started_time = 0.0
			_send_hello()
			_handshake_sent = true

		# Drain incoming packets with a per-frame cap so VR frame pacing stays rock-solid.
		var processed: int = 0
		while _ws.get_available_packet_count() > 0 and processed < MAX_PACKETS_PER_FRAME:
			var pkt: PackedByteArray = _ws.get_packet()
			_last_rx_time = _now_sec()
			if _ws.was_string_packet():
				_handle_text_packet(pkt.get_string_from_utf8())
			elif pkt.size() >= 4 and pkt[0] == 0x53 and pkt[1] == 0x42 and pkt[2] == 0x56 and pkt[3] == 0x50:
				portal_frame_received.emit(pkt)
			elif pkt.size() >= 4 and pkt[0] == 0x53 and pkt[1] == 0x42 and pkt[2] == 0x54 and pkt[3] == 0x50:
				topology_packet_received.emit(pkt)
			elif pkt.size() >= 4 and pkt[0] == 0x53 and pkt[1] == 0x42 and pkt[2] == 0x54 and pkt[3] == 0x58:
				texture_packet_received.emit(pkt)
			elif pkt.size() >= 12 and pkt[0] == 0x53 and pkt[1] == 0x42 and pkt[2] == 0x56 and pkt[3] == 0x41:
				voice_packet_received.emit(pkt)
			else:
				mesh_packet_received.emit(pkt)
			processed += 1
			if _ws.get_ready_state() != WebSocketPeer.STATE_OPEN:
				break

		if _ws.get_ready_state() == WebSocketPeer.STATE_OPEN:
			if _last_rx_time > 0.0 and (_now_sec() - _last_rx_time) >= RX_IDLE_TIMEOUT_SEC:
				print("[SpatialBlend] Relay silent for %.1fs; resetting connection..." % (_now_sec() - _last_rx_time))
				_ws.close(1001, "Heartbeat timeout")
				_ws.poll()
				_ws = WebSocketPeer.new()
				_configure_ws_buffers()
				_welcome_received = false
				_handshake_sent = false
				host_connected = false
				is_session_host = false
				_last_state = WebSocketPeer.STATE_CLOSED
				_last_rx_time = 0.0
				disconnected_from_relay.emit("Heartbeat timeout")
				if _want_connected:
					connection_state_changed.emit("Reconnecting...")
					_schedule_reconnect()
				else:
					connection_state_changed.emit("Disconnected")
				return

			_presence_accum += delta
			_ping_accum += delta
			if _ping_accum >= PING_INTERVAL_SEC:
				_ping_accum = 0.0
				_send_json({"type": "ping", "t": Time.get_unix_time_from_system()})

	elif state == WebSocketPeer.STATE_CLOSED and _last_state != WebSocketPeer.STATE_CLOSED:
		var close_code: int = _ws.get_close_code()
		var reason: String = _ws.get_close_reason()
		if reason.is_empty():
			reason = "Connection closed (code %d)" % close_code
		var was_connected: bool = _welcome_received
		_welcome_received = false
		_handshake_sent = false
		host_connected = false
		is_session_host = false
		peer_id = ""
		_connect_started_time = 0.0
		_last_rx_time = 0.0
		if _kicked_pending_close:
			_kicked_pending_close = false
			_last_state = state
			return
		if _auth_failed_pending_close:
			_auth_failed_pending_close = false
			_last_state = state
			return
		if close_code == 4001:
			_want_connected = false
			if was_connected:
				disconnected_from_relay.emit(reason)
			connection_state_changed.emit("Auth Failed")
			auth_failed.emit(reason)
		elif close_code == 4003:
			_want_connected = false
			connection_state_changed.emit("Kicked")
			kicked_from_session.emit(reason)
		else:
			disconnected_from_relay.emit(reason)
			if _want_connected:
				connection_state_changed.emit("Reconnecting...")
				_schedule_reconnect()
			else:
				connection_state_changed.emit("Disconnected")

	_last_state = state


func _send_hello() -> void:
	var clean_name: String = display_name.strip_edges().substr(0, 24).strip_edges()
	if clean_name.is_empty():
		clean_name = "Artist"
	var msg: Dictionary = {
		"type": "hello",
		"protocol_version": PROTOCOL_VERSION,
		"role": "client",
		"room": room_name,
		"name": clean_name,
		"display_name": clean_name,
		"is_host": claim_host,
		"mode": local_mode,
		"avatar_scale": clampf(local_avatar_scale, 0.1, 10.0),
	}
	if not host_token.is_empty():
		msg["host_token"] = host_token
	if not peer_color.is_empty():
		msg["color"] = peer_color
	_send_json(msg)


func _send_json(payload: Dictionary) -> void:
	if _ws.get_ready_state() != WebSocketPeer.STATE_OPEN:
		return
	var text: String = JSON.stringify(payload)
	_ws.send_text(text)


func _handle_text_packet(raw_text: String) -> void:
	_last_rx_time = _now_sec()
	var parsed: Variant = JSON.parse_string(raw_text)
	if not (parsed is Dictionary):
		return
	var msg: Dictionary = parsed
	var mtype: String = str(msg.get("type", ""))

	match mtype:
		"auth_required":
			var nonce: String = str(msg.get("nonce", ""))
			var proof: String = compute_auth_proof(auth_password, nonce, room_name, "client")
			_send_json({"type": "auth", "proof": proof})

		"welcome":
			peer_id = str(msg.get("peer_id", ""))
			room_name = str(msg.get("room", room_name))
			display_name = str(msg.get("display_name", msg.get("name", display_name)))
			peer_color = str(msg.get("color", "#4CC9F0"))
			host_connected = bool(msg.get("host_connected", false))
			is_session_host = bool(msg.get("is_host", false))
			_welcome_received = true
			_reconnect_delay = 1.5
			connection_state_changed.emit("Connected (%s)" % room_name)
			connected_to_relay.emit(msg)

		"KICKED":
			var k_reason: String = str(msg.get("reason", "Removed by session host"))
			_kicked_pending_close = true
			_want_connected = false
			_welcome_received = false
			_handshake_sent = false
			is_session_host = false
			host_connected = false
			peer_id = ""
			if _ws.get_ready_state() != WebSocketPeer.STATE_CLOSED:
				_ws.close(4003, k_reason.substr(0, 96))
				_ws.poll()
			connection_state_changed.emit("Kicked")
			kicked_from_session.emit(k_reason)

		"peer_role_updated":
			if str(msg.get("peer_id", "")) == peer_id:
				is_session_host = bool(msg.get("is_host", false))

		"peer_joined":
			var pinfo: Variant = msg.get("peer", {})
			if pinfo is Dictionary:
				if str(pinfo.get("role", "")) == "host":
					host_connected = true
				peer_joined.emit(pinfo)

		"peer_left":
			var left_id: String = str(msg.get("peer_id", ""))
			host_connected = bool(msg.get("host_connected", host_connected))
			peer_left.emit(left_id, host_connected)

		"presence":
			presence_received.emit(msg)

		"scene_state":
			scene_state_received.emit(msg)

		"lease_update":
			var oid: String = str(msg.get("object_id", ""))
			var owner_id: String = "" if msg.get("owner_id") == null else str(msg.get("owner_id"))
			var owner_name: String = "" if msg.get("owner_name") == null else str(msg.get("owner_name"))
			var owner_color: String = "#FFFFFF" if msg.get("owner_color") == null else str(msg.get("owner_color"))
			var expires_at: float = float(msg.get("expires_at", 0.0))
			lease_updated.emit(oid, owner_id, owner_name, owner_color, expires_at)

		"lease_denied":
			lease_denied.emit(str(msg.get("object_id", "")), str(msg.get("owner_name", "another peer")))

		"cmd_ack":
			cmd_ack_received.emit(msg)

		"render_result":
			render_result_received.emit(msg)

		"edge_loop_result":
			edge_loop_result_received.emit(msg)

		"node_tree_state":
			node_tree_state_received.emit(msg)

		"node_catalog_result":
			node_catalog_received.emit(msg)

		"timeline_state":
			timeline_state_received.emit(msg)

		"onion_skin_state":
			onion_skin_received.emit(msg)

		"motion_path_state":
			motion_path_received.emit(msg)

		"camera_preview_result":
			camera_preview_received.emit(msg)

		"file_list_result":
			file_list_received.emit(msg)

		"file_saved":
			file_saved_received.emit(msg)

		"file_exported":
			file_exported_received.emit(msg)

		"reference_image_result":
			reference_image_received.emit(msg)

		"sbtx_meta":
			sbtx_meta_received.emit(msg)

		"uv_layout_result":
			uv_layout_received.emit(msg)

		"physics_progress":
			physics_progress_received.emit(msg)

		"render_progress":
			render_progress_received.emit(msg)

		"world_state":
			world_state_received.emit(msg)

		"compositor_state":
			compositor_state_received.emit(msg)

		"fcurve_state":
			fcurve_state_received.emit(msg)

		"nla_state":
			nla_state_received.emit(msg)

		"driver_state":
			driver_state_received.emit(msg)

		"vse_state":
			vse_state_received.emit(msg)

		"clip_tracking_state":
			clip_tracking_state_received.emit(msg)

		"catalog_result":
			catalog_result_received.emit(msg)

		"spreadsheet_state":
			spreadsheet_state_received.emit(msg)

		"vse_preview":
			vse_preview_received.emit(msg)

		"clip_preview":
			clip_preview_received.emit(msg)

		"image_state":
			image_state_received.emit(msg)

		"asset_browser_state":
			asset_browser_state_received.emit(msg)

		"outliner_data":
			outliner_data_received.emit(msg)

		"prefs_state":
			prefs_state_received.emit(msg)

		"f3_search_result":
			f3_search_result_received.emit(msg)

		"info_log_state":
			info_log_state_received.emit(msg)

		"text_blocks_state":
			text_blocks_state_received.emit(msg)

		"fmodifier_state":
			fmodifier_state_received.emit(msg)

		"freestyle_state":
			freestyle_state_received.emit(msg)

		"compositor_preview":
			compositor_preview_received.emit(msg)

		"properties_context_state":
			properties_context_state_received.emit(msg)

		"viewport_popover_state":
			viewport_popover_state_received.emit(msg)

		"viewport_sidebar_state":
			viewport_sidebar_state_received.emit(msg)

		"editor_inspector_state":
			editor_inspector_state_received.emit(msg)

		"last_op_schema_state":
			last_op_schema_state_received.emit(msg)

		"gp3_layers_state":
			gp3_layers_state_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"mask_list":
			mask_list_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"light_linking_state":
			light_linking_state_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"bake_result":
			bake_result_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"blend_contents_state":
			blend_contents_state_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"bone_collections_state":
			bone_collections_state_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"pose_assets_state":
			pose_assets_state_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"keying_sets_state":
			keying_sets_state_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"timeline_markers":
			timeline_markers_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"reload_strips":
			reload_strips_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"gui_handoff_ready":
			gui_handoff_ready_received.emit(msg)
			host_event_received.emit(mtype, msg)

		"mask_state", "markers_state", "view_layer_state", "asset_catalogs_state", "recovery_files_state":
			host_event_received.emit(mtype, msg)

		"error":
			var ecode: String = str(msg.get("code", "error"))
			var emsg: String = str(msg.get("message", "Unknown error"))
			if ecode == "auth_failed":
				var was_connected: bool = _welcome_received
				_want_connected = false
				_welcome_received = false
				_handshake_sent = false
				host_connected = false
				is_session_host = false
				peer_id = ""
				_auth_failed_pending_close = true
				if was_connected:
					disconnected_from_relay.emit(emsg)
				connection_state_changed.emit("Auth Failed")
				auth_failed.emit(emsg)
			error_received.emit(ecode, emsg)

		"pong":
			_last_rx_time = _now_sec()


# ---------------------------------------------------------------------------
# High-Level Outbound API
# ---------------------------------------------------------------------------

func send_presence(
	mode: String,
	tool: String,
	cam_pos: Vector3,
	cam_rot: Quaternion,
	fov: float,
	aspect: float,
	cursor_pos: Vector3,
	ray_origin: Vector3,
	ray_dir: Vector3,
	cursor_active: bool,
	force: bool = false,
	avatar_scale: float = 1.0,
	primary_pointer: Dictionary = {},
	secondary_pointer: Dictionary = {}
) -> void:
	if not is_connected_and_ready():
		return
	if not force and _presence_accum < PRESENCE_INTERVAL_SEC:
		return
	_presence_accum = 0.0

	var norm_mode: String = "VR" if mode.strip_edges().to_upper() == "VR" else "DESKTOP"
	var clamped_scale: float = clampf(avatar_scale, 0.1, 10.0)
	local_mode = norm_mode
	local_avatar_scale = clamped_scale

	var q: Quaternion = cam_rot.normalized()
	var head_dict: Dictionary = {
		"pos": [cam_pos.x, cam_pos.y, cam_pos.z],
		"rot": [q.x, q.y, q.z, q.w],
		"fov": fov,
		"aspect": aspect,
	}
	var pri_dict: Dictionary = primary_pointer
	if pri_dict.is_empty():
		pri_dict = {
			"active": cursor_active,
			"origin": [ray_origin.x, ray_origin.y, ray_origin.z],
			"end_point": [cursor_pos.x, cursor_pos.y, cursor_pos.z],
			"is_interacting": false,
		}
	var sec_dict: Dictionary = secondary_pointer
	if norm_mode != "VR" or sec_dict.is_empty():
		sec_dict = {
			"active": false,
			"origin": [0.0, 0.0, 0.0],
			"end_point": [0.0, 0.0, 0.0],
			"is_interacting": false,
		}

	_send_json({
		"type": "presence",
		"display_name": display_name.substr(0, 24),
		"is_host": is_session_host,
		"mode": norm_mode,
		"avatar_scale": clamped_scale,
		"tool": tool,
		"head_transform": head_dict,
		"primary_pointer": pri_dict,
		"secondary_pointer": sec_dict,
		"camera": head_dict,
		"cursor": {
			"pos": [cursor_pos.x, cursor_pos.y, cursor_pos.z],
			"ray_origin": [ray_origin.x, ray_origin.y, ray_origin.z],
			"ray_dir": [ray_dir.x, ray_dir.y, ray_dir.z],
			"active": cursor_active,
		},
	})


func send_kick_peer(target_peer_id: String, reason: String = "Removed by session host") -> void:
	if not is_connected_and_ready() or target_peer_id.is_empty() or not is_session_host:
		return
	_send_json({
		"type": "kick_peer",
		"target_peer_id": target_peer_id,
		"reason": reason,
	})


func send_command(op: String, object_id: String = "", params: Dictionary = {}) -> String:
	if not is_connected_and_ready():
		return ""
	_req_counter += 1
	var req_id: String = "c_%04d" % _req_counter
	_send_json({
		"type": "cmd",
		"req_id": req_id,
		"op": op,
		"object_id": object_id,
		"params": params,
	})
	return req_id


func acquire_lease(object_id: String) -> void:
	if not is_connected_and_ready() or object_id.is_empty():
		return
	_send_json({
		"type": "lease_acquire",
		"object_id": object_id,
	})


func release_lease(object_id: String) -> void:
	if not is_connected_and_ready() or object_id.is_empty():
		return
	_send_json({
		"type": "lease_release",
		"object_id": object_id,
	})


func send_binary(payload: PackedByteArray) -> void:
	if payload.is_empty() or _ws == null or not _welcome_received:
		return
	if _ws.get_ready_state() != WebSocketPeer.STATE_OPEN:
		return
	_ws.send(payload, WebSocketPeer.WRITE_MODE_BINARY)
