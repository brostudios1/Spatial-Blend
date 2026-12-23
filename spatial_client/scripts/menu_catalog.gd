extends RefCounted
class_name SpatialMenuCatalog

## Declarative catalog of static radial rings, desktop pie slices, and workspace palette tiles.


## Builds strict 4-way or 8-way compass slice lists for every SpatialBlend context.
## Index 0 is strictly North (12 o'clock) going clockwise; South (index n/2) is destructive/reset.
static func get_radial_items(target_kind: String, edit_comp_mode: String = "vertex") -> Array[Dictionary]:
	match target_kind.to_lower().strip_edges():
		"edit":
			if edit_comp_mode == "edge":
				return [
					{"id": "select_edge_loop", "icon": "◯", "label": "Edge Loop", "hotkey": "Alt+LMB", "color": Color(0.28, 0.90, 1.0)},
					{"id": "bridge_edge_loops", "icon": "⊶", "label": "Bridge", "hotkey": "Ctrl+E", "color": Color(0.26, 0.94, 0.78)},
					{"id": "bevel", "icon": "◪", "label": "Bevel", "hotkey": "Ctrl+B", "color": Color(0.36, 0.76, 1.0)},
					{"id": "loop_cut", "icon": "✂", "label": "Loop Cut", "hotkey": "Ctrl+R", "color": Color(1.0, 0.72, 0.24)},
					{"id": "delete", "icon": "✕", "label": "Delete", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
					{"id": "dissolve_elements", "icon": "⊘", "label": "Dissolve", "hotkey": "Ctrl+X", "color": Color(0.76, 0.56, 1.0)},
					{"id": "subdivide", "icon": "⊞", "label": "Subdivide", "hotkey": "Sub", "color": Color(0.45, 0.88, 1.0)},
					{"id": "extrude", "icon": "⇪", "label": "Extrude", "hotkey": "E", "color": Color(0.36, 0.96, 0.68)},
				]
			elif edit_comp_mode == "face":
				return [
					{"id": "extrude", "icon": "⇪", "label": "Extrude", "hotkey": "E", "color": Color(0.28, 0.90, 1.0)},
					{"id": "inset", "icon": "回", "label": "Inset", "hotkey": "I", "color": Color(0.26, 0.94, 0.78)},
					{"id": "fill_face", "icon": "▤", "label": "Fill Face", "hotkey": "F", "color": Color(0.36, 0.76, 1.0)},
					{"id": "flatten_elements", "icon": "▭", "label": "Flatten", "hotkey": "S Z 0", "color": Color(1.0, 0.72, 0.24)},
					{"id": "delete", "icon": "✕", "label": "Delete", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
					{"id": "dissolve_elements", "icon": "⊘", "label": "Dissolve", "hotkey": "Ctrl+X", "color": Color(0.76, 0.56, 1.0)},
					{"id": "subdivide", "icon": "⊞", "label": "Subdivide", "hotkey": "Sub", "color": Color(0.45, 0.88, 1.0)},
					{"id": "duplicate_elements", "icon": "❐", "label": "Dup Sel", "hotkey": "Shift+D", "color": Color(0.36, 0.96, 0.68)},
				]
			return [
				{"id": "extrude", "icon": "⇪", "label": "Extrude", "hotkey": "E", "color": Color(0.28, 0.90, 1.0)},
				{"id": "merge_verts", "icon": "⟁", "label": "Merge", "hotkey": "M", "color": Color(0.76, 0.56, 1.0)},
				{"id": "bevel", "icon": "◪", "label": "Bevel", "hotkey": "Ctrl+B", "color": Color(0.36, 0.76, 1.0)},
				{"id": "fill_face", "icon": "▤", "label": "Fill Face", "hotkey": "F", "color": Color(1.0, 0.72, 0.24)},
				{"id": "delete", "icon": "✕", "label": "Delete", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "dissolve_elements", "icon": "⊘", "label": "Dissolve", "hotkey": "Ctrl+X", "color": Color(0.26, 0.94, 0.78)},
				{"id": "subdivide", "icon": "⊞", "label": "Subdivide", "hotkey": "Sub", "color": Color(0.45, 0.88, 1.0)},
				{"id": "duplicate_elements", "icon": "❐", "label": "Dup Sel", "hotkey": "Shift+D", "color": Color(0.36, 0.96, 0.68)},
			]
		"sculpt":
			return [
				{"id": "sculpt_brush:draw", "icon": "✎", "label": "Draw", "hotkey": "X", "color": Color(0.96, 0.45, 0.68)},
				{"id": "sculpt_brush:clay_strips", "icon": "▤", "label": "Clay", "hotkey": "C", "color": Color(0.98, 0.58, 0.34)},
				{"id": "sculpt_brush:inflate", "icon": "◉", "label": "Inflate", "hotkey": "I", "color": Color(0.36, 0.88, 0.98)},
				{"id": "sculpt_brush:smooth", "icon": "〰", "label": "Smooth", "hotkey": "Shift", "color": Color(0.42, 0.94, 0.72)},
				{"id": "sculpt_brush:grab", "icon": "✋", "label": "Grab", "hotkey": "G", "color": Color(0.98, 0.78, 0.28)},
				{"id": "sculpt_brush:crease", "icon": "∨", "label": "Crease", "hotkey": "Shift+C", "color": Color(0.74, 0.54, 1.0)},
				{"id": "voxel_remesh", "icon": "⊞", "label": "Remesh", "hotkey": "Ctrl+R", "color": Color(0.28, 0.78, 1.0)},
				{"id": "mode:object", "icon": "◻", "label": "Object", "hotkey": "Ctrl+Tab", "color": Color(0.78, 0.84, 0.92)},
			]
		"paint", "texture_paint":
			return [
				{"id": "paint_flood_fill", "icon": "▧", "label": "Flood Fill", "hotkey": "Fill", "color": Color(0.32, 0.96, 0.82)},
				{"id": "paint_new_texture", "icon": "✚", "label": "New 1K Tex", "hotkey": "Tex", "color": Color(0.28, 0.90, 1.0)},
				{"id": "uv_checker_toggle", "icon": "▦", "label": "UV Checker", "hotkey": "Chk", "color": Color(1.0, 0.82, 0.22)},
				{"id": "uv_smart_unwrap", "icon": "◫", "label": "Smart UV", "hotkey": "Ctrl+U", "color": Color(0.76, 0.56, 1.0)},
				{"id": "toggle_tex_paint", "icon": "✕", "label": "Exit Paint", "hotkey": "Obj", "color": Color(1.0, 0.44, 0.34)},
				{"id": "paint_undo", "icon": "↶", "label": "Paint Undo", "hotkey": "Ctrl+Z", "color": Color(0.98, 0.72, 0.26)},
				{"id": "paint_redo", "icon": "↷", "label": "Paint Redo", "hotkey": "Ctrl+Y", "color": Color(0.45, 0.88, 1.0)},
				{"id": "open_uv_editor", "icon": "▤", "label": "UV Editor", "hotkey": "UV", "color": Color(0.36, 0.96, 0.62)},
			]
		"weight_paint":
			return [
				{"id": "weight_auto_weights", "icon": "★", "label": "Auto-Wts", "hotkey": "Ctrl+P", "color": Color(0.32, 0.96, 0.62)},
				{"id": "weight_normalize_all", "icon": "≊", "label": "Normalize", "hotkey": "Norm", "color": Color(0.28, 0.90, 1.0)},
				{"id": "weight_mirror", "icon": "⇄", "label": "Mirror Wts", "hotkey": "Mir", "color": Color(0.36, 0.76, 1.0)},
				{"id": "weight_gradient", "icon": "▤", "label": "Gradient", "hotkey": "Alt+A", "color": Color(1.0, 0.76, 0.24)},
				{"id": "weight_mode:SUB", "icon": "−", "label": "Sub Weight", "hotkey": "Sub", "color": Color(1.0, 0.42, 0.32)},
				{"id": "weight_blur_all", "icon": "◌", "label": "Blur/Smooth", "hotkey": "Blur", "color": Color(0.76, 0.56, 1.0)},
				{"id": "weight_mode:MIX", "icon": "◐", "label": "Set Weight", "hotkey": "Set", "color": Color(0.96, 0.68, 0.28)},
				{"id": "weight_cycle_group", "icon": "☍", "label": "Next Bone Wt", "hotkey": "Ctrl+LMB", "color": Color(0.45, 0.88, 1.0)},
			]
		"armature_edit":
			return [
				{"id": "extrude_bone", "icon": "⇪", "label": "Extrude Bone", "hotkey": "E", "color": Color(0.28, 0.90, 1.0)},
				{"id": "add_bone", "icon": "+", "label": "Add Bone", "hotkey": "Shift+A", "color": Color(0.32, 0.96, 0.62)},
				{"id": "subdivide_bone", "icon": "⊞", "label": "Subdivide", "hotkey": "Sub", "color": Color(0.45, 0.88, 1.0)},
				{"id": "symmetrize_armature", "icon": "⇄", "label": "Symmetrize", "hotkey": "Sym", "color": Color(1.0, 0.78, 0.24)},
				{"id": "delete_bone", "icon": "✕", "label": "Delete Bone", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "clear_bone_parent", "icon": "⊘", "label": "Clear Parent", "hotkey": "Alt+P", "color": Color(0.76, 0.56, 1.0)},
				{"id": "parent_bone_edit", "icon": "☍", "label": "Parent Bone", "hotkey": "Ctrl+P", "color": Color(0.36, 0.76, 1.0)},
				{"id": "mode:pose", "icon": "◉", "label": "Pose Mode", "hotkey": "Ctrl+Tab", "color": Color(0.26, 0.94, 0.78)},
			]
		"armature_pose", "pose":
			return [
				{"id": "insert_keyframe", "icon": "◆", "label": "Insert Key", "hotkey": "I", "color": Color(1.0, 0.82, 0.22)},
				{"id": "copy_pose", "icon": "❐", "label": "Copy Pose", "hotkey": "Ctrl+C", "color": Color(0.28, 0.90, 1.0)},
				{"id": "reset_pose", "icon": "↻", "label": "Reset Pose", "hotkey": "Alt+R", "color": Color(0.26, 0.94, 0.78)},
				{"id": "paste_pose_mirror", "icon": "⇄", "label": "Paste Mirror", "hotkey": "Ctrl+Sh+V", "color": Color(0.32, 0.96, 0.62)},
				{"id": "delete_keyframe", "icon": "✕", "label": "Delete Key", "hotkey": "Alt+I", "color": Color(1.0, 0.36, 0.34)},
				{"id": "paste_pose", "icon": "⎀", "label": "Paste Pose", "hotkey": "Ctrl+V", "color": Color(0.76, 0.56, 1.0)},
				{"id": "mode_edit", "icon": "✎", "label": "Edit Bones", "hotkey": "Tab", "color": Color(1.0, 0.72, 0.24)},
				{"id": "mode:object", "icon": "⬛", "label": "Object Mode", "hotkey": "Obj", "color": Color(0.45, 0.88, 1.0)},
			]
		"animation", "bone":
			return [
				{"id": "insert_keyframe", "icon": "◆", "label": "Insert Key", "hotkey": "I", "color": Color(1.0, 0.82, 0.22)},
				{"id": "copy_pose", "icon": "❐", "label": "Copy Pose", "hotkey": "Ctrl+C", "color": Color(0.28, 0.90, 1.0)},
				{"id": "step_frame_next", "icon": "▶", "label": "Next Frame", "hotkey": "→", "color": Color(0.26, 0.94, 0.78)},
				{"id": "cycle_interp", "icon": "∿", "label": "Bez/Linear", "hotkey": "T", "color": Color(0.76, 0.56, 1.0)},
				{"id": "delete_keyframe", "icon": "✕", "label": "Delete Key", "hotkey": "Alt+I", "color": Color(1.0, 0.36, 0.34)},
				{"id": "paste_pose", "icon": "⎀", "label": "Paste Pose", "hotkey": "Ctrl+V", "color": Color(0.32, 0.96, 0.62)},
				{"id": "step_frame_prev", "icon": "◀", "label": "Prev Frame", "hotkey": "←", "color": Color(0.45, 0.88, 1.0)},
				{"id": "play_pause", "icon": "⏯", "label": "Play/Pause", "hotkey": "Space", "color": Color(1.0, 0.70, 0.26)},
			]
		"nodes", "node":
			return [
				{"id": "add_node_browser", "icon": "+", "label": "Add Node", "hotkey": "Shift+A", "color": Color(0.32, 0.96, 0.62)},
				{"id": "node_group", "icon": "⊞", "label": "Group", "hotkey": "Ctrl+G", "color": Color(0.28, 0.90, 1.0)},
				{"id": "node_reroute", "icon": "●", "label": "Reroute", "hotkey": "Shift+R", "color": Color(1.0, 0.82, 0.22)},
				{"id": "node_frame", "icon": "▢", "label": "Frame", "hotkey": "Ctrl+J", "color": Color(0.76, 0.56, 1.0)},
				{"id": "node_mute", "icon": "⊘", "label": "Mute/Bypass", "hotkey": "M", "color": Color(1.0, 0.56, 0.28)},
				{"id": "pack_nodes", "icon": "◉", "label": "Pack Orb", "hotkey": "Pack", "color": Color(0.26, 0.94, 0.78)},
				{"id": "open_search", "icon": "⌕", "label": "Search", "hotkey": "F3", "color": Color(0.36, 0.76, 1.0)},
				{"id": "toggle_nodes_view", "icon": "◈", "label": "Hide Nodes", "hotkey": "N", "color": Color(0.45, 0.88, 1.0)},
			]
		"orb_select":
			return [
				{"id": "orb_mode_add", "icon": "⊕", "label": "Orb: Add", "hotkey": "+", "color": Color(0.28, 0.92, 1.0)},
				{"id": "tool_select", "icon": "➤", "label": "Point Select", "hotkey": "Pt", "color": Color(0.26, 0.94, 0.78)},
				{"id": "clear_selection", "icon": "✕", "label": "Clear Sel", "hotkey": "Alt+A", "color": Color(1.0, 0.36, 0.34)},
				{"id": "orb_mode_remove", "icon": "⊖", "label": "Orb: Remove", "hotkey": "-", "color": Color(1.0, 0.54, 0.26)},
			]
		"shading":
			return [
				{"id": "shade:material", "icon": "◉", "label": "Mat (Tex)", "hotkey": "Z", "color": Color(0.28, 0.92, 1.0)},
				{"id": "shade:solid", "icon": "●", "label": "Clay", "hotkey": "Solid", "color": Color(0.45, 0.88, 1.0)},
				{"id": "shade:solid_wire", "icon": "⊞", "label": "Faces+Wire", "hotkey": "Wire+", "color": Color(0.26, 0.94, 0.78)},
				{"id": "shade:wireframe", "icon": "◇", "label": "Wireframe", "hotkey": "Wire", "color": Color(0.36, 0.76, 1.0)},
				{"id": "shade:xray", "icon": "◌", "label": "X-Ray", "hotkey": "Alt+Z", "color": Color(1.0, 0.66, 0.26)},
				{"id": "shade:face_orientation", "icon": "◑", "label": "Normals", "hotkey": "Norm", "color": Color(0.76, 0.56, 1.0)},
				{"id": "shade:uv_grid", "icon": "▦", "label": "UV Map", "hotkey": "UV", "color": Color(1.0, 0.82, 0.22)},
				{"id": "toggle_xray", "icon": "↻", "label": "Toggle XRay", "hotkey": "Shift+Z", "color": Color(0.32, 0.96, 0.62)},
			]
		"empty":
			return [
				{"id": "add_cube", "icon": "⬛", "label": "+ Cube", "hotkey": "Shift+A", "color": Color(0.28, 0.90, 1.0)},
				{"id": "add_quad_sphere", "icon": "●", "label": "+ Sphere", "hotkey": "Mesh", "color": Color(0.26, 0.94, 0.78)},
				{"id": "frame_selected", "icon": "⌖", "label": "Frame Sel", "hotkey": "F", "color": Color(1.0, 0.82, 0.22)},
				{"id": "open_network", "icon": "⇄", "label": "Network/Host", "hotkey": "Host", "color": Color(0.28, 0.96, 0.72)},
				{"id": "level_horizon", "icon": "═", "label": "Level Horizon", "hotkey": "Hrz", "color": Color(1.0, 0.46, 0.32)},
				{"id": "toggle_passthrough", "icon": "◐", "label": "Passthrough", "hotkey": "MR", "color": Color(0.76, 0.56, 1.0)},
				{"id": "open_files", "icon": "▤", "label": "Files / I/O", "hotkey": "Ctrl+S", "color": Color(0.45, 0.88, 1.0)},
				{"id": "render_eevee", "icon": "★", "label": "Quick Render", "hotkey": "F12", "color": Color(0.32, 0.96, 0.62)},
			]
		"object_secondary":
			return [
				{"id": "apply_transforms", "icon": "✓", "label": "Apply Xfm", "hotkey": "Ctrl+A", "color": Color(0.28, 0.90, 1.0)},
				{"id": "clear_transforms", "icon": "↺", "label": "Clear Xfm", "hotkey": "Alt+G", "color": Color(0.26, 0.94, 0.78)},
				{"id": "origin_to_geometry", "icon": "◎", "label": "Set Origin", "hotkey": "Origin", "color": Color(0.36, 0.76, 1.0)},
				{"id": "parent_set", "icon": "☍", "label": "Parent", "hotkey": "Ctrl+P", "color": Color(1.0, 0.72, 0.24)},
				{"id": "delete_global", "icon": "✕", "label": "Delete Global", "hotkey": "Shift+X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "unparent", "icon": "⊘", "label": "Unparent", "hotkey": "Alt+P", "color": Color(0.76, 0.56, 1.0)},
				{"id": "move_collection", "icon": "▤", "label": "Move Coll", "hotkey": "M", "color": Color(0.45, 0.88, 1.0)},
				{"id": "link_data", "icon": "⇄", "label": "Link Data", "hotkey": "Ctrl+L", "color": Color(0.36, 0.96, 0.68)},
			]
		"edit_secondary":
			return [
				{"id": "knife_cut", "icon": "✂", "label": "Knife", "hotkey": "K", "color": Color(0.28, 0.90, 1.0)},
				{"id": "knife_bisect", "icon": "◫", "label": "Bisect", "hotkey": "Bisect", "color": Color(0.26, 0.94, 0.78)},
				{"id": "vertex_edge_slide", "icon": "⇔", "label": "Slide", "hotkey": "G G", "color": Color(0.36, 0.76, 1.0)},
				{"id": "shrink_fatten", "icon": "◈", "label": "Shrink/Fat", "hotkey": "Alt+S", "color": Color(1.0, 0.72, 0.24)},
				{"id": "separate_selection", "icon": "✕", "label": "Separate", "hotkey": "P", "color": Color(1.0, 0.36, 0.34)},
				{"id": "mesh_clean_up", "icon": "⊘", "label": "Clean Up", "hotkey": "Clean", "color": Color(0.76, 0.56, 1.0)},
				{"id": "recalc_normals", "icon": "◑", "label": "Recalc Norm", "hotkey": "Shift+N", "color": Color(0.45, 0.88, 1.0)},
				{"id": "edge_crease", "icon": "∨", "label": "Edge Crease", "hotkey": "Shift+E", "color": Color(0.36, 0.96, 0.68)},
			]
		"sculpt_secondary":
			return [
				{"id": "sculpt_mask_pie", "icon": "◐", "label": "Mask Pie", "hotkey": "A", "color": Color(0.28, 0.90, 1.0)},
				{"id": "sculpt_mask_expand", "icon": "⊕", "label": "Mask Expand", "hotkey": "Shift+A", "color": Color(0.26, 0.94, 0.78)},
				{"id": "sculpt_face_sets", "icon": "▦", "label": "Face Sets", "hotkey": "Alt+W", "color": Color(0.36, 0.76, 1.0)},
				{"id": "sculpt_auto_mask", "icon": "◉", "label": "Auto-Mask", "hotkey": "Alt+A", "color": Color(1.0, 0.72, 0.24)},
				{"id": "sculpt_clear_mask", "icon": "✕", "label": "Clear Mask", "hotkey": "Alt+M", "color": Color(1.0, 0.36, 0.34)},
				{"id": "sculpt_mesh_filter", "icon": "⊘", "label": "Mesh Filter", "hotkey": "Filter", "color": Color(0.76, 0.56, 1.0)},
				{"id": "sculpt_cloth_filter", "icon": "〰", "label": "Cloth Filter", "hotkey": "Cloth", "color": Color(0.45, 0.88, 1.0)},
				{"id": "sculpt_voxel_grid", "icon": "⊞", "label": "Voxel Size", "hotkey": "R", "color": Color(0.36, 0.96, 0.68)},
			]
		"weight_secondary":
			return [
				{"id": "weight_invert", "icon": "⇄", "label": "Invert Wts", "hotkey": "Invert", "color": Color(0.28, 0.90, 1.0)},
				{"id": "weight_smooth", "icon": "〰", "label": "Smooth Wts", "hotkey": "Smooth", "color": Color(0.26, 0.94, 0.78)},
				{"id": "weight_quantize", "icon": "▤", "label": "Quantize", "hotkey": "Quant", "color": Color(0.36, 0.76, 1.0)},
				{"id": "weight_levels", "icon": "≊", "label": "Levels", "hotkey": "Levels", "color": Color(1.0, 0.72, 0.24)},
				{"id": "weight_clean", "icon": "✕", "label": "Clean Wts", "hotkey": "Clean", "color": Color(1.0, 0.36, 0.34)},
				{"id": "weight_limit_total", "icon": "⊘", "label": "Limit Total", "hotkey": "Limit", "color": Color(0.76, 0.56, 1.0)},
				{"id": "weight_transfer", "icon": "⇉", "label": "Transfer Wts", "hotkey": "Xfer", "color": Color(0.45, 0.88, 1.0)},
				{"id": "weight_locks_pie", "icon": "◈", "label": "Locks Pie", "hotkey": "K", "color": Color(0.36, 0.96, 0.68)},
			]
		"pose_secondary":
			return [
				{"id": "pose_breakdowner", "icon": "◐", "label": "Breakdowner", "hotkey": "Shift+E", "color": Color(0.28, 0.90, 1.0)},
				{"id": "pose_push", "icon": "⇪", "label": "Push Pose", "hotkey": "Ctrl+E", "color": Color(0.26, 0.94, 0.78)},
				{"id": "pose_relax", "icon": "〰", "label": "Relax Pose", "hotkey": "Alt+E", "color": Color(0.36, 0.76, 1.0)},
				{"id": "pose_propagate", "icon": "⇉", "label": "Propagate", "hotkey": "Alt+P", "color": Color(1.0, 0.72, 0.24)},
				{"id": "reset_pose", "icon": "✕", "label": "Clear Xfm", "hotkey": "Alt+G", "color": Color(1.0, 0.36, 0.34)},
				{"id": "pose_add_ik", "icon": "☍", "label": "Add IK", "hotkey": "Shift+I", "color": Color(0.76, 0.56, 1.0)},
				{"id": "insert_keyframe_keyingset", "icon": "◆", "label": "Keying Set", "hotkey": "K", "color": Color(0.45, 0.88, 1.0)},
				{"id": "pose_motion_paths", "icon": "∿", "label": "Motion Paths", "hotkey": "Paths", "color": Color(0.36, 0.96, 0.68)},
			]
		"gp3", "gp3_draw", "gp3_secondary", "gp3_primitives":
			return [
				{"id": "gp3_line", "icon": "╱", "label": "GP3 Line", "hotkey": "Line", "color": Color(0.28, 0.90, 1.0)},
				{"id": "gp3_box", "icon": "▭", "label": "GP3 Box", "hotkey": "Box", "color": Color(0.26, 0.94, 0.78)},
				{"id": "gp3_circle", "icon": "◯", "label": "GP3 Circle", "hotkey": "Circle", "color": Color(0.36, 0.76, 1.0)},
				{"id": "gp3_arc", "icon": "◜", "label": "GP3 Arc", "hotkey": "Arc", "color": Color(1.0, 0.72, 0.24)},
				{"id": "gp3_erase_stroke", "icon": "✕", "label": "Erase Stroke", "hotkey": "Eraser", "color": Color(1.0, 0.36, 0.34)},
				{"id": "gp3_interpolate", "icon": "∿", "label": "Interpolate", "hotkey": "Ctrl+E", "color": Color(0.76, 0.56, 1.0)},
				{"id": "gp3_outline", "icon": "◫", "label": "Outline", "hotkey": "Outline", "color": Color(0.45, 0.88, 1.0)},
				{"id": "gp3_fill_bucket", "icon": "▧", "label": "Fill Bucket", "hotkey": "Fill", "color": Color(0.36, 0.96, 0.68)},
			]
		"physics_quick":
			return [
				{"id": "quick_liquid", "icon": "≈", "label": "Quick Liquid", "hotkey": "Liquid", "color": Color(0.28, 0.90, 1.0)},
				{"id": "quick_smoke", "icon": "☁", "label": "Quick Smoke", "hotkey": "Smoke", "color": Color(0.26, 0.94, 0.78)},
				{"id": "quick_fur", "icon": "≋", "label": "Quick Fur", "hotkey": "Fur", "color": Color(0.36, 0.76, 1.0)},
				{"id": "quick_explode", "icon": "✸", "label": "Quick Explode", "hotkey": "Explode", "color": Color(1.0, 0.72, 0.24)},
				{"id": "physics_free_bake", "icon": "✕", "label": "Free Bakes", "hotkey": "Free", "color": Color(1.0, 0.36, 0.34)},
				{"id": "physics_add_rigidbody", "icon": "◼", "label": "Rigid Body", "hotkey": "RB", "color": Color(0.76, 0.56, 1.0)},
				{"id": "physics_add_cloth", "icon": "▤", "label": "Cloth Sim", "hotkey": "Cloth", "color": Color(0.45, 0.88, 1.0)},
				{"id": "physics_add_wind", "icon": "◎", "label": "Force Field", "hotkey": "Wind", "color": Color(0.36, 0.96, 0.68)},
			]
		"vertex_paint":
			return [
				{"id": "vp_set_color", "icon": "◉", "label": "Set Color", "hotkey": "Shift+K", "color": Color(0.28, 0.90, 1.0)},
				{"id": "vp_smooth_colors", "icon": "〰", "label": "Smooth", "hotkey": "Smooth", "color": Color(0.26, 0.94, 0.78)},
				{"id": "vp_dirty_colors", "icon": "▤", "label": "Dirty", "hotkey": "Dirty", "color": Color(0.36, 0.76, 1.0)},
				{"id": "vp_levels", "icon": "≊", "label": "Levels", "hotkey": "Levels", "color": Color(1.0, 0.72, 0.24)},
				{"id": "vp_invert_colors", "icon": "⇄", "label": "Invert", "hotkey": "Invert", "color": Color(1.0, 0.36, 0.34)},
				{"id": "vp_hsv_adjust", "icon": "◐", "label": "HSV", "hotkey": "HSV", "color": Color(0.76, 0.56, 1.0)},
				{"id": "vp_mask_toggle", "icon": "◑", "label": "Mask", "hotkey": "M", "color": Color(0.45, 0.88, 1.0)},
				{"id": "mode:object", "icon": "◻", "label": "Object", "hotkey": "Ctrl+Tab", "color": Color(0.36, 0.96, 0.68)},
			]
		"curve_edit":
			return [
				{"id": "curve_extrude", "icon": "⇪", "label": "Extrude Pt", "hotkey": "E", "color": Color(0.28, 0.90, 1.0)},
				{"id": "curve_subdivide", "icon": "⊞", "label": "Subdivide", "hotkey": "Sub", "color": Color(0.26, 0.94, 0.78)},
				{"id": "curve_handle_auto", "icon": "∿", "label": "Handle Type", "hotkey": "V", "color": Color(0.36, 0.76, 1.0)},
				{"id": "curve_toggle_cyclic", "icon": "◯", "label": "Cyclic", "hotkey": "Alt+C", "color": Color(1.0, 0.72, 0.24)},
				{"id": "delete", "icon": "✕", "label": "Delete Pt", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "curve_switch_dir", "icon": "⇄", "label": "Switch Dir", "hotkey": "Dir", "color": Color(0.76, 0.56, 1.0)},
				{"id": "curve_tilt_radius", "icon": "↻", "label": "Tilt/Radius", "hotkey": "Ctrl+T", "color": Color(0.45, 0.88, 1.0)},
				{"id": "curve_convert_mesh", "icon": "▤", "label": "To Mesh", "hotkey": "Mesh", "color": Color(0.36, 0.96, 0.68)},
			]
		"curves_sculpt":
			return [
				{"id": "hair_comb", "icon": "〰", "label": "Comb", "hotkey": "Comb", "color": Color(0.28, 0.90, 1.0)},
				{"id": "hair_add", "icon": "+", "label": "Add Hair", "hotkey": "Add", "color": Color(0.26, 0.94, 0.78)},
				{"id": "hair_grow", "icon": "⇪", "label": "Grow/Shrink", "hotkey": "Grow", "color": Color(0.36, 0.76, 1.0)},
				{"id": "hair_puff", "icon": "◉", "label": "Puff", "hotkey": "Puff", "color": Color(1.0, 0.72, 0.24)},
				{"id": "hair_delete", "icon": "✕", "label": "Delete Hair", "hotkey": "Del", "color": Color(1.0, 0.36, 0.34)},
				{"id": "hair_smooth", "icon": "∿", "label": "Smooth", "hotkey": "Smooth", "color": Color(0.76, 0.56, 1.0)},
				{"id": "hair_pinch", "icon": "⟁", "label": "Pinch", "hotkey": "Pinch", "color": Color(0.45, 0.88, 1.0)},
				{"id": "hair_density", "icon": "⊞", "label": "Density", "hotkey": "Dens", "color": Color(0.36, 0.96, 0.68)},
			]
		"particle_edit":
			return [
				{"id": "particle_comb", "icon": "〰", "label": "Comb", "hotkey": "Comb", "color": Color(0.28, 0.90, 1.0)},
				{"id": "particle_add", "icon": "+", "label": "Add Strand", "hotkey": "Add", "color": Color(0.26, 0.94, 0.78)},
				{"id": "particle_length", "icon": "⇪", "label": "Length", "hotkey": "Len", "color": Color(0.36, 0.76, 1.0)},
				{"id": "particle_puff", "icon": "◉", "label": "Puff", "hotkey": "Puff", "color": Color(1.0, 0.72, 0.24)},
				{"id": "particle_cut", "icon": "✂", "label": "Cut", "hotkey": "Cut", "color": Color(1.0, 0.36, 0.34)},
				{"id": "particle_smooth", "icon": "∿", "label": "Smooth", "hotkey": "Smooth", "color": Color(0.76, 0.56, 1.0)},
				{"id": "particle_weight", "icon": "◐", "label": "Weight", "hotkey": "Wt", "color": Color(0.45, 0.88, 1.0)},
				{"id": "mode:object", "icon": "◻", "label": "Object", "hotkey": "Ctrl+Tab", "color": Color(0.36, 0.96, 0.68)},
			]
		"uv_editor":
			return [
				{"id": "uv_unwrap", "icon": "◫", "label": "Unwrap", "hotkey": "U", "color": Color(0.28, 0.90, 1.0)},
				{"id": "uv_smart_unwrap", "icon": "⊞", "label": "Smart UV", "hotkey": "Ctrl+U", "color": Color(0.26, 0.94, 0.78)},
				{"id": "uv_pack_islands", "icon": "▤", "label": "Pack", "hotkey": "Pack", "color": Color(0.36, 0.76, 1.0)},
				{"id": "uv_average_scale", "icon": "≊", "label": "Avg Scale", "hotkey": "Avg", "color": Color(1.0, 0.72, 0.24)},
				{"id": "uv_pin", "icon": "◉", "label": "Pin UV", "hotkey": "P", "color": Color(1.0, 0.36, 0.34)},
				{"id": "uv_weld_align", "icon": "⟁", "label": "Weld/Align", "hotkey": "Shift+W", "color": Color(0.76, 0.56, 1.0)},
				{"id": "uv_minimize_stretch", "icon": "〰", "label": "Min Stretch", "hotkey": "Relax", "color": Color(0.45, 0.88, 1.0)},
				{"id": "uv_sync_sel", "icon": "⇄", "label": "Sync Sel", "hotkey": "Sync", "color": Color(0.36, 0.96, 0.68)},
			]
		"timeline_dopesheet":
			return [
				{"id": "insert_keyframe_keyingset", "icon": "◆", "label": "Key w/ Set", "hotkey": "K", "color": Color(1.0, 0.82, 0.22)},
				{"id": "insert_keyframe", "icon": "+", "label": "Insert Key", "hotkey": "I", "color": Color(0.28, 0.90, 1.0)},
				{"id": "timeline_add_marker", "icon": "⚑", "label": "Add Marker", "hotkey": "M", "color": Color(0.26, 0.94, 0.78)},
				{"id": "step_frame_next", "icon": "▶", "label": "Next Key", "hotkey": "Up", "color": Color(0.36, 0.76, 1.0)},
				{"id": "delete_keyframe", "icon": "✕", "label": "Delete Key", "hotkey": "Alt+I", "color": Color(1.0, 0.36, 0.34)},
				{"id": "step_frame_prev", "icon": "◀", "label": "Prev Key", "hotkey": "Down", "color": Color(0.76, 0.56, 1.0)},
				{"id": "timeline_preview_range", "icon": "▭", "label": "Preview Rng", "hotkey": "P", "color": Color(0.45, 0.88, 1.0)},
				{"id": "play_pause", "icon": "⏯", "label": "Play/Pause", "hotkey": "Space", "color": Color(0.36, 0.96, 0.68)},
			]
		"graph_editor":
			return [
				{"id": "cycle_interp", "icon": "∿", "label": "Interp", "hotkey": "T", "color": Color(0.28, 0.90, 1.0)},
				{"id": "graph_handle_type", "icon": "◐", "label": "Handle", "hotkey": "V", "color": Color(0.26, 0.94, 0.78)},
				{"id": "graph_extrap_cyclic", "icon": "↻", "label": "Extrap", "hotkey": "Shift+E", "color": Color(0.36, 0.76, 1.0)},
				{"id": "graph_smooth", "icon": "〰", "label": "Smooth", "hotkey": "Alt+S", "color": Color(1.0, 0.72, 0.24)},
				{"id": "delete_keyframe", "icon": "✕", "label": "Delete Key", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "graph_add_envelope", "icon": "⊞", "label": "F-Mod Env", "hotkey": "Env", "color": Color(0.76, 0.56, 1.0)},
				{"id": "graph_bake", "icon": "▤", "label": "Bake Curve", "hotkey": "Bake", "color": Color(0.45, 0.88, 1.0)},
				{"id": "graph_euler_filter", "icon": "◎", "label": "Euler Flt", "hotkey": "Euler", "color": Color(0.36, 0.96, 0.68)},
			]
		"nla_editor":
			return [
				{"id": "nla_push_down", "icon": "⇪", "label": "Push Down", "hotkey": "Push", "color": Color(0.28, 0.90, 1.0)},
				{"id": "nla_split_strip", "icon": "✂", "label": "Split Strip", "hotkey": "Y", "color": Color(0.26, 0.94, 0.78)},
				{"id": "nla_toggle_tweak", "icon": "✎", "label": "Tweak Mode", "hotkey": "Tab", "color": Color(0.36, 0.76, 1.0)},
				{"id": "nla_sync_len", "icon": "⇄", "label": "Sync Len", "hotkey": "Sync", "color": Color(1.0, 0.72, 0.24)},
				{"id": "nla_delete_strip", "icon": "✕", "label": "Delete Strip", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "nla_add_track", "icon": "+", "label": "Add Track", "hotkey": "+Trk", "color": Color(0.76, 0.56, 1.0)},
				{"id": "nla_add_transition", "icon": "∿", "label": "Transition", "hotkey": "Xfade", "color": Color(0.45, 0.88, 1.0)},
				{"id": "nla_bake_action", "icon": "▤", "label": "Bake Action", "hotkey": "Bake", "color": Color(0.36, 0.96, 0.68)},
			]
		"image_editor":
			return [
				{"id": "image_new", "icon": "+", "label": "New Image", "hotkey": "Alt+N", "color": Color(0.28, 0.90, 1.0)},
				{"id": "image_reload", "icon": "↻", "label": "Reload", "hotkey": "Alt+R", "color": Color(0.26, 0.94, 0.78)},
				{"id": "image_flip", "icon": "⇄", "label": "Flip Img", "hotkey": "Flip", "color": Color(0.36, 0.76, 1.0)},
				{"id": "image_scopes", "icon": "▤", "label": "Scopes", "hotkey": "Scopes", "color": Color(1.0, 0.72, 0.24)},
				{"id": "image_invert", "icon": "◐", "label": "Invert", "hotkey": "Inv", "color": Color(1.0, 0.36, 0.34)},
				{"id": "image_pack", "icon": "⊞", "label": "Pack Img", "hotkey": "Pack", "color": Color(0.76, 0.56, 1.0)},
				{"id": "image_render_slot", "icon": "◉", "label": "Render Slot", "hotkey": "J", "color": Color(0.45, 0.88, 1.0)},
				{"id": "image_colorspace", "icon": "◈", "label": "Colorspace", "hotkey": "CS", "color": Color(0.36, 0.96, 0.68)},
			]
		"vse":
			return [
				{"id": "vse_add_color", "icon": "+", "label": "Add Color", "hotkey": "Shift+A", "color": Color(0.28, 0.90, 1.0)},
				{"id": "vse_blade_split", "icon": "✂", "label": "Blade Split", "hotkey": "K", "color": Color(0.26, 0.94, 0.78)},
				{"id": "vse_crossfade", "icon": "∿", "label": "Crossfade", "hotkey": "Fade", "color": Color(0.36, 0.76, 1.0)},
				{"id": "vse_retiming", "icon": "⏱", "label": "Retiming", "hotkey": "Ctrl+R", "color": Color(1.0, 0.72, 0.24)},
				{"id": "vse_delete_strip", "icon": "✕", "label": "Delete Strip", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "vse_make_meta", "icon": "⊞", "label": "Make Meta", "hotkey": "Ctrl+G", "color": Color(0.76, 0.56, 1.0)},
				{"id": "vse_strip_mod", "icon": "◈", "label": "Strip Mod", "hotkey": "Mod", "color": Color(0.45, 0.88, 1.0)},
				{"id": "vse_preview", "icon": "◉", "label": "Preview", "hotkey": "Prev", "color": Color(0.36, 0.96, 0.68)},
			]
		"clip_track":
			return [
				{"id": "clip_add_marker", "icon": "+", "label": "Add Marker", "hotkey": "Ctrl+LMB", "color": Color(0.28, 0.90, 1.0)},
				{"id": "clip_track_fwd", "icon": "▶", "label": "Track Fwd", "hotkey": "Ctrl+T", "color": Color(0.26, 0.94, 0.78)},
				{"id": "clip_track_bwd", "icon": "◀", "label": "Track Bwd", "hotkey": "Sh+Ctrl+T", "color": Color(0.36, 0.76, 1.0)},
				{"id": "clip_solve_cam", "icon": "◎", "label": "Solve Cam", "hotkey": "Solve", "color": Color(1.0, 0.72, 0.24)},
				{"id": "clip_delete_track", "icon": "✕", "label": "Del Track", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "clip_stabilize_2d", "icon": "⊞", "label": "2D Stab", "hotkey": "Stab", "color": Color(0.76, 0.56, 1.0)},
				{"id": "clip_plane_track", "icon": "▭", "label": "Plane Trk", "hotkey": "Plane", "color": Color(0.45, 0.88, 1.0)},
				{"id": "clip_mask_mode", "icon": "◐", "label": "Mask Mode", "hotkey": "Mask", "color": Color(0.36, 0.96, 0.68)},
			]
		"clip_mask":
			return [
				{"id": "mask_create", "icon": "+", "label": "New Mask", "hotkey": "New", "color": Color(0.28, 0.90, 1.0)},
				{"id": "mask_add_spline", "icon": "∿", "label": "Add Spline", "hotkey": "Add", "color": Color(0.26, 0.94, 0.78)},
				{"id": "mask_handle_type", "icon": "◐", "label": "Handle", "hotkey": "V", "color": Color(0.36, 0.76, 1.0)},
				{"id": "mask_feather", "icon": "◎", "label": "Feather", "hotkey": "Alt+S", "color": Color(1.0, 0.72, 0.24)},
				{"id": "mask_delete", "icon": "✕", "label": "Delete Pt", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "mask_toggle_cyclic", "icon": "◯", "label": "Cyclic", "hotkey": "Alt+C", "color": Color(0.76, 0.56, 1.0)},
				{"id": "mask_switch_dir", "icon": "⇄", "label": "Switch Dir", "hotkey": "Dir", "color": Color(0.45, 0.88, 1.0)},
				{"id": "clip_track_mode", "icon": "▶", "label": "Track Mode", "hotkey": "Track", "color": Color(0.36, 0.96, 0.68)},
			]
		_:
			return [
				{"id": "duplicate", "icon": "❐", "label": "Duplicate", "hotkey": "Shift+D", "color": Color(0.28, 0.90, 1.0)},
				{"id": "join_or_parent", "icon": "⊕", "label": "Join/Parent", "hotkey": "Ctrl+J", "color": Color(0.36, 0.76, 1.0)},
				{"id": "origin_to_geometry", "icon": "◎", "label": "Origin→Geo", "hotkey": "Opt", "color": Color(0.26, 0.94, 0.78)},
				{"id": "apply_transforms", "icon": "✓", "label": "Apply Xfm", "hotkey": "Ctrl+A", "color": Color(1.0, 0.78, 0.24)},
				{"id": "delete", "icon": "✕", "label": "Delete", "hotkey": "X", "color": Color(1.0, 0.36, 0.34)},
				{"id": "snap_to_grid", "icon": "⊞", "label": "Snap Grid", "hotkey": "Shift+S", "color": Color(1.0, 0.76, 0.24)},
				{"id": "shade_toggle", "icon": "◐", "label": "Smooth/Flat", "hotkey": "W", "color": Color(0.76, 0.56, 1.0)},
				{"id": "linked_duplicate", "icon": "☍", "label": "Linked Dup", "hotkey": "Alt+D", "color": Color(0.45, 0.88, 1.0)},
			]


## Returns the declarative desktop pie menu slice list for a given shortcut pie kind.
static func get_desktop_pie_slices(kind: String) -> Array[Dictionary]:
	match kind:
		"mode":
			return [
				{"id": "mode:object", "label": "Object Mode", "color": Color(0.32, 0.78, 1.0)},
				{"id": "mode:edit", "label": "Edit Mode", "color": Color(1.0, 0.64, 0.18)},
				{"id": "mode:sculpt", "label": "Sculpt Mode", "color": Color(0.96, 0.36, 0.48)},
				{"id": "mode:vertex_paint", "label": "Vertex Paint", "color": Color(0.95, 0.52, 0.82)},
				{"id": "mode:weight_paint", "label": "Weight Paint", "color": Color(0.28, 0.62, 1.0)},
				{"id": "mode:texture_paint", "label": "Texture Paint", "color": Color(0.98, 0.78, 0.25)},
				{"id": "mode:pose", "label": "Pose Mode", "color": Color(0.24, 0.90, 0.64)},
				{"id": "mode:draw", "label": "Draw GP3", "color": Color(0.76, 0.56, 1.0)},
			]
		"shading":
			return [
				{"id": "shade:material", "label": "Material (Tex)", "color": Color(0.28, 0.90, 0.62)},
				{"id": "shade:solid", "label": "Clay (No Tex)", "color": Color(0.76, 0.72, 0.68)},
				{"id": "shade:solid_wire", "label": "Faces + Wire", "color": Color(0.96, 0.72, 0.24)},
				{"id": "shade:wireframe", "label": "Wireframe", "color": Color(0.32, 0.84, 1.0)},
				{"id": "shade:xray", "label": "X-Ray [Alt+Z]", "color": Color(0.68, 0.56, 1.0)},
				{"id": "shade:face_orientation", "label": "Face Normals", "color": Color(0.96, 0.32, 0.36)},
				{"id": "shade:uv_grid", "label": "UV Map Grid", "color": Color(0.94, 0.44, 0.78)},
			]
		"snap":
			return [
				{"id": "snap:selection_to_cursor", "label": "Sel -> Cursor", "color": Color(0.28, 0.90, 1.0)},
				{"id": "snap:selection_to_grid", "label": "Sel -> Grid", "color": Color(0.26, 0.94, 0.78)},
				{"id": "snap:selection_to_active", "label": "Sel -> Active", "color": Color(0.36, 0.76, 1.0)},
				{"id": "snap:selection_to_cursor_offset", "label": "Sel->Cur Off", "color": Color(0.45, 0.88, 1.0)},
				{"id": "snap:cursor_to_world_origin", "label": "Cur -> Origin", "color": Color(1.0, 0.42, 0.34)},
				{"id": "snap:cursor_to_selected", "label": "Cur -> Sel", "color": Color(1.0, 0.72, 0.24)},
				{"id": "snap:cursor_to_grid", "label": "Cur -> Grid", "color": Color(0.76, 0.56, 1.0)},
				{"id": "snap:cursor_to_active", "label": "Cur -> Active", "color": Color(0.36, 0.96, 0.68)},
			]
		"orientation":
			return [
				{"id": "orient:GLOBAL", "label": "Global", "color": Color(0.28, 0.90, 1.0)},
				{"id": "orient:LOCAL", "label": "Local", "color": Color(0.26, 0.94, 0.78)},
				{"id": "orient:NORMAL", "label": "Normal", "color": Color(0.36, 0.76, 1.0)},
				{"id": "orient:GIMBAL", "label": "Gimbal", "color": Color(1.0, 0.72, 0.24)},
				{"id": "orient:VIEW", "label": "View", "color": Color(0.76, 0.56, 1.0)},
				{"id": "orient:CURSOR", "label": "Cursor", "color": Color(0.36, 0.96, 0.68)},
			]
		"pivot":
			return [
				{"id": "pivot:MEDIAN_POINT", "label": "Median Point", "color": Color(0.28, 0.90, 1.0)},
				{"id": "pivot:CURSOR", "label": "3D Cursor", "color": Color(1.0, 0.72, 0.24)},
				{"id": "pivot:INDIVIDUAL_ORIGINS", "label": "Indiv Origins", "color": Color(0.26, 0.94, 0.78)},
				{"id": "pivot:ACTIVE_ELEMENT", "label": "Active Elem", "color": Color(0.76, 0.56, 1.0)},
				{"id": "pivot:BOUNDING_BOX_CENTER", "label": "BBox Center", "color": Color(0.36, 0.76, 1.0)},
			]
		"proportional":
			return [
				{"id": "prop_falloff:SMOOTH", "label": "Smooth", "color": Color(0.28, 0.90, 1.0)},
				{"id": "prop_falloff:SPHERE", "label": "Sphere", "color": Color(0.26, 0.94, 0.78)},
				{"id": "prop_falloff:ROOT", "label": "Root", "color": Color(0.36, 0.76, 1.0)},
				{"id": "prop_falloff:INVERSE_SQUARE", "label": "Inv Square", "color": Color(1.0, 0.72, 0.24)},
				{"id": "prop_falloff:SHARP", "label": "Sharp", "color": Color(1.0, 0.42, 0.34)},
				{"id": "prop_falloff:LINEAR", "label": "Linear", "color": Color(0.76, 0.56, 1.0)},
				{"id": "prop_falloff:CONSTANT", "label": "Constant", "color": Color(0.45, 0.88, 1.0)},
				{"id": "prop_falloff:RANDOM", "label": "Random", "color": Color(0.36, 0.96, 0.68)},
			]
		"view":
			return [
				{"id": "view:top", "label": "Top [7]", "color": Color(0.28, 0.90, 1.0)},
				{"id": "view:right", "label": "Right [3]", "color": Color(0.26, 0.94, 0.78)},
				{"id": "view:front", "label": "Front [1]", "color": Color(0.36, 0.76, 1.0)},
				{"id": "view:camera", "label": "Camera [0]", "color": Color(1.0, 0.72, 0.24)},
				{"id": "view:bottom", "label": "Bottom", "color": Color(1.0, 0.42, 0.34)},
				{"id": "view:left", "label": "Left", "color": Color(0.76, 0.56, 1.0)},
				{"id": "view:back", "label": "Back", "color": Color(0.45, 0.88, 1.0)},
				{"id": "view:frame_selected", "label": "Frame Sel", "color": Color(0.36, 0.96, 0.68)},
			]
		"popup_toolbar":
			return [
				{"id": "tool:select_box", "label": "Select Box", "color": Color(0.28, 0.90, 1.0)},
				{"id": "tool:cursor", "label": "3D Cursor", "color": Color(1.0, 0.72, 0.24)},
				{"id": "tool:move", "label": "Move [G]", "color": Color(0.26, 0.94, 0.78)},
				{"id": "tool:rotate", "label": "Rotate [R]", "color": Color(0.36, 0.76, 1.0)},
				{"id": "tool:scale", "label": "Scale [S]", "color": Color(0.76, 0.56, 1.0)},
				{"id": "tool:annotate", "label": "Annotate [D]", "color": Color(0.95, 0.52, 0.82)},
				{"id": "tool:measure", "label": "Measure", "color": Color(0.45, 0.88, 1.0)},
				{"id": "tool:add_cube", "label": "Add Cube", "color": Color(0.36, 0.96, 0.68)},
			]
		"add":
			return [
				{"id": "prim:cube", "label": "+ Cube", "color": Color(0.32, 0.78, 1.0)},
				{"id": "prim:quad_sphere", "label": "+ QuadSphere", "color": Color(0.24, 0.90, 0.68)},
				{"id": "prim:cylinder", "label": "+ Cylinder", "color": Color(1.0, 0.68, 0.22)},
				{"id": "prim:torus", "label": "+ Torus", "color": Color(0.96, 0.44, 0.62)},
				{"id": "prim:monkey", "label": "+ Suzanne", "color": Color(0.74, 0.54, 1.0)},
				{"id": "prim:gaussian_splat", "label": "+ 3DGS Splat", "color": Color(0.36, 0.92, 0.98)},
				{"id": "act:add_area_light", "label": "+ Area Light", "color": Color(1.0, 0.90, 0.42)},
				{"id": "act:add_armature", "label": "+ Armature", "color": Color(0.42, 0.94, 0.56)},
			]
		_:
			return []


## Returns the declarative action tile table for a workspace palette tab.
static func get_workspace_tiles(ws_name: String) -> Array[Array]:
	var tiles: Array[Array] = []
	match ws_name:
		"Simple":
			tiles = [
				["page:add_primitives", "+ Add 3D Shape", "(Primitives)"],
				["tool:move", "Move / Grab", "[G]"],
				["tool:rotate", "Rotate", "[R]"],
				["tool:scale", "Scale", "[S]"],
				["act:duplicate", "Duplicate", "[Shift+D]"],
				["act:extrude", "Extrude", "[E]"],
				["act:bevel", "Bevel", "[Ctrl+B]"],
				["act:delete", "Delete", "[X]"],
			]
		"Layout":
			tiles = [
				["page:add_primitives", "+ Add 3D Shape", "(Primitives)"],
				["act:add_bool_cyl", "+ Bool Cutter", "[Live Cut]"],
				["act:parent_selected", "Parent Objs", "[2+ Sel]"],
				["act:clear_parent", "Unparent", "[Alt+P]"],
				["act:join_objects", "Join Meshes", "[2+ Sel]"],
				["act:toggle_snap", "Grid Snap", "[Snap]"],
				["act:select_all", "Select All", "[A]"],
				["act:hide_selected", "Hide Sel", "[H]"],
				["act:unhide_all", "Unhide All", "[Show]"],
				["act:toggle_measure", "Tape Measure", "[3D Dist]"],
				["act:add_single_bone", "+ Single Bone", "[Armature]"],
				["act:add_armature", "+ Humanoid Rig", "[Rig]"],
				["act:bind_auto_weights", "Bind Auto-Wts", "[2+ Sel]"],
				["act:mode:pose", "Pose Bones", "[Pose]"],
				["act:add_area_light", "+ Area Light", "[Area]"],
				["act:place_camera", "+ Camera", "[Cam]"],
			]
		"Modeling":
			tiles = [
				["act:extrude", "Extrude", "[E]"],
				["act:inset", "Inset", "[I]"],
				["act:bevel", "Bevel", "[Ctrl+B]"],
				["act:subdivide", "Subdivide", "[Sub]"],
				["act:loop_cut", "Loop Cut", "[Ctrl+R]"],
				["act:smooth", "Smooth Verts", "[Smooth]"],
				["act:add_bool_cyl", "+ Bool Cutter", "[Live Cut]"],
				["act:duplicate_elements", "Dup Elements", "[Shift+D]"],
				["act:separate_selection", "Separate", "[P]"],
				["act:knife_bisect", "Knife Bisect", "[K]"],
				["act:bridge_loops", "Bridge Loops", "[Brdg]"],
				["act:merge_verts", "Merge Verts", "[M]"],
				["act:fill_face", "Fill Face", "[F]"],
				["act:select_edge_loop", "Loop Select", "[Alt+Clk]"],
				["act:select_linked", "Select Linked", "[L]"],
				["act:relax_loops", "Relax Loops", "[Relax]"],
				["act:select_non_manifold", "Non-Manifold", "[Sel]"],
				["act:select_checker", "Checker Desel", "[Sel]"],
				["act:add_uv_layer", "+ UV Map", "[Data]"],
				["act:add_color_attr", "+ Color Attr", "[Data]"],
				["act:delete_elements_faces", "Del Faces", "[X]"],
				["act:edit_text_bold", "3D Text Edit", "[Font]"],
				["act:edit_lattice_subdiv", "Lattice Subdiv", "[Lat]"],
				["act:edit_metaball_add", "+ Metaball El", "[Meta]"],
				["act:edit_point_cloud_add", "+ Point Cloud", "[Pts]"],
				["act:move_curve_pt", "Nudge Curve Pt", "[Crv]"],
				["act:hide_selected", "Hide Sel", "[H]"],
				["act:unhide_all", "Unhide All", "[Show]"],
			]
		"Sculpt & Draw":
			tiles = [
				["tool:sculpt_draw", "Draw Brush", "[D]"],
				["tool:sculpt_clay", "Clay Strips", "[C]"],
				["tool:sculpt_inflate", "Inflate", "[Inf]"],
				["tool:sculpt_grab", "Grab Brush", "[G]"],
				["tool:sculpt_smooth", "Smooth", "[Sm]"],
				["tool:sculpt_crease", "Crease", "[Cr]"],
				["tool:sculpt_pinch", "Pinch", "[Pn]"],
				["tool:gp3_draw", "Grease Pencil 3", "[GP3]"],
				["act:gp3_vertex_paint", "GP3 Vert Paint", "[GP3]"],
				["act:add_ribbon_stroke", "+ 3D Ribbon", "[Stroke]"],
				["tool:curve_draw", "3D Curve Tube", "[Curve]"],
				["act:mode:texture_paint", "Texture Paint", "[Tex]"],
				["act:mode:weight_paint", "Weight Paint", "[Wts]"],
				["act:voxel_remesh", "Voxel Remesh", "[Ctrl+R]"],
				["act:toggle_sym_x", "Symmetry X", "[Sym X]"],
				["act:toggle_sym_y", "Symmetry Y", "[Sym Y]"],
				["act:toggle_sym_z", "Symmetry Z", "[Sym Z]"],
			]
		"Shading":
			tiles = [
				["swatch:clay", "Clay Matte", "[Mat]"],
				["swatch:chrome", "Chrome", "[Met]"],
				["swatch:gold", "Gold", "[Met]"],
				["swatch:plastic_cyan", "Cyan Gloss", "[PBR]"],
				["swatch:emerald", "Emerald", "[PBR]"],
				["swatch:neon_glow", "Neon Glow", "[Emit]"],
				["swatch:glass", "Glass", "[Trans]"],
				["act:mode:texture_paint", "Texture Paint", "[Paint]"],
				["act:open_uv_editor", "UV Editor", "[UV]"],
				["act:unpack_shader", "3D Shader Nodes", "[Nodes]"],
				["act:open_texture_nodes", "Texture Nodes", "[Tex]"],
				["act:nw_texture_setup", "Tex Setup", "[Ctrl+T]"],
				["act:nw_swap_links", "Swap Links", "[Alt+S]"],
				["act:nw_delete_reconnect", "Del+Reconn", "[Ctrl+X]"],
				["act:render_workbench", "Workbench", "[Render]"],
				["act:cycles_bake_diffuse", "Cycles Bake", "[Bake]"],
				["act:toggle_freestyle", "Freestyle NPR", "[Lines]"],
				["act:light_link_receiver", "Light Linking", "[Light]"],
				["act:view_layer_crypto", "Cryptomatte/AOV", "[Passes]"],
			]
		"GeoNodes":
			tiles = [
				["act:toggle_nodes_view", "Show / Hide Nodes", "[Toggle]"],
				["act:unpack_geonodes", "Unpack GeoNodes", "[3D]"],
				["act:pack_geonodes", "Pack Node Orb", "[Orb]"],
				["act:add_gn_distribute", "+ Distribute Pts", "[Pts]"],
				["act:add_gn_instance", "+ Instance Pts", "[Inst]"],
				["act:add_gn_join", "+ Join Geo", "[Join]"],
				["act:add_gn_objinfo", "+ Object Info", "[Slot]"],
				["act:add_gn_subsurf", "+ Subdiv Node", "[Mesh]"],
				["act:node_group_wrap", "Group Wrap", "[Ctrl+G]"],
				["act:node_group_enter", "Enter Group", "[Tab]"],
				["act:node_frame_sel", "Frame Nodes", "[Ctrl+J]"],
				["act:refresh_node_catalogs", "Node Catalog", "[400+]"],
			]
		"Animation":
			tiles = [
				["act:toggle_timeline", "Spatial Timeline", "[Timeline]"],
				["act:toggle_camera_monitor", "Camera Monitor", "[Live 2D]"],
				["act:play_pause", "Play / Pause", "[Space]"],
				["act:insert_keyframe", "Insert Key", "[I]"],
				["act:insert_keyframe_keyingset", "Key w/ Set", "[K]"],
				["act:toggle_autokey", "Auto-Key", "[Rec]"],
				["act:toggle_onion", "Onion Skin +/-1", "[Ghost]"],
				["act:mode:weight_paint", "Weight Paint", "[Wts]"],
				["act:add_armature", "+ Humanoid Rig", "[Rig]"],
				["act:armature_auto_ik", "Auto-IK", "[Rig]"],
				["act:bone_roll_step", "Roll Bone", "[Ctrl+R]"],
				["act:bone_rename_active", "Rename Bone", "[F2]"],
				["act:pose_bone_nudge", "Pose Bone", "[Pose]"],
				["act:shapekey_manage", "ShapeKey Ops", "[Keys]"],
				["act:driver_add_var", "Driver Var", "[Ctrl+D]"],
				["act:nla_slide_clip", "Slide NLA Clip", "[NLA]"],
				["act:reset_pose", "Reset Pose", "[Alt+R]"],
				["act:render_still", "Render Frame", "[F12]"],
			]
	return tiles


## Returns the declarative primitive creation tile table for the Add 3D Shape page.
static func get_primitive_tiles() -> Array[Array]:
	return [
		["prim:cube", "+ Cube", "[Mesh]"],
		["prim:quad_sphere", "+ Quad-Sphere", "[Mesh]"],
		["prim:sphere", "+ UV Sphere", "[Mesh]"],
		["prim:cylinder", "+ Cylinder", "[Mesh]"],
		["prim:cone", "+ Cone", "[Mesh]"],
		["prim:torus", "+ Torus", "[Mesh]"],
		["prim:plane", "+ Plane", "[Mesh]"],
		["prim:monkey", "+ Suzanne", "[Mesh]"],
		["act:add_single_bone", "+ Single Bone", "[Armature]"],
		["act:add_armature", "+ Humanoid Rig", "[Rig]"],
		["act:add_area_light", "+ Area Light", "[Light]"],
		["act:add_point_light", "+ Point Light", "[Light]"],
		["act:add_sun_light", "+ Sun Light", "[Light]"],
		["act:place_camera", "+ Camera", "[Cam]"],
		["prim:gaussian_splat", "+ 3DGS Splat", "[Splat]"],
		["act:add_obj_curve", "+ Bezier Curve", "[Curve]"],
		["act:add_obj_curves", "+ Hair Curves", "[Hair]"],
		["act:add_obj_surface", "+ NURBS Surf", "[Surf]"],
		["act:add_obj_font", "+ 3D Text", "[Font]"],
		["act:add_obj_meta", "+ Metaball", "[Meta]"],
		["act:add_obj_pointcloud", "+ Point Cloud", "[Pts]"],
		["act:add_obj_lattice", "+ Lattice", "[Lat]"],
		["act:add_obj_volume", "+ Volume", "[Vol]"],
		["act:add_obj_empty", "+ Empty", "[Empty]"],
		["act:add_obj_lightprobe", "+ Light Probe", "[Probe]"],
		["act:add_obj_speaker", "+ Speaker", "[Audio]"],
	]


## Returns the declarative editors, panels, and windows tile table.
static func get_window_tiles() -> Array[Array]:
	return [
		["act:open_network", "Network / Host", "[TLS/Auth]"],
		["act:toggle_vr_mode", "VR <-> Desktop", "[F8]"],
		["act:toggle_properties", "Properties", "[Panel]"],
		["act:toggle_outliner", "Outliner", "[Panel]"],
		["act:open_uv_editor", "UV Editor", "[Panel]"],
		["act:open_lookdev", "LookDev", "[Panel]"],
		["act:toggle_camera_monitor", "Camera Monitor", "[Live 2D]"],
		["act:open_files", "Files / I/O", "[F4]"],
		["act:open_search", "Command Search", "[F3]"],
		["act:open_spreadsheet", "Spreadsheet", "[Data]"],
		["act:open_image_editor", "Image Editor", "[Scopes]"],
		["act:open_asset_browser", "Asset Browser", "[Catalog]"],
		["act:open_preferences", "Preferences", "[Add-ons]"],
		["act:open_viewport_popovers", "Popovers", "[Snap/Ov]"],
		["act:open_viewport_sidebar", "N-Sidebar", "[Item/Vw]"],
		["act:open_editor_inspector", "Inspector", "[F-Mod]"],
		["act:open_vse", "Sequencer VSE", "[Strips]"],
		["act:open_motion_track", "Clip / Track", "[Mask]"],
		["act:open_quick_favorites", "Favorites", "[Q]"],
		["act:repeat_last", "Repeat Last", "[Shift+R]"],
		["act:toggle_lock_object_modes", "Lock Modes", "[Edit]"],
		["act:arrange_cockpit", "Arrange Cockpit", "[Arc]"],
		["act:toggle_nodes_view", "3D Nodes", "[Graph]"],
		["act:toggle_blender_gui", "Show Blender", "[F7]"],
		["act:toggle_portal", "Blender Portal", "[Live]"],
		["page:settings", "Settings", "[Ergonomics]"],
	]
