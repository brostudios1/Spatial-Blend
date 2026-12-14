class_name UIPropertiesStacks
extends RefCounted

const UIBlenderWidgets = preload("res://scripts/ui_blender_widgets.gd")

const _GP_MODS: Array[Dictionary] = [
	{"type": "GREASE_PENCIL_TEXTURE", "label": "Texture", "category": "Edit", "icon": "mod_texture"},
	{"type": "GREASE_PENCIL_TIME", "label": "Time", "category": "Edit", "icon": "mod_time"},
	{"type": "GREASE_PENCIL_VERTEX_WEIGHT_ANGLE", "label": "Vertex Weight Angle", "category": "Edit", "icon": "mod_vertexweight"},
	{"type": "GREASE_PENCIL_VERTEX_WEIGHT_PROXIMITY", "label": "Vertex Weight Proximity", "category": "Edit", "icon": "mod_vertexweight"},
	{"type": "GREASE_PENCIL_ARRAY", "label": "Array", "category": "Generate", "icon": "mod_array"},
	{"type": "GREASE_PENCIL_BUILD", "label": "Build", "category": "Generate", "icon": "mod_build"},
	{"type": "GREASE_PENCIL_DASH", "label": "Dash", "category": "Generate", "icon": "mod_dash"},
	{"type": "GREASE_PENCIL_ENVELOPE", "label": "Envelope", "category": "Generate", "icon": "mod_envelope"},
	{"type": "GREASE_PENCIL_LENGTH", "label": "Length", "category": "Generate", "icon": "mod_length"},
	{"type": "LINEART", "label": "Line Art", "category": "Generate", "icon": "mod_lineart"},
	{"type": "GREASE_PENCIL_MIRROR", "label": "Mirror", "category": "Generate", "icon": "mod_mirror"},
	{"type": "GREASE_PENCIL_MULTIPLY", "label": "Multiply", "category": "Generate", "icon": "mod_multiply"},
	{"type": "GREASE_PENCIL_OUTLINE", "label": "Outline", "category": "Generate", "icon": "mod_outline"},
	{"type": "GREASE_PENCIL_SIMPLIFY", "label": "Simplify", "category": "Generate", "icon": "mod_simplify"},
	{"type": "GREASE_PENCIL_SUBDIV", "label": "Subdivision", "category": "Generate", "icon": "mod_subdiv"},
	{"type": "GREASE_PENCIL_ARMATURE", "label": "Armature", "category": "Deform", "icon": "mod_armature"},
	{"type": "GREASE_PENCIL_HOOK", "label": "Hook", "category": "Deform", "icon": "mod_hook"},
	{"type": "GREASE_PENCIL_LATTICE", "label": "Lattice", "category": "Deform", "icon": "mod_lattice"},
	{"type": "GREASE_PENCIL_NOISE", "label": "Noise", "category": "Deform", "icon": "mod_noise"},
	{"type": "GREASE_PENCIL_OFFSET", "label": "Offset", "category": "Deform", "icon": "mod_offset"},
	{"type": "GREASE_PENCIL_SHRINKWRAP", "label": "Shrinkwrap", "category": "Deform", "icon": "mod_shrinkwrap"},
	{"type": "GREASE_PENCIL_SMOOTH", "label": "Smooth", "category": "Deform", "icon": "mod_smooth"},
	{"type": "GREASE_PENCIL_THICKNESS", "label": "Thickness", "category": "Deform", "icon": "mod_thickness"},
	{"type": "GREASE_PENCIL_COLOR", "label": "Color", "category": "Color", "icon": "mod_color"},
	{"type": "GREASE_PENCIL_OPACITY", "label": "Opacity", "category": "Color", "icon": "mod_opacity"},
	{"type": "GREASE_PENCIL_TINT", "label": "Tint", "category": "Color", "icon": "mod_tint"},
]

const _MESH_MODS: Array[Dictionary] = [
	{"type": "DATA_TRANSFER", "label": "Data Transfer", "category": "Modify", "icon": "mod_data_transfer"},
	{"type": "MESH_CACHE", "label": "Mesh Cache", "category": "Modify", "icon": "mod_meshcache"},
	{"type": "MESH_SEQUENCE_CACHE", "label": "Mesh Sequence Cache", "category": "Modify", "icon": "mod_meshcache"},
	{"type": "UV_PROJECT", "label": "UV Project", "category": "Modify", "icon": "mod_uvproject"},
	{"type": "UV_WARP", "label": "UV Warp", "category": "Modify", "icon": "mod_uvwarp"},
	{"type": "VERTEX_WEIGHT_EDIT", "label": "Vertex Weight Edit", "category": "Modify", "icon": "mod_vertexweight"},
	{"type": "VERTEX_WEIGHT_MIX", "label": "Vertex Weight Mix", "category": "Modify", "icon": "mod_vertexweight"},
	{"type": "VERTEX_WEIGHT_PROXIMITY", "label": "Vertex Weight Proximity", "category": "Modify", "icon": "mod_vertexweight"},
	{"type": "ARRAY", "label": "Array", "category": "Generate", "icon": "mod_array"},
	{"type": "BEVEL", "label": "Bevel", "category": "Generate", "icon": "mod_bevel"},
	{"type": "BOOLEAN", "label": "Boolean", "category": "Generate", "icon": "mod_boolean"},
	{"type": "BUILD", "label": "Build", "category": "Generate", "icon": "mod_build"},
	{"type": "DECIMATE", "label": "Decimate", "category": "Generate", "icon": "mod_decimate"},
	{"type": "EDGE_SPLIT", "label": "Edge Split", "category": "Generate", "icon": "mod_edgesplit"},
	{"type": "NODES", "label": "Geometry Nodes", "category": "Generate", "icon": "mod_nodes"},
	{"type": "MASK", "label": "Mask", "category": "Generate", "icon": "mod_mask"},
	{"type": "MESH_TO_VOLUME", "label": "Mesh to Volume", "category": "Generate", "icon": "mod_mesh_to_volume"},
	{"type": "MIRROR", "label": "Mirror", "category": "Generate", "icon": "mod_mirror"},
	{"type": "MULTIRES", "label": "Multiresolution", "category": "Generate", "icon": "mod_multires"},
	{"type": "REMESH", "label": "Remesh", "category": "Generate", "icon": "mod_remesh"},
	{"type": "SCREW", "label": "Screw", "category": "Generate", "icon": "mod_screw"},
	{"type": "SKIN", "label": "Skin", "category": "Generate", "icon": "mod_skin"},
	{"type": "SOLIDIFY", "label": "Solidify", "category": "Generate", "icon": "mod_solidify"},
	{"type": "SUBSURF", "label": "Subdivision Surface", "category": "Generate", "icon": "mod_subsurf"},
	{"type": "TRIANGULATE", "label": "Triangulate", "category": "Generate", "icon": "mod_triangulate"},
	{"type": "VOLUME_TO_MESH", "label": "Volume to Mesh", "category": "Generate", "icon": "mod_volume_to_mesh"},
	{"type": "WELD", "label": "Weld", "category": "Generate", "icon": "mod_weld"},
	{"type": "WIREFRAME", "label": "Wireframe", "category": "Generate", "icon": "mod_wireframe"},
	{"type": "ARMATURE", "label": "Armature", "category": "Deform", "icon": "mod_armature"},
	{"type": "CAST", "label": "Cast", "category": "Deform", "icon": "mod_cast"},
	{"type": "CORRECTIVE_SMOOTH", "label": "Corrective Smooth", "category": "Deform", "icon": "mod_correctivesmooth"},
	{"type": "CURVE", "label": "Curve", "category": "Deform", "icon": "mod_curve"},
	{"type": "DISPLACE", "label": "Displace", "category": "Deform", "icon": "mod_displace"},
	{"type": "HOOK", "label": "Hook", "category": "Deform", "icon": "mod_hook"},
	{"type": "LAPLACIANDEFORM", "label": "Laplacian Deform", "category": "Deform", "icon": "mod_laplaciandeform"},
	{"type": "LAPLACIANSMOOTH", "label": "Laplacian Smooth", "category": "Deform", "icon": "mod_laplaciansmooth"},
	{"type": "LATTICE", "label": "Lattice", "category": "Deform", "icon": "mod_lattice"},
	{"type": "MESH_DEFORM", "label": "Mesh Deform", "category": "Deform", "icon": "mod_meshdeform"},
	{"type": "SHRINKWRAP", "label": "Shrinkwrap", "category": "Deform", "icon": "mod_shrinkwrap"},
	{"type": "SIMPLE_DEFORM", "label": "Simple Deform", "category": "Deform", "icon": "mod_simpledeform"},
	{"type": "SMOOTH", "label": "Smooth", "category": "Deform", "icon": "mod_smooth"},
	{"type": "SURFACE_DEFORM", "label": "Surface Deform", "category": "Deform", "icon": "mod_surfacedeform"},
	{"type": "VOLUME_DISPLACE", "label": "Volume Displace", "category": "Deform", "icon": "mod_volume_displace"},
	{"type": "WARP", "label": "Warp", "category": "Deform", "icon": "mod_warp"},
	{"type": "WAVE", "label": "Wave", "category": "Deform", "icon": "mod_wave"},
	{"type": "NORMAL_EDIT", "label": "Normal Edit", "category": "Normals", "icon": "mod_normal_edit"},
	{"type": "WEIGHTED_NORMAL", "label": "Weighted Normal", "category": "Normals", "icon": "mod_weighted_normal"},
	{"type": "CLOTH", "label": "Cloth", "category": "Physics", "icon": "mod_cloth"},
	{"type": "COLLISION", "label": "Collision", "category": "Physics", "icon": "mod_collision"},
	{"type": "DYNAMIC_PAINT", "label": "Dynamic Paint", "category": "Physics", "icon": "mod_dynamicpaint"},
	{"type": "EXPLODE", "label": "Explode", "category": "Physics", "icon": "mod_explode"},
	{"type": "FLUID", "label": "Fluid", "category": "Physics", "icon": "mod_fluid"},
	{"type": "OCEAN", "label": "Ocean", "category": "Physics", "icon": "mod_ocean"},
	{"type": "PARTICLE_INSTANCE", "label": "Particle Instance", "category": "Physics", "icon": "mod_particleinstance"},
	{"type": "PARTICLE_SYSTEM", "label": "Particle System", "category": "Physics", "icon": "mod_particlesystem"},
	{"type": "SOFT_BODY", "label": "Soft Body", "category": "Physics", "icon": "mod_softbody"},
]

const _SHADER_FX: Array[Dictionary] = [
	{"type": "FX_BLUR", "label": "Blur", "category": "Visual Effects", "icon": "shaderfx"},
	{"type": "FX_COLORIZE", "label": "Colorize", "category": "Visual Effects", "icon": "shaderfx"},
	{"type": "FX_FLIP", "label": "Flip", "category": "Visual Effects", "icon": "shaderfx"},
	{"type": "FX_GLOW", "label": "Glow", "category": "Visual Effects", "icon": "shaderfx"},
	{"type": "FX_PIXEL", "label": "Pixelate", "category": "Visual Effects", "icon": "shaderfx"},
	{"type": "FX_RIM", "label": "Rim", "category": "Visual Effects", "icon": "shaderfx"},
	{"type": "FX_SHADOW", "label": "Shadow", "category": "Visual Effects", "icon": "shaderfx"},
	{"type": "FX_SWIRL", "label": "Swirl", "category": "Visual Effects", "icon": "shaderfx"},
	{"type": "FX_WAVE", "label": "Wave", "category": "Visual Effects", "icon": "shaderfx"},
]

const _CONSTRAINTS: Array[Dictionary] = [
	{"type": "CAMERA_SOLVER", "label": "Camera Solver", "category": "Motion Tracking", "icon": "constraint"},
	{"type": "FOLLOW_TRACK", "label": "Follow Track", "category": "Motion Tracking", "icon": "constraint"},
	{"type": "OBJECT_SOLVER", "label": "Object Solver", "category": "Motion Tracking", "icon": "constraint"},
	{"type": "COPY_LOCATION", "label": "Copy Location", "category": "Transform", "icon": "constraint"},
	{"type": "COPY_ROTATION", "label": "Copy Rotation", "category": "Transform", "icon": "constraint"},
	{"type": "COPY_SCALE", "label": "Copy Scale", "category": "Transform", "icon": "constraint"},
	{"type": "COPY_TRANSFORMS", "label": "Copy Transforms", "category": "Transform", "icon": "constraint"},
	{"type": "LIMIT_DISTANCE", "label": "Limit Distance", "category": "Transform", "icon": "constraint"},
	{"type": "LIMIT_LOCATION", "label": "Limit Location", "category": "Transform", "icon": "constraint"},
	{"type": "LIMIT_ROTATION", "label": "Limit Rotation", "category": "Transform", "icon": "constraint"},
	{"type": "LIMIT_SCALE", "label": "Limit Scale", "category": "Transform", "icon": "constraint"},
	{"type": "MAINTAIN_VOLUME", "label": "Maintain Volume", "category": "Transform", "icon": "constraint"},
	{"type": "TRANSFORM", "label": "Transform", "category": "Transform", "icon": "constraint"},
	{"type": "TRANSFORM_CACHE", "label": "Transform Cache", "category": "Transform", "icon": "constraint"},
	{"type": "CLAMP_TO", "label": "Clamp To", "category": "Tracking", "icon": "constraint"},
	{"type": "DAMPED_TRACK", "label": "Damped Track", "category": "Tracking", "icon": "constraint"},
	{"type": "IK", "label": "Inverse Kinematics", "category": "Tracking", "icon": "constraint"},
	{"type": "LOCKED_TRACK", "label": "Locked Track", "category": "Tracking", "icon": "constraint"},
	{"type": "SPLINE_IK", "label": "Spline IK", "category": "Tracking", "icon": "constraint"},
	{"type": "STRETCH_TO", "label": "Stretch To", "category": "Tracking", "icon": "constraint"},
	{"type": "TRACK_TO", "label": "Track To", "category": "Tracking", "icon": "constraint"},
	{"type": "ACTION", "label": "Action", "category": "Relationship", "icon": "constraint"},
	{"type": "ARMATURE", "label": "Armature", "category": "Relationship", "icon": "constraint"},
	{"type": "CHILD_OF", "label": "Child Of", "category": "Relationship", "icon": "constraint"},
	{"type": "FLOOR", "label": "Floor", "category": "Relationship", "icon": "constraint"},
	{"type": "FOLLOW_PATH", "label": "Follow Path", "category": "Relationship", "icon": "constraint"},
	{"type": "PIVOT", "label": "Pivot", "category": "Relationship", "icon": "constraint"},
	{"type": "SHRINKWRAP", "label": "Shrinkwrap", "category": "Relationship", "icon": "constraint"},
	{"type": "RIGID_BODY_JOINT", "label": "Rigid Body Joint", "category": "Relationship", "icon": "constraint"},
]


static func get_fallback_modifier_catalog(obj_type: String) -> Array:
	if obj_type.to_upper() == "GREASEPENCIL":
		return _GP_MODS.duplicate(true)
	return _MESH_MODS.duplicate(true)


static func get_fallback_shader_fx_catalog() -> Array:
	return _SHADER_FX.duplicate(true)


static func get_fallback_constraint_catalog() -> Array:
	return _CONSTRAINTS.duplicate(true)


static func _clear(box: Node) -> void:
	for c in box.get_children():
		box.remove_child(c)
		c.queue_free()


static func _mod_callbacks(emit_cmd: Callable, selected_id: String, on_slot_armed: Callable, mod_name: String) -> Dictionary:
	var on_prop := func(prop_name: String, val: Variant, record_undo: bool) -> void:
		emit_cmd.call("set_rna_prop", selected_id, {"target": "modifier", "modifier_name": mod_name, "prop": prop_name, "value": val, "record_undo": record_undo})
	var on_flag := func(flag: String, val: bool) -> void:
		emit_cmd.call("toggle_modifier_flag", selected_id, {"modifier_name": mod_name, "flag": flag, "value": val})
	var on_act := func(act: String, arg: Variant = null) -> void:
		match act:
			"apply":
				emit_cmd.call("apply_modifier", selected_id, {"modifier_name": mod_name})
			"apply_shapekey", "apply_as_shapekey":
				emit_cmd.call("apply_modifier_as_shapekey", selected_id, {"modifier_name": mod_name})
			"duplicate":
				emit_cmd.call("duplicate_modifier", selected_id, {"modifier_name": mod_name})
			"remove":
				emit_cmd.call("remove_modifier", selected_id, {"modifier_name": mod_name})
			"up", "down", "move_first", "move_last", "first", "last":
				var dir_s: String = "first" if act in ["move_first", "first"] else ("last" if act in ["move_last", "last"] else act)
				emit_cmd.call("move_modifier", selected_id, {"modifier_name": mod_name, "direction": dir_s})
			"pin":
				emit_cmd.call("pin_modifier", selected_id, {"modifier_name": mod_name})
			"copy_selected", "copy_to_selected":
				emit_cmd.call("copy_modifier_to_selected", selected_id, {"modifier_name": mod_name})
			"rename":
				if str(arg).strip_edges() != "":
					emit_cmd.call("rename_modifier", selected_id, {"modifier_name": mod_name, "new_name": str(arg).strip_edges()})
	var on_key := func(prop_name: String) -> void:
		emit_cmd.call("toggle_rna_keyframe", selected_id, {"target": "modifier", "modifier_name": mod_name, "prop": prop_name})
	var on_slot := func(_prop_name: String) -> void:
		if on_slot_armed.is_valid():
			on_slot_armed.call(mod_name)
	return {
		"on_prop_changed": on_prop,
		"on_toggle_flag": on_flag,
		"on_action": on_act,
		"on_keyframe_toggle": on_key,
		"on_slot_armed": on_slot,
	}


static func _fx_callbacks(emit_cmd: Callable, selected_id: String, fx_name: String) -> Dictionary:
	var on_prop := func(prop_name: String, val: Variant, record_undo: bool) -> void:
		emit_cmd.call("set_rna_prop", selected_id, {"target": "shader_fx", "fx_name": fx_name, "prop": prop_name, "value": val, "record_undo": record_undo})
	var on_flag := func(flag: String, val: bool) -> void:
		emit_cmd.call("toggle_shader_fx", selected_id, {"fx_name": fx_name, "flag": flag, "value": val})
	var on_act := func(act: String, arg: Variant = null) -> void:
		match act:
			"up", "down", "move_first", "move_last", "first", "last":
				var dir_s: String = "first" if act in ["move_first", "first"] else ("last" if act in ["move_last", "last"] else act)
				emit_cmd.call("move_shader_fx", selected_id, {"fx_name": fx_name, "direction": dir_s})
			"remove":
				emit_cmd.call("remove_shader_fx", selected_id, {"fx_name": fx_name})
			"rename":
				if str(arg).strip_edges() != "":
					emit_cmd.call("rename_shader_fx", selected_id, {"fx_name": fx_name, "new_name": str(arg).strip_edges()})
	var on_key := func(prop_name: String) -> void:
		emit_cmd.call("toggle_rna_keyframe", selected_id, {"target": "shader_fx", "fx_name": fx_name, "prop": prop_name})
	return {
		"on_prop_changed": on_prop,
		"on_toggle_flag": on_flag,
		"on_action": on_act,
		"on_keyframe_toggle": on_key,
	}


static func _con_callbacks(emit_cmd: Callable, selected_id: String, on_slot_armed: Callable, con: Dictionary) -> Dictionary:
	var cname: String = str(con.get("name", ""))
	var otype: String = str(con.get("owner_type", "OBJECT"))
	var bname: String = str(con.get("bone_name", ""))
	var base: Dictionary = {"owner_type": otype, "bone_name": bname, "name": cname}
	var on_prop := func(prop_name: String, val: Variant, record_undo: bool) -> void:
		var p: Dictionary = base.duplicate()
		p["target"] = "constraint"
		p["constraint_name"] = cname
		p["prop"] = prop_name
		p["value"] = val
		p["record_undo"] = record_undo
		emit_cmd.call("set_rna_prop", selected_id, p)
	var on_flag := func(flag: String, val: bool) -> void:
		var p: Dictionary = base.duplicate()
		if flag == "show_viewport":
			p["params"] = {"enabled": val}
			emit_cmd.call("constraint_update", selected_id, p)
	var on_act := func(act: String, _arg: Variant = null) -> void:
		var p: Dictionary = base.duplicate()
		match act:
			"up", "down", "move_first", "move_last", "first", "last":
				p["direction"] = "first" if act in ["move_first", "first"] else ("last" if act in ["move_last", "last"] else act)
				emit_cmd.call("constraint_reorder", selected_id, p)
			"remove":
				emit_cmd.call("constraint_remove", selected_id, p)
			"duplicate":
				emit_cmd.call("constraint_duplicate", selected_id, p)
			"apply":
				emit_cmd.call("constraint_apply", selected_id, p)
			"copy_selected", "copy_to_selected":
				emit_cmd.call("constraint_copy_to_selected", selected_id, p)
	var on_key := func(prop_name: String) -> void:
		var p: Dictionary = base.duplicate()
		p["target"] = "constraint"
		p["constraint_name"] = cname
		p["prop"] = prop_name
		emit_cmd.call("toggle_rna_keyframe", selected_id, p)
	var on_slot := func(_prop_name: String) -> void:
		if on_slot_armed.is_valid():
			on_slot_armed.call({"owner_type": otype, "bone_name": bname, "name": cname})
	return {
		"on_prop_changed": on_prop,
		"on_toggle_flag": on_flag,
		"on_action": on_act,
		"on_keyframe_toggle": on_key,
		"on_slot_armed": on_slot,
	}


static func populate_modifiers_and_fx(mod_box: VBoxContainer, obj_meta: Dictionary, selected_id: String, scene_targets: Array, emit_cmd: Callable, on_slot_armed: Callable) -> String:
	for ch in mod_box.get_children():
		ch.queue_free()
	var first_slot: String = ""
	var obj_type: String = str(obj_meta.get("obj_type", "MESH")).to_upper()
	var mods: Array = obj_meta.get("modifiers_rna", []) if obj_meta.get("modifiers_rna") is Array else []
	for m in mods:
		if not (m is Dictionary):
			continue
		var md: Dictionary = (m as Dictionary).duplicate(true)
		var mname: String = str(md.get("name", ""))
		var mtype: String = str(md.get("type", ""))
		if first_slot.is_empty() and mtype in ["BOOLEAN", "MIRROR", "ARRAY", "ARMATURE", "SHRINKWRAP", "CURVE", "GREASE_PENCIL_HOOK", "GREASE_PENCIL_ARMATURE", "GREASE_PENCIL_LATTICE", "GREASE_PENCIL_SHRINKWRAP"]:
			first_slot = mname
		var props_arr: Array = md.get("props", []) if md.get("props") is Array else []
		for pr_i in range(props_arr.size()):
			if props_arr[pr_i] is Dictionary:
				(props_arr[pr_i] as Dictionary)["_card_name"] = mname
		if mtype == "BOOLEAN":
			var bound_cutter: String = ""
			for pr_b in props_arr:
				if pr_b is Dictionary and str(pr_b.get("kind", "")) in ["OBJECT", "POINTER"] and str(pr_b.get("prop", "")) == "object":
					bound_cutter = str(pr_b.get("value", "")).strip_edges()
					break
			var bstatus := Label.new()
			bstatus.name = "BoolStatus_" + mname
			bstatus.text = ("CUTTER: %s (Live Cut Active)" % bound_cutter) if not bound_cutter.is_empty() else "No Cutter Selected — pick below or click +Bool Cutter"
			bstatus.clip_text = true
			bstatus.add_theme_font_size_override(&"font_size", 9)
			bstatus.add_theme_color_override(&"font_color", Color(1.0, 0.78, 0.28) if not bound_cutter.is_empty() else Color(1.0, 0.50, 0.36))
			mod_box.add_child(bstatus)
		var card: PanelContainer = UIBlenderWidgets.build_stack_card(md, _mod_callbacks(emit_cmd, selected_id, on_slot_armed, mname), scene_targets)
		mod_box.add_child(card)

	if obj_type == "GREASEPENCIL":
		var fxs: Array = obj_meta.get("shader_effects_rna", []) if obj_meta.get("shader_effects_rna") is Array else []
		if not fxs.is_empty():
			var fx_hdr := Label.new()
			fx_hdr.text = "VISUAL EFFECTS (SHADER FX)"
			fx_hdr.add_theme_font_size_override(&"font_size", 9)
			fx_hdr.add_theme_color_override(&"font_color", Color(0.55, 0.85, 1.0))
			mod_box.add_child(fx_hdr)
			for f in fxs:
				if not (f is Dictionary):
					continue
				var fd: Dictionary = f as Dictionary
				var fname: String = str(fd.get("name", ""))
				mod_box.add_child(UIBlenderWidgets.build_stack_card(fd, _fx_callbacks(emit_cmd, selected_id, fname), scene_targets))
	return first_slot


static func populate_constraints(con_box: VBoxContainer, obj_meta: Dictionary, selected_id: String, scene_targets: Array, emit_cmd: Callable, on_slot_armed: Callable) -> Dictionary:
	for ch in con_box.get_children():
		ch.queue_free()
	var first_slot: Dictionary = {}
	var cons: Array = obj_meta.get("constraints", []) if obj_meta.get("constraints") is Array else []
	for c in cons:
		if not (c is Dictionary):
			continue
		var cd: Dictionary = c as Dictionary
		var cname: String = str(cd.get("name", ""))
		var ctype: String = str(cd.get("type", ""))
		var otype: String = str(cd.get("owner_type", "OBJECT"))
		var bname: String = str(cd.get("bone_name", ""))
		if first_slot.is_empty():
			first_slot = {"owner_type": otype, "bone_name": bname, "name": cname}
		var card: PanelContainer = UIBlenderWidgets.build_stack_card(cd, _con_callbacks(emit_cmd, selected_id, on_slot_armed, cd), scene_targets)
		con_box.add_child(card)
		if ctype in ["CHILD_OF", "STRETCH_TO", "FOLLOW_PATH"]:
			var hrow := HBoxContainer.new()
			hrow.add_theme_constant_override(&"separation", 4)
			var actions: Array = [["Set Inverse", "set_inverse"], ["Clear Inverse", "clear_inverse"]] if ctype == "CHILD_OF" else ([["Reset Length", "reset_length"]] if ctype == "STRETCH_TO" else [["Animate Path", "animate_path"]])
			for act_pair in actions:
				var hb := Button.new()
				hb.text = str(act_pair[0])
				hb.add_theme_font_size_override(&"font_size", 9)
				var act_id: String = str(act_pair[1])
				hb.pressed.connect(func() -> void:
					emit_cmd.call("constraint_helper_op", selected_id, {"owner_type": otype, "bone_name": bname, "name": cname, "action": act_id})
				)
				hrow.add_child(hb)
			con_box.add_child(hrow)
	return first_slot
