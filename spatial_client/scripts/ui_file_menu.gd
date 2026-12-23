class_name UIFileMenu
extends Node3D

## SpatialBlend v2 — File Lifecycle Panel (.blend, Directory Browser, Import/Export, Ref Images).
##
## Features:
##   - Full folder navigation (`DirAccess`): Path bar, parent directory (`..`), subfolder browsing
##   - Configurable & persisted Default Project Directory (`user://spatialblend_settings.cfg`)
##   - New Scene, Open .blend, Save, Save As (opens VR keyboard)
##   - Import & Export: .glb / .gltf / .obj / .fbx / .usd / .stl
##   - Load 2D Reference Image Plane (PNG / JPG)

signal command_requested(op: String, object_id: String, params: Dictionary)
signal keyboard_requested(purpose: String, prompt: String, initial_text: String)

const SETTINGS_CFG_PATH: String = "user://spatialblend_settings.cfg"

var _window_mgr: SpatialWindowManager = null
var _panel_id: String = "file_menu"
var _files_list: VBoxContainer = null
var _blend_label: Label = null
var _path_edit: LineEdit = null
var _default_dir_label: Label = null
var _current_dir: String = ""
var _default_project_dir: String = ""
var _last_host_listing: Dictionary = {}


func setup(window_mgr: SpatialWindowManager) -> void:
	_window_mgr = window_mgr
	_load_default_directory()
	var panel := _window_mgr.create_panel(_panel_id, "Files & I/O", Vector2(0.58, 0.42), Vector2i(1080, 760), false)
	_build_ui(panel.root_control)
	_window_mgr.set_panel_visible(_panel_id, false)


func _load_default_directory() -> void:
	var fallback: String = resolve_default_saves_dir()
	DirAccess.make_dir_recursive_absolute(fallback)
	var cfg := ConfigFile.new()
	if cfg.load(SETTINGS_CFG_PATH) == OK:
		var saved: String = str(cfg.get_value("files", "default_project_dir", fallback)).strip_edges()
		if not saved.is_empty() and DirAccess.dir_exists_absolute(saved):
			_default_project_dir = saved
		else:
			_default_project_dir = fallback
	else:
		_default_project_dir = fallback
	_current_dir = _default_project_dir


static func resolve_default_saves_dir() -> String:
	return resolve_writable_subdir("saves")


static func resolve_writable_subdir(subdir: String) -> String:
	return _resolve_writable_subdir_for_env(
		subdir,
		OS.has_feature("android") or OS.get_name() == "Android",
		OS.has_feature("editor"),
		OS.get_executable_path().get_base_dir(),
		OS.get_user_data_dir()
	)


static func _is_dir_writable(dir_path: String) -> bool:
	if dir_path.is_empty():
		return false
	var mk_err: Error = DirAccess.make_dir_recursive_absolute(dir_path)
	if mk_err != OK and not DirAccess.dir_exists_absolute(dir_path):
		return false
	if not DirAccess.dir_exists_absolute(dir_path):
		return false
	var probe_path: String = dir_path.path_join(".sb_write_probe_%d" % OS.get_process_id())
	var probe: FileAccess = FileAccess.open(probe_path, FileAccess.WRITE)
	if probe == null:
		return false
	probe.store_string("probe")
	probe.close()
	var rm_err: Error = DirAccess.remove_absolute(probe_path)
	return rm_err == OK


static func _resolve_writable_subdir_for_env(
	subdir: String,
	is_android: bool,
	is_editor: bool,
	exe_dir: String,
	user_data_dir: String
) -> String:
	var clean_sub: String = subdir.strip_edges()
	while clean_sub.begins_with("/") or clean_sub.begins_with("\\"):
		clean_sub = clean_sub.substr(1)
	clean_sub = clean_sub.strip_edges()
	if clean_sub.is_empty():
		clean_sub = "saves"
	var user_candidate: String = user_data_dir.path_join(clean_sub).simplify_path()
	if is_android:
		return user_candidate
	if is_editor:
		return ProjectSettings.globalize_path("res://../" + clean_sub).simplify_path()
	if not exe_dir.is_empty():
		var standalone_candidate: String = exe_dir.path_join(clean_sub).simplify_path()
		if _is_dir_writable(standalone_candidate):
			return standalone_candidate
	return user_candidate


func set_default_project_directory(dir_path: String) -> bool:
	var clean: String = dir_path.strip_edges().simplify_path()
	if clean.is_empty():
		return false
	if not DirAccess.dir_exists_absolute(clean):
		DirAccess.make_dir_recursive_absolute(clean)
	if not DirAccess.dir_exists_absolute(clean):
		return false
	_default_project_dir = clean
	var cfg := ConfigFile.new()
	cfg.load(SETTINGS_CFG_PATH)
	cfg.set_value("files", "default_project_dir", _default_project_dir)
	cfg.save(SETTINGS_CFG_PATH)
	if _default_dir_label != null:
		_default_dir_label.text = "Default Project Dir: %s" % _default_project_dir
	return true


func get_default_project_directory() -> String:
	return _default_project_dir


func get_current_directory() -> String:
	return _current_dir


func navigate_to_directory(dir_path: String) -> bool:
	var target: String = dir_path.strip_edges().simplify_path()
	if target.is_empty() or not DirAccess.dir_exists_absolute(target):
		return false
	_current_dir = target
	if _path_edit != null:
		_path_edit.text = _current_dir
	_rebuild_directory_list()
	command_requested.emit("list_files", "", {"category": "all", "directory": _current_dir})
	return true


func navigate_parent_directory() -> bool:
	if _current_dir.is_empty():
		return false
	var norm: String = _current_dir.replace("\\", "/")
	while norm.length() > 3 and norm.ends_with("/"):
		norm = norm.substr(0, norm.length() - 1)
	var parent: String = norm.get_base_dir()
	if parent.is_empty() or parent == norm:
		return false
	return navigate_to_directory(parent)


func toggle_visible(anchor_xform: Transform3D) -> void:
	if _window_mgr == null:
		return
	var p := _window_mgr.get_panel(_panel_id)
	if p == null:
		return
	var show_now: bool = not _window_mgr.is_panel_visible(_panel_id)
	if show_now:
		var fwd: Vector3 = -anchor_xform.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		p.global_position = anchor_xform.origin + fwd * 0.92 + Vector3(0.0, 0.04, 0.0)
		p.look_at(anchor_xform.origin, Vector3.UP)
		p.rotate_object_local(Vector3.UP, PI)
		p.is_pinned = true
		_rebuild_directory_list()
		command_requested.emit("list_files", "", {"category": "all", "directory": _current_dir})
	_window_mgr.set_panel_visible(_panel_id, show_now)


func notify_file_saved(info: Dictionary) -> void:
	var p: String = str(info.get("path", ""))
	if _blend_label != null and not p.is_empty():
		_blend_label.text = "Active .blend: %s" % p.get_file()
	if not _current_dir.is_empty():
		_rebuild_directory_list()


func refresh_file_list(listing: Dictionary) -> void:
	_last_host_listing = listing
	if _blend_label != null:
		var cur: String = str(listing.get("current_blend", ""))
		_blend_label.text = "Active .blend: %s" % (cur.get_file() if not cur.is_empty() else "Unsaved Scene")
	_rebuild_directory_list()


func _rebuild_directory_list() -> void:
	if _files_list == null:
		return
	for ch in _files_list.get_children():
		ch.queue_free()
	if _path_edit != null and _path_edit.text != _current_dir:
		_path_edit.text = _current_dir
	if _default_dir_label != null:
		_default_dir_label.text = "Default Project Dir: %s" % _default_project_dir

	# 1. Parent Directory (..) shortcut
	var up_btn := Button.new()
	up_btn.text = "..  (Parent Folder)"
	up_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
	up_btn.add_theme_font_size_override(&"font_size", 10)
	BlenderIcons.apply_button_icon(up_btn, "file_parent", 14)
	up_btn.pressed.connect(func() -> void: navigate_parent_directory())
	_files_list.add_child(up_btn)

	# 2. Local DirAccess scan of _current_dir (subfolders first, then supported project files)
	var seen_paths: Dictionary = {}
	var da: DirAccess = DirAccess.open(_current_dir)
	if da != null:
		var dirs: Array[String] = []
		var files: Array[String] = []
		da.list_dir_begin()
		var entry: String = da.get_next()
		while not entry.is_empty():
			if entry != "." and entry != ".." and not entry.begins_with("."):
				if da.current_is_dir():
					dirs.append(entry)
				else:
					files.append(entry)
			entry = da.get_next()
		da.list_dir_end()
		dirs.sort()
		files.sort()

		for dname in dirs:
			var sub_path: String = _current_dir.path_join(dname)
			var dbtn := Button.new()
			dbtn.text = "%s/" % dname
			dbtn.alignment = HORIZONTAL_ALIGNMENT_LEFT
			dbtn.add_theme_font_size_override(&"font_size", 10)
			BlenderIcons.apply_button_icon(dbtn, "file_folder", 14)
			dbtn.pressed.connect(func() -> void: navigate_to_directory(sub_path))
			_files_list.add_child(dbtn)

		for fname in files:
			var full_p: String = _current_dir.path_join(fname)
			var norm_key: String = full_p.replace("\\", "/").to_lower()
			var ext: String = fname.get_extension().to_lower()
			if ext == "blend":
				seen_paths[norm_key] = true
				var bbtn := Button.new()
				bbtn.text = "Open .blend: %s" % fname
				bbtn.alignment = HORIZONTAL_ALIGNMENT_LEFT
				bbtn.add_theme_font_size_override(&"font_size", 10)
				BlenderIcons.apply_button_icon(bbtn, "file_blend", 14)
				bbtn.pressed.connect(func() -> void: command_requested.emit("open_blend", "", {"path": full_p}))
				_files_list.add_child(bbtn)
			elif ext in ["glb", "gltf", "obj", "fbx", "usd", "usdc", "usda", "stl"]:
				seen_paths[norm_key] = true
				var ibtn := Button.new()
				ibtn.text = "Import Asset: %s" % fname
				ibtn.alignment = HORIZONTAL_ALIGNMENT_LEFT
				ibtn.add_theme_font_size_override(&"font_size", 10)
				BlenderIcons.apply_button_icon(ibtn, "import", 14)
				ibtn.pressed.connect(func() -> void: command_requested.emit("import_asset", "", {"path": full_p}))
				_files_list.add_child(ibtn)
			elif ext in ["png", "jpg", "jpeg"]:
				seen_paths[norm_key] = true
				var rbtn := Button.new()
				rbtn.text = "Pin Ref Image: %s" % fname
				rbtn.alignment = HORIZONTAL_ALIGNMENT_LEFT
				rbtn.add_theme_font_size_override(&"font_size", 10)
				BlenderIcons.apply_button_icon(rbtn, "image", 14)
				rbtn.pressed.connect(func() -> void: command_requested.emit("load_reference_image", "", {"path": full_p}))
				_files_list.add_child(rbtn)

	# 3. Also append any host-listed saves/references not already shown in current folder
	var files_dict: Dictionary = _last_host_listing.get("files", {}) if _last_host_listing.get("files") is Dictionary else {}
	for save_item in files_dict.get("saves", []):
		if not (save_item is Dictionary):
			continue
		var fpath: String = str(save_item.get("path", ""))
		var fnorm: String = fpath.replace("\\", "/").to_lower()
		if fpath.is_empty() or seen_paths.has(fnorm):
			continue
		seen_paths[fnorm] = true
		var fn: String = str(save_item.get("name", ""))
		var btn := Button.new()
		btn.text = "Open .blend: " + fn
		btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
		btn.add_theme_font_size_override(&"font_size", 10)
		btn.pressed.connect(func() -> void: command_requested.emit("open_blend", "", {"path": fpath}))
		_files_list.add_child(btn)

	for ref_item in files_dict.get("references", []):
		if not (ref_item is Dictionary):
			continue
		var rpath: String = str(ref_item.get("path", ""))
		var rnorm: String = rpath.replace("\\", "/").to_lower()
		if rpath.is_empty() or seen_paths.has(rnorm):
			continue
		seen_paths[rnorm] = true
		var rname: String = str(ref_item.get("name", ""))
		var rbtn2 := Button.new()
		rbtn2.text = "Pin Ref Image: " + rname
		rbtn2.alignment = HORIZONTAL_ALIGNMENT_LEFT
		rbtn2.add_theme_font_size_override(&"font_size", 10)
		rbtn2.pressed.connect(func() -> void: command_requested.emit("load_reference_image", "", {"path": rpath}))
		_files_list.add_child(rbtn2)


func _build_ui(root: Control) -> void:
	var vbox := VBoxContainer.new()
	vbox.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	vbox.add_theme_constant_override(&"separation", 5)
	root.add_child(vbox)

	var hdr := HBoxContainer.new()
	hdr.name = "InnerHeader"
	hdr.add_theme_constant_override(&"separation", 5)
	vbox.add_child(hdr)
	hdr.add_child(BlenderIcons.make_icon_rect("file_folder", 16, Color(0.40, 0.88, 1.0, 1.0)))
	var title := Label.new()
	title.text = "FILES & I/O (.blend • Directory Browser • Import/Export • Ref Images)"
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	title.add_theme_font_size_override(&"font_size", 12)
	title.add_theme_color_override(&"font_color", Color(0.40, 0.88, 1.0))
	hdr.add_child(title)

	var close_btn := Button.new()
	close_btn.text = ""
	close_btn.tooltip_text = "Close Files & I/O"
	BlenderIcons.apply_button_icon(close_btn, "x", 13)
	close_btn.pressed.connect(func() -> void: _window_mgr.set_panel_visible(_panel_id, false))
	hdr.add_child(close_btn)

	_blend_label = Label.new()
	_blend_label.text = "Active .blend: Unsaved Scene"
	_blend_label.add_theme_font_size_override(&"font_size", 10)
	vbox.add_child(_blend_label)

	# Row 1: New / Open / Save / Save As / Ref Board
	var row1 := HBoxContainer.new()
	row1.add_theme_constant_override(&"separation", 4)
	vbox.add_child(row1)
	_add_btn(row1, "New", func() -> void: command_requested.emit("new_scene", "", {"add_starter_cube": true}), "file_new")
	_add_btn(row1, "Open Latest", func() -> void: command_requested.emit("open_blend", "", {"directory": _current_dir}), "file_blend")
	_add_btn(row1, "Save [Ctrl+S]", func() -> void: command_requested.emit("save_blend", "", {"directory": _current_dir}), "file_tick")
	_add_btn(row1, "Save As...", func() -> void: keyboard_requested.emit("save_as", "Save .blend As (filename):", "scene_v1.blend"), "disk_drive")
	_add_btn(row1, "+ Ref Image", func() -> void: command_requested.emit("load_reference_image", "", {"directory": _current_dir}), "image")

	# Row 2: Import / Export Formats
	var row2 := HBoxContainer.new()
	row2.add_theme_constant_override(&"separation", 4)
	vbox.add_child(row2)
	_add_btn(row2, "Import Latest", func() -> void: command_requested.emit("import_asset", "", {"directory": _current_dir}), "import")
	for fmt in ["glb", "obj", "fbx", "usd", "stl"]:
		var f: String = str(fmt)
		_add_btn(row2, "Exp ." + f.to_upper(), func() -> void: command_requested.emit("export_asset", "", {"format": f, "directory": _current_dir}), "export")

	# Row 3: Directory Navigation Bar (Up, Home, Path Edit, Go, Set Default)
	var nav_row := HBoxContainer.new()
	nav_row.add_theme_constant_override(&"separation", 4)
	vbox.add_child(nav_row)

	var up_top := Button.new()
	up_top.text = ".."
	up_top.add_theme_font_size_override(&"font_size", 10)
	BlenderIcons.apply_button_icon(up_top, "file_parent", 13)
	up_top.pressed.connect(func() -> void: navigate_parent_directory())
	nav_row.add_child(up_top)

	var home_b := Button.new()
	home_b.text = "Home"
	home_b.add_theme_font_size_override(&"font_size", 10)
	BlenderIcons.apply_button_icon(home_b, "file_folder", 13)
	home_b.pressed.connect(func() -> void: navigate_to_directory(_default_project_dir))
	nav_row.add_child(home_b)

	_path_edit = LineEdit.new()
	_path_edit.text = _current_dir
	_path_edit.placeholder_text = "Enter folder path..."
	_path_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_path_edit.add_theme_font_size_override(&"font_size", 10)
	_path_edit.text_submitted.connect(func(txt: String) -> void: navigate_to_directory(txt))
	nav_row.add_child(_path_edit)

	var path_kb_b := Button.new()
	path_kb_b.name = "PathKBBtn"
	path_kb_b.text = "KB"
	path_kb_b.tooltip_text = "Open VR Virtual Keyboard to enter a folder path"
	path_kb_b.add_theme_font_size_override(&"font_size", 10)
	path_kb_b.pressed.connect(func() -> void:
		keyboard_requested.emit("file_path", "Enter Folder Path:", _path_edit.text)
	)
	nav_row.add_child(path_kb_b)

	var go_b := Button.new()
	go_b.text = "Go"
	go_b.add_theme_font_size_override(&"font_size", 10)
	go_b.pressed.connect(func() -> void: navigate_to_directory(_path_edit.text))
	nav_row.add_child(go_b)

	var set_def_b := Button.new()
	set_def_b.text = "Set Default"
	set_def_b.add_theme_font_size_override(&"font_size", 10)
	set_def_b.pressed.connect(func() -> void: set_default_project_directory(_current_dir))
	nav_row.add_child(set_def_b)

	_default_dir_label = Label.new()
	_default_dir_label.text = "Default Project Dir: %s" % _default_project_dir
	_default_dir_label.clip_text = true
	_default_dir_label.add_theme_font_size_override(&"font_size", 9)
	_default_dir_label.add_theme_color_override(&"font_color", Color(0.56, 0.88, 0.78))
	vbox.add_child(_default_dir_label)

	# Saved .blend, Subfolders & Reference Files List
	var scroll := ScrollContainer.new()
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL
	vbox.add_child(scroll)
	_files_list = VBoxContainer.new()
	_files_list.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(_files_list)
	_rebuild_directory_list()


func _add_btn(parent: Control, label_txt: String, cb: Callable, icon_name: String = "") -> Button:
	var btn := Button.new()
	btn.text = label_txt
	btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	btn.add_theme_font_size_override(&"font_size", 10)
	if not icon_name.is_empty():
		BlenderIcons.apply_button_icon(btn, icon_name, 13)
	btn.pressed.connect(cb)
	parent.add_child(btn)
	return btn
