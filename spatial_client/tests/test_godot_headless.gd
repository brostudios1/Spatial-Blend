extends SceneTree

## SpatialBlend v2 — Automated Headless Godot 4.7 Client Verification Suite.
##
## Run via:
##   godot --headless --path spatial_client --fixed-fps 60 --script res://tests/test_godot_headless.gd
##
## Instantiates the real main scene (`res://scenes/main.tscn`), exercises all UI
## panels, radial menus, gizmo orientation invariance, armature manager, node
## graph, timeline, and simulated WebSocket JSON/binary state updates across all
## 11 Blender workflows. Exits with code 1 on any failure.

var _passed: int = 0
var _failed: int = 0
var _errors: Array[String] = []
var _tick: int = 0
var _main_node: Node = null
var _assertions_completed: bool = false


func _check(cond: bool, label: String) -> void:
	if cond:
		_passed += 1
		print("  [PASS] " + label)
	else:
		_failed += 1
		_errors.append(label)
		printerr("  [FAIL] " + label)


func _initialize() -> void:
	print("=== SpatialBlend Godot 4.7 Headless E2E Suite ===")
	var packed: PackedScene = load("res://scenes/main.tscn")
	_check(packed != null, "Load res://scenes/main.tscn")
	if packed == null:
		_finish()
		return
	_main_node = packed.instantiate()
	root.add_child(_main_node)


func _process(_delta: float) -> bool:
	_tick += 1
	if _main_node == null:
		return true
	if _tick == 3:
		_run_assertions(_main_node)
		return false
	if _tick >= 5:
		if is_instance_valid(_main_node):
			_main_node.queue_free()
		_finish()
		return true
	return false


func _run_assertions(main_node: Node) -> void:

	# Verify core subsystems mounted on main.gd
	var mesh_builder: SpatialMeshBuilder = main_node.mesh_builder
	var workspace_palette: UIWorkspacePalette = main_node.workspace_palette
	var props_panel: UIPropertiesPanel = main_node.properties_panel
	var outliner_panel: UIOutlinerPanel = main_node.outliner_panel
	var uv_editor: UIUVEditorPanel = main_node.uv_editor
	var render_lookdev: UIRenderLookDevPanel = main_node.render_lookdev
	var file_menu: UIFileMenu = main_node.file_menu
	var node_graph: SpatialNodeGraph = main_node.node_graph
	var timeline: SpatialTimeline = main_node.spatial_timeline
	var arm_mgr: SpatialArmatureManager = main_node.armature_mgr
	var gizmo: SpatialTransformGizmo = main_node.transform_gizmo
	var desktop_ctrl: DesktopController = main_node.desktop_ctrl
	var vr_rig: VRRigController = main_node.vr_rig

	_check(mesh_builder != null and workspace_palette != null and props_panel != null, "Core UI & MeshBuilder mounted")
	_check(outliner_panel != null and uv_editor != null and render_lookdev != null and file_menu != null, "All secondary UI panels mounted")
	_check(node_graph != null and timeline != null and arm_mgr != null and gizmo != null, "Spatial 3D tools (Nodes/Timeline/Armature/Gizmo) mounted")

	# ------------------------------------------------------------------
	# W1: Scene state ingestion, multi-object selection, gizmo orientation invariance
	# ------------------------------------------------------------------
	var mock_state: Dictionary = {
		"type": "scene_state",
		"revision": 10,
		"objects": [
			{
				"object_id": "Cube",
				"name": "Cube",
				"obj_type": "MESH",
				"visible": true,
				"locked": false,
				"parent": "",
				"bound_armature": "TubeRig",
				"in_edit_mode": false,
				"pos": [0.0, 1.0, 0.0],
				"rot": [0.0, 0.0, 0.0, 1.0],
				"scale": [1.0, 1.0, 1.0],
				"color": [0.78, 0.82, 0.88, 1.0],
				"material": {"color": [0.78, 0.82, 0.88, 1.0], "metallic": 0.1, "roughness": 0.4, "emission": 0.0, "transmission": 0.0, "texture_type": "solid", "texture_scale": 5.0},
				"material_slots": [{"index": 0, "name": "Mat_Cube", "color": [0.78, 0.82, 0.88, 1.0]}],
				"active_material_index": 0,
				"modifiers_rna": [
					{
						"name": "Bevel",
						"type": "BEVEL",
						"show_viewport": true,
						"props": [
							{"prop": "width", "label": "Amount", "kind": "FLOAT", "value": 0.05, "min": 0.0, "max": 1.0, "step": 0.01},
							{"prop": "use_clamp_overlap", "label": "Clamp Overlap", "kind": "BOOL", "value": true},
							{"prop": "offset_type", "label": "Offset Type", "kind": "ENUM", "value": "OFFSET", "items": ["OFFSET", "WIDTH", "DEPTH"]},
						],
					}
				],
				"shape_keys": [{"name": "Basis", "value": 0.0}, {"name": "Smile", "value": 0.5}],
				"active_shape_key": "Smile",
				"vertex_groups": ["Bone", "Bone.001"],
				"active_vertex_group": "Bone",
				"constraints": [],
				"physics": {"rigid_body": {"enabled": true, "rb_type": "ACTIVE"}, "cloth": {"enabled": false}, "soft_body": {"enabled": false}, "collision": {"enabled": false}},
				"vertex_count": 8,
				"face_count": 6,
			},
			{
				"object_id": "Cube.001",
				"name": "Cube.001",
				"obj_type": "MESH",
				"visible": true,
				"locked": false,
				"parent": "",
				"pos": [1.2, 1.0, 0.0],
				"rot": [0.0, 0.0, 0.0, 1.0],
				"scale": [1.0, 1.0, 1.0],
				"color": [0.4, 0.7, 0.9, 1.0],
				"material": {"color": [0.4, 0.7, 0.9, 1.0], "metallic": 0.0, "roughness": 0.5, "emission": 0.0},
				"material_slots": [],
				"modifiers_rna": [],
				"shape_keys": [],
				"vertex_groups": [],
				"constraints": [],
				"physics": {},
				"vertex_count": 8,
				"face_count": 6,
			},
		],
		"armatures": [
			{
				"id": "TubeRig",
				"name": "TubeRig",
				"pos": [0.0, 0.4, 0.0],
				"rot": [0.0, 0.0, 0.0, 1.0],
				"scale": [1.0, 1.0, 1.0],
				"mode": "POSE",
				"active_bone": "Bone",
				"selected_bones": ["Bone"],
				"selected_part": "body",
				"x_mirror": false,
				"bones": [
					{"name": "Bone", "parent": "", "connected": false, "head": [0.0, 0.4, 0.0], "tail": [0.0, 1.0, 0.0], "head_local": [0.0, 0.0, 0.0], "tail_local": [0.0, 0.6, 0.0], "roll": 0.0, "pose_rot": [0.0, 0.0, 0.0, 1.0], "pose_loc": [0.0, 0.0, 0.0], "selected": true, "active": true},
					{"name": "Bone.001", "parent": "Bone", "connected": true, "head": [0.0, 1.0, 0.0], "tail": [0.0, 1.6, 0.0], "head_local": [0.0, 0.6, 0.0], "tail_local": [0.0, 1.2, 0.0], "roll": 0.0, "pose_rot": [0.0, 0.0, 0.0, 1.0], "pose_loc": [0.0, 0.0, 0.0], "selected": false, "active": false},
				],
				"constraints": [],
			}
		],
		"outliner": [
			{"id": "Cube", "type": "MESH", "visible": true, "locked": false, "parent": "", "collection": "Scene Collection"},
			{"id": "Cube.001", "type": "MESH", "visible": true, "locked": false, "parent": "", "collection": "Scene Collection"},
			{"id": "TubeRig", "type": "ARMATURE", "visible": true, "locked": false, "parent": "", "collection": "Scene Collection"},
		],
		"collections": [{"name": "Scene Collection", "parent": "", "depth": 0, "hide_viewport": false, "objects": ["Cube", "Cube.001", "TubeRig"]}],
		"cameras": [],
		"lights": [],
		"gp_strokes": [],
		"edit_mode_objects": [],
		"timeline": {"frame_current": 1, "frame_start": 1, "frame_end": 120, "fps": 24, "is_playing": false, "auto_key": false},
		"blender_context": {"active_object": "Cube", "active_mode": "OBJECT", "edit_select_mode": "vertex", "ui_context_mode": "object"},
	}

	main_node._on_v2_scene_state_received(mock_state)

	main_node._on_local_object_selected("Cube", false)
	main_node._on_local_object_selected("Cube.001", true)
	var multi_ids: Array[String] = mesh_builder.get_selected_object_ids()
	_check(multi_ids.size() == 2 and ("Cube" in multi_ids) and ("Cube.001" in multi_ids), "W1: Additive multi-object selection")

	# Gizmo World basis invariance under camera rotation (ZERO HMD billboarding!)
	main_node._set_active_tool("move")
	gizmo.orientation = "global"
	gizmo.update_transform()
	var b1: Basis = gizmo.global_basis.orthonormalized()
	desktop_ctrl.camera.rotate_y(1.1)
	gizmo.update_transform()
	var b2: Basis = gizmo.global_basis.orthonormalized()
	_check(b1.x.distance_to(b2.x) < 0.001 and b1.y.distance_to(b2.y) < 0.001 and b1.z.distance_to(b2.z) < 0.001, "W1: Gizmo basis invariant under camera orbit")

	# ------------------------------------------------------------------
	# W2-W6: Context Radial Menus & Band 2 Mode Docks (Object/Edit/Sculpt/GP3/Rig/Pose/Weight)
	# ------------------------------------------------------------------
	var radial: ContextRadialMenu = workspace_palette.context_radial
	_check(radial != null, "W2: ContextRadialMenu exists")
	var wp_slices: Array[Dictionary] = radial.get_items_for_context("weight_paint")
	_check(wp_slices.size() >= 6 and wp_slices.size() <= 8, "W5: Weight paint radial has 6-8 slices")
	var has_cycle_wt: bool = false
	for sl in wp_slices:
		if str(sl.get("id", "")) == "weight_cycle_group":
			has_cycle_wt = true
	_check(has_cycle_wt, "W5: Weight paint radial slice 7 uses weight_cycle_group (not parent_bone)")

	for ctx_m in ["object", "edit", "sculpt", "gp3_draw", "pose", "weight_paint", "animation", "nodes"]:
		workspace_palette.set_blender_context_mode(ctx_m, "ARMATURE" if ctx_m == "pose" else "MESH", "vertex")
	_check(true, "W2-W9: All Band 2 Context Docks built cleanly without runtime error")

	# Sculpt & GP3 actions
	main_node._handle_v2_action("mode:sculpt")
	main_node._handle_v2_action("sculpt_brush:clay_strips")
	_check(vr_rig._active_sculpt_brush_name() == "clay_strips", "W3: Sculpt brush selection routed to VRRigController")
	main_node._handle_v2_action("mode:draw")
	_check(main_node._active_tool == "gp3_draw", "W3: GP3 Draw mode active")

	# Pose Mode & Armature Manager
	main_node._handle_v2_action("mode:pose")
	_check(main_node._active_blender_ui_mode == "pose", "W4: Entered POSE mode cleanly")
	_check(arm_mgr.get_armature_state("TubeRig").get("mode", "") == "POSE", "W4: SpatialArmatureManager tracks POSE state")

	# Symmetry sync to uv_paint
	main_node._handle_v2_action("toggle_sym_x")
	_check("x" in main_node.uv_paint.symmetry_axes, "W5: Symmetry X synced to SpatialUVPaintController")

	# ------------------------------------------------------------------
	# W6-W11: Properties (Slider drag guard, Material slots, Modifiers BOOL/ENUM, Physics summary),
	#         UV Editor, SpatialNodeGraph, SpatialTimeline, LookDev, File Menu
	# ------------------------------------------------------------------
	props_panel._is_dragging_slider = true
	props_panel.refresh_for_object(mock_state["objects"][0])
	_check(not props_panel._pending_refresh_meta.is_empty(), "W10: UIPropertiesPanel defers destructive rebuild during slider drag")
	props_panel._is_dragging_slider = false
	props_panel.refresh_for_object(mock_state["objects"][0])
	_check(props_panel._mat_slots_box != null and props_panel._mat_slots_box.get_child_count() >= 4, "W6: Material Slots controls rendered in Properties")
	_check(props_panel._physics_status_lbl != null and ("RB:ACTIVE" in props_panel._physics_status_lbl.text), "W10: Physics active status rendered in Properties")

	# UV Editor
	uv_editor.set_active_object("Cube")
	uv_editor.apply_uv_layout({"object_id": "Cube", "edges": [[0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 1.0, 1.0]]})
	_check(uv_editor._selected_object_id == "Cube", "W7: UIUVEditorPanel active object & layout updated")

	# SpatialNodeGraph
	node_graph.apply_node_tree_state({
		"object_id": "Cube",
		"tree_kind": "GEOMETRY",
		"packed": false,
		"nodes": [
			{"name": "Group Input", "label": "Group Input", "idname": "NodeGroupInput", "mute": false, "pos3d": [-0.3, 0.0, 0.0], "inputs": [], "outputs": [{"identifier": "Geometry", "name": "Geometry", "type": "GEOMETRY"}]},
			{"name": "Subdivide", "label": "Subdivide", "idname": "GeometryNodeSubdivisionSurface", "mute": true, "pos3d": [0.0, 0.0, 0.0], "inputs": [{"identifier": "Mesh", "name": "Mesh", "type": "GEOMETRY"}], "outputs": [{"identifier": "Mesh", "name": "Mesh", "type": "GEOMETRY"}]},
			{"name": "Group Output", "label": "Group Output", "idname": "NodeGroupOutput", "mute": false, "pos3d": [0.3, 0.0, 0.0], "inputs": [{"identifier": "Geometry", "name": "Geometry", "type": "GEOMETRY"}], "outputs": []},
		],
		"links": [{"from_node": "Group Input", "from_socket": "Geometry", "to_node": "Subdivide", "to_socket": "Mesh"}],
		"catalog": [{"idname": "ShaderNodeMath", "label": "Math", "accepts": ["VALUE"]}],
	}, Vector3(0.0, 1.2, -1.0))
	_check(node_graph.get_last_removable_node_name() == "Subdivide", "W8: SpatialNodeGraph identifies removable node")
	node_graph.open_add_node_browser(Vector3(0.0, 1.2, -1.0))
	_check(node_graph._browser_root != null and node_graph._browser_root.visible, "W8: SpatialNodeGraph add-node browser opens cleanly")

	# SpatialTimeline
	timeline.apply_timeline_state({
		"frame_current": 12,
		"frame_start": 1,
		"frame_end": 120,
		"fps": 24,
		"is_playing": false,
		"auto_key": true,
		"tracks": [{"object_id": "Cube", "type": "MESH", "keyframes": [{"frame": 1, "interpolation": "BEZIER"}, {"frame": 12, "interpolation": "LINEAR"}]}],
	})
	_check(timeline.frame_current == 12 and timeline.auto_key == true, "W9: SpatialTimeline state applied")

	# LookDev & File Menu
	render_lookdev.apply_world_state({"mode": "NISHITA", "strength": 1.5, "sun_elevation": 0.4, "sun_rotation": 0.2})
	render_lookdev.apply_compositor_state({"glare_enabled": true, "denoise_enabled": true, "exposure": 0.2, "gamma": 1.0, "view_transform": "AgX"})
	file_menu.notify_file_saved({"path": "/tmp/test_scene.blend", "filename": "test_scene.blend"})
	_check(file_menu._blend_label != null and ("test_scene.blend" in file_menu._blend_label.text), "W11: UIFileMenuPanel updated on file_saved")

	# --- QC Blocker 10 Regression: Sculpt & GP3 Draw Context Dock Whitelist ---
	workspace_palette.set_blender_context_mode("sculpt", "MESH", "object")
	_check(workspace_palette._active_context_mode == "sculpt", "B10: set_blender_context_mode('sculpt') preserved mode (got %s)" % workspace_palette._active_context_mode)
	_check(workspace_palette._mode_dock_badge != null and ("SCULPT" in workspace_palette._mode_dock_badge.text), "B10: SCULPT dock badge rendered (got '%s')" % (workspace_palette._mode_dock_badge.text if workspace_palette._mode_dock_badge != null else ""))
	workspace_palette.set_blender_context_mode("gp3_draw", "GREASEPENCIL", "object")
	_check(workspace_palette._active_context_mode == "gp3_draw", "B10: set_blender_context_mode('gp3_draw') preserved mode (got %s)" % workspace_palette._active_context_mode)
	_check(workspace_palette._mode_dock_badge != null and ("GP3 DRAW" in workspace_palette._mode_dock_badge.text), "B10: GP3 DRAW dock badge rendered (got '%s')" % (workspace_palette._mode_dock_badge.text if workspace_palette._mode_dock_badge != null else ""))

	# --- QC Blocker 11 Regression: Bottom Status Bar Expansion & Stretch Ratio (No 1px '...' Collapse) ---
	var sel_badge: Label = workspace_palette._selection_target_badge
	var st_lbl: Label = workspace_palette._bottom_status_label
	_check(sel_badge != null and (sel_badge.size_flags_horizontal & Control.SIZE_EXPAND_FILL) != 0, "B11: _selection_target_badge has SIZE_EXPAND_FILL")
	_check(sel_badge != null and sel_badge.clip_text == true and is_equal_approx(sel_badge.size_flags_stretch_ratio, 1.0), "B11: _selection_target_badge clip_text + stretch_ratio=1.0")
	_check(st_lbl != null and st_lbl.size_flags_stretch_ratio >= 1.35, "B11: _bottom_status_label stretch_ratio >= 1.35")

	# --- QC Blocker 7 Regression: parent_to_armature ack auto-enters POSE mode ---
	main_node._active_blender_ui_mode = "object"
	main_node._on_cmd_ack({
		"ok": true,
		"op": "parent_to_armature",
		"object_id": "TubeRig",
		"message": "Bound Cube -> TubeRig",
		"sender_id": main_node.network.peer_id,
	})
	_check(main_node._active_blender_ui_mode == "pose", "B7: parent_to_armature ack auto-entered POSE mode (got %s)" % main_node._active_blender_ui_mode)

	# --- Pose Mode Local Gizmo uses Active Bone Basis ---
	arm_mgr.apply_armatures_state([{
		"id": "TubeRig",
		"mode": "POSE",
		"active_bone": "Bone",
		"selected_bones": ["Bone"],
		"selected_part": "body",
		"x_mirror": false,
		"bones": [{"name": "Bone", "head": [0.0, 0.0, 0.0], "tail": [1.0, 0.0, 0.0]}],
	}])
	var b_basis: Basis = arm_mgr.get_active_bone_world_basis("TubeRig", Basis.IDENTITY)
	_check(b_basis.y.dot(Vector3.RIGHT) > 0.99, "Minor: Pose Local bone basis aligns Y to bone head->tail (got %s)" % str(b_basis.y))

	# --- LocalStackManager (Standalone One-Click Studio & Dependency Discovery) ---
	var lsm: LocalStackManager = main_node.local_stack
	_check(lsm != null, "Launcher: LocalStackManager mounted on main.gd")
	if lsm != null:
		var deps: Dictionary = lsm.detect_dependencies()
		_check(bool(deps.get("scripts_found", false)), "Launcher: Found relay_server/relay.py and blender_host/host_worker.py")
		_check(lsm.parse_port_from_url("ws://127.0.0.1:9123/room") == 9123, "Launcher: parse_port_from_url parses custom port")
		_check(lsm.parse_port_from_url("ws://localhost") == 8765, "Launcher: parse_port_from_url defaults to 8765")
		_check(main_node._local_start_btn != null and main_node._dep_status_lbl != null, "Launcher: Startup panel Local Studio controls mounted")
		var gen_pw: String = LocalStackManager.generate_random_password(16)
		_check(gen_pw.length() == 16 and gen_pw != LocalStackManager.generate_random_password(16), "Security: CSPRNG random host password generator produces unique 16-char passwords")
		var proof_a: String = SpatialNetworkClient.compute_auth_proof("MySecret!", "abc123", "studio-1", "client")
		var proof_b: String = SpatialNetworkClient.compute_auth_proof("WrongSecret", "abc123", "studio-1", "client")
		_check(proof_a.length() == 64 and proof_a != proof_b, "Security: HMAC-SHA256 challenge-response auth proof computed cleanly")
		_check(main_node._password_edit != null and main_node._tls_encrypt_check != null and main_node._tls_encrypt_check.button_pressed, "Security: Host password field and TLS wss:// toggle mounted (TLS ON by default)")
		_check(main_node._connect_card.visible, "Launcher: Server & Client Setup panel stays open on startup until OK is clicked")
		main_node._on_connected_to_relay({"room": "studio-1", "name": "Artist", "peers": [], "leases": {}})
		_check(main_node._connect_card.visible, "Launcher: Server & Client Setup panel remains persistent after connecting")
		_check(main_node._role_option != null and main_node._local_only_check != null and main_node._connect_ack_btn != null, "Launcher: Host/Client role selector, Use Locally Only checkbox, and OK button mounted")
		main_node._role_option.select(1)
		main_node._refresh_connection_role_ui()
		_check(not main_node._local_only_check.visible and main_node._url_edit.editable, "Launcher: Client role shows editable remote Host URL and hides Host-only toggles")
		main_node._role_option.select(0)
		main_node._local_only_check.button_pressed = false
		main_node._refresh_connection_role_ui()
		_check(main_node._share_url_row.visible, "Launcher: Host Server (LAN) reveals Share URL row")
		main_node._connect_ack_btn.pressed.emit()
		_check(not main_node._connect_card.visible, "Launcher: Clicking OK closes Server & Client Setup panel")
		_check(main_node._network_config_btn != null and main_node._network_config_btn.get_index() == 1, "Launcher: 'Network Config' button placed right next to SPATIALBLEND title")
		main_node._network_config_btn.toggled.emit(true)
		_check(main_node._connect_card.visible, "Launcher: Clicking 'Network Config' reopens Server & Client Setup dropdown")

	# First-party naming hygiene check across visible UI labels and scene node names
	var forbidden: Array[String] = [
		"Resonite", "Quill", "ProtoFlux", "VRChat", "Gravity Sketch", "MARUI",
		"Maya", "Alyx", "Half-Life", "HalfLife", "Substance", "Rec Room",
		"RecRoom", "ShapesXR", "Tilt Brush", "OpenBrush",
	]
	var hygiene_ok: bool = true
	var stack: Array[Node] = [main_node]
	while not stack.is_empty():
		var cur: Node = stack.pop_back()
		var nname: String = str(cur.name)
		for bad_n in forbidden:
			if bad_n.to_lower() in nname.to_lower():
				hygiene_ok = false
				_errors.append("Forbidden branded node name '%s' found on %s" % [bad_n, nname])
		if cur is Label or cur is Button or cur is Label3D:
			var txt: String = str(cur.get("text"))
			for bad in forbidden:
				if bad.to_lower() in txt.to_lower():
					hygiene_ok = false
					_errors.append("Forbidden UI text '%s' found on %s" % [bad, cur.name])
		for ch in cur.get_children():
			stack.append(ch)
	_check(hygiene_ok, "UI & Scene Hygiene: Zero third-party branded names in live tree")
	_assertions_completed = true


func _finish() -> void:
	if not _assertions_completed:
		_failed += 1
		_errors.append("Assertion suite aborted early (check SCRIPT ERROR above)")
	print("====================================================================")
	print("GODOT HEADLESS SUITE: %d PASSED, %d FAILED" % [_passed, _failed])
	print("====================================================================")
	if _failed > 0:
		for e in _errors:
			printerr("  FAILURE: " + e)
		quit(1)
	else:
		quit(0)
