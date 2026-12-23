extends RefCounted
class_name SpatialPanelSyncBridge

## Wires main scene subsystem signals between UI panels, rigs, network, and main.gd.

var m: Node = null


func _init(main_node: Node) -> void:
	m = main_node


func wire_signals() -> void:
	m.network.connection_state_changed.connect(m._on_connection_state_changed)
	m.network.connected_to_relay.connect(m._on_connected_to_relay)
	m.network.disconnected_from_relay.connect(m._on_disconnected_from_relay)
	m.network.kicked_from_session.connect(m._on_kicked_from_session)
	m.network.auth_failed.connect(func(reason: String) -> void:
		if m._connect_btn != null:
			m._connect_btn.text = "Connect"
		if m._is_vr_mode and m.network_panel != null:
			m._sync_network_panel_ui()
			if not m.network_panel.is_panel_visible():
				m.network_panel.toggle_visible(m.vr_rig.get_camera_world_transform())
		else:
			if m._connect_card != null:
				m._connect_card.visible = true
			if m._network_config_btn != null:
				m._network_config_btn.set_pressed_no_signal(true)
			if m._password_edit != null:
				m._password_edit.grab_focus()
		m._show_toast("Auth failed: %s — enter the host password and click Connect" % reason, Color(1.0, 0.42, 0.36))
	)
	m.network.peer_joined.connect(m._on_peer_joined)
	m.network.peer_left.connect(m._on_peer_left)
	if m.local_stack != null:
		m.local_stack.dependencies_updated.connect(m._refresh_local_stack_ui)
		m.local_stack.stack_status_changed.connect(func(st_txt: String, running: bool) -> void:
			m._refresh_connection_role_ui()
			m._show_toast(st_txt, Color(0.28, 0.94, 0.68) if running else Color(0.85, 0.72, 0.35))
		)
	m.network.presence_received.connect(m._on_presence_received)
	m.network.voice_packet_received.connect(func(pkt: PackedByteArray) -> void:
		if m.voice_chat != null:
			m.voice_chat.receive_voice_packet(pkt)
	)
	if m.voice_chat != null:
		m.voice_chat.voice_frame_ready.connect(m.network.send_binary)
		m.voice_chat.speaking_state_changed.connect(func(_pid: String, _spk: bool) -> void:
			m._refresh_logged_in_users_ui(false)
		)
	m.network.scene_state_received.connect(m._on_v2_scene_state_received)
	m.network.mesh_packet_received.connect(m._on_mesh_packet_received)
	m.network.topology_packet_received.connect(m._on_topology_packet_received)
	m.network.texture_packet_received.connect(m._on_texture_packet_received)
	m.network.sbtx_meta_received.connect(func(meta: Dictionary) -> void:
		m.uv_paint.register_sbtx_meta(meta)
		if m.render_lookdev != null and str(meta.get("kind", "")) == "render_result":
			m.render_lookdev.set_pending_render_owner(str(meta.get("sender_id", "")))
	)
	m.network.uv_layout_received.connect(func(layout: Dictionary) -> void:
		var sid: String = str(layout.get("sender_id", ""))
		if not sid.is_empty() and not m.network.peer_id.is_empty() and sid != m.network.peer_id:
			if m.window_mgr == null or not m.window_mgr.is_panel_visible("uv_editor"):
				return
		m.uv_editor.apply_uv_layout(layout)
	)
	m.network.physics_progress_received.connect(m.properties_panel.update_physics_progress)
	m.network.catalog_result_received.connect(m.properties_panel.set_catalog_items)
	m.network.render_progress_received.connect(m.render_lookdev.apply_render_progress)
	m.network.world_state_received.connect(m.render_lookdev.apply_world_state)
	m.network.compositor_state_received.connect(m.render_lookdev.apply_compositor_state)
	m.network.file_saved_received.connect(func(info: Dictionary) -> void:
		m.file_menu.notify_file_saved(info)
		m._show_toast("Saved: %s" % str(info.get("filename", "")), Color(0.28, 0.96, 0.68))
	)
	m.network.file_exported_received.connect(func(info: Dictionary) -> void:
		m._show_toast("Exported %s: %s" % [str(info.get("format", "")).to_upper(), str(info.get("filename", ""))], Color(0.32, 0.92, 1.0))
	)
	m.network.node_tree_state_received.connect(func(st: Dictionary) -> void:
		var sid: String = str(st.get("sender_id", ""))
		if not sid.is_empty() and not m.network.peer_id.is_empty() and sid != m.network.peer_id and not m.node_graph.visible:
			return
		var anchor: Vector3 = m._get_selected_anchor_world()
		m.node_graph.apply_node_tree_state(st, anchor)
	)
	m.network.timeline_state_received.connect(func(st: Dictionary) -> void:
		m.spatial_timeline.apply_timeline_state(st)
	)
	m.network.fcurve_state_received.connect(func(st: Dictionary) -> void:
		m.spatial_timeline.apply_fcurve_state(st)
	)
	m.network.nla_state_received.connect(func(st: Dictionary) -> void:
		m.spatial_timeline.apply_nla_state(st)
	)
	m.network.driver_state_received.connect(func(st: Dictionary) -> void:
		m.spatial_timeline.apply_driver_state(st)
	)
	m.network.vse_state_received.connect(func(st: Dictionary) -> void:
		if m.vse_panel != null:
			m.vse_panel.apply_vse_state(st)
	)
	m.network.clip_tracking_state_received.connect(func(st: Dictionary) -> void:
		if m.motion_track_panel != null:
			m.motion_track_panel.apply_clip_tracking_state(st)
	)
	m.network.spreadsheet_state_received.connect(func(st: Dictionary) -> void:
		if m.spreadsheet_panel != null:
			m.spreadsheet_panel.apply_spreadsheet_state(st)
	)
	m.network.image_state_received.connect(func(st: Dictionary) -> void:
		if m.image_editor_panel != null:
			m.image_editor_panel.apply_image_state(st)
	)
	m.network.asset_browser_state_received.connect(func(st: Dictionary) -> void:
		if m.asset_browser_panel != null:
			m.asset_browser_panel.apply_asset_browser_state(st)
	)
	m.network.prefs_state_received.connect(func(st: Dictionary) -> void:
		if m.preferences_panel != null:
			m.preferences_panel.apply_prefs_state(st)
	)
	m.network.info_log_state_received.connect(func(st: Dictionary) -> void:
		if m.preferences_panel != null:
			m.preferences_panel.apply_info_log(st)
	)
	m.network.text_blocks_state_received.connect(func(st: Dictionary) -> void:
		if m.preferences_panel != null:
			m.preferences_panel.apply_text_blocks(st)
	)
	m.network.f3_search_result_received.connect(func(st: Dictionary) -> void:
		if m.f3_search_panel != null:
			m.f3_search_panel.apply_f3_results(st)
	)
	m.network.properties_context_state_received.connect(func(st: Dictionary) -> void:
		if m.properties_panel != null:
			m.properties_panel.apply_properties_context_state(st)
	)
	m.network.viewport_popover_state_received.connect(func(st: Dictionary) -> void:
		if m.viewport_popovers_panel != null:
			m.viewport_popovers_panel.apply_popover_state(st)
	)
	m.network.viewport_sidebar_state_received.connect(func(st: Dictionary) -> void:
		if m.viewport_sidebar_panel != null:
			m.viewport_sidebar_panel.apply_sidebar_state(st)
	)
	m.network.editor_inspector_state_received.connect(func(st: Dictionary) -> void:
		if m.editor_inspector_panel != null:
			m.editor_inspector_panel.apply_editor_inspector_state(st)
	)
	m.network.last_op_schema_state_received.connect(func(st: Dictionary) -> void:
		if m.adjust_last_op_panel != null:
			m.adjust_last_op_panel.apply_last_op_schema(st)
	)
	m.network.outliner_data_received.connect(func(st: Dictionary) -> void:
		if m.outliner_panel != null and m.outliner_panel.has_method(&"apply_outliner_data"):
			m.outliner_panel.call(&"apply_outliner_data", st)
	)
	m.network.vse_preview_received.connect(func(st: Dictionary) -> void:
		if m.vse_panel != null and m.vse_panel.has_method(&"apply_vse_preview"):
			m.vse_panel.call(&"apply_vse_preview", st)
	)
	m.network.clip_preview_received.connect(func(st: Dictionary) -> void:
		if m.motion_track_panel != null and m.motion_track_panel.has_method(&"apply_clip_preview"):
			m.motion_track_panel.call(&"apply_clip_preview", st)
	)
	m.network.fmodifier_state_received.connect(func(st: Dictionary) -> void:
		if m.spatial_timeline != null and m.spatial_timeline.has_method(&"apply_fmodifier_state"):
			m.spatial_timeline.call(&"apply_fmodifier_state", st)
		if m.editor_inspector_panel != null:
			var inspector_open: bool = (m.window_mgr != null and m.window_mgr.is_panel_visible("editor_inspector")) or (m.window_mgr == null and m.editor_inspector_panel.visible)
			if inspector_open and str(m.editor_inspector_panel.get("_active_editor")) == "graph":
				var target_oid: String = str(st.get("object_id", m._selected_object_id))
				m.network.send_command("get_editor_inspector", target_oid, {"editor": "graph"})
	)
	m.network.freestyle_state_received.connect(func(st: Dictionary) -> void:
		if m.properties_panel != null and m.properties_panel.has_method(&"apply_freestyle_state"):
			m.properties_panel.call(&"apply_freestyle_state", st)
	)
	m.network.compositor_preview_received.connect(func(st: Dictionary) -> void:
		if m.image_editor_panel != null and m.image_editor_panel.has_method(&"apply_image_state"):
			m.image_editor_panel.call(&"apply_image_state", st)
	)
	m.network.node_catalog_received.connect(func(st: Dictionary) -> void:
		if m.node_graph != null and m.node_graph.has_method(&"apply_node_catalog"):
			m.node_graph.call(&"apply_node_catalog", st)
	)
	_wire_host_extension_signals()
	m.network.onion_skin_received.connect(func(st: Dictionary) -> void:
		m.spatial_timeline.apply_onion_skin_state(st, m.mesh_builder)
	)
	m.network.motion_path_received.connect(func(st: Dictionary) -> void:
		m.spatial_timeline.apply_motion_path_state(st, m.world_root)
	)
	m.network.camera_preview_received.connect(func(prev: Dictionary) -> void:
		var cam_xf: Transform3D = m.world_root.global_transform * m.mesh_builder.get_camera_world_transform_by_name(str(prev.get("camera_id", "")))
		m.spatial_env.update_camera_viewfinder(prev, cam_xf)
	)
	m.network.file_list_received.connect(func(listing: Dictionary) -> void:
		var sid: String = str(listing.get("sender_id", ""))
		if not sid.is_empty() and not m.network.peer_id.is_empty() and sid != m.network.peer_id:
			return
		m.file_menu.refresh_file_list(listing)
	)
	m.network.reference_image_received.connect(func(ref_d: Dictionary) -> void:
		var sid: String = str(ref_d.get("sender_id", ""))
		var is_local_ref: bool = sid.is_empty() or m.network.peer_id.is_empty() or sid == m.network.peer_id
		var cam_xf: Transform3D = m.vr_rig.get_camera_world_transform() if m._is_vr_mode else m.desktop_ctrl.get_camera_world_transform()
		if (not is_local_ref) and m.peer_presence.has_peer(sid):
			cam_xf = m.peer_presence.get_peer_camera_world_transform(sid)
		var fwd: Vector3 = -cam_xf.basis.z
		fwd.y = 0.0
		fwd = fwd.normalized() if fwd.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
		var b_xf := Transform3D(Basis.IDENTITY, cam_xf.origin + fwd * 1.15)
		m.spatial_env.spawn_reference_board(ref_d, b_xf, sid)
		if is_local_ref:
			m._show_toast("Pinned Reference Board: %s" % str(ref_d.get("name", "")), Color(0.32, 0.94, 0.80))
	)
	m.network.lease_updated.connect(m._on_lease_updated)
	m.network.lease_denied.connect(m._on_lease_denied)
	m.network.cmd_ack_received.connect(m._on_cmd_ack)
	m.network.render_result_received.connect(m._on_render_result)
	m.network.edge_loop_result_received.connect(func(res: Dictionary) -> void:
		m.mesh_builder.apply_edge_loop_result(str(res.get("object_id", "")), res.get("edges", []))
		m._refresh_selection_ui_state()
	)
	m.network.portal_frame_received.connect(m.blender_portal.apply_sbvp_frame)
	m.network.error_received.connect(func(code: String, msg: String) -> void:
		m._show_toast("Relay Error [%s]: %s" % [code, msg], Color(1.0, 0.42, 0.42))
	)

	m.mesh_builder.scene_metadata_updated.connect(func(outliner: Array, mods_rna: Array, skeys: Array) -> void:
		m.spatial_palette.refresh_dynamic_panels(outliner, mods_rna, skeys, m._selected_object_id)
		if m.properties_panel != null:
			var scene_names: Array[String] = []
			for oi in outliner:
				if oi is Dictionary:
					var onm: String = str((oi as Dictionary).get("id", "")).strip_edges()
					if not onm.is_empty():
						scene_names.append(onm)
			m.properties_panel.set_scene_object_names(scene_names)
		m._refresh_selection_ui_state()
	)

	m.blender_portal.portal_input_event.connect(func(action: String, u: float, v: float, button: String, wheel_delta: int) -> void:
		m.network.send_command("portal_input", "", {"action": action, "u": u, "v": v, "button": button, "wheel_delta": wheel_delta})
	)

	m.spatial_palette.selection_mode_selected.connect(m._set_selection_mode)
	m.spatial_palette.tool_selected.connect(m._set_active_tool)
	m.spatial_palette.primitive_requested.connect(m._request_add_primitive)
	m.spatial_palette.action_requested.connect(m._handle_quick_action)
	m.spatial_palette.material_changed.connect(m._on_material_changed)
	m.spatial_palette.hand_swap_requested.connect(m._on_hand_swap_requested)
	m.spatial_palette.proportional_toggled.connect(func(on: bool) -> void:
		m._show_toast("Proportional Editing: %s (Thumbstick Y resizes sphere)" % ("ON" if on else "OFF"), Color(0.32, 0.88, 1.0))
	)
	m.spatial_palette.modifier_added.connect(func(mtype: String) -> void:
		var oid: String = m._get_target_object_id()
		if not oid.is_empty():
			m.network.send_command("add_modifier", oid, {"mod_type": mtype})
	)
	m.spatial_palette.modifier_action_requested.connect(func(act: String, mname: String) -> void:
		var oid: String = m._get_target_object_id()
		if oid.is_empty():
			return
		match act:
			"toggle":
				m.network.send_command("toggle_modifier", oid, {"modifier_name": mname})
			"apply":
				m.network.send_command("apply_modifier", oid, {"modifier_name": mname})
			"remove":
				m.network.send_command("remove_modifier", oid, {"modifier_name": mname})
			"up", "down":
				m.network.send_command("move_modifier", oid, {"modifier_name": mname, "direction": act})
	)
	m.spatial_palette.rna_prop_changed.connect(func(mname: String, prop: String, value: Variant) -> void:
		var oid: String = m._get_target_object_id()
		if not oid.is_empty():
			m.network.send_command("set_rna_prop", oid, {"target": "modifier", "modifier_name": mname, "prop": prop, "value": value})
	)
	m.spatial_palette.outliner_select_requested.connect(func(oname: String) -> void:
		m._on_local_object_selected(oname)
		m._show_toast("Selected '%s'" % oname, Color(0.45, 0.88, 1.0))
	)
	m.spatial_palette.outliner_visibility_requested.connect(func(oname: String) -> void:
		m.network.send_command("set_visibility", oname)
	)
	m.spatial_palette.shape_key_changed.connect(func(kname: String, val: float) -> void:
		var oid: String = m._get_target_object_id()
		if not oid.is_empty():
			m.network.send_command("set_shape_key", oid, {"name": kname, "value": val})
	)
	m.spatial_palette.parameter_changed.connect(func(val: float) -> void:
		m._param_slider.set_value_no_signal(val)
		m._refresh_param_hud_label()
	)

	m.vr_rig.object_selected.connect(func(oid: String) -> void: m._on_local_object_selected(oid, false))
	m.vr_rig.object_multi_selected.connect(func(oid: String, additive: bool) -> void: m._on_local_object_selected(oid, additive))
	m.vr_rig.selection_mode_cycle_requested.connect(m._cycle_selection_mode)
	m.vr_rig.subobject_picked.connect(m._on_subobject_picked)
	m.vr_rig.tool_applied.connect(m._on_tool_applied)
	m.vr_rig.object_transform_committed.connect(m._on_object_transform_committed)
	m.vr_rig.objects_transform_committed.connect(m._on_objects_transform_committed)
	m.vr_rig.subobject_move_requested.connect(m._on_subobject_move_requested)
	m.vr_rig.subobject_scale_requested.connect(m._on_subobject_scale_requested)
	m.vr_rig.subobject_scale_vec_requested.connect(m._on_subobject_scale_vec_requested)
	m.vr_rig.subobject_rotate_requested.connect(m._on_subobject_rotate_requested)
	m.vr_rig.curve_stroke_committed.connect(func(pts: Array, rad: float) -> void:
		m.network.send_command("add_curve_stroke", "", {"points": pts, "radius": rad, "mirror_x": m.spatial_palette.is_symmetry_x_enabled()})
	)
	m.vr_rig.sculpt_stroke_requested.connect(func(oid: String, brush: String, pts: Array, norms: Array, rad: float, strength: float, sym_x: bool, inv: bool, rec: bool) -> void:
		var sx: bool = sym_x or (m.transform_gizmo != null and m.transform_gizmo.symmetry_x)
		var sy: bool = m.transform_gizmo != null and m.transform_gizmo.symmetry_y
		var sz: bool = m.transform_gizmo != null and m.transform_gizmo.symmetry_z
		if brush == "face_set":
			if not pts.is_empty():
				m.network.send_command("sculpt_face_set_op", oid, {
					"action": "paint_brush",
					"center": pts[pts.size() - 1],
					"radius": rad,
					"symmetry_x": sx,
					"record_undo": rec,
				})
			return
		m.network.send_command("sculpt_stroke", oid, {
			"brush": brush,
			"points": pts,
			"normals": norms,
			"radius": rad,
			"strength": strength,
			"dyntopo": m._sculpt_dyntopo_enabled,
			"symmetry_x": sx,
			"symmetry_y": sy,
			"symmetry_z": sz,
			"invert": inv,
			"record_undo": rec,
		})
	)
	m.vr_rig.bone_pose_requested.connect(func(arm: String, bone: String, dq: Quaternion, kf: bool) -> void:
		var q: Quaternion = dq.normalized()
		m.network.send_command("set_pose_bone_transform", arm, {"bone_name": bone, "delta_rot": [q.x, q.y, q.z, q.w], "space": "world", "insert_keyframe": kf})
	)
	m.vr_rig.bone_pose_transform_requested.connect(func(arm: String, bone: String, dp: Vector3, dq: Quaternion, ds: Vector3, kf: bool, rec: bool) -> void:
		var p: Dictionary = {"bone_name": bone, "space": "world", "insert_keyframe": kf, "record_undo": rec}
		if dp.length_squared() > 1e-8:
			p["delta_pos"] = [dp.x, dp.y, dp.z]
		var q: Quaternion = dq.normalized()
		if absf(q.get_angle()) > 1e-5:
			p["delta_rot"] = [q.x, q.y, q.z, q.w]
		if ds.distance_to(Vector3.ONE) > 1e-4:
			p["delta_scale"] = [ds.x, ds.y, ds.z]
			p["scale_space"] = "local" if (m.transform_gizmo != null and m.transform_gizmo.orientation in ["local", "normal"]) else "world"
		m.network.send_command("set_pose_bone_transform", arm, p)
	)
	m.vr_rig.bone_selected.connect(m._on_bone_selected)
	m.vr_rig.bone_joint_moved.connect(func(arm: String, bone: String, part: String, d_wr: Vector3, rec: bool) -> void:
		m.network.send_command("move_bone_joint", arm, {
			"bone_name": bone,
			"part": part,
			"delta_pos": [d_wr.x, d_wr.y, d_wr.z],
			"record_undo": rec,
		})
	)
	m.vr_rig.extrude_pull_committed.connect(func(eoid: String, amount: float) -> void:
		var ep: Dictionary = m.mesh_builder.get_selection_params()
		ep["amount"] = clampf(amount, -5.0, 5.0)
		m.network.send_command("extrude", eoid, ep)
	)
	m.vr_rig.proportional_radius_changed.connect(func(r: float) -> void:
		m.spatial_palette.set_status_text("Proportional Radius: %.2fm" % r)
	)
	m.vr_rig.object_lease_requested.connect(m.network.acquire_lease)
	m.vr_rig.object_lease_released.connect(m.network.release_lease)
	m.vr_rig.peer_frustum_clicked.connect(m._on_peer_frustum_clicked)
	m.vr_rig.quick_action_requested.connect(m._handle_quick_action)

	m.desktop_ctrl.set_armature_manager(m.armature_mgr)
	m.desktop_ctrl.set_transform_gizmo(m.transform_gizmo)
	m.desktop_ctrl.object_selected.connect(func(oid: String) -> void: m._on_local_object_selected(oid, false))
	m.desktop_ctrl.object_multi_selected.connect(func(oid: String, additive: bool) -> void: m._on_local_object_selected(oid, additive))
	m.desktop_ctrl.bone_selected.connect(m._on_bone_selected)
	m.desktop_ctrl.bone_joint_moved.connect(func(arm: String, bone: String, part: String, d_wr: Vector3, rec: bool) -> void:
		m.network.send_command("move_bone_joint", arm, {
			"bone_name": bone,
			"part": part,
			"delta_pos": [d_wr.x, d_wr.y, d_wr.z],
			"record_undo": rec,
		})
	)
	m.desktop_ctrl.bone_pose_transform_requested.connect(func(arm: String, bone: String, dp: Vector3, dq: Quaternion, ds: Vector3, kf: bool, rec: bool) -> void:
		var p: Dictionary = {"bone_name": bone, "space": "world", "insert_keyframe": kf, "record_undo": rec}
		if dp.length_squared() > 1e-8:
			p["delta_pos"] = [dp.x, dp.y, dp.z]
		var q: Quaternion = dq.normalized()
		if absf(q.get_angle()) > 1e-5:
			p["delta_rot"] = [q.x, q.y, q.z, q.w]
		if ds.distance_to(Vector3.ONE) > 1e-4:
			p["delta_scale"] = [ds.x, ds.y, ds.z]
			p["scale_space"] = "local" if m.desktop_ctrl.is_pose_scale_local() else "world"
		m.network.send_command("set_pose_bone_transform", arm, p)
	)
	m.desktop_ctrl.subobject_picked.connect(m._on_subobject_picked)
	m.desktop_ctrl.tool_applied.connect(m._on_tool_applied)
	m.desktop_ctrl.object_transform_committed.connect(m._on_object_transform_committed)
	m.desktop_ctrl.objects_transform_committed.connect(m._on_objects_transform_committed)
	m.desktop_ctrl.subobject_move_requested.connect(m._on_subobject_move_requested)
	m.desktop_ctrl.subobject_rotate_requested.connect(m._on_subobject_rotate_requested)
	m.desktop_ctrl.subobject_scale_vec_requested.connect(m._on_subobject_scale_vec_requested)
	m.desktop_ctrl.object_lease_requested.connect(m.network.acquire_lease)
	m.desktop_ctrl.object_lease_released.connect(m.network.release_lease)
	m.desktop_ctrl.peer_frustum_clicked.connect(m._on_peer_frustum_clicked)
	m.desktop_ctrl.tool_selected_from_pie.connect(m._set_active_tool)
	m.desktop_ctrl.primitive_requested.connect(m._request_add_primitive)
	m.desktop_ctrl.quick_action_requested.connect(m._handle_v2_action)
	m.desktop_ctrl.lasso_select_requested.connect(func(polygon: Array, action: String, cam_data: Dictionary) -> void:
		if m._selected_object_id.is_empty() or not m.network.is_connected_and_ready():
			return
		var payload: Dictionary = cam_data.duplicate()
		payload["polygon"] = polygon
		payload["action"] = action
		payload["selection_mode"] = m._selection_mode if m._in_edit_mode else "vertex"
		m.network.send_command("select_lasso", m._selected_object_id, payload)
	)
	m.desktop_ctrl.camera_view_exited.connect(func() -> void:
		if m.mesh_builder != null:
			m.mesh_builder.set_camera_proxy_hidden("", false)
	)
	m.desktop_ctrl.modal_hint_changed.connect(func(txt: String) -> void:
		if m._modal_banner != null:
			m._modal_banner.text = txt
			m._modal_banner.visible = not txt.is_empty()
		if m.workspace_palette != null:
			if txt.strip_edges().is_empty():
				if m.workspace_palette.has_method(&"is_modal_prompt_active") and bool(m.workspace_palette.call(&"is_modal_prompt_active")):
					m.workspace_palette.call(&"clear_modal_prompt")
			elif m.workspace_palette.has_method(&"set_modal_prompt"):
				m.workspace_palette.call(&"set_modal_prompt", txt)
	)

	# Wire SpatialBlend v2 Phase 1-4 Panels, Input Router, Gizmo, Nodes, Timeline & Armature!
	m._wire_v2_signals()


func wire_v2_signals() -> void:
	if m.vr_rig.input_router != null:
		var ir: VRInputRouter = m.vr_rig.input_router
		ir.palette_toggle_requested.connect(func() -> void:
			var p = m.window_mgr.get_panel("workspace_palette")
			if p != null:
				m.window_mgr.set_panel_visible("workspace_palette", not m.window_mgr.is_panel_visible("workspace_palette"))
		)
		ir.clear_selection_requested.connect(func() -> void:
			m._handle_quick_action("clear_selection")
		)
		ir.deep_options_opened.connect(func(anchor: Transform3D) -> void:
			var cam_p: Vector3 = m.vr_rig.xr_camera.global_position if m.vr_rig.xr_camera != null else Vector3.ZERO
			m.workspace_palette.toggle_f9_window(anchor, cam_p)
		)
		ir.scope_toggle_requested.connect(m._toggle_isolate_scope)
		ir.undo_requested.connect(func() -> void:
			if m.uv_paint != null and m.uv_paint.active_mode == "texture_paint":
				return
			m._handle_quick_action("undo")
		)
		ir.redo_requested.connect(func() -> void:
			if m.uv_paint != null and m.uv_paint.active_mode == "texture_paint":
				return
			m._handle_quick_action("redo")
		)
		ir.radius_adjusted.connect(m.vr_rig.adjust_active_radius)
		ir.panel_summon_requested.connect(func(ctrl: XRController3D) -> void:
			var summoned: String = m.window_mgr.summon_panel_along_ray(ctrl)
			if not summoned.is_empty():
				m._show_toast("Summoned panel '%s'" % summoned, Color(0.32, 0.92, 1.0))
		)
		ir.context_radial_requested.connect(func(anchor: Transform3D) -> void:
			var kind: String = _resolve_radial_context_kind(false)
			var cam_p: Vector3 = m.vr_rig.xr_camera.global_position if m.vr_rig.xr_camera != null else Vector3.ZERO
			m.workspace_palette.open_context_radial(anchor, kind, cam_p)
		)
		ir.secondary_radial_requested.connect(func(anchor: Transform3D) -> void:
			var sec_kind: String = _resolve_radial_context_kind(true)
			var cam_p: Vector3 = m.vr_rig.xr_camera.global_position if m.vr_rig.xr_camera != null else Vector3.ZERO
			m.workspace_palette.open_context_radial(anchor, sec_kind, cam_p)
		)
		ir.repeat_last_requested.connect(func() -> void:
			m._handle_v2_action("repeat_last")
		)
		ir.quick_favorites_requested.connect(func() -> void:
			m._handle_v2_action("open_quick_favorites")
		)
		ir.cursor_snap_requested.connect(func(aim_orig: Vector3, aim_dir: Vector3) -> void:
			var hit_p: Vector3 = aim_orig + aim_dir.normalized() * 1.2
			if m.mesh_builder != null and m.mesh_builder.has_method(&"raycast_meshes"):
				var hit_d: Dictionary = m.mesh_builder.call(&"raycast_meshes", aim_orig, aim_dir, 25.0) as Dictionary
				if not hit_d.is_empty() and hit_d.has("position") and bool(hit_d.get("hit", true)):
					hit_p = hit_d["position"] as Vector3
			var local_p: Vector3 = m.world_root.global_transform.affine_inverse() * hit_p if m.world_root != null else hit_p
			m.set_meta(&"cursor_3d_pos", local_p)
			if m.transform_gizmo != null and m.transform_gizmo.has_method(&"set_3d_cursor"):
				m.transform_gizmo.set_3d_cursor(hit_p)
			m.network.send_command("scene_object_ext", "", {"action": "set_cursor", "location": [local_p.x, -local_p.z, local_p.y]})
			m._show_toast("3D Cursor snapped to (%.2f, %.2f, %.2f)" % [local_p.x, -local_p.z, local_p.y], Color(1.0, 0.72, 0.35))
		)
		ir.dom_stick_clicked.connect(func() -> void:
			if m.transform_gizmo != null and m.transform_gizmo.has_method(&"cycle_axis_constraint"):
				m.transform_gizmo.call(&"cycle_axis_constraint")
			else:
				m._handle_v2_action("open_viewport_popovers")
		)
		ir.modal_step_delta.connect(func(step_d: int) -> void:
			m.set_meta(&"modal_step_count", maxi(1, int(m.get_meta(&"modal_step_count", 1)) + step_d))
		)
		ir.context_radial_flicked.connect(func(open_xf: Transform3D, rel_xf: Transform3D, stick_peak: Vector2) -> void:
			var is_sec: bool = bool(ir.get(&"_a_secondary_active")) or ir.is_secondary_radial_modifier_held()
			if (not is_sec) and ir.has_method(&"is_secondary_radial_flick_active"):
				is_sec = bool(ir.call(&"is_secondary_radial_flick_active"))
			if (not is_sec) and ir.has_method(&"is_secondary_radial_active"):
				is_sec = bool(ir.call(&"is_secondary_radial_active"))
			var kind: String = _resolve_radial_context_kind(is_sec)
			var cam_p: Vector3 = m.vr_rig.xr_camera.global_position if m.vr_rig.xr_camera != null else Vector3.ZERO
			m.workspace_palette.resolve_eyes_free_flick(open_xf, rel_xf, kind, cam_p, stick_peak)
		)
		ir.context_radial_closed.connect(m.workspace_palette.close_context_radial)
		m.workspace_palette.context_radial_closed.connect(func(_act: String, _aborted: bool) -> void:
			if m.vr_rig != null and m.vr_rig.input_router != null:
				var ir_ref: VRInputRouter = m.vr_rig.input_router
				if ir_ref.has_method(&"notify_radial_closed"):
					ir_ref.call(&"notify_radial_closed")
				else:
					ir_ref.set(&"_a_toggle_open", false)
					ir_ref.set(&"_a_radial_visual_open", false)
		)
		ir.shading_radial_requested.connect(func(anchor: Transform3D) -> void:
			var cam_p: Vector3 = m.vr_rig.xr_camera.global_position if m.vr_rig.xr_camera != null else Vector3.ZERO
			m.workspace_palette.open_context_radial(anchor, "shading", cam_p)
		)
		ir.shading_radial_flicked.connect(func(open_xf: Transform3D, rel_xf: Transform3D, stick_peak: Vector2) -> void:
			var cam_p: Vector3 = m.vr_rig.xr_camera.global_position if m.vr_rig.xr_camera != null else Vector3.ZERO
			m.workspace_palette.resolve_eyes_free_flick(open_xf, rel_xf, "shading", cam_p, stick_peak)
		)
		ir.shading_radial_closed.connect(m.workspace_palette.close_context_radial)
		m.workspace_palette.context_radial_flick_confirmed.connect(func(_act_id: String) -> void:
			if m.vr_rig.input_router != null:
				m.vr_rig.input_router.trigger_haptic(true, 280.0, 0.42, 0.024)
			m._play_ui_tick_sound(1180.0)
		)
		m.workspace_palette.radial_slice_hovered.connect(func(sidx: int) -> void:
			if sidx >= 0:
				if m.vr_rig.input_router != null:
					m.vr_rig.input_router.trigger_haptic(true, 220.0, 0.28, 0.018)
				m._play_ui_tick_sound(980.0)
		)
		m.workspace_palette.button_hovered.connect(func() -> void:
			if m.vr_rig.input_router != null:
				m.vr_rig.input_router.trigger_haptic(true, 180.0, 0.16, 0.012)
			m._play_ui_tick_sound(740.0)
		)
		m.workspace_palette.dock_slider_changed.connect(m._on_dock_slider_changed)
		m.workspace_palette.settings_changed.connect(m._on_palette_setting_changed)
		ir.bone_snap_cycle_requested.connect(func() -> void:
			var res: Dictionary = m.armature_mgr.toggle_lock_bone_snap()
			if not res.is_empty():
				var st: String = "LOCKED" if bool(res.get("locked", false)) else "UNLOCKED"
				m._show_toast("Bone Snap %s -> %s" % [st, str(res.get("bone", ""))], Color(0.24, 1.0, 0.56))
		)
		ir.two_hand_scale_crossed_one_to_one.connect(func() -> void:
			m._show_toast("World Scale: 1:1 (Haptic Tick)", Color(0.32, 0.96, 0.78))
		)

	m.vr_rig.clone_pull_requested.connect(func(oid: String, linked: bool, lpos: Vector3) -> void:
		if m._in_edit_mode or m._selection_mode != "object":
			var dp: Dictionary = m.mesh_builder.get_selection_params()
			dp["nudge_normal"] = true
			m.network.send_command("duplicate_elements", oid, dp)
			m.mesh_builder.clear_subobject_selection()
		else:
			m.network.send_command("clone_pull", oid, {"linked": linked, "pos": [lpos.x, lpos.y, lpos.z]})
	)
	m.vr_rig.drag_sphere_select_requested.connect(func(oid: String, smode: String, center_wr: Vector3, rad_wr: float, select_action: String) -> void:
		m.network.send_command("select_elements", oid, {
			"selection_mode": smode,
			"sphere_center": [center_wr.x, center_wr.y, center_wr.z],
			"sphere_radius": rad_wr,
			"action": select_action,
		})
	)
	m.vr_rig.gp3_stroke_committed.connect(func(pts: Array, pressures: Array, rad: float) -> void:
		var gp_payload: Dictionary = {
			"points": pts,
			"pressures": pressures,
			"radius": rad,
			"color": [m._gp3_color.r, m._gp3_color.g, m._gp3_color.b, m._gp3_color.a],
		}
		if m.vr_qol != null and m.vr_qol.gp3_loop_record and m.spatial_timeline != null:
			gp_payload["frame"] = m.spatial_timeline.frame_current
		m.network.send_command("add_gp3_stroke", "", gp_payload)
	)
	m.vr_rig.stamp_duplicate_requested.connect(func(oid: String) -> void:
		if not oid.is_empty():
			m.network.send_command("duplicate", oid, {})
			m._show_toast("Stamped Copy of '%s' (Mid-Grab)" % oid, Color(0.28, 0.96, 0.72))
	)
	m.vr_rig.single_shot_modal_committed.connect(func(op_name: String, oid: String, amount: float) -> void:
		if oid.is_empty() or not m.network.is_connected_and_ready():
			if m.workspace_palette != null and m.workspace_palette.has_method(&"clear_modal_prompt"):
				m.workspace_palette.call(&"clear_modal_prompt")
			return
		var params: Dictionary = m.mesh_builder.get_selection_params()
		match op_name:
			"extrude":
				params["amount"] = amount
			"inset":
				params["thickness"] = absf(amount)
				params["depth"] = 0.0
			"bevel":
				params["offset"] = absf(amount)
				params["segments"] = 2
		m.network.send_command(op_name, oid, params)
		var commit_msg: String = "Committed %s (%.2fm) — returned to %s" % [op_name.capitalize(), amount, m._active_tool]
		m._show_toast(commit_msg, Color(0.32, 0.96, 0.78))
		if m.workspace_palette != null and m.workspace_palette.has_method(&"clear_modal_prompt"):
			m.workspace_palette.call(&"clear_modal_prompt", commit_msg)
	)
	m.vr_rig.single_shot_modal_cancelled.connect(func(op_name: String) -> void:
		var cancel_msg: String = "Cancelled %s — returned to %s" % [op_name.capitalize(), m._active_tool]
		m._show_toast(cancel_msg, Color(0.84, 0.88, 0.94))
		if m.workspace_palette != null and m.workspace_palette.has_method(&"clear_modal_prompt"):
			m.workspace_palette.call(&"clear_modal_prompt", cancel_msg)
	)
	m.vr_rig.tool_auto_restored.connect(func(tname: String) -> void:
		m._set_active_tool(tname)
	)

	m.workspace_palette.workspace_selected.connect(func(ws: String) -> void:
		var cam_xf: Transform3D = m.vr_rig.get_camera_world_transform() if m._is_vr_mode else m.desktop_ctrl.get_camera_world_transform()
		m.window_mgr.apply_workspace_layout(ws, cam_xf)
		m._sync_desktop_workspace_label(ws)
		m._show_toast("Workspace: %s" % ws, Color(0.38, 0.88, 1.0))
	)
	m.workspace_palette.tool_selected.connect(m._set_active_tool)
	m.workspace_palette.action_requested.connect(m._handle_v2_action)
	m.workspace_palette.primitive_requested.connect(m._request_add_primitive)
	m.workspace_palette.swatch_requested.connect(func(sw: String) -> void:
		var oid: String = m._get_target_object_id()
		if not oid.is_empty():
			m.network.send_command("apply_swatch", oid, {"swatch": sw})
	)
	m.workspace_palette.redock_requested.connect(func() -> void:
		m.window_mgr.redock_panel_to_hand("workspace_palette")
	)
	m.workspace_palette.hand_swap_requested.connect(m._on_hand_swap_requested)
	m.workspace_palette.f9_parameter_adjusted.connect(func(pname: String, val: float) -> void:
		if not m._pinned_shape_key_obj.is_empty() and not m._pinned_shape_key_name.is_empty() and pname == "value":
			m.network.send_command("shapekey_set_value", m._pinned_shape_key_obj, {"name": m._pinned_shape_key_name, "value": clampf(val, 0.0, 1.0)})
		else:
			m.network.send_command("adjust_last_op", "", {pname: val})
	)
	m.workspace_palette.context_radial_action.connect(func(act_id: String) -> void:
		# Single-Shot Modal Auto-Return for Extrude / Inset / Bevel from ContextRadialMenu in VR!
		if m._is_vr_mode and (act_id in ["extrude", "inset", "bevel"]) and (m._active_tool in ["select", "orb_select"]):
			var target_oid: String = m._get_target_object_id()
			var has_sel: bool = (not target_oid.is_empty()) and (m._selection_mode == "object" or m._get_active_subobject_selection_count(target_oid) > 0)
			if has_sel:
				m.vr_rig.begin_single_shot_modal(act_id, m._active_tool)
				var modal_msg: String = "%s Modal: Drag hand • Trigger=Confirm • B/SupTrig=Cancel" % act_id.capitalize()
				m._show_toast(modal_msg, Color(0.32, 0.94, 1.0))
				if m.workspace_palette != null and m.workspace_palette.has_method(&"set_modal_prompt"):
					m.workspace_palette.call(&"set_modal_prompt", modal_msg)
				return
		m._handle_v2_action(act_id)
	)

	m.file_menu.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		m.network.send_command(op, oid, params)
	)
	m.file_menu.keyboard_requested.connect(func(purpose: String, prompt: String, init_t: String) -> void:
		var cam_xf: Transform3D = m.vr_rig.get_camera_world_transform() if m._is_vr_mode else m.desktop_ctrl.get_camera_world_transform()
		m.virtual_keyboard.open_for(purpose, prompt, init_t, cam_xf)
	)

	m.network_panel.host_mode_changed.connect(func(mode_idx: int) -> void:
		if m._role_option != null:
			m._role_option.select(clampi(mode_idx, 0, 2))
		m._refresh_connection_role_ui()
	)
	m.network_panel.role_changed.connect(func(is_host: bool) -> void:
		if m.network_panel.host_mode_changed.get_connections().is_empty() and m._role_option != null:
			m._role_option.select(0 if is_host else 2)
			m._refresh_connection_role_ui()
	)
	m.network_panel.local_only_toggled.connect(func(on: bool) -> void:
		if m._local_only_check != null:
			m._local_only_check.button_pressed = on
		m._refresh_connection_role_ui()
	)
	m.network_panel.url_changed.connect(func(u: String) -> void:
		if m._url_edit != null:
			m._url_edit.text = u
		m._refresh_connection_role_ui()
	)
	m.network_panel.room_changed.connect(func(rm: String) -> void:
		if m._room_edit != null:
			m._room_edit.text = rm
	)
	m.network_panel.display_name_changed.connect(func(dn: String) -> void:
		if m._name_edit != null:
			m._name_edit.text = dn
		m._refresh_logged_in_users_ui(false)
	)
	m.network_panel.password_changed.connect(func(pw: String) -> void:
		if m._password_edit != null:
			m._password_edit.text = pw
	)
	m.network_panel.generate_password_requested.connect(func() -> void:
		var new_pw: String = LocalStackManager.generate_random_password()
		if m._password_edit != null:
			m._password_edit.text = new_pw
		DisplayServer.clipboard_set(new_pw)
		m._sync_network_panel_ui()
		m._show_toast("Generated random host password & copied to clipboard!", Color(0.28, 0.94, 0.68))
	)
	m.network_panel.copy_password_requested.connect(func() -> void:
		var ptxt: String = m._password_edit.text.strip_edges() if m._password_edit != null else ""
		if ptxt.is_empty():
			m._show_toast("No password set — click Generate first", Color(1.0, 0.72, 0.25))
		else:
			DisplayServer.clipboard_set(ptxt)
			m._show_toast("Copied host password to clipboard", Color(0.36, 0.88, 1.0))
	)
	m.network_panel.copy_share_url_requested.connect(func() -> void:
		var copied_txt: String = m._get_share_invite_text() if m._is_cloud_host_role() else m._get_share_relay_url()
		DisplayServer.clipboard_set(copied_txt)
		m._show_toast("Copied to clipboard: %s" % copied_txt, Color(0.28, 0.94, 0.68))
	)
	m.network_panel.tls_encrypt_toggled.connect(func(on: bool) -> void:
		if m._tls_encrypt_check != null:
			m._tls_encrypt_check.button_pressed = on
		m._refresh_connection_role_ui()
	)
	m.network_panel.tls_self_signed_toggled.connect(func(on: bool) -> void:
		if m._tls_self_signed_check != null:
			m._tls_self_signed_check.button_pressed = on
		m._refresh_connection_role_ui()
	)
	m.network_panel.paste_invite_requested.connect(func() -> void:
		var raw_clip: String = DisplayServer.clipboard_get()
		if m._parse_and_apply_invite_text(raw_clip):
			m._show_toast("Invite loaded from clipboard — click Connect!", Color(0.28, 0.94, 0.68))
		else:
			m._show_toast("Clipboard has no Relay URL or invite text", Color(1.0, 0.72, 0.25))
	)
	m.network_panel.start_stop_host_requested.connect(m._on_start_local_studio_pressed)
	m.network_panel.connect_toggle_requested.connect(m._on_connect_button_pressed)
	m.network_panel.vr_mode_toggle_requested.connect(m._request_toggle_vr_mode)
	m.network_panel.keyboard_requested.connect(func(purpose: String, prompt: String, init_t: String) -> void:
		var cam_xf: Transform3D = m.vr_rig.get_camera_world_transform() if m._is_vr_mode else m.desktop_ctrl.get_camera_world_transform()
		m.virtual_keyboard.open_for(purpose, prompt, init_t, cam_xf)
	)
	m.network_panel.self_mute_toggled.connect(m._set_self_voice_muted)
	m.network_panel.peer_ui_hidden_toggled.connect(m._set_peer_ui_hidden)
	m.network_panel.peer_voice_mute_toggled.connect(m._set_peer_voice_muted)
	m.network_panel.avatar_scale_changed.connect(m.set_local_avatar_scale)
	m.network_panel.kick_peer_requested.connect(m._on_kick_peer_requested)

	m.outliner_panel.object_selected.connect(m._on_local_object_selected)
	m.outliner_panel.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		m.network.send_command(op, oid, params)
	)
	m.outliner_panel.rename_requested.connect(func(oid: String) -> void:
		m._rename_target_id = oid
		var cam_xf: Transform3D = m.vr_rig.get_camera_world_transform() if m._is_vr_mode else m.desktop_ctrl.get_camera_world_transform()
		m.virtual_keyboard.open_for("rename", "Rename '%s':" % oid, oid, cam_xf)
	)
	m.outliner_panel.parent_selected_requested.connect(func(parent_oid: String) -> void:
		var sel_ids: Array[String] = m.mesh_builder.get_selected_object_ids()
		var count: int = 0
		for sid in sel_ids:
			if sid != parent_oid:
				m.network.send_command("parent_object", sid, {"parent_id": parent_oid})
				count += 1
		if count == 0:
			m._show_toast("Multi-select child object(s) + parent first, then click Parent", Color(1.0, 0.78, 0.28))
	)

	m.properties_panel.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		if op == "add_boolean_cutter":
			if oid.is_empty():
				m._show_toast("Boolean Cutter requires a selected target Mesh object first", Color(1.0, 0.72, 0.28))
				return
			if m._in_edit_mode:
				m._show_toast("Switch to Object Mode before adding a live Boolean Cutter", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command(op, oid, params)
			m._show_toast("Added Boolean Cutter on '%s' — grab the crimson cylinder to carve live!" % oid, Color(0.32, 0.96, 0.78))
			return
		m.network.send_command(op, oid, params)
	)
	m.properties_panel.drag_to_slot_bound.connect(func(owner_id: String, mname: String, dropped_id: String) -> void:
		m._show_toast("Bound '%s' -> %s.%s" % [dropped_id, owner_id, mname], Color(0.24, 1.0, 0.72))
	)
	m.properties_panel.shape_key_pinned_to_puppet.connect(func(oid: String, kname: String) -> void:
		if m._pinned_shape_key_obj == oid and m._pinned_shape_key_name == kname:
			m._pinned_shape_key_obj = ""
			m._pinned_shape_key_name = ""
			if m.vr_rig.input_router != null:
				m.vr_rig.input_router.set_puppet_param_override("")
			m._show_toast("Unpinned Shape Key '%s' from Radial Puppet" % kname, Color(0.84, 0.88, 0.94))
			return
		m._pinned_shape_key_obj = oid
		m._pinned_shape_key_name = kname
		m.workspace_palette.set_last_op_meta("shapekey:" + kname, "value", 0.5, 0.0, 1.0)
		if m.vr_rig.input_router != null:
			m.vr_rig.input_router.set_puppet_param_override("shapekey")
		m._show_toast("Pinned Shape Key '%s' to Y/B Hold Radial Puppet! (Click again to unpin)" % kname, Color(0.32, 0.96, 0.84))
	)
	m.properties_panel.weight_group_selected.connect(func(oid: String, gname: String) -> void:
		if m.uv_paint != null:
			m.uv_paint.weight_group_name = gname
		var is_wp: bool = (m._active_blender_ui_mode == "weight_paint") or (m.uv_paint != null and m.uv_paint.active_mode == "weight_paint")
		if m.topo_overlay != null and is_wp:
			m.topo_overlay.set_weight_overlay_enabled(true)
		var target_oid: String = oid if not oid.is_empty() else (m.uv_paint.target_object_id if m.uv_paint != null else "")
		if not target_oid.is_empty():
			m.network.send_command("weight_set_active_group", target_oid, {"group_name": gname})
		m._show_toast("Weight Group '%s' active on '%s'" % [gname, target_oid], Color(0.28, 0.92, 1.0))
	)
	m.properties_panel.weight_mode_selected.connect(func(wmode: String) -> void:
		m.uv_paint.weight_mode = wmode
		m._sync_context_dock_ui()
		m._show_toast("Weight Paint Mode: %s" % wmode, Color(1.0, 0.72, 0.24))
	)
	m.properties_panel.active_color_changed.connect(func(col: Color) -> void:
		m._gp3_color = col
		m.vr_rig.set_gp3_color(col)
		m.uv_paint.brush_color = col
	)
	m.properties_panel.gp3_width_changed.connect(func(rad: float) -> void:
		m._gp3_radius = rad
		m.vr_rig.set_gp3_radius(rad)
	)

	m.uv_editor.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		var merged: Dictionary = params.duplicate()
		if op == "uv_mark_seam" and bool(merged.get("use_active_selection", false)):
			merged.erase("use_active_selection")
			var sel_p: Dictionary = m.mesh_builder.get_selection_params()
			for sk in sel_p.keys():
				merged[sk] = sel_p[sk]
		m.network.send_command(op, oid, merged)
	)
	m.uv_editor.paint_blend_mode_selected.connect(func(bmode: String) -> void:
		m.uv_paint.paint_blend_mode = bmode
		m._show_toast("3D Paint Brush: %s" % bmode.to_upper(), Color(0.32, 0.96, 0.84))
	)
	m.uv_editor.paint_flood_fill_requested.connect(func() -> void:
		m.uv_paint.trigger_flood_fill()
	)
	m.uv_paint.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		m.network.send_command(op, oid, params)
	)
	m.uv_paint.target_auto_selected.connect(func(oid: String) -> void:
		if not oid.is_empty():
			m._on_local_object_selected(oid, false)
	)
	m.uv_paint.texture_updated.connect(func(_oid: String, tex: ImageTexture) -> void:
		m.uv_editor.set_canvas_texture(tex)
	)
	m.render_lookdev.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		m.network.send_command(op, oid, params)
	)
	m.render_lookdev.status_toast.connect(m._show_toast)
	m.render_lookdev.keyboard_requested.connect(func(purpose: String, prompt: String, init_t: String) -> void:
		var cam_xf: Transform3D = m.vr_rig.get_camera_world_transform() if m._is_vr_mode else m.desktop_ctrl.get_camera_world_transform()
		m.virtual_keyboard.open_for(purpose, prompt, init_t, cam_xf)
	)
	m.workspace_palette.keyboard_requested.connect(func(purpose: String, prompt: String, init_t: String) -> void:
		var cam_xf: Transform3D = m.vr_rig.get_camera_world_transform() if m._is_vr_mode else m.desktop_ctrl.get_camera_world_transform()
		m.virtual_keyboard.open_for(purpose, prompt, init_t, cam_xf)
	)
	if m.camera_monitor != null:
		m.camera_monitor.render_requested.connect(func(cam_name: String) -> void:
			var r_cam_xf: Transform3D = m.vr_rig.get_camera_world_transform() if m._is_vr_mode else m.desktop_ctrl.get_camera_world_transform()
			if m.render_lookdev != null:
				m.render_lookdev.show_rendering_placeholder(r_cam_xf, "BLENDER_EEVEE")
			var rparams: Dictionary = {"engine": "BLENDER_EEVEE", "width": 1280, "height": 720, "samples": 24}
			if not cam_name.is_empty():
				rparams["camera_name"] = cam_name
			m.network.send_command("render_still", cam_name, rparams)
			m._show_toast("Rendering Blender camera '%s'..." % (cam_name if not cam_name.is_empty() else "Active"), Color(0.28, 0.96, 0.72))
		)
		m.camera_monitor.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
			m.network.send_command(op, oid, params)
		)
		m.camera_monitor.snap_view_requested.connect(func(cam_name: String) -> void:
			if cam_name.is_empty():
				return
			var cam_local_xf: Transform3D = m.mesh_builder.get_camera_live_local_transform(cam_name)
			var cam_world_xf: Transform3D = m.world_root.global_transform * cam_local_xf
			if m._is_vr_mode and m.vr_rig != null:
				m.vr_rig.align_rig_to_camera_transform(cam_world_xf)
			elif m.desktop_ctrl != null and m.desktop_ctrl.has_method("snap_to_camera"):
				m.desktop_ctrl.snap_to_camera(cam_world_xf, m.mesh_builder.get_camera_lens_mm(cam_name))
			m.mesh_builder.set_camera_proxy_hidden(cam_name, true)
			m._show_toast("Camera View: %s [Numpad 0]" % cam_name, Color(0.36, 0.90, 1.0))
		)
	# Shape Key RadialPuppet scrubbing is routed once via workspace_palette.f9_parameter_adjusted.

	m.virtual_keyboard.submitted.connect(m._on_virtual_keyboard_submitted)

	m.node_graph.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		m.network.send_command(op, oid, params)
	)
	m.node_graph.graph_visibility_changed.connect(func(vis: bool) -> void:
		m.workspace_palette.set_nodes_view_active(vis)
		if m.node_sidebar != null and not vis:
			m.node_sidebar.set_sidebar_visible(false)
	)
	m.node_graph.tree_state_applied.connect(func(st: Dictionary, active_nd: String) -> void:
		if m.node_sidebar != null:
			m.node_sidebar.sync_tree_state(st, active_nd)
			if not m.node_graph.is_packed:
				m.node_sidebar.dock_beside_graph(m.node_graph)
				m.node_sidebar.set_sidebar_visible(true)
			else:
				m.node_sidebar.set_sidebar_visible(false)
	)
	m.node_graph.node_selected.connect(func(nm: String) -> void:
		if m.node_sidebar != null:
			m.node_sidebar.set_selected_node(nm)
	)
	m.node_graph.sidebar_toggle_requested.connect(func() -> void:
		if m.node_sidebar != null:
			m.node_sidebar.dock_beside_graph(m.node_graph)
			m.node_sidebar.toggle_sidebar_visible()
	)
	if m.node_sidebar != null:
		m.node_sidebar.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
			m.network.send_command(op, oid, params)
		)
		m.node_sidebar.node_picked_from_sidebar.connect(func(nm: String) -> void:
			m.node_graph.select_node(nm)
		)
		m.node_sidebar.add_node_browser_requested.connect(func() -> void:
			m.node_graph.open_add_node_browser(m.node_graph.global_position + Vector3(0.0, 0.05, 0.10))
		)
		m.node_sidebar.pack_toggle_requested.connect(func() -> void:
			m.node_graph.toggle_pack()
		)
		m.node_sidebar.hide_graph_requested.connect(func() -> void:
			m.node_graph.set_graph_visible(false)
		)
		m.node_sidebar.wire_colors_toggled.connect(func(on: bool) -> void:
			m.node_graph.set_wire_colors_enabled(on)
		)
	if m.vse_panel != null:
		m.vse_panel.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
			m.network.send_command(op, oid, params)
		)
	if m.motion_track_panel != null:
		m.motion_track_panel.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
			m.network.send_command(op, oid, params)
		)
	for ext_p in [m.spreadsheet_panel, m.image_editor_panel, m.asset_browser_panel, m.preferences_panel, m.f3_search_panel, m.viewport_popovers_panel, m.viewport_sidebar_panel, m.adjust_last_op_panel, m.editor_inspector_panel]:
		if ext_p != null:
			ext_p.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
				m.network.send_command(op, oid if not oid.is_empty() else m._selected_object_id, params)
			)
	if m.viewport_popovers_panel != null and m.viewport_popovers_panel.has_signal(&"local_viewport_option_changed"):
		m.viewport_popovers_panel.connect(&"local_viewport_option_changed", func(popover: String, key: String, val: Variant) -> void:
			m._apply_local_viewport_option(popover, key, val)
		)
	if m.viewport_sidebar_panel != null and m.viewport_sidebar_panel.has_signal(&"local_view_setting_changed"):
		m.viewport_sidebar_panel.connect(&"local_view_setting_changed", func(key: String, val: Variant) -> void:
			m._apply_local_viewport_option("sidebar_view", key, val)
		)
	m.spatial_timeline.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		var eff_oid: String = oid if not oid.is_empty() else m._get_target_object_id()
		if op in ["insert_keyframe", "delete_keyframe", "set_keyframe_interpolation"] and eff_oid.is_empty():
			m._show_toast("Select an object or pose bone first to edit Keyframes", Color(1.0, 0.72, 0.28))
			return
		m.network.send_command(op, eff_oid, params)
	)
	m.armature_mgr.command_requested.connect(func(op: String, oid: String, params: Dictionary) -> void:
		m.network.send_command(op, oid, params)
	)
	m.transform_gizmo.angle_snap_tick.connect(func(deg: float) -> void:
		if m.vr_rig.input_router != null:
			m.vr_rig.input_router.trigger_haptic(true, 220.0, 0.35, 0.02)
		m._show_toast("Angle Snap: %.0f°" % deg, Color(0.42, 0.90, 1.0))
	)


func _resolve_radial_context_kind(secondary: bool = false) -> String:
	var base_kind: String = ""
	var mode: String = str(m._active_blender_ui_mode).to_lower()
	var tool: String = str(m._active_tool).to_lower()
	if mode == "gp3_draw" or mode == "gp3" or tool == "gp3_draw" or tool == "gp3":
		base_kind = "gp3"
	elif mode == "vertex_paint" or tool == "vertex_paint":
		base_kind = "vertex_paint"
	elif mode == "curves_sculpt" or tool == "curves_sculpt":
		base_kind = "curves_sculpt"
	elif mode == "particle_edit" or tool == "particle_edit":
		base_kind = "particle_edit"
	if base_kind.is_empty() and (m._in_edit_mode or mode == "edit"):
		if m.mesh_builder != null and not str(m._selected_object_id).is_empty():
			var meta: Dictionary = m.mesh_builder.get_object_meta(m._selected_object_id)
			var obj_type: String = str(meta.get("obj_type", "")).to_upper()
			if obj_type == "CURVE" or obj_type == "SURFACE":
				base_kind = "curve_edit"
	if base_kind.is_empty() and m.window_mgr != null:
		if m.window_mgr.is_panel_visible("vse_editor"):
			base_kind = "vse"
		elif m.window_mgr.is_panel_visible("motion_track"):
			base_kind = "clip_mask" if (mode == "clip_mask" or bool(m.get_meta(&"clip_mask_mode", false))) else "clip_track"
		elif m.window_mgr.is_panel_visible("uv_editor"):
			base_kind = "uv_editor"
		elif m.window_mgr.is_panel_visible("image_editor"):
			base_kind = "image_editor"
	if base_kind.is_empty():
		base_kind = _resolve_base_radial_kind_from_main()
	if secondary:
		return ContextRadialMenu.resolve_secondary_kind(base_kind)
	return base_kind


func _resolve_base_radial_kind_from_main() -> String:
	for mi in m.get_method_list():
		if mi is Dictionary and str((mi as Dictionary).get("name", "")) == "_resolve_active_radial_context_kind":
			var margs: Variant = (mi as Dictionary).get("args", [])
			if margs is Array and (margs as Array).size() >= 1:
				return str(m.call(&"_resolve_active_radial_context_kind", false))
			break
	return str(m.call(&"_resolve_active_radial_context_kind"))


func _wire_host_extension_signals() -> void:
	m.network.gui_handoff_ready_received.connect(func(info: Dictionary) -> void:
		var target_lbl: String = "GUI" if bool(info.get("target_gui", true)) else "Headless"
		var banner: String = "Host switching Blender to %s mode..." % target_lbl
		if m.workspace_palette != null and m.workspace_palette.has_method(&"set_status_text"):
			m.workspace_palette.set_status_text(banner)
		m._show_toast(banner, Color(0.42, 0.90, 1.0))
	)
	m.network.gp3_layers_state_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_gp3_layers_state", st)
		if m.properties_panel != null and m.properties_panel.has_method(&"apply_gp3_layers_state"):
			m.properties_panel.call(&"apply_gp3_layers_state", st)
		if m.outliner_panel != null and m.outliner_panel.has_method(&"apply_gp3_layers_state"):
			m.outliner_panel.call(&"apply_gp3_layers_state", st)
		var layers_v: Variant = st.get("layers", [])
		if layers_v is Array and not (layers_v as Array).is_empty():
			m._show_toast("GP3 Layers synced (%d)" % (layers_v as Array).size(), Color(0.42, 0.90, 1.0))
	)
	m.network.mask_list_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_mask_list", st)
		if m.motion_track_panel != null and m.motion_track_panel.has_method(&"apply_mask_list"):
			m.motion_track_panel.call(&"apply_mask_list", st)
		if m.image_editor_panel != null and m.image_editor_panel.has_method(&"apply_mask_list"):
			m.image_editor_panel.call(&"apply_mask_list", st)
		var masks_v: Variant = st.get("masks", [])
		if masks_v is Array and not (masks_v as Array).is_empty():
			m._show_toast("Masks synced (%d)" % (masks_v as Array).size(), Color(0.42, 0.90, 1.0))
	)
	m.network.light_linking_state_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_light_linking_state", st)
		if m.properties_panel != null and m.properties_panel.has_method(&"apply_light_linking_state"):
			m.properties_panel.call(&"apply_light_linking_state", st)
		if m.render_lookdev != null and m.render_lookdev.has_method(&"apply_light_linking_state"):
			m.render_lookdev.call(&"apply_light_linking_state", st)
		var emitter_s: String = str(st.get("emitter", ""))
		var coll_s: String = str(st.get("collection", ""))
		var detail: String = coll_s if not coll_s.is_empty() else emitter_s
		m._show_toast("Light Linking updated%s" % ((": " + detail) if not detail.is_empty() else ""), Color(0.42, 0.90, 1.0))
	)
	m.network.bake_result_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_bake_result", st)
		if m.render_lookdev != null and m.render_lookdev.has_method(&"apply_bake_result"):
			m.render_lookdev.call(&"apply_bake_result", st)
		if m.uv_editor != null and m.uv_editor.has_method(&"apply_bake_result"):
			m.uv_editor.call(&"apply_bake_result", st)
		if m.image_editor_panel != null and m.image_editor_panel.has_method(&"apply_bake_result"):
			m.image_editor_panel.call(&"apply_bake_result", st)
		var btype: String = str(st.get("bake_type", st.get("object_id", "ok")))
		m._show_toast("Bake complete: %s" % btype, Color(0.28, 0.96, 0.72))
	)
	m.network.blend_contents_state_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_blend_contents_state", st)
		if m.asset_browser_panel != null and m.asset_browser_panel.has_method(&"apply_blend_contents_state"):
			m.asset_browser_panel.call(&"apply_blend_contents_state", st)
		if m.file_menu != null and m.file_menu.has_method(&"apply_blend_contents_state"):
			m.file_menu.call(&"apply_blend_contents_state", st)
		var fpath: String = str(st.get("filepath", st.get("filename", "")))
		m._show_toast("Blend library loaded: %s" % fpath.get_file(), Color(0.42, 0.90, 1.0))
	)
	m.network.bone_collections_state_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_bone_collections_state", st)
		if m.properties_panel != null and m.properties_panel.has_method(&"apply_bone_collections_state"):
			m.properties_panel.call(&"apply_bone_collections_state", st)
		if m.armature_mgr != null and m.armature_mgr.has_method(&"apply_bone_collections_state"):
			m.armature_mgr.call(&"apply_bone_collections_state", st)
		var colls_v: Variant = st.get("collections", [])
		var cnt: int = (colls_v as Array).size() if colls_v is Array else 0
		m._show_toast("Bone Collections (%d)" % cnt, Color(0.42, 0.90, 1.0))
	)
	m.network.pose_assets_state_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_pose_assets_state", st)
		if m.asset_browser_panel != null and m.asset_browser_panel.has_method(&"apply_pose_assets_state"):
			m.asset_browser_panel.call(&"apply_pose_assets_state", st)
		if m.properties_panel != null and m.properties_panel.has_method(&"apply_pose_assets_state"):
			m.properties_panel.call(&"apply_pose_assets_state", st)
		var assets_v: Variant = st.get("pose_assets", st.get("assets", []))
		var cnt: int = (assets_v as Array).size() if assets_v is Array else 0
		m._show_toast("Pose Assets (%d)" % cnt, Color(0.42, 0.90, 1.0))
	)
	m.network.keying_sets_state_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_keying_sets_state", st)
		if m.spatial_timeline != null and m.spatial_timeline.has_method(&"apply_keying_sets_state"):
			m.spatial_timeline.call(&"apply_keying_sets_state", st)
		if m.properties_panel != null and m.properties_panel.has_method(&"apply_keying_sets_state"):
			m.properties_panel.call(&"apply_keying_sets_state", st)
		var ks_v: Variant = st.get("keying_sets", [])
		var cnt: int = (ks_v as Array).size() if ks_v is Array else 0
		m._show_toast("Keying Sets (%d)" % cnt, Color(0.42, 0.90, 1.0))
	)
	m.network.timeline_markers_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_timeline_markers", st)
		if m.spatial_timeline != null and m.spatial_timeline.has_method(&"apply_timeline_markers"):
			m.spatial_timeline.call(&"apply_timeline_markers", st)
		if m.vse_panel != null and m.vse_panel.has_method(&"apply_timeline_markers"):
			m.vse_panel.call(&"apply_timeline_markers", st)
		var mk_v: Variant = st.get("markers", [])
		var cnt: int = int(st.get("count", (mk_v as Array).size() if mk_v is Array else 0))
		m._show_toast("Timeline Markers (%d)" % cnt, Color(0.42, 0.90, 1.0))
	)
	m.network.reload_strips_received.connect(func(st: Dictionary) -> void:
		m.set_meta(&"last_reload_strips", st)
		if m.vse_panel != null and m.vse_panel.has_method(&"apply_reload_strips"):
			m.vse_panel.call(&"apply_reload_strips", st)
		var cnt: int = int(st.get("reloaded", 0))
		m._show_toast("VSE strips reloaded (%d)" % cnt, Color(0.42, 0.90, 1.0))
	)
	m.network.host_event_received.connect(func(ev_type: String, st: Dictionary) -> void:
		m.set_meta(&"last_host_event", {"type": ev_type, "data": st})
		match ev_type:
			"mask_state":
				if m.motion_track_panel != null and m.motion_track_panel.has_method(&"apply_mask_state"):
					m.motion_track_panel.call(&"apply_mask_state", st)
			"markers_state":
				if m.spatial_timeline != null and m.spatial_timeline.has_method(&"apply_markers_state"):
					m.spatial_timeline.call(&"apply_markers_state", st)
			"view_layer_state":
				if m.properties_panel != null and m.properties_panel.has_method(&"apply_view_layer_state"):
					m.properties_panel.call(&"apply_view_layer_state", st)
			"asset_catalogs_state":
				if m.asset_browser_panel != null and m.asset_browser_panel.has_method(&"apply_asset_catalogs_state"):
					m.asset_browser_panel.call(&"apply_asset_catalogs_state", st)
			"recovery_files_state":
				if m.file_menu != null and m.file_menu.has_method(&"apply_recovery_files_state"):
					m.file_menu.call(&"apply_recovery_files_state", st)
	)
