extends RefCounted
class_name SpatialActionDispatcher

## Dispatches radial, palette, keyboard, and window actions on behalf of main.gd.

var m: Node = null


func _init(main_node: Node) -> void:
	m = main_node


func _get_vse_strip_or_warn() -> String:
	var sn: String = ""
	if m.vse_panel != null and m.vse_panel.has_method("get_selected_strip_name"):
		sn = str(m.vse_panel.get_selected_strip_name()).strip_edges()
	if sn.is_empty():
		m._show_toast("Select a VSE strip first", Color(1.0, 0.72, 0.28))
	return sn


func _get_active_image_or_warn() -> String:
	var img: String = ""
	if m.image_editor_panel != null and m.image_editor_panel.has_method("get_active_image_name"):
		img = str(m.image_editor_panel.get_active_image_name()).strip_edges()
	if img.is_empty():
		m._show_toast("Select an image first", Color(1.0, 0.72, 0.28))
	return img


func _get_object_type(oid: String) -> String:
	if oid.is_empty() or m == null or m.mesh_builder == null:
		return ""
	var meta: Dictionary = m.mesh_builder.get_object_meta(oid)
	var otype: String = str(meta.get("obj_type", "")).strip_edges().to_upper()
	if not otype.is_empty():
		return otype
	if m.mesh_builder.has_method("is_armature_object") and m.mesh_builder.is_armature_object(oid):
		return "ARMATURE"
	return ""


func _is_compositor_tree() -> bool:
	if m == null or m.node_graph == null:
		return false
	return str(m.node_graph.tree_kind).strip_edges().to_upper() == "COMPOSITOR"


func _has_node_target(oid: String) -> bool:
	return (not oid.is_empty()) or _is_compositor_tree()


func _get_active_mask_name() -> String:
	if m == null:
		return "SpatialMask"
	var meta_name: String = str(m.get_meta(&"active_mask_name", "")).strip_edges()
	if not meta_name.is_empty():
		return meta_name
	var mtp: Variant = m.get("motion_track_panel")
	if mtp != null and mtp.has_method("get_active_mask_name"):
		var panel_name: String = str(mtp.call("get_active_mask_name")).strip_edges()
		if not panel_name.is_empty():
			return panel_name
	return "SpatialMask"


func _cleanup_before_mode_switch(oid: String, next_mode: String) -> void:
	if m == null:
		return
	if m.vr_rig != null:
		if m.vr_rig.has_method("cancel_active_interaction"):
			m.vr_rig.call("cancel_active_interaction")
		if m.vr_rig.has_method("cancel_single_shot_modal"):
			m.vr_rig.call("cancel_single_shot_modal")
		if m.vr_rig.has_method("cancel_active_grab"):
			m.vr_rig.call("cancel_active_grab")
	if m.desktop_ctrl != null:
		if m.desktop_ctrl.has_method("cancel_active_modal"):
			m.desktop_ctrl.call("cancel_active_modal")
		elif m.desktop_ctrl.has_method("_cancel_modal_transform"):
			m.desktop_ctrl.call("_cancel_modal_transform")
	if m.workspace_palette != null and m.workspace_palette.has_method("set_status_idle"):
		m.workspace_palette.call("set_status_idle")
	if next_mode != "weight_paint":
		m._set_weight_paint_mode(false, oid, false)
		if m.mesh_builder != null and m.mesh_builder.has_method("set_weight_paint_visual_mode"):
			m.mesh_builder.set_weight_paint_visual_mode(false)
	if next_mode != "texture_paint" and next_mode != "weight_paint":
		if m.uv_paint != null and not m.uv_paint.active_mode.is_empty():
			m.uv_paint.set_paint_mode("", "")
	if next_mode != "edit" and m.mesh_builder != null:
		m.mesh_builder.clear_subobject_selection()
		if m.mesh_builder.has_method("set_proportional_visual"):
			m.mesh_builder.set_proportional_visual(false, 0.5, false)
	if next_mode == "object" or next_mode == "edit":
		var cur_tool: String = str(m._active_tool)
		if cur_tool in ["sculpt", "gp3_draw", "texture_paint", "weight_paint", "vertex_paint", "pose"] or cur_tool.begins_with("sculpt_"):
			m._set_active_tool("select")


func dispatch(action_id: String) -> void:
	var oid: String = m._get_target_object_id()
	var cam_xf: Transform3D = m.vr_rig.get_camera_world_transform() if m._is_vr_mode else m.desktop_ctrl.get_camera_world_transform()

	if action_id.begins_with("open_properties_tab:"):
		var req_tab: int = int(action_id.substr(20))
		m.properties_panel.open_at_tab(req_tab, cam_xf)
		return
	if action_id.begins_with("shade:"):
		var sm: String = action_id.substr(6)
		m.mesh_builder.set_viewport_shading(sm)
		m.workspace_palette.set_active_shading_mode(m.mesh_builder.get_viewport_shading())
		var friendly_map: Dictionary = {
			"material": "Material (Textures & PBR)",
			"solid": "Solid Clay (No Textures)",
			"solid_wire": "Faces + Wireframe",
			"wireframe": "Wireframe Mesh",
			"xray": "X-Ray (See-Through)",
			"face_orientation": "Face Orientation (Blue=Front / Red=Back)",
			"uv_grid": "UV Map Grid",
		}
		var lbl: String = str(friendly_map.get(m.mesh_builder.get_viewport_shading(), sm.to_upper()))
		m._show_toast("Viewport View: %s" % lbl, Color(0.36, 0.88, 1.0))
		return
	if action_id.begins_with("mode:"):
		var md: String = action_id.substr(5).strip_edges().to_lower()
		var otype: String = _get_object_type(oid)
		if md == "edit":
			if oid.is_empty() or not (otype in ["MESH", "ARMATURE", "CURVE", "SURFACE", "FONT", "META", "LATTICE", "CURVES", "GREASEPENCIL"]):
				m._show_toast("Select an editable object (Mesh, Armature, Curve, etc.) to enter Edit Mode", Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(oid, "edit")
			m._in_edit_mode = true
			m._active_blender_ui_mode = "edit"
			if otype == "ARMATURE":
				m._set_selection_mode("object")
			else:
				m._set_selection_mode("vertex")
			if m.transform_gizmo != null:
				m.transform_gizmo.set_context_mode("edit")
			if m.workspace_palette != null:
				m.workspace_palette.set_blender_context_mode("edit", otype, "vertex")
			m.network.send_command("set_edit_mode", oid, {"enabled": true})
		elif md == "sculpt":
			if oid.is_empty() or not (otype in ["MESH", "GREASEPENCIL", "CURVES"]):
				m._show_toast("Select a Mesh, Grease Pencil, or Curves object to enter Sculpt Mode", Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(oid, "sculpt")
			m._in_edit_mode = false
			m._active_blender_ui_mode = "sculpt"
			m._set_selection_mode("object")
			m._set_active_tool("sculpt")
			if m.workspace_palette != null:
				m.workspace_palette.set_blender_context_mode("sculpt", otype, "object")
			var sculpt_bmode: String = "SCULPT_GREASE_PENCIL" if otype == "GREASEPENCIL" else ("SCULPT_CURVES" if otype == "CURVES" else "SCULPT")
			m.network.send_command("set_blender_mode", oid, {"mode": sculpt_bmode})
		elif md == "paint" or md == "texture_paint":
			if oid.is_empty() or otype != "MESH":
				m._show_toast("Select a Mesh object to enter Texture Paint Mode", Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(oid, "texture_paint")
			m._in_edit_mode = false
			m._active_blender_ui_mode = "texture_paint"
			m._set_selection_mode("object")
			if m.uv_paint != null:
				m.uv_paint.set_paint_mode("texture_paint", oid)
			m._set_active_tool("texture_paint")
			if m.workspace_palette != null:
				m.workspace_palette.set_blender_context_mode("texture_paint", "MESH", "object")
			m.network.send_command("set_blender_mode", oid, {"mode": "TEXTURE_PAINT"})
		elif md == "vertex_paint":
			if oid.is_empty() or not (otype in ["MESH", "GREASEPENCIL"]):
				m._show_toast("Select a Mesh or Grease Pencil object to enter Vertex Paint Mode", Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(oid, "vertex_paint")
			m._in_edit_mode = false
			m._active_blender_ui_mode = "vertex_paint"
			m._set_selection_mode("object")
			m._set_active_tool("select")
			if m.workspace_palette != null:
				m.workspace_palette.set_blender_context_mode("vertex_paint", otype, "object")
			var vp_bmode: String = "VERTEX_GREASE_PENCIL" if otype == "GREASEPENCIL" else "VERTEX_PAINT"
			m.network.send_command("set_blender_mode", oid, {"mode": vp_bmode})
		elif md == "draw" or md == "gp3_draw":
			if otype in ["CAMERA", "LIGHT", "EMPTY", "ARMATURE", "LIGHT_PROBE", "SPEAKER"]:
				m._show_toast("Cannot enter Grease Pencil Draw Mode on %s" % otype, Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(oid, "gp3_draw")
			m._in_edit_mode = false
			m._active_blender_ui_mode = "gp3_draw"
			m._set_selection_mode("object")
			m._set_active_tool("gp3_draw")
			if m.workspace_palette != null:
				m.workspace_palette.set_blender_context_mode("gp3_draw", otype if not otype.is_empty() else "GREASEPENCIL", "object")
			if otype == "GREASEPENCIL":
				m.network.send_command("set_blender_mode", oid, {"mode": "PAINT_GREASE_PENCIL"})
		elif md == "pose":
			var arm_target: String = ""
			if otype == "ARMATURE":
				arm_target = oid
			elif otype == "MESH" or oid.is_empty():
				if m.mesh_builder != null:
					arm_target = m.mesh_builder.get_bound_armature_id(oid)
					if arm_target.is_empty():
						arm_target = m.mesh_builder.get_first_armature_id()
			if arm_target.is_empty():
				m._show_toast("Select an Armature or rigged Mesh to enter Pose Mode", Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(arm_target, "pose")
			if arm_target != m._selected_object_id:
				m._on_local_object_selected(arm_target, false)
			oid = arm_target
			m._in_edit_mode = false
			m._active_blender_ui_mode = "pose"
			m._set_selection_mode("object")
			if m.transform_gizmo != null:
				m.transform_gizmo.set_context_mode("pose")
			if m.workspace_palette != null:
				m.workspace_palette.set_enter_pose_prompt(false)
				m.workspace_palette.set_blender_context_mode("pose", "ARMATURE", "vertex")
			m._set_active_tool("rotate")
			m.network.send_command("set_blender_mode", arm_target, {"mode": "POSE"})
		elif md == "weight_paint" or md == "weight":
			var wp_target: String = oid
			if otype == "ARMATURE" and m.mesh_builder != null:
				wp_target = m.mesh_builder.get_skinned_mesh_for_armature(oid)
			var wp_type: String = _get_object_type(wp_target)
			if wp_target.is_empty() or not (wp_type in ["MESH", "GREASEPENCIL"]):
				m._show_toast("Select a Mesh or rigged Armature to enter Weight Paint Mode", Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(wp_target, "weight_paint")
			m._set_weight_paint_mode(true, wp_target, true)
			return
		else:
			_cleanup_before_mode_switch(oid, "object")
			m._in_edit_mode = false
			m._active_blender_ui_mode = "object"
			m._set_selection_mode("object")
			if m.transform_gizmo != null:
				m.transform_gizmo.set_context_mode("object")
			if m.workspace_palette != null:
				var om_exit: Dictionary = m.mesh_builder.get_object_meta(oid) if (not oid.is_empty() and m.mesh_builder != null) else {}
				m.workspace_palette.set_blender_context_mode("object", str(om_exit.get("obj_type", "MESH")), "vertex")
			m.network.send_command("set_edit_mode", oid, {"enabled": false})
			m.network.send_command("set_blender_mode", oid, {"mode": "OBJECT"})
		m._show_toast("Mode: %s" % md.to_upper(), Color(0.42, 0.92, 1.0))
		return

	if action_id.begins_with("snap:"):
		var snap_act: String = action_id.substr(5)
		var sp: Dictionary = {"action": snap_act}
		if snap_act == "selection_to_cursor_offset":
			sp = {"action": "selection_to_cursor", "keep_offset": true}
		m.network.send_command("viewport_action_op", oid, sp)
		return
	if action_id.begins_with("orient:"):
		m.network.send_command("viewport_action_op", oid, {"action": "set_transform_orientation", "orientation": action_id.substr(7)})
		return
	if action_id.begins_with("pivot:"):
		m.network.send_command("viewport_action_op", oid, {"action": "set_pivot_point", "pivot": action_id.substr(6)})
		return
	if action_id.begins_with("prop_falloff:"):
		m.network.send_command("viewport_action_op", oid, {"action": "set_proportional", "enabled": true, "falloff": action_id.substr(13)})
		return
	if action_id.begins_with("subsurf_level:"):
		var lvl: int = int(action_id.substr(14))
		m.network.send_command("add_modifier", oid, {"mod_type": "SUBSURF", "levels": lvl})
		m._show_toast("Subdivision Level %d [Ctrl+%d]" % [lvl, lvl], Color(0.45, 0.88, 1.0))
		return
	match action_id:
		"toggle_edit_mode", "mode_edit", "edit_mode":
			var entering_edit: bool = not m._in_edit_mode
			if entering_edit:
				var otype_ed: String = _get_object_type(oid)
				if oid.is_empty() or not (otype_ed in ["MESH", "ARMATURE", "CURVE", "SURFACE", "FONT", "META", "LATTICE", "CURVES", "GREASEPENCIL"]):
					m._show_toast("Select an editable object (Mesh, Armature, Curve, etc.) to enter Edit Mode", Color(1.0, 0.72, 0.28))
					return
			_cleanup_before_mode_switch(oid, "edit" if entering_edit else "object")
			var is_arm_t: bool = m._is_selected_object_armature()
			m._in_edit_mode = entering_edit
			m._active_blender_ui_mode = "edit" if entering_edit else "object"
			m._set_selection_mode("object" if (is_arm_t or not entering_edit) else "vertex")
			if is_arm_t and m._active_tool == "orb_select":
				m._set_active_tool("select")
			if m.transform_gizmo != null:
				m.transform_gizmo.set_context_mode(m._active_blender_ui_mode)
			if m.workspace_palette != null:
				var ometa: Dictionary = m.mesh_builder.get_object_meta(oid) if (not oid.is_empty() and m.mesh_builder != null) else {}
				m.workspace_palette.set_blender_context_mode(m._active_blender_ui_mode, str(ometa.get("obj_type", "MESH")), "vertex")
			if not oid.is_empty():
				m.network.send_command("set_edit_mode", oid, {"enabled": entering_edit})
				if not entering_edit:
					m.network.send_command("set_blender_mode", oid, {"mode": "OBJECT"})
		"add_single_bone":
			m.network.send_command("add_armature", "", {"preset": "single_bone", "name": "Armature"})
			m._show_toast("Added Single Bone Armature (Select & press [Tab] to Edit Bones)", Color(0.32, 0.96, 0.78))
		"add_bone":
			if oid.is_empty():
				m._show_toast("Select an Armature in Edit Mode first to Add Bone", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("add_bone", oid, {})
		"extrude_bone":
			if oid.is_empty():
				m._show_toast("Select an Armature bone in Edit Mode first to Extrude Bone", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("extrude_bone", oid, {
				"bone_name": m.armature_mgr.active_bone_name,
				"part": m.armature_mgr.active_bone_part,
				"length": 0.35,
			})
		"subdivide_bone":
			if oid.is_empty():
				m._show_toast("Select an Armature bone in Edit Mode first to Subdivide Bone", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("subdivide_bone", oid, {"bone_name": m.armature_mgr.active_bone_name, "cuts": 1})
		"delete_bone":
			if oid.is_empty():
				m._show_toast("Select an Armature bone in Edit Mode first to Delete Bone", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("delete_bone", oid, {"bone_name": m.armature_mgr.active_bone_name})
		"duplicate_bone":
			if oid.is_empty():
				m._show_toast("Select an Armature bone in Edit Mode first to Duplicate Bone", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("duplicate_bone", oid, {"bone_name": m.armature_mgr.active_bone_name})
		"parent_bone_edit":
			if oid.is_empty():
				m._show_toast("Select child & parent bones in Armature Edit Mode first", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("parent_bone_edit", oid, {"connected": false})
		"clear_bone_parent":
			if oid.is_empty():
				m._show_toast("Select an Armature bone in Edit Mode first to Clear Parent", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("clear_bone_parent", oid, {"bone_name": m.armature_mgr.active_bone_name})
		"symmetrize_armature":
			if oid.is_empty():
				m._show_toast("Select an Armature first to Symmetrize Bones (.L -> .R)", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("symmetrize_armature", oid, {})
		"toggle_armature_x_mirror":
			if oid.is_empty():
				m._show_toast("Select an Armature first to toggle X-Mirror", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("set_armature_x_mirror", oid, {})
		"bind_auto_weights":
			var bind_sel: Array[String] = m._selected_object_ids.duplicate()
			if bind_sel.is_empty() and not oid.is_empty():
				bind_sel.append(oid)
			if bind_sel.is_empty():
				m._show_toast("Select a Mesh + Armature (or active Mesh) first to Bind Auto-Weights", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("parent_to_armature", oid, {
				"bind_mode": "auto_weights",
				"selected_objects": bind_sel,
			})
		"toggle_multi_select":
			m._multi_select_mode = not m._multi_select_mode
			if m.vr_rig != null:
				m.vr_rig.set_multi_select_mode(m._multi_select_mode)
			if m.workspace_palette != null:
				m.workspace_palette.set_multi_select_active(m._multi_select_mode)
			m._show_toast("Multi-Select Mode: %s" % ("ON (Tap objects to add/toggle)" if m._multi_select_mode else "OFF"), Color(1.0, 0.78, 0.24) if m._multi_select_mode else Color(0.36, 0.88, 1.0))
		"sel_vert":
			if oid.is_empty() or _get_object_type(oid) != "MESH":
				m._show_toast("Select a Mesh object first for Vertex Edit Mode", Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(oid, "edit")
			m._in_edit_mode = true
			m._active_blender_ui_mode = "edit"
			m._set_selection_mode("vertex")
			m.topo_overlay.set_selection_mode("vertex")
			if m.workspace_palette != null:
				m.workspace_palette.set_blender_context_mode("edit", "MESH", "vertex")
			m.network.send_command("set_edit_mode", oid, {"enabled": true, "edit_select_mode": "vertex"})
		"sel_edge":
			if oid.is_empty() or _get_object_type(oid) != "MESH":
				m._show_toast("Select a Mesh object first for Edge Edit Mode", Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(oid, "edit")
			m._in_edit_mode = true
			m._active_blender_ui_mode = "edit"
			m._set_selection_mode("edge")
			m.topo_overlay.set_selection_mode("edge")
			if m.workspace_palette != null:
				m.workspace_palette.set_blender_context_mode("edit", "MESH", "edge")
			m.network.send_command("set_edit_mode", oid, {"enabled": true, "edit_select_mode": "edge"})
		"sel_face":
			if oid.is_empty() or _get_object_type(oid) != "MESH":
				m._show_toast("Select a Mesh object first for Face Edit Mode", Color(1.0, 0.72, 0.28))
				return
			_cleanup_before_mode_switch(oid, "edit")
			m._in_edit_mode = true
			m._active_blender_ui_mode = "edit"
			m._set_selection_mode("face")
			m.topo_overlay.set_selection_mode("face")
			if m.workspace_palette != null:
				m.workspace_palette.set_blender_context_mode("edit", "MESH", "face")
			m.network.send_command("set_edit_mode", oid, {"enabled": true, "edit_select_mode": "face"})
		"select_all":
			if m._in_edit_mode or m._selection_mode != "object":
				if not oid.is_empty():
					m.mesh_builder.clear_subobject_selection()
					m.network.send_command("select_all", oid, {"select": true, "selection_mode": m._selection_mode})
			else:
				m._selection_explicitly_cleared = false
				var all_vis_ids: Array[String] = []
				for cand_oid in m.mesh_builder.get_all_selectable_object_ids():
					var n_cand: Node3D = m.mesh_builder.get_object_node(str(cand_oid))
					if n_cand != null and n_cand.visible:
						all_vis_ids.append(str(cand_oid))
				if not all_vis_ids.is_empty():
					m._selected_object_ids = all_vis_ids
					if m._selected_object_id.is_empty() or not (m._selected_object_id in m._selected_object_ids):
						m._selected_object_id = m._selected_object_ids[0]
					m._apply_local_selection_state(m._selected_object_id)
					m._show_toast("Selected All (%d Visible Objects)" % m._selected_object_ids.size(), Color(0.36, 0.90, 1.0))
				m.network.send_command("select_all", "", {"select": true, "selection_mode": "object"})
		"select_none":
			m._handle_quick_action("clear_selection")
		"select_linked":
			if not oid.is_empty():
				m.network.send_command("select_linked", oid, m.mesh_builder.get_selection_params())
				m.mesh_builder.clear_subobject_selection()
		"hide_selected":
			if not oid.is_empty():
				var hp: Dictionary = m.mesh_builder.get_selection_params()
				m.network.send_command("hide_elements", oid, hp)
				if m._in_edit_mode or m._selection_mode != "object":
					m.mesh_builder.clear_subobject_selection()
					m._refresh_selection_ui_state()
		"toggle_snap":
			m.transform_gizmo.snap_enabled = not m.transform_gizmo.snap_enabled
			if m.vr_rig.input_router != null:
				m.vr_rig.input_router.update_diegetic_status(m._selection_mode, m.transform_gizmo.snap_enabled, m.transform_gizmo.get_symmetry_summary(), m.spatial_env.passthrough_enabled)
			m._show_toast("Snapping: %s" % ("ON" if m.transform_gizmo.snap_enabled else "OFF"), Color(0.36, 0.92, 0.78))
		"toggle_xray":
			var next_sm: String = "material" if m.mesh_builder.get_viewport_shading() == "xray" else "xray"
			m.mesh_builder.set_viewport_shading(next_sm)
			m.workspace_palette.set_active_shading_mode(next_sm)
			m._show_toast("Viewport View: %s" % ("X-Ray (See-Through)" if next_sm == "xray" else "Material (Textures & PBR)"), Color(0.36, 0.88, 1.0))
		"toggle_diorama":
			var is_walk: bool = m.spatial_env.toggle_scale_mode()
			if m.vr_rig.input_router != null:
				m.vr_rig.input_router.set_walk_mode(is_walk)
			m._show_toast("Scale Mode: %s" % ("1:1 Architectural Walk" if is_walk else "Diorama Workbench"), Color(0.36, 0.90, 1.0))
		"toggle_passthrough":
			var mr_on: bool = m.spatial_env.set_passthrough(not m.spatial_env.passthrough_enabled, m._xr_interface)
			if m.vr_rig.input_router != null:
				m.vr_rig.input_router.update_diegetic_status(m._selection_mode, m.transform_gizmo.snap_enabled, m.transform_gizmo.get_symmetry_summary(), mr_on)
			m._show_toast("Mixed Reality Passthrough: %s" % ("ON" if mr_on else "OFF"), Color(0.36, 0.96, 0.80))
		"open_files":
			m.file_menu.toggle_visible(cam_xf)
		"open_network":
			if m._is_vr_mode:
				m._sync_network_panel_ui()
				m.network_panel.toggle_visible(cam_xf)
			else:
				if m._connect_card != null:
					m._connect_card.visible = not m._connect_card.visible
					if m._network_config_btn != null:
						m._network_config_btn.set_pressed_no_signal(m._connect_card.visible)
		"toggle_vr_mode":
			m._request_toggle_vr_mode()
		"toggle_blender_gui":
			m._request_toggle_blender_gui()
		"open_materials":
			m.properties_panel.open_at_tab(0, cam_xf)
		"open_add_primitives":
			m.window_mgr.set_panel_visible("workspace_palette", true)
			m.workspace_palette.open_add_primitives_page()
		"tool_select":
			m._set_active_tool("select")
			if m.workspace_palette != null:
				m.workspace_palette.set_orb_brush_active(false, m.vr_rig.is_orb_select_remove_mode())
			m._show_toast("Tool: Point Select (Trigger picks • Transform is separate)", Color(0.36, 0.88, 1.0))
		"tool_orb_select":
			if m._active_tool == "orb_select":
				m.vr_rig.set_orb_select_remove_mode(not m.vr_rig.is_orb_select_remove_mode())
			m._set_active_tool("orb_select")
			if m.workspace_palette != null:
				m.workspace_palette.set_orb_brush_active(true, m.vr_rig.is_orb_select_remove_mode())
			m._show_toast("Orb Select: %s (Support X = invert • Stick U/D = Resize)" % ("REMOVE (-)" if m.vr_rig.is_orb_select_remove_mode() else "ADD (+)"), Color(0.28, 0.92, 1.0))
		"orb_toggle_mode":
			m.vr_rig.set_orb_select_remove_mode(not m.vr_rig.is_orb_select_remove_mode())
			m._set_active_tool("orb_select")
			if m.workspace_palette != null:
				m.workspace_palette.set_orb_brush_active(true, m.vr_rig.is_orb_select_remove_mode())
			m._show_toast("Orb Select Mode: %s" % ("REMOVE (-)" if m.vr_rig.is_orb_select_remove_mode() else "ADD (+)"), Color(1.0, 0.42, 0.34) if m.vr_rig.is_orb_select_remove_mode() else Color(0.28, 0.92, 1.0))
		"orb_mode_add":
			m.vr_rig.set_orb_select_remove_mode(false)
			m._set_active_tool("orb_select")
			if m.workspace_palette != null:
				m.workspace_palette.set_orb_brush_active(true, false)
			m._show_toast("Orb Select Mode: ADD (+)", Color(0.28, 0.92, 1.0))
		"orb_mode_remove":
			m.vr_rig.set_orb_select_remove_mode(true)
			m._set_active_tool("orb_select")
			if m.workspace_palette != null:
				m.workspace_palette.set_orb_brush_active(true, true)
			m._show_toast("Orb Select Mode: REMOVE (-)", Color(1.0, 0.42, 0.34))
		"open_uv_editor":
			m.uv_editor.toggle_visible(cam_xf, oid)
		"open_lookdev":
			m.render_lookdev.toggle_visible(cam_xf)
		"open_compositor_nodes":
			if m.node_graph != null:
				m.node_graph.tree_kind = "COMPOSITOR"
				m.node_graph.set_graph_visible(true)
				m._active_blender_ui_mode = "nodes"
				m.network.send_command("unpack_node_tree", "", {"tree_kind": "COMPOSITOR"})
				m._show_toast("Opened 3D Compositor Node Tree", Color(0.66, 0.56, 1.0))
		"open_vse":
			if m.vse_panel != null:
				m.vse_panel.toggle_visible(cam_xf)
		"open_motion_track":
			if m.motion_track_panel != null:
				m.motion_track_panel.toggle_visible(cam_xf)
		"open_spreadsheet":
			if m.spreadsheet_panel != null:
				m.spreadsheet_panel.set_active_object(oid)
				m.spreadsheet_panel.open_panel(cam_xf)
		"open_image_editor":
			if m.image_editor_panel != null:
				m.image_editor_panel.set_active_object(oid)
				m.image_editor_panel.open_panel(cam_xf)
		"open_asset_browser":
			if m.asset_browser_panel != null:
				m.asset_browser_panel.set_active_object(oid)
				m.asset_browser_panel.open_panel(cam_xf)
		"open_preferences":
			if m.preferences_panel != null:
				m.preferences_panel.open_panel(cam_xf)
		"open_f3_tools":
			if m.f3_search_panel != null:
				m.f3_search_panel.set_active_object(oid)
				m.f3_search_panel.open_panel(cam_xf)
		"open_viewport_popovers":
			if m.viewport_popovers_panel != null:
				m.viewport_popovers_panel.open_popover("snapping", cam_xf)
		"open_viewport_sidebar":
			if m.viewport_sidebar_panel != null:
				m.viewport_sidebar_panel.set_active_context(oid, m._active_blender_ui_mode, m._active_tool)
				m.viewport_sidebar_panel.open_tab("tool", cam_xf)
		"open_adjust_last_op":
			if m.adjust_last_op_panel != null:
				m.adjust_last_op_panel.open_panel(cam_xf)
		"open_editor_inspector":
			if m.editor_inspector_panel != null:
				m.editor_inspector_panel.set_active_object(oid)
				m.editor_inspector_panel.open_editor("graph", cam_xf)
		"toggle_camera_monitor":
			if m.camera_monitor != null:
				m.camera_monitor.toggle_visible(cam_xf)
		"toggle_tex_paint":
			var on_tp: bool = m.uv_paint.active_mode != "texture_paint"
			if on_tp:
				if not oid.is_empty() and _get_object_type(oid) != "MESH":
					m._show_toast("Texture Paint requires a Mesh object", Color(1.0, 0.72, 0.28))
					return
				_cleanup_before_mode_switch(oid, "texture_paint")
				m._in_edit_mode = false
				m._set_selection_mode("object")
				m.uv_paint.set_paint_mode("texture_paint", oid)
				m.topo_overlay.set_weight_overlay_enabled(false)
				m._set_active_tool("texture_paint")
				m._active_blender_ui_mode = "texture_paint"
				if m.workspace_palette != null:
					m.workspace_palette.set_blender_context_mode("texture_paint", "MESH", "object")
				if not oid.is_empty():
					m.network.send_command("set_blender_mode", oid, {"mode": "TEXTURE_PAINT"})
			else:
				_cleanup_before_mode_switch(oid, "object")
				m._in_edit_mode = false
				m.uv_paint.set_paint_mode("", "")
				m.topo_overlay.set_weight_overlay_enabled(false)
				m._set_active_tool("select")
				m._active_blender_ui_mode = "object"
				if m.workspace_palette != null:
					m.workspace_palette.set_blender_context_mode("object", "MESH", "object")
				if not oid.is_empty():
					m.network.send_command("set_blender_mode", oid, {"mode": "OBJECT"})
			m._show_toast("3D Texture Paint: %s" % ("ON (Trigger paints, Swatches & Sliders on Hand Dock)" if on_tp else "OFF"), Color(0.32, 0.96, 0.84))
		"toggle_weight_paint":
			var on_wp: bool = m.uv_paint.active_mode != "weight_paint" and m._active_blender_ui_mode != "weight_paint"
			if on_wp:
				var wp_t: String = oid
				if not oid.is_empty() and _get_object_type(oid) == "ARMATURE" and m.mesh_builder != null:
					wp_t = m.mesh_builder.get_skinned_mesh_for_armature(oid)
				var wp_ty: String = _get_object_type(wp_t)
				if wp_t.is_empty() or not (wp_ty in ["MESH", "GREASEPENCIL"]):
					m._show_toast("Select a Mesh or rigged Armature to enter Weight Paint Mode", Color(1.0, 0.72, 0.28))
					return
				_cleanup_before_mode_switch(wp_t, "weight_paint")
				m._set_weight_paint_mode(true, wp_t, true)
			else:
				_cleanup_before_mode_switch(oid, "object")
				m._set_weight_paint_mode(false, oid, true)
		"toggle_measure":
			var on_m: bool = m._active_tool != "measure"
			m._set_active_tool("measure" if on_m else "select")
			m._show_toast("3D Tape Measure: %s" % ("ON (Hold Trigger to measure)" if on_m else "OFF"), Color(1.0, 0.90, 0.24))
		"toggle_proportional":
			var new_p: bool = not m.spatial_palette.is_proportional_enabled()
			m.spatial_palette.set_proportional_enabled(new_p)
			m._sync_context_dock_ui()
			if m.mesh_builder != null:
				var sub_ok: bool = m._get_active_subobject_selection_count(oid) > 0
				m.mesh_builder.set_proportional_visual(new_p and (m._active_tool in ["move", "rotate", "scale"]), m.vr_rig.get_proportional_radius(), sub_ok)
			m._show_toast("Proportional Editing: %s (Support Stick U/D resizes radius)" % ("ON" if new_p else "OFF"), Color(0.32, 0.88, 1.0))
		"keyframe_pose":
			if not oid.is_empty():
				var kp_params: Dictionary = {"frame": m.spatial_timeline.frame_current}
				if m._is_selected_object_armature() and m._active_blender_ui_mode == "pose" and not m.armature_mgr.active_bone_name.is_empty():
					kp_params["bone_name"] = m.armature_mgr.active_bone_name
				m.network.send_command("insert_keyframe", oid, kp_params)
		"parent_bone":
			var snap_res: Dictionary = m.armature_mgr.toggle_lock_bone_snap()
			if not snap_res.is_empty():
				m._show_toast("Bone Snap %s -> %s" % ["LOCKED" if bool(snap_res.get("locked", false)) else "UNLOCKED", str(snap_res.get("bone", ""))], Color(0.24, 1.0, 0.56))
			else:
				m._show_toast("Hold a prop near an Armature bone to snap-parent it", Color(0.45, 0.88, 1.0))
		"uv_mark_seam":
			if not oid.is_empty():
				m.network.send_command("uv_mark_seam", oid, m.mesh_builder.get_selection_params())
		"uv_clear_seam":
			if not oid.is_empty():
				var p_clr: Dictionary = m.mesh_builder.get_selection_params()
				p_clr["clear"] = true
				m.network.send_command("uv_mark_seam", oid, p_clr)
		"uv_smart_unwrap":
			if not oid.is_empty():
				m.network.send_command("uv_unwrap", oid, {"method": "SMART", "margin": 0.02})
		"uv_unwrap":
			if not oid.is_empty():
				m.network.send_command("uv_unwrap", oid, {"method": "ANGLE_BASED", "margin": 0.02})
		"uv_pack_islands":
			if not oid.is_empty():
				m.network.send_command("uv_pack_islands", oid, {"margin": 0.02, "rotate": true})
		"uv_pin":
			if not oid.is_empty():
				m.network.send_command("uv_pin", oid, {"invert": true})
		"paint_blend_toggle":
			if m.uv_paint != null:
				var cur_bm: String = m.uv_paint.paint_blend_mode.strip_edges().to_lower()
				var is_erase: bool = (cur_bm == "erase" or cur_bm == "erase_alpha" or cur_bm == "eraser")
				m.uv_paint.paint_blend_mode = "draw" if is_erase else "erase_alpha"
				m._show_toast("3D Paint Mode: %s" % ("DRAW" if is_erase else "ERASE"), Color(0.32, 0.96, 0.84))
		"paint_flood_fill":
			if m.uv_paint != null and not oid.is_empty():
				m.uv_paint.target_object_id = oid
				m.uv_paint.trigger_flood_fill()
		"paint_new_texture":
			if oid.is_empty():
				m._show_toast("Select a Mesh first to create a 1K Paint Texture", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("paint_new_texture", oid, {"width": 1024, "height": 1024})
		"paint_undo":
			if oid.is_empty():
				m._show_toast("Select a painted Mesh first to Undo Paint", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("paint_undo", oid, {})
		"paint_redo":
			if oid.is_empty():
				m._show_toast("Select a painted Mesh first to Redo Paint", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("paint_redo", oid, {})
		"uv_checker_toggle":
			if oid.is_empty():
				m._show_toast("Select a Mesh first to toggle UV Checker", Color(1.0, 0.72, 0.28))
				return
			m._uv_checker_enabled = not m._uv_checker_enabled
			m.network.send_command("uv_checker_toggle", oid, {"enabled": m._uv_checker_enabled, "resolution": 1024})
			m._show_toast("UV Checker: %s" % ("ON" if m._uv_checker_enabled else "OFF"), Color(1.0, 0.82, 0.22))
		"uv_checker_on":
			if oid.is_empty():
				m._show_toast("Select a Mesh first to enable UV Checker", Color(1.0, 0.72, 0.28))
				return
			m._uv_checker_enabled = true
			m.network.send_command("uv_checker_toggle", oid, {"enabled": true, "resolution": 1024})
		"uv_checker_off":
			if oid.is_empty():
				m._show_toast("Select a Mesh first to disable UV Checker", Color(1.0, 0.72, 0.28))
				return
			m._uv_checker_enabled = false
			m.network.send_command("uv_checker_toggle", oid, {"enabled": false})
		"open_keyboard":
			m.virtual_keyboard.open_for("search", "F3 Universal Command Search:", "", cam_xf)
		"open_search":
			if m.f3_search_panel != null:
				m.f3_search_panel.set_active_object(oid)
				m.f3_search_panel.open_panel(cam_xf)
			else:
				m.virtual_keyboard.open_for("search", "F3 Universal Search (e.g. extrude, relax_loops, unpack_geonodes):", "", cam_xf)
		"open_f9":
			if m.adjust_last_op_panel != null:
				m.adjust_last_op_panel.open_panel(cam_xf)
			else:
				m.workspace_palette.toggle_f9_window(cam_xf, cam_xf.origin)
		"repeat_last":
			m.network.send_command("repeat_last", oid, {})
			m._show_toast("Repeat Last Operation [Shift+R]", Color(0.45, 0.88, 1.0))
		"open_file_menu":
			if m.file_menu != null:
				m.file_menu.open_panel(cam_xf)
		"open_quick_favorites":
			if m.f3_search_panel != null:
				m.f3_search_panel.set_active_object(oid)
				m.f3_search_panel.open_panel(cam_xf)
			m._show_toast("Quick Favorites [Q]", Color(0.55, 0.90, 1.0))
		"open_context_menu":
			if m.f3_search_panel != null:
				m.f3_search_panel.set_active_object(oid)
				m.f3_search_panel.open_panel(cam_xf)
			m._show_toast("Context Menu [RMB]", Color(0.55, 0.90, 1.0))
		"toggle_lock_object_modes":
			var cur_lock: bool = not bool(m.get_meta(&"lock_object_modes", true))
			m.set_meta(&"lock_object_modes", cur_lock)
			m.network.send_command("set_blender_mode", oid, {"lock_object_mode": cur_lock})
			m._show_toast("Lock Object Modes: %s" % ("ON" if cur_lock else "OFF"), Color(0.45, 0.88, 1.0))
		"clear_location":
			m.network.send_command("scene_object_ext", oid, {"action": "clear_location"})
		"clear_rotation":
			m.network.send_command("scene_object_ext", oid, {"action": "clear_rotation"})
		"clear_scale":
			m.network.send_command("scene_object_ext", oid, {"action": "clear_scale"})
		"clear_transforms":
			m.network.send_command("scene_object_ext", oid, {"action": "clear_transforms"})
		"unparent":
			m.network.send_command("scene_object_ext", oid, {"action": "parent_clear", "type": "CLEAR_KEEP_TRANSFORM"})
		"mirror_x":
			m.network.send_command("scene_object_ext", oid, {"action": "mirror", "axis": "X"})
		"link_data":
			m.network.send_command("scene_object_ext", oid, {"action": "link_data", "link_type": "OBDATA"})
		"move_collection":
			if oid.is_empty():
				m._show_toast("Select an object first to Move to Collection", Color(1.0, 0.72, 0.28))
				return
			var col_target: String = "Collection"
			if m.outliner_panel != null and m.outliner_panel.has_method("get_active_collection_name"):
				var cn: String = str(m.outliner_panel.get_active_collection_name()).strip_edges()
				if not cn.is_empty():
					col_target = cn
			m.network.send_command("move_to_collection", oid, {"collection": col_target})
		"delete_global":
			m.network.send_command("scene_object_ext", oid, {"action": "delete_global"})
		"select_invert":
			m.network.send_command("scene_object_ext", oid, {"action": "select_invert"})
		"select_grouped":
			m.network.send_command("scene_object_ext", oid, {"action": "select_grouped", "type": "TYPE"})
		"select_linked_objects":
			m.network.send_command("scene_object_ext", oid, {"action": "select_linked", "type": "OBDATA"})
		"cycle_select_tool":
			var tools: Array[String] = ["tweak", "box", "circle", "lasso"]
			var cur_i: int = (int(m.get_meta(&"select_tool_idx", 0)) + 1) % tools.size()
			m.set_meta(&"select_tool_idx", cur_i)
			m._show_toast("Select Tool [W]: %s" % tools[cur_i].capitalize(), Color(0.45, 0.88, 1.0))
		"toggle_annotations":
			var ann_on: bool = not bool(m.get_meta(&"annotations_active", false))
			m.set_meta(&"annotations_active", ann_on)
			if m.desktop_ctrl != null:
				m.desktop_ctrl.set_meta(&"desktop_brush_mode_active", ann_on)
			m._show_toast("3D Annotations [D]: %s" % ("DRAW" if ann_on else "OFF"), Color(0.95, 0.62, 0.85))
		"open_context_help":
			if m.f3_search_panel != null:
				m.f3_search_panel.open_panel(cam_xf)
			m._show_toast("Context Help [F1] • VR: Dom A Radial, SupTrig+A Secondary, Dom A x2 Repeat, SupX+Y Favorites", Color(0.55, 0.90, 1.0))
		"toggle_quad_view":
			var qv: bool = not bool(m.get_meta(&"quad_view_active", false))
			m.set_meta(&"quad_view_active", qv)
			m._show_toast("Quad View [Ctrl+Alt+Q]: %s" % ("ON" if qv else "OFF"), Color(0.45, 0.88, 1.0))
		"toggle_clipping_box":
			var cb: bool = not bool(m.get_meta(&"clipping_box_active", false))
			m.set_meta(&"clipping_box_active", cb)
			m._show_toast("Clipping Region [Alt+B]: %s" % ("ON" if cb else "OFF"), Color(0.45, 0.88, 1.0))
		"transfer_mode":
			m.network.send_command("viewport_action_op", oid, {"action": "transfer_mode", "target_object_id": oid})
		"align_camera_to_view":
			var view_xf: Transform3D = cam_xf
			var have_view: bool = false
			if m._is_vr_mode and m.vr_rig != null:
				view_xf = m.vr_rig.get_camera_world_transform()
				have_view = true
			elif m.desktop_ctrl != null and m.desktop_ctrl.camera != null:
				view_xf = m.desktop_ctrl.camera.global_transform
				have_view = true
			if have_view:
				var local_xf: Transform3D = m.world_root.global_transform.affine_inverse() * view_xf if m.world_root != null else view_xf
				var q: Quaternion = local_xf.basis.orthonormalized().get_rotation_quaternion()
				m.network.send_command("set_camera_props", "", {
					"align_to_view": true,
					"pos": [local_xf.origin.x, local_xf.origin.y, local_xf.origin.z],
					"rot": [q.x, q.y, q.z, q.w],
				})
				m._show_toast("Aligned Camera to View [Ctrl+Alt+0]", Color(0.45, 0.88, 1.0))
		"vertex_edge_slide":
			m.network.send_command("mesh_edit_ext", oid, {"action": "vertex_slide", "factor": 0.2})
		"shrink_fatten":
			m.network.send_command("mesh_edit_ext", oid, {"action": "shrink_fatten", "offset": 0.05})
		"mesh_clean_up":
			m.network.send_command("mesh_edit_ext", oid, {"action": "clean_up"})
		"recalc_normals":
			m.network.send_command("mesh_edit_ext", oid, {"action": "normals", "op": "recalc"})
		"edge_crease":
			m.network.send_command("mesh_edit_ext", oid, {"action": "edge_crease", "value": 1.0})
		"uv_average_scale":
			m.network.send_command("uv_ext", oid, {"action": "average_islands_scale"})
		"uv_weld_align":
			m.network.send_command("uv_ext", oid, {"action": "weld"})
		"uv_minimize_stretch":
			m.network.send_command("uv_ext", oid, {"action": "minimize_stretch"})
		"uv_sync_sel":
			m.network.send_command("uv_ext", oid, {"action": "uv_sync_selection"})
		"curve_extrude":
			m.network.send_command("edit_curve_ops", oid, {"action": "extrude_point"})
		"curve_subdivide":
			m.network.send_command("edit_curve_ops", oid, {"action": "subdivide", "cuts": 1})
		"curve_handle_auto":
			m.network.send_command("edit_curve_ops", oid, {"action": "set_handle_type", "handle_type": "AUTO"})
		"curve_toggle_cyclic":
			m.network.send_command("edit_curve_ops", oid, {"action": "toggle_cyclic"})
		"curve_switch_dir":
			m.network.send_command("edit_curve_ops", oid, {"action": "switch_direction"})
		"curve_tilt_radius":
			m.network.send_command("edit_curve_ops", oid, {"action": "set_tilt_radius", "tilt": 0.25, "radius": 1.2})
		"curve_convert_mesh":
			m.network.send_command("edit_curve_ops", oid, {"action": "convert_to_mesh"})
		"insert_keyframe_keyingset":
			m.network.send_command("insert_keyframe_keyingset", oid, {})
			m._show_toast("Insert Keyframe with Keying Set [K]", Color(1.0, 0.84, 0.25))
		"open_keying_set_picker":
			m.network.send_command("timeline_markers_keysets", oid, {"op": "keyingset_list"})
			if m.properties_panel != null:
				m.properties_panel.open_at_tab(0, cam_xf)
			m._show_toast("Keying Sets [Shift+K]", Color(1.0, 0.84, 0.25))
		"clear_keyframes":
			m.network.send_command("clear_keyframes", oid, {})
			m._show_toast("Cleared Keyframes [Shift+Alt+I]", Color(1.0, 0.45, 0.35))
		"jump_keyframe_next":
			m.network.send_command("timeline_markers_keysets", oid, {"op": "jump_keyframe", "direction": "next"})
		"jump_keyframe_prev":
			m.network.send_command("timeline_markers_keysets", oid, {"op": "jump_keyframe", "direction": "prev"})
		"jump_frame_start":
			m.network.send_command("set_frame", "", {"frame": 1})
		"jump_frame_end":
			m.network.send_command("set_frame", "", {"frame": 250})
		"play_reverse":
			if m.spatial_timeline != null:
				m.spatial_timeline.set_meta(&"play_reverse", true)
				m.spatial_timeline.toggle_play_pause()
			m._show_toast("Play Reverse [Shift+Ctrl+Space]", Color(0.45, 0.88, 1.0))
		"timeline_add_marker":
			m.network.send_command("timeline_markers_keysets", oid, {"op": "marker_add", "name": "Marker"})
		"timeline_preview_range":
			m.network.send_command("timeline_markers_keysets", oid, {"op": "preview_range_set", "use_preview_range": true})
		"pose_breakdowner":
			m.network.send_command("pose_ext", oid, {"op": "breakdowner", "factor": 0.5})
		"pose_push":
			m.network.send_command("pose_ext", oid, {"op": "push_pose", "factor": 0.25})
		"pose_relax":
			m.network.send_command("pose_ext", oid, {"op": "relax_pose", "factor": 0.5})
		"pose_propagate":
			m.network.send_command("pose_ext", oid, {"op": "propagate_pose"})
		"pose_add_ik":
			m.network.send_command("pose_ext", oid, {"op": "add_ik_constraint", "chain_count": 2})
		"graph_add_envelope":
			m.network.send_command("fmodifier_op", oid, {"action": "add", "type": "ENVELOPE"})
		"graph_smooth":
			m.network.send_command("fcurve_channel_op", oid, {"op": "smooth"})
		"graph_bake":
			m.network.send_command("fcurve_channel_op", oid, {"op": "bake"})
		"graph_euler_filter":
			m.network.send_command("fcurve_channel_op", oid, {"op": "euler_filter"})
		"graph_extrap_cyclic":
			m.network.send_command("fcurve_channel_op", oid, {"op": "extrapolation", "extrapolation": "MAKE_CYCLIC"})
		"graph_handle_type":
			m.network.send_command("fcurve_channel_op", oid, {"op": "handle_type", "handle_type": "AUTO_CLAMPED"})
		"image_render_slot":
			m.network.send_command("image_editor_op", "", {"action": "render_slot_cycle"})
		"pose_motion_paths":
			if oid.is_empty():
				m._show_toast("Select an object first for Motion Paths", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("get_motion_path", oid, {})
		"nla_push_down":
			if oid.is_empty():
				m._show_toast("Select an object first for NLA", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("nla_op", oid, {"action": "push_down"})
		"nla_split_strip":
			if oid.is_empty():
				m._show_toast("Select an object first for NLA", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("nla_op", oid, {"action": "split_strip"})
		"nla_toggle_tweak":
			if oid.is_empty():
				m._show_toast("Select an object first for NLA", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("nla_op", oid, {"action": "toggle_tweak"})
		"nla_sync_len":
			if oid.is_empty():
				m._show_toast("Select an object first for NLA", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("nla_op", oid, {"action": "sync_len"})
		"nla_delete_strip":
			if oid.is_empty():
				m._show_toast("Select an object first for NLA", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("nla_op", oid, {"action": "delete_strip"})
		"nla_add_track":
			if oid.is_empty():
				m._show_toast("Select an object first for NLA", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("nla_op", oid, {"action": "add_track"})
		"nla_add_transition":
			if oid.is_empty():
				m._show_toast("Select an object first for NLA", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("nla_op", oid, {"action": "add_transition"})
		"nla_bake_action":
			if oid.is_empty():
				m._show_toast("Select an object first for NLA", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("nla_op", oid, {"action": "bake_action"})
		"image_new":
			m.network.send_command("image_editor_op", "", {"action": "create", "name": "New Image", "width": 1024, "height": 1024})
		"image_reload":
			var img_reload: String = _get_active_image_or_warn()
			if not img_reload.is_empty():
				m.network.send_command("image_editor_op", "", {"action": "reload", "image_name": img_reload})
		"image_flip":
			var img_flip: String = _get_active_image_or_warn()
			if not img_flip.is_empty():
				m.network.send_command("image_editor_op", "", {"action": "flip", "image_name": img_flip, "axis": "horizontal"})
		"image_scopes":
			var img_scopes: String = _get_active_image_or_warn()
			if not img_scopes.is_empty():
				m.network.send_command("image_editor_op", "", {"action": "compute_scopes", "image_name": img_scopes})
		"image_invert":
			var img_invert: String = _get_active_image_or_warn()
			if not img_invert.is_empty():
				m.network.send_command("image_editor_op", "", {"action": "invert", "image_name": img_invert})
		"image_pack":
			var img_pack: String = _get_active_image_or_warn()
			if not img_pack.is_empty():
				m.network.send_command("image_editor_op", "", {"action": "pack", "image_name": img_pack})
		"image_colorspace":
			var img_cs: String = _get_active_image_or_warn()
			if not img_cs.is_empty():
				var cur_cs: String = ""
				if m.image_editor_panel != null and m.image_editor_panel.has_method("get_active_colorspace"):
					cur_cs = str(m.image_editor_panel.get_active_colorspace()).strip_edges()
				var next_cs: String = "Non-Color" if cur_cs == "sRGB" else "sRGB"
				m.network.send_command("image_editor_op", "", {"action": "set_colorspace", "image_name": img_cs, "colorspace": next_cs})
		# --- Wave 5: Sculpt, Vertex/Weight/Texture Paint, GP3, Hair Curves & Physics/Particles ---
		"sculpt_mask_pie":
			m.network.send_command("sculpt_extended", oid, {"action": "mask_invert"})
		"sculpt_mask_expand":
			m.network.send_command("sculpt_extended", oid, {"action": "mask_expand", "iterations": 1})
		"sculpt_face_sets":
			m.network.send_command("sculpt_extended", oid, {"action": "face_set_from_visible"})
		"sculpt_auto_mask":
			m.network.send_command("sculpt_extended", oid, {"action": "auto_mask_set", "use_automasking_topology": true})
		"sculpt_clear_mask":
			m.network.send_command("sculpt_extended", oid, {"action": "mask_clear"})
		"sculpt_mesh_filter":
			m.network.send_command("sculpt_extended", oid, {"action": "mesh_filter", "filter_type": "SMOOTH", "strength": 0.25})
		"sculpt_cloth_filter":
			m.network.send_command("sculpt_extended", oid, {"action": "cloth_filter", "cloth_type": "GRAVITY"})
		"sculpt_voxel_grid":
			m.network.send_command("sculpt_extended", oid, {"action": "voxel_size_set", "voxel_size": 0.05})
		"weight_invert":
			m.network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "invert"})
		"weight_smooth":
			m.network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "smooth", "factor": 0.5})
		"weight_quantize":
			m.network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "quantize", "steps": 4})
		"weight_levels":
			m.network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "levels", "gain": 1.1, "offset": 0.0})
		"weight_transfer":
			m.network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "transfer_weights"})
		"weight_locks_pie":
			m.network.send_command("paint_ext", oid, {"mode": "WEIGHT", "action": "lock_group"})
		"vp_set_color":
			m.network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "set_vertex_colors", "color": [1.0, 0.5, 0.2, 1.0]})
		"vp_smooth_colors":
			m.network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "smooth_vertex_colors"})
		"vp_dirty_colors":
			m.network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "dirty_vertex_colors"})
		"vp_levels":
			m.network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "levels", "gain": 1.1, "offset": 0.0})
		"vp_invert_colors":
			m.network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "invert_vertex_colors"})
		"vp_hsv_adjust":
			m.network.send_command("paint_ext", oid, {"mode": "VERTEX", "action": "hsv", "h": 0.05, "s": 1.1, "v": 1.0})
		"vp_mask_toggle":
			m._show_toast("Vertex Paint Masking toggled [M]", Color(0.45, 0.88, 1.0))
		"gp3_line":
			m.network.send_command("gp3_draw_shape", oid, {"tool": "line", "start": [-0.5, 0.0, 0.0], "end": [0.5, 0.0, 0.0]})
		"gp3_box":
			m.network.send_command("gp3_draw_shape", oid, {"tool": "box", "min": [-0.25, -0.25, 0.0], "max": [0.25, 0.25, 0.0]})
		"gp3_circle":
			m.network.send_command("gp3_draw_shape", oid, {"tool": "circle", "center": [0.0, 0.0, 0.0], "radius": 0.4})
		"gp3_arc":
			m.network.send_command("gp3_draw_shape", oid, {"tool": "arc", "center": [0.0, 0.0, 0.0], "radius": 0.4})
		"gp3_erase_stroke":
			m.network.send_command("gp3_edit_ext", oid, {"action": "erase_gp3_stroke", "center": [0.0, 0.0, 0.0], "radius": 0.3})
		"gp3_interpolate":
			m.network.send_command("gp3_draw_shape", oid, {"tool": "interpolate", "factor": 0.5})
		"gp3_outline":
			m.network.send_command("gp3_edit_ext", oid, {"action": "outline"})
		"gp3_fill_bucket":
			m.network.send_command("gp3_fill_stroke", oid, {"center": [0.0, 0.0, 0.0]})
		"quick_liquid":
			m.network.send_command("physics_fluid", oid, {"action": "quick_effect", "effect": "QUICK_LIQUID"})
		"quick_smoke":
			m.network.send_command("physics_fluid", oid, {"action": "quick_effect", "effect": "QUICK_SMOKE"})
		"quick_fur":
			m.network.send_command("physics_fluid", oid, {"action": "quick_effect", "effect": "QUICK_FUR"})
		"quick_explode":
			m.network.send_command("physics_fluid", oid, {"action": "quick_effect", "effect": "QUICK_EXPLODE"})
		"physics_free_bake":
			m.network.send_command("physics_rb_world_and_constraints", oid, {"action": "free_bake"})
		"physics_add_rigidbody":
			m.network.send_command("physics_toggle", oid, {"kind": "RIGID_BODY", "enabled": true})
		"physics_add_cloth":
			m.network.send_command("physics_toggle", oid, {"kind": "CLOTH", "enabled": true})
		"physics_add_wind":
			m.network.send_command("add_force_field", "", {"field_type": "WIND", "strength": 2.0})
		"hair_comb", "hair_add", "hair_grow", "hair_puff", "hair_delete", "hair_smooth", "hair_pinch", "hair_density":
			var h_brush: String = "grow_shrink" if action_id == "hair_grow" else action_id.substr(5)
			m.network.send_command("curves_sculpt", oid, {"brush_type": h_brush})
		"particle_comb", "particle_add", "particle_length", "particle_puff", "particle_cut", "particle_smooth", "particle_weight":
			m.network.send_command("particle_system_op", oid, {"action": "particle_edit_stroke", "tool": action_id.substr(9).to_upper()})
		# --- Wave 6: VSE, Movie Clip Tracking & Masking Radials ---
		"vse_add_color":
			m.network.send_command("vse_ext", "", {"action": "add_color_strip", "name": "ColorStrip", "channel": 1, "frame_start": 1, "length": 40})
		"vse_blade_split":
			var sn_bs: String = _get_vse_strip_or_warn()
			if not sn_bs.is_empty():
				m.network.send_command("vse_ext", "", {"action": "blade_split", "strip_name": sn_bs})
		"vse_crossfade":
			var sn_cf: String = _get_vse_strip_or_warn()
			if not sn_cf.is_empty():
				m.network.send_command("vse_ext", "", {"action": "add_fade", "strip_name": sn_cf, "duration": 20})
		"vse_retiming":
			var sn_rt: String = _get_vse_strip_or_warn()
			if not sn_rt.is_empty():
				m.network.send_command("vse_ext", "", {"action": "retiming_add", "strip_name": sn_rt, "speed": 1.5})
		"vse_delete_strip":
			var sn_ds: String = _get_vse_strip_or_warn()
			if not sn_ds.is_empty():
				m.network.send_command("vse_ext", "", {"action": "delete_strip", "strip_name": sn_ds})
		"vse_make_meta":
			m.network.send_command("vse_ext", "", {"action": "meta_make"})
		"vse_strip_mod":
			var sn_sm: String = _get_vse_strip_or_warn()
			if not sn_sm.is_empty():
				m.network.send_command("vse_ext", "", {"action": "add_strip_modifier", "strip_name": sn_sm, "mod_type": "COLOR_BALANCE"})
		"vse_preview":
			m.network.send_command("vse_ext", "", {"action": "render_vse_preview"})
		"clip_add_marker":
			m.network.send_command("clip_ext", "", {"action": "add_marker", "x": 0.5, "y": 0.5})
		"clip_track_fwd":
			m.network.send_command("clip_ext", "", {"action": "track_markers", "forward": true})
		"clip_track_bwd":
			m.network.send_command("clip_ext", "", {"action": "track_markers", "forward": false})
		"clip_solve_cam":
			m.network.send_command("clip_ext", "", {"action": "solve_camera"})
		"clip_delete_track":
			m.network.send_command("clip_ext", "", {"action": "delete_track"})
		"clip_stabilize_2d":
			m.network.send_command("clip_ext", "", {"action": "stabilize_2d", "enabled": true})
		"clip_plane_track":
			m.network.send_command("clip_ext", "", {"action": "plane_track_add"})
		"clip_mask_mode":
			m.set_meta(&"clip_mask_mode", true)
			if m.motion_track_panel != null and m.window_mgr != null:
				m.window_mgr.set_panel_visible("motion_track", true)
			m._show_toast("Clip Mask Mode", Color(0.45, 0.88, 1.0))
		"clip_track_mode":
			m.set_meta(&"clip_mask_mode", false)
			if m.motion_track_panel != null and m.window_mgr != null:
				m.window_mgr.set_panel_visible("motion_track", true)
			m._show_toast("Clip Track Mode", Color(0.45, 0.88, 1.0))
		"mask_create":
			m.set_meta(&"active_mask_name", "SpatialMask")
			m.network.send_command("mask_op", "", {"action": "create", "name": "SpatialMask", "mask_name": "SpatialMask"})
		"mask_add_spline":
			m.network.send_command("mask_op", "", {"action": "add_shape", "mask_name": _get_active_mask_name(), "shape": "CIRCLE"})
		"mask_handle_type":
			m.network.send_command("mask_op", "", {"action": "set_handle_type", "handle_type": "AUTO"})
		"mask_feather":
			m.network.send_command("mask_op", "", {"action": "set_feather", "feather": 0.08})
		"mask_delete":
			m.network.send_command("mask_op", "", {"action": "delete_mask", "mask_name": _get_active_mask_name()})
		"mask_toggle_cyclic":
			m.network.send_command("mask_op", "", {"action": "toggle_cyclic"})
		"mask_switch_dir":
			m.network.send_command("mask_op", "", {"action": "switch_direction"})
		# --- Crawler-Verified Full 33 Host Op VR Wiring (100% Host -> Godot Parity) ---
		"add_obj_curve":
			m.network.send_command("add_blender_object", "", {"type": "CURVE", "name": "BezierCurve"})
		"add_obj_curves":
			m.network.send_command("add_blender_object", "", {"type": "CURVES", "name": "HairCurves"})
		"add_obj_surface":
			m.network.send_command("add_blender_object", "", {"type": "SURFACE", "name": "NurbsSurface"})
		"add_obj_font":
			m.network.send_command("add_blender_object", "", {"type": "FONT", "name": "Text3D", "body": "SpatialBlend"})
		"add_obj_meta":
			m.network.send_command("add_blender_object", "", {"type": "META", "name": "Metaball"})
		"add_obj_pointcloud":
			m.network.send_command("add_blender_object", "", {"type": "POINTCLOUD", "name": "PointCloud"})
		"add_obj_lattice":
			m.network.send_command("add_blender_object", "", {"type": "LATTICE", "name": "Lattice"})
		"add_obj_volume":
			m.network.send_command("add_blender_object", "", {"type": "VOLUME", "name": "Volume"})
		"add_obj_empty":
			m.network.send_command("add_blender_object", "", {"type": "EMPTY", "name": "Empty"})
		"add_obj_lightprobe":
			m.network.send_command("add_blender_object", "", {"type": "LIGHT_PROBE", "name": "LightProbe"})
		"add_obj_speaker":
			m.network.send_command("add_blender_object", "", {"type": "SPEAKER", "name": "Speaker"})
		"select_non_manifold":
			m.network.send_command("mesh_select_ext", oid, {"action": "select_non_manifold"})
		"select_checker":
			m.network.send_command("mesh_select_ext", oid, {"action": "select_checker"})
		"add_uv_layer":
			m.network.send_command("mesh_data_layers", oid, {"layer_type": "uv_maps", "action": "add", "name": "UVMap"})
		"add_color_attr":
			m.network.send_command("mesh_data_layers", oid, {"layer_type": "color_attributes", "action": "add", "name": "Color"})
		"delete_elements_faces":
			m.network.send_command("delete_elements", oid, m.mesh_builder.get_selection_params())
		"edit_text_bold":
			m.network.send_command("edit_text_object", oid, {"bold": true})
		"edit_lattice_subdiv":
			m.network.send_command("edit_lattice", oid, {"action": "set_resolution", "points_u": 3, "points_v": 3, "points_w": 3})
		"edit_metaball_add":
			m.network.send_command("edit_metaball", oid, {"action": "add_element", "type": "BALL"})
		"edit_point_cloud_add":
			m.network.send_command("edit_point_cloud", oid, {"action": "add_points", "positions": [[0.0, 0.5, 0.0]]})
		"move_curve_pt":
			m.network.send_command("move_curve_point", oid, {"point_index": 0, "delta": [0.0, 0.1, 0.0]})
		"gp3_vertex_paint":
			m.network.send_command("gp3_paint", oid, {"mode": "VERTEX", "action": "set_color", "color": [1.0, 0.4, 0.2, 1.0]})
		"add_ribbon_stroke":
			m.network.send_command("add_ribbon_stroke", "", {"points": [[0.0, 1.0, 0.0], [0.4, 1.1, 0.0], [0.8, 1.0, 0.0]], "width": 0.08})
		"open_texture_nodes":
			m.network.send_command("texture_node_tree", oid, {"action": "ensure_tree"})
		"nw_texture_setup":
			m.network.send_command("node_wrangler_op", oid, {"action": "texture_setup", "tree_kind": "SHADER"})
		"nw_swap_links":
			m.network.send_command("node_wrangler_op", oid, {"action": "swap_links", "tree_kind": "SHADER"})
		"nw_delete_reconnect":
			m.network.send_command("node_wrangler_op", oid, {"action": "delete_reconnect", "tree_kind": "SHADER"})
		"node_group_wrap":
			m.network.send_command("node_wrangler_op", oid, {"action": "group_wrap", "tree_kind": "SHADER"})
		"node_group_enter":
			m.network.send_command("node_group_nav", oid, {"action": "enter"})
		"node_frame_sel":
			m.network.send_command("node_wrangler_op", oid, {"action": "frame_selected", "tree_kind": "SHADER"})
		"refresh_node_catalogs":
			m.network.send_command("get_full_node_catalog", oid, {})
			m.network.send_command("get_node_catalog", oid, {})
			m.network.send_command("get_constraint_catalog", oid, {})
			m.network.send_command("get_shader_fx_catalog", oid, {})
		"render_workbench":
			m.network.send_command("render_engine_props", oid, {"engine": "BLENDER_WORKBENCH"})
		"cycles_bake_diffuse":
			m.network.send_command("cycles_bake", oid, {"bake_type": "DIFFUSE"})
		"toggle_freestyle":
			m.network.send_command("freestyle_op", oid, {"action": "toggle", "enabled": true})
		"light_link_receiver":
			m.network.send_command("light_linking_op", oid, {"action": "link_receiver"})
		"view_layer_crypto":
			m.network.send_command("view_layer_op", oid, {"action": "cryptomatte_setup", "use_pass_cryptomatte_object": true})
		"armature_auto_ik":
			m.network.send_command("armature_ext", oid, {"op": "set_auto_ik", "enabled": true})
		"bone_roll_step":
			m.network.send_command("roll_bone", oid, {"delta_roll": 0.25})
		"bone_rename_active":
			m.network.send_command("rename_bone", oid, {"new_name": "Bone_Renamed"})
		"pose_bone_nudge":
			m.network.send_command("pose_bone", oid, {"delta_rot": [0.0, 0.1, 0.0, 0.995]})
		"shapekey_manage":
			m.network.send_command("shapekey_set_props", oid, {"name": "Key 1", "value": 0.5})
			m.network.send_command("shapekey_rename", oid, {"name": "Key 1", "new_name": "Key_1"})
			m.network.send_command("shapekey_transfer", oid, {})
		"driver_add_var":
			m.network.send_command("driver_variables_op", oid, {"op": "add_var", "data_path": "location", "index": 0, "var_name": "var"})
		"nla_slide_clip":
			m.network.send_command("slide_clip", oid, {"delta_frames": 5})
		"set_struct_rna_prop_sync":
			m.network.send_command("set_struct_rna_prop", oid, {})
		"toggle_toolbar":
			var wp = m.window_mgr.get_panel("workspace_palette")
			if wp != null:
				m.window_mgr.set_panel_visible("workspace_palette", not m.window_mgr.is_panel_visible("workspace_palette"))
		"toggle_properties":
			var pp = m.window_mgr.get_panel("properties")
			if pp != null:
				if m.window_mgr.is_panel_visible("properties"):
					m.window_mgr.set_panel_visible("properties", false)
				else:
					m.properties_panel.open_at_tab(0, cam_xf)
		"load_reference":
			m.network.send_command("load_reference_image", "", {})
		"knife_bisect", "knife_cut":
			if oid.is_empty() or m._selection_mode == "object":
				m._show_toast("Enter Edit Mode on a Mesh first to Knife Bisect", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("knife_bisect", oid, {"plane_no": [1.0, 0.0, 0.0]})
		"bridge_loops", "bridge_edge_loops":
			if oid.is_empty() or m._selection_mode == "object":
				m._show_toast("Enter Edit Mode and select 2 edge loops first to Bridge", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("bridge_edge_loops", oid, m.mesh_builder.get_selection_params())
		"relax_loops":
			if oid.is_empty() or m._selection_mode == "object":
				m._show_toast("Enter Edit Mode and select an edge loop first to Relax", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("relax_edge_loops", oid, m.mesh_builder.get_selection_params())
		"curve_loops":
			if oid.is_empty() or m._selection_mode == "object":
				m._show_toast("Enter Edit Mode and select an edge loop first to Curve", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("curve_edge_loops", oid, m.mesh_builder.get_selection_params())
		"space_edge_loops":
			if oid.is_empty() or m._selection_mode == "object":
				m._show_toast("Enter Edit Mode and select an edge loop first to Space Evenly", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("space_edge_loops", oid, m.mesh_builder.get_selection_params())
		"flatten_elements":
			if oid.is_empty() or m._selection_mode == "object":
				m._show_toast("Enter Edit Mode and select 3+ vertices/faces first to Flatten", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("flatten_elements", oid, m.mesh_builder.get_selection_params())
		"separate_selected":
			if oid.is_empty() or m._selection_mode == "object":
				m._show_toast("Enter Edit Mode and select faces/verts first to Separate [P]", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("separate_selected", oid, m.mesh_builder.get_selection_params())
		"rip_selected":
			if oid.is_empty() or m._selection_mode == "object":
				m._show_toast("Enter Edit Mode and select vertices/edges first to Rip [V]", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("rip_selected", oid, m.mesh_builder.get_selection_params())
		"sculpt_mask_clear":
			if oid.is_empty():
				m._show_toast("Select a mesh to clear Sculpt Mask [Alt+M]", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("sculpt_mask_clear", oid, {"action": "clear"})
			m._show_toast("Sculpt Mask Cleared [Alt+M]", Color(0.36, 0.90, 1.0))
		"toggle_lasso_select":
			if m._in_edit_mode and m.desktop_ctrl != null and m.desktop_ctrl.has_method("set_lasso_mode"):
				m.desktop_ctrl.set_lasso_mode(not m.desktop_ctrl.is_lasso_mode())
				m._show_toast("Edit Lasso Select [Ctrl+LMB]: %s" % ("ON" if m.desktop_ctrl.is_lasso_mode() else "OFF"), Color(0.36, 0.92, 1.0))
			else:
				m._show_toast("Enter Edit Mode first to use Lasso Select [Ctrl+LMB]", Color(1.0, 0.72, 0.28))
		"toggle_dyntopo":
			m._sculpt_dyntopo_enabled = not m._sculpt_dyntopo_enabled
			m._show_toast("Dyntopo [Ctrl+D]: %s" % ("ON (Dynamic Subdiv)" if m._sculpt_dyntopo_enabled else "OFF"), Color(0.28, 0.96, 0.74) if m._sculpt_dyntopo_enabled else Color(0.75, 0.85, 0.95))
		"gp3_add_layer":
			m._gp3_layer_counter += 1
			m.network.send_command("gp3_layer_op", oid, {"action": "add", "layer": "Layer_%d" % m._gp3_layer_counter})
			m._show_toast("GP3 Added Layer_%d" % m._gp3_layer_counter, Color(0.40, 0.92, 1.0))
		"gp3_fill_stroke":
			m.network.send_command("gp3_fill_stroke", oid, {"stroke_index": -1, "color": [0.28, 0.86, 1.0, 1.0]})
			m._show_toast("GP3 Fill Bucket applied to active stroke", Color(0.28, 0.86, 1.0))
		"gp3_toggle_onion":
			m.network.send_command("gp3_layer_op", oid, {"action": "toggle_onion_skin"})
			m._show_toast("GP3 Layer Onion-Skinning Toggled", Color(0.95, 0.78, 0.30))
		"qol_save_view_1":
			if m.vr_qol != null:
				m.vr_qol.save_viewpoint(1, m.world_root.global_transform, m.vr_rig.xr_origin.global_transform if m.vr_rig != null else Transform3D.IDENTITY)
				m._show_toast("Saved Viewpoint Bookmark 1", Color(0.36, 0.92, 1.0))
		"qol_view_1":
			if m.vr_qol != null and m.vr_qol.has_viewpoint(1):
				var vp1: Dictionary = m.vr_qol.get_viewpoint(1)
				m.world_root.global_transform = vp1["world"] as Transform3D
				if m.vr_rig != null and m.vr_rig.xr_origin != null:
					m.vr_rig.xr_origin.global_transform = vp1["rig"] as Transform3D
				m._show_toast("Restored Viewpoint 1", Color(0.28, 0.96, 0.72))
			else:
				m._show_toast("Tap 'Save V1' first to bookmark a viewpoint", Color(1.0, 0.72, 0.28))
		"qol_save_view_2":
			if m.vr_qol != null:
				m.vr_qol.save_viewpoint(2, m.world_root.global_transform, m.vr_rig.xr_origin.global_transform if m.vr_rig != null else Transform3D.IDENTITY)
				m._show_toast("Saved Viewpoint Bookmark 2", Color(0.36, 0.92, 1.0))
		"qol_view_2":
			if m.vr_qol != null and m.vr_qol.has_viewpoint(2):
				var vp2: Dictionary = m.vr_qol.get_viewpoint(2)
				m.world_root.global_transform = vp2["world"] as Transform3D
				if m.vr_rig != null and m.vr_rig.xr_origin != null:
					m.vr_rig.xr_origin.global_transform = vp2["rig"] as Transform3D
				m._show_toast("Restored Viewpoint 2", Color(0.28, 0.96, 0.72))
			else:
				m._show_toast("Tap 'Save V2' first to bookmark a viewpoint", Color(1.0, 0.72, 0.28))
		"qol_scale_1to1":
			m.world_root.scale = Vector3.ONE
			if m.vr_rig != null and m.vr_rig.input_router != null:
				m.vr_rig.input_router.trigger_haptic(true, 0.35, 0.06)
			m._show_toast("World Scale Snapped to 1:1", Color(0.28, 0.96, 0.72))
		"qol_recenter_eye":
			var eye_xf: Transform3D = m.vr_rig.get_camera_world_transform() if (m._is_vr_mode and m.vr_rig != null) else m.desktop_ctrl.get_camera_world_transform()
			var fwd_eye: Vector3 = -eye_xf.basis.z
			fwd_eye.y = 0.0
			fwd_eye = fwd_eye.normalized() if fwd_eye.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
			var cur_scale: float = m.world_root.scale.x
			m.world_root.global_basis = Basis.from_scale(Vector3.ONE * cur_scale)
			m.world_root.global_position = Vector3(eye_xf.origin.x + fwd_eye.x * 0.95, eye_xf.origin.y - 0.85 * cur_scale, eye_xf.origin.z + fwd_eye.z * 0.95)
			m._show_toast("Recentered Stage at Eye Level", Color(0.36, 0.92, 1.0))
		"qol_cycle_snap_turn":
			if m.vr_qol != null:
				var deg: int = m.vr_qol.cycle_snap_turn()
				m._show_toast("Comfort Snap-Turn: %s" % ("OFF (Smooth)" if deg == 0 else "%d deg" % deg), Color(0.36, 0.92, 1.0))
		"qol_toggle_puppeteer":
			if m.vr_qol != null:
				m.vr_qol.puppeteer_active = not m.vr_qol.puppeteer_active
				m._show_toast("Live Puppeteer Keyframing: %s" % ("ON (Play + Auto-Key + Grab)" if m.vr_qol.puppeteer_active else "OFF"), Color(0.98, 0.44, 0.68) if m.vr_qol.puppeteer_active else Color(0.75, 0.85, 0.95))
		"qol_toggle_gp3_loop":
			if m.vr_qol != null:
				m.vr_qol.gp3_loop_record = not m.vr_qol.gp3_loop_record
				m._show_toast("Looping GP3 Stroke Recording: %s" % ("ON" if m.vr_qol.gp3_loop_record else "OFF"), Color(0.95, 0.78, 0.30))
		"qol_eyedropper":
			if oid.is_empty():
				m._show_toast("Select or point at a mesh to sample its color", Color(1.0, 0.72, 0.28))
				return
			var emeta: Dictionary = m.mesh_builder.get_object_meta(oid)
			var mdict: Variant = emeta.get("material", null)
			var sampled := Color(0.82, 0.84, 0.88, 1.0)
			if mdict is Dictionary:
				var ca: Variant = (mdict as Dictionary).get("color", null)
				if ca is Array and (ca as Array).size() >= 3:
					sampled = Color(float(ca[0]), float(ca[1]), float(ca[2]), 1.0)
			if m.properties_panel != null:
				m.properties_panel._mat_color = sampled
				if m.properties_panel._mat_preview_rect != null:
					m.properties_panel._mat_preview_rect.color = sampled
				m.properties_panel.active_color_changed.emit(sampled)
			m._show_toast("Sampled Color from '%s' (#%s)" % [oid, sampled.to_html(false)], sampled)
		"qol_toggle_turntable":
			if m.vr_qol != null:
				var tt_on: bool = m.vr_qol.toggle_turntable(m.world_root)
				m._show_toast("Turntable Inspect: %s" % ("ON (Visual Spin)" if tt_on else "OFF (Angle Restored)"), Color(0.28, 0.96, 0.72))
		"qol_mirror_plane":
			if m.vr_qol != null:
				var mp_on: bool = not m.vr_qol.mirror_plane_visible
				m.vr_qol.set_mirror_plane_visible(mp_on, m.world_root)
				if mp_on and not oid.is_empty():
					m.network.send_command("enable_mirror_clip", oid, {"axis_x": true, "use_clip": true})
				m._show_toast("Mirror Plane + Centerline Clip: %s" % ("ON" if mp_on else "OFF"), Color(0.36, 0.92, 1.0))
		"qol_stamp_copy":
			if oid.is_empty():
				m._show_toast("Select an object to Stamp-Duplicate", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("duplicate", oid, {})
			m._show_toast("Stamped Duplicate of '%s'" % oid, Color(0.28, 0.96, 0.72))
		"qol_curve_spin":
			if oid.is_empty():
				m._show_toast("Select a Curve or profile mesh to 1-Click Spin", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("curve_spin_lathe", oid, {"steps": 24})
			m._show_toast("1-Click Curve Spin -> Revolved Mesh", Color(0.36, 0.92, 1.0))
		"qol_curve_loft":
			var loft_sel: Array[String] = m._selected_object_ids.duplicate()
			m.network.send_command("curve_bridge_loft", oid, {"selected_objects": loft_sel, "samples": 16})
			m._show_toast("1-Click Curve Bridge Loft", Color(0.36, 0.92, 1.0))
		"qol_snap_floor":
			if oid.is_empty():
				m._show_toast("Select an object to snap flush to floor", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("snap_to_floor", oid, {"floor_z": 0.0})
			if m.vr_rig != null and m.vr_rig.input_router != null:
				m.vr_rig.input_router.trigger_haptic(true, 0.40, 0.05)
			m._show_toast("Snapped '%s' Flush to Studio Floor" % oid, Color(0.28, 0.96, 0.72))
		"qol_lock_ref_board":
			if oid.is_empty():
				m._show_toast("Select a Reference Image board to Lock/Unlock", Color(1.0, 0.72, 0.28))
				return
			var lmeta: Dictionary = m.mesh_builder.get_object_meta(oid)
			var next_lck: bool = not bool(lmeta.get("locked", false))
			m.network.send_command("set_lock", oid, {"locked": next_lck})
			m._show_toast("Reference Board '%s': %s" % [oid, "LOCKED" if next_lck else "UNLOCKED"], Color(0.95, 0.78, 0.30))
		"unpack_geonodes":
			if not oid.is_empty():
				m._active_blender_ui_mode = "nodes"
				m.network.send_command("unpack_node_tree", oid, {"tree_kind": "GEOMETRY"})
		"pack_geonodes", "pack_nodes":
			if _has_node_target(oid):
				var pack_oid: String = "" if _is_compositor_tree() else oid
				m.network.send_command("pack_node_tree", pack_oid, {"tree_kind": m.node_graph.tree_kind})
		"unpack_shader":
			if not oid.is_empty():
				m._active_blender_ui_mode = "nodes"
				m.network.send_command("unpack_node_tree", oid, {"tree_kind": "SHADER"})
		"toggle_nodes_view":
			if m.node_graph.visible:
				m.node_graph.set_graph_visible(false)
				if m._active_blender_ui_mode == "nodes":
					m._active_blender_ui_mode = "edit" if m._in_edit_mode else "object"
					if m.workspace_palette != null:
						m.workspace_palette.set_blender_context_mode(m._active_blender_ui_mode)
				m._show_toast("3D Node Editor Hidden", Color(0.70, 0.82, 0.94))
			elif _is_compositor_tree():
				m.node_graph.set_graph_visible(true)
				m._active_blender_ui_mode = "nodes"
				m._show_toast("3D Node Editor Shown (Compositor)", Color(0.28, 0.94, 0.78))
			elif not m.node_graph.owner_object_id.is_empty():
				if not oid.is_empty() and oid != m.node_graph.owner_object_id:
					m._active_blender_ui_mode = "nodes"
					m.network.send_command("unpack_node_tree", oid, {"tree_kind": m.node_graph.tree_kind})
				else:
					m.node_graph.set_graph_visible(true)
					m._active_blender_ui_mode = "nodes"
					m._show_toast("3D Node Editor Shown (%s)" % m.node_graph.owner_object_id, Color(0.28, 0.94, 0.78))
			elif not oid.is_empty():
				m._active_blender_ui_mode = "nodes"
				m.network.send_command("unpack_node_tree", oid, {"tree_kind": "GEOMETRY"})
			else:
				m._show_toast("Select an object first to open 3D Nodes", Color(1.0, 0.72, 0.28))
		"add_gn_subsurf":
			if not oid.is_empty():
				m.network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeSubdivisionSurface"})
		"add_gn_noise":
			if not oid.is_empty():
				m.network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "ShaderNodeTexNoise"})
		"add_gn_objinfo":
			if not oid.is_empty():
				m.network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeObjectInfo"})
		"add_gn_instance":
			if not oid.is_empty():
				m.network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeInstanceOnPoints"})
		"add_gn_distribute":
			if not oid.is_empty():
				m.network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeDistributePointsOnFaces"})
		"add_gn_join":
			if not oid.is_empty():
				m.network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeJoinGeometry"})
		"add_gn_transform":
			if not oid.is_empty():
				m.network.send_command("add_node", oid, {"tree_kind": "GEOMETRY", "idname": "GeometryNodeTransform"})
		"duplicate_elements":
			if oid.is_empty():
				m._show_toast("Select an object first", Color(1.0, 0.72, 0.28))
				return
			if m._get_active_subobject_selection_count(oid) == 0:
				m._show_toast("Select at least 1 %s to duplicate" % m._selection_mode, Color(1.0, 0.72, 0.28))
				return
			var de_p: Dictionary = m.mesh_builder.get_selection_params()
			de_p["nudge_normal"] = true
			m.network.send_command("duplicate_elements", oid, de_p)
			m.mesh_builder.clear_subobject_selection()
		"separate_selection":
			if oid.is_empty():
				m._show_toast("Select an object first", Color(1.0, 0.72, 0.28))
				return
			if not m._in_edit_mode and m._selection_mode == "object":
				m._show_toast("Switch to Edit Mode [Tab] and select geometry to Separate", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("separate_selection", oid, m.mesh_builder.get_selection_params())
			m.mesh_builder.clear_subobject_selection()
		"join_objects":
			if m._in_edit_mode or m._selection_mode != "object":
				m._show_toast("Join Meshes requires Object Mode (exit Edit Mode first)", Color(1.0, 0.72, 0.28))
				return
			var join_ids: Array[String] = m.mesh_builder.get_selected_object_ids()
			if oid.is_empty() or join_ids.size() < 2:
				m._show_toast("Join Meshes requires 2+ selected Mesh objects (use Multi-Select or Shift+Click)", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("join_objects", oid, {"selection_mode": "object", "source_ids": join_ids})
		"parent_selected", "parent_set":
			if m._in_edit_mode or m._selection_mode != "object":
				m._show_toast("Parent Objects requires Object Mode (exit Edit Mode first)", Color(1.0, 0.72, 0.28))
				return
			var psel: Array[String] = m.mesh_builder.get_selected_object_ids()
			if oid.is_empty() or psel.size() < 2:
				m._show_toast("Parent requires 2+ selected objects (Active orange = Parent, Cyan = Child)", Color(1.0, 0.72, 0.28))
				return
			var pcount: int = 0
			for cid in psel:
				if cid != oid:
					m.network.send_command("parent_object", cid, {"parent_id": oid})
					pcount += 1
			m._show_toast("Parented %d object(s) -> '%s'" % [pcount, oid], Color(0.32, 0.96, 0.78))
		"clear_parent":
			if oid.is_empty():
				m._show_toast("Select an object first to Unparent", Color(1.0, 0.72, 0.28))
				return
			var usel: Array[String] = m.mesh_builder.get_selected_object_ids()
			if usel.is_empty():
				usel = [oid]
			for uid in usel:
				m.network.send_command("parent_object", uid, {"parent_id": ""})
			m._show_toast("Cleared parent on %d object(s)" % usel.size(), Color(0.36, 0.88, 1.0))
		"add_bool_cyl":
			if oid.is_empty():
				m._show_toast("Boolean Cutter requires a selected target Mesh object first", Color(1.0, 0.72, 0.28))
				return
			if m._in_edit_mode:
				m._show_toast("Switch to Object Mode before adding a live Boolean Cutter", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("add_boolean_cutter", oid, {"primitive": "cylinder", "operation": "DIFFERENCE"})
			m._show_toast("Added Boolean Cutter on '%s' — grab the crimson cylinder to carve live!" % oid, Color(0.32, 0.96, 0.78))
		"apply_transforms":
			if not oid.is_empty():
				m.network.send_command("apply_transforms", oid, {"location": false, "rotation": true, "scale": true})
		"linked_duplicate":
			if oid.is_empty():
				m._show_toast("Select an object first", Color(1.0, 0.72, 0.28))
				return
			if m._in_edit_mode or m._selection_mode != "object":
				m._handle_quick_action("duplicate")
			else:
				m.network.send_command("linked_duplicate", oid, {"selection_mode": "object"})
		"select_edge_loop":
			if oid.is_empty() or m._selection_mode == "object":
				m._show_toast("Enter Edit Mode and select an Edge first to Select Edge Loop", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("select_edge_loop", oid, m.mesh_builder.get_selection_params())
		"toggle_scope":
			m._toggle_isolate_scope()
		"arrange_cockpit":
			var arranged: Array[String] = m.window_mgr.arrange_cockpit_arc(cam_xf)
			m._show_toast("Arranged Cockpit Arc (%d panels)" % arranged.size(), Color(0.32, 0.94, 1.0))
		"level_horizon":
			m.vr_rig.level_horizon()
			m._show_toast("Horizon Leveled to World UP", Color(0.32, 0.96, 0.78))
		"frame_selected":
			var target_aabb: AABB = m._compute_frame_target_aabb()
			if m._is_vr_mode:
				m.vr_rig.frame_selected(target_aabb)
			else:
				var ctr: Vector3 = target_aabb.get_center()
				var dist: float = maxf(1.4, target_aabb.size.length() * 1.35)
				var fxf := Transform3D(Basis.IDENTITY, ctr + Vector3(0.0, dist * 0.38, dist)).looking_at(ctr, Vector3.UP)
				m.desktop_ctrl.snap_to_world_transform(fxf)
			m._show_toast("Framed Selection [F]", Color(1.0, 0.86, 0.28))
		"open_windows":
			m.window_mgr.set_panel_visible("workspace_palette", true)
			m.workspace_palette.open_windows_page()
		"open_settings":
			m.window_mgr.set_panel_visible("workspace_palette", true)
			m.workspace_palette.open_settings_page()
		"toggle_sym_x":
			m.transform_gizmo.symmetry_x = not m.transform_gizmo.symmetry_x
			m._sync_uv_paint_symmetry()
			if m.vr_rig.input_router != null:
				m.vr_rig.input_router.update_diegetic_status(m._selection_mode, m.transform_gizmo.snap_enabled, m.transform_gizmo.get_symmetry_summary(), m.spatial_env.passthrough_enabled)
			m._show_toast("Symmetry: %s" % m.transform_gizmo.get_symmetry_summary(), Color(0.40, 0.90, 1.0))
		"toggle_sym_y":
			m.transform_gizmo.symmetry_y = not m.transform_gizmo.symmetry_y
			m._sync_uv_paint_symmetry()
			if m.vr_rig.input_router != null:
				m.vr_rig.input_router.update_diegetic_status(m._selection_mode, m.transform_gizmo.snap_enabled, m.transform_gizmo.get_symmetry_summary(), m.spatial_env.passthrough_enabled)
			m._show_toast("Symmetry: %s" % m.transform_gizmo.get_symmetry_summary(), Color(0.40, 0.90, 1.0))
		"toggle_sym_z":
			m.transform_gizmo.symmetry_z = not m.transform_gizmo.symmetry_z
			m._sync_uv_paint_symmetry()
			if m.vr_rig.input_router != null:
				m.vr_rig.input_router.update_diegetic_status(m._selection_mode, m.transform_gizmo.snap_enabled, m.transform_gizmo.get_symmetry_summary(), m.spatial_env.passthrough_enabled)
			m._show_toast("Symmetry: %s" % m.transform_gizmo.get_symmetry_summary(), Color(0.40, 0.90, 1.0))
		"toggle_timeline":
			m.spatial_timeline.toggle_board(cam_xf)
		"play_pause":
			m.spatial_timeline.toggle_play_pause()
		"insert_keyframe":
			if oid.is_empty():
				m._show_toast("Select an object or pose bone first to Insert Keyframe", Color(1.0, 0.72, 0.28))
				return
			var ik_params: Dictionary = {"frame": m.spatial_timeline.frame_current}
			if m._is_selected_object_armature() and m._active_blender_ui_mode == "pose" and not m.armature_mgr.active_bone_name.is_empty():
				ik_params["bone_name"] = m.armature_mgr.active_bone_name
			m.network.send_command("insert_keyframe", oid, ik_params)
		"toggle_autokey":
			m.spatial_timeline.toggle_auto_key()
		"toggle_onion":
			m.spatial_timeline.toggle_onion_skin(oid)
		"join_or_parent":
			if m._in_edit_mode or m._selection_mode != "object":
				m._show_toast("Switch to Object Mode to Join or Parent", Color(1.0, 0.72, 0.28))
				return
			var sel_jp: Array[String] = m.mesh_builder.get_selected_object_ids()
			if oid.is_empty() or sel_jp.size() < 2:
				m._show_toast("Multi-select 2+ objects first (Active = Target/Parent)", Color(1.0, 0.72, 0.28))
				return
			var all_meshes: bool = true
			for jid in sel_jp:
				if str(m.mesh_builder.get_object_meta(jid).get("obj_type", "MESH")).to_upper() != "MESH":
					all_meshes = false
					break
			if all_meshes:
				m.network.send_command("join_objects", oid, {"selection_mode": "object", "source_ids": sel_jp})
			else:
				for jid in sel_jp:
					if jid != oid:
						m.network.send_command("parent_object", jid, {"parent_id": oid})
		"origin_to_geometry":
			if not oid.is_empty():
				m.network.send_command("origin_to_geometry", oid, {})
		"shade_toggle":
			if not oid.is_empty():
				m.network.send_command("shade_toggle", oid, m.mesh_builder.get_selection_params())
		"snap_to_grid":
			if not oid.is_empty():
				var snap_p: Dictionary = m.mesh_builder.get_selection_params()
				snap_p["step"] = m.transform_gizmo.snap_grid_step
				m.network.send_command("snap_to_grid", oid, snap_p)
		"toggle_outliner":
			var opnl = m.window_mgr.get_panel("outliner")
			if opnl != null:
				if m.window_mgr.is_panel_visible("outliner"):
					m.window_mgr.set_panel_visible("outliner", false)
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
					m.window_mgr.set_panel_visible("outliner", true)
		"toggle_transform_space":
			m.transform_gizmo.orientation = "local" if m.transform_gizmo.orientation != "local" else "global"
			m._sync_context_dock_ui()
			m._show_toast("Transform Space: %s" % m.transform_gizmo.orientation.to_upper(), Color(0.36, 0.90, 1.0))
		"weight_cycle_group":
			if not oid.is_empty():
				if m.uv_paint != null:
					m.uv_paint.weight_group_name = ""
				m.network.send_command("weight_set_active_group", oid, {"cycle": true})
		"weight_normalize_all", "weight_mirror", "weight_auto_weights", "weight_blur_all", "weight_gradient", "weight_clean", "weight_limit_total":
			if not oid.is_empty():
				m.network.send_command(action_id, oid, {})
		"delete_keyframe":
			if oid.is_empty():
				m._show_toast("Select an animated object first to Delete Keyframe", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("delete_keyframe", oid, {"frame": m.spatial_timeline.frame_current})
		"cycle_interp":
			if oid.is_empty():
				m._show_toast("Select an animated object first to change Keyframe Interpolation", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("set_keyframe_interpolation", oid, {"frame": m.spatial_timeline.frame_current})
		"copy_pose":
			if oid.is_empty():
				m._show_toast("Select an Armature in Pose Mode first to Copy Pose", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("copy_pose", oid, {})
		"paste_pose":
			if oid.is_empty():
				m._show_toast("Select an Armature in Pose Mode first to Paste Pose", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("paste_pose", oid, {})
		"paste_pose_mirror":
			if oid.is_empty():
				m._show_toast("Select an Armature in Pose Mode first (Copy Pose, then Paste Mirrored)", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("paste_pose", oid, {"mirror": true})
			m._show_toast("Pasted Mirrored Pose on '%s'" % oid, Color(0.32, 0.96, 0.78))
		"paste_pose_world":
			if oid.is_empty():
				m._show_toast("Select an Armature in Pose Mode first to Paste World Pose", Color(1.0, 0.72, 0.28))
				return
			m.network.send_command("paste_pose", oid, {"world_space": true})
		"convert_rotation_mode":
			if not oid.is_empty():
				m.network.send_command("convert_rotation_mode", oid, {"mode": "QUATERNION", "bake": false})
		"step_frame_prev":
			m.spatial_timeline.frame_current = maxi(m.spatial_timeline.frame_start, m.spatial_timeline.frame_current - 1)
			m.network.send_command("set_frame", "", {"frame": m.spatial_timeline.frame_current})
			m._sync_context_dock_ui()
		"step_frame_next":
			m.spatial_timeline.frame_current = mini(m.spatial_timeline.frame_end, m.spatial_timeline.frame_current + 1)
			m.network.send_command("set_frame", "", {"frame": m.spatial_timeline.frame_current})
			m._sync_context_dock_ui()
		"add_node_browser":
			if _has_node_target(oid):
				var is_comp_ab: bool = _is_compositor_tree()
				var node_oid_ab: String = "" if is_comp_ab else oid
				var fwd_n: Vector3 = -cam_xf.basis.z
				fwd_n = fwd_n.normalized() if fwd_n.length() > 0.01 else Vector3(0.0, 0.0, -1.0)
				if (is_comp_ab and not m.node_graph.visible) or ((not is_comp_ab) and (m.node_graph.owner_object_id != oid or not m.node_graph.visible)):
					m.network.send_command("unpack_node_tree", node_oid_ab, {"tree_kind": m.node_graph.tree_kind})
				m.node_graph.open_add_node_browser(cam_xf.origin + fwd_n * 0.92)
		"remove_node":
			if _has_node_target(oid):
				var node_oid_rm: String = "" if _is_compositor_tree() else oid
				var rem_nm: String = m.node_graph.get_last_removable_node_name()
				if not rem_nm.is_empty():
					m.network.send_command("remove_node", node_oid_rm, {"tree_kind": m.node_graph.tree_kind, "node_name": rem_nm})
		"node_mute", "node_group", "node_reroute", "node_frame":
			if _has_node_target(oid):
				var node_oid_op: String = "" if _is_compositor_tree() else oid
				m.network.send_command(action_id, node_oid_op, {"tree_kind": m.node_graph.tree_kind})
		"node_cat_input":
			if _has_node_target(oid):
				var is_comp_in: bool = _is_compositor_tree()
				var idn_in: String = "CompositorNodeRLayers" if is_comp_in else ("GeometryNodeObjectInfo" if m.node_graph.tree_kind == "GEOMETRY" else "ShaderNodeTexCoord")
				m.network.send_command("add_node", "" if is_comp_in else oid, {"tree_kind": m.node_graph.tree_kind, "idname": idn_in})
		"node_cat_shader":
			if _has_node_target(oid):
				var is_comp_sh: bool = _is_compositor_tree()
				var idn_sh: String = "CompositorNodeGlare" if is_comp_sh else ("GeometryNodeSetMaterial" if m.node_graph.tree_kind == "GEOMETRY" else "ShaderNodeBsdfPrincipled")
				m.network.send_command("add_node", "" if is_comp_sh else oid, {"tree_kind": m.node_graph.tree_kind, "idname": idn_sh})
		"node_cat_texture":
			if _has_node_target(oid):
				var is_comp_tx: bool = _is_compositor_tree()
				var idn_tx: String = "CompositorNodeBlur" if is_comp_tx else "ShaderNodeTexNoise"
				m.network.send_command("add_node", "" if is_comp_tx else oid, {"tree_kind": m.node_graph.tree_kind, "idname": idn_tx})
		"node_cat_math":
			if _has_node_target(oid):
				var is_comp_ma: bool = _is_compositor_tree()
				m.network.send_command("add_node", "" if is_comp_ma else oid, {"tree_kind": m.node_graph.tree_kind, "idname": "ShaderNodeMath"})
		"add_cube":
			m._request_add_primitive("cube")
		"add_quad_sphere":
			m._request_add_primitive("quad_sphere")
		"snap_to_camera":
			var cam_id: String = m.mesh_builder.get_active_or_first_camera_name()
			if not cam_id.is_empty():
				m.mesh_builder.set_camera_proxy_hidden(cam_id, true)
			var cxf: Transform3D = m.world_root.global_transform * m.mesh_builder.get_camera_world_transform_by_name(cam_id)
			m.desktop_ctrl.snap_to_world_transform(cxf)
			m.desktop_ctrl.set_camera_view_active(not cam_id.is_empty())
		_:
			if action_id.begins_with("sculpt_brush:"):
				var sb_name: String = action_id.substr(13).to_lower()
				if m.vr_rig != null:
					m.vr_rig.set_sculpt_brush(sb_name)
				m._show_toast("Sculpt Brush: %s" % sb_name.capitalize(), Color(0.98, 0.44, 0.68))
				return
			if action_id.begins_with("sculpt_face_set:"):
				var fs_act: String = action_id.substr(16).to_lower()
				if oid.is_empty():
					m._show_toast("Select a mesh for Sculpt Face Sets", Color(1.0, 0.72, 0.28))
					return
				m.network.send_command("sculpt_face_set_op", oid, {"action": fs_act, "face_set_id": 1})
				m._show_toast("Sculpt Face Set: %s" % fs_act.replace("_", " ").capitalize(), Color(0.42, 0.88, 0.96))
				return
			if action_id.begins_with("gp3_sculpt:"):
				var g_brush: String = action_id.substr(11).to_lower()
				var gp_center: Vector3 = m.vr_rig.get_camera_world_transform().origin if (m._is_vr_mode and m.vr_rig != null) else Vector3.ZERO
				m.network.send_command("gp3_sculpt_stroke", oid, {"brush": g_brush, "center": [gp_center.x, gp_center.y, gp_center.z], "radius": 1.2, "strength": 0.5})
				m._show_toast("GP3 Stroke Sculpt: %s" % g_brush.capitalize(), Color(1.0, 0.84, 0.28))
				return
			if action_id.begins_with("gp3_edit:"):
				var g_act: String = action_id.substr(9).to_lower()
				m.network.send_command("gp3_edit_points", oid, {"action": g_act, "stroke_index": -1})
				m._show_toast("GP3 Stroke Edit: %s" % g_act.capitalize(), Color(1.0, 0.84, 0.28))
				return
			if action_id.begins_with("weight_mode:"):
				var wm: String = action_id.substr(12).to_upper()
				m.uv_paint.weight_mode = wm
				m._sync_context_dock_ui()
				m._show_toast("Weight Brush Mode: %s" % wm, Color(1.0, 0.78, 0.24))
				return
			if action_id.begins_with("paint_color:"):
				var hex_s: String = action_id.substr(12).strip_edges()
				if m.uv_paint != null and Color.html_is_valid(hex_s):
					var pcol: Color = Color.html(hex_s)
					m.uv_paint.brush_color = pcol
					m._show_toast("3D Paint Color: #%s" % hex_s.to_upper(), pcol)
				return
			if action_id.begins_with("bone_part:"):
				var bp: String = action_id.substr(10).to_lower()
				if not oid.is_empty():
					m.armature_mgr.set_active_bone(oid, m.armature_mgr.active_bone_name, bp)
					if m.mesh_builder != null:
						m.mesh_builder.apply_local_bone_selection_visual(oid, m.armature_mgr.active_bone_name, bp)
					m.network.send_command("select_bone", oid, {"bone_name": m.armature_mgr.active_bone_name, "part": bp})
					if m.workspace_palette != null:
						m.workspace_palette.sync_armature_dock_state(bp, m.armature_mgr.is_armature_x_mirror(oid))
				return
			# Route Blender Edit-Armature hotkeys (E, Subdivide, X, Shift+D) to bone ops when editing an Armature!
			if m._is_selected_object_armature() and m._in_edit_mode:
				if action_id == "extrude":
					m._handle_v2_action("extrude_bone")
					return
				if action_id == "subdivide":
					m._handle_v2_action("subdivide_bone")
					return
				if action_id == "delete":
					m._handle_v2_action("delete_bone")
					return
				if action_id == "duplicate":
					m._handle_v2_action("duplicate_bone")
					return
			m._handle_quick_action(action_id)
