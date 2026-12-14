class_name UIPropertiesContexts
extends RefCounted

const UIBlenderWidgets = preload("res://scripts/ui_blender_widgets.gd")

## SpatialBlend Blender 5.30 Properties Editor 16-Context Vertical Icon Rail & Renderer.
## Recreates the exact vertical left-hand context tab rail from Blender 5.30's
## Properties Editor (Tool, Render, Output, View Layer, Scene, World, Collection,
## Object, Modifiers, Effects, Particles, Physics, Constraints, Data, Bone,
## Material, Texture) with live Blender 5.3 RNA panels via UIBlenderWidgets.

const CONTEXT_DEFS: Array = [
	["tool", "Active Tool & Workspace", "tool_settings", -1],
	["render", "Render Properties", "render_still", -1],
	["output", "Output Properties", "render_result", -1],
	["view_layer", "View Layer Properties", "view3d", -1],
	["scene", "Scene Properties", "scene_data", -1],
	["world", "World Properties", "world", -1],
	["collection", "Collection Properties", "outliner_collection", -1],
	["object", "Object Properties", "object_data", -1],
	["modifier", "Modifier Properties", "modifier", 1],
	["shaderfx", "Visual Effects (ShaderFX)", "shaderfx", 1],
	["particle", "Particle Properties", "geometry_nodes", -1],
	["physics", "Physics Properties", "physics", -1],
	["constraint", "Constraint Properties", "constraint", 3],
	["data", "Object Data Properties", "mesh_data", -1],
	["bone", "Bone Properties", "bone_data", -1],
	["material", "Material Properties", "material", 0],
	["texture", "Texture Properties", "shading_texture", -1],
]


static func build_context_rail(on_select: Callable) -> Dictionary:
	var scroll := ScrollContainer.new()
	scroll.name = "PropertiesContextRailScroll"
	scroll.custom_minimum_size = Vector2(36.0, 0.0)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.vertical_scroll_mode = ScrollContainer.SCROLL_MODE_SHOW_NEVER
	scroll.size_flags_vertical = Control.SIZE_EXPAND_FILL

	var bg_panel := PanelContainer.new()
	var bg_sb := StyleBoxFlat.new()
	bg_sb.bg_color = Color("#1D1D1D")
	bg_sb.border_color = UIBlenderWidgets.COLOR_BORDER
	bg_sb.border_width_right = 1
	bg_sb.content_margin_left = 2.0
	bg_sb.content_margin_right = 2.0
	bg_sb.content_margin_top = 3.0
	bg_sb.content_margin_bottom = 3.0
	bg_panel.add_theme_stylebox_override(&"panel", bg_sb)
	bg_panel.size_flags_vertical = Control.SIZE_EXPAND_FILL
	scroll.add_child(bg_panel)

	var rail := VBoxContainer.new()
	rail.name = "PropertiesContextRail"
	rail.add_theme_constant_override(&"separation", 2)
	bg_panel.add_child(rail)

	var buttons: Dictionary = {}
	var sb_off := StyleBoxFlat.new()
	sb_off.bg_color = Color(0.0, 0.0, 0.0, 0.0)
	sb_off.set_corner_radius_all(3)
	var sb_on := StyleBoxFlat.new()
	sb_on.bg_color = UIBlenderWidgets.COLOR_ACCENT
	sb_on.set_corner_radius_all(3)

	for cd in CONTEXT_DEFS:
		var cid: String = str(cd[0])
		var tip: String = str(cd[1])
		var ic: String = str(cd[2])
		var legacy_tab: int = int(cd[3])
		var b := Button.new()
		b.name = "PropCtxBtn_" + cid
		b.toggle_mode = true
		b.focus_mode = Control.FOCUS_NONE
		b.tooltip_text = tip
		b.custom_minimum_size = Vector2(30.0, 26.0)
		b.add_theme_stylebox_override(&"normal", sb_off)
		b.add_theme_stylebox_override(&"hover", sb_off)
		b.add_theme_stylebox_override(&"pressed", sb_on)
		BlenderIcons.apply_button_icon(b, ic, 15)
		b.pressed.connect(func() -> void:
			if on_select.is_valid():
				on_select.call(cid, legacy_tab)
		)
		rail.add_child(b)
		buttons[cid] = b

	return {"root": scroll, "buttons": buttons}


static func render_context_body(
	container: VBoxContainer,
	context_id: String,
	host_data: Dictionary,
	on_prop_change: Callable,
	on_keyframe: Callable,
	on_action: Callable
) -> void:
	for ch in container.get_children():
		ch.queue_free()

	var title_lbl := Label.new()
	title_lbl.text = str(host_data.get("title", _default_title(context_id)))
	title_lbl.add_theme_font_size_override(&"font_size", 12)
	title_lbl.add_theme_color_override(&"font_color", Color(0.72, 0.90, 1.0))
	container.add_child(title_lbl)

	var toggles_v: Variant = host_data.get("header_toggles", [])
	var toggles: Array = toggles_v as Array if (toggles_v is Array and (toggles_v as Array).size() > 0) else _default_toggles(context_id)
	if not toggles.is_empty():
		var grid := UIBlenderWidgets.build_toggle_grid(toggles, on_action, 2)
		container.add_child(grid)

	var panels_v: Variant = host_data.get("panels", [])
	var panels: Array = panels_v as Array if (panels_v is Array and (panels_v as Array).size() > 0) else _default_panels(context_id)
	UIBlenderWidgets.build_panel_tree(container, panels, on_prop_change, on_keyframe, on_action)


static func _default_title(ctx: String) -> String:
	for cd in CONTEXT_DEFS:
		if str(cd[0]) == ctx:
			return str(cd[1])
	return ctx.capitalize() + " Properties"


static func _default_toggles(ctx: String) -> Array:
	if ctx == "physics":
		return [
			{"id": "FORCE_FIELD", "label": "Force Field", "icon": "force_wind", "active": false, "op": "add_force_field", "params": {"field_type": "WIND"}},
			{"id": "COLLISION", "label": "Collision", "icon": "mod_physics", "active": false, "op": "physics_set_collision", "params": {"enabled": true}},
			{"id": "CLOTH", "label": "Cloth", "icon": "mod_cloth", "active": false, "op": "physics_set_cloth", "params": {"enabled": true}},
			{"id": "DYNAMIC_PAINT", "label": "Dynamic Paint", "icon": "mod_dynamicpaint", "active": false, "op": "physics_dynamic_paint", "params": {"role": "CANVAS"}},
			{"id": "SOFT_BODY", "label": "Soft Body", "icon": "mod_soft", "active": false, "op": "physics_set_softbody", "params": {"enabled": true}},
			{"id": "FLUID", "label": "Fluid", "icon": "mod_fluid", "active": false, "op": "physics_fluid", "params": {"fluid_type": "FLOW"}},
			{"id": "RIGID_BODY", "label": "Rigid Body", "icon": "rigid_body", "active": false, "op": "physics_set_rigidbody", "params": {"enabled": true}},
			{"id": "RIGID_BODY_CONSTRAINT", "label": "RB Constraint", "icon": "rigid_body_constraint", "active": false, "op": "physics_rb_world_and_constraints", "params": {"action": "add_constraint", "constraint_type": "HINGE"}},
		]
	if ctx == "particle":
		return [
			{"id": "add_emitter", "label": "+ Emitter System", "icon": "particles", "active": false, "op": "particle_system_op", "params": {"action": "add", "particle_type": "EMITTER"}},
			{"id": "add_hair", "label": "+ Hair System", "icon": "curves", "active": false, "op": "particle_system_op", "params": {"action": "add", "particle_type": "HAIR"}},
		]
	return []


static func _default_panels(ctx: String) -> Array:
	match ctx:
		"render":
			return [
				{"id": "r_eng", "label": "Render Engine", "icon": "scene", "rna_path": "scene.render", "props": [
					{"prop": "engine", "label": "Render Engine", "kind": "ENUM", "value": "BLENDER_EEVEE",
					 "options": ["BLENDER_EEVEE", "CYCLES", "BLENDER_WORKBENCH"],
					 "option_labels": ["EEVEE", "Cycles", "Workbench"]}
				]},
				{"id": "r_samp", "label": "Sampling", "icon": "render_result", "rna_path": "scene.eevee", "props": [
					{"prop": "taa_render_samples", "label": "Render", "kind": "INT", "value": 64, "soft_min": 1, "soft_max": 1024},
					{"prop": "taa_samples", "label": "Viewport", "kind": "INT", "value": 16, "soft_min": 1, "soft_max": 256},
					{"prop": "use_raytracing", "label": "Raytracing", "kind": "BOOL", "value": true},
					{"prop": "use_shadows", "label": "Shadows", "kind": "BOOL", "value": true},
				]},
				{"id": "r_cm", "label": "Color Management", "icon": "color", "rna_path": "scene.view_settings", "props": [
					{"prop": "view_transform", "label": "View Transform", "kind": "ENUM", "value": "AgX",
					 "options": ["AgX", "Filmic", "Standard", "Khronos PBR Neutral", "Raw"],
					 "option_labels": ["AgX", "Filmic", "Standard", "Khronos PBR Neutral", "Raw"]},
					{"prop": "exposure", "label": "Exposure", "kind": "FLOAT", "value": 0.0, "soft_min": -10.0, "soft_max": 10.0, "animatable": true},
					{"prop": "gamma", "label": "Gamma", "kind": "FLOAT", "value": 1.0, "soft_min": 0.0, "soft_max": 5.0, "animatable": true},
				]},
			]
		"output":
			return [
				{"id": "o_fmt", "label": "Format", "icon": "output", "rna_path": "scene.render", "props": [
					{"prop": "resolution_x", "label": "Resolution X", "kind": "INT", "value": 1920, "soft_min": 64, "soft_max": 7680},
					{"prop": "resolution_y", "label": "Resolution Y", "kind": "INT", "value": 1080, "soft_min": 64, "soft_max": 4320},
					{"prop": "resolution_percentage", "label": "%", "kind": "INT", "subtype": "FACTOR", "value": 100, "soft_min": 10, "soft_max": 200},
					{"prop": "fps", "label": "Frame Rate", "kind": "INT", "value": 24, "soft_min": 1, "soft_max": 120},
				]},
				{"id": "o_rng", "label": "Frame Range", "rna_path": "scene", "props": [
					{"prop": "frame_start", "label": "Frame Start", "kind": "INT", "value": 1, "soft_min": 0, "soft_max": 10000},
					{"prop": "frame_end", "label": "End", "kind": "INT", "value": 250, "soft_min": 1, "soft_max": 10000},
					{"prop": "frame_step", "label": "Step", "kind": "INT", "value": 1, "soft_min": 1, "soft_max": 100},
				]},
			]
		"view_layer":
			return [
				{"id": "vl_p", "label": "Passes", "icon": "renderlayers", "rna_path": "view_layer", "props": [
					{"prop": "use_pass_combined", "label": "Combined", "kind": "BOOL", "value": true},
					{"prop": "use_pass_z", "label": "Z (Depth)", "kind": "BOOL", "value": true},
					{"prop": "use_pass_normal", "label": "Normal", "kind": "BOOL", "value": false},
					{"prop": "use_pass_ambient_occlusion", "label": "Ambient Occlusion", "kind": "BOOL", "value": false},
					{"prop": "use_pass_cryptomatte_object", "label": "Cryptomatte Object", "kind": "BOOL", "value": false},
					{"prop": "use_freestyle", "label": "Freestyle NPR", "kind": "BOOL", "value": false},
				]},
			]
		"scene":
			return [
				{"id": "sc_u", "label": "Units", "icon": "scene_data", "rna_path": "scene.unit_settings", "props": [
					{"prop": "system", "label": "Unit System", "kind": "ENUM", "value": "METRIC",
					 "options": ["NONE", "METRIC", "IMPERIAL"], "option_labels": ["None", "Metric", "Imperial"]},
					{"prop": "scale_length", "label": "Unit Scale", "kind": "FLOAT", "value": 1.0, "soft_min": 0.001, "soft_max": 100.0},
				]},
				{"id": "sc_g", "label": "Gravity", "rna_path": "scene", "props": [
					{"prop": "use_gravity", "label": "Gravity Enabled", "kind": "BOOL", "value": true},
					{"prop": "gravity", "label": "Gravity", "kind": "VEC3", "value": [0.0, 0.0, -9.81]},
				]},
			]
		"world":
			return [
				{"id": "w_surf", "label": "Surface & Viewport", "icon": "world", "rna_path": "world", "props": [
					{"prop": "use_nodes", "label": "Use Nodes", "kind": "BOOL", "value": true},
					{"prop": "color", "label": "Color", "kind": "COLOR", "value": [0.05, 0.05, 0.06, 1.0], "animatable": true},
				]},
				{"id": "w_mist", "label": "Mist Pass", "expanded": false, "rna_path": "world.mist_settings", "props": [
					{"prop": "start", "label": "Start", "kind": "FLOAT", "value": 5.0, "soft_min": 0.0, "soft_max": 100.0},
					{"prop": "depth", "label": "Depth", "kind": "FLOAT", "value": 25.0, "soft_min": 0.1, "soft_max": 500.0},
				]},
			]
		"object":
			return [
				{"id": "o_tf", "label": "Transform", "icon": "object_data", "rna_path": "object", "props": [
					{"prop": "location", "label": "Location", "kind": "VEC3", "value": [0.0, 0.0, 0.0], "lock_prop": "lock_location", "locks": [false, false, false], "animatable": true},
					{"prop": "rotation_euler", "label": "Rotation", "kind": "VEC3", "value": [0.0, 0.0, 0.0], "lock_prop": "lock_rotation", "locks": [false, false, false], "animatable": true},
					{"prop": "scale", "label": "Scale", "kind": "VEC3", "value": [1.0, 1.0, 1.0], "lock_prop": "lock_scale", "locks": [false, false, false], "animatable": true},
				]},
				{"id": "o_vis", "label": "Visibility & Display", "rna_path": "object", "props": [
					{"prop": "hide_select", "label": "Disable Select", "kind": "BOOL", "value": false},
					{"prop": "hide_viewport", "label": "Hide in Viewports", "kind": "BOOL", "value": false},
					{"prop": "hide_render", "label": "Disable in Renders", "kind": "BOOL", "value": false},
					{"prop": "display_type", "label": "Display As", "kind": "ENUM", "value": "TEXTURED",
					 "options": ["BOUNDS", "WIRE", "SOLID", "TEXTURED"], "option_labels": ["Bounds", "Wire", "Solid", "Textured"]},
					{"prop": "show_wire", "label": "Wireframe", "kind": "BOOL", "value": false},
					{"prop": "show_in_front", "label": "In Front", "kind": "BOOL", "value": false},
				]},
			]
		"physics":
			return [
				{"id": "ph_cloth_demo", "label": "Cloth", "icon": "mod_cloth", "rna_path": "modifier:Cloth.settings", "props": [
					{"prop": "quality", "label": "Quality Steps", "kind": "INT", "value": 5, "soft_min": 1, "soft_max": 80},
					{"prop": "mass", "label": "Vertex Mass", "kind": "FLOAT", "value": 0.3, "soft_min": 0.01, "soft_max": 10.0, "animatable": true},
					{"prop": "air_damping", "label": "Air Viscosity", "kind": "FLOAT", "subtype": "FACTOR", "value": 1.0, "soft_min": 0.0, "soft_max": 10.0},
				], "subpanels": [
					{"id": "ph_cloth_col", "label": "Collisions", "expanded": true, "rna_path": "modifier:Cloth.collision_settings", "props": [
						{"prop": "use_collision", "label": "Object Collisions", "kind": "BOOL", "value": true},
						{"prop": "distance_min", "label": "Distance", "kind": "FLOAT", "value": 0.015, "soft_min": 0.001, "soft_max": 1.0},
						{"prop": "friction", "label": "Friction", "kind": "FLOAT", "subtype": "FACTOR", "value": 5.0, "soft_min": 0.0, "soft_max": 80.0},
						{"prop": "use_self_collision", "label": "Self Collisions", "kind": "BOOL", "value": false},
					]}
				]},
			]
		"data":
			return [
				{"id": "d_remesh", "label": "Mesh Data & Remesh", "icon": "mesh_data", "rna_path": "object.data", "props": [
					{"prop": "remesh_voxel_size", "label": "Voxel Size", "kind": "FLOAT", "value": 0.1, "soft_min": 0.005, "soft_max": 1.0},
					{"prop": "remesh_voxel_adaptivity", "label": "Adaptivity", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.0, "soft_min": 0.0, "soft_max": 1.0},
					{"prop": "use_remesh_preserve_volume", "label": "Preserve Volume", "kind": "BOOL", "value": true},
				]},
			]
		"bone":
			return [
				{"id": "b_bbone", "label": "Bendy Bones", "icon": "bone_data", "rna_path": "bone:Bone", "props": [
					{"prop": "bbone_segments", "label": "Segments", "kind": "INT", "value": 1, "soft_min": 1, "soft_max": 32},
					{"prop": "bbone_easein", "label": "Ease In", "kind": "FLOAT", "value": 1.0, "soft_min": -2.0, "soft_max": 2.0},
					{"prop": "bbone_easeout", "label": "Ease Out", "kind": "FLOAT", "value": 1.0, "soft_min": -2.0, "soft_max": 2.0},
					{"prop": "use_deform", "label": "Deform", "kind": "BOOL", "value": true},
				]},
			]
		_:
			return [
				{"id": "ctx_def_" + ctx, "label": _default_title(ctx), "rna_path": "scene.tool_settings", "props": [
					{"prop": "use_mesh_automerge", "label": "Auto Merge", "kind": "BOOL", "value": false},
					{"prop": "use_transform_correct_face_attributes", "label": "Correct Face Attrs", "kind": "BOOL", "value": true},
				]},
			]
