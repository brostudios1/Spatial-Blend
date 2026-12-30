extends Node3D

## SpatialBlend Thin Client Main Bootstrapper (Godot 4.7+ OpenXR + Desktop Viewport).
##
## Programmatic Scene Graph: `scenes/main.tscn` contains only this root Node3D.
##
## Key Workflows:
##   - Auto-detects OpenXR VR on startup and auto-connects to ws://127.0.0.1:8765 (studio-1)
##   - Press F9 (or click VR/Desktop toggle) to switch cleanly between OpenXR VR and Desktop mode at runtime
##   - Full Object / Vertex (Nodes) / Edge / Face selection modes, procedural materials,
##     camera placement, lights, 19-bone humanoid avatar rig, and quick Blender still renders

const DEFAULT_RELAY_URL: String = "ws://127.0.0.1:8765"
const DEFAULT_ROOM: String = "studio-1"
const SELECTION_MODES: Array[String] = ["object", "vertex", "edge", "face"]
const VR_HANDOFF_PATH: String = "user://vr_handoff.json"
const ActionDispatcherScript = preload("res://scripts/action_dispatcher.gd")
const PanelSyncBridgeScript = preload("res://scripts/panel_sync_bridge.gd")
const SessionHUDControllerScript = preload("res://scripts/session_hud_controller.gd")

var _action_dispatcher: RefCounted = null
var _panel_sync_bridge: RefCounted = null
var _session_hud: RefCounted = null

var world_root: Node3D
var mesh_builder: SpatialMeshBuilder
var peer_presence: PeerPresenceManager
var network: SpatialNetworkClient
var local_stack: LocalStackManager
var vr_rig: VRRigController
var desktop_ctrl: DesktopController
var spatial_palette: SpatialPalette
var blender_portal: BlenderWindowPortal

# SpatialBlend v2 Subsystems (Phases 1-4)
var _studio_env_node: WorldEnvironment = null
var _studio_key_light: DirectionalLight3D = null
var _studio_fill_light: DirectionalLight3D = null
var _studio_rim_light: DirectionalLight3D = null
var _studio_grid_node: MeshInstance3D = null
var window_mgr: SpatialWindowManager = null
var workspace_palette: UIWorkspacePalette = null
var transform_gizmo: SpatialTransformGizmo = null
var spatial_env: SpatialEnvironmentManager = null
var virtual_keyboard: UIVirtualKeyboard = null
var file_menu: UIFileMenu = null
var network_panel: UINetworkPanel = null
var outliner_panel: UIOutlinerPanel = null
var properties_panel: UIPropertiesPanel = null
var topo_overlay: EditTopologyOverlay = null
var node_graph: SpatialNodeGraph = null
const UINodeSidebarScript = preload("res://scripts/ui_node_sidebar.gd")
const UIVSEScript = preload("res://scripts/ui_vse_editor.gd")
const UIMotionTrackScript = preload("res://scripts/ui_motion_track.gd")
const UISpreadsheetScript = preload("res://scripts/ui_spreadsheet.gd")
const UIImageEditorScript = preload("res://scripts/ui_image_editor.gd")
const UIAssetBrowserScript = preload("res://scripts/ui_asset_browser.gd")
const UIPreferencesScript = preload("res://scripts/ui_preferences.gd")
const UIF3SearchScript = preload("res://scripts/ui_f3_search.gd")
const UIViewportPopoversScript = preload("res://scripts/ui_viewport_popovers.gd")
const UIViewportSidebarScript = preload("res://scripts/ui_viewport_sidebar.gd")
const UIAdjustLastOpScript = preload("res://scripts/ui_adjust_last_op.gd")
const UIEditorInspectorScript = preload("res://scripts/ui_editor_inspector.gd")
var node_sidebar: Node3D = null
var vse_panel: Node3D = null
var motion_track_panel: Node3D = null
var spreadsheet_panel: Node3D = null
var image_editor_panel: Node3D = null
var asset_browser_panel: Node3D = null
var preferences_panel: Node3D = null
var f3_search_panel: Node3D = null
var viewport_popovers_panel: Node3D = null
var viewport_sidebar_panel: Node3D = null
var adjust_last_op_panel: Node3D = null
var editor_inspector_panel: Node3D = null
var spatial_timeline: SpatialTimeline = null
var armature_mgr: SpatialArmatureManager = null
# Phase 5 Spatial Subsystems (UV, 3D Texture/Weight Paint, Look-Dev & Async Render Queue)
var uv_editor: UIUVEditorPanel = null
var uv_paint: SpatialUVPaintController = null
const UICameraMonitorScript = preload("res://scripts/ui_camera_monitor.gd")

var render_lookdev: UIRenderLookDevPanel = null
var camera_monitor: Node3D = null
var vr_qol: VRQoLTools = null
var _uv_checker_enabled: bool = false
var _sculpt_dyntopo_enabled: bool = false
var _gp3_layer_counter: int = 1
var voice_chat: VoiceChatManager = null
var _hidden_peer_ui: Dictionary = {} # peer_id -> true
var _last_users_ui_sig: String = ""
var _pinned_shape_key_obj: String = ""
var _pinned_shape_key_name: String = ""
var _gp3_color: Color = Color(1.0, 0.85, 0.25, 1.0)
var _gp3_radius: float = 0.018
var _in_edit_mode: bool = false
var _scope_isolated: bool = false
var _rename_target_id: String = ""

var _xr_interface: XRInterface = null
var _xr_interface_override: XRInterface = null
var _vr_handoff_path_override: String = ""
var _xr_signals_connected: bool = false
var _xr_signals_iface: XRInterface = null
var _xr_session_focussed: bool = false
# VR was active when the runtime stopped the session (headset asleep), so resume when the session begins again.
var _vr_resume_pending: bool = false
var _vr_resume_palette_visible: bool = true
# The runtime ended the session for good (Quit from the headset menu); only a relaunch can start a new one.
var _xr_instance_exited: bool = false
var _status_toast_gen: int = 0
var _vr_toggle_queued: bool = false
var _native_window_size: Vector2i = Vector2i(1440, 900)
var _is_vr_mode: bool = false
var _active_tool: String = "select"
var _selection_mode: String = "object"
var _selected_object_id: String = ""
var _selected_object_ids: Array[String] = []
var _multi_select_mode: bool = false
var _selection_explicitly_cleared: bool = false
var _wireframe_enabled: bool = false
var _active_blender_ui_mode: String = "object"
var _last_blender_ctx_sig: String = ""
var _last_blender_active_obj: String = ""
var _ui_tick_player: AudioStreamPlayer = null
var _ui_tick_playback: AudioStreamGeneratorPlayback = null
var _xr_runtime_detected: bool = false
var _boot_had_openxr: bool = false
var _relaunching_for_vr: bool = false
var _handoff_state: Dictionary = {}
var _cached_active_runtime_label: String = ""
var _cached_active_runtime_path: String = ""

# Programmatic HUD references
var _hud_layer: CanvasLayer
var _desktop_panel_layer: CanvasLayer = null
var _connect_card: PanelContainer
var _network_config_btn: Button
var _role_option: OptionButton
var _local_only_check: CheckBox
var _share_url_row: HBoxContainer
var _share_url_lbl: Label
var _copy_url_btn: Button = null
var _prev_role_mode: int = 0
var _client_only_override: bool = false
var _url_edit: LineEdit
var _room_edit: LineEdit
var _name_edit: LineEdit
var _password_edit: LineEdit
var _tls_encrypt_check: CheckBox
var _tls_self_signed_check: CheckBox
var _sec_status_lbl: Label = null
var _paste_invite_btn: Button = null
var _active_tls_cert_path: String = ""
var _active_host_token: String = ""
var _local_stack_launch_seq: int = 0
var _local_avatar_scale: float = 1.0
var _connect_btn: Button
var _connect_ack_btn: Button
var _local_row: HBoxContainer
var _local_start_btn: Button
var _local_gui_check: CheckBox
var _dep_status_lbl: Label
var _dep_setup_row: HBoxContainer
var _blender_file_dialog: FileDialog
var _desktop_users_count_lbl: Label = null
var _desktop_self_user_lbl: Label = null
var _desktop_self_mute_btn: Button = null
var _desktop_users_list_box: VBoxContainer = null
var _desktop_avatar_scale_lbl: Label = null
var _desktop_avatar_scale_slider: HSlider = null
var _desktop_kick_confirm_deadline: Dictionary = {}
var _desktop_kicked_banner: PanelContainer = null
var _desktop_kicked_lbl: Label = null
var _kicked_dialog: AcceptDialog = null
var _mode_badge: Button
var _blender_gui_btn: Button = null
var _blender_host_is_background: bool = true
var _blender_gui_swap_pending: bool = false
var _blender_gui_swap_target: bool = false
var _blender_gui_swap_open_portal: bool = false
var _blender_gui_swap_seq: int = 0
var _desktop_panels_menu: MenuButton = null
var _desktop_workspace_menu: MenuButton = null
var _desktop_tools_menu: MenuButton = null
var _desktop_mat_btn: Button = null
var _status_pill: Label
var _stats_label: Label
var _modal_banner: Label
var _param_slider: HSlider
var _param_label: Label
var _sel_mode_buttons: Dictionary = {}
var _tool_buttons: Dictionary = {}
var _toast_box: VBoxContainer


func _get_action_dispatcher() -> RefCounted:
	if _action_dispatcher == null:
		_action_dispatcher = ActionDispatcherScript.new(self)
	return _action_dispatcher


func _get_panel_sync_bridge() -> RefCounted:
	if _panel_sync_bridge == null:
		_panel_sync_bridge = PanelSyncBridgeScript.new(self)
	return _panel_sync_bridge


func _get_session_hud() -> RefCounted:
	if _session_hud == null:
		_session_hud = SessionHUDControllerScript.new(self)
	return _session_hud


func _ready() -> void:
	set_process_input(true)
	set_process_unhandled_input(true)
	if DisplayServer.get_name() != "headless":
		var init_sz: Vector2i = DisplayServer.window_get_size()
		if init_sz.x > 0 and init_sz.y > 0:
			_native_window_size = init_sz
	_build_studio_environment()
	_build_world_graph()
	_build_network_and_controllers()
	_build_hud_overlay()
	_wire_signals()

	# Auto-detect active OpenXR headset/runtime (headset via OpenXR runtime).
	_xr_interface = _resolve_openxr_interface()
	if _xr_interface != null:
		_connect_xr_interface_signals(_xr_interface)
	if _xr_interface != null and not _xr_interface.is_initialized():
		_xr_interface.initialize()
	var xr_ready: bool = _xr_interface != null and _xr_interface.is_initialized()
	_boot_had_openxr = xr_ready
	_handoff_state = _consume_vr_handoff_if_present()
	var has_handoff: bool = not _handoff_state.is_empty()
	if xr_ready:
		vr_rig.reset_to_studio_spawn()
		_set_vr_mode(true, false, false)
		print("[SpatialBlend] OpenXR active — booted in VR mode (F8 toggles VR <-> Desktop)")
		if has_handoff:
			_show_toast("OpenXR VR active — preserved live Blender session (F8 toggles Desktop)", Color(0.26, 0.92, 0.72))
		else:
			_show_toast("OpenXR VR active — F8 toggles Desktop mode • Y/B toggles Hand Menu", Color(0.26, 0.92, 0.72))
	else:
		_set_vr_mode(false, false, false)
		print("[SpatialBlend] No OpenXR headset detected — booted in Desktop mode (F8 toggles VR <-> Desktop)")
		if has_handoff and bool(_handoff_state.get("requested_vr", false)):
			var rt_label: String = _detect_active_openxr_runtime_label(true)
			_show_toast("OpenXR failed on launch (active runtime: %s) — verify headset/runtime and press F8 to retry" % rt_label, Color(1.0, 0.62, 0.25))
	# Allow environment overrides (useful for LAN deployments & automated UI stress suites)
	var env_url: String = OS.get_environment("SB_RELAY_URL").strip_edges()
	if not env_url.is_empty():
		_url_edit.text = env_url
	var env_room: String = OS.get_environment("SB_ROOM").strip_edges()
	if not env_room.is_empty():
		_room_edit.text = env_room
	var env_pw: String = OS.get_environment("SB_PASSWORD").strip_edges()
	if not env_pw.is_empty() and _password_edit != null:
		_password_edit.text = env_pw

	if not xr_ready and not (has_handoff and bool(_handoff_state.get("requested_vr", false))):
		_show_toast("Auto-connecting to %s (%s)..." % [_url_edit.text, _room_edit.text], Color(0.36, 0.84, 1.0))

	# Restore session settings across seamless VR hot-relaunch handoff without restarting Blender/Relay.
	var deps: Dictionary = local_stack.get_last_dependencies()
	_refresh_local_stack_ui(deps)
	if has_handoff:
		_apply_vr_handoff_state(_handoff_state, xr_ready)
		_refresh_local_stack_ui(local_stack.get_last_dependencies())
		var h_pw: String = _password_edit.text.strip_edges() if _password_edit != null else ""
		var h_allow_ss: bool = _tls_self_signed_check != null and _tls_self_signed_check.button_pressed
		var h_err: Error = network.connect_to_room(_url_edit.text, _room_edit.text, _name_edit.text, "", h_pw, _active_tls_cert_path, h_allow_ss, _is_host_role_selected(), _active_host_token)
		if h_err == OK:
			_connect_btn.text = "Disconnect"
		return

	# Standalone VR Thin Client (Meta Quest / Steam Frame): strip all host functions, Client join only
	if _is_client_only_build():
		if _role_option != null and _role_option.item_count >= 3:
			_role_option.select(2) # Client role
			_role_option.disabled = true
		if _url_edit != null and env_url.is_empty():
			_url_edit.text = "wss://spatialblend-relay.fly.dev"
		_refresh_connection_role_ui()
		_sync_network_panel_ui()
		if xr_ready and network_panel != null:
			network_panel.toggle_visible(vr_rig.get_camera_world_transform())
		_show_toast("Standalone VR Client Ready — Join a PC Cloud Host or LAN Host", Color(0.36, 0.90, 1.0))
		return

	# Standalone release auto-boot: if launched from a packaged binary without a custom remote URL,
	# automatically spin up local Relay + Blender Host (or prompt to install Blender if missing!).
	var is_standalone_ui: bool = (not OS.has_feature("editor")) and DisplayServer.get_name() != "headless"
	var allow_autostart: bool = is_standalone_ui and env_url.is_empty() and OS.get_environment("SB_NO_AUTOSTART").is_empty()
	if allow_autostart:
		if bool(deps.get("ready", false)):
			if _password_edit != null and _password_edit.text.strip_edges().is_empty():
				_password_edit.text = LocalStackManager.generate_random_password()
			_on_start_local_studio_pressed()
			return
		else:
			_connect_card.visible = true
			_show_toast("Blender 5.3+ not detected — click 'Install Blender' or 'Locate Blender...' to begin.", Color(1.0, 0.72, 0.25))
			return

	# Auto-connect to local relay_server on startup for immediate Blender sync.
	var start_pw: String = _password_edit.text.strip_edges() if _password_edit != null else ""
	var allow_ss: bool = _tls_self_signed_check != null and _tls_self_signed_check.button_pressed
	var err: Error = network.connect_to_room(_url_edit.text, _room_edit.text, _name_edit.text, "", start_pw, _active_tls_cert_path, allow_ss, _is_host_role_selected(), _active_host_token)
	if err == OK:
		_connect_btn.text = "Disconnect"


func _notification(what: int) -> void:
	if what == NOTIFICATION_WM_CLOSE_REQUEST and local_stack != null and not _relaunching_for_vr:
		local_stack.stop_local_stack()


func _process(_delta: float) -> void:
	_publish_local_presence()
	_update_stats_readout()
	if not _is_vr_mode and DisplayServer.get_name() != "headless":
		var os_sz: Vector2i = DisplayServer.window_get_size()
		if os_sz.x >= 320 and os_sz.y >= 240:
			_native_window_size = os_sz


func _resolve_openxr_interface() -> XRInterface:
	if _xr_interface_override != null:
		return _xr_interface_override
	return XRServer.find_interface("OpenXR")


func _connect_xr_interface_signals(iface: XRInterface) -> void:
	if iface == null or (_xr_signals_connected and _xr_signals_iface == iface):
		return
	var sig_map: Dictionary = {
		&"session_begun": _on_xr_session_begun,
		&"session_stopping": _on_xr_session_stopping,
		&"instance_exiting": _on_xr_instance_exiting,
		&"session_focussed": _on_xr_session_focussed,
		&"session_visible": _on_xr_session_visible,
		&"session_loss_pending": _on_xr_session_loss_pending,
		&"pose_recentered": _on_xr_pose_recentered,
	}
	for sig_name in sig_map.keys():
		var cb: Callable = sig_map[sig_name]
		if iface.has_signal(sig_name) and not iface.is_connected(sig_name, cb):
			iface.connect(sig_name, cb)
	_xr_signals_connected = true
	_xr_signals_iface = iface


func _on_xr_session_begun() -> void:
	print("[SpatialBlend] OpenXR session begun")
	_xr_runtime_detected = true
	if _vr_resume_pending and not _is_vr_mode:
		_resume_vr_after_wake.call_deferred()
	_refresh_vr_recovery_button()


func _resume_vr_after_wake() -> void:
	if not _vr_resume_pending or _is_vr_mode:
		return
	_vr_resume_pending = false
	print("[SpatialBlend] OpenXR session is back — resuming VR mode")
	_set_vr_mode(true, true, false)
	if _is_vr_mode and window_mgr != null:
		window_mgr.set_panel_visible("workspace_palette", _vr_resume_palette_visible)


func _on_xr_instance_exiting() -> void:
	print("[SpatialBlend] OpenXR instance exiting — F8 will relaunch into VR")
	_vr_resume_pending = false
	_xr_instance_exited = true


func _on_xr_session_focussed() -> void:
	print("[SpatialBlend] OpenXR session focussed")
	_xr_runtime_detected = true
	_xr_session_focussed = true
	_refresh_vr_recovery_button()


func _on_xr_session_visible() -> void:
	print("[SpatialBlend] OpenXR session visible (input focus lost) — cancelling active VR interactions")
	_xr_session_focussed = false
	if vr_rig != null:
		vr_rig.cancel_active_interaction(false)
	if window_mgr != null:
		window_mgr.reset_all_pointers()
	_set_status_strip_idle()


func _on_xr_session_stopping() -> void:
	print("[SpatialBlend] OpenXR session stopping — restoring Desktop mode")
	_xr_session_focussed = false
	if vr_rig != null:
		vr_rig.cancel_active_interaction(false)
	if _is_vr_mode or (get_viewport() != null and get_viewport().use_xr):
		_vr_resume_pending = _is_vr_mode
		_vr_resume_palette_visible = window_mgr == null or window_mgr.is_panel_visible("workspace_palette")
		_set_vr_mode(false, false, true)
		_show_toast("OpenXR session stopped — restored Desktop mode (press F8 to reconnect VR)", Color(1.0, 0.72, 0.28))


func _on_xr_session_loss_pending() -> void:
	print("[SpatialBlend] OpenXR session loss pending — restoring Desktop mode")
	_xr_session_focussed = false
	if vr_rig != null:
		vr_rig.cancel_active_interaction(false)
	if _is_vr_mode or (get_viewport() != null and get_viewport().use_xr):
		_set_vr_mode(false, false, true)
		_show_toast("OpenXR headset disconnected — restored Desktop mode (press F8 to reconnect VR)", Color(1.0, 0.56, 0.28))


func _on_xr_pose_recentered() -> void:
	print("[SpatialBlend] OpenXR pose recentered")
	if vr_rig != null:
		vr_rig.level_horizon()
		if window_mgr != null and _is_vr_mode:
			window_mgr.set_dock_hand(vr_rig.get_palette_controller(), vr_rig.is_palette_on_right())
	_publish_local_presence(true)


func _detect_active_openxr_runtime_label(force_refresh: bool = false) -> String:
	if not force_refresh and not _cached_active_runtime_label.is_empty():
		return _cached_active_runtime_label
	var raw_path: String = OS.get_environment("XR_RUNTIME_JSON").strip_edges()
	if raw_path.is_empty() and OS.get_name() == "Windows" and DisplayServer.get_name() != "headless":
		var out_lines: Array = []
		var rc: int = OS.execute("reg", PackedStringArray(["query", "HKLM\\SOFTWARE\\Khronos\\OpenXR\\1", "/v", "ActiveRuntime"]), out_lines, false)
		if rc == 0:
			for raw_entry in out_lines:
				for ln in str(raw_entry).split("\n"):
					var reg_idx: int = ln.find("REG_SZ")
					if reg_idx >= 0:
						raw_path = ln.substr(reg_idx + 6).strip_edges()
						break
				if not raw_path.is_empty():
					break
	elif raw_path.is_empty() and OS.get_name() == "Linux":
		var home_dir: String = OS.get_environment("HOME").strip_edges()
		for cand in [home_dir.path_join(".config/openxr/1/active_runtime.json"), "/etc/xdg/openxr/1/active_runtime.json"]:
			if not cand.is_empty() and FileAccess.file_exists(cand):
				raw_path = cand
				break
	_cached_active_runtime_path = raw_path
	_cached_active_runtime_label = raw_path.get_file() if not raw_path.is_empty() else "unknown"
	return _cached_active_runtime_label


func _get_vr_handoff_path() -> String:
	if not _vr_handoff_path_override.is_empty():
		return _vr_handoff_path_override
	return VR_HANDOFF_PATH


func _save_vr_handoff_state(prev_cam: Transform3D) -> bool:
	var pids: Dictionary = local_stack.get_stack_pids() if local_stack != null else {"relay_pid": -1, "blender_pid": -1}
	var payload: Dictionary = {
		"ts_unix": Time.get_unix_time_from_system(),
		"requested_vr": true,
		"relay_url": _url_edit.text if _url_edit != null else DEFAULT_RELAY_URL,
		"room": _room_edit.text if _room_edit != null else DEFAULT_ROOM,
		"name": _name_edit.text if _name_edit != null else "Artist",
		"password": _password_edit.text if _password_edit != null else "",
		"use_tls": _tls_encrypt_check == null or _tls_encrypt_check.button_pressed,
		"allow_self_signed": _tls_self_signed_check == null or _tls_self_signed_check.button_pressed,
		"role_index": _role_option.selected if _role_option != null else 0,
		"local_only": _local_only_check != null and _local_only_check.button_pressed,
		"tls_cert_path": _active_tls_cert_path,
		"host_token": _active_host_token,
		"blender_launch_cfg": local_stack.get_launch_config() if local_stack != null else {},
		"connect_card_visible": _connect_card != null and _connect_card.visible,
		"relay_pid": int(pids.get("relay_pid", -1)),
		"blender_pid": int(pids.get("blender_pid", -1)),
		"has_live_stack": local_stack != null and local_stack.is_stack_running(),
		"cam_origin": [prev_cam.origin.x, prev_cam.origin.y, prev_cam.origin.z],
		"cam_basis_x": [prev_cam.basis.x.x, prev_cam.basis.x.y, prev_cam.basis.x.z],
		"cam_basis_y": [prev_cam.basis.y.x, prev_cam.basis.y.y, prev_cam.basis.y.z],
		"cam_basis_z": [prev_cam.basis.z.x, prev_cam.basis.z.y, prev_cam.basis.z.z],
		"open_panel_ids": window_mgr.get_open_local_panel_ids() if window_mgr != null else [],
	}
	var hpath: String = _get_vr_handoff_path()
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(hpath).get_base_dir())
	var fa: FileAccess = FileAccess.open(hpath, FileAccess.WRITE)
	if fa == null:
		return false
	fa.store_string(JSON.stringify(payload))
	fa.flush()
	fa.close()
	return true


func _consume_vr_handoff_if_present() -> Dictionary:
	var hpath: String = _get_vr_handoff_path()
	if not FileAccess.file_exists(hpath):
		return {}
	var raw_txt: String = FileAccess.get_file_as_string(hpath)
	var abs_handoff: String = ProjectSettings.globalize_path(hpath)
	if FileAccess.file_exists(abs_handoff):
		DirAccess.remove_absolute(abs_handoff)
	var parsed: Variant = JSON.parse_string(raw_txt)
	if not (parsed is Dictionary):
		return {}
	var data: Dictionary = parsed
	var ts_unix: float = float(data.get("ts_unix", 0.0))
	if absf(Time.get_unix_time_from_system() - ts_unix) > 60.0:
		return {}
	return data


func _apply_vr_handoff_state(state: Dictionary, xr_ready: bool) -> void:
	if state.is_empty():
		return
	if _role_option != null:
		_role_option.select(clampi(int(state.get("role_index", 0)), 0, maxi(0, _role_option.item_count - 1)))
	if _local_only_check != null:
		_local_only_check.button_pressed = bool(state.get("local_only", true))
	if _tls_encrypt_check != null:
		_tls_encrypt_check.button_pressed = bool(state.get("use_tls", true))
	if _tls_self_signed_check != null:
		_tls_self_signed_check.button_pressed = bool(state.get("allow_self_signed", true))
	_active_tls_cert_path = str(state.get("tls_cert_path", ""))
	if state.has("host_token"):
		_active_host_token = str(state.get("host_token", ""))
	if _url_edit != null:
		_url_edit.text = str(state.get("relay_url", DEFAULT_RELAY_URL))
	if _room_edit != null:
		_room_edit.text = str(state.get("room", DEFAULT_ROOM))
	if _name_edit != null and not str(state.get("name", "")).is_empty():
		_name_edit.text = str(state.get("name", ""))
	if _password_edit != null:
		_password_edit.text = str(state.get("password", ""))
	if _connect_card != null:
		_connect_card.visible = bool(state.get("connect_card_visible", false))
	if local_stack != null:
		local_stack.adopt_existing_pids(int(state.get("relay_pid", -1)), int(state.get("blender_pid", -1)))
		var lcfg_v: Variant = state.get("blender_launch_cfg", {})
		if lcfg_v is Dictionary and not (lcfg_v as Dictionary).is_empty():
			local_stack.adopt_launch_config(lcfg_v as Dictionary)
			_blender_host_is_background = not bool((lcfg_v as Dictionary).get("show_gui", false))
	_refresh_connection_role_ui()
	if xr_ready and vr_rig != null and state.get("cam_origin") is Array:
		var o: Array = state.get("cam_origin", [])
		var bx: Array = state.get("cam_basis_x", [])
		var by: Array = state.get("cam_basis_y", [])
		var bz: Array = state.get("cam_basis_z", [])
		if o.size() == 3 and bx.size() == 3 and by.size() == 3 and bz.size() == 3:
			var cam_xf := Transform3D(
				Basis(
					Vector3(float(bx[0]), float(bx[1]), float(bx[2])),
					Vector3(float(by[0]), float(by[1]), float(by[2])),
					Vector3(float(bz[0]), float(bz[1]), float(bz[2]))
				),
				Vector3(float(o[0]), float(o[1]), float(o[2]))
			)
			vr_rig.align_rig_to_camera_transform(cam_xf)
	var open_ids_v: Variant = state.get("open_panel_ids", [])
	if window_mgr != null and open_ids_v is Array:
		var restore_anchor: Transform3D = vr_rig.get_camera_world_transform() if (xr_ready and vr_rig != null) else desktop_ctrl.get_camera_world_transform()
		var rfwd: Vector3 = -restore_anchor.basis.z
		rfwd.y = 0.0
		rfwd = rfwd.normalized() if rfwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		for idx_p in range((open_ids_v as Array).size()):
			var pid: String = str((open_ids_v as Array)[idx_p])
			if pid.is_empty():
				continue
			var rp: SpatialWindowManager.SpatialPanel = window_mgr.get_panel(pid)
			if rp != null:
				rp.global_position = restore_anchor.origin + rfwd * 0.92 + Vector3(float(idx_p) * 0.14, 0.04, 0.0)
				rp.look_at(restore_anchor.origin, Vector3.UP)
				rp.rotate_object_local(Vector3.UP, PI)
				rp.is_pinned = true
				window_mgr.set_panel_visible(pid, true)


func _build_vr_relaunch_args(input_args: PackedStringArray = PackedStringArray()) -> PackedStringArray:
	var src_args: PackedStringArray = OS.get_cmdline_args() if input_args.is_empty() else input_args
	var clean_args := PackedStringArray()
	var has_path_flag: bool = false
	var skip_next: bool = false
	for i in range(src_args.size()):
		if skip_next:
			skip_next = false
			continue
		var arg: String = str(src_args[i])
		if arg == "--xr-mode" or arg == "--log-file":
			skip_next = true
			continue
		if arg.begins_with("--xr-mode=") or arg.begins_with("--log-file="):
			continue
		if arg == "--path" or arg.begins_with("--path="):
			has_path_flag = true
		clean_args.append(arg)
	if OS.has_feature("editor") and not has_path_flag:
		clean_args.append("--path")
		clean_args.append(ProjectSettings.globalize_path("res://"))
	clean_args.append("--xr-mode")
	clean_args.append("on")
	return clean_args


func _trigger_vr_hot_relaunch(prev_cam: Transform3D) -> bool:
	if _relaunching_for_vr:
		return false
	if OS.get_environment("SB_NO_XR_RELAUNCH") == "1" or ("--script" in OS.get_cmdline_args()):
		return false
	if not _save_vr_handoff_state(prev_cam):
		return false
	var relaunch_args: PackedStringArray = _build_vr_relaunch_args()
	if local_stack != null:
		local_stack.set_preserve_on_exit(true)
	_relaunching_for_vr = true
	var rt_label: String = _detect_active_openxr_runtime_label(true)
	print("[SpatialBlend] Hot-relaunching into OpenXR VR (runtime=%s)" % rt_label)
	var child_pid: int = OS.create_process(OS.get_executable_path(), relaunch_args, false)
	if child_pid > 0:
		_show_toast("Attaching OpenXR VR (%s, preserving live session)..." % rt_label, Color(0.26, 0.92, 0.72))
		call_deferred("_finish_vr_relaunch_quit")
		return true
	_relaunching_for_vr = false
	if local_stack != null:
		local_stack.set_preserve_on_exit(false)
	var abs_handoff: String = ProjectSettings.globalize_path(_get_vr_handoff_path())
	if FileAccess.file_exists(abs_handoff):
		DirAccess.remove_absolute(abs_handoff)
	return false


func _finish_vr_relaunch_quit() -> void:
	var tree: SceneTree = get_tree()
	if tree != null:
		tree.quit(0)


func _ensure_vr_stereo_camera_current() -> void:
	if not _is_vr_mode:
		return
	var win: Window = get_window()
	if win != null:
		win.use_xr = true
		RenderingServer.viewport_set_use_xr(win.get_viewport_rid(), true)
	if vr_rig != null:
		if vr_rig.xr_origin != null:
			vr_rig.xr_origin.current = true
		if vr_rig.xr_camera != null:
			vr_rig.xr_camera.current = true
			vr_rig.xr_camera.make_current()


func _refresh_vr_recovery_button() -> void:
	if _mode_badge == null:
		return
	var st := StyleBoxFlat.new()
	st.set_corner_radius_all(5)
	st.content_margin_left = 7
	st.content_margin_right = 7
	st.content_margin_top = 3
	st.content_margin_bottom = 3
	if _is_vr_mode:
		_mode_badge.text = "Flat [F8]"
		st.bg_color = Color(0.16, 0.24, 0.36, 0.95)
		st.border_color = Color(0.34, 0.78, 1.0, 0.90)
		st.set_border_width_all(1)
	else:
		_mode_badge.text = "VR Ready [F8]" if _xr_runtime_detected else "VR [F8]"
		st.bg_color = Color(0.08, 0.48, 0.36, 0.98) if _xr_runtime_detected else Color(0.10, 0.36, 0.44, 0.96)
		st.border_color = Color(0.28, 1.0, 0.74, 1.0)
		st.set_border_width_all(2)
	_mode_badge.add_theme_stylebox_override(&"normal", st)
	_mode_badge.add_theme_color_override(&"font_color", Color(0.96, 1.0, 0.98))
	if workspace_palette != null:
		workspace_palette.set_vr_mode_active(_is_vr_mode)
	_sync_network_panel_ui()


func _input(event: InputEvent) -> void:
	if event.is_action_pressed(&"toggle_vr_mode"):
		_toggle_vr_mode()
		get_viewport().set_input_as_handled()
		return
	if event is InputEventKey:
		var kev: InputEventKey = event
		if kev.pressed and not kev.echo and (kev.keycode == KEY_F7 or kev.physical_keycode == KEY_F7) and not kev.shift_pressed and not kev.ctrl_pressed and not kev.alt_pressed:
			_request_toggle_blender_gui()
			get_viewport().set_input_as_handled()
			return
		if kev.pressed and not kev.echo and kev.keycode == KEY_ESCAPE and not _is_vr_mode:
			if desktop_ctrl != null and desktop_ctrl._pie_menu != null and desktop_ctrl._pie_menu.is_open:
				desktop_ctrl._pie_menu.cancel()
				get_viewport().set_input_as_handled()
				return
			var fo_esc: Control = get_viewport().gui_get_focus_owner()
			if fo_esc is LineEdit or fo_esc is TextEdit:
				fo_esc.release_focus()
				if virtual_keyboard != null and window_mgr != null and window_mgr.is_panel_visible("virtual_keyboard"):
					virtual_keyboard.close()
				get_viewport().set_input_as_handled()
				return
			var in_modal_xfm: bool = desktop_ctrl != null and not desktop_ctrl._modal_mode.is_empty()
			if not in_modal_xfm:
				if render_lookdev != null and render_lookdev.is_result_visible() and render_lookdev.is_result_owned_by_local():
					render_lookdev.set_result_quad_visible(false)
					get_viewport().set_input_as_handled()
					return
				if window_mgr != null and window_mgr.close_top_desktop_panel():
					get_viewport().set_input_as_handled()
					return
				if spatial_env != null and spatial_env.close_top_desktop_ref_board():
					get_viewport().set_input_as_handled()
					return
				if _connect_card != null and _connect_card.visible:
					_connect_card.visible = false
					if _network_config_btn != null:
						_network_config_btn.set_pressed_no_signal(false)
					get_viewport().set_input_as_handled()
					return


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey:
		var kev: InputEventKey = event
		if kev.pressed and not kev.echo:
			var focus_owner: Control = get_viewport().gui_get_focus_owner()
			if focus_owner is LineEdit or focus_owner is TextEdit:
				return
			if kev.keycode == KEY_V and kev.ctrl_pressed and kev.shift_pressed:
				_toggle_vr_mode()
				get_viewport().set_input_as_handled()
				return
			if kev.keycode == KEY_A and kev.alt_pressed:
				_handle_quick_action("clear_selection")
				get_viewport().set_input_as_handled()
				return
			match kev.keycode:
				KEY_F12:
					_handle_quick_action("render_still")
					get_viewport().set_input_as_handled()
				KEY_1:
					if _in_edit_mode:
						_set_selection_mode("vertex")
					else:
						_set_selection_mode("object")
				KEY_2:
					_set_selection_mode("edge" if _in_edit_mode else "vertex")
				KEY_3:
					_set_selection_mode("face" if _in_edit_mode else "edge")
				KEY_4:
					_set_selection_mode("face")


# ---------------------------------------------------------------------------
# F9: Runtime OpenXR VR <-> Native Desktop Mode Toggle
# ---------------------------------------------------------------------------

func _toggle_vr_mode() -> void:
	_vr_resume_pending = false
	if not _is_vr_mode and _xr_instance_exited:
		if _trigger_vr_hot_relaunch(desktop_ctrl.get_camera_world_transform()):
			return
	_set_vr_mode(not _is_vr_mode, true, true)


func _request_toggle_vr_mode() -> void:
	var vp: Viewport = get_viewport()
	if vp != null:
		var fo: Control = vp.gui_get_focus_owner()
		if fo != null:
			fo.release_focus()
	if _vr_toggle_queued:
		return
	_vr_toggle_queued = true
	call_deferred("_flush_queued_vr_toggle")


func _flush_queued_vr_toggle() -> void:
	if not _vr_toggle_queued:
		return
	_vr_toggle_queued = false
	_toggle_vr_mode()


func _reset_desktop_viewport_scale() -> void:
	if _is_vr_mode:
		return
	var win: Window = get_window()
	if win == null:
		return
	win.use_xr = false
	RenderingServer.viewport_set_use_xr(win.get_viewport_rid(), false)
	win.scaling_3d_scale = 1.0
	win.content_scale_mode = Window.CONTENT_SCALE_MODE_DISABLED
	win.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_IGNORE
	win.content_scale_size = Vector2i.ZERO
	win.content_scale_factor = 1.0001
	win.content_scale_factor = 1.0
	if DisplayServer.get_name() != "headless":
		var target_sz: Vector2i = DisplayServer.window_get_size()
		if target_sz.x <= 0 or target_sz.y <= 0:
			target_sz = _native_window_size
		if target_sz.x > 0 and target_sz.y > 0:
			RenderingServer.viewport_set_size(win.get_viewport_rid(), target_sz.x, target_sz.y)
			if win.mode == Window.MODE_WINDOWED:
				var cur_vis: Vector2 = win.get_visible_rect().size
				if cur_vis.distance_to(Vector2(target_sz)) > 2.0:
					win.size = Vector2i(target_sz.x + 1, target_sz.y)
					win.size = target_sz
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_ENABLED)
	if _hud_layer != null:
		_hud_layer.scale = Vector2.ONE
		_hud_layer.offset = Vector2.ZERO
		_hud_layer.transform = Transform2D.IDENTITY
		_hud_layer.follow_viewport_enabled = false
	if _desktop_panel_layer != null:
		_desktop_panel_layer.scale = Vector2.ONE
		_desktop_panel_layer.offset = Vector2.ZERO
		_desktop_panel_layer.transform = Transform2D.IDENTITY
		_desktop_panel_layer.follow_viewport_enabled = false


func _set_vr_mode(enable_vr: bool, notify: bool, sync_pose: bool = true) -> void:
	if enable_vr:
		# Always re-query OpenXRInterface; attempt in-process attach first, then seamless VR hot-relaunch if needed.
		_xr_interface = _resolve_openxr_interface()
		if _xr_interface == null:
			if notify:
				_show_toast("OpenXR interface not found — staying in Desktop mode", Color(1.0, 0.65, 0.25))
			_is_vr_mode = false
			_apply_desktop_active_state()
			return

		if not _xr_interface.is_initialized():
			var ok: bool = _xr_interface.initialize()
			if not ok or not _xr_interface.is_initialized():
				if notify and DisplayServer.get_name() != "headless" and _xr_interface_override == null and not _boot_had_openxr and not _relaunching_for_vr:
					if _trigger_vr_hot_relaunch(desktop_ctrl.get_camera_world_transform()):
						return
				if notify:
					var rt_label: String = _detect_active_openxr_runtime_label(true)
					_show_toast("OpenXR runtime unavailable (active: %s) — verify headset/runtime and press F8" % rt_label, Color(1.0, 0.65, 0.25))
				_is_vr_mode = false
				_apply_desktop_active_state()
				return

		_connect_xr_interface_signals(_xr_interface)
		var prev_cam: Transform3D = desktop_ctrl.get_camera_world_transform()
		XRServer.primary_interface = _xr_interface
		desktop_ctrl.cancel_active_modal()
		if _modal_banner != null:
			_modal_banner.visible = false
			_modal_banner.text = ""
		desktop_ctrl.set_active(false)
		if DisplayServer.get_name() != "headless":
			DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
		# Crisp VR clarity: supersample eye buffers (1.35x), disable blurry foveation, use FXAA (only set when changed).
		var cur_rts_mul: Variant = _xr_interface.get(&"render_target_size_multiplier")
		if cur_rts_mul != null and not is_equal_approx(float(cur_rts_mul), 1.35):
			_xr_interface.set(&"render_target_size_multiplier", 1.35)
		var cur_fov_lvl: Variant = _xr_interface.get(&"foveation_level")
		if cur_fov_lvl != null and int(cur_fov_lvl) != 0:
			_xr_interface.set(&"foveation_level", 0)
		var cur_fov_dyn: Variant = _xr_interface.get(&"foveation_dynamic")
		if cur_fov_dyn != null and bool(cur_fov_dyn) != false:
			_xr_interface.set(&"foveation_dynamic", false)
		var win: Window = get_window()
		if win != null:
			win.scaling_3d_scale = 1.0
			win.screen_space_aa = Viewport.SCREEN_SPACE_AA_FXAA
		else:
			get_viewport().scaling_3d_scale = 1.0
			get_viewport().screen_space_aa = Viewport.SCREEN_SPACE_AA_FXAA
		vr_rig.set_active(true)
		if win != null:
			win.use_xr = true
			RenderingServer.viewport_set_use_xr(win.get_viewport_rid(), true)
		else:
			get_viewport().use_xr = true
		print("[SpatialBlend] OpenXR per-eye render target: %s (1.35x supersample, FXAA, foveation=0)" % str(_xr_interface.get_render_target_size()))
		_is_vr_mode = true
		call_deferred("_ensure_vr_stereo_camera_current")

		if sync_pose:
			vr_rig.align_rig_to_camera_transform(prev_cam)
		vr_rig.set_avatar_scale(_local_avatar_scale)
		spatial_palette.set_vr_mode(true)
		spatial_palette.visible = false # v2 uses UIWorkspacePalette via SpatialWindowManager!
		if window_mgr != null:
			window_mgr.reset_all_pointers()
			window_mgr.set_vr_mode(true)
			window_mgr.set_dock_hand(vr_rig.get_palette_controller(), vr_rig.is_palette_on_right())
			window_mgr.set_panel_visible("workspace_palette", true)
		if render_lookdev != null:
			render_lookdev.set_vr_mode(true)
		if spatial_env != null:
			spatial_env.set_vr_mode(true)
		_xr_runtime_detected = true
		_refresh_vr_recovery_button()
		_publish_local_presence(true)
		if notify:
			_show_toast("Switched to OpenXR VR mode [F8]", Color(0.26, 0.92, 0.72))
	else:
		var prev_vr_cam: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		if vr_rig != null:
			vr_rig.cancel_active_interaction(false)
		_is_vr_mode = false
		var win_exit: Window = get_window()
		if win_exit != null:
			win_exit.use_xr = false
			RenderingServer.viewport_set_use_xr(win_exit.get_viewport_rid(), false)
		else:
			get_viewport().use_xr = false

		_apply_desktop_active_state()
		if sync_pose:
			desktop_ctrl.align_to_camera_transform(prev_vr_cam)
		_publish_local_presence(true)
		if notify:
			_show_toast("Switched to Desktop Mode (press F8 to return to VR)", Color(0.36, 0.84, 1.0))


func _apply_desktop_active_state() -> void:
	vr_rig.set_active(false)
	spatial_palette.set_vr_mode(false)
	spatial_palette.visible = false
	if window_mgr != null:
		window_mgr.reset_all_pointers()
		window_mgr.set_vr_mode(false)
		window_mgr.set_panel_visible("workspace_palette", false)
		window_mgr.set_panel_visible("network_panel", false)
	if render_lookdev != null:
		render_lookdev.set_vr_mode(false)
	if spatial_env != null:
		spatial_env.set_vr_mode(false)
		spatial_env.set_scale_mode(spatial_env.is_walk_mode)
	_reset_desktop_viewport_scale()
	call_deferred("_reset_desktop_viewport_scale")
	desktop_ctrl.set_active(true)
	_refresh_vr_recovery_button()


# ---------------------------------------------------------------------------
# Programmatic Scene Construction
# ---------------------------------------------------------------------------

func _find_blender_studio_hdri(hdri_filename: String = "spatialblend_studio_hdri.hdr") -> String:
	var candidates: Array[String] = []
	for env_var in ["TEMP", "TMP", "TMPDIR"]:
		var td: String = OS.get_environment(env_var).strip_edges()
		if not td.is_empty():
			candidates.append(td.path_join(hdri_filename))
	candidates.append("/tmp".path_join(hdri_filename))
	candidates.append(OS.get_cache_dir().path_join(hdri_filename))
	candidates.append(OS.get_user_data_dir().path_join(hdri_filename))
	for p in candidates:
		if not p.is_empty() and FileAccess.file_exists(p):
			return p
	return ""


func _build_studio_hdri_sky() -> Sky:
	# 1. Prefer Blender's native Material Preview HDRI (`forest.exr`, cached to Radiance .hdr by
	#    blender_host on startup so Godot loads full 32-bit HDR float reflections with zero EXR codec errors!)
	var hdr_path: String = _find_blender_studio_hdri("spatialblend_studio_hdri.hdr")
	if not hdr_path.is_empty():
		var hdr_img: Image = Image.load_from_file(hdr_path)
		if hdr_img != null and not hdr_img.is_empty():
			var hdr_tex := ImageTexture.create_from_image(hdr_img)
			var hdr_mat := PanoramaSkyMaterial.new()
			hdr_mat.panorama = hdr_tex
			hdr_mat.energy_multiplier = 1.0
			var hdr_sky := Sky.new()
			hdr_sky.sky_material = hdr_mat
			return hdr_sky

	# 2. Fallback: Procedurally generated 256x128 HDR (RGBAF) equirectangular studio dome
	var w: int = 256
	var h: int = 128
	var img: Image = Image.create(w, h, false, Image.FORMAT_RGBAF)
	for y in range(h):
		var v: float = (float(y) + 0.5) / float(h)
		var elev: float = (0.5 - v) * PI
		for x in range(w):
			var u: float = (float(x) + 0.5) / float(w)
			var az: float = u * TAU
			var dir := Vector3(cos(elev) * cos(az), sin(elev), cos(elev) * sin(az))

			var col: Color
			if elev >= 0.0:
				var t_sky: float = pow(clampf(elev / (PI * 0.5), 0.0, 1.0), 0.65)
				col = Color(0.78, 0.84, 0.90).lerp(Color(0.46, 0.60, 0.78), t_sky)
				var band: float = exp(-pow(elev / 0.24, 2.0))
				var wave: float = 0.5 + 0.5 * sin(az * 5.0 + 0.6) * cos(az * 11.0 - 0.3)
				var canopy_tint := Color(0.28, 0.34, 0.24).lerp(Color(0.82, 0.86, 0.92), wave)
				col = col.lerp(canopy_tint, band * 0.55)
			else:
				var t_gnd: float = pow(clampf(-elev / (PI * 0.5), 0.0, 1.0), 0.70)
				var g_var: float = 0.5 + 0.5 * sin(az * 4.0 + elev * 6.0)
				col = Color(0.48, 0.50, 0.46).lerp(Color(0.32, 0.34, 0.36), t_gnd)
				col = col * (0.90 + 0.18 * g_var)

			var sun_dir := Vector3(0.52, 0.58, 0.62).normalized()
			var sun_dot: float = maxf(0.0, dir.dot(sun_dir))
			var sun_glow: float = pow(sun_dot, 36.0) * 6.5 + pow(sun_dot, 6.0) * 0.75
			col.r += sun_glow * 1.05
			col.g += sun_glow * 0.98
			col.b += sun_glow * 0.86

			var fill_dir := Vector3(-0.68, 0.42, 0.60).normalized()
			var fill_dot: float = maxf(0.0, dir.dot(fill_dir))
			var fill_glow: float = pow(fill_dot, 18.0) * 2.4 + pow(fill_dot, 4.0) * 0.35
			col.r += fill_glow * 0.88
			col.g += fill_glow * 0.94
			col.b += fill_glow * 1.04

			var rim_dir := Vector3(-0.25, 0.52, -0.82).normalized()
			var rim_dot: float = maxf(0.0, dir.dot(rim_dir))
			var rim_glow: float = pow(rim_dot, 20.0) * 2.2
			col.r += rim_glow * 0.95
			col.g += rim_glow * 0.97
			col.b += rim_glow * 1.0

			img.set_pixel(x, y, Color(col.r, col.g, col.b, 1.0))

	var pano_tex := ImageTexture.create_from_image(img)
	var sky_mat := PanoramaSkyMaterial.new()
	sky_mat.panorama = pano_tex
	sky_mat.energy_multiplier = 1.05
	var sky := Sky.new()
	sky.sky_material = sky_mat
	return sky


func _build_studio_environment() -> void:
	var env := Environment.new()
	# Decouple SpatialBlend's unified bluish studio backdrop (BG_COLOR) from the full-brightness
	# Blender Material Preview HDRI cubemap used for 360-degree Ambient + Metallic Reflections!
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color(0.10, 0.14, 0.22)
	env.background_energy_multiplier = 1.0
	env.sky = _build_studio_hdri_sky()
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_sky_contribution = 1.0
	env.ambient_light_energy = 1.0
	env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
	# Match Blender 5.3 Material Preview AgX tone (natural saturation, zero default bloom aura!)
	env.tonemap_mode = Environment.TONE_MAPPER_AGX
	env.tonemap_exposure = 1.02
	env.adjustment_enabled = true
	env.adjustment_brightness = 1.0
	env.adjustment_contrast = 1.0
	env.adjustment_saturation = 0.96
	env.ssao_enabled = true
	env.ssao_radius = 0.45
	env.ssao_intensity = 0.20
	env.glow_enabled = false
	env.glow_intensity = 0.28
	env.glow_bloom = 0.12
	env.glow_hdr_threshold = 1.18

	var world_env := WorldEnvironment.new()
	world_env.name = "StudioEnvironment"
	world_env.environment = env
	add_child(world_env)
	_studio_env_node = world_env

	# Soft viewport key light matching forest.exr sun direction for clean Blender-like ground shadows
	var key_light := DirectionalLight3D.new()
	key_light.name = "StudioKeyLight"
	key_light.rotation_degrees = Vector3(-48.0, 28.0, 0.0)
	key_light.light_color = Color(1.0, 0.99, 0.97)
	key_light.light_energy = 0.42
	key_light.shadow_enabled = true
	key_light.shadow_opacity = 0.34
	key_light.shadow_blur = 3.2
	add_child(key_light)
	_studio_key_light = key_light

	var fill_light := DirectionalLight3D.new()
	fill_light.name = "StudioFillLight"
	fill_light.rotation_degrees = Vector3(-16.0, -50.0, 0.0)
	fill_light.light_color = Color(0.92, 0.96, 1.0)
	fill_light.light_energy = 0.16
	fill_light.shadow_enabled = false
	add_child(fill_light)
	_studio_fill_light = fill_light

	var rim_light := DirectionalLight3D.new()
	rim_light.name = "StudioRimLight"
	rim_light.rotation_degrees = Vector3(-24.0, 145.0, 0.0)
	rim_light.light_color = Color(0.96, 0.98, 1.0)
	rim_light.light_energy = 0.14
	rim_light.shadow_enabled = false
	add_child(rim_light)
	_studio_rim_light = rim_light


func _build_world_graph() -> void:
	world_root = Node3D.new()
	world_root.name = "WorldRoot"
	add_child(world_root)

	var grid := MeshInstance3D.new()
	grid.name = "StudioGrid"
	grid.mesh = _build_studio_grid_mesh(12, 1.0)
	grid.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var grid_mat := StandardMaterial3D.new()
	grid_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	grid_mat.vertex_color_use_as_albedo = true
	grid_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	grid.material_override = grid_mat
	world_root.add_child(grid)
	_studio_grid_node = grid

	mesh_builder = SpatialMeshBuilder.new()
	mesh_builder.name = "MeshBuilder"
	world_root.add_child(mesh_builder)

	peer_presence = PeerPresenceManager.new()
	peer_presence.name = "PeerPresence"
	world_root.add_child(peer_presence)


func _build_studio_grid_mesh(half_extent: int, step: float) -> ArrayMesh:
	var verts := PackedVector3Array()
	var colors := PackedColorArray()
	var minor_col := Color(0.32, 0.38, 0.48, 0.30)
	var major_col := Color(0.45, 0.54, 0.68, 0.50)
	var x_axis_col := Color(0.95, 0.32, 0.36, 0.85)
	var z_axis_col := Color(0.32, 0.58, 0.98, 0.85)

	var limit: float = float(half_extent) * step
	for i in range(-half_extent, half_extent + 1):
		var c: float = float(i) * step
		var col_z: Color = z_axis_col if i == 0 else (major_col if i % 4 == 0 else minor_col)
		verts.append(Vector3(c, 0.0, -limit))
		verts.append(Vector3(c, 0.0, limit))
		colors.append(col_z)
		colors.append(col_z)

		var col_x: Color = x_axis_col if i == 0 else (major_col if i % 4 == 0 else minor_col)
		verts.append(Vector3(-limit, 0.0, c))
		verts.append(Vector3(limit, 0.0, c))
		colors.append(col_x)
		colors.append(col_x)

	var arrays: Array = []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_COLOR] = colors
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
	return mesh


func _build_network_and_controllers() -> void:
	network = SpatialNetworkClient.new()
	network.name = "NetworkClient"
	add_child(network)

	voice_chat = VoiceChatManager.new()
	voice_chat.name = "VoiceChatManager"
	add_child(voice_chat)

	local_stack = LocalStackManager.new()
	local_stack.name = "LocalStackManager"
	add_child(local_stack)

	spatial_palette = SpatialPalette.new()
	spatial_palette.name = "SpatialPalette"
	add_child(spatial_palette)

	blender_portal = BlenderWindowPortal.new()
	blender_portal.name = "BlenderWindowPortal"
	add_child(blender_portal)

	vr_rig = VRRigController.new()
	vr_rig.name = "VRRigController"
	add_child(vr_rig)
	vr_rig.setup(world_root, mesh_builder, spatial_palette, blender_portal)

	desktop_ctrl = DesktopController.new()
	desktop_ctrl.name = "DesktopController"
	add_child(desktop_ctrl)

	# SpatialBlend v2 Phase 1-4 Spatial Systems
	window_mgr = SpatialWindowManager.new()
	window_mgr.name = "SpatialWindowManager"
	add_child(window_mgr)

	workspace_palette = UIWorkspacePalette.new()
	workspace_palette.name = "UIWorkspacePalette"
	add_child(workspace_palette)
	workspace_palette.setup(window_mgr)

	virtual_keyboard = UIVirtualKeyboard.new()
	virtual_keyboard.name = "UIVirtualKeyboard"
	add_child(virtual_keyboard)
	virtual_keyboard.setup(window_mgr)

	file_menu = UIFileMenu.new()
	file_menu.name = "UIFileMenu"
	add_child(file_menu)
	file_menu.setup(window_mgr)

	network_panel = UINetworkPanel.new()
	network_panel.name = "UINetworkPanel"
	add_child(network_panel)
	network_panel.setup(window_mgr)

	outliner_panel = UIOutlinerPanel.new()
	outliner_panel.name = "UIOutlinerPanel"
	add_child(outliner_panel)
	outliner_panel.setup(window_mgr)

	properties_panel = UIPropertiesPanel.new()
	properties_panel.name = "UIPropertiesPanel"
	add_child(properties_panel)
	properties_panel.setup(window_mgr, vr_rig.input_router)

	uv_editor = UIUVEditorPanel.new()
	uv_editor.name = "UIUVEditorPanel"
	add_child(uv_editor)
	uv_editor.setup(window_mgr)

	uv_paint = SpatialUVPaintController.new()
	uv_paint.name = "SpatialUVPaintController"
	add_child(uv_paint)
	uv_paint.setup(vr_rig.input_router, mesh_builder, world_root)

	render_lookdev = UIRenderLookDevPanel.new()
	render_lookdev.name = "UIRenderLookDevPanel"
	add_child(render_lookdev)
	render_lookdev.setup(window_mgr, _studio_env_node, vr_rig.input_router)

	camera_monitor = UICameraMonitorScript.new()
	camera_monitor.name = "UICameraMonitorPanel"
	add_child(camera_monitor)
	camera_monitor.setup(window_mgr, mesh_builder, world_root)

	vr_qol = VRQoLTools.new()
	vr_qol.name = "VRQoLTools"
	add_child(vr_qol)
	vr_qol.setup(world_root)
	if vr_rig != null:
		vr_rig.bind_qol_tools(vr_qol)

	transform_gizmo = SpatialTransformGizmo.new()
	transform_gizmo.name = "SpatialTransformGizmo"
	world_root.add_child(transform_gizmo)

	topo_overlay = EditTopologyOverlay.new()
	topo_overlay.name = "EditTopologyOverlay"
	world_root.add_child(topo_overlay)
	transform_gizmo.bind_pivot_sources(mesh_builder, topo_overlay)

	node_graph = SpatialNodeGraph.new()
	node_graph.name = "SpatialNodeGraph"
	add_child(node_graph)

	node_sidebar = UINodeSidebarScript.new()
	node_sidebar.name = "UINodeSidebarPanel"
	add_child(node_sidebar)
	node_sidebar.setup(window_mgr)

	vse_panel = UIVSEScript.new()
	vse_panel.name = "UIVSEPanel"
	add_child(vse_panel)
	vse_panel.setup(window_mgr)

	motion_track_panel = UIMotionTrackScript.new()
	motion_track_panel.name = "UIMotionTrackPanel"
	add_child(motion_track_panel)
	motion_track_panel.setup(window_mgr)

	spreadsheet_panel = UISpreadsheetScript.new()
	spreadsheet_panel.name = "UISpreadsheetPanel"
	add_child(spreadsheet_panel)
	spreadsheet_panel.setup(window_mgr, vr_rig.input_router)

	image_editor_panel = UIImageEditorScript.new()
	image_editor_panel.name = "UIImageEditorPanel"
	add_child(image_editor_panel)
	image_editor_panel.setup(window_mgr, vr_rig.input_router)

	asset_browser_panel = UIAssetBrowserScript.new()
	asset_browser_panel.name = "UIAssetBrowserPanel"
	add_child(asset_browser_panel)
	asset_browser_panel.setup(window_mgr, vr_rig.input_router)

	preferences_panel = UIPreferencesScript.new()
	preferences_panel.name = "UIPreferencesPanel"
	add_child(preferences_panel)
	preferences_panel.setup(window_mgr, vr_rig.input_router)

	f3_search_panel = UIF3SearchScript.new()
	f3_search_panel.name = "UIF3SearchPanel"
	add_child(f3_search_panel)
	f3_search_panel.setup(window_mgr, vr_rig.input_router)

	viewport_popovers_panel = UIViewportPopoversScript.new()
	viewport_popovers_panel.name = "UIViewportPopovers"
	add_child(viewport_popovers_panel)
	viewport_popovers_panel.setup(window_mgr, vr_rig.input_router)

	viewport_sidebar_panel = UIViewportSidebarScript.new()
	viewport_sidebar_panel.name = "UIViewportSidebar"
	add_child(viewport_sidebar_panel)
	viewport_sidebar_panel.setup(window_mgr, vr_rig.input_router)

	adjust_last_op_panel = UIAdjustLastOpScript.new()
	adjust_last_op_panel.name = "UIAdjustLastOpPanel"
	add_child(adjust_last_op_panel)
	adjust_last_op_panel.setup(window_mgr, vr_rig.input_router)

	editor_inspector_panel = UIEditorInspectorScript.new()
	editor_inspector_panel.name = "UIEditorInspectorPanel"
	add_child(editor_inspector_panel)
	editor_inspector_panel.setup(window_mgr, vr_rig.input_router)

	spatial_timeline = SpatialTimeline.new()
	spatial_timeline.name = "SpatialTimeline"
	add_child(spatial_timeline)
	spatial_timeline.setup(window_mgr)

	armature_mgr = SpatialArmatureManager.new()
	armature_mgr.name = "SpatialArmatureManager"
	world_root.add_child(armature_mgr)
	transform_gizmo.bind_pivot_sources(mesh_builder, topo_overlay, armature_mgr)

	spatial_env = SpatialEnvironmentManager.new()
	spatial_env.name = "SpatialEnvironmentManager"
	add_child(spatial_env)
	spatial_env.setup(_studio_env_node, world_root, _studio_grid_node, vr_rig.xr_camera)

	vr_rig.setup_v2_systems(
		window_mgr,
		workspace_palette,
		transform_gizmo,
		topo_overlay,
		node_graph,
		spatial_timeline,
		armature_mgr,
		properties_panel
	)
	vr_rig.set_uv_paint_controller(uv_paint)


func _build_hud_overlay() -> void:
	_hud_layer = CanvasLayer.new()
	_hud_layer.name = "StudioHUD"
	_hud_layer.layer = 10
	add_child(_hud_layer)

	_desktop_panel_layer = CanvasLayer.new()
	_desktop_panel_layer.name = "DesktopPanelOverlay"
	_desktop_panel_layer.layer = 20
	add_child(_desktop_panel_layer)
	if window_mgr != null:
		window_mgr.set_desktop_overlay_layer(_desktop_panel_layer)
	if render_lookdev != null:
		render_lookdev.set_desktop_overlay_layer(_desktop_panel_layer)
	if spatial_env != null:
		spatial_env.set_desktop_overlay_layer(_desktop_panel_layer)

	desktop_ctrl.setup(world_root, mesh_builder, _hud_layer)

	var top_bar := PanelContainer.new()
	top_bar.name = "DesktopTopBar"
	top_bar.set_anchors_preset(Control.PRESET_TOP_WIDE)
	top_bar.offset_left = 10
	top_bar.offset_right = -10
	top_bar.offset_top = 8
	top_bar.offset_bottom = 52
	var bar_style := StyleBoxFlat.new()
	bar_style.bg_color = Color(0.07, 0.09, 0.14, 0.88)
	bar_style.border_color = Color(0.22, 0.30, 0.44, 0.8)
	bar_style.set_border_width_all(1)
	bar_style.set_corner_radius_all(10)
	bar_style.content_margin_left = 6
	bar_style.content_margin_right = 6
	top_bar.add_theme_stylebox_override(&"panel", bar_style)
	_hud_layer.add_child(top_bar)

	var hbox := HBoxContainer.new()
	hbox.name = "DesktopTopHBox"
	hbox.add_theme_constant_override(&"separation", 3)
	top_bar.add_child(hbox)

	var _style_top_btn := func(b: Button) -> void:
		b.add_theme_font_size_override(&"font_size", 11)
		var bs_n := StyleBoxFlat.new()
		bs_n.bg_color = Color(0.14, 0.17, 0.24, 0.92)
		bs_n.border_color = Color(0.28, 0.36, 0.50, 0.75)
		bs_n.set_border_width_all(1)
		bs_n.set_corner_radius_all(5)
		bs_n.content_margin_left = 3
		bs_n.content_margin_right = 3
		bs_n.content_margin_top = 3
		bs_n.content_margin_bottom = 3
		b.add_theme_stylebox_override(&"normal", bs_n)
		var bs_p := bs_n.duplicate() as StyleBoxFlat
		bs_p.bg_color = Color(0.18, 0.36, 0.52, 0.98)
		bs_p.border_color = Color(0.38, 0.88, 1.0, 0.95)
		b.add_theme_stylebox_override(&"pressed", bs_p)

	var brand := Label.new()
	brand.text = "SPATIALBLEND"
	brand.add_theme_font_size_override(&"font_size", 12)
	brand.add_theme_color_override(&"font_color", Color(0.45, 0.86, 1.0))
	hbox.add_child(brand)

	_network_config_btn = Button.new()
	_network_config_btn.text = "Network ▾"
	_network_config_btn.toggle_mode = true
	_network_config_btn.button_pressed = true
	_network_config_btn.tooltip_text = "Open or close Network Config (Host / Client / Local, Password & TLS)"
	_network_config_btn.add_theme_font_size_override(&"font_size", 11)
	var nc_norm := StyleBoxFlat.new()
	nc_norm.bg_color = Color(0.11, 0.22, 0.34, 0.96)
	nc_norm.border_color = Color(0.32, 0.78, 1.0, 0.92)
	nc_norm.set_border_width_all(1)
	nc_norm.set_corner_radius_all(5)
	nc_norm.content_margin_left = 5
	nc_norm.content_margin_right = 5
	nc_norm.content_margin_top = 3
	nc_norm.content_margin_bottom = 3
	_network_config_btn.add_theme_stylebox_override(&"normal", nc_norm)
	var nc_press := StyleBoxFlat.new()
	nc_press.bg_color = Color(0.14, 0.34, 0.50, 0.98)
	nc_press.border_color = Color(0.36, 0.92, 1.0, 1.0)
	nc_press.set_border_width_all(1)
	nc_press.set_corner_radius_all(5)
	nc_press.content_margin_left = 5
	nc_press.content_margin_right = 5
	nc_press.content_margin_top = 3
	nc_press.content_margin_bottom = 3
	_network_config_btn.add_theme_stylebox_override(&"pressed", nc_press)
	_network_config_btn.toggled.connect(func(on: bool) -> void:
		if _connect_card != null:
			_connect_card.visible = on
	)
	hbox.add_child(_network_config_btn)

	_mode_badge = Button.new()
	_mode_badge.text = "VR [F8]"
	_mode_badge.tooltip_text = "Initialize OpenXR & Enter VR Mode (F8 or Ctrl+Shift+V)"
	_style_top_btn.call(_mode_badge)
	_mode_badge.pressed.connect(_request_toggle_vr_mode)
	hbox.add_child(_mode_badge)
	_refresh_vr_recovery_button()

	_blender_gui_btn = Button.new()
	_blender_gui_btn.name = "BlenderGuiToggleBtn"
	_blender_gui_btn.text = "GUI [F7]"
	_blender_gui_btn.tooltip_text = "Hot-swap headless Blender to Desktop GUI window [F7]"
	_style_top_btn.call(_blender_gui_btn)
	_blender_gui_btn.pressed.connect(func() -> void: _request_toggle_blender_gui())
	hbox.add_child(_blender_gui_btn)

	hbox.add_child(VSeparator.new())

	# Desktop Navigation Menus mirroring VR Studio Palette & Context Radials 1-to-1
	_desktop_panels_menu = MenuButton.new()
	_desktop_panels_menu.name = "DesktopPanelsMenuBtn"
	_desktop_panels_menu.text = "Panels ▾"
	_desktop_panels_menu.flat = false
	_desktop_panels_menu.tooltip_text = "Open Studio Panels (Materials [N], Outliner, UV, LookDev, Nodes, Timeline, Files)"
	_style_top_btn.call(_desktop_panels_menu)
	_desktop_panels_menu.add_theme_stylebox_override(&"normal", nc_norm)
	var panels_popup: PopupMenu = _desktop_panels_menu.get_popup()
	panels_popup.name = "DesktopPanelsPopup"
	var panel_items: Array[Array] = [
		["open_properties_tab:0", "Materials & Color [N]"],
		["open_properties_tab:1", "Modifiers"],
		["open_properties_tab:2", "Shape Keys & Weights"],
		["open_properties_tab:3", "Constraints"],
		["open_properties_tab:4", "Physics (RB / Cloth / Soft)"],
		["__sep", "Studio Windows"],
		["toggle_outliner", "Outliner (Scene Tree)"],
		["open_uv_editor", "UV Editor"],
		["open_lookdev", "LookDev & Render"],
		["toggle_camera_monitor", "Camera Monitor (Live 2D)"],
		["toggle_nodes_view", "3D Nodes (Geo / Shader)"],
		["open_compositor_nodes", "3D Compositor Nodes"],
		["toggle_timeline", "Spatial Timeline (Graph / NLA / Drivers)"],
		["open_vse", "Video Sequence Editor (VSE)"],
		["open_motion_track", "Movie Clip & Motion Tracking"],
		["open_spreadsheet", "Geometry Spreadsheet"],
		["open_image_editor", "Image Editor & Scopes"],
		["open_asset_browser", "Asset Browser & Formats"],
		["open_preferences", "Blender Preferences, Add-ons & Rigify"],
		["open_f3_tools", "Blender 5.3 Full Tool & Operator Search"],
		["open_viewport_popovers", "3D Viewport Popovers (Snap / Overlay / Shading)"],
		["open_viewport_sidebar", "3D Viewport Sidebar [N] (Item / Tool / View)"],
		["open_adjust_last_op", "Adjust Last Operation [F9]"],
		["open_editor_inspector", "Editor N-Panel & Stack (F-Mods / VSE / Clip / Prefs)"],
		["open_files", "Files / I/O"],
		["toggle_toolbar", "Studio Palette [T]"],
		["arrange_cockpit", "Arrange Cockpit Arc"],
		["toggle_blender_gui", "Show / Hide Blender GUI [F7]"],
		["open_settings", "Settings & Ergonomics"],
		["__sep", ""],
		["open_search", "Command Search [F3]"],
	]
	for pi in range(panel_items.size()):
		var pkey: String = str(panel_items[pi][0])
		var plbl: String = str(panel_items[pi][1])
		if pkey == "__sep":
			panels_popup.add_separator(plbl, pi)
		else:
			panels_popup.add_item(plbl, pi)
	panels_popup.id_pressed.connect(func(id: int) -> void:
		if id >= 0 and id < panel_items.size():
			var act_key: String = str(panel_items[id][0])
			if act_key != "__sep":
				_handle_v2_action(act_key)
	)
	hbox.add_child(_desktop_panels_menu)

	_desktop_workspace_menu = MenuButton.new()
	_desktop_workspace_menu.name = "DesktopWorkspaceMenuBtn"
	_desktop_workspace_menu.text = "WS: Simple ▾"
	_desktop_workspace_menu.flat = false
	_desktop_workspace_menu.tooltip_text = "Switch Workspace, Interaction Mode [Ctrl+Tab], or Viewport Shading [Z]"
	_style_top_btn.call(_desktop_workspace_menu)
	var ws_popup: PopupMenu = _desktop_workspace_menu.get_popup()
	ws_popup.name = "DesktopWorkspacePopup"
	var add_token_submenu := func(parent_p: PopupMenu, node_name: String, menu_label: String, rows: Array) -> void:
		var sub := PopupMenu.new()
		sub.name = node_name
		for ri in range(rows.size()):
			var rtok: String = str(rows[ri][0])
			var rlbl: String = str(rows[ri][1])
			if rtok == "__sep":
				sub.add_separator(rlbl, ri)
			else:
				sub.add_item(rlbl, ri)
		sub.id_pressed.connect(func(id: int) -> void:
			if id >= 0 and id < rows.size():
				var tok: String = str(rows[id][0])
				if tok != "__sep":
					_dispatch_desktop_menu_token(tok)
		)
		parent_p.add_child(sub)
		parent_p.add_submenu_node_item(menu_label, sub)
	ws_popup.add_separator("Workspaces (Same as VR)", 100)
	for wi in range(UIWorkspacePalette.WORKSPACES.size()):
		ws_popup.add_item(str(UIWorkspacePalette.WORKSPACES[wi]), wi)
	ws_popup.add_separator("", 101)
	add_token_submenu.call(ws_popup, "DesktopModesSubmenu", "Mode [Ctrl+Tab]", [
		["act:mode:object", "Object Mode"],
		["act:mode:edit", "Edit Mode [Tab]"],
		["act:mode:sculpt", "Sculpt Mode"],
		["act:mode:draw", "Grease Pencil 3 Draw"],
		["act:toggle_tex_paint", "Texture Paint"],
		["act:mode:weight_paint", "Weight Paint"],
		["act:mode:pose", "Pose Mode"],
	])
	add_token_submenu.call(ws_popup, "DesktopShadingSubmenu", "Shading [Z]", [
		["act:shade:material", "Material (PBR)"],
		["act:shade:solid", "Solid Clay"],
		["act:shade:solid_wire", "Faces + Wireframe"],
		["act:shade:wireframe", "Wireframe"],
		["act:shade:xray", "X-Ray"],
		["act:shade:face_orientation", "Face Orientation"],
		["act:shade:uv_grid", "UV Map Grid"],
	])
	ws_popup.id_pressed.connect(func(id: int) -> void:
		if id >= 0 and id < UIWorkspacePalette.WORKSPACES.size():
			var ws_name: String = str(UIWorkspacePalette.WORKSPACES[id])
			var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
			if workspace_palette != null:
				workspace_palette.set_workspace(ws_name)
			window_mgr.apply_workspace_layout(ws_name, cam_xf)
			_sync_desktop_workspace_label(ws_name)
			_show_toast("Workspace: %s" % ws_name, Color(0.38, 0.88, 1.0))
	)
	hbox.add_child(_desktop_workspace_menu)

	_desktop_tools_menu = MenuButton.new()
	_desktop_tools_menu.name = "DesktopToolsMenuBtn"
	_desktop_tools_menu.text = "Tools ▾"
	_desktop_tools_menu.flat = false
	_desktop_tools_menu.tooltip_text = "All VR Workspace Tools (Modeling, Sculpt & Draw, Swatches, GeoNodes, Rigging & Anim)"
	_style_top_btn.call(_desktop_tools_menu)
	var tools_popup: PopupMenu = _desktop_tools_menu.get_popup()
	tools_popup.name = "DesktopToolsPopup"
	add_token_submenu.call(tools_popup, "DesktopToolsModeling", "Modeling", [
		["act:extrude", "Extrude [E]"],
		["act:inset", "Inset [I]"],
		["act:bevel", "Bevel [Ctrl+B]"],
		["act:subdivide", "Subdivide"],
		["act:loop_cut", "Loop Cut [Ctrl+R]"],
		["act:add_bool_cyl", "+ Bool Cutter"],
		["act:duplicate", "Duplicate [Shift+D]"],
		["act:duplicate_elements", "Duplicate Elements"],
		["act:separate_selection", "Separate [P]"],
		["act:knife_bisect", "Knife Bisect [K]"],
		["act:bridge_loops", "Bridge Loops"],
		["act:merge_verts", "Merge Verts [M]"],
		["act:fill_face", "Fill Face [F]"],
		["act:select_edge_loop", "Loop Select"],
		["act:relax_loops", "Relax Loops"],
		["act:smooth", "Smooth"],
		["act:join_objects", "Join Meshes [Ctrl+J]"],
		["act:delete", "Delete [X]"],
	])
	add_token_submenu.call(tools_popup, "DesktopToolsSculpt", "Sculpt & Draw", [
		["tool:sculpt_draw", "Draw Brush"],
		["tool:sculpt_clay", "Clay Strips"],
		["tool:sculpt_inflate", "Inflate"],
		["tool:sculpt_grab", "Grab Brush"],
		["tool:sculpt_smooth", "Smooth Brush"],
		["tool:sculpt_crease", "Crease"],
		["tool:sculpt_pinch", "Pinch"],
		["tool:gp3_draw", "Grease Pencil 3"],
		["__sep", ""],
		["act:voxel_remesh", "Voxel Remesh"],
		["act:toggle_sym_x", "Symmetry X"],
		["act:toggle_sym_y", "Symmetry Y"],
		["act:toggle_sym_z", "Symmetry Z"],
	])
	add_token_submenu.call(tools_popup, "DesktopToolsShading", "Shading Swatches", [
		["act:open_materials", "Open Material Studio [N]"],
		["__sep", "Quick PBR Swatches"],
		["swatch:clay", "Clay Matte"],
		["swatch:chrome", "Chrome"],
		["swatch:gold", "Gold"],
		["swatch:plastic_cyan", "Cyan Gloss"],
		["swatch:emerald", "Emerald"],
		["swatch:neon_glow", "Neon Glow"],
		["swatch:glass", "Glass"],
		["__sep", ""],
		["act:unpack_shader", "3D Shader Nodes"],
	])
	add_token_submenu.call(tools_popup, "DesktopToolsGeoNodes", "GeoNodes", [
		["act:toggle_nodes_view", "Show / Hide Nodes"],
		["act:unpack_geonodes", "Unpack GeoNodes"],
		["act:pack_geonodes", "Pack Node Orb"],
		["__sep", "Add Geometry Node"],
		["act:add_gn_distribute", "+ Distribute Points"],
		["act:add_gn_instance", "+ Instance on Points"],
		["act:add_gn_join", "+ Join Geometry"],
		["act:add_gn_objinfo", "+ Object Info"],
		["act:add_gn_subsurf", "+ Subdiv Node"],
	])
	add_token_submenu.call(tools_popup, "DesktopToolsAnim", "Rigging & Anim", [
		["act:toggle_timeline", "Spatial Timeline"],
		["act:play_pause", "Play / Pause [Space]"],
		["act:insert_keyframe", "Insert Keyframe [I]"],
		["act:toggle_autokey", "Auto-Key"],
		["act:toggle_onion", "Onion Skin +/-1"],
		["__sep", "Armatures & Posing"],
		["act:add_single_bone", "+ Single Bone"],
		["act:add_armature", "+ Humanoid Rig"],
		["act:bind_auto_weights", "Bind Auto-Weights [Ctrl+P]"],
		["act:parent_selected", "Parent Selected (2+ Sel)"],
		["act:clear_parent", "Unparent [Alt+P]"],
		["act:mode:pose", "Pose Bones"],
		["act:copy_pose", "Copy Pose [Ctrl+C]"],
		["act:paste_pose", "Paste Pose [Ctrl+V]"],
		["act:paste_pose_mirror", "Paste Mirrored [Ctrl+Sh+V]"],
		["act:reset_pose", "Reset Pose [Alt+R]"],
	])
	tools_popup.add_separator("Viewport & Precision", 200)
	var util_tokens: Array[Array] = [
		["act:toggle_snap", "Toggle Grid Snap"],
		["act:toggle_proportional", "Proportional Edit [O]"],
		["act:toggle_transform_space", "World / Local Space"],
		["act:toggle_scope", "Isolate / Solo [/]"],
		["act:frame_selected", "Frame Selected [F]"],
	]
	for ui in range(util_tokens.size()):
		tools_popup.add_item(str(util_tokens[ui][1]), 300 + ui)
	tools_popup.id_pressed.connect(func(id: int) -> void:
		var uidx: int = id - 300
		if uidx >= 0 and uidx < util_tokens.size():
			_dispatch_desktop_menu_token(str(util_tokens[uidx][0]))
	)
	hbox.add_child(_desktop_tools_menu)

	hbox.add_child(VSeparator.new())

	# Selection Mode Strip (1=Obj, 2=Vert, 3=Edge, 4=Face)
	for sm in [["object", "Obj"], ["vertex", "Vert"], ["edge", "Edge"], ["face", "Face"]]:
		var sid: String = str(sm[0])
		var sbtn := Button.new()
		sbtn.text = str(sm[1])
		sbtn.toggle_mode = true
		_style_top_btn.call(sbtn)
		sbtn.pressed.connect(func() -> void: _set_selection_mode(sid))
		hbox.add_child(sbtn)
		_sel_mode_buttons[sid] = sbtn

	hbox.add_child(VSeparator.new())

	for item in [
		["select", "Sel"],
		["move", "Move"],
		["rotate", "Rot"],
		["scale", "Scale"],
	]:
		var tid: String = str(item[0])
		var btn := Button.new()
		btn.text = str(item[1])
		btn.toggle_mode = true
		_style_top_btn.call(btn)
		btn.pressed.connect(func() -> void: _set_active_tool(tid))
		hbox.add_child(btn)
		_tool_buttons[tid] = btn

	hbox.add_child(VSeparator.new())

	var add_menu := MenuButton.new()
	add_menu.name = "DesktopAddMenuBtn"
	add_menu.text = "+ Add ▾"
	add_menu.flat = false
	_style_top_btn.call(add_menu)
	var popup: PopupMenu = add_menu.get_popup()
	popup.name = "DesktopAddPopup"
	var add_items: Array[Array] = [
		["cube", "Cube"],
		["quad_sphere", "Quad-Sphere"],
		["sphere", "UV Sphere"],
		["cylinder", "Cylinder"],
		["cone", "Cone"],
		["torus", "Torus"],
		["plane", "Plane"],
		["monkey", "Suzanne"],
		["__sep", "Rigging & Scene"],
		["__single_bone", "Single Bone"],
		["__rig", "Avatar Rig (19 Bones)"],
		["__area_light", "Area Light"],
		["__light", "Point Light"],
		["__cam", "Camera at View"],
	]
	for i in range(add_items.size()):
		if str(add_items[i][0]) == "__sep":
			popup.add_separator(str(add_items[i][1]), i)
		else:
			popup.add_item(str(add_items[i][1]), i)
	popup.id_pressed.connect(func(id: int) -> void:
		if id < 0 or id >= add_items.size():
			return
		var key: String = str(add_items[id][0])
		if key == "__sep":
			return
		elif key == "__cam":
			_handle_quick_action("place_camera")
		elif key == "__light":
			_handle_quick_action("add_point_light")
		elif key == "__area_light":
			_handle_quick_action("add_area_light")
		elif key == "__single_bone":
			_handle_v2_action("add_single_bone")
		elif key == "__rig":
			_handle_quick_action("add_armature")
		else:
			_request_add_primitive(key)
	)
	hbox.add_child(add_menu)

	_desktop_mat_btn = Button.new()
	_desktop_mat_btn.name = "DesktopMatBtn"
	_desktop_mat_btn.text = "Mat"
	_desktop_mat_btn.tooltip_text = "Materials, PBR Surface & Properties [N]"
	_style_top_btn.call(_desktop_mat_btn)
	_desktop_mat_btn.pressed.connect(func() -> void: _handle_v2_action("open_properties_tab:0"))
	hbox.add_child(_desktop_mat_btn)

	var render_btn := Button.new()
	render_btn.text = "Render"
	render_btn.tooltip_text = "Quick Render Still (F12)"
	_style_top_btn.call(render_btn)
	render_btn.pressed.connect(func() -> void: _handle_quick_action("render_still"))
	hbox.add_child(render_btn)

	_param_label = Label.new()
	_param_label.text = "Amt: 0.25"
	_param_label.custom_minimum_size = Vector2(48, 0)
	_param_label.add_theme_font_size_override(&"font_size", 11)
	hbox.add_child(_param_label)

	_param_slider = HSlider.new()
	_param_slider.min_value = 0.0
	_param_slider.max_value = 1.0
	_param_slider.step = 0.01
	_param_slider.value = spatial_palette.get_parameter_value()
	_param_slider.custom_minimum_size = Vector2(48, 18)
	_param_slider.value_changed.connect(func(v: float) -> void:
		spatial_palette.set_parameter_value(v)
		_refresh_param_hud_label()
	)
	hbox.add_child(_param_slider)

	var spacer := Control.new()
	spacer.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	hbox.add_child(spacer)

	_stats_label = Label.new()
	_stats_label.text = "0 obj • 0 tris • 0 FPS"
	_stats_label.add_theme_font_size_override(&"font_size", 11)
	_stats_label.add_theme_color_override(&"font_color", Color(0.66, 0.74, 0.84))
	hbox.add_child(_stats_label)

	_status_pill = Label.new()
	_status_pill.text = "Offline"
	_status_pill.add_theme_font_size_override(&"font_size", 11)
	_status_pill.add_theme_color_override(&"font_color", Color(0.95, 0.72, 0.30))
	hbox.add_child(_status_pill)

	_modal_banner = Label.new()
	_modal_banner.set_anchors_preset(Control.PRESET_CENTER_TOP)
	_modal_banner.offset_top = 64
	_modal_banner.offset_left = -280
	_modal_banner.offset_right = 280
	_modal_banner.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_modal_banner.add_theme_font_size_override(&"font_size", 15)
	_modal_banner.add_theme_color_override(&"font_color", Color(1.0, 0.80, 0.25))
	_modal_banner.visible = false
	_hud_layer.add_child(_modal_banner)

	_connect_card = PanelContainer.new()
	_connect_card.set_anchors_preset(Control.PRESET_TOP_LEFT)
	_connect_card.offset_left = 14
	_connect_card.offset_top = 62
	_connect_card.custom_minimum_size = Vector2(500, 0)
	var card_style := StyleBoxFlat.new()
	card_style.bg_color = Color(0.07, 0.09, 0.14, 0.94)
	card_style.border_color = Color(0.28, 0.72, 0.96, 0.75)
	card_style.set_border_width_all(2)
	card_style.set_corner_radius_all(12)
	card_style.content_margin_left = 14
	card_style.content_margin_right = 14
	card_style.content_margin_top = 12
	card_style.content_margin_bottom = 12
	_connect_card.add_theme_stylebox_override(&"panel", card_style)
	_hud_layer.add_child(_connect_card)

	var card_outer := VBoxContainer.new()
	card_outer.add_theme_constant_override(&"separation", 6)
	_connect_card.add_child(card_outer)

	var desktop_header := HBoxContainer.new()
	desktop_header.add_theme_constant_override(&"separation", 8)
	card_outer.add_child(desktop_header)

	var ctitle := Label.new()
	ctitle.text = "Server & Client Setup (v%s)" % LocalStackManager.APP_VERSION
	ctitle.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	ctitle.add_theme_font_size_override(&"font_size", 16)
	ctitle.add_theme_color_override(&"font_color", Color(0.88, 0.95, 1.0))
	desktop_header.add_child(ctitle)

	var close_net_btn := Button.new()
	close_net_btn.name = "DesktopNetworkCloseBtn"
	close_net_btn.text = "X"
	close_net_btn.custom_minimum_size = Vector2(28, 26)
	close_net_btn.tooltip_text = "Close Network Config"
	var close_net_st := StyleBoxFlat.new()
	close_net_st.bg_color = Color(0.32, 0.12, 0.14, 0.96)
	close_net_st.border_color = Color(0.96, 0.36, 0.36, 0.92)
	close_net_st.set_border_width_all(1)
	close_net_st.set_corner_radius_all(5)
	close_net_btn.add_theme_stylebox_override(&"normal", close_net_st)
	close_net_btn.pressed.connect(func() -> void:
		_connect_card.visible = false
		if _network_config_btn != null:
			_network_config_btn.set_pressed_no_signal(false)
	)
	desktop_header.add_child(close_net_btn)

	var card_scroll := ScrollContainer.new()
	card_scroll.name = "DesktopSetupScroll"
	card_scroll.custom_minimum_size = Vector2(472, 510)
	card_scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	card_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	card_outer.add_child(card_scroll)

	var cvbox := VBoxContainer.new()
	cvbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	cvbox.add_theme_constant_override(&"separation", 7)
	card_scroll.add_child(cvbox)

	_desktop_kicked_banner = PanelContainer.new()
	_desktop_kicked_banner.name = "DesktopKickedBanner"
	_desktop_kicked_banner.visible = false
	var dk_st := StyleBoxFlat.new()
	dk_st.bg_color = Color(0.38, 0.10, 0.12, 0.96)
	dk_st.border_color = Color(1.0, 0.36, 0.36, 0.96)
	dk_st.set_border_width_all(2)
	dk_st.set_corner_radius_all(6)
	dk_st.content_margin_left = 8
	dk_st.content_margin_right = 8
	dk_st.content_margin_top = 6
	dk_st.content_margin_bottom = 6
	_desktop_kicked_banner.add_theme_stylebox_override(&"panel", dk_st)
	cvbox.add_child(_desktop_kicked_banner)

	_desktop_kicked_lbl = Label.new()
	_desktop_kicked_lbl.text = ""
	_desktop_kicked_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_desktop_kicked_lbl.add_theme_font_size_override(&"font_size", 12)
	_desktop_kicked_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.86, 0.86))
	_desktop_kicked_banner.add_child(_desktop_kicked_lbl)

	# Role Selector (Host Server vs Client) + Use Locally Only toggle
	var role_row := HBoxContainer.new()
	role_row.add_theme_constant_override(&"separation", 8)
	cvbox.add_child(role_row)

	var role_lbl := Label.new()
	role_lbl.text = "Role:"
	role_lbl.add_theme_font_size_override(&"font_size", 12)
	role_lbl.add_theme_color_override(&"font_color", Color(0.78, 0.88, 0.98))
	role_row.add_child(role_lbl)

	_role_option = OptionButton.new()
	_role_option.add_item("Host Local (Single-User / LAN)", 0)
	_role_option.add_item("Host via Cloud Relay (Fly.io / Internet)", 1)
	_role_option.add_item("Client (Join Remote Session)", 2)
	_role_option.selected = 0
	_role_option.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_role_option.item_selected.connect(func(_idx: int) -> void: _refresh_connection_role_ui())
	role_row.add_child(_role_option)

	_local_only_check = CheckBox.new()
	_local_only_check.text = "Use Locally Only (127.0.0.1, Single-User)"
	_local_only_check.button_pressed = true
	_local_only_check.tooltip_text = "Bind relay strictly to 127.0.0.1 so only this computer can connect. Uncheck to allow same-Wi-Fi LAN clients."
	_local_only_check.toggled.connect(func(_on: bool) -> void: _refresh_connection_role_ui())
	cvbox.add_child(_local_only_check)

	_share_url_row = HBoxContainer.new()
	_share_url_row.add_theme_constant_override(&"separation", 6)
	_share_url_row.visible = false
	cvbox.add_child(_share_url_row)

	_share_url_lbl = Label.new()
	_share_url_lbl.text = "LAN URL (Same Wi-Fi Only): wss://127.0.0.1:8765"
	_share_url_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_share_url_lbl.clip_text = true
	_share_url_lbl.add_theme_font_size_override(&"font_size", 11)
	_share_url_lbl.add_theme_color_override(&"font_color", Color(0.45, 0.92, 0.80))
	_share_url_row.add_child(_share_url_lbl)

	_copy_url_btn = Button.new()
	_copy_url_btn.name = "DesktopCopyShareBtn"
	_copy_url_btn.text = "Copy URL"
	_copy_url_btn.pressed.connect(func() -> void:
		var copied_txt: String = _get_share_invite_text() if _is_cloud_host_role() else _get_share_relay_url()
		DisplayServer.clipboard_set(copied_txt)
		_show_toast("Copied to clipboard: %s" % copied_txt, Color(0.36, 0.88, 1.0))
	)
	_share_url_row.add_child(_copy_url_btn)

	# One-Click Local Studio section (auto-starts Relay + Blender with zero terminal setup)
	_dep_status_lbl = Label.new()
	_dep_status_lbl.text = "Checking local Blender & Python..."
	_dep_status_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_dep_status_lbl.add_theme_font_size_override(&"font_size", 11)
	_dep_status_lbl.add_theme_color_override(&"font_color", Color(0.72, 0.86, 0.96))
	cvbox.add_child(_dep_status_lbl)

	_dep_setup_row = HBoxContainer.new()
	_dep_setup_row.add_theme_constant_override(&"separation", 6)
	_dep_setup_row.visible = false
	cvbox.add_child(_dep_setup_row)

	var install_b_btn := Button.new()
	install_b_btn.text = "Install Blender"
	install_b_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	install_b_btn.pressed.connect(func() -> void:
		var msg: String = local_stack.launch_blender_installer()
		_show_toast(msg, Color(0.36, 0.88, 1.0))
	)
	_dep_setup_row.add_child(install_b_btn)

	var locate_b_btn := Button.new()
	locate_b_btn.text = "Locate..."
	locate_b_btn.pressed.connect(func() -> void:
		if _blender_file_dialog != null:
			_blender_file_dialog.popup_centered_ratio(0.6)
	)
	_dep_setup_row.add_child(locate_b_btn)

	var recheck_b_btn := Button.new()
	recheck_b_btn.text = "Re-Check"
	recheck_b_btn.pressed.connect(func() -> void:
		var d: Dictionary = local_stack.detect_dependencies()
		_refresh_local_stack_ui(d)
		if bool(d.get("ready", false)):
			_show_toast("Blender detected! Click 'Start Local Studio' to begin.", Color(0.28, 0.94, 0.68))
		else:
			_show_toast(local_stack.get_install_hint_text(), Color(1.0, 0.72, 0.25))
	)
	_dep_setup_row.add_child(recheck_b_btn)

	_local_row = HBoxContainer.new()
	_local_row.add_theme_constant_override(&"separation", 8)
	cvbox.add_child(_local_row)

	_local_start_btn = Button.new()
	_local_start_btn.text = "Start Host Studio (Relay + Blender)"
	_local_start_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var st_go := StyleBoxFlat.new()
	st_go.bg_color = Color(0.10, 0.42, 0.34, 0.98)
	st_go.border_color = Color(0.28, 0.96, 0.72, 0.95)
	st_go.set_border_width_all(1)
	st_go.set_corner_radius_all(6)
	st_go.content_margin_left = 10
	st_go.content_margin_right = 10
	st_go.content_margin_top = 6
	st_go.content_margin_bottom = 6
	_local_start_btn.add_theme_stylebox_override(&"normal", st_go)
	_local_start_btn.pressed.connect(_on_start_local_studio_pressed)
	_local_row.add_child(_local_start_btn)

	_local_gui_check = CheckBox.new()
	_local_gui_check.text = "Blender GUI"
	_local_gui_check.button_pressed = false
	_local_gui_check.add_theme_color_override(&"font_color", Color(0.86, 0.92, 0.98))
	_local_gui_check.tooltip_text = "Launch Desktop Blender window at startup (off by default to save GPU/VRAM; press F7 anytime to hot-swap)."
	_local_gui_check.toggled.connect(func(_on: bool) -> void: _get_session_hud()._refresh_blender_gui_ui())
	_local_row.add_child(_local_gui_check)

	var sep_conn := HSeparator.new()
	cvbox.add_child(sep_conn)

	var remote_lbl := Label.new()
	remote_lbl.text = "Relay / Multiplayer Connection"
	remote_lbl.add_theme_font_size_override(&"font_size", 12)
	remote_lbl.add_theme_color_override(&"font_color", Color(0.70, 0.80, 0.92))
	cvbox.add_child(remote_lbl)

	_blender_file_dialog = FileDialog.new()
	_blender_file_dialog.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_blender_file_dialog.access = FileDialog.ACCESS_FILESYSTEM
	_blender_file_dialog.title = "Locate Blender Executable (5.3+)"
	if OS.get_name() == "Windows":
		_blender_file_dialog.filters = PackedStringArray(["blender.exe ; Blender Executable", "*.exe ; Executables"])
	_blender_file_dialog.file_selected.connect(func(sel_path: String) -> void:
		var updated: Dictionary = local_stack.save_custom_blender_path(sel_path)
		_refresh_local_stack_ui(updated)
		if bool(updated.get("ready", false)):
			_show_toast("Saved Blender path — ready to Start Local Studio!", Color(0.28, 0.94, 0.68))
	)
	_hud_layer.add_child(_blender_file_dialog)

	_url_edit = LineEdit.new()
	_url_edit.text = DEFAULT_RELAY_URL
	_url_edit.placeholder_text = "wss://127.0.0.1:8765 or wss://spatialblend-relay.fly.dev"
	_url_edit.text_changed.connect(func(_t: String) -> void: _refresh_connection_role_ui())
	cvbox.add_child(_url_edit)

	var row_rm := HBoxContainer.new()
	row_rm.add_theme_constant_override(&"separation", 8)
	cvbox.add_child(row_rm)

	_room_edit = LineEdit.new()
	_room_edit.text = DEFAULT_ROOM
	_room_edit.placeholder_text = "Room"
	_room_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_room_edit.text_changed.connect(func(_t: String) -> void: _sync_network_panel_ui())
	row_rm.add_child(_room_edit)

	_name_edit = LineEdit.new()
	_name_edit.text = "Artist-%03d" % (randi() % 900 + 100)
	_name_edit.placeholder_text = "Display Name"
	_name_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_name_edit.text_changed.connect(func(_t: String) -> void: _refresh_logged_in_users_ui(false))
	row_rm.add_child(_name_edit)

	# Host Password + Random Generator + Show/Copy controls
	var pw_row := HBoxContainer.new()
	pw_row.add_theme_constant_override(&"separation", 6)
	cvbox.add_child(pw_row)

	_password_edit = LineEdit.new()
	_password_edit.secret = true
	_password_edit.placeholder_text = "Host Password (optional)"
	_password_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_password_edit.text_changed.connect(func(_t: String) -> void: _sync_network_panel_ui())
	pw_row.add_child(_password_edit)

	var pw_eye_btn := Button.new()
	pw_eye_btn.text = "Show"
	pw_eye_btn.toggle_mode = true
	pw_eye_btn.toggled.connect(func(on: bool) -> void:
		_password_edit.secret = not on
		pw_eye_btn.text = "Hide" if on else "Show"
	)
	pw_row.add_child(pw_eye_btn)

	var pw_gen_btn := Button.new()
	pw_gen_btn.text = "Generate"
	pw_gen_btn.tooltip_text = "Generate a strong random host password"
	pw_gen_btn.pressed.connect(func() -> void:
		_password_edit.text = LocalStackManager.generate_random_password()
		_password_edit.secret = false
		pw_eye_btn.set_pressed_no_signal(true)
		pw_eye_btn.text = "Hide"
		DisplayServer.clipboard_set(_password_edit.text)
		_sync_network_panel_ui()
		_show_toast("Generated random host password & copied to clipboard!", Color(0.28, 0.94, 0.68))
	)
	pw_row.add_child(pw_gen_btn)

	var pw_copy_btn := Button.new()
	pw_copy_btn.text = "Copy"
	pw_copy_btn.pressed.connect(func() -> void:
		var ptxt: String = _password_edit.text.strip_edges()
		if ptxt.is_empty():
			_show_toast("No password set — click Generate first", Color(1.0, 0.72, 0.25))
		else:
			DisplayServer.clipboard_set(ptxt)
			_show_toast("Copied host password to clipboard", Color(0.36, 0.88, 1.0))
	)
	pw_row.add_child(pw_copy_btn)

	# TLS Encryption toggles
	var tls_row := HBoxContainer.new()
	tls_row.add_theme_constant_override(&"separation", 10)
	cvbox.add_child(tls_row)

	_tls_encrypt_check = CheckBox.new()
	_tls_encrypt_check.text = "Encrypt (TLS wss://)"
	_tls_encrypt_check.button_pressed = true
	_tls_encrypt_check.tooltip_text = "Generates a local TLS certificate and encrypts all WebSocket & binary mesh traffic."
	_tls_encrypt_check.toggled.connect(func(_on: bool) -> void: _refresh_connection_role_ui())
	tls_row.add_child(_tls_encrypt_check)

	_tls_self_signed_check = CheckBox.new()
	_tls_self_signed_check.text = "Self-Signed (LAN)"
	_tls_self_signed_check.button_pressed = true
	_tls_self_signed_check.tooltip_text = "Allow connecting to local/LAN hosts using self-signed wss:// certificates."
	_tls_self_signed_check.toggled.connect(func(_on: bool) -> void: _refresh_connection_role_ui())
	tls_row.add_child(_tls_self_signed_check)

	_paste_invite_btn = Button.new()
	_paste_invite_btn.name = "DesktopPasteInviteBtn"
	_paste_invite_btn.text = "Paste Invite"
	_paste_invite_btn.tooltip_text = "Paste a Cloud Relay invite (Relay | Room | Password) from clipboard"
	_paste_invite_btn.visible = false
	_paste_invite_btn.pressed.connect(func() -> void:
		var raw_clip: String = DisplayServer.clipboard_get()
		if _parse_and_apply_invite_text(raw_clip):
			_show_toast("Invite loaded from clipboard — click Connect!", Color(0.28, 0.94, 0.68))
		else:
			_show_toast("Clipboard has no Relay URL or invite text", Color(1.0, 0.72, 0.25))
	)
	tls_row.add_child(_paste_invite_btn)

	_sec_status_lbl = Label.new()
	_sec_status_lbl.name = "DesktopSecurityStatusLabel"
	_sec_status_lbl.text = ""
	_sec_status_lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_sec_status_lbl.add_theme_font_size_override(&"font_size", 11)
	_sec_status_lbl.add_theme_color_override(&"font_color", Color(0.54, 0.88, 0.78))
	cvbox.add_child(_sec_status_lbl)

	var btn_row := HBoxContainer.new()
	btn_row.add_theme_constant_override(&"separation", 8)
	cvbox.add_child(btn_row)

	_connect_btn = Button.new()
	_connect_btn.text = "Connect"
	_connect_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_connect_btn.pressed.connect(_on_connect_button_pressed)
	btn_row.add_child(_connect_btn)

	_connect_ack_btn = Button.new()
	_connect_ack_btn.text = "OK"
	_connect_ack_btn.custom_minimum_size = Vector2(76, 0)
	_connect_ack_btn.tooltip_text = "Acknowledge and close setup panel (reopen anytime via 'Network Config' at top-left)"
	_connect_ack_btn.pressed.connect(func() -> void:
		_connect_card.visible = false
		if _network_config_btn != null:
			_network_config_btn.set_pressed_no_signal(false)
	)
	btn_row.add_child(_connect_ack_btn)

	_refresh_connection_role_ui()

	var hint := Label.new()
	hint.text = "F8: VR <-> Desktop • F9: Adjust Last Op • F12: Render Still • 1-4: Obj/Vert/Edge/Face • VR Y/B: Hand Menu"
	hint.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	hint.add_theme_font_size_override(&"font_size", 11)
	hint.add_theme_color_override(&"font_color", Color(0.62, 0.72, 0.84))
	cvbox.add_child(hint)

	cvbox.add_child(HSeparator.new())

	# Collaboration Avatar Scale Section
	var d_scale_hdr := HBoxContainer.new()
	d_scale_hdr.add_theme_constant_override(&"separation", 6)
	cvbox.add_child(d_scale_hdr)

	_desktop_avatar_scale_lbl = Label.new()
	_desktop_avatar_scale_lbl.name = "DesktopAvatarScaleLabel"
	_desktop_avatar_scale_lbl.text = "Avatar Scale: 1.00x"
	_desktop_avatar_scale_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_desktop_avatar_scale_lbl.add_theme_font_size_override(&"font_size", 12)
	_desktop_avatar_scale_lbl.add_theme_color_override(&"font_color", Color(0.45, 0.90, 1.0))
	d_scale_hdr.add_child(_desktop_avatar_scale_lbl)

	var d_scale_reset_btn := Button.new()
	d_scale_reset_btn.name = "DesktopAvatarScaleResetBtn"
	d_scale_reset_btn.text = "Reset"
	d_scale_reset_btn.custom_minimum_size = Vector2(54, 24)
	d_scale_reset_btn.add_theme_font_size_override(&"font_size", 11)
	d_scale_reset_btn.pressed.connect(func() -> void: set_local_avatar_scale(1.0))
	d_scale_hdr.add_child(d_scale_reset_btn)

	_desktop_avatar_scale_slider = HSlider.new()
	_desktop_avatar_scale_slider.name = "DesktopAvatarScaleSlider"
	_desktop_avatar_scale_slider.min_value = 0.1
	_desktop_avatar_scale_slider.max_value = 10.0
	_desktop_avatar_scale_slider.step = 0.05
	_desktop_avatar_scale_slider.value = 1.0
	_desktop_avatar_scale_slider.custom_minimum_size = Vector2(0, 20)
	_desktop_avatar_scale_slider.value_changed.connect(func(v: float) -> void:
		if not is_equal_approx(_local_avatar_scale, float(v)):
			set_local_avatar_scale(float(v))
	)
	cvbox.add_child(_desktop_avatar_scale_slider)

	var d_preset_row := HBoxContainer.new()
	d_preset_row.add_theme_constant_override(&"separation", 4)
	cvbox.add_child(d_preset_row)
	for preset_val in UINetworkPanel.AVATAR_SCALE_PRESETS:
		var pbtn := Button.new()
		pbtn.name = "DesktopAvatarPreset_%s" % str(preset_val).replace(".", "_")
		pbtn.text = "%.2fx" % preset_val if preset_val < 0.4 else "%.1fx" % preset_val
		pbtn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		pbtn.custom_minimum_size = Vector2(0, 24)
		pbtn.add_theme_font_size_override(&"font_size", 11)
		pbtn.pressed.connect(func(pv: float = preset_val) -> void:
			set_local_avatar_scale(pv)
		)
		d_preset_row.add_child(pbtn)

	cvbox.add_child(HSeparator.new())

	var d_users_hdr := HBoxContainer.new()
	d_users_hdr.add_theme_constant_override(&"separation", 8)
	cvbox.add_child(d_users_hdr)

	var d_users_title := Label.new()
	d_users_title.text = "Logged-In Users & Voice Chat"
	d_users_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	d_users_title.add_theme_font_size_override(&"font_size", 12)
	d_users_title.add_theme_color_override(&"font_color", Color(0.45, 0.90, 1.0))
	d_users_hdr.add_child(d_users_title)

	_desktop_users_count_lbl = Label.new()
	_desktop_users_count_lbl.text = "1 online"
	_desktop_users_count_lbl.add_theme_font_size_override(&"font_size", 11)
	_desktop_users_count_lbl.add_theme_color_override(&"font_color", Color(0.68, 0.82, 0.94))
	d_users_hdr.add_child(_desktop_users_count_lbl)

	var d_self_row := HBoxContainer.new()
	d_self_row.add_theme_constant_override(&"separation", 6)
	cvbox.add_child(d_self_row)

	_desktop_self_user_lbl = Label.new()
	_desktop_self_user_lbl.text = "You (%s)" % (_name_edit.text if _name_edit != null else "Artist")
	_desktop_self_user_lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_desktop_self_user_lbl.clip_text = true
	_desktop_self_user_lbl.add_theme_font_size_override(&"font_size", 11)
	_desktop_self_user_lbl.add_theme_color_override(&"font_color", Color(0.88, 0.95, 1.0))
	d_self_row.add_child(_desktop_self_user_lbl)

	_desktop_self_mute_btn = Button.new()
	_desktop_self_mute_btn.name = "DesktopVoiceSelfMuteBtn"
	_desktop_self_mute_btn.text = "Mic: Muted"
	_desktop_self_mute_btn.toggle_mode = true
	_desktop_self_mute_btn.button_pressed = true
	_desktop_self_mute_btn.custom_minimum_size = Vector2(96, 26)
	_desktop_self_mute_btn.add_theme_font_size_override(&"font_size", 11)
	_desktop_self_mute_btn.toggled.connect(func(on: bool) -> void:
		_set_self_voice_muted(on)
	)
	d_self_row.add_child(_desktop_self_mute_btn)

	var d_users_scroll := ScrollContainer.new()
	d_users_scroll.custom_minimum_size = Vector2(0, 96)
	d_users_scroll.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	d_users_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	cvbox.add_child(d_users_scroll)

	_desktop_users_list_box = VBoxContainer.new()
	_desktop_users_list_box.name = "DesktopLoggedInUsersList"
	_desktop_users_list_box.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_desktop_users_list_box.add_theme_constant_override(&"separation", 4)
	d_users_scroll.add_child(_desktop_users_list_box)
	_refresh_logged_in_users_ui(true)

	_toast_box = VBoxContainer.new()
	_toast_box.name = "DesktopToastBox"
	_toast_box.set_anchors_preset(Control.PRESET_BOTTOM_RIGHT)
	_toast_box.offset_left = -430
	_toast_box.offset_right = -16
	_toast_box.offset_top = -260
	_toast_box.offset_bottom = -16
	_toast_box.alignment = BoxContainer.ALIGNMENT_END
	_toast_box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_hud_layer.add_child(_toast_box)

	_kicked_dialog = AcceptDialog.new()
	_kicked_dialog.name = "KickedFromSessionDialog"
	_kicked_dialog.title = "Removed from Session"
	_kicked_dialog.dialog_text = "You were removed from the session by the host."
	_hud_layer.add_child(_kicked_dialog)

	_set_selection_mode("object")
	_set_active_tool("select")


# ---------------------------------------------------------------------------
# Signal Wiring
# ---------------------------------------------------------------------------

func _wire_signals() -> void:
	_get_panel_sync_bridge().wire_signals()
	if node_graph != null and node_graph.has_signal(&"graph_visibility_changed"):
		node_graph.graph_visibility_changed.connect(func(vis: bool) -> void:
			if not vis and _active_blender_ui_mode == "nodes":
				_active_blender_ui_mode = "edit" if _in_edit_mode else "object"
				_last_blender_ctx_sig = ""
				if transform_gizmo != null:
					transform_gizmo.set_context_mode(_active_blender_ui_mode)
				if workspace_palette != null:
					var om: Dictionary = mesh_builder.get_object_meta(_selected_object_id) if (mesh_builder != null and not _selected_object_id.is_empty()) else {}
					workspace_palette.set_blender_context_mode(_active_blender_ui_mode, str(om.get("obj_type", "MESH")), _selection_mode if _selection_mode != "object" else "vertex")
		)
	if vr_rig != null:
		vr_rig.single_shot_modal_committed.connect(func(_op: String, oid: String, _amt: float) -> void:
			if _modal_banner != null:
				_modal_banner.visible = false
				_modal_banner.text = ""
			if oid.is_empty() or not network.is_connected_and_ready():
				_set_status_strip_idle()
		)
		vr_rig.single_shot_modal_cancelled.connect(func(_op: String) -> void:
			if _modal_banner != null:
				_modal_banner.visible = false
				_modal_banner.text = ""
			if not network.is_connected_and_ready():
				_set_status_strip_idle()
		)


func _wire_v2_signals() -> void:
	_get_panel_sync_bridge().wire_v2_signals()


func _on_v2_scene_state_received(state: Dictionary) -> void:
	if state.has("host_is_background"):
		_get_session_hud()._on_host_background_state_updated(bool(state.get("host_is_background", true)))
	var sel_remapped: bool = false
	var renamed_v: Variant = state.get("renamed", null)
	if renamed_v is Dictionary:
		var old_rn: String = str((renamed_v as Dictionary).get("old_id", ""))
		var new_rn: String = str((renamed_v as Dictionary).get("new_id", ""))
		if not old_rn.is_empty() and not new_rn.is_empty():
			for i_rn in range(_selected_object_ids.size()):
				if _selected_object_ids[i_rn] == old_rn:
					_selected_object_ids[i_rn] = new_rn
					sel_remapped = true
			if _selected_object_id == old_rn:
				_selected_object_id = new_rn
				sel_remapped = true
	mesh_builder.apply_scene_state(state)
	if sel_remapped:
		_apply_local_selection_state(_selected_object_id)
	# Hide stale non-Compositor node graph if its owner object was deleted from the scene
	if node_graph != null and node_graph.visible and node_graph.tree_kind.to_upper() != "COMPOSITOR" and not node_graph.owner_object_id.is_empty():
		if mesh_builder.get_object_node(node_graph.owner_object_id) == null and mesh_builder.get_object_meta(node_graph.owner_object_id).is_empty():
			node_graph.owner_object_id = ""
			node_graph.set_graph_visible(false)
	outliner_panel.refresh(mesh_builder.get_outliner_entries(), mesh_builder.get_collections(), _selected_object_id)
	if not _selected_object_id.is_empty():
		properties_panel.refresh_for_object(mesh_builder.get_object_meta(_selected_object_id))
	if camera_monitor != null:
		camera_monitor.refresh_cameras()
	if vr_qol != null and workspace_palette != null and mesh_builder != null:
		var b_objs: int = mesh_builder._entries.size()
		var b_verts: int = 0
		var b_tris: int = 0
		for entry_v in mesh_builder._entries.values():
			if entry_v != null:
				b_verts += int(entry_v.vertex_count)
				b_tris += int(entry_v.triangle_count)
		workspace_palette.set_scene_budget_text(vr_qol.format_scene_budget(b_objs, b_verts, b_tris))
	if _studio_key_light != null and mesh_builder != null:
		# Soften fallback studio key light when the Blender scene supplies its own lights
		var has_scene_lights: bool = not mesh_builder._light_nodes.is_empty()
		_studio_key_light.light_energy = 0.14 if has_scene_lights else 0.28
	if state.get("armatures") is Array:
		armature_mgr.apply_armatures_state(state.get("armatures"))
		if not _selected_object_id.is_empty():
			var arm_st: Dictionary = armature_mgr.get_armature_state(_selected_object_id)
			if not arm_st.is_empty() and workspace_palette != null:
				workspace_palette.sync_armature_dock_state(str(arm_st.get("selected_part", "body")), bool(arm_st.get("x_mirror", false)))
	if state.get("blender_context") is Dictionary:
		_apply_blender_context(state.get("blender_context") as Dictionary, str(state.get("sender_id", "")))
	var last_op_v: Variant = state.get("last_op", null)
	if last_op_v is Dictionary:
		var lop: String = str(last_op_v.get("op", "extrude"))
		var lp: Dictionary = last_op_v.get("params", {}) if last_op_v.get("params") is Dictionary else {}
		if lop == "bevel":
			workspace_palette.set_last_op_meta(lop, "offset", float(lp.get("offset", 0.08)), 0.01, 0.45)
		elif lop == "inset":
			workspace_palette.set_last_op_meta(lop, "thickness", float(lp.get("thickness", 0.08)), 0.01, 0.45)
		else:
			workspace_palette.set_last_op_meta(lop, "amount", float(lp.get("amount", 0.25)), -1.0, 1.5)


func _on_topology_packet_received(packet: PackedByteArray) -> void:
	var peek_oid: String = EditTopologyOverlay.peek_sbtp_object_id(packet)
	if peek_oid.is_empty():
		return
	var target_node: Node3D = mesh_builder.get_object_node(peek_oid)
	var oid: String = topo_overlay.apply_sbtp_packet(packet, target_node, false)
	if oid.is_empty():
		return
	var tc: EditTopologyOverlay.TopologyCache = topo_overlay.get_topology(oid)
	var is_local_wp: bool = (_active_blender_ui_mode == "weight_paint") or (uv_paint != null and uv_paint.active_mode == "weight_paint")
	var local_wp_oid: String = ""
	if is_local_wp:
		local_wp_oid = uv_paint.target_object_id if (uv_paint != null and not uv_paint.target_object_id.is_empty()) else _selected_object_id
		if local_wp_oid.is_empty() or mesh_builder.is_armature_object(local_wp_oid):
			var skinned: String = mesh_builder.get_skinned_mesh_for_armature(_selected_object_id)
			if not skinned.is_empty():
				local_wp_oid = skinned
	var is_local_edit: bool = _in_edit_mode or _active_blender_ui_mode == "edit" or _selection_mode != "object"
	var should_activate: bool = false
	if is_local_wp and not local_wp_oid.is_empty() and oid == local_wp_oid:
		should_activate = (tc != null and tc.has_weights)
	elif is_local_edit and not _selected_object_id.is_empty() and oid == _selected_object_id:
		should_activate = (tc != null and (tc.edit_active or tc.has_seams))
	elif (not is_local_edit) and (not is_local_wp) and not _selected_object_id.is_empty() and oid == _selected_object_id:
		should_activate = (tc != null and tc.has_seams)
	if should_activate:
		topo_overlay.set_active_target(oid, target_node)
	elif oid == topo_overlay._active_object_id and tc != null and (not tc.edit_active) and (not tc.has_seams) and not (is_local_wp and tc.has_weights):
		topo_overlay.visible = false
	_refresh_selection_ui_state()


func _on_texture_packet_received(packet: PackedByteArray) -> void:
	if packet.size() < 32:
		return
	var flags: int = packet.decode_u16(4)
	if (flags & (SpatialUVPaintController.SBTX_FLAG_FULL_TEXTURE | SpatialUVPaintController.SBTX_FLAG_DIRTY_TILE)) != 0:
		uv_paint.enqueue_sbtx_packet(packet)
	if (flags & (UIRenderLookDevPanel.SBTX_FLAG_RENDER_RESULT | UIRenderLookDevPanel.SBTX_FLAG_HDRI_PREVIEW)) != 0:
		var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		render_lookdev.enqueue_sbtx_packet(packet, cam_xf)


func _toggle_isolate_scope() -> void:
	if not _scope_isolated and not _selected_object_id.is_empty():
		_scope_isolated = true
		_in_edit_mode = true
		mesh_builder.set_scope_isolate(_selected_object_id)
		_set_selection_mode("vertex")
		network.send_command("set_edit_mode", _selected_object_id, {"enabled": true})
		_show_toast("Scoped In: '%s' (Edit Mode)" % _selected_object_id, Color(1.0, 0.70, 0.22))
	else:
		_scope_isolated = false
		_in_edit_mode = false
		mesh_builder.set_scope_isolate("")
		_set_selection_mode("object")
		network.send_command("set_edit_mode", _selected_object_id, {"enabled": false})
		_show_toast("Scoped Out: Full Scene (Object Mode)", Color(0.36, 0.88, 1.0))


func _get_selected_anchor_world() -> Vector3:
	if not _selected_object_id.is_empty():
		var n: Node3D = mesh_builder.get_object_node(_selected_object_id)
		if n != null:
			return n.global_position
	var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
	return cam_xf.origin - cam_xf.basis.z * 1.2


func _on_virtual_keyboard_submitted(purpose: String, text: String) -> void:
	if text.is_empty():
		return
	match purpose:
		"rename":
			if not _rename_target_id.is_empty():
				network.send_command("rename_object", _rename_target_id, {"new_name": text})
		"save_as":
			var save_dir: String = file_menu.get_current_directory() if file_menu != null else ""
			network.send_command("save_as", "", {"filename": text, "directory": save_dir})
		"search":
			_execute_command_search(text)
		"net_url":
			if _url_edit != null:
				_url_edit.text = text.strip_edges()
			_refresh_connection_role_ui()
		"net_room":
			if _room_edit != null:
				_room_edit.text = text.strip_edges()
			_sync_network_panel_ui()
		"net_name":
			if _name_edit != null:
				_name_edit.text = text.strip_edges()
			_sync_network_panel_ui()
		"net_password":
			if _password_edit != null:
				_password_edit.text = text.strip_edges()
			_sync_network_panel_ui()
		"file_path":
			if file_menu != null:
				file_menu.navigate_to_directory(text.strip_edges())
		"hdri_path":
			if render_lookdev != null and render_lookdev._hdri_path_edit != null:
				render_lookdev._hdri_path_edit.text = text.strip_edges()
				network.send_command("world_set_mode", "", {"mode": "HDRI", "hdri_path": text.strip_edges(), "strength": 1.0})
		"paint_hex":
			if workspace_palette != null:
				workspace_palette.apply_paint_hex_color(text.strip_edges())


func _execute_command_search(raw_query: String) -> void:
	var q: String = raw_query.strip_edges().to_lower().replace(" ", "_")
	if q.is_empty():
		return
	var oid: String = _get_target_object_id()
	match q:
		"shade_smooth", "smooth_shading":
			if not oid.is_empty():
				network.send_command("shade_smooth", oid, mesh_builder.get_selection_params())
				return
		"shade_flat", "flat_shading":
			if not oid.is_empty():
				network.send_command("shade_flat", oid, mesh_builder.get_selection_params())
				return
		"add_cube", "cube":
			_request_add_primitive("cube")
			return
		"add_sphere", "add_uv_sphere", "uv_sphere", "sphere":
			_request_add_primitive("uv_sphere")
			return
		"add_quad_sphere", "quad_sphere":
			_request_add_primitive("quad_sphere")
			return
		"add_cylinder", "cylinder":
			_request_add_primitive("cylinder")
			return
		"add_torus", "torus":
			_request_add_primitive("torus")
			return
		"add_monkey", "suzanne", "monkey":
			_request_add_primitive("monkey")
			return
	if q in [
		"undo", "redo", "sync", "extrude", "inset", "bevel", "loop_cut", "subdivide",
		"smooth", "delete", "select_edge_loop", "fill_face", "dissolve_elements",
		"merge_verts", "add_bool_cyl", "voxel_remesh", "reset_pose", "add_shape_key",
		"solo_object", "unhide_all", "add_area_light", "add_armature", "clear_selection"
	]:
		_handle_quick_action(q)
		return
	_handle_v2_action(q)


func _sync_desktop_workspace_label(ws_name: String) -> void:
	if _desktop_workspace_menu == null:
		return
	var short_lbl: String = str(UIWorkspacePalette.WORKSPACE_SHORT_LABELS.get(ws_name, ws_name))
	_desktop_workspace_menu.text = "WS: %s ▾" % short_lbl


func _dispatch_desktop_menu_token(token: String) -> void:
	if token.begins_with("tool:"):
		_set_active_tool(token.substr(5))
	elif token.begins_with("swatch:"):
		var oid: String = _get_target_object_id()
		if oid.is_empty():
			_show_toast("Select an object first to apply Material Swatch", Color(1.0, 0.72, 0.28))
			return
		network.send_command("apply_swatch", oid, {"swatch": token.substr(7)})
	elif token.begins_with("act:"):
		_handle_v2_action(token.substr(4))
	elif not token.is_empty() and token != "__sep":
		_handle_v2_action(token)


func _handle_v2_action(action_id: String) -> void:
	_get_action_dispatcher().dispatch(action_id)


func _sync_uv_paint_symmetry() -> void:
	if uv_paint == null or transform_gizmo == null:
		return
	var axes: Array[String] = []
	if transform_gizmo.symmetry_x:
		axes.append("x")
	if transform_gizmo.symmetry_y:
		axes.append("y")
	if transform_gizmo.symmetry_z:
		axes.append("z")
	uv_paint.symmetry_axes = axes


func _is_selected_object_armature() -> bool:
	if _selected_object_id.is_empty() or mesh_builder == null:
		return false
	return str(mesh_builder.get_object_meta(_selected_object_id).get("obj_type", "")).to_upper() == "ARMATURE"


func _on_bone_selected(arm_id: String, bone_name: String, part: String, additive: bool) -> void:
	if arm_id.is_empty() or bone_name.is_empty():
		return
	armature_mgr.set_active_bone(arm_id, bone_name, part)
	if mesh_builder != null:
		mesh_builder.apply_local_bone_selection_visual(arm_id, bone_name, part)
	if network.is_connected_and_ready():
		network.send_command("select_bone", arm_id, {
			"bone_name": bone_name,
			"part": part,
			"additive": additive,
		})
	if workspace_palette != null:
		workspace_palette.sync_armature_dock_state(part, armature_mgr.is_armature_x_mirror(arm_id))
	if properties_panel != null:
		properties_panel.set_active_bone_name(bone_name)
	_show_toast("Bone: %s (%s)" % [bone_name, part.to_upper()], Color(1.0, 0.86, 0.28) if _in_edit_mode else Color(0.28, 0.94, 1.0))


func _resolve_secondary_radial_kind(base_kind: String) -> String:
	match base_kind:
		"edit":
			return "edit_secondary"
		"sculpt":
			return "sculpt_secondary"
		"weight_paint":
			return "weight_secondary"
		"pose", "armature_pose":
			return "pose_secondary"
		"gp3":
			return "gp3_secondary"
		_:
			return "object_secondary"


func _resolve_active_radial_context_kind(include_secondary: bool = true) -> String:
	var base_kind: String = ""
	var ui_m: String = _active_blender_ui_mode.to_lower()
	var t_low: String = _active_tool.to_lower()
	if node_graph != null and node_graph.visible:
		base_kind = "nodes"
	elif ui_m in ["gp3_draw", "gp3", "draw", "paint_grease_pencil"] or t_low in ["gp3_draw", "gp3"]:
		base_kind = "gp3"
	elif ui_m == "vertex_paint" or t_low == "vertex_paint":
		base_kind = "vertex_paint"
	elif ui_m == "weight_paint" or (uv_paint != null and uv_paint.active_mode == "weight_paint"):
		base_kind = "weight_paint"
	elif ui_m == "curves_sculpt" or t_low == "curves_sculpt":
		base_kind = "curves_sculpt"
	elif ui_m == "particle_edit" or t_low == "particle_edit":
		base_kind = "particle_edit"
	elif ui_m == "sculpt" or t_low == "sculpt" or t_low.begins_with("sculpt_"):
		base_kind = "sculpt"
	elif ui_m == "texture_paint" or t_low == "texture_paint" or (uv_paint != null and uv_paint.active_mode == "texture_paint"):
		base_kind = "paint"
	# Keep full Edit / Armature / Curve radial actions available even while Orb Select is active!
	elif _is_selected_object_armature() and (_in_edit_mode or ui_m == "edit"):
		base_kind = "armature_edit"
	elif _is_selected_object_armature() and (ui_m == "pose" or t_low == "pose"):
		base_kind = "armature_pose"
	elif (_in_edit_mode or ui_m == "edit") and not _selected_object_id.is_empty() and mesh_builder != null and str(mesh_builder.get_object_meta(_selected_object_id).get("obj_type", "")).to_upper() in ["CURVE", "SURFACE"]:
		base_kind = "curve_edit"
	elif _in_edit_mode or ui_m == "edit":
		base_kind = "edit"
	elif window_mgr != null and window_mgr.is_panel_visible("vse_editor"):
		base_kind = "vse"
	elif window_mgr != null and window_mgr.is_panel_visible("motion_track"):
		base_kind = "clip_mask" if (ui_m == "clip_mask" or bool(get_meta(&"clip_mask_mode", false))) else "clip_track"
	elif window_mgr != null and window_mgr.is_panel_visible("uv_editor"):
		base_kind = "uv_editor"
	elif window_mgr != null and window_mgr.is_panel_visible("image_editor"):
		base_kind = "image_editor"
	elif spatial_timeline != null and spatial_timeline.visible and spatial_timeline._active_editor_tab == "graph":
		base_kind = "graph_editor"
	elif spatial_timeline != null and spatial_timeline.visible and spatial_timeline._active_editor_tab == "nla":
		base_kind = "nla_editor"
	elif t_low == "orb_select":
		base_kind = "orb_select"
	elif ui_m == "physics":
		base_kind = "physics_quick"
	elif ui_m == "animation" or (spatial_timeline != null and spatial_timeline.visible) or t_low == "pose":
		base_kind = "animation"
	elif not _selected_object_id.is_empty():
		base_kind = "object"
	else:
		base_kind = vr_rig.get_hovered_context_kind()

	if include_secondary and vr_rig != null and vr_rig.input_router != null and vr_rig.input_router.is_secondary_radial_flick_active():
		return _resolve_secondary_radial_kind(base_kind)
	return base_kind


func _set_status_strip_idle() -> void:
	if workspace_palette != null:
		if workspace_palette.has_method(&"set_status_idle"):
			workspace_palette.call(&"set_status_idle")
		else:
			workspace_palette.set_status_text("")


func _apply_blender_context(ctx: Dictionary, originator_id: String = "") -> void:
	if not originator_id.is_empty() and not network.peer_id.is_empty() and originator_id != network.peer_id:
		return
	var aobj: String = str(ctx.get("active_object", ""))
	var ui_mode: String = str(ctx.get("ui_context_mode", "object")).to_lower()
	var sel_type: String = str(ctx.get("selection_type", "MESH")).to_upper()
	var edit_comp: String = str(ctx.get("edit_select_mode", "vertex")).to_lower()
	var has_anim: bool = bool(ctx.get("has_animation", false))
	var sig: String = "%s|%s|%s|%s|%s" % [aobj, ui_mode, sel_type, edit_comp, str(has_anim)]
	if sig == _last_blender_ctx_sig:
		return
	_last_blender_ctx_sig = sig

	var aobj_changed_in_blender: bool = (aobj != _last_blender_active_obj)
	_last_blender_active_obj = aobj
	if not aobj.is_empty() and aobj != _selected_object_id and not _selection_explicitly_cleared and (_selected_object_id.is_empty() or (aobj_changed_in_blender and not (aobj in _selected_object_ids))):
		_on_local_object_selected(aobj, false)

	if ui_mode == "object" and has_anim and spatial_timeline != null and spatial_timeline.visible:
		ui_mode = "animation"
	if node_graph != null and node_graph.visible:
		ui_mode = "nodes"

	var prev_ui_mode: String = _active_blender_ui_mode
	var mode_changed: bool = (ui_mode != prev_ui_mode)

	# On any mode switch, cleanly cancel active VR/Desktop modals, hide modal banner, and reset status strip to Idle!
	if mode_changed:
		if vr_rig != null:
			vr_rig.cancel_active_interaction(false)
		if desktop_ctrl != null:
			desktop_ctrl.cancel_active_modal(false)
		if _modal_banner != null:
			_modal_banner.visible = false
			_modal_banner.text = ""
		_set_status_strip_idle()

	_active_blender_ui_mode = ui_mode
	_in_edit_mode = (ui_mode == "edit")
	if ui_mode == "edit" and sel_type != "ARMATURE":
		if _selection_mode != edit_comp:
			_set_selection_mode(edit_comp)
			topo_overlay.set_selection_mode(edit_comp)
	elif _selection_mode != "object" and ui_mode != "weight_paint":
		_set_selection_mode("object")

	var is_wp: bool = (ui_mode == "weight_paint")
	var is_tp: bool = (ui_mode == "texture_paint")
	topo_overlay.set_weight_overlay_enabled(is_wp)
	mesh_builder.set_active_bone_highlight(is_wp or ui_mode == "animation")
	mesh_builder.set_weight_paint_visual_mode(is_wp)

	# Keep SpatialUVPaintController & VRInputRouter synchronized on Weight Paint / Texture Paint transitions!
	if uv_paint != null:
		var paint_oid: String = aobj if not aobj.is_empty() else _selected_object_id
		if is_wp:
			if not paint_oid.is_empty() and mesh_builder.is_armature_object(paint_oid):
				var skinned_ctx: String = mesh_builder.get_skinned_mesh_for_armature(paint_oid)
				if not skinned_ctx.is_empty():
					paint_oid = skinned_ctx
			var synced_vg: String = str(ctx.get("active_vgroup", "")).strip_edges()
			uv_paint.weight_group_name = synced_vg
			if uv_paint.active_mode != "weight_paint" or uv_paint.target_object_id != paint_oid:
				uv_paint.set_paint_mode("weight_paint", paint_oid)
		elif is_tp:
			if uv_paint.active_mode != "texture_paint" or uv_paint.target_object_id != paint_oid:
				uv_paint.set_paint_mode("texture_paint", paint_oid)
		elif not uv_paint.active_mode.is_empty():
			uv_paint.set_paint_mode("", "")

	if vr_rig != null and vr_rig.input_router != null:
		if is_wp:
			vr_rig.input_router.set_active_interaction_mode("weight_paint")
		elif is_tp:
			vr_rig.input_router.set_active_interaction_mode("texture_paint")
		elif ui_mode == "sculpt":
			vr_rig.input_router.set_active_interaction_mode("sculpt")
		elif ui_mode == "edit":
			vr_rig.input_router.set_active_interaction_mode("edit")
		elif vr_rig.input_router.active_interaction_mode != "object":
			vr_rig.input_router.set_active_interaction_mode("object")

	# Clean up secondary mode tools & overlays when returning to Object mode
	if mode_changed and ui_mode == "object":
		if _active_tool in ["sculpt", "gp3_draw", "texture_paint", "weight_paint"] or _active_tool.begins_with("sculpt_"):
			_set_active_tool("select")
		mesh_builder.clear_subobject_selection()
		mesh_builder.set_proportional_visual(false, 0.0)
		if topo_overlay != null:
			topo_overlay.show_drag_sphere(Vector3.ZERO, 0.1, false)
			topo_overlay.show_proportional_sphere(Vector3.ZERO, 0.1, false)
		_set_status_strip_idle()

	if transform_gizmo != null:
		transform_gizmo.set_context_mode(ui_mode)
	if workspace_palette != null:
		var bound_arm_ctx: String = str(ctx.get("bound_armature", ""))
		workspace_palette.set_has_bound_armature(not bound_arm_ctx.is_empty() or sel_type == "ARMATURE")
		if ui_mode == "pose":
			workspace_palette.set_enter_pose_prompt(false)
		workspace_palette.set_blender_context_mode(ui_mode, sel_type, edit_comp)
	_sync_context_dock_ui()
	if (ui_mode == "animation" or has_anim) and not aobj.is_empty() and network.is_connected_and_ready():
		network.send_command("get_motion_path", aobj, {})


func _sync_context_dock_ui() -> void:
	if workspace_palette == null:
		return
	workspace_palette.sync_dock_state(
		transform_gizmo != null and transform_gizmo.orientation == "local",
		spatial_palette != null and spatial_palette.is_proportional_enabled(),
		vr_rig.get_proportional_radius() if vr_rig != null else 0.45,
		uv_paint.weight_mode if uv_paint != null else "MIX",
		uv_paint.weight_target_value if uv_paint != null else 1.0,
		uv_paint.brush_radius_world if uv_paint != null else 0.25,
		uv_paint.brush_strength if uv_paint != null else 0.85,
		spatial_timeline.frame_current if spatial_timeline != null else 1,
		spatial_timeline.frame_end if spatial_timeline != null else 120,
		spatial_timeline.auto_key if spatial_timeline != null else false
	)


func _on_dock_slider_changed(slider_id: String, value: float) -> void:
	match slider_id:
		"prop_radius":
			if vr_rig != null:
				vr_rig._proportional_radius = clampf(value, 0.08, 2.50)
				if mesh_builder != null and spatial_palette != null:
					var has_sub_pr: bool = _get_active_subobject_selection_count(_selected_object_id) > 0
					mesh_builder.set_proportional_visual(spatial_palette.is_proportional_enabled() and (_active_tool in ["move", "rotate", "scale"]), value, has_sub_pr)
		"weight_value":
			if uv_paint != null:
				uv_paint.weight_target_value = clampf(value, 0.0, 1.0)
		"weight_radius":
			if uv_paint != null:
				uv_paint.brush_radius_world = clampf(value, 0.05, 0.80)
		"weight_strength":
			if uv_paint != null:
				uv_paint.brush_strength = clampf(value, 0.05, 1.0)
		"paint_radius":
			if uv_paint != null:
				uv_paint.brush_radius_uv = clampf(value, 0.008, 0.22)
		"paint_strength":
			if uv_paint != null:
				uv_paint.brush_strength = clampf(value, 0.05, 1.0)
		"sculpt_radius":
			if vr_rig != null:
				vr_rig.set_sculpt_radius(value)
		"sculpt_strength":
			if vr_rig != null:
				vr_rig.set_sculpt_strength(value)
		"anim_frame":
			var fr: int = int(round(value))
			if spatial_timeline != null:
				spatial_timeline.frame_current = fr
				spatial_timeline.command_requested.emit("set_frame", "", {"frame": fr})


func _on_palette_setting_changed(setting_key: String, value: Variant) -> void:
	match setting_key:
		"radial_tap_toggle_mode":
			if vr_rig != null and vr_rig.input_router != null:
				vr_rig.input_router.set_radial_tap_toggle_mode(bool(value))
			_show_toast("Radial Mode: %s" % ("Tap-Toggle" if bool(value) else "Spring Hold-Flick"), Color(0.36, 0.90, 1.0))
		"lap_rest_offset_enabled":
			if vr_rig != null:
				vr_rig.lap_rest_offset_enabled = bool(value)
			_show_toast("Lap-Rest Aim Offset: %s" % ("ON" if bool(value) else "OFF"), Color(0.36, 0.92, 0.78))
		"lap_rest_pitch_deg":
			if vr_rig != null:
				vr_rig.lap_rest_pitch_deg = float(value)
		"lap_rest_height_m":
			if vr_rig != null:
				vr_rig.lap_rest_height_m = float(value)
		"ui_sfx_enabled":
			_show_toast("UI Sound Effects: %s" % ("ON" if bool(value) else "OFF"), Color(0.36, 0.92, 0.78))
		"haptics_enabled":
			if vr_rig != null and vr_rig.input_router != null:
				vr_rig.input_router.haptics_enabled = bool(value)
			_show_toast("Controller Vibration: %s" % ("ON" if bool(value) else "OFF"), Color(0.36, 0.92, 0.78))


func _compute_frame_target_aabb() -> AABB:
	var oid: String = _get_target_object_id()
	if not oid.is_empty() and mesh_builder != null:
		var a: AABB = mesh_builder.get_object_aabb_world(oid)
		if a.size.length_squared() > 1e-6:
			return a
	if mesh_builder != null:
		var ids: PackedStringArray = mesh_builder.get_object_ids()
		if not ids.is_empty():
			var merged: AABB = mesh_builder.get_object_aabb_world(ids[0])
			for i in range(1, ids.size()):
				merged = merged.merge(mesh_builder.get_object_aabb_world(ids[i]))
			if merged.size.length_squared() > 1e-6:
				return merged
	return AABB(Vector3(-0.5, 0.4, -0.5), Vector3.ONE)


## Procedural 12ms audio hover tick (pairs with haptic pulse on every radial wedge & dock button!).
func _play_ui_tick_sound(freq_hz: float = 820.0) -> void:
	if DisplayServer.get_name() == "headless":
		return
	if _ui_tick_player == null:
		_ui_tick_player = AudioStreamPlayer.new()
		_ui_tick_player.name = "UITickAudio"
		_ui_tick_player.volume_db = -18.0
		var gen := AudioStreamGenerator.new()
		gen.mix_rate = 22050.0
		gen.buffer_length = 0.05
		_ui_tick_player.stream = gen
		add_child(_ui_tick_player)
		_ui_tick_player.play()
		_ui_tick_playback = _ui_tick_player.get_stream_playback() as AudioStreamGeneratorPlayback
	if _ui_tick_playback == null:
		return
	var frames: int = mini(_ui_tick_playback.get_frames_available(), 240)
	for i in range(frames):
		var t: float = float(i) / 22050.0
		var env: float = exp(-t * 280.0)
		var s: float = sin(TAU * freq_hz * t) * env * 0.45
		_ui_tick_playback.push_frame(Vector2(s, s))


## Flatscreen Closed-Loop Self-Verification Helper (No Headset Required!):
## Docks the tilted Non-Dominant Palm Context Dock + Dominant Radial Ring in front of Desktop Camera
## for visual inspection & hitbox verification across Object, Edit, Weight Paint, Animation, and Nodes!
func open_flatscreen_vr_audit_view(mode_name: String, edit_comp: String = "face", hover_slice_idx: int = 0) -> Dictionary:
	var m: String = mode_name.to_lower().strip_edges()
	_active_blender_ui_mode = m
	_in_edit_mode = (m == "edit")
	if m == "edit":
		_set_selection_mode(edit_comp)
		topo_overlay.set_selection_mode(edit_comp)
	else:
		_set_selection_mode("object")
	topo_overlay.set_weight_overlay_enabled(m == "weight_paint")
	mesh_builder.set_active_bone_highlight(m == "weight_paint" or m == "animation")
	if transform_gizmo != null:
		transform_gizmo.set_context_mode(m)
	workspace_palette.set_blender_context_mode(m, "ARMATURE" if m == "weight_paint" else "MESH", edit_comp)
	_sync_context_dock_ui()

	var cam_xf: Transform3D = desktop_ctrl.get_camera_world_transform()
	var fwd: Vector3 = (-cam_xf.basis.z).normalized()
	var right_v: Vector3 = cam_xf.basis.x.normalized()
	var up_v: Vector3 = cam_xf.basis.y.normalized()

	# Place Non-Dominant Hand Context Dock on lower-left, tilted 36° toward the user!
	var dock_pos: Vector3 = cam_xf.origin + fwd * 0.92 - right_v * 0.34 - up_v * 0.14
	var dock_xf := Transform3D(Basis.IDENTITY, dock_pos)
	var look_dir: Vector3 = (cam_xf.origin - dock_pos).normalized()
	var dock_z: Vector3 = look_dir
	var dock_x: Vector3 = Vector3.UP.cross(dock_z).normalized()
	var dock_y: Vector3 = dock_z.cross(dock_x).normalized()
	dock_xf.basis = Basis(dock_x, dock_y, dock_z) * Basis.from_euler(Vector3(deg_to_rad(-16.0), deg_to_rad(10.0), 0.0))
	window_mgr.pin_panel_in_world("workspace_palette", dock_xf)
	window_mgr.set_panel_visible("workspace_palette", true)
	window_mgr.bring_panel_to_front("workspace_palette")

	# Place Dominant Hand Context Radial Ring cleanly framed on right side (header 100% visible below HUD bar!)
	var rad_anchor := Transform3D(cam_xf.basis, cam_xf.origin + fwd * 1.05 + right_v * 0.28 - up_v * 0.08)
	workspace_palette.open_context_radial(rad_anchor, m, cam_xf.origin)
	workspace_palette.hover_radial_slice_by_index(hover_slice_idx)

	var items: Array[Dictionary] = workspace_palette.get_active_radial_items()
	return {
		"mode": m,
		"edit_comp": edit_comp,
		"slice_count": items.size(),
		"hovered_slice": hover_slice_idx,
		"slices": items,
	}


# ---------------------------------------------------------------------------
# Selection Mode, Tools, Materials, Sub-Objects, & Scene Pipeline Actions
# ---------------------------------------------------------------------------

func _set_weight_paint_mode(on_wp: bool, oid: String, sync_blender: bool = true) -> void:
	var wp_oid: String = oid
	if on_wp and mesh_builder != null and not oid.is_empty():
		var resolved_mesh: String = mesh_builder.get_skinned_mesh_for_armature(oid)
		if not resolved_mesh.is_empty():
			wp_oid = resolved_mesh
	if on_wp and sync_blender:
		var wp_type: String = str(mesh_builder.get_object_meta(wp_oid).get("obj_type", "")).to_upper() if (mesh_builder != null and not wp_oid.is_empty()) else ""
		if wp_oid.is_empty() or (not wp_type.is_empty() and wp_type != "MESH"):
			_show_toast("Select a Mesh (or rigged Armature) to enter Weight Paint", Color(1.0, 0.72, 0.28))
			return
	if uv_paint != null:
		if on_wp:
			uv_paint.weight_group_name = ""
		uv_paint.set_paint_mode("weight_paint" if on_wp else "", wp_oid if on_wp else "")
	if topo_overlay != null:
		topo_overlay.set_weight_overlay_enabled(on_wp)
	if mesh_builder != null:
		mesh_builder.set_active_bone_highlight(on_wp)
		mesh_builder.set_weight_paint_visual_mode(on_wp)
	if vr_rig != null and vr_rig.input_router != null:
		if on_wp:
			vr_rig.input_router.set_active_interaction_mode("weight_paint")
		elif vr_rig.input_router.active_interaction_mode == "weight_paint":
			vr_rig.input_router.set_active_interaction_mode("object")
	if not sync_blender:
		return
	_in_edit_mode = false
	_active_blender_ui_mode = "weight_paint" if on_wp else "object"
	_set_selection_mode("object")
	_set_active_tool("weight_paint" if on_wp else "select")
	if workspace_palette != null:
		workspace_palette.set_blender_context_mode(_active_blender_ui_mode, "ARMATURE" if on_wp else "MESH", "object")
	if not wp_oid.is_empty():
		network.send_command("set_blender_mode", wp_oid, {"mode": "WEIGHT_PAINT" if on_wp else "OBJECT"})
		if on_wp:
			network.send_command("weight_set_active_group", wp_oid, {})
	_show_toast("3D Weight Paint: %s" % ("ON (Blue->Red Heat Map)" if on_wp else "OFF"), Color(1.0, 0.72, 0.24))


func _set_selection_mode(mode_name: String) -> void:
	_selection_mode = mode_name
	mesh_builder.set_selection_mode(mode_name)
	spatial_palette.set_selection_mode(mode_name)
	for sid in _sel_mode_buttons.keys():
		var btn: Button = _sel_mode_buttons[sid]
		btn.set_pressed_no_signal(str(sid) == mode_name)
	_refresh_selection_ui_state()
	_show_toast("Selection Mode: %s" % mode_name.to_upper(), Color(0.32, 0.86, 1.0))


func _get_active_subobject_selection_count(oid: String) -> int:
	var local_cnt: int = mesh_builder.get_subobject_selection_count()
	var sbtp_cnt: int = topo_overlay.get_selected_count(oid, _selection_mode) if (topo_overlay != null and not oid.is_empty()) else 0
	return maxi(local_cnt, sbtp_cnt)


func _refresh_selection_ui_state() -> void:
	var has_obj: bool = (not _selected_object_id.is_empty()) and (
		mesh_builder.get_object_node(_selected_object_id) != null
		or not mesh_builder.get_object_meta(_selected_object_id).is_empty()
	)
	var sub_cnt: int = _get_active_subobject_selection_count(_selected_object_id) if has_obj else 0
	if not has_obj:
		_selected_object_id = ""
		_selected_object_ids.clear()
	spatial_palette.update_selection_availability(has_obj, _selection_mode, sub_cnt)
	if workspace_palette != null:
		var obj_meta: Dictionary = mesh_builder.get_object_meta(_selected_object_id) if has_obj else {}
		var obj_type: String = str(obj_meta.get("obj_type", "MESH"))
		var has_bound_arm: bool = has_obj and (not mesh_builder.get_bound_armature_id(_selected_object_id).is_empty())
		workspace_palette.set_has_bound_armature(has_bound_arm)
		workspace_palette.set_multi_selection_names(_selected_object_ids)
		workspace_palette.update_selection_availability(has_obj, _selection_mode, sub_cnt, _selected_object_id, obj_type)


func _cycle_selection_mode() -> void:
	var idx: int = SELECTION_MODES.find(_selection_mode)
	var next_mode: String = SELECTION_MODES[(idx + 1) % SELECTION_MODES.size()]
	_set_selection_mode(next_mode)


func _on_hand_swap_requested() -> void:
	vr_rig.swap_hands()
	var on_right: bool = vr_rig.is_palette_on_right()
	if window_mgr != null:
		window_mgr.set_dock_hand(vr_rig.get_palette_controller(), on_right)
	if vr_rig.input_router != null:
		vr_rig.input_router.set_left_handed(on_right)
	var dom_side: String = "Left" if on_right else "Right"
	var sup_side: String = "Right" if on_right else "Left"
	_show_toast("Swapped Hands: Dominant = %s • Palette/Support = %s" % [dom_side, sup_side], Color(0.36, 0.88, 1.0))


func _set_active_tool(tool_name: String) -> void:
	_active_tool = tool_name
	vr_rig.set_active_tool(tool_name)
	desktop_ctrl.set_active_tool(tool_name)
	spatial_palette.set_active_tool(tool_name)
	if workspace_palette != null:
		workspace_palette.set_active_tool(tool_name)
	for tid in _tool_buttons.keys():
		var btn: Button = _tool_buttons[tid]
		btn.set_pressed_no_signal(str(tid) == tool_name)
	_refresh_param_hud_label()


func _refresh_param_hud_label() -> void:
	if _param_label == null:
		return
	var mapped: float = spatial_palette.get_tool_mapped_amount()
	match _active_tool:
		"extrude":
			_param_label.text = "Ext: %.2fm" % mapped
		"inset":
			_param_label.text = "Ins: %.3fm" % mapped
		"bevel":
			_param_label.text = "Bev: %.3fm" % mapped
		"smooth":
			_param_label.text = "Smo: %.2f" % mapped
		"subdivide":
			_param_label.text = "Cuts: %d" % int(mapped)
		"scale":
			_param_label.text = "Scl: %.2fx" % mapped
		_:
			_param_label.text = "Amt: %.2f" % spatial_palette.get_parameter_value()


func _apply_local_selection_state(active_id: String) -> void:
	mesh_builder.set_selected_objects(active_id, _selected_object_ids)
	vr_rig.set_selected_object(active_id)
	desktop_ctrl.set_selected_object(active_id)
	if transform_gizmo != null:
		transform_gizmo.attach_to(mesh_builder.get_object_node(active_id) if not active_id.is_empty() else null, active_id)
	if properties_panel != null:
		properties_panel.refresh_for_object(mesh_builder.get_object_meta(active_id))
	if uv_editor != null:
		uv_editor.set_active_object(active_id)
	if uv_paint != null and not uv_paint.active_mode.is_empty():
		if uv_paint.active_mode == "weight_paint":
			var wp_sel_target: String = active_id
			if not active_id.is_empty() and mesh_builder != null and mesh_builder.is_armature_object(active_id):
				var skinned_sel: String = mesh_builder.get_skinned_mesh_for_armature(active_id)
				if not skinned_sel.is_empty():
					wp_sel_target = skinned_sel
			var wp_sel_type: String = str(mesh_builder.get_object_meta(wp_sel_target).get("obj_type", "")).to_upper() if (mesh_builder != null and not wp_sel_target.is_empty()) else ""
			if not wp_sel_target.is_empty() and (wp_sel_type.is_empty() or wp_sel_type == "MESH"):
				uv_paint.target_object_id = wp_sel_target
		else:
			uv_paint.target_object_id = active_id
	if spatial_timeline != null:
		spatial_timeline.set_target_object(active_id)
	if node_graph != null and node_graph.visible and node_graph.tree_kind.to_upper() != "COMPOSITOR":
		if active_id.is_empty():
			node_graph.set_graph_visible(false)
		elif active_id != node_graph.owner_object_id:
			if network.is_connected_and_ready():
				network.send_command("unpack_node_tree", active_id, {"tree_kind": node_graph.tree_kind})
			else:
				node_graph.owner_object_id = active_id
	if outliner_panel != null:
		outliner_panel.refresh(mesh_builder.get_outliner_entries(), mesh_builder.get_collections(), active_id)
	var sel_meta: Dictionary = mesh_builder.get_object_meta(active_id) if not active_id.is_empty() else {}
	var sel_otype: String = str(sel_meta.get("obj_type", "MESH")).to_upper()
	if sel_otype == "ARMATURE":
		var ab: String = str(sel_meta.get("active_bone", ""))
		var bp: String = str(sel_meta.get("selected_part", "body"))
		if armature_mgr != null:
			armature_mgr.set_active_bone(active_id, ab, bp)
	_refresh_selection_ui_state()
	if workspace_palette != null and not active_id.is_empty():
		workspace_palette.set_blender_context_mode(_active_blender_ui_mode, sel_otype, _selection_mode if _selection_mode != "object" else "vertex")
		if sel_otype == "ARMATURE":
			workspace_palette.sync_armature_dock_state(armature_mgr.active_bone_part, armature_mgr.is_armature_x_mirror(active_id))


func _on_local_object_selected(object_id: String, additive: bool = false) -> void:
	var use_add: bool = additive and (not _in_edit_mode) and (_selection_mode == "object")
	if object_id.is_empty():
		_selected_object_id = ""
		_selected_object_ids.clear()
	elif use_add:
		_selection_explicitly_cleared = false
		if object_id in _selected_object_ids:
			_selected_object_ids.erase(object_id)
			_selected_object_id = _selected_object_ids[_selected_object_ids.size() - 1] if not _selected_object_ids.is_empty() else ""
		else:
			_selected_object_ids.append(object_id)
			_selected_object_id = object_id
	else:
		_selection_explicitly_cleared = false
		_selected_object_id = object_id
		_selected_object_ids = [object_id]

	var active_id: String = _selected_object_id
	_apply_local_selection_state(active_id)
	if not _in_edit_mode and _selection_mode == "object" and not active_id.is_empty() and network.is_connected_and_ready():
		network.send_command("select_objects", active_id, {"selected_objects": _selected_object_ids})
	if _selected_object_ids.size() > 1:
		_show_toast("Selected: %s (%d Objects)" % [" + ".join(_selected_object_ids), _selected_object_ids.size()], Color(1.0, 0.72, 0.16))


func _on_subobject_picked(oid: String, smode: String, count: int) -> void:
	if not oid.is_empty() and network.is_connected_and_ready():
		if count == 0:
			network.send_command("select_elements", oid, {"selection_mode": smode, "action": "clear"})
		else:
			var sp: Dictionary = mesh_builder.get_selection_params()
			sp["action"] = "replace"
			network.send_command("select_elements", oid, sp)
	_refresh_selection_ui_state()


func _execute_explicit_selection_op(op: String, object_id: String) -> void:
	if not network.is_connected_and_ready():
		_show_toast("Not connected to relay_server", Color(1.0, 0.70, 0.28))
		return
	var params: Dictionary = mesh_builder.get_selection_params()
	var pval: float = spatial_palette.get_parameter_value()
	match op:
		"extrude":
			params["amount"] = lerpf(0.05, 1.20, pval)
		"inset":
			params["thickness"] = lerpf(0.01, 0.35, pval)
			params["depth"] = 0.0
		"bevel":
			params["offset"] = lerpf(0.01, 0.25, pval)
			params["segments"] = 2
		"subdivide", "loop_cut":
			params["cuts"] = clampi(int(round(lerpf(1.0, 4.0, pval))), 1, 4)
			params["smoothness"] = 0.2
		"smooth":
			params["factor"] = lerpf(0.10, 1.00, pval)
			params["iterations"] = 2
	network.send_command(op, object_id, params)
	if _selection_mode != "object" and op in ["extrude", "delete", "bevel", "subdivide", "loop_cut", "inset"]:
		mesh_builder.clear_subobject_selection()
		if op == "delete":
			_refresh_selection_ui_state()


func _on_tool_applied(op: String, object_id: String, hit_point_local: Vector3, hit_normal_local: Vector3) -> void:
	if not network.is_connected_and_ready():
		_show_toast("Not connected to relay_server", Color(1.0, 0.70, 0.28))
		return

	var params: Dictionary = mesh_builder.get_selection_params()
	if hit_point_local != Vector3.ZERO or hit_normal_local != Vector3.UP:
		params["hit_point"] = [hit_point_local.x, hit_point_local.y, hit_point_local.z]
		params["hit_normal"] = [hit_normal_local.x, hit_normal_local.y, hit_normal_local.z]

	match op:
		"extrude":
			params["amount"] = spatial_palette.get_tool_mapped_amount()
		"inset":
			params["thickness"] = spatial_palette.get_tool_mapped_amount()
			params["depth"] = 0.0
		"bevel":
			params["offset"] = spatial_palette.get_tool_mapped_amount()
			params["segments"] = 2
		"subdivide", "loop_cut":
			params["cuts"] = int(spatial_palette.get_tool_mapped_amount())
			params["smoothness"] = 0.2
		"smooth":
			params["factor"] = spatial_palette.get_tool_mapped_amount()
			params["iterations"] = 2

	network.send_command(op, object_id, params)


func _apply_edit_subobject_modifiers(params: Dictionary) -> void:
	params["proportional"] = spatial_palette.is_proportional_enabled()
	params["proportional_radius"] = vr_rig.get_proportional_radius()
	if transform_gizmo != null:
		params["symmetry_x"] = transform_gizmo.symmetry_x
		params["symmetry_y"] = transform_gizmo.symmetry_y
		params["symmetry_z"] = transform_gizmo.symmetry_z


func _on_subobject_move_requested(object_id: String, delta_world_root: Vector3, record_undo: bool) -> void:
	if not network.is_connected_and_ready():
		return
	var params: Dictionary = mesh_builder.get_selection_params()
	params["delta_pos"] = [delta_world_root.x, delta_world_root.y, delta_world_root.z]
	params["space"] = "world"
	params["record_undo"] = record_undo
	_apply_edit_subobject_modifiers(params)
	network.send_command("move_elements", object_id, params)
	mesh_builder.offset_selected_faces_local(object_id, delta_world_root)


func _on_subobject_scale_requested(object_id: String, scale_factor: float, record_undo: bool) -> void:
	if not network.is_connected_and_ready():
		return
	var params: Dictionary = mesh_builder.get_selection_params()
	params["scale_factor"] = scale_factor
	params["record_undo"] = record_undo
	_apply_edit_subobject_modifiers(params)
	network.send_command("scale_elements", object_id, params)


func _get_active_subobject_transform_meta() -> Dictionary:
	if (_is_vr_mode or (vr_rig != null and vr_rig.is_active())) and vr_rig != null:
		return vr_rig.get_last_subobject_transform_meta()
	if desktop_ctrl != null:
		return desktop_ctrl.get_last_subobject_transform_meta()
	return {"space": "world"}


func _on_subobject_scale_vec_requested(object_id: String, scale_vec: Vector3, record_undo: bool) -> void:
	if not network.is_connected_and_ready():
		return
	var xmeta: Dictionary = _get_active_subobject_transform_meta()
	var params: Dictionary = mesh_builder.get_selection_params()
	params["scale_vec"] = [scale_vec.x, scale_vec.y, scale_vec.z]
	params["scale_factor"] = (scale_vec.x + scale_vec.y + scale_vec.z) / 3.0
	params["space"] = str(xmeta.get("space", "world"))
	if xmeta.has("basis_rot"):
		params["basis_rot"] = xmeta["basis_rot"]
	params["record_undo"] = record_undo
	_apply_edit_subobject_modifiers(params)
	network.send_command("scale_elements", object_id, params)


func _on_subobject_rotate_requested(object_id: String, delta_rot: Quaternion, record_undo: bool) -> void:
	if not network.is_connected_and_ready():
		return
	var xmeta: Dictionary = _get_active_subobject_transform_meta()
	var q: Quaternion = delta_rot.normalized()
	var params: Dictionary = mesh_builder.get_selection_params()
	params["delta_rot"] = [q.x, q.y, q.z, q.w]
	params["space"] = str(xmeta.get("space", "world"))
	params["record_undo"] = record_undo
	_apply_edit_subobject_modifiers(params)
	network.send_command("rotate_elements", object_id, params)


func _restore_locked_node_visual(object_id: String) -> void:
	var meta: Dictionary = mesh_builder.get_object_meta(object_id)
	var node: Node3D = mesh_builder.get_object_node(object_id)
	if node != null and not meta.is_empty():
		var p_a: Variant = meta.get("pos", null)
		if p_a is Array and (p_a as Array).size() == 3:
			node.position = Vector3(float(p_a[0]), float(p_a[1]), float(p_a[2]))
		var r_a: Variant = meta.get("rot", null)
		if r_a is Array and (r_a as Array).size() == 4:
			node.quaternion = Quaternion(float(r_a[0]), float(r_a[1]), float(r_a[2]), float(r_a[3])).normalized()
		var s_a: Variant = meta.get("scale", null)
		if s_a is Array and (s_a as Array).size() == 3:
			node.scale = Vector3(float(s_a[0]), float(s_a[1]), float(s_a[2]))


func _on_object_transform_committed(
	object_id: String,
	local_pos: Vector3,
	local_rot: Quaternion,
	local_scale: Vector3,
	record_undo: bool
) -> void:
	if mesh_builder.is_object_locked(object_id):
		_restore_locked_node_visual(object_id)
		if record_undo:
			_show_toast("'%s' is selection-locked" % object_id, Color(1.0, 0.56, 0.28))
		return
	if not network.is_connected_and_ready():
		return
	var q: Quaternion = local_rot.normalized()
	network.send_command("transform", object_id, {
		"pos": [local_pos.x, local_pos.y, local_pos.z],
		"rot": [q.x, q.y, q.z, q.w],
		"scale": [local_scale.x, local_scale.y, local_scale.z],
		"record_undo": record_undo,
	})


func _on_objects_transform_committed(transforms: Array, record_undo: bool) -> void:
	if not network.is_connected_and_ready() or transforms.is_empty():
		return
	var payload: Array = []
	for rec in transforms:
		if not (rec is Dictionary):
			continue
		var oid: String = str(rec.get("object_id", ""))
		if oid.is_empty():
			continue
		if mesh_builder.is_object_locked(oid):
			_restore_locked_node_visual(oid)
			continue
		var p: Vector3 = rec.get("pos", Vector3.ZERO) as Vector3
		var q: Quaternion = (rec.get("rot", Quaternion.IDENTITY) as Quaternion).normalized()
		var s: Vector3 = rec.get("scale", Vector3.ONE) as Vector3
		payload.append({
			"object_id": oid,
			"pos": [p.x, p.y, p.z],
			"rot": [q.x, q.y, q.z, q.w],
			"scale": [s.x, s.y, s.z],
		})
	if payload.is_empty():
		return
	network.send_command("transform_multi", str(payload[0]["object_id"]), {
		"transforms": payload,
		"record_undo": record_undo,
	})
	if vr_qol != null and spatial_timeline != null and vr_qol.should_emit_puppeteer_key(0.04, spatial_timeline.is_playing, spatial_timeline.auto_key):
		for p_item in payload:
			var p_oid: String = str(p_item.get("object_id", ""))
			if not p_oid.is_empty():
				network.send_command("insert_keyframe", p_oid, {"frame": spatial_timeline.frame_current, "record_undo": false})


func _on_material_changed(mat_params: Dictionary) -> void:
	if not network.is_connected_and_ready():
		return
	var oid: String = _get_target_object_id()
	if oid.is_empty():
		_show_toast("Select an object first to change its material", Color(1.0, 0.72, 0.28))
		return
	network.send_command("set_material", oid, mat_params)


func _get_target_object_id() -> String:
	if not _selected_object_id.is_empty():
		return _selected_object_id
	if _selection_explicitly_cleared:
		return ""
	var ids: PackedStringArray = mesh_builder.get_object_ids()
	return ids[0] if not ids.is_empty() else ""


func _get_view_pose_in_world_root() -> Dictionary:
	var cam_xform: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
	var local_xform: Transform3D = world_root.global_transform.affine_inverse() * cam_xform
	var q: Quaternion = local_xform.basis.orthonormalized().get_rotation_quaternion()
	var forward: Vector3 = (-local_xform.basis.z).normalized()
	return {
		"pos": local_xform.origin,
		"rot": q,
		"spawn": local_xform.origin + forward * 1.4,
	}


func _request_add_primitive(primitive_name: String) -> void:
	if not network.is_connected_and_ready():
		_show_toast("Not connected to relay_server (%s)" % _url_edit.text, Color(1.0, 0.70, 0.28))
		return
	_selection_explicitly_cleared = false
	var vp: Dictionary = _get_view_pose_in_world_root()
	var sp: Vector3 = vp["spawn"]
	sp.y = maxf(sp.y, 0.45)
	network.send_command("add_primitive", "", {
		"primitive": primitive_name,
		"pos": [sp.x, sp.y, sp.z],
		"size": 0.6,
	})


func _handle_quick_action(action_name: String) -> void:
	var oid: String = _get_target_object_id()
	var vp: Dictionary = _get_view_pose_in_world_root()
	var cam_pos: Vector3 = vp["pos"]
	var cam_rot: Quaternion = vp["rot"]
	var spawn_pt: Vector3 = vp["spawn"]

	match action_name:
		"undo", "redo":
			if uv_paint != null and uv_paint.active_mode == "texture_paint" and not uv_paint.target_object_id.is_empty():
				network.send_command("paint_undo" if action_name == "undo" else "paint_redo", uv_paint.target_object_id, {})
			else:
				network.send_command(action_name)
		"sync":
			network.send_command("sync_all")
		"toggle_wireframe":
			var mode_lbl: String = mesh_builder.cycle_shading_mode()
			spatial_palette.set_shading_button_label(mode_lbl)
			workspace_palette.set_active_shading_mode(mesh_builder.get_viewport_shading())
			_show_toast("Viewport Shading: %s" % mode_lbl, Color(0.36, 0.88, 1.0))
		"toggle_pin":
			spatial_palette.set_pinned(not spatial_palette.is_pinned, self)
			spatial_palette.visible = (_is_vr_mode or spatial_palette.is_pinned) and spatial_palette.is_menu_open
		"toggle_vr_mode":
			_request_toggle_vr_mode()
		"toggle_blender_gui":
			_request_toggle_blender_gui()
		"open_network", "repeat_last", "open_quick_favorites", "open_viewport_popovers", "open_f9":
			_handle_v2_action(action_name)
		"insert_keyframe", "play_pause", "toggle_timeline", "toggle_autokey", "toggle_onion":
			_handle_v2_action(action_name)
		"toggle_portal":
			if blender_portal.is_portal_open:
				blender_portal.close_portal()
				network.send_command("portal_stop")
				_show_toast("Closed Live Blender Window Portal", Color(0.68, 0.78, 0.88))
			elif _blender_host_is_background and local_stack != null and local_stack.has_blender_launch_config() and network.is_session_host:
				_show_toast("Blender is headless — hot-swapping to GUI for Live Portal [F7]...", Color(0.32, 0.92, 0.84))
				_request_toggle_blender_gui(1, true)
			else:
				_open_live_blender_portal_now()
		"clear_selection":
			if mesh_builder != null:
				mesh_builder.set_proportional_visual(false, 0.0)
			if vr_rig != null:
				vr_rig.hide_orb_select_visual()
			if _is_selected_object_armature() and (_in_edit_mode or _active_blender_ui_mode == "pose"):
				if armature_mgr != null:
					armature_mgr.clear_bone_selection(oid)
				if mesh_builder != null:
					mesh_builder.apply_local_bone_selection_visual(oid, "", "body")
				if not oid.is_empty() and network.is_connected_and_ready():
					network.send_command("select_bone", oid, {"clear": true})
				if transform_gizmo != null:
					transform_gizmo.visible = false
					transform_gizmo._sync_handle_colliders()
				_refresh_selection_ui_state()
				_show_toast("Cleared Bone selection [Alt+A]", Color(0.42, 0.90, 1.0))
			elif _in_edit_mode or _selection_mode != "object":
				mesh_builder.clear_subobject_selection()
				if not oid.is_empty() and network.is_connected_and_ready():
					network.send_command("select_all", oid, {"select": false, "action": "DESELECT", "selection_mode": _selection_mode})
					network.send_command("select_elements", oid, {"selection_mode": _selection_mode, "action": "clear"})
				if transform_gizmo != null:
					transform_gizmo.visible = false
					transform_gizmo._sync_handle_colliders()
				_refresh_selection_ui_state()
				_show_toast("Cleared %s selection [Alt+A]" % _selection_mode.capitalize(), Color(0.42, 0.90, 1.0))
			else:
				_selection_explicitly_cleared = true
				mesh_builder.clear_subobject_selection()
				_on_local_object_selected("")
				if transform_gizmo != null:
					transform_gizmo.visible = false
					transform_gizmo._sync_handle_colliders()
				if network.is_connected_and_ready():
					network.send_command("select_all", "", {"select": false, "action": "DESELECT", "selection_mode": "object"})
				_show_toast("Cleared Object selection [Alt+A]", Color(0.42, 0.90, 1.0))
		"extrude", "inset", "bevel", "loop_cut", "subdivide", "smooth", "delete":
			if oid.is_empty():
				_show_toast("Select an object first", Color(1.0, 0.72, 0.28))
				return
			var in_edit_act: bool = _in_edit_mode or _selection_mode != "object"
			if action_name == "delete" and not in_edit_act:
				vr_rig.cancel_active_grab()
			if in_edit_act and _get_active_subobject_selection_count(oid) == 0 and action_name != "loop_cut":
				_show_toast("Explicitly select at least 1 %s first" % _selection_mode, Color(1.0, 0.72, 0.28))
				return
			_execute_explicit_selection_op(action_name, oid)
		"select_edge_loop", "fill_face", "dissolve_elements", "merge_verts":
			if not oid.is_empty() and _get_active_subobject_selection_count(oid) > 0:
				network.send_command(action_name, oid, mesh_builder.get_selection_params())
				if action_name in ["dissolve_elements", "merge_verts"]:
					mesh_builder.clear_subobject_selection()
					_refresh_selection_ui_state()
			else:
				_show_toast("Explicitly select %s(s) first" % _selection_mode, Color(1.0, 0.72, 0.28))
		"add_bool_cyl":
			if not oid.is_empty():
				network.send_command("add_boolean_cutter", oid, {"primitive": "cylinder", "operation": "DIFFERENCE"})
		"voxel_remesh":
			if not oid.is_empty():
				network.send_command("voxel_remesh", oid, {"voxel_size": 0.06})
		"reset_pose":
			var arm_rp: String = mesh_builder.get_bound_armature_id(oid) if mesh_builder != null else oid
			network.send_command("reset_pose", arm_rp)
		"add_shape_key":
			if not oid.is_empty():
				network.send_command("add_shape_key", oid, {"name": "Expression_%02d" % (randi() % 90 + 10), "value": 1.0})
		"solo_object":
			if not oid.is_empty():
				network.send_command("solo_object", oid)
		"unhide_all":
			if (_in_edit_mode or _selection_mode != "object") and not oid.is_empty():
				network.send_command("unhide_elements", oid, {"selection_mode": _selection_mode})
			else:
				network.send_command("set_visibility", "", {"unhide_all": true})
		"save_blend":
			network.send_command("save_blend", "")
		"export_glb":
			network.send_command("export_glb", "")
		"duplicate":
			if oid.is_empty():
				_show_toast("Select an object first", Color(1.0, 0.72, 0.28))
				return
			if _in_edit_mode or _selection_mode != "object":
				if _get_active_subobject_selection_count(oid) == 0:
					_show_toast("Select at least 1 %s to duplicate" % _selection_mode, Color(1.0, 0.72, 0.28))
					return
				var dup_p: Dictionary = mesh_builder.get_selection_params()
				dup_p["nudge_normal"] = true
				network.send_command("duplicate_elements", oid, dup_p)
				mesh_builder.clear_subobject_selection()
				_refresh_selection_ui_state()
			else:
				network.send_command("duplicate", oid, {"selection_mode": "object"})
		"shade_smooth", "shade_flat":
			if not oid.is_empty():
				network.send_command(action_name, oid, mesh_builder.get_selection_params())
			else:
				_show_toast("Select an object first", Color(1.0, 0.72, 0.28))
		"mirror_x", "subsurf", "parent_to_armature":
			if not oid.is_empty():
				network.send_command(action_name, oid)
			else:
				_show_toast("Select an object first", Color(1.0, 0.72, 0.28))
		"place_camera":
			network.send_command("place_camera", "", {
				"name": "RenderCamera",
				"pos": [cam_pos.x, cam_pos.y, cam_pos.z],
				"rot": [cam_rot.x, cam_rot.y, cam_rot.z, cam_rot.w],
				"lens": 35.0,
			})
		"add_point_light":
			network.send_command("add_light", "", {
				"light_type": "POINT",
				"pos": [spawn_pt.x, maxf(spawn_pt.y, 1.2), spawn_pt.z],
				"energy": 140.0,
			})
		"add_area_light":
			network.send_command("add_light", "", {
				"light_type": "AREA",
				"pos": [spawn_pt.x, maxf(spawn_pt.y + 0.4, 1.8), spawn_pt.z],
				"rot": [cam_rot.x, cam_rot.y, cam_rot.z, cam_rot.w],
				"energy": 200.0,
				"size": 1.2,
			})
		"add_sun_light":
			network.send_command("add_light", "", {
				"light_type": "SUN",
				"pos": [0.0, 3.5, 0.0],
				"energy": 3.5,
			})
		"add_armature":
			network.send_command("add_armature", "", {
				"name": "AvatarRig",
				"pos": [spawn_pt.x, 0.0, spawn_pt.z],
				"height": 1.72,
			})
		"render_still", "render_eevee", "render_cycles":
			var eng: String = "CYCLES" if action_name == "render_cycles" else "EEVEE"
			_show_toast("Rendering %s still in Blender..." % eng, Color(0.45, 0.88, 1.0))
			spatial_palette.set_status_text("Rendering %s still..." % eng)
			if render_lookdev != null:
				var r_cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
				render_lookdev.show_rendering_placeholder(r_cam_xf, eng)
			network.send_command("render_still", "", {
				"engine": eng,
				"width": 640,
				"height": 360,
				"cam_pos": [cam_pos.x, cam_pos.y, cam_pos.z],
				"cam_rot": [cam_rot.x, cam_rot.y, cam_rot.z, cam_rot.w],
			})
		"snap_to_camera":
			_handle_v2_action("snap_to_camera")
		_:
			push_warning("[SpatialBlend] Unknown quick action: '%s'" % action_name)
			_show_toast("Unknown action: %s" % action_name, Color(1.0, 0.56, 0.32))


# ---------------------------------------------------------------------------
# Network Callbacks
# ---------------------------------------------------------------------------

func _refresh_local_stack_ui(deps: Dictionary) -> void:
	_get_session_hud()._refresh_local_stack_ui(deps)

func _request_toggle_blender_gui(target_gui_override: int = -1, open_portal_after: bool = false) -> void:
	_get_session_hud()._request_toggle_blender_gui(target_gui_override, open_portal_after)

func _open_live_blender_portal_now() -> void:
	var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
	blender_portal.open_in_front_of(cam_xf)
	network.send_command("portal_start", "", {"fps": 10.0, "max_width": 1280})
	_show_toast("Opening Live Blender Window Portal beside you in VR...", Color(0.32, 0.92, 0.84))

func _is_client_only_build() -> bool:
	return _get_session_hud()._is_client_only_build()

func _get_role_mode() -> int:
	return _get_session_hud()._get_role_mode()

func _is_cloud_host_role() -> bool:
	return _get_session_hud()._is_cloud_host_role()

func _is_host_role_selected() -> bool:
	return _get_session_hud()._is_host_role_selected()

func _get_share_relay_url() -> String:
	return _get_session_hud()._get_share_relay_url()

func _get_share_invite_text() -> String:
	return _get_session_hud()._get_share_invite_text()

func _get_security_status_text() -> String:
	return _get_session_hud()._get_security_status_text()

func _parse_and_apply_invite_text(raw_text: String) -> bool:
	return _get_session_hud()._parse_and_apply_invite_text(raw_text)

func _refresh_connection_role_ui() -> void:
	_get_session_hud()._refresh_connection_role_ui()

func _sync_network_panel_ui() -> void:
	_get_session_hud()._sync_network_panel_ui()

func _build_logged_in_users_snapshot() -> Array[Dictionary]:
	return _get_session_hud()._build_logged_in_users_snapshot()

func _set_self_voice_muted(muted: bool) -> void:
	_get_session_hud()._set_self_voice_muted(muted)

func _set_peer_ui_hidden(peer_id: String, hidden: bool) -> void:
	_get_session_hud()._set_peer_ui_hidden(peer_id, hidden)

func _set_peer_voice_muted(peer_id: String, muted: bool) -> void:
	_get_session_hud()._set_peer_voice_muted(peer_id, muted)

func _apply_desktop_voice_btn_style(btn: Button, active_green: bool, danger_red: bool = false) -> void:
	_get_session_hud()._apply_desktop_voice_btn_style(btn, active_green, danger_red)

func _refresh_logged_in_users_ui(force: bool = false) -> void:
	_get_session_hud()._refresh_logged_in_users_ui(force)

func _on_desktop_user_ui_toggled(on: bool, target_pid: String) -> void:
	_get_session_hud()._on_desktop_user_ui_toggled(on, target_pid)

func _on_desktop_user_mute_toggled(on: bool, target_pid: String) -> void:
	_get_session_hud()._on_desktop_user_mute_toggled(on, target_pid)

func _on_desktop_user_kick_pressed(target_pid: String, btn: Button) -> void:
	_get_session_hud()._on_desktop_user_kick_pressed(target_pid, btn)

func _on_kick_peer_requested(target_pid: String) -> void:
	_get_session_hud()._on_kick_peer_requested(target_pid)

func set_local_avatar_scale(new_scale: float) -> void:
	_get_session_hud().set_local_avatar_scale(new_scale)

func _on_presence_received(presence: Dictionary) -> void:
	_get_session_hud()._on_presence_received(presence)

func _on_start_local_studio_pressed() -> void:
	_get_session_hud()._on_start_local_studio_pressed()

func _should_reconnect_to_target(target_url: String, target_room: String, want_host: bool) -> bool:
	return _get_session_hud()._should_reconnect_to_target(target_url, target_room, want_host)

func _on_connect_button_pressed() -> void:
	_get_session_hud()._on_connect_button_pressed()

func _on_connection_state_changed(label: String) -> void:
	_get_session_hud()._on_connection_state_changed(label)

func _on_connected_to_relay(welcome: Dictionary) -> void:
	_get_session_hud()._on_connected_to_relay(welcome)

func _on_disconnected_from_relay(reason: String) -> void:
	if vr_rig != null:
		vr_rig.cancel_active_interaction(false)
	if desktop_ctrl != null:
		desktop_ctrl.cancel_active_modal()
	if _modal_banner != null:
		_modal_banner.visible = false
		_modal_banner.text = ""
	_set_status_strip_idle()
	_get_session_hud()._on_disconnected_from_relay(reason)

func _on_kicked_from_session(reason: String) -> void:
	_get_session_hud()._on_kicked_from_session(reason)

func _on_peer_joined(peer_info: Dictionary) -> void:
	_get_session_hud()._on_peer_joined(peer_info)

func _on_peer_left(left_id: String, _host_connected: bool) -> void:
	_get_session_hud()._on_peer_left(left_id, _host_connected)


func _on_mesh_packet_received(packet: PackedByteArray) -> void:
	var oid: String = mesh_builder.apply_binary_mesh(packet)
	if not oid.is_empty() and _selected_object_id.is_empty() and not _selection_explicitly_cleared:
		_on_local_object_selected(oid)
	else:
		_refresh_selection_ui_state()


func _on_lease_updated(object_id: String, owner_id: String, owner_name: String, owner_color: String, _expires_at: float) -> void:
	mesh_builder.set_lease_visual(object_id, owner_id, owner_name, owner_color, network.peer_id)


func _on_lease_denied(object_id: String, owner_name: String) -> void:
	_show_toast("'%s' is currently being edited by %s" % [object_id, owner_name], Color(1.0, 0.52, 0.32))


func _on_cmd_ack(ack: Dictionary) -> void:
	var ok: bool = bool(ack.get("ok", false))
	var op_name: String = str(ack.get("op", ""))
	if op_name == "prepare_gui_handoff":
		_get_session_hud()._on_prepare_gui_handoff_ack(ack)
		return
	var msg: String = str(ack.get("message", ""))
	var ack_sender: String = str(ack.get("sender_id", ""))
	var is_local_sender: bool = ack_sender.is_empty() or ack_sender == network.peer_id
	if not ok:
		if is_local_sender and not msg.is_empty():
			_show_toast(msg, Color(1.0, 0.44, 0.36))
	elif str(ack.get("sender_id", "")) == network.peer_id and not msg.is_empty():
		if op_name == "parent_to_armature":
			var bound_arm_id: String = str(ack.get("object_id", ""))
			if not bound_arm_id.is_empty() and bound_arm_id != _selected_object_id:
				_on_local_object_selected(bound_arm_id, false)
			if workspace_palette != null:
				workspace_palette.set_has_bound_armature(true)
				workspace_palette.set_enter_pose_prompt(false)
			_handle_v2_action("mode:pose")
			_show_toast("%s — Pose Mode active!" % msg, Color(0.28, 0.96, 0.78))
		elif op_name in ["set_pose_bone_transform", "move_bone_joint", "set_transforms", "sculpt_stroke", "paint_stroke"]:
			pass
		else:
			_show_toast(msg, Color(0.64, 0.90, 1.0))


func _on_render_result(result: Dictionary) -> void:
	var png_b64: String = str(result.get("png_base64", ""))
	var saved_path: String = str(result.get("path", ""))
	var sid: String = str(result.get("sender_id", ""))
	var is_local_origin: bool = sid.is_empty() or network.peer_id.is_empty() or sid == network.peer_id
	if is_local_origin:
		spatial_palette.display_render_preview(png_b64, saved_path)
		spatial_palette.set_status_text("Render complete!")
	if render_lookdev != null:
		var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		if (not is_local_origin) and peer_presence.has_peer(sid):
			cam_xf = peer_presence.get_peer_camera_world_transform(sid)
		var eff_owner: String = sid if not sid.is_empty() else network.peer_id
		render_lookdev.display_base64_preview(png_b64, saved_path, cam_xf, eff_owner)
	if is_local_origin and render_lookdev == null:
		_show_toast("Render ready: %s" % saved_path.get_file(), Color(0.28, 0.96, 0.68))


func _on_peer_frustum_clicked(target_peer_id: String) -> void:
	if not peer_presence.has_peer(target_peer_id):
		return
	var peer_xform: Transform3D = peer_presence.get_peer_camera_world_transform(target_peer_id)
	var pname: String = peer_presence.get_peer_name(target_peer_id)
	if _is_vr_mode:
		vr_rig.align_rig_to_camera_transform(peer_xform)
	else:
		desktop_ctrl.snap_to_world_transform(peer_xform)
	_show_toast("Snapped view to %s" % pname, Color(0.45, 0.88, 1.0))


func _publish_local_presence(force: bool = false) -> void:
	if not network.is_connected_and_ready():
		return
	if _is_vr_mode and vr_rig != null:
		var rig_scale: float = vr_rig.get_avatar_scale()
		if absf(rig_scale - _local_avatar_scale) > 0.02:
			_local_avatar_scale = rig_scale
			if _desktop_avatar_scale_lbl != null:
				_desktop_avatar_scale_lbl.text = "Avatar Scale: %.2fx" % rig_scale
			if _desktop_avatar_scale_slider != null:
				_desktop_avatar_scale_slider.set_value_no_signal(rig_scale)
	var snap: Dictionary = (
		vr_rig.get_presence_snapshot(world_root)
		if _is_vr_mode
		else desktop_ctrl.get_presence_snapshot(world_root)
	)
	network.send_presence(
		"VR" if _is_vr_mode else "DESKTOP",
		"%s:%s" % [_selection_mode.substr(0, 3), _active_tool],
		snap["cam_pos"],
		snap["cam_rot"],
		float(snap["fov"]),
		float(snap["aspect"]),
		snap["cursor_pos"],
		snap["ray_origin"],
		snap["ray_dir"],
		bool(snap["cursor_active"]),
		force,
		_local_avatar_scale,
		snap.get("primary_pointer", {}),
		snap.get("secondary_pointer", {})
	)


func _update_stats_readout() -> void:
	if _stats_label == null:
		return
	var st: Dictionary = mesh_builder.get_stats()
	_stats_label.text = "%s • %d obj • %d tris • %d FPS" % [
		_selection_mode.to_upper(),
		int(st["objects"]),
		int(st["triangles"]),
		Engine.get_frames_per_second(),
	]


func _show_toast(message: String, color: Color) -> void:
	_status_toast_gen += 1
	var toast_gen: int = _status_toast_gen
	if workspace_palette != null and not message.is_empty():
		workspace_palette.set_status_text(message)
	if spatial_env != null and _is_vr_mode:
		spatial_env.show_vr_toast(message, color)
	if _toast_box == null:
		return
	var panel := PanelContainer.new()
	panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var style := StyleBoxFlat.new()
	style.bg_color = Color(0.06, 0.08, 0.13, 0.90)
	style.border_color = color
	style.border_width_left = 4
	style.set_corner_radius_all(6)
	style.content_margin_left = 10
	style.content_margin_right = 10
	style.content_margin_top = 6
	style.content_margin_bottom = 6
	panel.add_theme_stylebox_override(&"panel", style)

	var lbl := Label.new()
	lbl.text = message
	lbl.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	lbl.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	lbl.add_theme_font_size_override(&"font_size", 12)
	lbl.add_theme_color_override(&"font_color", Color(0.92, 0.96, 1.0))
	panel.add_child(lbl)

	_toast_box.add_child(panel)
	if _toast_box.get_child_count() > 5:
		_toast_box.get_child(0).queue_free()

	var tween: Tween = create_tween()
	tween.tween_interval(3.4)
	tween.tween_property(panel, "modulate:a", 0.0, 0.45)
	tween.tween_callback(func() -> void:
		if is_instance_valid(panel):
			panel.queue_free()
		if _status_toast_gen == toast_gen and (vr_rig == null or not vr_rig.is_single_shot_modal_active()) and (desktop_ctrl == null or desktop_ctrl._modal_mode.is_empty()):
			_set_status_strip_idle()
	)


func _apply_local_viewport_option(popover: String, key: String, val: Variant) -> void:
	var cam: Camera3D = desktop_ctrl.camera if (not _is_vr_mode and desktop_ctrl != null) else (vr_rig.xr_camera if vr_rig != null else null)
	match key:
		"lens", "focal_length":
			if cam != null:
				var fl: float = clampf(float(val), 10.0, 250.0)
				cam.fov = clampf(rad_to_deg(2.0 * atan(18.0 / fl)), 10.0, 120.0)
		"clip_start":
			if cam != null:
				cam.near = clampf(float(val), 0.001, 10.0)
		"clip_end":
			if cam != null:
				cam.far = clampf(float(val), 10.0, 10000.0)
		"show_gizmo":
			if transform_gizmo != null:
				transform_gizmo.visible = bool(val)
		"show_floor", "show_grid":
			if spatial_env != null and spatial_env.has_method(&"set_grid_visible"):
				spatial_env.call(&"set_grid_visible", bool(val))
		"xray", "show_xray":
			if mesh_builder != null and mesh_builder.has_method(&"set_xray_enabled"):
				mesh_builder.call(&"set_xray_enabled", bool(val))
		"wireframe":
			if mesh_builder != null and mesh_builder.has_method(&"set_wireframe_overlay"):
				mesh_builder.call(&"set_wireframe_overlay", bool(val))
		"shading_type":
			_show_toast("Viewport Shading (%s): %s" % [popover, str(val)], Color(0.45, 0.85, 1.0))
