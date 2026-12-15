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
		print("[SpatialBlend] OpenXR active — booted in VR mode (F9 toggles VR <-> Desktop)")
		if has_handoff:
			_show_toast("OpenXR VR active — preserved live Blender session (F9 toggles Desktop)", Color(0.26, 0.92, 0.72))
		else:
			_show_toast("OpenXR VR active — F9 toggles Desktop mode • Y/B toggles Hand Menu", Color(0.26, 0.92, 0.72))
	else:
		_set_vr_mode(false, false, false)
		print("[SpatialBlend] No OpenXR headset detected — booted in Desktop mode (F9 toggles VR <-> Desktop)")
		if has_handoff and bool(_handoff_state.get("requested_vr", false)):
			var rt_label: String = _detect_active_openxr_runtime_label(true)
			_show_toast("OpenXR failed on launch (active runtime: %s) — verify headset/runtime and press F9 to retry" % rt_label, Color(1.0, 0.62, 0.25))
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
	if iface == null or _xr_signals_connected:
		return
	if iface.has_signal(&"session_begun") and not iface.is_connected(&"session_begun", _on_xr_session_begun):
		iface.connect(&"session_begun", _on_xr_session_begun)
	if iface.has_signal(&"session_stopping") and not iface.is_connected(&"session_stopping", _on_xr_session_stopping):
		iface.connect(&"session_stopping", _on_xr_session_stopping)
	_xr_signals_connected = true


func _on_xr_session_begun() -> void:
	print("[SpatialBlend] OpenXR session begun")
	_xr_runtime_detected = true
	_refresh_vr_recovery_button()


func _on_xr_session_stopping() -> void:
	print("[SpatialBlend] OpenXR session stopping")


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
		_mode_badge.text = "Flat [F9]"
		st.bg_color = Color(0.16, 0.24, 0.36, 0.95)
		st.border_color = Color(0.34, 0.78, 1.0, 0.90)
		st.set_border_width_all(1)
	else:
		_mode_badge.text = "VR Ready [F9]" if _xr_runtime_detected else "VR [F9]"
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
		if kev.pressed and not kev.echo and (kev.keycode == KEY_F8 or kev.physical_keycode == KEY_F8) and not kev.shift_pressed and not kev.ctrl_pressed and not kev.alt_pressed:
			_toggle_vr_mode()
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
					_show_toast("OpenXR runtime unavailable (active: %s) — verify headset/runtime and press F9" % rt_label, Color(1.0, 0.65, 0.25))
				_is_vr_mode = false
				_apply_desktop_active_state()
				return

		_connect_xr_interface_signals(_xr_interface)
		var prev_cam: Transform3D = desktop_ctrl.get_camera_world_transform()
		XRServer.primary_interface = _xr_interface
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
			_show_toast("Switched to OpenXR VR mode [F9]", Color(0.26, 0.92, 0.72))
	else:
		var prev_vr_cam: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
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
			_show_toast("Switched to Desktop Mode (press F9 to return to VR)", Color(0.36, 0.84, 1.0))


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
	bar_style.content_margin_left = 8
	bar_style.content_margin_right = 8
	top_bar.add_theme_stylebox_override(&"panel", bar_style)
	_hud_layer.add_child(top_bar)

	var hbox := HBoxContainer.new()
	hbox.name = "DesktopTopHBox"
	hbox.add_theme_constant_override(&"separation", 2)
	top_bar.add_child(hbox)

	var _style_top_btn := func(b: Button) -> void:
		b.add_theme_font_size_override(&"font_size", 11)
		var bs_n := StyleBoxFlat.new()
		bs_n.bg_color = Color(0.14, 0.17, 0.24, 0.92)
		bs_n.border_color = Color(0.28, 0.36, 0.50, 0.75)
		bs_n.set_border_width_all(1)
		bs_n.set_corner_radius_all(5)
		bs_n.content_margin_left = 4
		bs_n.content_margin_right = 4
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
	_mode_badge.text = "VR [F9]"
	_mode_badge.tooltip_text = "Initialize OpenXR & Enter VR Mode (F9 or Ctrl+Shift+V)"
	_style_top_btn.call(_mode_badge)
	_mode_badge.pressed.connect(_request_toggle_vr_mode)
	hbox.add_child(_mode_badge)
	_refresh_vr_recovery_button()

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
	_local_gui_check.button_pressed = true
	_local_gui_check.tooltip_text = "Keep Desktop Blender open alongside SpatialBlend for live bidirectional edits."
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
	hint.text = "F9: VR <-> Desktop • F12: Render Still • 1-4: Obj/Vert/Edge/Face • VR Y/B: Hand Menu"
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
	network.connection_state_changed.connect(_on_connection_state_changed)
	network.connected_to_relay.connect(_on_connected_to_relay)
	network.disconnected_from_relay.connect(_on_disconnected_from_relay)
	network.kicked_from_session.connect(_on_kicked_from_session)
	network.auth_failed.connect(func(reason: String) -> void:
		if _connect_btn != null:
			_connect_btn.text = "Connect"
		if _is_vr_mode and network_panel != null:
			_sync_network_panel_ui()
			if not network_panel.is_panel_visible():
				network_panel.toggle_visible(vr_rig.get_camera_world_transform())
		else:
			if _connect_card != null:
				_connect_card.visible = true
			if _network_config_btn != null:
				_network_config_btn.set_pressed_no_signal(true)
			if _password_edit != null:
				_password_edit.grab_focus()
		_show_toast("Auth failed: %s — enter the host password and click Connect" % reason, Color(1.0, 0.42, 0.36))
	)
	network.peer_joined.connect(_on_peer_joined)
	network.peer_left.connect(_on_peer_left)
	if local_stack != null:
		local_stack.dependencies_updated.connect(_refresh_local_stack_ui)
		local_stack.stack_status_changed.connect(func(st_txt: String, running: bool) -> void:
			_refresh_connection_role_ui()
			_show_toast(st_txt, Color(0.28, 0.94, 0.68) if running else Color(0.85, 0.72, 0.35))
		)
	network.presence_received.connect(_on_presence_received)
	network.voice_packet_received.connect(func(pkt: PackedByteArray) -> void:
		if voice_chat != null:
			voice_chat.receive_voice_packet(pkt)
	)
	if voice_chat != null:
		voice_chat.voice_frame_ready.connect(network.send_binary)
		voice_chat.speaking_state_changed.connect(func(_pid: String, _spk: bool) -> void:
			_refresh_logged_in_users_ui(false)
		)
	network.scene_state_received.connect(_on_v2_scene_state_received)
	network.mesh_packet_received.connect(_on_mesh_packet_received)
	network.topology_packet_received.connect(_on_topology_packet_received)
	network.texture_packet_received.connect(_on_texture_packet_received)
	network.sbtx_meta_received.connect(func(meta: Dictionary) -> void:
		uv_paint.register_sbtx_meta(meta)
		if render_lookdev != null and str(meta.get("kind", "")) == "render_result":
			render_lookdev.set_pending_render_owner(str(meta.get("sender_id", "")))
	)
	network.uv_layout_received.connect(func(layout: Dictionary) -> void:
		var sid: String = str(layout.get("sender_id", ""))
		if not sid.is_empty() and not network.peer_id.is_empty() and sid != network.peer_id:
			if window_mgr == null or not window_mgr.is_panel_visible("uv_editor"):
				return
		uv_editor.apply_uv_layout(layout)
	)
	network.physics_progress_received.connect(properties_panel.update_physics_progress)
	network.catalog_result_received.connect(properties_panel.set_catalog_items)
	network.render_progress_received.connect(render_lookdev.apply_render_progress)
	network.world_state_received.connect(render_lookdev.apply_world_state)
	network.compositor_state_received.connect(render_lookdev.apply_compositor_state)
	network.file_saved_received.connect(func(info: Dictionary) -> void:
		file_menu.notify_file_saved(info)
		_show_toast("Saved: %s" % str(info.get("filename", "")), Color(0.28, 0.96, 0.68))
	)
	network.file_exported_received.connect(func(info: Dictionary) -> void:
		_show_toast("Exported %s: %s" % [str(info.get("format", "")).to_upper(), str(info.get("filename", ""))], Color(0.32, 0.92, 1.0))
	)
	network.node_tree_state_received.connect(func(st: Dictionary) -> void:
		var sid: String = str(st.get("sender_id", ""))
		if not sid.is_empty() and not network.peer_id.is_empty() and sid != network.peer_id and not node_graph.visible:
			return
		var anchor: Vector3 = _get_selected_anchor_world()
		node_graph.apply_node_tree_state(st, anchor)
	)
	network.timeline_state_received.connect(func(st: Dictionary) -> void:
		spatial_timeline.apply_timeline_state(st)
	)
	network.fcurve_state_received.connect(func(st: Dictionary) -> void:
		spatial_timeline.apply_fcurve_state(st)
	)
	network.nla_state_received.connect(func(st: Dictionary) -> void:
		spatial_timeline.apply_nla_state(st)
	)
	network.driver_state_received.connect(func(st: Dictionary) -> void:
		spatial_timeline.apply_driver_state(st)
	)
	network.vse_state_received.connect(func(st: Dictionary) -> void:
		if vse_panel != null:
			vse_panel.apply_vse_state(st)
	)
	network.clip_tracking_state_received.connect(func(st: Dictionary) -> void:
		if motion_track_panel != null:
			motion_track_panel.apply_clip_tracking_state(st)
	)
	network.spreadsheet_state_received.connect(func(st: Dictionary) -> void:
		if spreadsheet_panel != null:
			spreadsheet_panel.apply_spreadsheet_state(st)
	)
	network.image_state_received.connect(func(st: Dictionary) -> void:
		if image_editor_panel != null:
			image_editor_panel.apply_image_state(st)
	)
	network.asset_browser_state_received.connect(func(st: Dictionary) -> void:
		if asset_browser_panel != null:
			asset_browser_panel.apply_asset_browser_state(st)
	)
	network.prefs_state_received.connect(func(st: Dictionary) -> void:
		if preferences_panel != null:
			preferences_panel.apply_prefs_state(st)
	)
	network.info_log_state_received.connect(func(st: Dictionary) -> void:
		if preferences_panel != null:
			preferences_panel.apply_info_log(st)
	)
	network.text_blocks_state_received.connect(func(st: Dictionary) -> void:
		if preferences_panel != null:
			preferences_panel.apply_text_blocks(st)
	)
	network.f3_search_result_received.connect(func(st: Dictionary) -> void:
		if f3_search_panel != null:
			f3_search_panel.apply_f3_results(st)
	)
	network.properties_context_state_received.connect(func(st: Dictionary) -> void:
		if properties_panel != null:
			properties_panel.apply_properties_context_state(st)
	)
	network.viewport_popover_state_received.connect(func(st: Dictionary) -> void:
		if viewport_popovers_panel != null:
			viewport_popovers_panel.apply_popover_state(st)
	)
	network.viewport_sidebar_state_received.connect(func(st: Dictionary) -> void:
		if viewport_sidebar_panel != null:
			viewport_sidebar_panel.apply_sidebar_state(st)
	)
	network.editor_inspector_state_received.connect(func(st: Dictionary) -> void:
		if editor_inspector_panel != null:
			editor_inspector_panel.apply_editor_inspector_state(st)
	)
	network.last_op_schema_state_received.connect(func(st: Dictionary) -> void:
		if adjust_last_op_panel != null:
			adjust_last_op_panel.apply_last_op_schema(st)
	)
	network.outliner_data_received.connect(func(st: Dictionary) -> void:
		if outliner_panel != null and outliner_panel.has_method(&"apply_outliner_data"):
			outliner_panel.call(&"apply_outliner_data", st)
	)
	network.vse_preview_received.connect(func(st: Dictionary) -> void:
		if vse_panel != null and vse_panel.has_method(&"apply_vse_preview"):
			vse_panel.call(&"apply_vse_preview", st)
	)
	network.clip_preview_received.connect(func(st: Dictionary) -> void:
		if motion_track_panel != null and motion_track_panel.has_method(&"apply_clip_preview"):
			motion_track_panel.call(&"apply_clip_preview", st)
	)
	network.fmodifier_state_received.connect(func(st: Dictionary) -> void:
		if spatial_timeline != null and spatial_timeline.has_method(&"apply_fmodifier_state"):
			spatial_timeline.call(&"apply_fmodifier_state", st)
		if editor_inspector_panel != null and editor_inspector_panel.has_method(&"apply_editor_inspector_state"):
			editor_inspector_panel.call(&"apply_editor_inspector_state", st)
	)
	network.freestyle_state_received.connect(func(st: Dictionary) -> void:
		if properties_panel != null and properties_panel.has_method(&"apply_freestyle_state"):
			properties_panel.call(&"apply_freestyle_state", st)
	)
	network.compositor_preview_received.connect(func(st: Dictionary) -> void:
		if image_editor_panel != null and image_editor_panel.has_method(&"apply_image_state"):
			image_editor_panel.call(&"apply_image_state", st)
	)
	network.node_catalog_received.connect(func(st: Dictionary) -> void:
		if node_graph != null and node_graph.has_method(&"apply_node_catalog"):
			node_graph.call(&"apply_node_catalog", st)
	)
	network.onion_skin_received.connect(func(st: Dictionary) -> void:
		spatial_timeline.apply_onion_skin_state(st, mesh_builder)
	)
	network.motion_path_received.connect(func(st: Dictionary) -> void:
		spatial_timeline.apply_motion_path_state(st, world_root)
	)
	network.camera_preview_received.connect(func(prev: Dictionary) -> void:
		var cam_xf: Transform3D = world_root.global_transform * mesh_builder.get_camera_world_transform_by_name(str(prev.get("camera_id", "")))
		spatial_env.update_camera_viewfinder(prev, cam_xf)
	)
	network.file_list_received.connect(func(listing: Dictionary) -> void:
		var sid: String = str(listing.get("sender_id", ""))
		if not sid.is_empty() and not network.peer_id.is_empty() and sid != network.peer_id:
			return
		file_menu.refresh_file_list(listing)
	)
	network.reference_image_received.connect(func(ref_d: Dictionary) -> void:
		var sid: String = str(ref_d.get("sender_id", ""))
		var is_local_ref: bool = sid.is_empty() or network.peer_id.is_empty() or sid == network.peer_id
		var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		if (not is_local_ref) and peer_presence.has_peer(sid):
			cam_xf = peer_presence.get_peer_camera_world_transform(sid)
		var fwd: Vector3 = -cam_xf.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		var b_xf := Transform3D(Basis.IDENTITY, cam_xf.origin + fwd * 1.15)
		spatial_env.spawn_reference_board(ref_d, b_xf, sid)
		if is_local_ref:
			_show_toast("Pinned Reference Board: %s" % str(ref_d.get("name", "")), Color(0.32, 0.94, 0.80))
	)
	network.lease_updated.connect(_on_lease_updated)
	network.lease_denied.connect(_on_lease_denied)
	network.cmd_ack_received.connect(_on_cmd_ack)
	network.render_result_received.connect(_on_render_result)
	network.edge_loop_result_received.connect(func(res: Dictionary) -> void:
		mesh_builder.apply_edge_loop_result(str(res.get("object_id", "")), res.get("edges", []))
		_refresh_selection_ui_state()
	)
	network.portal_frame_received.connect(blender_portal.apply_sbvp_frame)
	network.error_received.connect(func(code: String, msg: String) -> void:
		_show_toast("Relay Error [%s]: %s" % [code, msg], Color(1.0, 0.42, 0.42))
	)

	mesh_builder.scene_metadata_updated.connect(func(outliner: Array, mods_rna: Array, skeys: Array) -> void:
		spatial_palette.refresh_dynamic_panels(outliner, mods_rna, skeys, _selected_object_id)
		if properties_panel != null:
			var scene_names: Array[String] = []
			for oi in outliner:
				if oi is Dictionary:
					var onm: String = str((oi as Dictionary).get("id", "")).strip_edges()
					if not onm.is_empty():
						scene_names.append(onm)
			properties_panel.set_scene_object_names(scene_names)
		_refresh_selection_ui_state()
	)

	blender_portal.portal_input_event.connect(func(action: String, u: float, v: float, button: String, wheel_delta: int) -> void:
		network.send_command("portal_input", "", {"action": action, "u": u, "v": v, "button": button, "wheel_delta": wheel_delta})
	)

	spatial_palette.selection_mode_selected.connect(_set_selection_mode)
	spatial_palette.tool_selected.connect(_set_active_tool)
	spatial_palette.primitive_requested.connect(_request_add_primitive)
	spatial_palette.action_requested.connect(_handle_quick_action)
	spatial_palette.material_changed.connect(_on_material_changed)
	spatial_palette.hand_swap_requested.connect(_on_hand_swap_requested)
	spatial_palette.proportional_toggled.connect(func(on: bool) -> void:
		_show_toast("Proportional Editing: %s (Thumbstick Y resizes sphere)" % ("ON" if on else "OFF"), Color(0.32, 0.88, 1.0))
	)
	spatial_palette.modifier_added.connect(func(mtype: String) -> void:
		var oid: String = _get_target_object_id()
		if not oid.is_empty():
			network.send_command("add_modifier", oid, {"mod_type": mtype})
	)
	spatial_palette.modifier_action_requested.connect(func(act: String, mname: String) -> void:
		var oid: String = _get_target_object_id()
		if oid.is_empty():
			return
		match act:
			"toggle":
				network.send_command("toggle_modifier", oid, {"modifier_name": mname})
			"apply":
				network.send_command("apply_modifier", oid, {"modifier_name": mname})
			"remove":
				network.send_command("remove_modifier", oid, {"modifier_name": mname})
			"up", "down":
				network.send_command("move_modifier", oid, {"modifier_name": mname, "direction": act})
	)
	spatial_palette.rna_prop_changed.connect(func(mname: String, prop: String, value: Variant) -> void:
		var oid: String = _get_target_object_id()
		if not oid.is_empty():
			network.send_command("set_rna_prop", oid, {"target": "modifier", "modifier_name": mname, "prop": prop, "value": value})
	)
	spatial_palette.outliner_select_requested.connect(func(oname: String) -> void:
		_on_local_object_selected(oname)
		_show_toast("Selected '%s'" % oname, Color(0.45, 0.88, 1.0))
	)
	spatial_palette.outliner_visibility_requested.connect(func(oname: String) -> void:
		network.send_command("set_visibility", oname)
	)
	spatial_palette.shape_key_changed.connect(func(kname: String, val: float) -> void:
		var oid: String = _get_target_object_id()
		if not oid.is_empty():
			network.send_command("set_shape_key", oid, {"name": kname, "value": val})
	)
	spatial_palette.parameter_changed.connect(func(val: float) -> void:
		_param_slider.set_value_no_signal(val)
		_refresh_param_hud_label()
	)

	vr_rig.object_selected.connect(func(oid: String) -> void: _on_local_object_selected(oid, false))
	vr_rig.object_multi_selected.connect(func(oid: String, additive: bool) -> void: _on_local_object_selected(oid, additive))
	vr_rig.selection_mode_cycle_requested.connect(_cycle_selection_mode)
	vr_rig.subobject_picked.connect(_on_subobject_picked)
	vr_rig.tool_applied.connect(_on_tool_applied)
	vr_rig.object_transform_committed.connect(_on_object_transform_committed)
	vr_rig.objects_transform_committed.connect(_on_objects_transform_committed)
	vr_rig.subobject_move_requested.connect(_on_subobject_move_requested)
	vr_rig.subobject_scale_requested.connect(_on_subobject_scale_requested)
	vr_rig.subobject_scale_vec_requested.connect(_on_subobject_scale_vec_requested)
	vr_rig.subobject_rotate_requested.connect(_on_subobject_rotate_requested)
	vr_rig.curve_stroke_committed.connect(func(pts: Array, rad: float) -> void:
		network.send_command("add_curve_stroke", "", {"points": pts, "radius": rad, "mirror_x": spatial_palette.is_symmetry_x_enabled()})
	)
	vr_rig.sculpt_stroke_requested.connect(func(oid: String, brush: String, pts: Array, norms: Array, rad: float, strength: float, sym_x: bool, inv: bool, rec: bool) -> void:
		var sx: bool = sym_x or (transform_gizmo != null and transform_gizmo.symmetry_x)
		var sy: bool = transform_gizmo != null and transform_gizmo.symmetry_y
		var sz: bool = transform_gizmo != null and transform_gizmo.symmetry_z
		if brush == "face_set":
			if not pts.is_empty():
				network.send_command("sculpt_face_set_op", oid, {
					"action": "paint_brush",
					"center": pts[pts.size() - 1],
					"radius": rad,
					"symmetry_x": sx,
					"record_undo": rec,
				})
			return
		network.send_command("sculpt_stroke", oid, {
			"brush": brush,
			"points": pts,
			"normals": norms,
			"radius": rad,
			"strength": strength,
			"dyntopo": _sculpt_dyntopo_enabled,
			"symmetry_x": sx,
			"symmetry_y": sy,
			"symmetry_z": sz,
			"invert": inv,
			"record_undo": rec,
		})
	)
	vr_rig.bone_pose_requested.connect(func(arm: String, bone: String, dq: Quaternion, kf: bool) -> void:
		var q: Quaternion = dq.normalized()
		network.send_command("set_pose_bone_transform", arm, {"bone_name": bone, "delta_rot": [q.x, q.y, q.z, q.w], "space": "world", "insert_keyframe": kf})
	)
	vr_rig.bone_pose_transform_requested.connect(func(arm: String, bone: String, dp: Vector3, dq: Quaternion, ds: Vector3, kf: bool, rec: bool) -> void:
		var p: Dictionary = {"bone_name": bone, "space": "world", "insert_keyframe": kf, "record_undo": rec}
		if dp.length_squared() > 1e-8:
			p["delta_pos"] = [dp.x, dp.y, dp.z]
		var q: Quaternion = dq.normalized()
		if absf(q.get_angle()) > 1e-5:
			p["delta_rot"] = [q.x, q.y, q.z, q.w]
		if ds.distance_to(Vector3.ONE) > 1e-4:
			p["delta_scale"] = [ds.x, ds.y, ds.z]
			p["scale_space"] = "local" if (transform_gizmo != null and transform_gizmo.orientation in ["local", "normal"]) else "world"
		network.send_command("set_pose_bone_transform", arm, p)
	)
	vr_rig.bone_selected.connect(_on_bone_selected)
	vr_rig.bone_joint_moved.connect(func(arm: String, bone: String, part: String, d_wr: Vector3, rec: bool) -> void:
		network.send_command("move_bone_joint", arm, {
			"bone_name": bone,
			"part": part,
			"delta_pos": [d_wr.x, d_wr.y, d_wr.z],
			"record_undo": rec,
		})
	)
	vr_rig.extrude_pull_committed.connect(func(eoid: String, amount: float) -> void:
		var ep: Dictionary = mesh_builder.get_selection_params()
		ep["amount"] = clampf(amount, -5.0, 5.0)
		network.send_command("extrude", eoid, ep)
	)
	vr_rig.proportional_radius_changed.connect(func(r: float) -> void:
		spatial_palette.set_status_text("Proportional Radius: %.2fm" % r)
	)
	vr_rig.object_lease_requested.connect(network.acquire_lease)
	vr_rig.object_lease_released.connect(network.release_lease)
	vr_rig.peer_frustum_clicked.connect(_on_peer_frustum_clicked)
	vr_rig.quick_action_requested.connect(_handle_quick_action)

	desktop_ctrl.set_armature_manager(armature_mgr)
	desktop_ctrl.set_transform_gizmo(transform_gizmo)
	desktop_ctrl.object_selected.connect(func(oid: String) -> void: _on_local_object_selected(oid, false))
	desktop_ctrl.object_multi_selected.connect(func(oid: String, additive: bool) -> void: _on_local_object_selected(oid, additive))
	desktop_ctrl.bone_selected.connect(_on_bone_selected)
	desktop_ctrl.bone_joint_moved.connect(func(arm: String, bone: String, part: String, d_wr: Vector3, rec: bool) -> void:
		network.send_command("move_bone_joint", arm, {
			"bone_name": bone,
			"part": part,
			"delta_pos": [d_wr.x, d_wr.y, d_wr.z],
			"record_undo": rec,
		})
	)
	desktop_ctrl.bone_pose_transform_requested.connect(func(arm: String, bone: String, dp: Vector3, dq: Quaternion, ds: Vector3, kf: bool, rec: bool) -> void:
		var p: Dictionary = {"bone_name": bone, "space": "world", "insert_keyframe": kf, "record_undo": rec}
		if dp.length_squared() > 1e-8:
			p["delta_pos"] = [dp.x, dp.y, dp.z]
		var q: Quaternion = dq.normalized()
		if absf(q.get_angle()) > 1e-5:
			p["delta_rot"] = [q.x, q.y, q.z, q.w]
		if ds.distance_to(Vector3.ONE) > 1e-4:
			p["delta_scale"] = [ds.x, ds.y, ds.z]
			p["scale_space"] = "local" if desktop_ctrl.is_pose_scale_local() else "world"
		network.send_command("set_pose_bone_transform", arm, p)
	)
	desktop_ctrl.subobject_picked.connect(_on_subobject_picked)
	desktop_ctrl.tool_applied.connect(_on_tool_applied)
	desktop_ctrl.object_transform_committed.connect(_on_object_transform_committed)
	desktop_ctrl.objects_transform_committed.connect(_on_objects_transform_committed)
	desktop_ctrl.subobject_move_requested.connect(_on_subobject_move_requested)
	desktop_ctrl.subobject_rotate_requested.connect(_on_subobject_rotate_requested)
	desktop_ctrl.subobject_scale_vec_requested.connect(_on_subobject_scale_vec_requested)
	desktop_ctrl.object_lease_requested.connect(network.acquire_lease)
	desktop_ctrl.object_lease_released.connect(network.release_lease)
	desktop_ctrl.peer_frustum_clicked.connect(_on_peer_frustum_clicked)
	desktop_ctrl.tool_selected_from_pie.connect(_set_active_tool)
	desktop_ctrl.primitive_requested.connect(_request_add_primitive)
	desktop_ctrl.quick_action_requested.connect(_handle_v2_action)
	desktop_ctrl.lasso_select_requested.connect(func(polygon: Array, action: String, cam_data: Dictionary) -> void:
		if _selected_object_id.is_empty() or not network.is_connected_and_ready():
			return
		var payload: Dictionary = cam_data.duplicate()
		payload["polygon"] = polygon
		payload["action"] = action
		payload["selection_mode"] = _selection_mode if _in_edit_mode else "vertex"
		network.send_command("select_lasso", _selected_object_id, payload)
	)
	desktop_ctrl.camera_view_exited.connect(func() -> void:
		if mesh_builder != null:
			mesh_builder.set_camera_proxy_hidden("", false)
	)
	desktop_ctrl.modal_hint_changed.connect(func(txt: String) -> void:
		_modal_banner.text = txt
		_modal_banner.visible = not txt.is_empty()
	)

	# Wire SpatialBlend v2 Phase 1-4 Panels, Input Router, Gizmo, Nodes, Timeline & Armature!
	_wire_v2_signals()


func _wire_v2_signals() -> void:
	if vr_rig.input_router != null:
		var ir: VRInputRouter = vr_rig.input_router
		ir.palette_toggle_requested.connect(func() -> void:
			var p := window_mgr.get_panel("workspace_palette")
			if p != null:
				window_mgr.set_panel_visible("workspace_palette", not window_mgr.is_panel_visible("workspace_palette"))
		)
		ir.clear_selection_requested.connect(func() -> void:
			_handle_quick_action("clear_selection")
		)
		ir.deep_options_opened.connect(func(anchor: Transform3D) -> void:
			var cam_p: Vector3 = vr_rig.xr_camera.global_position if vr_rig.xr_camera != null else Vector3.ZERO
			workspace_palette.toggle_f9_window(anchor, cam_p)
		)
		ir.scope_toggle_requested.connect(_toggle_isolate_scope)
		ir.undo_requested.connect(func() -> void:
			if uv_paint != null and uv_paint.active_mode == "texture_paint":
				return
			_handle_quick_action("undo")
		)
		ir.redo_requested.connect(func() -> void:
			if uv_paint != null and uv_paint.active_mode == "texture_paint":
				return
			_handle_quick_action("redo")
		)
		ir.radius_adjusted.connect(vr_rig.adjust_active_radius)
		ir.panel_summon_requested.connect(func(ctrl: XRController3D) -> void:
			var summoned: String = window_mgr.summon_panel_along_ray(ctrl)
			if not summoned.is_empty():
				_show_toast("Summoned panel '%s'" % summoned, Color(0.32, 0.92, 1.0))
		)
		ir.context_radial_requested.connect(func(anchor: Transform3D) -> void:
			var kind: String = _resolve_active_radial_context_kind()
			var cam_p: Vector3 = vr_rig.xr_camera.global_position if vr_rig.xr_camera != null else Vector3.ZERO
			workspace_palette.open_context_radial(anchor, kind, cam_p)
		)
		ir.secondary_radial_requested.connect(func(anchor: Transform3D) -> void:
			var base_kind: String = _resolve_active_radial_context_kind()
			var sec_map: Dictionary = {
				"edit": "edit_secondary",
				"sculpt": "sculpt_secondary",
				"weight_paint": "weight_secondary",
				"pose": "pose_secondary",
				"armature_pose": "pose_secondary",
				"gp3": "gp3_secondary",
			}
			var sec_kind: String = str(sec_map.get(base_kind, "object_secondary"))
			var cam_p: Vector3 = vr_rig.xr_camera.global_position if vr_rig.xr_camera != null else Vector3.ZERO
			workspace_palette.open_context_radial(anchor, sec_kind, cam_p)
		)
		ir.repeat_last_requested.connect(func() -> void:
			_handle_quick_action("repeat_last")
		)
		ir.quick_favorites_requested.connect(func() -> void:
			_handle_quick_action("open_quick_favorites")
		)
		ir.cursor_snap_requested.connect(func(aim_orig: Vector3, aim_dir: Vector3) -> void:
			var hit_p: Vector3 = aim_orig + aim_dir.normalized() * 1.2
			var hit_d: Dictionary = mesh_builder.raycast_meshes(aim_orig, aim_dir, 25.0)
			if not hit_d.is_empty() and hit_d.has("position"):
				hit_p = hit_d["position"] as Vector3
			set_meta(&"cursor_3d_pos", hit_p)
			network.send_command("scene_object_ext", "", {"action": "set_cursor", "location": [hit_p.x, -hit_p.z, hit_p.y]})
			_show_toast("3D Cursor snapped to (%.2f, %.2f, %.2f)" % [hit_p.x, hit_p.y, hit_p.z], Color(1.0, 0.72, 0.35))
		)
		ir.dom_stick_clicked.connect(func() -> void:
			if transform_gizmo != null and transform_gizmo.has_method(&"cycle_axis_constraint"):
				transform_gizmo.call(&"cycle_axis_constraint")
			else:
				_handle_quick_action("open_viewport_popovers")
		)
		ir.modal_step_delta.connect(func(step_d: int) -> void:
			set_meta(&"modal_step_count", maxi(1, int(get_meta(&"modal_step_count", 1)) + step_d))
		)
		ir.context_radial_flicked.connect(func(open_xf: Transform3D, rel_xf: Transform3D, stick_peak: Vector2) -> void:
			var kind: String = _resolve_active_radial_context_kind()
			var cam_p: Vector3 = vr_rig.xr_camera.global_position if vr_rig.xr_camera != null else Vector3.ZERO
			workspace_palette.resolve_eyes_free_flick(open_xf, rel_xf, kind, cam_p, stick_peak)
		)
		ir.context_radial_closed.connect(workspace_palette.close_context_radial)
		ir.shading_radial_requested.connect(func(anchor: Transform3D) -> void:
			var cam_p: Vector3 = vr_rig.xr_camera.global_position if vr_rig.xr_camera != null else Vector3.ZERO
			workspace_palette.open_context_radial(anchor, "shading", cam_p)
		)
		ir.shading_radial_flicked.connect(func(open_xf: Transform3D, rel_xf: Transform3D, stick_peak: Vector2) -> void:
			var cam_p: Vector3 = vr_rig.xr_camera.global_position if vr_rig.xr_camera != null else Vector3.ZERO
			workspace_palette.resolve_eyes_free_flick(open_xf, rel_xf, "shading", cam_p, stick_peak)
		)
		ir.shading_radial_closed.connect(workspace_palette.close_context_radial)
		workspace_palette.context_radial_flick_confirmed.connect(func(_act_id: String) -> void:
			if vr_rig.input_router != null:
				vr_rig.input_router.trigger_haptic(true, 280.0, 0.42, 0.024)
			_play_ui_tick_sound(1180.0)
		)
		workspace_palette.radial_slice_hovered.connect(func(sidx: int) -> void:
			if sidx >= 0:
				if vr_rig.input_router != null:
					vr_rig.input_router.trigger_haptic(true, 220.0, 0.28, 0.018)
				_play_ui_tick_sound(980.0)
		)
		workspace_palette.button_hovered.connect(func() -> void:
			if vr_rig.input_router != null:
				vr_rig.input_router.trigger_haptic(true, 180.0, 0.16, 0.012)
			_play_ui_tick_sound(740.0)
		)
		workspace_palette.dock_slider_changed.connect(_on_dock_slider_changed)
		workspace_palette.settings_changed.connect(_on_palette_setting_changed)
		ir.bone_snap_cycle_requested.connect(func() -> void:
			var res: Dictionary = armature_mgr.toggle_lock_bone_snap()
			if not res.is_empty():
				var st: String = "LOCKED" if bool(res.get("locked", false)) else "UNLOCKED"
				_show_toast("Bone Snap %s -> %s" % [st, str(res.get("bone", ""))], Color(0.24, 1.0, 0.56))
		)
		ir.two_hand_scale_crossed_one_to_one.connect(func() -> void:
			_show_toast("World Scale: 1:1 (Haptic Tick)", Color(0.32, 0.96, 0.78))
		)

	vr_rig.clone_pull_requested.connect(func(oid: String, linked: bool, lpos: Vector3) -> void:
		if _in_edit_mode or _selection_mode != "object":
			var dp: Dictionary = mesh_builder.get_selection_params()
			dp["nudge_normal"] = true
			network.send_command("duplicate_elements", oid, dp)
			mesh_builder.clear_subobject_selection()
		else:
			network.send_command("clone_pull", oid, {"linked": linked, "pos": [lpos.x, lpos.y, lpos.z]})
	)
	vr_rig.drag_sphere_select_requested.connect(func(oid: String, smode: String, center_wr: Vector3, rad_wr: float, select_action: String) -> void:
		network.send_command("select_elements", oid, {
			"selection_mode": smode,
			"sphere_center": [center_wr.x, center_wr.y, center_wr.z],
			"sphere_radius": rad_wr,
			"action": select_action,
		})
	)
	vr_rig.gp3_stroke_committed.connect(func(pts: Array, pressures: Array, rad: float) -> void:
		var gp_payload: Dictionary = {
			"points": pts,
			"pressures": pressures,
			"radius": rad,
			"color": [_gp3_color.r, _gp3_color.g, _gp3_color.b, _gp3_color.a],
		}
		if vr_qol != null and vr_qol.gp3_loop_record and spatial_timeline != null:
			gp_payload["frame"] = spatial_timeline.frame_current
		network.send_command("add_gp3_stroke", "", gp_payload)
	)
	vr_rig.stamp_duplicate_requested.connect(func(oid: String) -> void:
		if not oid.is_empty():
			network.send_command("duplicate", oid, {})
			_show_toast("Stamped Copy of '%s' (Mid-Grab)" % oid, Color(0.28, 0.96, 0.72))
	)
	vr_rig.single_shot_modal_committed.connect(func(op_name: String, oid: String, amount: float) -> void:
		if oid.is_empty() or not network.is_connected_and_ready():
			return
		var params: Dictionary = mesh_builder.get_selection_params()
		match op_name:
			"extrude":
				params["amount"] = amount
			"inset":
				params["thickness"] = absf(amount)
				params["depth"] = 0.0
			"bevel":
				params["offset"] = absf(amount)
				params["segments"] = 2
		network.send_command(op_name, oid, params)
		_show_toast("Committed %s (%.2fm) — returned to %s" % [op_name.capitalize(), amount, _active_tool], Color(0.32, 0.96, 0.78))
	)
	vr_rig.single_shot_modal_cancelled.connect(func(op_name: String) -> void:
		_show_toast("Cancelled %s — returned to %s" % [op_name.capitalize(), _active_tool], Color(0.84, 0.88, 0.94))
	)
	vr_rig.tool_auto_restored.connect(func(tname: String) -> void:
		_set_active_tool(tname)
	)

	workspace_palette.workspace_selected.connect(func(ws: String) -> void:
		var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		window_mgr.apply_workspace_layout(ws, cam_xf)
		_sync_desktop_workspace_label(ws)
		_show_toast("Workspace: %s" % ws, Color(0.38, 0.88, 1.0))
	)
	workspace_palette.tool_selected.connect(_set_active_tool)
	workspace_palette.action_requested.connect(_handle_v2_action)
	workspace_palette.primitive_requested.connect(_request_add_primitive)
	workspace_palette.swatch_requested.connect(func(sw: String) -> void:
		var oid: String = _get_target_object_id()
		if not oid.is_empty():
			network.send_command("apply_swatch", oid, {"swatch": sw})
	)
	workspace_palette.redock_requested.connect(func() -> void:
		window_mgr.redock_panel_to_hand("workspace_palette")
	)
	workspace_palette.hand_swap_requested.connect(_on_hand_swap_requested)
	workspace_palette.f9_parameter_adjusted.connect(func(pname: String, val: float) -> void:
		if not _pinned_shape_key_obj.is_empty() and not _pinned_shape_key_name.is_empty() and pname == "value":
			network.send_command("shapekey_set_value", _pinned_shape_key_obj, {"name": _pinned_shape_key_name, "value": clampf(val, 0.0, 1.0)})
		else:
			network.send_command("adjust_last_op", "", {pname: val})
	)
	workspace_palette.context_radial_action.connect(func(act_id: String) -> void:
		# Single-Shot Modal Auto-Return for Extrude / Inset / Bevel from ContextRadialMenu in VR!
		if _is_vr_mode and (act_id in ["extrude", "inset", "bevel"]) and (_active_tool in ["select", "orb_select"]):
			var target_oid: String = _get_target_object_id()
			var has_sel: bool = (not target_oid.is_empty()) and (_selection_mode == "object" or _get_active_subobject_selection_count(target_oid) > 0)
			if has_sel:
				vr_rig.begin_single_shot_modal(act_id, _active_tool)
				_show_toast("%s Modal: Drag hand • Trigger=Confirm • B/SupTrig=Cancel" % act_id.capitalize(), Color(0.32, 0.94, 1.0))
				return
		_handle_v2_action(act_id)
	)

	file_menu.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		network.send_command(op, oid, params)
	)
	file_menu.keyboard_requested.connect(func(purpose: String, prompt: String, init_t: String) -> void:
		var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		virtual_keyboard.open_for(purpose, prompt, init_t, cam_xf)
	)

	network_panel.host_mode_changed.connect(func(mode_idx: int) -> void:
		if _role_option != null:
			_role_option.select(clampi(mode_idx, 0, 2))
		_refresh_connection_role_ui()
	)
	network_panel.role_changed.connect(func(is_host: bool) -> void:
		if network_panel.host_mode_changed.get_connections().is_empty() and _role_option != null:
			_role_option.select(0 if is_host else 2)
			_refresh_connection_role_ui()
	)
	network_panel.local_only_toggled.connect(func(on: bool) -> void:
		if _local_only_check != null:
			_local_only_check.button_pressed = on
		_refresh_connection_role_ui()
	)
	network_panel.url_changed.connect(func(u: String) -> void:
		if _url_edit != null:
			_url_edit.text = u
		_refresh_connection_role_ui()
	)
	network_panel.room_changed.connect(func(rm: String) -> void:
		if _room_edit != null:
			_room_edit.text = rm
	)
	network_panel.display_name_changed.connect(func(dn: String) -> void:
		if _name_edit != null:
			_name_edit.text = dn
		_refresh_logged_in_users_ui(false)
	)
	network_panel.password_changed.connect(func(pw: String) -> void:
		if _password_edit != null:
			_password_edit.text = pw
	)
	network_panel.generate_password_requested.connect(func() -> void:
		var new_pw: String = LocalStackManager.generate_random_password()
		if _password_edit != null:
			_password_edit.text = new_pw
		DisplayServer.clipboard_set(new_pw)
		_sync_network_panel_ui()
		_show_toast("Generated random host password & copied to clipboard!", Color(0.28, 0.94, 0.68))
	)
	network_panel.copy_password_requested.connect(func() -> void:
		var ptxt: String = _password_edit.text.strip_edges() if _password_edit != null else ""
		if ptxt.is_empty():
			_show_toast("No password set — click Generate first", Color(1.0, 0.72, 0.25))
		else:
			DisplayServer.clipboard_set(ptxt)
			_show_toast("Copied host password to clipboard", Color(0.36, 0.88, 1.0))
	)
	network_panel.copy_share_url_requested.connect(func() -> void:
		var copied_txt: String = _get_share_invite_text() if _is_cloud_host_role() else _get_share_relay_url()
		DisplayServer.clipboard_set(copied_txt)
		_show_toast("Copied to clipboard: %s" % copied_txt, Color(0.28, 0.94, 0.68))
	)
	network_panel.tls_encrypt_toggled.connect(func(on: bool) -> void:
		if _tls_encrypt_check != null:
			_tls_encrypt_check.button_pressed = on
		_refresh_connection_role_ui()
	)
	network_panel.tls_self_signed_toggled.connect(func(on: bool) -> void:
		if _tls_self_signed_check != null:
			_tls_self_signed_check.button_pressed = on
		_refresh_connection_role_ui()
	)
	network_panel.paste_invite_requested.connect(func() -> void:
		var raw_clip: String = DisplayServer.clipboard_get()
		if _parse_and_apply_invite_text(raw_clip):
			_show_toast("Invite loaded from clipboard — click Connect!", Color(0.28, 0.94, 0.68))
		else:
			_show_toast("Clipboard has no Relay URL or invite text", Color(1.0, 0.72, 0.25))
	)
	network_panel.start_stop_host_requested.connect(_on_start_local_studio_pressed)
	network_panel.connect_toggle_requested.connect(_on_connect_button_pressed)
	network_panel.vr_mode_toggle_requested.connect(_request_toggle_vr_mode)
	network_panel.keyboard_requested.connect(func(purpose: String, prompt: String, init_t: String) -> void:
		var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		virtual_keyboard.open_for(purpose, prompt, init_t, cam_xf)
	)
	network_panel.self_mute_toggled.connect(_set_self_voice_muted)
	network_panel.peer_ui_hidden_toggled.connect(_set_peer_ui_hidden)
	network_panel.peer_voice_mute_toggled.connect(_set_peer_voice_muted)
	network_panel.avatar_scale_changed.connect(set_local_avatar_scale)
	network_panel.kick_peer_requested.connect(_on_kick_peer_requested)

	outliner_panel.object_selected.connect(_on_local_object_selected)
	outliner_panel.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		network.send_command(op, oid, params)
	)
	outliner_panel.rename_requested.connect(func(oid: String) -> void:
		_rename_target_id = oid
		var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		virtual_keyboard.open_for("rename", "Rename '%s':" % oid, oid, cam_xf)
	)
	outliner_panel.parent_selected_requested.connect(func(parent_oid: String) -> void:
		var sel_ids: Array[String] = mesh_builder.get_selected_object_ids()
		var count: int = 0
		for sid in sel_ids:
			if sid != parent_oid:
				network.send_command("parent_object", sid, {"parent_id": parent_oid})
				count += 1
		if count == 0:
			_show_toast("Multi-select child object(s) + parent first, then click Parent", Color(1.0, 0.78, 0.28))
	)

	properties_panel.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		if op == "add_boolean_cutter":
			if oid.is_empty():
				_show_toast("Boolean Cutter requires a selected target Mesh object first", Color(1.0, 0.72, 0.28))
				return
			if _in_edit_mode:
				_show_toast("Switch to Object Mode before adding a live Boolean Cutter", Color(1.0, 0.72, 0.28))
				return
			network.send_command(op, oid, params)
			_show_toast("Added Boolean Cutter on '%s' — grab the crimson cylinder to carve live!" % oid, Color(0.32, 0.96, 0.78))
			return
		network.send_command(op, oid, params)
	)
	properties_panel.drag_to_slot_bound.connect(func(owner_id: String, mname: String, dropped_id: String) -> void:
		_show_toast("Bound '%s' -> %s.%s" % [dropped_id, owner_id, mname], Color(0.24, 1.0, 0.72))
	)
	properties_panel.shape_key_pinned_to_puppet.connect(func(oid: String, kname: String) -> void:
		if _pinned_shape_key_obj == oid and _pinned_shape_key_name == kname:
			_pinned_shape_key_obj = ""
			_pinned_shape_key_name = ""
			if vr_rig.input_router != null:
				vr_rig.input_router.set_puppet_param_override("")
			_show_toast("Unpinned Shape Key '%s' from Radial Puppet" % kname, Color(0.84, 0.88, 0.94))
			return
		_pinned_shape_key_obj = oid
		_pinned_shape_key_name = kname
		workspace_palette.set_last_op_meta("shapekey:" + kname, "value", 0.5, 0.0, 1.0)
		if vr_rig.input_router != null:
			vr_rig.input_router.set_puppet_param_override("shapekey")
		_show_toast("Pinned Shape Key '%s' to Y/B Hold Radial Puppet! (Click again to unpin)" % kname, Color(0.32, 0.96, 0.84))
	)
	properties_panel.weight_group_selected.connect(func(oid: String, gname: String) -> void:
		uv_paint.set_weight_group(gname)
		topo_overlay.set_weight_overlay_enabled(true)
		network.send_command("weight_set_active_group", oid, {"group_name": gname})
		_show_toast("Weight Group '%s' active on '%s'" % [gname, oid], Color(0.28, 0.92, 1.0))
	)
	properties_panel.weight_mode_selected.connect(func(wmode: String) -> void:
		uv_paint.weight_mode = wmode
		_sync_context_dock_ui()
		_show_toast("Weight Paint Mode: %s" % wmode, Color(1.0, 0.72, 0.24))
	)
	properties_panel.active_color_changed.connect(func(col: Color) -> void:
		_gp3_color = col
		vr_rig.set_gp3_color(col)
		uv_paint.brush_color = col
	)
	properties_panel.gp3_width_changed.connect(func(rad: float) -> void:
		_gp3_radius = rad
		vr_rig.set_gp3_radius(rad)
	)

	uv_editor.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		var merged: Dictionary = params.duplicate()
		if op == "uv_mark_seam" and bool(merged.get("use_active_selection", false)):
			merged.erase("use_active_selection")
			var sel_p: Dictionary = mesh_builder.get_selection_params()
			for sk in sel_p.keys():
				merged[sk] = sel_p[sk]
		network.send_command(op, oid, merged)
	)
	uv_editor.paint_blend_mode_selected.connect(func(bmode: String) -> void:
		uv_paint.paint_blend_mode = bmode
		_show_toast("3D Paint Brush: %s" % bmode.to_upper(), Color(0.32, 0.96, 0.84))
	)
	uv_editor.paint_flood_fill_requested.connect(func() -> void:
		uv_paint.trigger_flood_fill()
	)
	uv_paint.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		network.send_command(op, oid, params)
	)
	uv_paint.target_auto_selected.connect(func(oid: String) -> void:
		if not oid.is_empty():
			_on_local_object_selected(oid, false)
	)
	uv_paint.texture_updated.connect(func(_oid: String, tex: ImageTexture) -> void:
		uv_editor.set_canvas_texture(tex)
	)
	render_lookdev.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		network.send_command(op, oid, params)
	)
	render_lookdev.status_toast.connect(_show_toast)
	render_lookdev.keyboard_requested.connect(func(purpose: String, prompt: String, init_t: String) -> void:
		var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		virtual_keyboard.open_for(purpose, prompt, init_t, cam_xf)
	)
	workspace_palette.keyboard_requested.connect(func(purpose: String, prompt: String, init_t: String) -> void:
		var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
		virtual_keyboard.open_for(purpose, prompt, init_t, cam_xf)
	)
	if camera_monitor != null:
		camera_monitor.render_requested.connect(func(cam_name: String) -> void:
			var r_cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
			if render_lookdev != null:
				render_lookdev.show_rendering_placeholder(r_cam_xf, "BLENDER_EEVEE")
			var rparams: Dictionary = {"engine": "BLENDER_EEVEE", "width": 1280, "height": 720, "samples": 24}
			if not cam_name.is_empty():
				rparams["camera_name"] = cam_name
			network.send_command("render_still", cam_name, rparams)
			_show_toast("Rendering Blender camera '%s'..." % (cam_name if not cam_name.is_empty() else "Active"), Color(0.28, 0.96, 0.72))
		)
		camera_monitor.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
			network.send_command(op, oid, params)
		)
		camera_monitor.snap_view_requested.connect(func(cam_name: String) -> void:
			if cam_name.is_empty():
				return
			var cam_local_xf: Transform3D = mesh_builder.get_camera_live_local_transform(cam_name)
			var cam_world_xf: Transform3D = world_root.global_transform * cam_local_xf
			if _is_vr_mode and vr_rig != null:
				vr_rig.align_rig_to_camera_transform(cam_world_xf)
			elif desktop_ctrl != null and desktop_ctrl.has_method("snap_to_camera"):
				desktop_ctrl.snap_to_camera(cam_world_xf, mesh_builder.get_camera_lens_mm(cam_name))
			mesh_builder.set_camera_proxy_hidden(cam_name, true)
			_show_toast("Camera View: %s [Numpad 0]" % cam_name, Color(0.36, 0.90, 1.0))
		)
	# Shape Key RadialPuppet scrubbing is routed once via workspace_palette.f9_parameter_adjusted.

	virtual_keyboard.submitted.connect(_on_virtual_keyboard_submitted)

	node_graph.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		network.send_command(op, oid, params)
	)
	node_graph.graph_visibility_changed.connect(func(vis: bool) -> void:
		workspace_palette.set_nodes_view_active(vis)
		if node_sidebar != null and not vis:
			node_sidebar.set_sidebar_visible(false)
	)
	node_graph.tree_state_applied.connect(func(st: Dictionary, active_nd: String) -> void:
		if node_sidebar != null:
			node_sidebar.sync_tree_state(st, active_nd)
			if not node_graph.is_packed:
				node_sidebar.dock_beside_graph(node_graph)
				node_sidebar.set_sidebar_visible(true)
			else:
				node_sidebar.set_sidebar_visible(false)
	)
	node_graph.node_selected.connect(func(nm: String) -> void:
		if node_sidebar != null:
			node_sidebar.set_selected_node(nm)
	)
	node_graph.sidebar_toggle_requested.connect(func() -> void:
		if node_sidebar != null:
			node_sidebar.dock_beside_graph(node_graph)
			node_sidebar.toggle_sidebar_visible()
	)
	if node_sidebar != null:
		node_sidebar.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
			network.send_command(op, oid, params)
		)
		node_sidebar.node_picked_from_sidebar.connect(func(nm: String) -> void:
			node_graph.select_node(nm)
		)
		node_sidebar.add_node_browser_requested.connect(func() -> void:
			node_graph.open_add_node_browser(node_graph.global_position + Vector3(0.0, 0.05, 0.10))
		)
		node_sidebar.pack_toggle_requested.connect(func() -> void:
			node_graph.toggle_pack()
		)
		node_sidebar.hide_graph_requested.connect(func() -> void:
			node_graph.set_graph_visible(false)
		)
		node_sidebar.wire_colors_toggled.connect(func(on: bool) -> void:
			node_graph.set_wire_colors_enabled(on)
		)
	if vse_panel != null:
		vse_panel.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
			network.send_command(op, oid, params)
		)
	if motion_track_panel != null:
		motion_track_panel.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
			network.send_command(op, oid, params)
		)
	for ext_p in [spreadsheet_panel, image_editor_panel, asset_browser_panel, preferences_panel, f3_search_panel, viewport_popovers_panel, viewport_sidebar_panel, adjust_last_op_panel, editor_inspector_panel]:
		if ext_p != null:
			ext_p.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
				network.send_command(op, oid if not oid.is_empty() else _selected_object_id, params)
			)
	if viewport_popovers_panel != null and viewport_popovers_panel.has_signal(&"local_viewport_option_changed"):
		viewport_popovers_panel.connect(&"local_viewport_option_changed", func(popover: String, key: String, val: Variant) -> void:
			_apply_local_viewport_option(popover, key, val)
		)
	if viewport_sidebar_panel != null and viewport_sidebar_panel.has_signal(&"local_view_setting_changed"):
		viewport_sidebar_panel.connect(&"local_view_setting_changed", func(key: String, val: Variant) -> void:
			_apply_local_viewport_option("sidebar_view", key, val)
		)
	spatial_timeline.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		var eff_oid: String = oid if not oid.is_empty() else _get_target_object_id()
		if op in ["insert_keyframe", "delete_keyframe", "set_keyframe_interpolation"] and eff_oid.is_empty():
			_show_toast("Select an object or pose bone first to edit Keyframes", Color(1.0, 0.72, 0.28))
			return
		network.send_command(op, eff_oid, params)
	)
	armature_mgr.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		network.send_command(op, oid, params)
	)
	transform_gizmo.angle_snap_tick.connect(func(deg: float) -> void:
		if vr_rig.input_router != null:
			vr_rig.input_router.trigger_haptic(true, 220.0, 0.35, 0.02)
		_show_toast("Angle Snap: %.0f°" % deg, Color(0.42, 0.90, 1.0))
	)


func _on_v2_scene_state_received(state: Dictionary) -> void:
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
	var oid: String = topo_overlay.apply_sbtp_packet(packet, mesh_builder.get_object_node(_selected_object_id))
	if not oid.is_empty():
		topo_overlay.set_active_target(oid, mesh_builder.get_object_node(oid))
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
	var oid: String = _get_target_object_id()
	var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()

	if action_id.begins_with("open_properties_tab:"):
		var req_tab: int = int(action_id.substr(20))
		properties_panel.open_at_tab(req_tab, cam_xf)
		return
	if action_id.begins_with("shade:"):
		var sm: String = action_id.substr(6)
		mesh_builder.set_viewport_shading(sm)
		workspace_palette.set_active_shading_mode(mesh_builder.get_viewport_shading())
		var friendly_map: Dictionary = {
			"material": "Material (Textures & PBR)",
			"solid": "Solid Clay (No Textures)",
			"solid_wire": "Faces + Wireframe",
			"wireframe": "Wireframe Mesh",
			"xray": "X-Ray (See-Through)",
			"face_orientation": "Face Orientation (Blue=Front / Red=Back)",
			"uv_grid": "UV Map Grid",
		}
		var lbl: String = str(friendly_map.get(mesh_builder.get_viewport_shading(), sm.to_upper()))
		_show_toast("Viewport View: %s" % lbl, Color(0.36, 0.88, 1.0))
		return
	if action_id.begins_with("mode:"):
		var md: String = action_id.substr(5)
		var is_arm_sel: bool = _is_selected_object_armature()
		if md != "weight_paint" and md != "weight":
			_set_weight_paint_mode(false, oid, false)
		if md == "edit":
			_in_edit_mode = true
			_active_blender_ui_mode = "edit"
			if is_arm_sel:
				_set_selection_mode("object")
			else:
				_set_selection_mode("vertex")
			if transform_gizmo != null:
				transform_gizmo.set_context_mode("edit")
			if workspace_palette != null:
				workspace_palette.set_blender_context_mode("edit", "ARMATURE" if is_arm_sel else "MESH", "vertex")
			if not oid.is_empty():
				network.send_command("set_edit_mode", oid, {"enabled": true})
		elif md == "sculpt":
			_in_edit_mode = false
			_active_blender_ui_mode = "sculpt"
			_set_selection_mode("object")
			_set_active_tool("sculpt")
			if workspace_palette != null:
				workspace_palette.set_blender_context_mode("sculpt", "MESH", "object")
			if not oid.is_empty():
				network.send_command("set_blender_mode", oid, {"mode": "SCULPT"})
		elif md == "draw":
			_in_edit_mode = false
			_active_blender_ui_mode = "gp3_draw"
			_set_selection_mode("object")
			_set_active_tool("gp3_draw")
			if workspace_palette != null:
				workspace_palette.set_blender_context_mode("gp3_draw", "GREASEPENCIL", "object")
			network.send_command("set_blender_mode", oid, {"mode": "PAINT_GREASE_PENCIL"})
		elif md == "pose":
			var arm_target: String = mesh_builder.get_bound_armature_id(oid) if mesh_builder != null else ""
			if arm_target.is_empty() and mesh_builder != null:
				arm_target = mesh_builder.get_first_armature_id()
			if arm_target.is_empty():
				_show_toast("Select an Armature or rigged Mesh to enter Pose Mode", Color(1.0, 0.72, 0.28))
				return
			if arm_target != _selected_object_id:
				_on_local_object_selected(arm_target, false)
			oid = arm_target
			_in_edit_mode = false
			_active_blender_ui_mode = "pose"
			_set_selection_mode("object")
			if transform_gizmo != null:
				transform_gizmo.set_context_mode("pose")
			if workspace_palette != null:
				workspace_palette.set_enter_pose_prompt(false)
				workspace_palette.set_blender_context_mode("pose", "ARMATURE", "vertex")
			_set_active_tool("rotate")
			network.send_command("set_blender_mode", arm_target, {"mode": "POSE"})
		elif md == "weight_paint" or md == "weight":
			_set_weight_paint_mode(true, oid, true)
			return
		else:
			_in_edit_mode = false
			_active_blender_ui_mode = "object"
			_set_selection_mode("object")
			if transform_gizmo != null:
				transform_gizmo.set_context_mode("object")
			if workspace_palette != null:
				var om_exit: Dictionary = mesh_builder.get_object_meta(oid) if not oid.is_empty() else {}
				workspace_palette.set_blender_context_mode("object", str(om_exit.get("obj_type", "MESH")), "vertex")
			network.send_command("set_edit_mode", oid, {"enabled": false})
			network.send_command("set_blender_mode", oid, {"mode": "OBJECT"})
		_show_toast("Mode: %s" % md.to_upper(), Color(0.42, 0.92, 1.0))
		return

	if action_id.begins_with("snap:"):
		var snap_act: String = action_id.substr(5)
		var sp: Dictionary = {"action": snap_act}
		if snap_act == "selection_to_cursor_offset":
			sp = {"action": "selection_to_cursor", "keep_offset": true}
		network.send_command("viewport_action_op", oid, sp)
		return
	if action_id.begins_with("orient:"):
		network.send_command("viewport_action_op", oid, {"action": "set_transform_orientation", "orientation": action_id.substr(7)})
		return
	if action_id.begins_with("pivot:"):
		network.send_command("viewport_action_op", oid, {"action": "set_pivot_point", "pivot": action_id.substr(6)})
		return
	if action_id.begins_with("prop_falloff:"):
		network.send_command("viewport_action_op", oid, {"action": "set_proportional", "enabled": true, "falloff": action_id.substr(13)})
		return
	if action_id.begins_with("subsurf_level:"):
		var lvl: int = int(action_id.substr(14))
		network.send_command("add_modifier", oid, {"type": "SUBSURF", "levels": lvl})
		_show_toast("Subdivision Level %d [Ctrl+%d]" % [lvl, lvl], Color(0.45, 0.88, 1.0))
		return
	match action_id:
		"toggle_edit_mode", "mode_edit", "edit_mode":
			var is_arm_t: bool = _is_selected_object_armature()
			_in_edit_mode = not _in_edit_mode
			_active_blender_ui_mode = "edit" if _in_edit_mode else "object"
			_set_selection_mode("object" if (is_arm_t or not _in_edit_mode) else "vertex")
			if is_arm_t and _active_tool == "orb_select":
				_set_active_tool("select")
			if transform_gizmo != null:
				transform_gizmo.set_context_mode(_active_blender_ui_mode)
			if workspace_palette != null:
				var ometa: Dictionary = mesh_builder.get_object_meta(oid) if not oid.is_empty() else {}
				workspace_palette.set_blender_context_mode(_active_blender_ui_mode, str(ometa.get("obj_type", "MESH")), "vertex")
			if not oid.is_empty():
				network.send_command("set_edit_mode", oid, {"enabled": _in_edit_mode})
				if not _in_edit_mode:
					network.send_command("set_blender_mode", oid, {"mode": "OBJECT"})
		"add_single_bone":
			network.send_command("add_armature", "", {"preset": "single_bone", "name": "Armature"})
			_show_toast("Added Single Bone Armature (Select & press [Tab] to Edit Bones)", Color(0.32, 0.96, 0.78))
		"add_bone":
			if oid.is_empty():
				_show_toast("Select an Armature in Edit Mode first to Add Bone", Color(1.0, 0.72, 0.28))
				return
			network.send_command("add_bone", oid, {})
		"extrude_bone":
			if oid.is_empty():
				_show_toast("Select an Armature bone in Edit Mode first to Extrude Bone", Color(1.0, 0.72, 0.28))
				return
			network.send_command("extrude_bone", oid, {
				"bone_name": armature_mgr.active_bone_name,
				"part": armature_mgr.active_bone_part,
				"length": 0.35,
			})
		"subdivide_bone":
			if oid.is_empty():
				_show_toast("Select an Armature bone in Edit Mode first to Subdivide Bone", Color(1.0, 0.72, 0.28))
				return
			network.send_command("subdivide_bone", oid, {"bone_name": armature_mgr.active_bone_name, "cuts": 1})
		"delete_bone":
			if oid.is_empty():
				_show_toast("Select an Armature bone in Edit Mode first to Delete Bone", Color(1.0, 0.72, 0.28))
				return
			network.send_command("delete_bone", oid, {"bone_name": armature_mgr.active_bone_name})
		"duplicate_bone":
			if oid.is_empty():
				_show_toast("Select an Armature bone in Edit Mode first to Duplicate Bone", Color(1.0, 0.72, 0.28))
				return
			network.send_command("duplicate_bone", oid, {"bone_name": armature_mgr.active_bone_name})
		"parent_bone_edit":
			if oid.is_empty():
				_show_toast("Select child & parent bones in Armature Edit Mode first", Color(1.0, 0.72, 0.28))
				return
			network.send_command("parent_bone_edit", oid, {"connected": false})
		"clear_bone_parent":
			if oid.is_empty():
				_show_toast("Select an Armature bone in Edit Mode first to Clear Parent", Color(1.0, 0.72, 0.28))
				return
			network.send_command("clear_bone_parent", oid, {"bone_name": armature_mgr.active_bone_name})
		"symmetrize_armature":
			if oid.is_empty():
				_show_toast("Select an Armature first to Symmetrize Bones (.L -> .R)", Color(1.0, 0.72, 0.28))
				return
			network.send_command("symmetrize_armature", oid, {})
		"toggle_armature_x_mirror":
			if oid.is_empty():
				_show_toast("Select an Armature first to toggle X-Mirror", Color(1.0, 0.72, 0.28))
				return
			network.send_command("set_armature_x_mirror", oid, {})
		"bind_auto_weights":
			var bind_sel: Array[String] = _selected_object_ids.duplicate()
			if bind_sel.is_empty() and not oid.is_empty():
				bind_sel.append(oid)
			if bind_sel.is_empty():
				_show_toast("Select a Mesh + Armature (or active Mesh) first to Bind Auto-Weights", Color(1.0, 0.72, 0.28))
				return
			network.send_command("parent_to_armature", oid, {
				"bind_mode": "auto_weights",
				"selected_objects": bind_sel,
			})
		"toggle_multi_select":
			_multi_select_mode = not _multi_select_mode
			if vr_rig != null:
				vr_rig.set_multi_select_mode(_multi_select_mode)
			if workspace_palette != null:
				workspace_palette.set_multi_select_active(_multi_select_mode)
			_show_toast("Multi-Select Mode: %s" % ("ON (Tap objects to add/toggle)" if _multi_select_mode else "OFF"), Color(1.0, 0.78, 0.24) if _multi_select_mode else Color(0.36, 0.88, 1.0))
		"sel_vert":
			_in_edit_mode = true
			_active_blender_ui_mode = "edit"
			_set_selection_mode("vertex")
			topo_overlay.set_selection_mode("vertex")
			if workspace_palette != null:
				workspace_palette.set_blender_context_mode("edit", "MESH", "vertex")
			if not oid.is_empty():
				network.send_command("set_edit_mode", oid, {"enabled": true, "edit_select_mode": "vertex"})
		"sel_edge":
			_in_edit_mode = true
			_active_blender_ui_mode = "edit"
			_set_selection_mode("edge")
			topo_overlay.set_selection_mode("edge")
			if workspace_palette != null:
				workspace_palette.set_blender_context_mode("edit", "MESH", "edge")
			if not oid.is_empty():
				network.send_command("set_edit_mode", oid, {"enabled": true, "edit_select_mode": "edge"})
		"sel_face":
			_in_edit_mode = true
			_active_blender_ui_mode = "edit"
			_set_selection_mode("face")
			topo_overlay.set_selection_mode("face")
			if workspace_palette != null:
				workspace_palette.set_blender_context_mode("edit", "MESH", "face")
			if not oid.is_empty():
				network.send_command("set_edit_mode", oid, {"enabled": true, "edit_select_mode": "face"})
		"select_all":
			if _in_edit_mode or _selection_mode != "object":
				if not oid.is_empty():
					mesh_builder.clear_subobject_selection()
					network.send_command("select_all", oid, {"select": true, "selection_mode": _selection_mode})
			else:
				_selection_explicitly_cleared = false
				var all_vis_ids: Array[String] = []
				for cand_oid in mesh_builder.get_all_selectable_object_ids():
					var n_cand: Node3D = mesh_builder.get_object_node(str(cand_oid))
					if n_cand != null and n_cand.visible:
						all_vis_ids.append(str(cand_oid))
				if not all_vis_ids.is_empty():
					_selected_object_ids = all_vis_ids
					if _selected_object_id.is_empty() or not (_selected_object_id in _selected_object_ids):
						_selected_object_id = _selected_object_ids[0]
					_apply_local_selection_state(_selected_object_id)
					_show_toast("Selected All (%d Visible Objects)" % _selected_object_ids.size(), Color(0.36, 0.90, 1.0))
				network.send_command("select_all", "", {"select": true, "selection_mode": "object"})
		"select_none":
			_handle_quick_action("clear_selection")
		"select_linked":
			if not oid.is_empty():
				network.send_command("select_linked", oid, mesh_builder.get_selection_params())
				mesh_builder.clear_subobject_selection()
		"hide_selected":
			if not oid.is_empty():
				var hp: Dictionary = mesh_builder.get_selection_params()
				network.send_command("hide_elements", oid, hp)
				if _in_edit_mode or _selection_mode != "object":
					mesh_builder.clear_subobject_selection()
					_refresh_selection_ui_state()
		"toggle_snap":
			transform_gizmo.snap_enabled = not transform_gizmo.snap_enabled
			if vr_rig.input_router != null:
				vr_rig.input_router.update_diegetic_status(_selection_mode, transform_gizmo.snap_enabled, transform_gizmo.get_symmetry_summary(), spatial_env.passthrough_enabled)
			_show_toast("Snapping: %s" % ("ON" if transform_gizmo.snap_enabled else "OFF"), Color(0.36, 0.92, 0.78))
		"toggle_xray":
			var next_sm: String = "material" if mesh_builder.get_viewport_shading() == "xray" else "xray"
			mesh_builder.set_viewport_shading(next_sm)
			workspace_palette.set_active_shading_mode(next_sm)
			_show_toast("Viewport View: %s" % ("X-Ray (See-Through)" if next_sm == "xray" else "Material (Textures & PBR)"), Color(0.36, 0.88, 1.0))
		"toggle_diorama":
			var is_walk: bool = spatial_env.toggle_scale_mode()
			if vr_rig.input_router != null:
				vr_rig.input_router.set_walk_mode(is_walk)
			_show_toast("Scale Mode: %s" % ("1:1 Architectural Walk" if is_walk else "Diorama Workbench"), Color(0.36, 0.90, 1.0))
		"toggle_passthrough":
			var mr_on: bool = spatial_env.set_passthrough(not spatial_env.passthrough_enabled, _xr_interface)
			if vr_rig.input_router != null:
				vr_rig.input_router.update_diegetic_status(_selection_mode, transform_gizmo.snap_enabled, transform_gizmo.get_symmetry_summary(), mr_on)
			_show_toast("Mixed Reality Passthrough: %s" % ("ON" if mr_on else "OFF"), Color(0.36, 0.96, 0.80))
		"open_files":
			file_menu.toggle_visible(cam_xf)
		"open_network":
			if _is_vr_mode:
				_sync_network_panel_ui()
				network_panel.toggle_visible(cam_xf)
			else:
				if _connect_card != null:
					_connect_card.visible = not _connect_card.visible
					if _network_config_btn != null:
						_network_config_btn.set_pressed_no_signal(_connect_card.visible)
		"toggle_vr_mode":
			_request_toggle_vr_mode()
		"open_materials":
			properties_panel.open_at_tab(0, cam_xf)
		"open_add_primitives":
			window_mgr.set_panel_visible("workspace_palette", true)
			workspace_palette.open_add_primitives_page()
		"tool_select":
			_set_active_tool("select")
			if workspace_palette != null:
				workspace_palette.set_orb_brush_active(false, vr_rig.is_orb_select_remove_mode())
			_show_toast("Tool: Point Select (Trigger picks • Transform is separate)", Color(0.36, 0.88, 1.0))
		"tool_orb_select":
			if _active_tool == "orb_select":
				vr_rig.set_orb_select_remove_mode(not vr_rig.is_orb_select_remove_mode())
			_set_active_tool("orb_select")
			if workspace_palette != null:
				workspace_palette.set_orb_brush_active(true, vr_rig.is_orb_select_remove_mode())
			_show_toast("Orb Select: %s (Support X = invert • Stick U/D = Resize)" % ("REMOVE (-)" if vr_rig.is_orb_select_remove_mode() else "ADD (+)"), Color(0.28, 0.92, 1.0))
		"orb_toggle_mode":
			vr_rig.set_orb_select_remove_mode(not vr_rig.is_orb_select_remove_mode())
			_set_active_tool("orb_select")
			if workspace_palette != null:
				workspace_palette.set_orb_brush_active(true, vr_rig.is_orb_select_remove_mode())
			_show_toast("Orb Select Mode: %s" % ("REMOVE (-)" if vr_rig.is_orb_select_remove_mode() else "ADD (+)"), Color(1.0, 0.42, 0.34) if vr_rig.is_orb_select_remove_mode() else Color(0.28, 0.92, 1.0))
		"orb_mode_add":
			vr_rig.set_orb_select_remove_mode(false)
			_set_active_tool("orb_select")
			if workspace_palette != null:
				workspace_palette.set_orb_brush_active(true, false)
			_show_toast("Orb Select Mode: ADD (+)", Color(0.28, 0.92, 1.0))
		"orb_mode_remove":
			vr_rig.set_orb_select_remove_mode(true)
			_set_active_tool("orb_select")
			if workspace_palette != null:
				workspace_palette.set_orb_brush_active(true, true)
			_show_toast("Orb Select Mode: REMOVE (-)", Color(1.0, 0.42, 0.34))
		"open_uv_editor":
			uv_editor.toggle_visible(cam_xf, oid)
		"open_lookdev":
			render_lookdev.toggle_visible(cam_xf)
		"open_compositor_nodes":
			if node_graph != null:
				node_graph.set_graph_visible(true)
				network.send_command("unpack_node_tree", "", {"tree_kind": "COMPOSITOR"})
				_show_toast("Opened 3D Compositor Node Tree", Color(0.66, 0.56, 1.0))
		"open_vse":
			if vse_panel != null:
				vse_panel.toggle_visible(cam_xf)
		"open_motion_track":
			if motion_track_panel != null:
				motion_track_panel.toggle_visible(cam_xf)
		"open_spreadsheet":
			if spreadsheet_panel != null:
				spreadsheet_panel.set_active_object(oid)
				spreadsheet_panel.open_panel(cam_xf)
		"open_image_editor":
			if image_editor_panel != null:
				image_editor_panel.set_active_object(oid)
				image_editor_panel.open_panel(cam_xf)
		"open_asset_browser":
			if asset_browser_panel != null:
				asset_browser_panel.set_active_object(oid)
				asset_browser_panel.open_panel(cam_xf)
		"open_preferences":
			if preferences_panel != null:
				preferences_panel.open_panel(cam_xf)
		"open_f3_tools":
			if f3_search_panel != null:
				f3_search_panel.set_active_object(oid)
				f3_search_panel.open_panel(cam_xf)
		"open_viewport_popovers":
			if viewport_popovers_panel != null:
				viewport_popovers_panel.open_popover("snapping", cam_xf)
		"open_viewport_sidebar":
			if viewport_sidebar_panel != null:
				viewport_sidebar_panel.set_active_context(oid, _active_blender_ui_mode, _active_tool)
				viewport_sidebar_panel.open_tab("tool", cam_xf)
		"open_adjust_last_op":
			if adjust_last_op_panel != null:
				adjust_last_op_panel.open_panel(cam_xf)
		"open_editor_inspector":
			if editor_inspector_panel != null:
				editor_inspector_panel.set_active_object(oid)
				editor_inspector_panel.open_editor("graph", cam_xf)
		"toggle_camera_monitor":
			if camera_monitor != null:
				camera_monitor.toggle_visible(cam_xf)
		"toggle_tex_paint":
			var on_tp: bool = uv_paint.active_mode != "texture_paint"
			uv_paint.set_paint_mode("texture_paint" if on_tp else "", oid)
			topo_overlay.set_weight_overlay_enabled(false)
			_set_active_tool("texture_paint" if on_tp else "select")
			_active_blender_ui_mode = "texture_paint" if on_tp else "object"
			if workspace_palette != null:
				workspace_palette.set_blender_context_mode(_active_blender_ui_mode)
			_show_toast("3D Texture Paint: %s" % ("ON (Trigger paints, Swatches & Sliders on Hand Dock)" if on_tp else "OFF"), Color(0.32, 0.96, 0.84))
		"toggle_weight_paint":
			var on_wp: bool = uv_paint.active_mode != "weight_paint" and _active_blender_ui_mode != "weight_paint"
			_set_weight_paint_mode(on_wp, oid, true)
		"toggle_measure":
			var on_m: bool = _active_tool != "measure"
			_set_active_tool("measure" if on_m else "select")
			_show_toast("3D Tape Measure: %s" % ("ON (Hold Trigger to measure)" if on_m else "OFF"), Color(1.0, 0.90, 0.24))
		"toggle_proportional":
			var new_p: bool = not spatial_palette.is_proportional_enabled()
			spatial_palette.set_proportional_enabled(new_p)
			_sync_context_dock_ui()
			if mesh_builder != null:
				var sub_ok: bool = _get_active_subobject_selection_count(oid) > 0
				mesh_builder.set_proportional_visual(new_p and (_active_tool in ["move", "rotate", "scale"]), vr_rig.get_proportional_radius(), sub_ok)
			_show_toast("Proportional Editing: %s (Support Stick U/D resizes radius)" % ("ON" if new_p else "OFF"), Color(0.32, 0.88, 1.0))
		"keyframe_pose":
			if not oid.is_empty():
				var kp_params: Dictionary = {"frame": spatial_timeline.frame_current}
				if _is_selected_object_armature() and _active_blender_ui_mode == "pose" and not armature_mgr.active_bone_name.is_empty():
					kp_params["bone_name"] = armature_mgr.active_bone_name
				network.send_command("insert_keyframe", oid, kp_params)
		"parent_bone":
			var snap_res: Dictionary = armature_mgr.toggle_lock_bone_snap()
			if not snap_res.is_empty():
				_show_toast("Bone Snap %s -> %s" % ["LOCKED" if bool(snap_res.get("locked", false)) else "UNLOCKED", str(snap_res.get("bone", ""))], Color(0.24, 1.0, 0.56))
			else:
				_show_toast("Hold a prop near an Armature bone to snap-parent it", Color(0.45, 0.88, 1.0))
		"uv_mark_seam":
			if not oid.is_empty():
				network.send_command("uv_mark_seam", oid, mesh_builder.get_selection_params())
		"uv_clear_seam":
			if not oid.is_empty():
				var p_clr: Dictionary = mesh_builder.get_selection_params()
				p_clr["clear"] = true
				network.send_command("uv_mark_seam", oid, p_clr)
		"uv_smart_unwrap":
			if not oid.is_empty():
				network.send_command("uv_unwrap", oid, {"method": "SMART", "margin": 0.02})
		"paint_blend_toggle":
			if uv_paint != null:
				uv_paint.paint_blend_mode = "ERASE_ALPHA" if uv_paint.paint_blend_mode != "ERASE_ALPHA" else "MIX"
				_show_toast("3D Paint Mode: %s" % uv_paint.paint_blend_mode, Color(0.32, 0.96, 0.84))
		"paint_flood_fill":
			if uv_paint != null and not oid.is_empty():
				uv_paint.target_object_id = oid
				uv_paint.trigger_flood_fill()
		"paint_new_texture":
			if oid.is_empty():
				_show_toast("Select a Mesh first to create a 1K Paint Texture", Color(1.0, 0.72, 0.28))
				return
			network.send_command("paint_new_texture", oid, {"width": 1024, "height": 1024})
		"paint_undo":
			if oid.is_empty():
				_show_toast("Select a painted Mesh first to Undo Paint", Color(1.0, 0.72, 0.28))
				return
			network.send_command("paint_undo", oid, {})
		"paint_redo":
			if oid.is_empty():
				_show_toast("Select a painted Mesh first to Redo Paint", Color(1.0, 0.72, 0.28))
				return
			network.send_command("paint_redo", oid, {})
		"uv_checker_toggle":
			if oid.is_empty():
				_show_toast("Select a Mesh first to toggle UV Checker", Color(1.0, 0.72, 0.28))
				return
			_uv_checker_enabled = not _uv_checker_enabled
			network.send_command("uv_checker_toggle", oid, {"enabled": _uv_checker_enabled, "resolution": 1024})
			_show_toast("UV Checker: %s" % ("ON" if _uv_checker_enabled else "OFF"), Color(1.0, 0.82, 0.22))
		"uv_checker_on":
			if oid.is_empty():
				_show_toast("Select a Mesh first to enable UV Checker", Color(1.0, 0.72, 0.28))
				return
			_uv_checker_enabled = true
			network.send_command("uv_checker_toggle", oid, {"enabled": true, "resolution": 1024})
		"uv_checker_off":
			if oid.is_empty():
				_show_toast("Select a Mesh first to disable UV Checker", Color(1.0, 0.72, 0.28))
				return
			_uv_checker_enabled = false
			network.send_command("uv_checker_toggle", oid, {"enabled": false})
		"open_keyboard":
			virtual_keyboard.open_for("search", "F3 Universal Command Search:", "", cam_xf)
		"open_search":
			if f3_search_panel != null:
				f3_search_panel.set_active_object(oid)
				f3_search_panel.open_panel(cam_xf)
			else:
				virtual_keyboard.open_for("search", "F3 Universal Search (e.g. extrude, relax_loops, unpack_geonodes):", "", cam_xf)
		"open_f9":
			if adjust_last_op_panel != null:
				adjust_last_op_panel.open_panel(cam_xf)
			else:
				workspace_palette.toggle_f9_window(cam_xf, cam_xf.origin)
		"repeat_last":
			network.send_command("repeat_last", oid, {})
			_show_toast("Repeat Last Operation [Shift+R]", Color(0.45, 0.88, 1.0))
		"open_file_menu":
			if file_menu != null:
				file_menu.open_panel(cam_xf)
		"open_quick_favorites":
			if f3_search_panel != null:
				f3_search_panel.set_active_object(oid)
				f3_search_panel.open_panel(cam_xf)
			_show_toast("Quick Favorites [Q]", Color(0.55, 0.90, 1.0))
		"open_context_menu":
			if f3_search_panel != null:
				f3_search_panel.set_active_object(oid)
				f3_search_panel.open_panel(cam_xf)
			_show_toast("Context Menu [RMB]", Color(0.55, 0.90, 1.0))
		"toggle_lock_object_modes":
			var cur_lock: bool = not bool(get_meta(&"lock_object_modes", true))
			set_meta(&"lock_object_modes", cur_lock)
			network.send_command("set_blender_mode", oid, {"lock_object_mode": cur_lock})
			_show_toast("Lock Object Modes: %s" % ("ON" if cur_lock else "OFF"), Color(0.45, 0.88, 1.0))
		"clear_location":
			network.send_command("scene_object_ext", oid, {"action": "clear_location"})
		"clear_rotation":
			network.send_command("scene_object_ext", oid, {"action": "clear_rotation"})
		"clear_scale":
			network.send_command("scene_object_ext", oid, {"action": "clear_scale"})
		"clear_transforms":
			network.send_command("scene_object_ext", oid, {"action": "clear_transforms"})
		"unparent":
			network.send_command("scene_object_ext", oid, {"action": "parent_clear", "type": "CLEAR_KEEP_TRANSFORM"})
		"mirror_x":
			network.send_command("scene_object_ext", oid, {"action": "mirror", "axis": "X"})
		"link_data":
			network.send_command("scene_object_ext", oid, {"action": "link_data", "link_type": "OBDATA"})
		"delete_global":
			network.send_command("scene_object_ext", oid, {"action": "delete_global"})
		"select_invert":
			network.send_command("scene_object_ext", oid, {"action": "select_invert"})
		"select_grouped":
			network.send_command("scene_object_ext", oid, {"action": "select_grouped", "type": "TYPE"})
		"select_linked_objects":
			network.send_command("scene_object_ext", oid, {"action": "select_linked", "type": "OBDATA"})
		"cycle_select_tool":
			var tools: Array[String] = ["tweak", "box", "circle", "lasso"]
			var cur_i: int = (int(get_meta(&"select_tool_idx", 0)) + 1) % tools.size()
			set_meta(&"select_tool_idx", cur_i)
			_show_toast("Select Tool [W]: %s" % tools[cur_i].capitalize(), Color(0.45, 0.88, 1.0))
		"toggle_annotations":
			var ann_on: bool = not bool(get_meta(&"annotations_active", false))
			set_meta(&"annotations_active", ann_on)
			if desktop_ctrl != null:
				desktop_ctrl.set_meta(&"desktop_brush_mode_active", ann_on)
			_show_toast("3D Annotations [D]: %s" % ("DRAW" if ann_on else "OFF"), Color(0.95, 0.62, 0.85))
		"open_context_help":
			if f3_search_panel != null:
				f3_search_panel.open_panel(cam_xf)
			_show_toast("Context Help [F1] • VR: Dom A Radial, SupTrig+A Secondary, Dom A x2 Repeat, SupX+Y Favorites", Color(0.55, 0.90, 1.0))
		"toggle_quad_view":
			var qv: bool = not bool(get_meta(&"quad_view_active", false))
			set_meta(&"quad_view_active", qv)
			_show_toast("Quad View [Ctrl+Alt+Q]: %s" % ("ON" if qv else "OFF"), Color(0.45, 0.88, 1.0))
		"toggle_clipping_box":
			var cb: bool = not bool(get_meta(&"clipping_box_active", false))
			set_meta(&"clipping_box_active", cb)
			_show_toast("Clipping Region [Alt+B]: %s" % ("ON" if cb else "OFF"), Color(0.45, 0.88, 1.0))
		"transfer_mode":
			network.send_command("viewport_action_op", oid, {"action": "transfer_mode", "target_object_id": oid})
		"align_camera_to_view":
			if desktop_ctrl != null and desktop_ctrl.camera != null:
				var cxf: Transform3D = desktop_ctrl.camera.global_transform
				network.send_command("set_camera_props", oid, {"location": [cxf.origin.x, -cxf.origin.z, cxf.origin.y]})
				_show_toast("Aligned Camera to View [Ctrl+Alt+0]", Color(0.45, 0.88, 1.0))
		"vertex_edge_slide":
			network.send_command("mesh_edit_ext", oid, {"action": "vertex_slide", "factor": 0.2})
		"shrink_fatten":
			network.send_command("mesh_edit_ext", oid, {"action": "shrink_fatten", "offset": 0.05})
		"mesh_clean_up":
			network.send_command("mesh_edit_ext", oid, {"action": "clean_up"})
		"recalc_normals":
			network.send_command("mesh_edit_ext", oid, {"action": "normals", "op": "recalc"})
		"edge_crease":
			network.send_command("mesh_edit_ext", oid, {"action": "edge_crease", "value": 1.0})
		"uv_average_scale":
			network.send_command("uv_ext", oid, {"action": "average_islands_scale"})
		"uv_weld_align":
			network.send_command("uv_ext", oid, {"action": "weld"})
		"uv_minimize_stretch":
			network.send_command("uv_ext", oid, {"action": "minimize_stretch"})
		"uv_sync_sel":
			network.send_command("uv_ext", oid, {"action": "uv_sync_selection"})
		"curve_extrude":
			network.send_command("edit_curve_ops", oid, {"action": "extrude_point"})
		"curve_subdivide":
			network.send_command("edit_curve_ops", oid, {"action": "subdivide", "cuts": 1})
		"curve_handle_auto":
			network.send_command("edit_curve_ops", oid, {"action": "set_handle_type", "handle_type": "AUTO"})
		"curve_toggle_cyclic":
			network.send_command("edit_curve_ops", oid, {"action": "toggle_cyclic"})
		"curve_switch_dir":
			network.send_command("edit_curve_ops", oid, {"action": "switch_direction"})
		"curve_tilt_radius":
			network.send_command("edit_curve_ops", oid, {"action": "set_tilt_radius", "tilt": 0.25, "radius": 1.2})
		"curve_convert_mesh":
			network.send_command("edit_curve_ops", oid, {"action": "convert_to_mesh"})
		"insert_keyframe_keyingset":
			network.send_command("insert_keyframe_keyingset", oid, {})
			_show_toast("Insert Keyframe with Keying Set [K]", Color(1.0, 0.84, 0.25))
		"open_keying_set_picker":
			network.send_command("timeline_markers_keysets", oid, {"op": "keyingset_list"})
			if properties_panel != null:
				properties_panel.open_at_tab(0, cam_xf)
			_show_toast("Keying Sets [Shift+K]", Color(1.0, 0.84, 0.25))
		"clear_keyframes":
			network.send_command("clear_keyframes", oid, {})
			_show_toast("Cleared Keyframes [Shift+Alt+I]", Color(1.0, 0.45, 0.35))
		"jump_keyframe_next":
			network.send_command("timeline_markers_keysets", oid, {"op": "jump_keyframe", "direction": "next"})
		"jump_keyframe_prev":
			network.send_command("timeline_markers_keysets", oid, {"op": "jump_keyframe", "direction": "prev"})
		"jump_frame_start":
			network.send_command("set_frame", "", {"frame": 1})
		"jump_frame_end":
			network.send_command("set_frame", "", {"frame": 250})
		"play_reverse":
			if spatial_timeline != null:
				spatial_timeline.set_meta(&"play_reverse", true)
				spatial_timeline.toggle_play_pause()
			_show_toast("Play Reverse [Shift+Ctrl+Space]", Color(0.45, 0.88, 1.0))
		"timeline_add_marker":
			network.send_command("timeline_markers_keysets", oid, {"op": "marker_add", "name": "Marker"})
		"timeline_preview_range":
			network.send_command("timeline_markers_keysets", oid, {"op": "preview_range_set", "use_preview_range": true})
		"pose_breakdowner":
			network.send_command("pose_ext", oid, {"op": "breakdowner", "factor": 0.5})
		"pose_push":
			network.send_command("pose_ext", oid, {"op": "push_pose", "factor": 0.25})
		"pose_relax":
			network.send_command("pose_ext", oid, {"op": "relax_pose", "factor": 0.5})
		"pose_propagate":
			network.send_command("pose_ext", oid, {"op": "propagate_pose"})
		"pose_add_ik":
			network.send_command("pose_ext", oid, {"op": "add_ik_constraint", "chain_count": 2})
		"graph_add_envelope":
			network.send_command("fmodifier_op", oid, {"action": "add", "type": "ENVELOPE"})
		"graph_smooth":
			network.send_command("fcurve_channel_op", oid, {"op": "smooth"})
		"graph_bake":
			network.send_command("fcurve_channel_op", oid, {"op": "bake"})
		"graph_euler_filter":
			network.send_command("fcurve_channel_op", oid, {"op": "euler_filter"})
		"graph_extrap_cyclic":
			network.send_command("fcurve_channel_op", oid, {"op": "extrapolation", "extrapolation": "MAKE_CYCLIC"})
		"graph_handle_type":
			network.send_command("fcurve_channel_op", oid, {"op": "handle_type", "handle_type": "AUTO_CLAMPED"})
		"image_render_slot":
			network.send_command("image_editor_op", "", {"action": "render_slot_cycle"})
		# --- Wave 5: Sculpt, Vertex/Weight/Texture Paint, GP3, Hair Curves & Physics/Particles ---
		"sculpt_mask_pie":
			network.send_command("sculpt_extended", oid, {"action": "mask_invert"})
		"sculpt_mask_expand":
			network.send_command("sculpt_extended", oid, {"action": "mask_expand", "iterations": 1})
		"sculpt_face_sets":
			network.send_command("sculpt_extended", oid, {"action": "face_set_from_visible"})
		"sculpt_auto_mask":
			network.send_command("sculpt_extended", oid, {"action": "auto_mask_set", "use_automasking_topology": true})
		"sculpt_clear_mask":
			network.send_command("sculpt_extended", oid, {"action": "mask_clear"})
		"sculpt_mesh_filter":
			network.send_command("sculpt_extended", oid, {"action": "mesh_filter", "filter_type": "SMOOTH", "strength": 0.25})
		"sculpt_cloth_filter":
			network.send_command("sculpt_extended", oid, {"action": "cloth_filter", "cloth_type": "GRAVITY"})
		"sculpt_voxel_grid":
			network.send_command("sculpt_extended", oid, {"action": "voxel_size_set", "voxel_size": 0.05})
		"weight_invert":
			network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "invert"})
		"weight_smooth":
			network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "smooth", "factor": 0.5})
		"weight_quantize":
			network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "quantize", "steps": 4})
		"weight_levels":
			network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "levels", "gain": 1.1, "offset": 0.0})
		"weight_clean", "weight_limit_total":
			network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "normalize"})
		"weight_transfer":
			network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "transfer_weights"})
		"weight_locks_pie":
			network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "lock_group"})
		"vp_set_color":
			network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "set_vertex_colors", "color": [1.0, 0.5, 0.2, 1.0]})
		"vp_smooth_colors":
			network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "smooth_vertex_colors"})
		"vp_dirty_colors":
			network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "dirty_vertex_colors"})
		"vp_levels":
			network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "levels", "gain": 1.1, "offset": 0.0})
		"vp_invert_colors":
			network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "invert_vertex_colors"})
		"vp_hsv_adjust":
			network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "hsv", "h": 0.05, "s": 1.1, "v": 1.0})
		"vp_mask_toggle":
			_show_toast("Vertex Paint Masking toggled [M]", Color(0.45, 0.88, 1.0))
		"gp3_line":
			network.send_command("gp3_draw_shape", oid, {"shape": "line", "start": [-0.5, 0.0, 0.0], "end": [0.5, 0.0, 0.0]})
		"gp3_box":
			network.send_command("gp3_draw_shape", oid, {"shape": "box", "center": [0.0, 0.0, 0.0], "size": [0.5, 0.5, 0.0]})
		"gp3_circle":
			network.send_command("gp3_draw_shape", oid, {"shape": "circle", "center": [0.0, 0.0, 0.0], "radius": 0.4})
		"gp3_arc":
			network.send_command("gp3_draw_shape", oid, {"shape": "arc", "center": [0.0, 0.0, 0.0], "radius": 0.4})
		"gp3_erase_stroke":
			network.send_command("gp3_edit_ext", oid, {"action": "erase_gp3_stroke", "center": [0.0, 0.0, 0.0], "radius": 0.3})
		"gp3_interpolate":
			network.send_command("gp3_draw_shape", oid, {"shape": "interpolate", "factor": 0.5})
		"gp3_outline":
			network.send_command("gp3_edit_ext", oid, {"action": "outline"})
		"gp3_fill_bucket":
			network.send_command("gp3_draw_shape", oid, {"shape": "fill", "center": [0.0, 0.0, 0.0]})
		"quick_liquid":
			network.send_command("physics_fluid", oid, {"action": "quick_effect", "effect": "QUICK_LIQUID"})
		"quick_smoke":
			network.send_command("physics_fluid", oid, {"action": "quick_effect", "effect": "QUICK_SMOKE"})
		"quick_fur":
			network.send_command("physics_fluid", oid, {"action": "quick_effect", "effect": "QUICK_FUR"})
		"quick_explode":
			network.send_command("physics_fluid", oid, {"action": "quick_effect", "effect": "QUICK_EXPLODE"})
		"physics_free_bake":
			network.send_command("physics_rb_world_and_constraints", oid, {"action": "free_bake"})
		"physics_add_rigidbody":
			network.send_command("physics_toggle", oid, {"kind": "RIGID_BODY", "enabled": true})
		"physics_add_cloth":
			network.send_command("physics_toggle", oid, {"kind": "CLOTH", "enabled": true})
		"physics_add_wind":
			network.send_command("add_force_field", "", {"field_type": "WIND", "strength": 2.0})
		"hair_comb", "hair_add", "hair_grow", "hair_puff", "hair_delete", "hair_smooth", "hair_pinch", "hair_density":
			var h_brush: String = "grow_shrink" if action_id == "hair_grow" else action_id.substr(5)
			network.send_command("curves_sculpt", oid, {"brush_type": h_brush})
		"particle_comb", "particle_add", "particle_length", "particle_puff", "particle_cut", "particle_smooth", "particle_weight":
			network.send_command("particle_system_op", oid, {"action": "particle_edit_stroke", "tool": action_id.substr(9).to_upper()})
		# --- Wave 6: VSE, Movie Clip Tracking & Masking Radials ---
		"vse_add_color":
			network.send_command("vse_ext", "", {"action": "add_color_strip", "name": "ColorStrip", "channel": 1, "frame_start": 1, "length": 40})
		"vse_blade_split":
			network.send_command("vse_ext", "", {"action": "blade_split"})
		"vse_crossfade":
			network.send_command("vse_ext", "", {"action": "add_fade", "duration": 20})
		"vse_retiming":
			network.send_command("vse_ext", "", {"action": "retiming_add", "speed": 1.5})
		"vse_delete_strip":
			network.send_command("vse_ext", "", {"action": "delete_strip"})
		"vse_make_meta":
			network.send_command("vse_ext", "", {"action": "meta_make"})
		"vse_strip_mod":
			network.send_command("vse_ext", "", {"action": "add_strip_modifier", "mod_type": "COLOR_BALANCE"})
		"vse_preview":
			network.send_command("vse_ext", "", {"action": "render_vse_preview"})
		"clip_add_marker":
			network.send_command("clip_ext", "", {"action": "add_marker", "x": 0.5, "y": 0.5})
		"clip_track_fwd":
			network.send_command("clip_ext", "", {"action": "track_markers", "forward": true})
		"clip_track_bwd":
			network.send_command("clip_ext", "", {"action": "track_markers", "forward": false})
		"clip_solve_cam":
			network.send_command("clip_ext", "", {"action": "solve_camera"})
		"clip_delete_track":
			network.send_command("clip_ext", "", {"action": "delete_track"})
		"clip_stabilize_2d":
			network.send_command("clip_ext", "", {"action": "stabilize_2d", "enabled": true})
		"clip_plane_track":
			network.send_command("clip_ext", "", {"action": "plane_track_add"})
		"clip_mask_mode":
			if motion_track_panel != null:
				window_mgr.set_panel_visible("motion_track", true)
			_show_toast("Clip Mask Mode", Color(0.45, 0.88, 1.0))
		"clip_track_mode":
			if motion_track_panel != null:
				window_mgr.set_panel_visible("motion_track", true)
			_show_toast("Clip Track Mode", Color(0.45, 0.88, 1.0))
		"mask_create":
			network.send_command("mask_op", "", {"action": "create", "name": "SpatialMask"})
		"mask_add_spline":
			network.send_command("mask_op", "", {"action": "add_shape", "shape": "CIRCLE"})
		"mask_handle_type":
			network.send_command("mask_op", "", {"action": "set_handle_type", "handle_type": "AUTO"})
		"mask_feather":
			network.send_command("mask_op", "", {"action": "set_feather", "feather": 0.08})
		"mask_delete":
			network.send_command("mask_op", "", {"action": "list_masks"})
		"mask_toggle_cyclic":
			network.send_command("mask_op", "", {"action": "toggle_cyclic"})
		"mask_switch_dir":
			network.send_command("mask_op", "", {"action": "switch_direction"})
		# --- Crawler-Verified Full 33 Host Op VR Wiring (100% Host -> Godot Parity) ---
		"add_obj_curve":
			network.send_command("add_blender_object", "", {"object_type": "CURVE", "name": "BezierCurve"})
		"add_obj_curves":
			network.send_command("add_blender_object", "", {"object_type": "CURVES", "name": "HairCurves"})
		"add_obj_surface":
			network.send_command("add_blender_object", "", {"object_type": "SURFACE", "name": "NurbsSurface"})
		"add_obj_font":
			network.send_command("add_blender_object", "", {"object_type": "FONT", "name": "Text3D", "body": "SpatialBlend"})
		"add_obj_meta":
			network.send_command("add_blender_object", "", {"object_type": "META", "name": "Metaball"})
		"add_obj_pointcloud":
			network.send_command("add_blender_object", "", {"object_type": "POINTCLOUD", "name": "PointCloud"})
		"add_obj_lattice":
			network.send_command("add_blender_object", "", {"object_type": "LATTICE", "name": "Lattice"})
		"add_obj_volume":
			network.send_command("add_blender_object", "", {"object_type": "VOLUME", "name": "Volume"})
		"add_obj_empty":
			network.send_command("add_blender_object", "", {"object_type": "EMPTY", "name": "Empty"})
		"add_obj_lightprobe":
			network.send_command("add_blender_object", "", {"object_type": "LIGHT_PROBE", "name": "LightProbe"})
		"add_obj_speaker":
			network.send_command("add_blender_object", "", {"object_type": "SPEAKER", "name": "Speaker"})
		"select_non_manifold":
			network.send_command("mesh_select_ext", oid, {"action": "select_non_manifold"})
		"select_checker":
			network.send_command("mesh_select_ext", oid, {"action": "select_checker"})
		"add_uv_layer":
			network.send_command("mesh_data_layers", oid, {"action": "add_uv_map", "name": "UVMap"})
		"add_color_attr":
			network.send_command("mesh_data_layers", oid, {"action": "add_color_attribute", "name": "Color"})
		"delete_elements_faces":
			network.send_command("delete_elements", oid, mesh_builder.get_selection_params())
		"edit_text_bold":
			network.send_command("edit_text_object", oid, {"action": "format", "bold": true})
		"edit_lattice_subdiv":
			network.send_command("edit_lattice", oid, {"action": "set_resolution", "points_u": 3, "points_v": 3, "points_w": 3})
		"edit_metaball_add":
			network.send_command("edit_metaball", oid, {"action": "add_element", "element_type": "BALL"})
		"edit_point_cloud_add":
			network.send_command("edit_point_cloud", oid, {"action": "add_points", "points": [[0.0, 0.5, 0.0]]})
		"move_curve_pt":
			network.send_command("move_curve_point", oid, {"point_index": 0, "delta": [0.0, 0.1, 0.0]})
		"gp3_vertex_paint":
			network.send_command("gp3_paint", oid, {"mode": "VERTEX", "action": "set_color", "color": [1.0, 0.4, 0.2, 1.0]})
		"add_ribbon_stroke":
			network.send_command("add_ribbon_stroke", "", {"points": [[0.0, 1.0, 0.0], [0.4, 1.1, 0.0], [0.8, 1.0, 0.0]], "width": 0.08})
		"open_texture_nodes":
			network.send_command("texture_node_tree", oid, {"action": "ensure_tree"})
		"nw_texture_setup":
			network.send_command("node_wrangler_op", oid, {"action": "texture_setup", "tree_kind": "SHADER"})
		"nw_swap_links":
			network.send_command("node_wrangler_op", oid, {"action": "swap_links", "tree_kind": "SHADER"})
		"nw_delete_reconnect":
			network.send_command("node_wrangler_op", oid, {"action": "delete_reconnect", "tree_kind": "SHADER"})
		"node_group_wrap":
			network.send_command("node_wrangler_op", oid, {"action": "group_wrap", "tree_kind": "SHADER"})
		"node_group_enter":
			network.send_command("node_group_nav", oid, {"action": "enter"})
		"node_frame_sel":
			network.send_command("node_wrangler_op", oid, {"action": "frame_selected", "tree_kind": "SHADER"})
		"refresh_node_catalogs":
			network.send_command("get_full_node_catalog", oid, {})
			network.send_command("get_node_catalog", oid, {})
			network.send_command("get_constraint_catalog", oid, {})
			network.send_command("get_shader_fx_catalog", oid, {})
		"render_workbench":
			network.send_command("render_engine_props", oid, {"engine": "BLENDER_WORKBENCH"})
		"cycles_bake_diffuse":
			network.send_command("cycles_bake", oid, {"bake_type": "DIFFUSE"})
		"toggle_freestyle":
			network.send_command("freestyle_op", oid, {"action": "toggle", "enabled": true})
		"light_link_receiver":
			network.send_command("light_linking_op", oid, {"action": "link_receiver"})
		"view_layer_crypto":
			network.send_command("view_layer_op", oid, {"action": "cryptomatte_setup", "use_pass_cryptomatte_object": true})
		"armature_auto_ik":
			network.send_command("armature_ext", oid, {"op": "set_auto_ik", "enabled": true})
		"bone_roll_step":
			network.send_command("roll_bone", oid, {"delta_roll": 0.25})
		"bone_rename_active":
			network.send_command("rename_bone", oid, {"new_name": "Bone_Renamed"})
		"pose_bone_nudge":
			network.send_command("pose_bone", oid, {"delta_rot": [0.0, 0.1, 0.0, 0.995]})
		"shapekey_manage":
			network.send_command("shapekey_set_props", oid, {"name": "Key 1", "value": 0.5})
			network.send_command("shapekey_rename", oid, {"old_name": "Key 1", "new_name": "Key_1"})
			network.send_command("shapekey_transfer", oid, {})
		"driver_add_var":
			network.send_command("driver_variables_op", oid, {"op": "add_var", "data_path": "location", "index": 0, "var_name": "var"})
		"nla_slide_clip":
			network.send_command("slide_clip", oid, {"delta_frames": 5})
		"set_struct_rna_prop_sync":
			network.send_command("set_struct_rna_prop", oid, {})
		"toggle_toolbar":
			var wp := window_mgr.get_panel("workspace_palette")
			if wp != null:
				window_mgr.set_panel_visible("workspace_palette", not window_mgr.is_panel_visible("workspace_palette"))
		"toggle_properties":
			var pp := window_mgr.get_panel("properties")
			if pp != null:
				if window_mgr.is_panel_visible("properties"):
					window_mgr.set_panel_visible("properties", false)
				else:
					properties_panel.open_at_tab(0, cam_xf)
		"load_reference":
			network.send_command("load_reference_image", "", {})
		"knife_bisect":
			if oid.is_empty() or _selection_mode == "object":
				_show_toast("Enter Edit Mode on a Mesh first to Knife Bisect", Color(1.0, 0.72, 0.28))
				return
			network.send_command("knife_bisect", oid, {"plane_no": [1.0, 0.0, 0.0]})
		"bridge_loops", "bridge_edge_loops":
			if oid.is_empty() or _selection_mode == "object":
				_show_toast("Enter Edit Mode and select 2 edge loops first to Bridge", Color(1.0, 0.72, 0.28))
				return
			network.send_command("bridge_edge_loops", oid, mesh_builder.get_selection_params())
		"relax_loops":
			if oid.is_empty() or _selection_mode == "object":
				_show_toast("Enter Edit Mode and select an edge loop first to Relax", Color(1.0, 0.72, 0.28))
				return
			network.send_command("relax_edge_loops", oid, mesh_builder.get_selection_params())
		"curve_loops":
			if oid.is_empty() or _selection_mode == "object":
				_show_toast("Enter Edit Mode and select an edge loop first to Curve", Color(1.0, 0.72, 0.28))
				return
			network.send_command("curve_edge_loops", oid, mesh_builder.get_selection_params())
		"space_edge_loops":
			if oid.is_empty() or _selection_mode == "object":
				_show_toast("Enter Edit Mode and select an edge loop first to Space Evenly", Color(1.0, 0.72, 0.28))
				return
			network.send_command("space_edge_loops", oid, mesh_builder.get_selection_params())
		"flatten_elements":
			if oid.is_empty() or _selection_mode == "object":
				_show_toast("Enter Edit Mode and select 3+ vertices/faces first to Flatten", Color(1.0, 0.72, 0.28))
				return
			network.send_command("flatten_elements", oid, mesh_builder.get_selection_params())
		"separate_selected":
			if oid.is_empty() or _selection_mode == "object":
				_show_toast("Enter Edit Mode and select faces/verts first to Separate [P]", Color(1.0, 0.72, 0.28))
				return
			network.send_command("separate_selected", oid, mesh_builder.get_selection_params())
		"rip_selected":
			if oid.is_empty() or _selection_mode == "object":
				_show_toast("Enter Edit Mode and select vertices/edges first to Rip [V]", Color(1.0, 0.72, 0.28))
				return
			network.send_command("rip_selected", oid, mesh_builder.get_selection_params())
		"sculpt_mask_clear":
			if oid.is_empty():
				_show_toast("Select a mesh to clear Sculpt Mask [Alt+M]", Color(1.0, 0.72, 0.28))
				return
			network.send_command("sculpt_mask_clear", oid, {"action": "clear"})
			_show_toast("Sculpt Mask Cleared [Alt+M]", Color(0.36, 0.90, 1.0))
		"toggle_lasso_select":
			if _in_edit_mode and desktop_ctrl != null and desktop_ctrl.has_method("set_lasso_mode"):
				desktop_ctrl.set_lasso_mode(not desktop_ctrl.is_lasso_mode())
				_show_toast("Edit Lasso Select [Ctrl+LMB]: %s" % ("ON" if desktop_ctrl.is_lasso_mode() else "OFF"), Color(0.36, 0.92, 1.0))
			else:
				_show_toast("Enter Edit Mode first to use Lasso Select [Ctrl+LMB]", Color(1.0, 0.72, 0.28))
		"toggle_dyntopo":
			_sculpt_dyntopo_enabled = not _sculpt_dyntopo_enabled
			_show_toast("Dyntopo [Ctrl+D]: %s" % ("ON (Dynamic Subdiv)" if _sculpt_dyntopo_enabled else "OFF"), Color(0.28, 0.96, 0.74) if _sculpt_dyntopo_enabled else Color(0.75, 0.85, 0.95))
		"gp3_add_layer":
			_gp3_layer_counter += 1
			network.send_command("gp3_layer_op", oid, {"action": "add", "layer": "Layer_%d" % _gp3_layer_counter})
			_show_toast("GP3 Added Layer_%d" % _gp3_layer_counter, Color(0.40, 0.92, 1.0))
		"gp3_fill_stroke":
			network.send_command("gp3_fill_stroke", oid, {"stroke_index": -1, "color": [0.28, 0.86, 1.0, 1.0]})
			_show_toast("GP3 Fill Bucket applied to active stroke", Color(0.28, 0.86, 1.0))
		"gp3_toggle_onion":
			network.send_command("gp3_layer_op", oid, {"action": "toggle_onion_skin"})
			_show_toast("GP3 Layer Onion-Skinning Toggled", Color(0.95, 0.78, 0.30))
		"qol_save_view_1":
			if vr_qol != null:
				vr_qol.save_viewpoint(1, world_root.global_transform, vr_rig.xr_origin.global_transform if vr_rig != null else Transform3D.IDENTITY)
				_show_toast("Saved Viewpoint Bookmark 1", Color(0.36, 0.92, 1.0))
		"qol_view_1":
			if vr_qol != null and vr_qol.has_viewpoint(1):
				var vp1: Dictionary = vr_qol.get_viewpoint(1)
				world_root.global_transform = vp1["world"] as Transform3D
				if vr_rig != null and vr_rig.xr_origin != null:
					vr_rig.xr_origin.global_transform = vp1["rig"] as Transform3D
				_show_toast("Restored Viewpoint 1", Color(0.28, 0.96, 0.72))
			else:
				_show_toast("Tap 'Save V1' first to bookmark a viewpoint", Color(1.0, 0.72, 0.28))
		"qol_save_view_2":
			if vr_qol != null:
				vr_qol.save_viewpoint(2, world_root.global_transform, vr_rig.xr_origin.global_transform if vr_rig != null else Transform3D.IDENTITY)
				_show_toast("Saved Viewpoint Bookmark 2", Color(0.36, 0.92, 1.0))
		"qol_view_2":
			if vr_qol != null and vr_qol.has_viewpoint(2):
				var vp2: Dictionary = vr_qol.get_viewpoint(2)
				world_root.global_transform = vp2["world"] as Transform3D
				if vr_rig != null and vr_rig.xr_origin != null:
					vr_rig.xr_origin.global_transform = vp2["rig"] as Transform3D
				_show_toast("Restored Viewpoint 2", Color(0.28, 0.96, 0.72))
			else:
				_show_toast("Tap 'Save V2' first to bookmark a viewpoint", Color(1.0, 0.72, 0.28))
		"qol_scale_1to1":
			world_root.scale = Vector3.ONE
			if vr_rig != null and vr_rig.input_router != null:
				vr_rig.input_router.trigger_haptic(true, 0.35, 0.06)
			_show_toast("World Scale Snapped to 1:1", Color(0.28, 0.96, 0.72))
		"qol_recenter_eye":
			var eye_xf: Transform3D = vr_rig.get_camera_world_transform() if (_is_vr_mode and vr_rig != null) else desktop_ctrl.get_camera_world_transform()
			var fwd_eye: Vector3 = -eye_xf.basis.z
			fwd_eye.y = 0.0
			fwd_eye = fwd_eye.normalized() if fwd_eye.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
			var cur_scale: float = world_root.scale.x
			world_root.global_basis = Basis.from_scale(Vector3.ONE * cur_scale)
			world_root.global_position = Vector3(eye_xf.origin.x + fwd_eye.x * 0.95, eye_xf.origin.y - 0.85 * cur_scale, eye_xf.origin.z + fwd_eye.z * 0.95)
			_show_toast("Recentered Stage at Eye Level", Color(0.36, 0.92, 1.0))
		"qol_cycle_snap_turn":
			if vr_qol != null:
				var deg: int = vr_qol.cycle_snap_turn()
				_show_toast("Comfort Snap-Turn: %s" % ("OFF (Smooth)" if deg == 0 else "%d deg" % deg), Color(0.36, 0.92, 1.0))
		"qol_toggle_puppeteer":
			if vr_qol != null:
				vr_qol.puppeteer_active = not vr_qol.puppeteer_active
				_show_toast("Live Puppeteer Keyframing: %s" % ("ON (Play + Auto-Key + Grab)" if vr_qol.puppeteer_active else "OFF"), Color(0.98, 0.44, 0.68) if vr_qol.puppeteer_active else Color(0.75, 0.85, 0.95))
		"qol_toggle_gp3_loop":
			if vr_qol != null:
				vr_qol.gp3_loop_record = not vr_qol.gp3_loop_record
				_show_toast("Looping GP3 Stroke Recording: %s" % ("ON" if vr_qol.gp3_loop_record else "OFF"), Color(0.95, 0.78, 0.30))
		"qol_eyedropper":
			if oid.is_empty():
				_show_toast("Select or point at a mesh to sample its color", Color(1.0, 0.72, 0.28))
				return
			var emeta: Dictionary = mesh_builder.get_object_meta(oid)
			var mdict: Variant = emeta.get("material", null)
			var sampled := Color(0.82, 0.84, 0.88, 1.0)
			if mdict is Dictionary:
				var ca: Variant = (mdict as Dictionary).get("color", null)
				if ca is Array and (ca as Array).size() >= 3:
					sampled = Color(float(ca[0]), float(ca[1]), float(ca[2]), 1.0)
			if properties_panel != null:
				properties_panel._mat_color = sampled
				if properties_panel._mat_preview_rect != null:
					properties_panel._mat_preview_rect.color = sampled
				properties_panel.active_color_changed.emit(sampled)
			_show_toast("Sampled Color from '%s' (#%s)" % [oid, sampled.to_html(false)], sampled)
		"qol_toggle_turntable":
			if vr_qol != null:
				var tt_on: bool = vr_qol.toggle_turntable(world_root)
				_show_toast("Turntable Inspect: %s" % ("ON (Visual Spin)" if tt_on else "OFF (Angle Restored)"), Color(0.28, 0.96, 0.72))
		"qol_mirror_plane":
			if vr_qol != null:
				var mp_on: bool = not vr_qol.mirror_plane_visible
				vr_qol.set_mirror_plane_visible(mp_on, world_root)
				if mp_on and not oid.is_empty():
					network.send_command("enable_mirror_clip", oid, {"axis_x": true, "use_clip": true})
				_show_toast("Mirror Plane + Centerline Clip: %s" % ("ON" if mp_on else "OFF"), Color(0.36, 0.92, 1.0))
		"qol_stamp_copy":
			if oid.is_empty():
				_show_toast("Select an object to Stamp-Duplicate", Color(1.0, 0.72, 0.28))
				return
			network.send_command("duplicate", oid, {})
			_show_toast("Stamped Duplicate of '%s'" % oid, Color(0.28, 0.96, 0.72))
		"qol_curve_spin":
			if oid.is_empty():
				_show_toast("Select a Curve or profile mesh to 1-Click Spin", Color(1.0, 0.72, 0.28))
				return
			network.send_command("curve_spin_lathe", oid, {"steps": 24})
			_show_toast("1-Click Curve Spin -> Revolved Mesh", Color(0.36, 0.92, 1.0))
		"qol_curve_loft":
			var loft_sel: Array[String] = _selected_object_ids.duplicate()
			network.send_command("curve_bridge_loft", oid, {"selected_objects": loft_sel, "samples": 16})
			_show_toast("1-Click Curve Bridge Loft", Color(0.36, 0.92, 1.0))
		"qol_snap_floor":
			if oid.is_empty():
				_show_toast("Select an object to snap flush to floor", Color(1.0, 0.72, 0.28))
				return
			network.send_command("snap_to_floor", oid, {"floor_z": 0.0})
			if vr_rig != null and vr_rig.input_router != null:
				vr_rig.input_router.trigger_haptic(true, 0.40, 0.05)
			_show_toast("Snapped '%s' Flush to Studio Floor" % oid, Color(0.28, 0.96, 0.72))
		"qol_lock_ref_board":
			if oid.is_empty():
				_show_toast("Select a Reference Image board to Lock/Unlock", Color(1.0, 0.72, 0.28))
				return
			var lmeta: Dictionary = mesh_builder.get_object_meta(oid)
			var next_lck: bool = not bool(lmeta.get("locked", false))
			network.send_command("set_lock", oid, {"locked": next_lck})
			_show_toast("Reference Board '%s': %s" % [oid, "LOCKED" if next_lck else "UNLOCKED"], Color(0.95, 0.78, 0.30))
		"unpack_geonodes":
			if not oid.is_empty():
				network.send_command("unpack_node_tree", oid, {"tree_kind": "GEOMETRY"})
		"pack_geonodes", "pack_nodes":
			if not oid.is_empty():
				network.send_command("pack_node_tree", oid, {"tree_kind": node_graph.tree_kind})
		"unpack_shader":
			if not oid.is_empty():
				network.send_command("unpack_node_tree", oid, {"tree_kind": "SHADER"})
		"toggle_nodes_view":
			if node_graph.visible:
				node_graph.set_graph_visible(false)
				_show_toast("3D Node Editor Hidden", Color(0.70, 0.82, 0.94))
			elif not node_graph.owner_object_id.is_empty():
				node_graph.set_graph_visible(true)
				_show_toast("3D Node Editor Shown (%s)" % node_graph.owner_object_id, Color(0.28, 0.94, 0.78))
			elif not oid.is_empty():
				network.send_command("unpack_node_tree", oid, {"tree_kind": "GEOMETRY"})
			else:
				_show_toast("Select an object first to open 3D Nodes", Color(1.0, 0.72, 0.28))
		"add_gn_subsurf":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeSubdivisionSurface"})
		"add_gn_noise":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "ShaderNodeTexNoise"})
		"add_gn_objinfo":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeObjectInfo"})
		"add_gn_instance":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeInstanceOnPoints"})
		"add_gn_distribute":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeDistributePointsOnFaces"})
		"add_gn_join":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeJoinGeometry"})
		"add_gn_transform":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeTransform"})
		"duplicate_elements":
			if oid.is_empty():
				_show_toast("Select an object first", Color(1.0, 0.72, 0.28))
				return
			if _get_active_subobject_selection_count(oid) == 0:
				_show_toast("Select at least 1 %s to duplicate" % _selection_mode, Color(1.0, 0.72, 0.28))
				return
			var de_p: Dictionary = mesh_builder.get_selection_params()
			de_p["nudge_normal"] = true
			network.send_command("duplicate_elements", oid, de_p)
			mesh_builder.clear_subobject_selection()
		"separate_selection":
			if oid.is_empty():
				_show_toast("Select an object first", Color(1.0, 0.72, 0.28))
				return
			if not _in_edit_mode and _selection_mode == "object":
				_show_toast("Switch to Edit Mode [Tab] and select geometry to Separate", Color(1.0, 0.72, 0.28))
				return
			network.send_command("separate_selection", oid, mesh_builder.get_selection_params())
			mesh_builder.clear_subobject_selection()
		"join_objects":
			if _in_edit_mode or _selection_mode != "object":
				_show_toast("Join Meshes requires Object Mode (exit Edit Mode first)", Color(1.0, 0.72, 0.28))
				return
			var join_ids: Array[String] = mesh_builder.get_selected_object_ids()
			if oid.is_empty() or join_ids.size() < 2:
				_show_toast("Join Meshes requires 2+ selected Mesh objects (use Multi-Select or Shift+Click)", Color(1.0, 0.72, 0.28))
				return
			network.send_command("join_objects", oid, {"selection_mode": "object", "source_ids": join_ids})
		"parent_selected":
			if _in_edit_mode or _selection_mode != "object":
				_show_toast("Parent Objects requires Object Mode (exit Edit Mode first)", Color(1.0, 0.72, 0.28))
				return
			var psel: Array[String] = mesh_builder.get_selected_object_ids()
			if oid.is_empty() or psel.size() < 2:
				_show_toast("Parent requires 2+ selected objects (Active orange = Parent, Cyan = Child)", Color(1.0, 0.72, 0.28))
				return
			var pcount: int = 0
			for cid in psel:
				if cid != oid:
					network.send_command("parent_object", cid, {"parent_id": oid})
					pcount += 1
			_show_toast("Parented %d object(s) -> '%s'" % [pcount, oid], Color(0.32, 0.96, 0.78))
		"clear_parent":
			if oid.is_empty():
				_show_toast("Select an object first to Unparent", Color(1.0, 0.72, 0.28))
				return
			var usel: Array[String] = mesh_builder.get_selected_object_ids()
			if usel.is_empty():
				usel = [oid]
			for uid in usel:
				network.send_command("parent_object", uid, {"parent_id": ""})
			_show_toast("Cleared parent on %d object(s)" % usel.size(), Color(0.36, 0.88, 1.0))
		"add_bool_cyl":
			if oid.is_empty():
				_show_toast("Boolean Cutter requires a selected target Mesh object first", Color(1.0, 0.72, 0.28))
				return
			if _in_edit_mode:
				_show_toast("Switch to Object Mode before adding a live Boolean Cutter", Color(1.0, 0.72, 0.28))
				return
			network.send_command("add_boolean_cutter", oid, {"primitive": "cylinder", "operation": "DIFFERENCE"})
			_show_toast("Added Boolean Cutter on '%s' — grab the crimson cylinder to carve live!" % oid, Color(0.32, 0.96, 0.78))
		"apply_transforms":
			if not oid.is_empty():
				network.send_command("apply_transforms", oid, {"location": false, "rotation": true, "scale": true})
		"linked_duplicate":
			if oid.is_empty():
				_show_toast("Select an object first", Color(1.0, 0.72, 0.28))
				return
			if _in_edit_mode or _selection_mode != "object":
				_handle_quick_action("duplicate")
			else:
				network.send_command("linked_duplicate", oid, {"selection_mode": "object"})
		"select_edge_loop":
			if oid.is_empty() or _selection_mode == "object":
				_show_toast("Enter Edit Mode and select an Edge first to Select Edge Loop", Color(1.0, 0.72, 0.28))
				return
			network.send_command("select_edge_loop", oid, mesh_builder.get_selection_params())
		"toggle_scope":
			_toggle_isolate_scope()
		"arrange_cockpit":
			var arranged: Array[String] = window_mgr.arrange_cockpit_arc(cam_xf)
			_show_toast("Arranged Cockpit Arc (%d panels)" % arranged.size(), Color(0.32, 0.94, 1.0))
		"level_horizon":
			vr_rig.level_horizon()
			_show_toast("Horizon Leveled to World UP", Color(0.32, 0.96, 0.78))
		"frame_selected":
			var target_aabb: AABB = _compute_frame_target_aabb()
			if _is_vr_mode:
				vr_rig.frame_selected(target_aabb)
			else:
				var ctr: Vector3 = target_aabb.get_center()
				var dist: float = maxf(1.4, target_aabb.size.length() * 1.35)
				var fxf := Transform3D(Basis.IDENTITY, ctr + Vector3(0.0, dist * 0.38, dist)).looking_at(ctr, Vector3.UP)
				desktop_ctrl.snap_to_world_transform(fxf)
			_show_toast("Framed Selection [F]", Color(1.0, 0.86, 0.28))
		"open_windows":
			window_mgr.set_panel_visible("workspace_palette", true)
			workspace_palette.open_windows_page()
		"open_settings":
			window_mgr.set_panel_visible("workspace_palette", true)
			workspace_palette.open_settings_page()
		"toggle_sym_x":
			transform_gizmo.symmetry_x = not transform_gizmo.symmetry_x
			_sync_uv_paint_symmetry()
			if vr_rig.input_router != null:
				vr_rig.input_router.update_diegetic_status(_selection_mode, transform_gizmo.snap_enabled, transform_gizmo.get_symmetry_summary(), spatial_env.passthrough_enabled)
			_show_toast("Symmetry: %s" % transform_gizmo.get_symmetry_summary(), Color(0.40, 0.90, 1.0))
		"toggle_sym_y":
			transform_gizmo.symmetry_y = not transform_gizmo.symmetry_y
			_sync_uv_paint_symmetry()
			if vr_rig.input_router != null:
				vr_rig.input_router.update_diegetic_status(_selection_mode, transform_gizmo.snap_enabled, transform_gizmo.get_symmetry_summary(), spatial_env.passthrough_enabled)
			_show_toast("Symmetry: %s" % transform_gizmo.get_symmetry_summary(), Color(0.40, 0.90, 1.0))
		"toggle_sym_z":
			transform_gizmo.symmetry_z = not transform_gizmo.symmetry_z
			_sync_uv_paint_symmetry()
			if vr_rig.input_router != null:
				vr_rig.input_router.update_diegetic_status(_selection_mode, transform_gizmo.snap_enabled, transform_gizmo.get_symmetry_summary(), spatial_env.passthrough_enabled)
			_show_toast("Symmetry: %s" % transform_gizmo.get_symmetry_summary(), Color(0.40, 0.90, 1.0))
		"toggle_timeline":
			spatial_timeline.toggle_board(cam_xf)
		"play_pause":
			spatial_timeline.toggle_play_pause()
		"insert_keyframe":
			if oid.is_empty():
				_show_toast("Select an object or pose bone first to Insert Keyframe", Color(1.0, 0.72, 0.28))
				return
			var ik_params: Dictionary = {"frame": spatial_timeline.frame_current}
			if _is_selected_object_armature() and _active_blender_ui_mode == "pose" and not armature_mgr.active_bone_name.is_empty():
				ik_params["bone_name"] = armature_mgr.active_bone_name
			network.send_command("insert_keyframe", oid, ik_params)
		"toggle_autokey":
			spatial_timeline.toggle_auto_key()
		"toggle_onion":
			spatial_timeline.toggle_onion_skin(oid)
		"join_or_parent":
			if _in_edit_mode or _selection_mode != "object":
				_show_toast("Switch to Object Mode to Join or Parent", Color(1.0, 0.72, 0.28))
				return
			var sel_jp: Array[String] = mesh_builder.get_selected_object_ids()
			if oid.is_empty() or sel_jp.size() < 2:
				_show_toast("Multi-select 2+ objects first (Active = Target/Parent)", Color(1.0, 0.72, 0.28))
				return
			var all_meshes: bool = true
			for jid in sel_jp:
				if str(mesh_builder.get_object_meta(jid).get("obj_type", "MESH")).to_upper() != "MESH":
					all_meshes = false
					break
			if all_meshes:
				network.send_command("join_objects", oid, {"selection_mode": "object", "source_ids": sel_jp})
			else:
				for jid in sel_jp:
					if jid != oid:
						network.send_command("parent_object", jid, {"parent_id": oid})
		"origin_to_geometry":
			if not oid.is_empty():
				network.send_command("origin_to_geometry", oid, {})
		"shade_toggle":
			if not oid.is_empty():
				network.send_command("shade_toggle", oid, mesh_builder.get_selection_params())
		"snap_to_grid":
			if not oid.is_empty():
				var snap_p: Dictionary = mesh_builder.get_selection_params()
				snap_p["step"] = transform_gizmo.snap_grid_step
				network.send_command("snap_to_grid", oid, snap_p)
		"toggle_outliner":
			var opnl := window_mgr.get_panel("outliner")
			if opnl != null:
				if window_mgr.is_panel_visible("outliner"):
					window_mgr.set_panel_visible("outliner", false)
				else:
					var fwd_o: Vector3 = -cam_xf.basis.z
					fwd_o.y = 0.0
					fwd_o = fwd_o.normalized() if fwd_o.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
					var right_o: Vector3 = cam_xf.basis.x
					right_o.y = 0.0
					right_o = right_o.normalized() if right_o.length() > 0.01 else Vector3.RIGHT
					opnl.global_position = cam_xf.origin + fwd_o * 0.90 - right_o * 0.42 + Vector3(0.0, 0.04, 0.0)
					opnl.look_at(cam_xf.origin, Vector3.UP)
					opnl.rotate_object_local(Vector3.UP, PI)
					opnl.is_pinned = true
					window_mgr.set_panel_visible("outliner", true)
		"toggle_transform_space":
			transform_gizmo.orientation = "local" if transform_gizmo.orientation != "local" else "global"
			_sync_context_dock_ui()
			_show_toast("Transform Space: %s" % transform_gizmo.orientation.to_upper(), Color(0.36, 0.90, 1.0))
		"weight_cycle_group":
			if not oid.is_empty():
				network.send_command("weight_set_active_group", oid, {"cycle": true})
		"weight_normalize_all", "weight_mirror", "weight_auto_weights", "weight_blur_all", "weight_gradient", "weight_clean", "weight_limit_total":
			if not oid.is_empty():
				network.send_command(action_id, oid, {})
		"delete_keyframe":
			if oid.is_empty():
				_show_toast("Select an animated object first to Delete Keyframe", Color(1.0, 0.72, 0.28))
				return
			network.send_command("delete_keyframe", oid, {"frame": spatial_timeline.frame_current})
		"cycle_interp":
			if oid.is_empty():
				_show_toast("Select an animated object first to change Keyframe Interpolation", Color(1.0, 0.72, 0.28))
				return
			network.send_command("set_keyframe_interpolation", oid, {"frame": spatial_timeline.frame_current})
		"copy_pose":
			if oid.is_empty():
				_show_toast("Select an Armature in Pose Mode first to Copy Pose", Color(1.0, 0.72, 0.28))
				return
			network.send_command("copy_pose", oid, {})
		"paste_pose":
			if oid.is_empty():
				_show_toast("Select an Armature in Pose Mode first to Paste Pose", Color(1.0, 0.72, 0.28))
				return
			network.send_command("paste_pose", oid, {})
		"paste_pose_mirror":
			if oid.is_empty():
				_show_toast("Select an Armature in Pose Mode first (Copy Pose, then Paste Mirrored)", Color(1.0, 0.72, 0.28))
				return
			network.send_command("paste_pose", oid, {"mirror": true})
			_show_toast("Pasted Mirrored Pose on '%s'" % oid, Color(0.32, 0.96, 0.78))
		"paste_pose_world":
			if oid.is_empty():
				_show_toast("Select an Armature in Pose Mode first to Paste World Pose", Color(1.0, 0.72, 0.28))
				return
			network.send_command("paste_pose", oid, {"world_space": true})
		"convert_rotation_mode":
			if not oid.is_empty():
				network.send_command("convert_rotation_mode", oid, {"mode": "QUATERNION", "bake": false})
		"step_frame_prev":
			spatial_timeline.frame_current = maxi(spatial_timeline.frame_start, spatial_timeline.frame_current - 1)
			network.send_command("set_frame", "", {"frame": spatial_timeline.frame_current})
			_sync_context_dock_ui()
		"step_frame_next":
			spatial_timeline.frame_current = mini(spatial_timeline.frame_end, spatial_timeline.frame_current + 1)
			network.send_command("set_frame", "", {"frame": spatial_timeline.frame_current})
			_sync_context_dock_ui()
		"add_node_browser":
			if not oid.is_empty():
				var fwd_n: Vector3 = -cam_xf.basis.z
				fwd_n = fwd_n.normalized() if fwd_n.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
				if node_graph.owner_object_id != oid or not node_graph.visible:
					network.send_command("unpack_node_tree", oid, {"tree_kind": node_graph.tree_kind})
				node_graph.open_add_node_browser(cam_xf.origin + fwd_n * 0.92)
		"remove_node":
			if not oid.is_empty():
				var rem_nm: String = node_graph.get_last_removable_node_name()
				if not rem_nm.is_empty():
					network.send_command("remove_node", oid, {"tree_kind": node_graph.tree_kind, "node_name": rem_nm})
		"node_mute", "node_group", "node_reroute", "node_frame":
			if not oid.is_empty():
				network.send_command(action_id, oid, {"tree_kind": node_graph.tree_kind})
		"node_cat_input":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": node_graph.tree_kind, "idname": "GeometryNodeObjectInfo" if node_graph.tree_kind == "GEOMETRY" else "ShaderNodeTexCoord"})
		"node_cat_shader":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": node_graph.tree_kind, "idname": "GeometryNodeSetMaterial" if node_graph.tree_kind == "GEOMETRY" else "ShaderNodeBsdfPrincipled"})
		"node_cat_texture":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": node_graph.tree_kind, "idname": "ShaderNodeTexNoise"})
		"node_cat_math":
			if not oid.is_empty():
				network.send_command("add_node", oid, {"tree_kind": node_graph.tree_kind, "idname": "ShaderNodeMath"})
		"add_cube":
			_request_add_primitive("cube")
		"add_quad_sphere":
			_request_add_primitive("quad_sphere")
		"snap_to_camera":
			var cam_id: String = mesh_builder.get_active_or_first_camera_name()
			if not cam_id.is_empty():
				mesh_builder.set_camera_proxy_hidden(cam_id, true)
			var cxf: Transform3D = world_root.global_transform * mesh_builder.get_camera_world_transform_by_name(cam_id)
			desktop_ctrl.snap_to_world_transform(cxf)
			desktop_ctrl.set_camera_view_active(not cam_id.is_empty())
		_:
			if action_id.begins_with("sculpt_brush:"):
				var sb_name: String = action_id.substr(13).to_lower()
				if vr_rig != null:
					vr_rig.set_sculpt_brush(sb_name)
				_show_toast("Sculpt Brush: %s" % sb_name.capitalize(), Color(0.98, 0.44, 0.68))
				return
			if action_id.begins_with("sculpt_face_set:"):
				var fs_act: String = action_id.substr(16).to_lower()
				if oid.is_empty():
					_show_toast("Select a mesh for Sculpt Face Sets", Color(1.0, 0.72, 0.28))
					return
				network.send_command("sculpt_face_set_op", oid, {"action": fs_act, "face_set_id": 1})
				_show_toast("Sculpt Face Set: %s" % fs_act.replace("_", " ").capitalize(), Color(0.42, 0.88, 0.96))
				return
			if action_id.begins_with("gp3_sculpt:"):
				var g_brush: String = action_id.substr(11).to_lower()
				var gp_center: Vector3 = vr_rig.get_camera_world_transform().origin if (_is_vr_mode and vr_rig != null) else Vector3.ZERO
				network.send_command("gp3_sculpt_stroke", oid, {"brush": g_brush, "center": [gp_center.x, gp_center.y, gp_center.z], "radius": 1.2, "strength": 0.5})
				_show_toast("GP3 Stroke Sculpt: %s" % g_brush.capitalize(), Color(1.0, 0.84, 0.28))
				return
			if action_id.begins_with("gp3_edit:"):
				var g_act: String = action_id.substr(9).to_lower()
				network.send_command("gp3_edit_points", oid, {"action": g_act, "stroke_index": -1})
				_show_toast("GP3 Stroke Edit: %s" % g_act.capitalize(), Color(1.0, 0.84, 0.28))
				return
			if action_id.begins_with("weight_mode:"):
				var wm: String = action_id.substr(12).to_upper()
				uv_paint.weight_mode = wm
				_sync_context_dock_ui()
				_show_toast("Weight Brush Mode: %s" % wm, Color(1.0, 0.78, 0.24))
				return
			if action_id.begins_with("paint_color:"):
				var hex_s: String = action_id.substr(12).strip_edges()
				if uv_paint != null and Color.html_is_valid(hex_s):
					var pcol: Color = Color.html(hex_s)
					uv_paint.brush_color = pcol
					_show_toast("3D Paint Color: #%s" % hex_s.to_upper(), pcol)
				return
			if action_id.begins_with("bone_part:"):
				var bp: String = action_id.substr(10).to_lower()
				if not oid.is_empty():
					armature_mgr.set_active_bone(oid, armature_mgr.active_bone_name, bp)
					if mesh_builder != null:
						mesh_builder.apply_local_bone_selection_visual(oid, armature_mgr.active_bone_name, bp)
					network.send_command("select_bone", oid, {"bone_name": armature_mgr.active_bone_name, "part": bp})
					if workspace_palette != null:
						workspace_palette.sync_armature_dock_state(bp, armature_mgr.is_armature_x_mirror(oid))
				return
			# Route Blender Edit-Armature hotkeys (E, Subdivide, X, Shift+D) to bone ops when editing an Armature!
			if _is_selected_object_armature() and _in_edit_mode:
				if action_id == "extrude":
					_handle_v2_action("extrude_bone")
					return
				if action_id == "subdivide":
					_handle_v2_action("subdivide_bone")
					return
				if action_id == "delete":
					_handle_v2_action("delete_bone")
					return
				if action_id == "duplicate":
					_handle_v2_action("duplicate_bone")
					return
			_handle_quick_action(action_id)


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


func _resolve_active_radial_context_kind() -> String:
	if node_graph != null and node_graph.visible:
		return "nodes"
	if _active_blender_ui_mode == "weight_paint" or (uv_paint != null and uv_paint.active_mode == "weight_paint"):
		return "weight_paint"
	if _active_blender_ui_mode == "sculpt" or _active_tool == "sculpt" or _active_tool.begins_with("sculpt_"):
		return "sculpt"
	if _active_blender_ui_mode == "texture_paint" or _active_tool == "texture_paint" or (uv_paint != null and uv_paint.active_mode == "texture_paint"):
		return "paint"
	# Keep full Edit / Armature radial actions available even while Orb Select is active!
	if _is_selected_object_armature() and (_in_edit_mode or _active_blender_ui_mode == "edit"):
		return "armature_edit"
	if _is_selected_object_armature() and (_active_blender_ui_mode == "pose" or _active_tool == "pose"):
		return "armature_pose"
	if _in_edit_mode or _active_blender_ui_mode == "edit":
		return "edit"
	if _active_tool == "orb_select":
		return "orb_select"
	if _active_blender_ui_mode == "animation" or (spatial_timeline != null and spatial_timeline.visible) or _active_tool == "pose":
		return "animation"
	if not _selected_object_id.is_empty():
		return "object"
	return vr_rig.get_hovered_context_kind()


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

	_active_blender_ui_mode = ui_mode
	_in_edit_mode = (ui_mode == "edit")
	if ui_mode == "edit" and sel_type != "ARMATURE":
		if _selection_mode != edit_comp:
			_set_selection_mode(edit_comp)
			topo_overlay.set_selection_mode(edit_comp)
	elif _selection_mode != "object" and ui_mode != "weight_paint":
		_set_selection_mode("object")

	var is_wp: bool = (ui_mode == "weight_paint")
	topo_overlay.set_weight_overlay_enabled(is_wp)
	mesh_builder.set_active_bone_highlight(is_wp or ui_mode == "animation")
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
	if uv_paint != null:
		uv_paint.set_paint_mode("weight_paint" if on_wp else "", wp_oid if on_wp else "")
	if topo_overlay != null:
		topo_overlay.set_weight_overlay_enabled(on_wp)
	if mesh_builder != null:
		mesh_builder.set_active_bone_highlight(on_wp)
		mesh_builder.set_weight_paint_visual_mode(on_wp)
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
		uv_paint.target_object_id = active_id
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


func _on_subobject_scale_vec_requested(object_id: String, scale_vec: Vector3, record_undo: bool) -> void:
	if not network.is_connected_and_ready():
		return
	var params: Dictionary = mesh_builder.get_selection_params()
	params["scale_vec"] = [scale_vec.x, scale_vec.y, scale_vec.z]
	params["scale_factor"] = (scale_vec.x + scale_vec.y + scale_vec.z) / 3.0
	params["record_undo"] = record_undo
	_apply_edit_subobject_modifiers(params)
	network.send_command("scale_elements", object_id, params)


func _on_subobject_rotate_requested(object_id: String, delta_rot: Quaternion, record_undo: bool) -> void:
	if not network.is_connected_and_ready():
		return
	var q: Quaternion = delta_rot.normalized()
	var params: Dictionary = mesh_builder.get_selection_params()
	params["delta_rot"] = [q.x, q.y, q.z, q.w]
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
		"open_network":
			_handle_v2_action("open_network")
		"insert_keyframe", "play_pause", "toggle_timeline", "toggle_autokey", "toggle_onion":
			_handle_v2_action(action_name)
		"toggle_portal":
			if blender_portal.is_portal_open:
				blender_portal.close_portal()
				network.send_command("portal_stop")
				_show_toast("Closed Live Blender Window Portal", Color(0.68, 0.78, 0.88))
			else:
				var cam_xf: Transform3D = vr_rig.get_camera_world_transform() if _is_vr_mode else desktop_ctrl.get_camera_world_transform()
				blender_portal.open_in_front_of(cam_xf)
				network.send_command("portal_start", "", {"fps": 10.0, "max_width": 1280})
				_show_toast("Opening Live Blender Window Portal beside you in VR...", Color(0.32, 0.92, 0.84))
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
	if _dep_status_lbl == null:
		return
	var b_ok: bool = bool(deps.get("blender_found", false))
	var p_ok: bool = bool(deps.get("python_found", false))
	var s_ok: bool = bool(deps.get("scripts_found", false))
	var b_tag: String = "Blender: Found (%s)" % str(deps.get("blender_path", "")).get_file() if b_ok else "Blender: Missing (5.3+ required)"
	var p_src: String = "Bundled w/ Blender" if str(deps.get("python_source", "")) == "blender_bundled" else "System Python"
	var p_tag: String = "Relay Runtime: %s" % p_src if p_ok else "Relay Runtime: Python Missing"
	if not s_ok:
		_dep_status_lbl.text = "Remote-Only Client Mode (local relay_server/ not bundled here)"
		_dep_status_lbl.add_theme_color_override(&"font_color", Color(0.82, 0.80, 0.62))
	elif b_ok and p_ok:
		_dep_status_lbl.text = "%s • %s" % [b_tag, p_tag]
		_dep_status_lbl.add_theme_color_override(&"font_color", Color(0.32, 0.94, 0.68))
	else:
		_dep_status_lbl.text = "%s • %s\n%s" % [b_tag, p_tag, local_stack.get_install_hint_text()]
		_dep_status_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.72, 0.30))
	if _dep_setup_row != null:
		_dep_setup_row.visible = s_ok and (not b_ok or not p_ok)
	if _local_start_btn != null:
		_local_start_btn.visible = s_ok
		_local_start_btn.disabled = not (b_ok and p_ok and s_ok)
	_refresh_connection_role_ui()


func _is_client_only_build() -> bool:
	return _client_only_override or LocalStackManager.is_standalone_vr_client()


func _get_role_mode() -> int:
	if _is_client_only_build():
		return 2
	return _role_option.selected if _role_option != null else 0


func _is_cloud_host_role() -> bool:
	return _get_role_mode() == 1


func _is_host_role_selected() -> bool:
	return _get_role_mode() != 2


func _get_share_relay_url() -> String:
	if _is_cloud_host_role():
		var cloud_u: String = _url_edit.text.strip_edges() if _url_edit != null else ""
		return cloud_u if not cloud_u.is_empty() else "wss://spatialblend-relay.fly.dev"
	var port: int = local_stack.parse_port_from_url(_url_edit.text) if (local_stack != null and _url_edit != null) else 8765
	var scheme: String = "wss" if (_tls_encrypt_check == null or _tls_encrypt_check.button_pressed) else "ws"
	var ip: String = "127.0.0.1" if (_local_only_check != null and _local_only_check.button_pressed) else LocalStackManager.get_primary_lan_ip()
	return "%s://%s:%d" % [scheme, ip, port]


func _get_share_invite_text() -> String:
	var u: String = _get_share_relay_url()
	var rm: String = _room_edit.text.strip_edges() if _room_edit != null else DEFAULT_ROOM
	var pw: String = _password_edit.text.strip_edges() if _password_edit != null else ""
	if pw.is_empty():
		return "Relay: %s | Room: %s" % [u, rm]
	return "Relay: %s | Room: %s | Password: %s" % [u, rm, pw]


func _get_security_status_text() -> String:
	var u: String = _url_edit.text.strip_edges().to_lower() if _url_edit != null else DEFAULT_RELAY_URL
	var is_local: bool = LocalStackManager.is_local_relay_url(u)
	var pw_on: bool = (_password_edit != null and not _password_edit.text.strip_edges().is_empty())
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
	if _url_edit != null:
		_url_edit.text = parsed_url
	if not parsed_room.is_empty() and _room_edit != null:
		_room_edit.text = parsed_room
	if not parsed_pw.is_empty() and _password_edit != null:
		_password_edit.text = parsed_pw
	if _tls_self_signed_check != null and not LocalStackManager.is_local_relay_url(parsed_url):
		_tls_self_signed_check.set_pressed_no_signal(false)
	_refresh_connection_role_ui()
	return true


func _refresh_connection_role_ui() -> void:
	var client_only: bool = _is_client_only_build()
	if client_only and _role_option != null and _role_option.item_count >= 3:
		_role_option.select(2)
		_role_option.disabled = true
	elif _role_option != null:
		_role_option.disabled = false
	var mode_idx: int = _get_role_mode()
	var is_host: bool = (mode_idx != 2)
	var is_local_host: bool = (mode_idx == 0)
	var is_cloud_host: bool = (mode_idx == 1)
	var local_only: bool = _local_only_check != null and _local_only_check.button_pressed
	var running: bool = local_stack != null and local_stack.is_stack_running()

	if mode_idx != _prev_role_mode:
		_prev_role_mode = mode_idx
		if _url_edit != null:
			if (is_cloud_host or not is_host) and LocalStackManager.is_local_relay_url(_url_edit.text):
				_url_edit.text = "wss://spatialblend-relay.fly.dev"
			elif is_local_host and not LocalStackManager.is_local_relay_url(_url_edit.text):
				_url_edit.text = DEFAULT_RELAY_URL
		if _tls_self_signed_check != null:
			_tls_self_signed_check.set_pressed_no_signal(is_local_host)

	var url_now: String = _url_edit.text.strip_edges() if _url_edit != null else DEFAULT_RELAY_URL
	var is_local_url: bool = LocalStackManager.is_local_relay_url(url_now)
	if _local_only_check != null:
		_local_only_check.visible = is_local_host
	if _local_row != null:
		_local_row.visible = is_host
	if _local_start_btn != null:
		if running:
			_local_start_btn.text = "Stop Cloud Host" if is_cloud_host else "Stop Host Studio"
		else:
			_local_start_btn.text = "Start Cloud Host (Blender -> Relay)" if is_cloud_host else "Start Host Studio (Relay + Blender)"
	if _share_url_row != null:
		_share_url_row.visible = (is_local_host and not local_only) or is_cloud_host
	if _share_url_lbl != null:
		if is_cloud_host:
			var rm_txt: String = _room_edit.text.strip_edges() if _room_edit != null else DEFAULT_ROOM
			_share_url_lbl.text = "Cloud Invite: %s • %s" % [_get_share_relay_url(), rm_txt]
		else:
			_share_url_lbl.text = "LAN URL (Same Wi-Fi Only): %s" % _get_share_relay_url()
	if _copy_url_btn != null:
		_copy_url_btn.text = "Copy Invite" if is_cloud_host else "Copy LAN URL"
	if _paste_invite_btn != null:
		_paste_invite_btn.visible = (mode_idx == 2)
	if _url_edit != null:
		_url_edit.editable = (not is_local_host) or (not local_only)
		_url_edit.placeholder_text = "wss://spatialblend-relay.fly.dev" if not is_local_host else "wss://127.0.0.1:8765"
	if _password_edit != null:
		_password_edit.placeholder_text = "Room Password (auto)" if is_cloud_host else ("Host Password (opt)" if is_local_host else "Enter Room Password")
	if _tls_encrypt_check != null:
		_tls_encrypt_check.visible = is_local_host
	if _tls_self_signed_check != null:
		_tls_self_signed_check.visible = is_local_url or _tls_self_signed_check.button_pressed
		if not is_local_url and url_now.to_lower().begins_with("wss://"):
			_tls_self_signed_check.set_pressed_no_signal(false)
			_tls_self_signed_check.visible = false
	if _sec_status_lbl != null:
		_sec_status_lbl.text = _get_security_status_text()
		var warn_ws: bool = (not is_local_url) and (not url_now.to_lower().begins_with("wss://"))
		_sec_status_lbl.add_theme_color_override(&"font_color", Color(1.0, 0.70, 0.28) if warn_ws else Color(0.54, 0.88, 0.78))
	_sync_network_panel_ui()


func _sync_network_panel_ui() -> void:
	if network_panel == null:
		return
	var deps: Dictionary = local_stack.get_last_dependencies() if local_stack != null else {}
	var status_txt: String = _status_pill.text if _status_pill != null else "Offline"
	var dep_txt: String = _dep_status_lbl.text if _dep_status_lbl != null else ""
	var client_only: bool = _is_client_only_build()
	network_panel.sync_state({
		"client_only": client_only,
		"role_mode": _get_role_mode(),
		"is_host": _is_host_role_selected(),
		"is_session_host": network != null and network.is_session_host,
		"is_vr_mode": _is_vr_mode,
		"local_only": _local_only_check != null and _local_only_check.button_pressed,
		"connected": network != null and network.is_connected_and_ready(),
		"connecting": network != null and network.is_active_or_connecting() and not network.is_connected_and_ready(),
		"security_status": _get_security_status_text(),
		"stack_running": (not client_only) and local_stack != null and local_stack.is_stack_running(),
		"stack_available": (not client_only) and bool(deps.get("scripts_found", false)),
		"stack_ready": (not client_only) and bool(deps.get("ready", false)),
		"status_text": status_txt,
		"dep_text": dep_txt,
		"share_url": _get_share_relay_url(),
		"relay_url": _url_edit.text if _url_edit != null else DEFAULT_RELAY_URL,
		"room": _room_edit.text if _room_edit != null else DEFAULT_ROOM,
		"display_name": _name_edit.text if _name_edit != null else "Artist",
		"password": _password_edit.text if _password_edit != null else "",
		"tls_encrypt": _tls_encrypt_check == null or _tls_encrypt_check.button_pressed,
		"tls_self_signed": _tls_self_signed_check == null or _tls_self_signed_check.button_pressed,
		"self_muted": voice_chat.is_self_muted() if voice_chat != null else true,
		"self_speaking": voice_chat.is_self_speaking() if voice_chat != null else false,
		"avatar_scale": _local_avatar_scale,
		"users": _build_logged_in_users_snapshot(),
	})


func _build_logged_in_users_snapshot() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	if peer_presence == null:
		return out
	for u in peer_presence.get_peer_list():
		var pid: String = str(u.get("peer_id", ""))
		if pid.is_empty():
			continue
		var entry: Dictionary = u.duplicate()
		entry["ui_hidden"] = _hidden_peer_ui.has(pid)
		entry["voice_muted"] = voice_chat.is_peer_muted(pid) if voice_chat != null else false
		entry["speaking"] = voice_chat.is_peer_speaking(pid) if voice_chat != null else false
		out.append(entry)
	return out


func _set_self_voice_muted(muted: bool) -> void:
	if voice_chat != null:
		voice_chat.set_self_muted(muted)
	_refresh_logged_in_users_ui(true)
	_show_toast("Voice Mic: Muted" if muted else "Voice Mic: LIVE", Color(0.70, 0.80, 0.90) if muted else Color(0.30, 0.96, 0.70))


func _set_peer_ui_hidden(peer_id: String, hidden: bool) -> void:
	if peer_id.is_empty():
		return
	if hidden:
		_hidden_peer_ui[peer_id] = true
	else:
		_hidden_peer_ui.erase(peer_id)
	if peer_presence != null:
		peer_presence.set_peer_ui_hidden(peer_id, hidden)
	if window_mgr != null:
		window_mgr.set_peer_ui_hidden(peer_id, hidden)
	if render_lookdev != null:
		render_lookdev.set_peer_ui_hidden(peer_id, hidden)
	if spatial_env != null:
		spatial_env.set_peer_ui_hidden(peer_id, hidden)
	_refresh_logged_in_users_ui(true)
	var pname: String = peer_presence.get_peer_name(peer_id) if peer_presence != null else peer_id
	_show_toast("%s UI: %s" % [pname, "Hidden" if hidden else "Shown"], Color(0.84, 0.88, 0.96))


func _set_peer_voice_muted(peer_id: String, muted: bool) -> void:
	if peer_id.is_empty():
		return
	if voice_chat != null:
		voice_chat.set_peer_muted(peer_id, muted)
	_refresh_logged_in_users_ui(true)
	var pname: String = peer_presence.get_peer_name(peer_id) if peer_presence != null else peer_id
	_show_toast("%s Voice: %s" % [pname, "Muted" if muted else "Unmuted"], Color(0.84, 0.88, 0.96))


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
	var users: Array[Dictionary] = _build_logged_in_users_snapshot()
	var self_muted: bool = voice_chat.is_self_muted() if voice_chat != null else true
	var self_speaking: bool = voice_chat.is_self_speaking() if voice_chat != null else false
	var my_name: String = _name_edit.text if _name_edit != null else "Artist"

	if _desktop_users_count_lbl != null:
		_desktop_users_count_lbl.text = "%d remote • %d total" % [users.size(), users.size() + 1]
	if _desktop_self_user_lbl != null:
		var spk_tag: String = " • LIVE" if (self_speaking and not self_muted) else ""
		_desktop_self_user_lbl.text = "You (%s)%s" % [my_name, spk_tag]
	if _desktop_self_mute_btn != null:
		_desktop_self_mute_btn.set_pressed_no_signal(self_muted)
		_desktop_self_mute_btn.text = "Mic: Muted" if self_muted else "Mic: LIVE"
		_apply_desktop_voice_btn_style(_desktop_self_mute_btn, not self_muted, false)

	var sig_parts: Array[String] = []
	var local_is_host: bool = network != null and network.is_session_host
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
	var list_changed: bool = force or (sig != _last_users_ui_sig)
	_last_users_ui_sig = sig

	if list_changed and _desktop_users_list_box != null:
		for ch in _desktop_users_list_box.get_children():
			_desktop_users_list_box.remove_child(ch)
			ch.queue_free()
		if users.is_empty():
			var empty_lbl := Label.new()
			empty_lbl.name = "DesktopEmptyUsersLabel"
			empty_lbl.text = "No other users currently in room"
			empty_lbl.add_theme_font_size_override(&"font_size", 11)
			empty_lbl.add_theme_color_override(&"font_color", Color(0.60, 0.70, 0.82))
			_desktop_users_list_box.add_child(empty_lbl)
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
				_desktop_users_list_box.add_child(row)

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
				_apply_desktop_voice_btn_style(ui_btn, not ui_hidden, ui_hidden)
				ui_btn.toggled.connect(_on_desktop_user_ui_toggled.bind(pid))
				row.add_child(ui_btn)

				var mute_btn := Button.new()
				mute_btn.name = "DesktopUserMuteBtn_" + safe_pid
				mute_btn.toggle_mode = true
				mute_btn.button_pressed = v_muted
				mute_btn.text = "Muted" if v_muted else "Mute"
				mute_btn.custom_minimum_size = Vector2(54, 24)
				mute_btn.add_theme_font_size_override(&"font_size", 10)
				_apply_desktop_voice_btn_style(mute_btn, not v_muted, v_muted)
				mute_btn.toggled.connect(_on_desktop_user_mute_toggled.bind(pid))
				row.add_child(mute_btn)

				if local_is_host and not peer_is_host:
					var kick_btn := Button.new()
					kick_btn.name = "DesktopUserKickBtn_" + safe_pid
					kick_btn.text = "Kick"
					kick_btn.custom_minimum_size = Vector2(54, 24)
					kick_btn.add_theme_font_size_override(&"font_size", 10)
					_apply_desktop_voice_btn_style(kick_btn, false, true)
					kick_btn.pressed.connect(_on_desktop_user_kick_pressed.bind(pid, kick_btn))
					row.add_child(kick_btn)

	_sync_network_panel_ui()


func _on_desktop_user_ui_toggled(on: bool, target_pid: String) -> void:
	_set_peer_ui_hidden(target_pid, on)


func _on_desktop_user_mute_toggled(on: bool, target_pid: String) -> void:
	_set_peer_voice_muted(target_pid, on)


func _on_desktop_user_kick_pressed(target_pid: String, btn: Button) -> void:
	var now_ms: int = Time.get_ticks_msec()
	var deadline: int = int(_desktop_kick_confirm_deadline.get(target_pid, 0))
	if now_ms <= deadline:
		_desktop_kick_confirm_deadline.erase(target_pid)
		_on_kick_peer_requested(target_pid)
	else:
		_desktop_kick_confirm_deadline[target_pid] = now_ms + 3500
		if is_instance_valid(btn):
			btn.text = "Confirm?"


func _on_kick_peer_requested(target_pid: String) -> void:
	if network == null or not network.is_session_host or target_pid == network.peer_id:
		return
	var pname: String = peer_presence.get_peer_name(target_pid) if peer_presence != null else target_pid
	network.send_kick_peer(target_pid, "Removed by session host")
	_show_toast("Kicking %s..." % pname, Color(1.0, 0.52, 0.32))


func set_local_avatar_scale(new_scale: float) -> void:
	var safe_scale: float = new_scale if is_finite(new_scale) else 1.0
	var clamped: float = clampf(safe_scale, 0.1, 10.0)
	_local_avatar_scale = clamped
	if _is_vr_mode and vr_rig != null:
		vr_rig.set_avatar_scale(clamped)
	if _desktop_avatar_scale_lbl != null:
		_desktop_avatar_scale_lbl.text = "Avatar Scale: %.2fx" % clamped
	if _desktop_avatar_scale_slider != null:
		_desktop_avatar_scale_slider.set_value_no_signal(clamped)
	_sync_network_panel_ui()
	_publish_local_presence(true)


func _on_presence_received(presence: Dictionary) -> void:
	peer_presence.update_presence(presence)
	_refresh_logged_in_users_ui(false)


func _on_start_local_studio_pressed() -> void:
	if _is_client_only_build():
		_show_toast("Standalone VR builds are Client-only — join a PC Host.", Color(1.0, 0.78, 0.34))
		return
	if local_stack == null:
		return
	if local_stack.is_stack_running():
		_local_stack_launch_seq += 1
		if network.is_active_or_connecting():
			network.disconnect_from_relay()
			if _connect_btn != null:
				_connect_btn.text = "Connect"
		local_stack.stop_local_stack()
		return
	var show_gui: bool = _local_gui_check != null and _local_gui_check.button_pressed
	var pw: String = _password_edit.text.strip_edges() if _password_edit != null else ""

	var res: Dictionary
	var is_cloud: bool = _is_cloud_host_role()
	if is_cloud:
		var cloud_url: String = _url_edit.text.strip_edges() if _url_edit != null else ""
		if cloud_url.is_empty() or LocalStackManager.is_local_relay_url(cloud_url):
			_show_toast("Enter your Fly.io wss:// relay URL first (e.g. wss://spatialblend-relay.fly.dev)", Color(1.0, 0.72, 0.25))
			return
		if pw.is_empty():
			pw = LocalStackManager.generate_random_password(12)
			if _password_edit != null:
				_password_edit.text = pw
		var allow_ss_c: bool = _tls_self_signed_check != null and _tls_self_signed_check.button_pressed
		res = local_stack.start_remote_host_blender(cloud_url, _room_edit.text, show_gui, pw, allow_ss_c)
	else:
		var use_tls: bool = _tls_encrypt_check == null or _tls_encrypt_check.button_pressed
		var local_only: bool = _local_only_check != null and _local_only_check.button_pressed
		res = local_stack.start_local_stack(_url_edit.text, _room_edit.text, show_gui, pw, use_tls, local_only)

	if not bool(res.get("ok", false)):
		_refresh_local_stack_ui(local_stack.get_last_dependencies())
		return
	var target_ws: String = str(res.get("relay_url", DEFAULT_RELAY_URL))
	_active_tls_cert_path = str(res.get("tls_cert", ""))
	_active_host_token = str(res.get("host_token", ""))
	_url_edit.text = target_ws
	_refresh_connection_role_ui()
	# Wait briefly for relay/host registration before connecting Godot client cleanly.
	_local_stack_launch_seq += 1
	var launch_seq_id: int = _local_stack_launch_seq
	var timer: SceneTreeTimer = get_tree().create_timer(1.5 if is_cloud else 1.1)
	timer.timeout.connect(func() -> void:
		if launch_seq_id != _local_stack_launch_seq or local_stack == null or not local_stack.is_stack_running():
			return
		var target_url_now: String = _url_edit.text.strip_edges()
		var target_room_now: String = _room_edit.text.strip_edges()
		if _should_reconnect_to_target(target_url_now, target_room_now, _is_host_role_selected()):
			if peer_presence != null:
				peer_presence.clear_all()
			var allow_ss: bool = (_tls_self_signed_check != null and _tls_self_signed_check.button_pressed) and LocalStackManager.is_local_relay_url(target_url_now)
			var cert_arg: String = _active_tls_cert_path if LocalStackManager.is_local_relay_url(target_url_now) else ""
			var err: Error = network.connect_to_room(target_url_now, target_room_now, _name_edit.text, "", pw, cert_arg, allow_ss, _is_host_role_selected(), _active_host_token)
			if err == OK and _connect_btn != null:
				_connect_btn.text = "Cancel Connect"
	)


func _should_reconnect_to_target(target_url: String, target_room: String, want_host: bool) -> bool:
	if network == null or not network.is_active_or_connecting():
		return true
	var cur_url: String = network.relay_url.strip_edges()
	var cur_room: String = network.room_name.strip_edges()
	if cur_url != target_url.strip_edges() or cur_room != target_room.strip_edges():
		return true
	if want_host and not network.claim_host:
		return true
	return false


func _on_connect_button_pressed() -> void:
	if _desktop_kicked_banner != null:
		_desktop_kicked_banner.visible = false
	if network_panel != null:
		network_panel.clear_kicked_banner()
	if network.is_active_or_connecting():
		network.disconnect_from_relay()
		if _connect_btn != null:
			_connect_btn.text = "Connect"
		peer_presence.clear_all()
		_hidden_peer_ui.clear()
		if mesh_builder != null:
			mesh_builder.clear_all_leases()
		if voice_chat != null:
			voice_chat.clear_all()
		if window_mgr != null:
			window_mgr.clear_hidden_peers()
		if render_lookdev != null:
			render_lookdev.clear_hidden_peers()
		if spatial_env != null:
			spatial_env.clear_hidden_peers()
		_refresh_logged_in_users_ui(true)
		_sync_network_panel_ui()
		return
	var target_u: String = _url_edit.text.strip_edges() if _url_edit != null else DEFAULT_RELAY_URL
	var is_local_u: bool = LocalStackManager.is_local_relay_url(target_u)
	if not is_local_u:
		_active_tls_cert_path = ""
	var pw: String = _password_edit.text.strip_edges() if _password_edit != null else ""
	var allow_ss: bool = (_tls_self_signed_check != null and _tls_self_signed_check.button_pressed) and is_local_u
	var err: Error = network.connect_to_room(target_u, _room_edit.text, _name_edit.text, "", pw, _active_tls_cert_path, allow_ss, _is_host_role_selected(), _active_host_token)
	if err == OK and _connect_btn != null:
		_connect_btn.text = "Cancel Connect"
	_sync_network_panel_ui()


func _on_connection_state_changed(label: String) -> void:
	if _connect_btn != null:
		if network.is_connected_and_ready():
			_connect_btn.text = "Disconnect"
		elif network.is_active_or_connecting():
			_connect_btn.text = "Cancel Connect"
		else:
			_connect_btn.text = "Connect"
	if _status_pill == null:
		return
	var host_tag: String = " • Host Online" if network.host_connected else " • No Host"
	var full_status: String = label + (host_tag if network.is_connected_and_ready() else "")
	_status_pill.tooltip_text = full_status
	if network.is_connected_and_ready():
		_status_pill.text = "Host: Live" if network.host_connected else "No Host"
	else:
		_status_pill.text = label
	_status_pill.add_theme_color_override(
		&"font_color",
		Color(0.32, 0.94, 0.68) if network.is_connected_and_ready() else Color(0.95, 0.72, 0.30)
	)
	spatial_palette.set_status_text(full_status)
	_sync_network_panel_ui()


func _on_connected_to_relay(welcome: Dictionary) -> void:
	peer_presence.clear_all()
	_hidden_peer_ui.clear()
	if voice_chat != null:
		voice_chat.clear_all()
		voice_chat.set_local_peer_id(network.peer_id)
	if window_mgr != null:
		window_mgr.clear_hidden_peers()
	if render_lookdev != null:
		render_lookdev.clear_hidden_peers()
	if spatial_env != null:
		spatial_env.clear_hidden_peers()
	var peers: Variant = welcome.get("peers", [])
	if peers is Array:
		for p in peers:
			if p is Dictionary:
				peer_presence.upsert_peer_info(p)

	var leases: Variant = welcome.get("leases", {})
	if leases is Dictionary:
		for oid in leases.keys():
			var l: Variant = leases[oid]
			if l is Dictionary:
				mesh_builder.set_lease_visual(
					str(oid), str(l.get("owner_id", "")), str(l.get("owner_name", "")),
					str(l.get("owner_color", "#FFFFFF")), network.peer_id
				)

	_connect_btn.text = "Disconnect"
	if window_mgr != null:
		window_mgr.set_local_peer_id(network.peer_id)
	if render_lookdev != null:
		render_lookdev.set_local_peer_id(network.peer_id)
	if spatial_env != null:
		spatial_env.set_local_peer_id(network.peer_id)
	_on_connection_state_changed("Connected (%s)" % network.room_name)
	_refresh_logged_in_users_ui(true)
	print("[SpatialBlend] Joined room '%s' as '%s' (host_connected=%s)" % [
		network.room_name, network.display_name, str(network.host_connected)
	])
	_show_toast("Joined room '%s' as %s" % [network.room_name, network.display_name], Color(0.30, 0.92, 0.68))


func _on_disconnected_from_relay(reason: String) -> void:
	peer_presence.clear_all()
	_hidden_peer_ui.clear()
	_desktop_kick_confirm_deadline.clear()
	if voice_chat != null:
		voice_chat.clear_all()
	if window_mgr != null:
		window_mgr.clear_hidden_peers()
	if render_lookdev != null:
		render_lookdev.clear_hidden_peers()
	if spatial_env != null:
		spatial_env.clear_hidden_peers()
	_refresh_logged_in_users_ui(true)
	_show_toast("Disconnected: %s" % reason, Color(1.0, 0.62, 0.28))


func _on_kicked_from_session(reason: String) -> void:
	var clean_reason: String = reason if not reason.strip_edges().is_empty() else "Removed by session host"
	peer_presence.clear_all()
	_hidden_peer_ui.clear()
	_desktop_kick_confirm_deadline.clear()
	if mesh_builder != null:
		mesh_builder.clear_all_leases()
	if voice_chat != null:
		voice_chat.clear_all()
	if window_mgr != null:
		window_mgr.clear_hidden_peers()
	if render_lookdev != null:
		render_lookdev.clear_hidden_peers()
	if spatial_env != null:
		spatial_env.clear_hidden_peers()
	if _connect_btn != null:
		_connect_btn.text = "Connect"
	if _desktop_kicked_banner != null and _desktop_kicked_lbl != null:
		_desktop_kicked_lbl.text = "Removed by session host: %s" % clean_reason
		_desktop_kicked_banner.visible = true
	if _connect_card != null and not _is_vr_mode:
		_connect_card.visible = true
	if _network_config_btn != null and not _is_vr_mode:
		_network_config_btn.set_pressed_no_signal(true)
	if network_panel != null:
		network_panel.show_kicked_banner(clean_reason)
		if _is_vr_mode and not network_panel.is_panel_visible():
			network_panel.toggle_visible(vr_rig.get_camera_world_transform())
	if _kicked_dialog != null and not _is_vr_mode and DisplayServer.get_name() != "headless":
		_kicked_dialog.dialog_text = "You were removed from room '%s':\n%s" % [network.room_name, clean_reason]
		_kicked_dialog.popup_centered()
	_refresh_logged_in_users_ui(true)
	_show_toast("Removed by session host: %s" % clean_reason, Color(1.0, 0.36, 0.36))


func _on_peer_joined(peer_info: Dictionary) -> void:
	var role: String = str(peer_info.get("role", "client"))
	var pname: String = str(peer_info.get("name", "Peer"))
	if role == "host":
		_on_connection_state_changed("Connected (%s)" % network.room_name)
		_show_toast("Blender host '%s' connected" % pname, Color(0.30, 0.92, 0.68))
	else:
		peer_presence.upsert_peer_info(peer_info)
		_refresh_logged_in_users_ui(true)
		_show_toast("%s joined the studio" % pname, Color.from_string(str(peer_info.get("color", "#4CC9F0")), Color.CYAN))


func _on_peer_left(left_id: String, _host_connected: bool) -> void:
	_hidden_peer_ui.erase(left_id)
	if voice_chat != null:
		voice_chat.remove_peer(left_id)
	if window_mgr != null:
		window_mgr.set_peer_ui_hidden(left_id, false)
	if render_lookdev != null:
		render_lookdev.set_peer_ui_hidden(left_id, false)
	if spatial_env != null:
		spatial_env.set_peer_ui_hidden(left_id, false)
	if peer_presence.has_peer(left_id):
		var pname: String = peer_presence.get_peer_name(left_id)
		peer_presence.remove_peer(left_id)
		_show_toast("%s left the studio" % pname, Color(0.70, 0.76, 0.85))
	_on_connection_state_changed("Connected (%s)" % network.room_name if network.is_connected_and_ready() else "Offline")
	_refresh_logged_in_users_ui(true)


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
	var msg: String = str(ack.get("message", ""))
	if not ok:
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
	tween.tween_callback(panel.queue_free)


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
