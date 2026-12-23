class_name LocalStackManager
extends Node

## SpatialBlend — Cross-Platform Local Studio Manager (Relay + Blender Host).
##
## Allows end users on Windows, Linux, and macOS to launch SpatialBlend from a single
## executable without opening multiple terminals:
##   1. Automatically locates bundled `relay_server/relay.py` and `blender_host/host_worker.py`.
##   2. Discovers Blender 5.3+ via saved config, BLENDER_BIN, PATH, or standard OS locations.
##   3. Discovers Python 3.10+ via PATH OR falls back to Blender's own bundled Python runtime
##      (so users with Blender installed need ZERO separate Python installation).
##   4. Starts/stops the background relay and Blender host cleanly and terminates child
##      processes automatically on app exit.

signal dependencies_updated(info: Dictionary)
signal stack_status_changed(status_text: String, is_running: bool)

const CONFIG_PATH: String = "user://spatialblend_launcher.cfg"
const TLS_DIR_USER: String = "user://tls"
const BLENDER_DOWNLOAD_URL: String = "https://www.blender.org/download/"
const APP_VERSION: String = "0.1.0-alpha.15"
const PASSWORD_ALPHABET: String = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%"
const PID_ALIVE_CACHE_TTL_MS: int = 1500

var _relay_pid: int = -1
var _blender_pid: int = -1
var _blender_is_flatpak: bool = false
var _session_host_token: String = ""
var _preserve_on_exit: bool = false
var _last_deps: Dictionary = {}
var _custom_blender_path: String = ""
var _last_show_blender_gui: bool = false
var _last_relay_url: String = ""
var _last_room: String = "studio-1"
var _last_password: String = ""
var _last_tls_cert: String = ""
var _last_tls_insecure: bool = false
var _last_is_remote_host: bool = false
var _pid_alive_cache: Dictionary = {}


func _ready() -> void:
	_load_saved_config()
	detect_dependencies()


func _exit_tree() -> void:
	if not _preserve_on_exit:
		stop_local_stack()


func _notification(what: int) -> void:
	if (what == NOTIFICATION_WM_CLOSE_REQUEST or what == NOTIFICATION_PREDELETE) and not _preserve_on_exit:
		stop_local_stack()


func set_preserve_on_exit(preserve: bool) -> void:
	_preserve_on_exit = preserve


func get_stack_pids() -> Dictionary:
	return {
		"relay_pid": _relay_pid,
		"blender_pid": _blender_pid,
	}


func adopt_existing_pids(relay_pid: int, blender_pid: int) -> void:
	_invalidate_pid_cache()
	if relay_pid > 0 and _is_pid_alive(relay_pid):
		_relay_pid = relay_pid
	if blender_pid > 0 and _is_pid_alive(blender_pid):
		_blender_pid = blender_pid
	if is_stack_running():
		stack_status_changed.emit("Local Studio Active (Preserved Across VR Switch)", true)


func is_stack_running() -> bool:
	return _is_pid_alive(_relay_pid) or _is_pid_alive(_blender_pid)


func is_blender_running() -> bool:
	return _is_pid_alive(_blender_pid)


func is_blender_gui_active() -> bool:
	return is_blender_running() and _last_show_blender_gui


func has_blender_launch_config() -> bool:
	return not _last_relay_url.strip_edges().is_empty()


func get_launch_config() -> Dictionary:
	return {
		"show_gui": _last_show_blender_gui,
		"relay_url": _last_relay_url,
		"room": _last_room,
		"host_token": _session_host_token,
		"password": _last_password,
		"tls_cert": _last_tls_cert,
		"tls_insecure": _last_tls_insecure,
		"is_remote_host": _last_is_remote_host,
		"is_flatpak": _blender_is_flatpak,
	}


func adopt_launch_config(cfg: Dictionary) -> void:
	if cfg.has("show_gui"):
		_last_show_blender_gui = bool(cfg.get("show_gui", _last_show_blender_gui))
	var r_url: String = str(cfg.get("relay_url", "")).strip_edges()
	if not r_url.is_empty():
		_last_relay_url = r_url
	var r_room: String = str(cfg.get("room", "")).strip_edges()
	if not r_room.is_empty():
		_last_room = r_room
	var r_token: String = str(cfg.get("host_token", "")).strip_edges()
	if not r_token.is_empty():
		_session_host_token = r_token
	var r_pw: String = str(cfg.get("password", "")).strip_edges()
	if not r_pw.is_empty():
		_last_password = r_pw
	var r_cert: String = str(cfg.get("tls_cert", "")).strip_edges()
	if not r_cert.is_empty():
		_last_tls_cert = r_cert
	if cfg.has("tls_insecure"):
		_last_tls_insecure = bool(cfg.get("tls_insecure", _last_tls_insecure))
	if cfg.has("is_remote_host"):
		_last_is_remote_host = bool(cfg.get("is_remote_host", _last_is_remote_host))
	if cfg.has("is_flatpak"):
		_blender_is_flatpak = bool(cfg.get("is_flatpak", _blender_is_flatpak))


static func build_blender_launch_args(
	blender_path: String,
	is_flatpak: bool,
	host_script: String,
	relay_url: String,
	room: String,
	show_gui: bool,
	handoff_blend_path: String = "",
	host_token: String = "",
	password: String = "",
	tls_cert: String = "",
	tls_insecure: bool = false,
	original_filepath: String = ""
) -> Dictionary:
	var b_exec: String = blender_path
	var b_args := PackedStringArray()
	if is_flatpak:
		b_exec = "flatpak"
		b_args.append("run")
		b_args.append("org.blender.Blender")
	if not show_gui:
		b_args.append("--background")
	var clean_handoff: String = handoff_blend_path.strip_edges()
	if not clean_handoff.is_empty():
		b_args.append(clean_handoff)
	b_args.append("--python")
	b_args.append(host_script)
	b_args.append("--")
	b_args.append("--relay")
	b_args.append(relay_url)
	b_args.append("--room")
	b_args.append(room)
	if not clean_handoff.is_empty():
		b_args.append("--keep-scene")
		b_args.append("--handoff-cleanup")
		b_args.append(clean_handoff)
		var clean_original: String = original_filepath.strip_edges()
		if not clean_original.is_empty():
			b_args.append("--original-filepath")
			b_args.append(clean_original)
	if not host_token.is_empty():
		b_args.append("--host-token")
		b_args.append(host_token)
	if not password.is_empty():
		b_args.append("--password")
		b_args.append(password)
	if not tls_cert.is_empty():
		b_args.append("--tls-cert")
		b_args.append(tls_cert)
	if tls_insecure:
		b_args.append("--tls-insecure")
	return {"exec": b_exec, "args": b_args}


func get_last_dependencies() -> Dictionary:
	return _last_deps


func save_custom_blender_path(path: String) -> Dictionary:
	_custom_blender_path = path.strip_edges()
	var cfg := ConfigFile.new()
	cfg.set_value("paths", "blender_bin", _custom_blender_path)
	cfg.save(CONFIG_PATH)
	return detect_dependencies()


## Generate a cryptographically random host password using Godot's OS CSPRNG.
static func generate_random_password(length: int = 16) -> String:
	var n: int = maxi(8, length)
	var crypto := Crypto.new()
	var rnd: PackedByteArray = crypto.generate_random_bytes(n)
	var alpha_len: int = PASSWORD_ALPHABET.length()
	var out: String = ""
	for i in range(n):
		var idx: int = int(rnd[i]) % alpha_len
		out += PASSWORD_ALPHABET[idx]
	return out


## Ensure a local 2048-bit RSA key & self-signed X509 certificate exist for wss:// TLS encryption.
func ensure_local_tls_cert() -> Dictionary:
	var abs_dir: String = ProjectSettings.globalize_path(TLS_DIR_USER)
	if DirAccess.make_dir_recursive_absolute(abs_dir) != OK:
		return {"ok": false, "cert_path": "", "key_path": ""}
	var cert_user: String = TLS_DIR_USER.path_join("server.crt")
	var key_user: String = TLS_DIR_USER.path_join("server.key")
	var cert_abs: String = abs_dir.path_join("server.crt")
	var key_abs: String = abs_dir.path_join("server.key")
	if not (FileAccess.file_exists(cert_user) and FileAccess.file_exists(key_user)):
		var crypto := Crypto.new()
		var key: CryptoKey = crypto.generate_rsa(2048)
		if key == null:
			return {"ok": false, "cert_path": "", "key_path": ""}
		var cert: X509Certificate = crypto.generate_self_signed_certificate(
			key,
			"CN=SpatialBlend,O=SpatialBlend,C=US",
			"20240101000000",
			"20350101000000"
		)
		if cert == null:
			return {"ok": false, "cert_path": "", "key_path": ""}
		if key.save(key_user) != OK or cert.save(cert_user) != OK:
			return {"ok": false, "cert_path": "", "key_path": ""}
	return {"ok": true, "cert_path": cert_abs, "key_path": key_abs}


## Return best-guess LAN IPv4 address for sharing a hosted room on the local network.
static func get_primary_lan_ip() -> String:
	var fallback_ip: String = ""
	for addr in IP.get_local_addresses():
		var s: String = str(addr).strip_edges()
		if s.is_empty() or ":" in s or s.begins_with("127.") or s.begins_with("169.254."):
			continue
		if s.begins_with("192.168.") or s.begins_with("10.") or s.begins_with("172."):
			return s
		if fallback_ip.is_empty():
			fallback_ip = s
	return fallback_ip if not fallback_ip.is_empty() else "127.0.0.1"


func resolve_bundle_root() -> String:
	# 1. Standalone exported package layout: relay_server/ & blender_host/ sit next to executable.
	var exe_dir: String = OS.get_executable_path().get_base_dir()
	if _has_backend_scripts(exe_dir):
		return exe_dir
	# macOS .app bundle: check Resources/ or parent of .app
	var parent_exe: String = exe_dir.get_base_dir()
	if _has_backend_scripts(parent_exe):
		return parent_exe
	# 2. Source checkout layout: spatial_client/ lives inside repository root.
	var res_dir: String = ProjectSettings.globalize_path("res://").simplify_path().trim_suffix("/")
	var repo_root: String = res_dir.get_base_dir()
	if _has_backend_scripts(repo_root):
		return repo_root
	if _has_backend_scripts(res_dir):
		return res_dir
	return exe_dir


static func is_standalone_vr_client() -> bool:
	return OS.get_name() == "Android" or OS.has_feature("standalone_vr") or OS.has_feature("thin_client")


func detect_dependencies() -> Dictionary:
	if is_standalone_vr_client():
		_last_deps = {
			"version": APP_VERSION,
			"bundle_root": "",
			"relay_script": "",
			"host_script": "",
			"scripts_found": false,
			"blender_path": "",
			"blender_found": false,
			"blender_is_flatpak": false,
			"python_path": "",
			"python_found": false,
			"python_source": "",
			"android_thin_client": OS.get_name() == "Android",
			"standalone_vr_client": true,
			"ready": false,
		}
		dependencies_updated.emit(_last_deps)
		return _last_deps
	var root: String = resolve_bundle_root()
	var relay_script: String = root.path_join("relay_server").path_join("relay.py")
	var host_script: String = root.path_join("blender_host").path_join("host_worker.py")
	var scripts_ok: bool = FileAccess.file_exists(relay_script) and FileAccess.file_exists(host_script)

	var blender_info: Dictionary = _find_blender()
	var blender_path: String = str(blender_info.get("path", ""))
	var blender_found: bool = bool(blender_info.get("found", false))
	var blender_flatpak: bool = bool(blender_info.get("is_flatpak", false))

	var python_info: Dictionary = _find_python(blender_path)
	var python_path: String = str(python_info.get("path", ""))
	var python_found: bool = bool(python_info.get("found", false))
	var python_source: String = str(python_info.get("source", ""))

	_last_deps = {
		"version": APP_VERSION,
		"bundle_root": root,
		"relay_script": relay_script,
		"host_script": host_script,
		"scripts_found": scripts_ok,
		"blender_path": blender_path,
		"blender_found": blender_found,
		"blender_is_flatpak": blender_flatpak,
		"python_path": python_path,
		"python_found": python_found,
		"python_source": python_source,
		"ready": scripts_ok and blender_found and python_found,
	}
	dependencies_updated.emit(_last_deps)
	return _last_deps


func is_local_port_in_use(port: int) -> bool:
	var probe := TCPServer.new()
	var err: Error = probe.listen(port, "127.0.0.1")
	if err == OK:
		probe.stop()
		return false
	return true


static func is_local_relay_url(relay_url: String) -> bool:
	var cleaned: String = relay_url.strip_edges().to_lower()
	if cleaned.is_empty():
		return true
	var scheme_idx: int = cleaned.find("://")
	if scheme_idx >= 0:
		cleaned = cleaned.substr(scheme_idx + 3)
	var slash_idx: int = cleaned.find("/")
	if slash_idx >= 0:
		cleaned = cleaned.substr(0, slash_idx)
	var host_only: String = cleaned
	if host_only.begins_with("["):
		var end_b: int = host_only.find("]")
		if end_b > 0:
			host_only = host_only.substr(1, end_b - 1)
	elif host_only.contains(":"):
		host_only = host_only.substr(0, host_only.rfind(":"))
	return host_only in ["", "127.0.0.1", "localhost", "::1", "0.0.0.0"]


func parse_port_from_url(relay_url: String) -> int:
	var cleaned: String = relay_url.strip_edges()
	var scheme_idx: int = cleaned.find("://")
	if scheme_idx >= 0:
		cleaned = cleaned.substr(scheme_idx + 3)
	var slash_idx: int = cleaned.find("/")
	if slash_idx >= 0:
		cleaned = cleaned.substr(0, slash_idx)
	var colon_idx: int = cleaned.rfind(":")
	if colon_idx >= 0:
		var p_str: String = cleaned.substr(colon_idx + 1)
		if p_str.is_valid_int():
			return clampi(p_str.to_int(), 1024, 65535)
	return 8765


func start_local_stack(
	relay_url: String,
	room: String,
	show_blender_gui: bool = false,
	password: String = "",
	use_tls: bool = true,
	local_only: bool = false
) -> Dictionary:
	if is_standalone_vr_client():
		return {"ok": false, "message": "Standalone VR builds are Client-only (join a PC Host)."}
	var deps: Dictionary = detect_dependencies()
	if not bool(deps.get("scripts_found", false)):
		var msg_s: String = "Backend scripts (relay_server/ & blender_host/) not found beside SpatialBlend."
		stack_status_changed.emit(msg_s, false)
		return {"ok": false, "message": msg_s}
	if not bool(deps.get("blender_found", false)):
		var msg_b: String = "Blender 5.3+ not found — click 'Install Blender' or 'Locate Blender...'."
		stack_status_changed.emit(msg_b, false)
		return {"ok": false, "message": msg_b}
	if not bool(deps.get("python_found", false)):
		var msg_p: String = "Python 3.10+ runtime not found — install Python 3 or locate Blender."
		stack_status_changed.emit(msg_p, false)
		return {"ok": false, "message": msg_p}

	var port: int = parse_port_from_url(relay_url)
	var clean_pw: String = password.strip_edges()
	var tls_cert: String = ""
	var tls_key: String = ""
	var tls_active: bool = false
	if use_tls:
		var tls_info: Dictionary = ensure_local_tls_cert()
		if bool(tls_info.get("ok", false)):
			tls_cert = str(tls_info.get("cert_path", ""))
			tls_key = str(tls_info.get("key_path", ""))
			tls_active = not tls_cert.is_empty() and not tls_key.is_empty()

	var scheme: String = "wss" if tls_active else "ws"
	var local_ws: String = "%s://127.0.0.1:%d" % [scheme, port]
	var clean_room: String = room.strip_edges()
	if clean_room.is_empty():
		clean_room = "studio-1"

	# 1. Start relay_server/relay.py on a free local port (avoid reusing unknown relays with mismatched tokens).
	var bind_host: String = "127.0.0.1" if local_only else "0.0.0.0"
	var relay_msg: String = "Relay active on :%d" % port
	var spawned_relay_now: bool = false
	if not _is_pid_alive(_relay_pid):
		if is_local_port_in_use(port):
			var fallback_port: int = -1
			var scan_end: int = mini(port + 10, 65535)
			for cand_port: int in range(port + 1, scan_end + 1):
				if not is_local_port_in_use(cand_port):
					fallback_port = cand_port
					break
			if fallback_port <= 0:
				var err_port: String = "Local relay port :%d (and %d-%d) are all in use." % [port, port + 1, scan_end]
				stack_status_changed.emit(err_port, false)
				return {"ok": false, "message": err_port}
			port = fallback_port
			local_ws = "%s://127.0.0.1:%d" % [scheme, port]
		_session_host_token = generate_random_password(24)
		var py_args := PackedStringArray([
			str(deps["relay_script"]),
			"--host", bind_host,
			"--port", str(port),
			"--host-token", _session_host_token,
		])
		if not clean_pw.is_empty():
			py_args.append("--password")
			py_args.append(clean_pw)
		if tls_active:
			py_args.append("--tls-cert")
			py_args.append(tls_cert)
			py_args.append("--tls-key")
			py_args.append(tls_key)
		_relay_pid = OS.create_process(str(deps["python_path"]), py_args, false)
		if _relay_pid <= 0:
			var err_r: String = "Failed to launch Relay Server (%s)" % str(deps["python_path"])
			stack_status_changed.emit(err_r, false)
			return {"ok": false, "message": err_r}
		_invalidate_pid_cache(_relay_pid)
		spawned_relay_now = true
		relay_msg = "Relay started on :%d" % port

	# 2. Start Blender host worker (GUI or headless background).
	if not _is_pid_alive(_blender_pid):
		_blender_is_flatpak = bool(deps.get("blender_is_flatpak", false))
		var launch: Dictionary = build_blender_launch_args(
			str(deps["blender_path"]),
			_blender_is_flatpak,
			str(deps["host_script"]),
			local_ws,
			clean_room,
			show_blender_gui,
			"",
			_session_host_token,
			clean_pw,
			tls_cert,
			false
		)
		var b_exec: String = str(launch.get("exec", ""))
		var b_args: PackedStringArray = launch.get("args", PackedStringArray())
		_blender_pid = OS.create_process(b_exec, b_args, false)
		if _blender_pid <= 0:
			if spawned_relay_now and _relay_pid > 0:
				_terminate_process_tree(_relay_pid, false)
				_relay_pid = -1
			var err_b: String = "Failed to launch Blender Host (%s)" % b_exec
			stack_status_changed.emit(err_b, is_stack_running())
			return {"ok": false, "message": err_b}
		_invalidate_pid_cache(_blender_pid)

	_last_show_blender_gui = show_blender_gui
	_last_relay_url = local_ws
	_last_room = clean_room
	_last_password = clean_pw
	_last_tls_cert = tls_cert
	_last_tls_insecure = false
	_last_is_remote_host = false

	var mode_tag: String = "GUI" if show_blender_gui else "Headless"
	var sec_tag: String = "TLS" if tls_active else "Plain"
	if not clean_pw.is_empty():
		sec_tag += "+Auth"
	var ok_msg: String = "Local Studio Running (%s • Blender %s • %s)" % [relay_msg, mode_tag, sec_tag]
	stack_status_changed.emit(ok_msg, true)
	return {
		"ok": true,
		"message": ok_msg,
		"relay_url": local_ws,
		"port": port,
		"tls_cert": tls_cert,
		"host_token": _session_host_token,
		"tls_enabled": tls_active,
		"password": clean_pw,
	}


func start_remote_host_blender(
	relay_url: String,
	room: String,
	show_blender_gui: bool = false,
	password: String = "",
	tls_insecure: bool = false
) -> Dictionary:
	if is_standalone_vr_client():
		return {"ok": false, "message": "Standalone VR builds are Client-only (join a PC Host)."}
	var deps: Dictionary = detect_dependencies()
	if not bool(deps.get("scripts_found", false)):
		var msg_s: String = "Backend scripts (blender_host/) not found beside SpatialBlend."
		stack_status_changed.emit(msg_s, false)
		return {"ok": false, "message": msg_s}
	if not bool(deps.get("blender_found", false)):
		var msg_b: String = "Blender 5.3+ not found — click 'Install Blender' or 'Locate Blender...'."
		stack_status_changed.emit(msg_b, false)
		return {"ok": false, "message": msg_b}

	var target_url: String = relay_url.strip_edges()
	if target_url.is_empty():
		var msg_u: String = "Enter your Cloud Relay URL (e.g. wss://spatialblend-relay.fly.dev)."
		stack_status_changed.emit(msg_u, false)
		return {"ok": false, "message": msg_u}

	var clean_room: String = room.strip_edges()
	if clean_room.is_empty():
		clean_room = "studio-1"
	var clean_pw: String = password.strip_edges()
	_session_host_token = generate_random_password(24)

	if not _is_pid_alive(_blender_pid):
		_blender_is_flatpak = bool(deps.get("blender_is_flatpak", false))
		var launch: Dictionary = build_blender_launch_args(
			str(deps["blender_path"]),
			_blender_is_flatpak,
			str(deps["host_script"]),
			target_url,
			clean_room,
			show_blender_gui,
			"",
			_session_host_token,
			clean_pw,
			"",
			tls_insecure
		)
		var b_exec: String = str(launch.get("exec", ""))
		var b_args: PackedStringArray = launch.get("args", PackedStringArray())
		_blender_pid = OS.create_process(b_exec, b_args, false)
		if _blender_pid <= 0:
			var err_b: String = "Failed to launch Blender Host (%s)" % b_exec
			stack_status_changed.emit(err_b, is_stack_running())
			return {"ok": false, "message": err_b}
		_invalidate_pid_cache(_blender_pid)

	_last_show_blender_gui = show_blender_gui
	_last_relay_url = target_url
	_last_room = clean_room
	_last_password = clean_pw
	_last_tls_cert = ""
	_last_tls_insecure = tls_insecure
	_last_is_remote_host = true

	var mode_tag: String = "GUI" if show_blender_gui else "Headless"
	var ok_msg: String = "Cloud Host Active (Blender %s -> %s)" % [mode_tag, target_url]
	stack_status_changed.emit(ok_msg, true)
	return {
		"ok": true,
		"message": ok_msg,
		"relay_url": target_url,
		"tls_cert": "",
		"host_token": _session_host_token,
		"tls_enabled": target_url.begins_with("wss://"),
		"password": clean_pw,
		"remote_relay": true,
	}


func swap_blender_gui_mode(show_gui: bool, handoff_blend_path: String = "", original_filepath: String = "") -> Dictionary:
	if is_standalone_vr_client():
		return {"ok": false, "message": "Standalone VR builds are Client-only (join a PC Host)."}
	var deps: Dictionary = detect_dependencies()
	if not bool(deps.get("scripts_found", false)):
		var msg_s: String = "Backend scripts (blender_host/) not found beside SpatialBlend."
		stack_status_changed.emit(msg_s, is_stack_running())
		return {"ok": false, "message": msg_s}
	if not bool(deps.get("blender_found", false)):
		var msg_b: String = "Blender 5.3+ not found — click 'Install Blender' or 'Locate Blender...'."
		stack_status_changed.emit(msg_b, is_stack_running())
		return {"ok": false, "message": msg_b}
	if _last_relay_url.strip_edges().is_empty():
		var msg_c: String = "No active Local Studio Blender config — start Local Studio first."
		stack_status_changed.emit(msg_c, is_stack_running())
		return {"ok": false, "message": msg_c}

	var eff_handoff: String = ""
	var clean_handoff: String = handoff_blend_path.strip_edges()
	if not clean_handoff.is_empty() and FileAccess.file_exists(clean_handoff):
		eff_handoff = clean_handoff

	# Do NOT stop _relay_pid so connected peers stay in the room across the swap.
	if _blender_pid > 0:
		if _is_pid_alive(_blender_pid):
			_terminate_process_tree(_blender_pid, _blender_is_flatpak)
		_invalidate_pid_cache(_blender_pid)
		_blender_pid = -1

	_blender_is_flatpak = bool(deps.get("blender_is_flatpak", false))
	var launch: Dictionary = build_blender_launch_args(
		str(deps["blender_path"]),
		_blender_is_flatpak,
		str(deps["host_script"]),
		_last_relay_url,
		_last_room,
		show_gui,
		eff_handoff,
		_session_host_token,
		_last_password,
		_last_tls_cert,
		_last_tls_insecure,
		original_filepath
	)
	var b_exec: String = str(launch.get("exec", ""))
	var b_args: PackedStringArray = launch.get("args", PackedStringArray())
	_blender_pid = OS.create_process(b_exec, b_args, false)
	if _blender_pid <= 0:
		var err_b: String = "Failed to relaunch Blender Host (%s)" % b_exec
		stack_status_changed.emit(err_b, is_stack_running())
		return {"ok": false, "message": err_b}
	_invalidate_pid_cache(_blender_pid)

	_last_show_blender_gui = show_gui
	var ok_msg: String = "Swapped Blender to Desktop GUI" if show_gui else "Swapped Blender to Headless (VRAM Saver)"
	stack_status_changed.emit(ok_msg, true)
	return {
		"ok": true,
		"show_gui": show_gui,
		"blender_pid": _blender_pid,
		"handoff_blend": eff_handoff,
		"message": ok_msg,
	}


func stop_local_stack() -> void:
	var stopped_any: bool = false
	if _blender_pid > 0:
		if _is_pid_alive(_blender_pid):
			_terminate_process_tree(_blender_pid, _blender_is_flatpak)
			stopped_any = true
		_invalidate_pid_cache(_blender_pid)
		_blender_pid = -1
	if _relay_pid > 0:
		if _is_pid_alive(_relay_pid):
			_terminate_process_tree(_relay_pid, false)
			stopped_any = true
		_invalidate_pid_cache(_relay_pid)
		_relay_pid = -1
	_invalidate_pid_cache()
	if stopped_any:
		stack_status_changed.emit("Local Studio Stopped", false)


## Prompt / trigger platform-appropriate Blender installation without requiring manual CLI hunting.
func launch_blender_installer() -> String:
	var os_name: String = OS.get_name()
	if os_name == "Windows":
		var winget_path: String = _which_executable("winget")
		if not winget_path.is_empty():
			var pid: int = OS.create_process("cmd.exe", PackedStringArray([
				"/k",
				"echo Installing Blender via winget... && winget install --id BlenderFoundation.Blender --accept-source-agreements --accept-package-agreements && echo. && echo Done! Return to SpatialBlend and click Re-Check.",
			]), true)
			if pid > 0:
				return "Opened winget installer terminal for Blender — click Re-Check once finished."
		OS.shell_open(BLENDER_DOWNLOAD_URL)
		return "Opened blender.org/download in your browser."
	elif os_name == "Linux":
		OS.shell_open(BLENDER_DOWNLOAD_URL)
		return "Opened blender.org/download (or run: flatpak install flathub org.blender.Blender)."
	else:
		OS.shell_open(BLENDER_DOWNLOAD_URL)
		return "Opened blender.org/download (or run: brew install --cask blender)."


func get_install_hint_text() -> String:
	var os_name: String = OS.get_name()
	if os_name == "Windows":
		return "Install Blender 5.3+ via winget or blender.org/download (Python is bundled with Blender)."
	elif os_name == "Linux":
		return "Install Blender 5.3+ (flatpak install flathub org.blender.Blender or blender.org) — Python is bundled."
	return "Install Blender 5.3+ (brew install --cask blender or blender.org) — Python is bundled."


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

func _load_saved_config() -> void:
	var cfg := ConfigFile.new()
	if cfg.load(CONFIG_PATH) == OK:
		_custom_blender_path = str(cfg.get_value("paths", "blender_bin", "")).strip_edges()


func _has_backend_scripts(dir_path: String) -> bool:
	if dir_path.is_empty():
		return false
	return (
		FileAccess.file_exists(dir_path.path_join("relay_server").path_join("relay.py"))
		and FileAccess.file_exists(dir_path.path_join("blender_host").path_join("host_worker.py"))
	)


func _invalidate_pid_cache(pid: int = -1) -> void:
	if pid <= 0:
		_pid_alive_cache.clear()
	else:
		_pid_alive_cache.erase(pid)


static func _tasklist_csv_contains_pid(lines: Array, pid: int) -> bool:
	var target: String = str(pid)
	for entry in lines:
		for raw_line in str(entry).split("\n"):
			var line: String = raw_line.strip_edges()
			if line.is_empty() or not line.begins_with("\""):
				continue
			var cols: PackedStringArray = line.split("\",\"")
			if cols.size() >= 2 and cols[1].strip_edges() == target:
				return true
	return false


func _terminate_process_tree(pid: int, is_flatpak_blender: bool = false) -> void:
	if pid <= 0:
		return
	_invalidate_pid_cache(pid)
	var os_name: String = OS.get_name()
	if os_name == "Windows":
		var tk_out: Array = []
		OS.execute("taskkill", PackedStringArray(["/T", "/F", "/PID", str(pid)]), tk_out, true)
		_invalidate_pid_cache(pid)
		if _is_pid_alive(pid):
			OS.kill(pid)
	elif os_name == "Linux":
		if is_flatpak_blender:
			var fp_out: Array = []
			OS.execute("flatpak", PackedStringArray(["kill", "org.blender.Blender"]), fp_out, true)
		var pk_out: Array = []
		OS.execute("pkill", PackedStringArray(["-TERM", "-P", str(pid)]), pk_out, true)
		var pk_kill_out: Array = []
		OS.execute("pkill", PackedStringArray(["-KILL", "-P", str(pid)]), pk_kill_out, true)
		OS.kill(pid)
	else:
		var pk_out: Array = []
		OS.execute("pkill", PackedStringArray(["-TERM", "-P", str(pid)]), pk_out, true)
		var pk_kill_out: Array = []
		OS.execute("pkill", PackedStringArray(["-KILL", "-P", str(pid)]), pk_kill_out, true)
		OS.kill(pid)
	_invalidate_pid_cache(pid)


func _is_pid_alive(pid: int) -> bool:
	if pid <= 0:
		return false
	if OS.is_process_running(pid):
		_pid_alive_cache[pid] = {"alive": true, "ts_ms": Time.get_ticks_msec()}
		return true
	var now_ms: int = Time.get_ticks_msec()
	if _pid_alive_cache.has(pid):
		var cached: Dictionary = _pid_alive_cache[pid]
		var ts_ms: int = int(cached.get("ts_ms", 0))
		if now_ms - ts_ms < PID_ALIVE_CACHE_TTL_MS:
			return bool(cached.get("alive", false))
	var os_name: String = OS.get_name()
	var alive: bool = false
	if os_name == "Windows":
		var out_arr: Array = []
		var rc: int = OS.execute(
			"tasklist",
			PackedStringArray(["/FI", "PID eq %d" % pid, "/FO", "CSV", "/NH"]),
			out_arr,
			true
		)
		alive = (rc == 0) and _tasklist_csv_contains_pid(out_arr, pid)
	elif os_name == "Linux":
		alive = DirAccess.dir_exists_absolute("/proc/%d" % pid)
	elif os_name == "macOS":
		var out_arr: Array = []
		alive = OS.execute("kill", PackedStringArray(["-0", str(pid)]), out_arr, false) == 0
	_pid_alive_cache[pid] = {"alive": alive, "ts_ms": now_ms}
	return alive


func _find_blender() -> Dictionary:
	# 1. Saved user override
	if not _custom_blender_path.is_empty() and FileAccess.file_exists(_custom_blender_path):
		return {"found": true, "path": _custom_blender_path, "is_flatpak": false}

	# 2. Environment variables
	for env_k in ["BLENDER_BIN", "BLENDER_EXE"]:
		var ev: String = OS.get_environment(env_k).strip_edges()
		if not ev.is_empty() and FileAccess.file_exists(ev):
			return {"found": true, "path": ev, "is_flatpak": false}

	# 3. PATH lookup
	var from_path: String = _which_executable("blender")
	if not from_path.is_empty():
		return {"found": true, "path": from_path, "is_flatpak": false}

	var os_name: String = OS.get_name()
	if os_name == "Windows":
		var roots: Array[String] = []
		var pf: String = OS.get_environment("ProgramFiles").strip_edges()
		if not pf.is_empty():
			roots.append(pf.path_join("Blender Foundation"))
		var local_app: String = OS.get_environment("LOCALAPPDATA").strip_edges()
		if not local_app.is_empty():
			roots.append(local_app.path_join("Programs").path_join("Blender Foundation"))
		var found_bins: Array[String] = []
		for r in roots:
			if DirAccess.dir_exists_absolute(r):
				var da := DirAccess.open(r)
				if da != null:
					da.list_dir_begin()
					var sub: String = da.get_next()
					while not sub.is_empty():
						if da.current_is_dir() and sub.begins_with("Blender"):
							var cand: String = r.path_join(sub).path_join("blender.exe")
							if FileAccess.file_exists(cand):
								found_bins.append(cand)
						sub = da.get_next()
					da.list_dir_end()
		if not found_bins.is_empty():
			found_bins.sort()
			found_bins.reverse() # Prefer newest Blender version (e.g. 5.3 over 4.x)
			return {"found": true, "path": found_bins[0], "is_flatpak": false}
		var pf86: String = OS.get_environment("ProgramFiles(x86)").strip_edges()
		if not pf86.is_empty():
			var steam_b: String = pf86.path_join("Steam").path_join("steamapps").path_join("common").path_join("Blender").path_join("blender.exe")
			if FileAccess.file_exists(steam_b):
				return {"found": true, "path": steam_b, "is_flatpak": false}
	elif os_name == "Linux":
		var home: String = OS.get_environment("HOME").strip_edges()
		var linux_cands: Array[String] = [
			"/usr/bin/blender",
			"/usr/local/bin/blender",
			"/snap/bin/blender",
		]
		if not home.is_empty():
			linux_cands.append(home.path_join(".local/bin/blender"))
		for lc in linux_cands:
			if FileAccess.file_exists(lc):
				return {"found": true, "path": lc, "is_flatpak": false}
		# Flatpak Blender check
		var flatpak_exports: Array[String] = ["/var/lib/flatpak/exports/bin/org.blender.Blender"]
		if not home.is_empty():
			flatpak_exports.append(home.path_join(".local/share/flatpak/exports/bin/org.blender.Blender"))
		for fp in flatpak_exports:
			if FileAccess.file_exists(fp):
				return {"found": true, "path": fp, "is_flatpak": true}
	elif os_name == "macOS":
		for mc in ["/Applications/Blender.app/Contents/MacOS/Blender", "/opt/homebrew/bin/blender"]:
			if FileAccess.file_exists(mc):
				return {"found": true, "path": mc, "is_flatpak": false}

	return {"found": false, "path": "", "is_flatpak": false}


func _find_python(blender_path: String) -> Dictionary:
	# 1. Prefer Blender's bundled Python if found (guaranteed compatible, zero extra install!)
	var bundled: String = _find_blender_bundled_python(blender_path)
	if not bundled.is_empty():
		return {"found": true, "path": bundled, "source": "blender_bundled"}

	# 2. Fallback to system Python 3 on PATH
	for py_name in ["python3", "python"]:
		var p: String = _which_executable(py_name)
		if not p.is_empty():
			return {"found": true, "path": p, "source": "system"}

	return {"found": false, "path": "", "source": ""}


func _find_blender_bundled_python(blender_path: String) -> String:
	if blender_path.is_empty():
		return ""
	var bdir: String = blender_path.get_base_dir()
	var search_root: String = bdir
	if OS.get_name() == "macOS":
		search_root = bdir.get_base_dir().path_join("Resources")
	if not DirAccess.dir_exists_absolute(search_root):
		return ""
	var da := DirAccess.open(search_root)
	if da == null:
		return ""
	var ver_dirs: Array[String] = []
	da.list_dir_begin()
	var entry: String = da.get_next()
	while not entry.is_empty():
		if da.current_is_dir() and entry.length() >= 3 and entry[0].is_valid_int() and "." in entry:
			ver_dirs.append(entry)
		entry = da.get_next()
	da.list_dir_end()
	ver_dirs.sort()
	ver_dirs.reverse()
	for vd in ver_dirs:
		var bin_dir: String = search_root.path_join(vd).path_join("python").path_join("bin")
		if OS.get_name() == "Windows":
			var py_win: String = bin_dir.path_join("python.exe")
			if FileAccess.file_exists(py_win):
				return py_win
		else:
			if DirAccess.dir_exists_absolute(bin_dir):
				var bda := DirAccess.open(bin_dir)
				if bda != null:
					bda.list_dir_begin()
					var f: String = bda.get_next()
					while not f.is_empty():
						if not bda.current_is_dir() and f.begins_with("python3") and not f.ends_with("-config"):
							bda.list_dir_end()
							return bin_dir.path_join(f)
						f = bda.get_next()
					bda.list_dir_end()
	return ""


func _which_executable(name: String) -> String:
	var path_env: String = OS.get_environment("PATH")
	if path_env.is_empty():
		return ""
	var sep: String = ";" if OS.get_name() == "Windows" else ":"
	var exts: Array[String] = [".exe", ".cmd", ".bat", ""]
	if OS.get_name() != "Windows":
		exts = [""]
	for dir_entry in path_env.split(sep, false):
		var d: String = dir_entry.strip_edges().trim_suffix("/").trim_suffix("\\")
		if d.is_empty():
			continue
		for ext in exts:
			var cand: String = d.path_join(name + ext)
			if FileAccess.file_exists(cand):
				return cand
	return ""
