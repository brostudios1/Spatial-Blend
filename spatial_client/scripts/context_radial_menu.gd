class_name ContextRadialMenu
extends Node3D

## SpatialBlend v2 — Spring-Loaded Marking Menu (Hold-Flick-Release + Hold-Trigger Repeat).
##
## Features:
##   - Visual Mode (hold > FLICK_MAX_DURATION [0.15s]): spawns view-aligned 3D radial ring
##     at the controller pose and executes the highlighted wedge on release.
##   - Eyes-Free Flick Mode (duration <= 0.15s & displacement > RADIAL_DEADZONE_M [0.064m]):
##     resolves the directional 4- or 8-way compass slice immediately on release without
##     ever rendering the ring.
##   - Hold + Trigger Repeat: pulling Dominant Trigger while holding a wedge open executes
##     the slice immediately without closing the ring (ideal for Subdivide, Loop Cut, Step Frame).
##   - Strict 4- or 8-way compass layouts with consistent spatial opposites
##     (North = primary additive/extrude/create action, South = delete/destructive/reset action).

signal radial_action_triggered(action_id: String, from_flick: bool)
signal radial_slice_hovered(slice_idx: int)

const RADIAL_RING_RADIUS: float = 0.308
const RADIAL_DEADZONE_M: float = 0.095
const FLICK_MAX_DURATION: float = 0.15
const RADIAL_COLLISION_LAYER: int = 64
const HOVER_SCALE_FACTOR: float = 1.08

var _context_root: Node3D = null
var _context_ring_mesh: MeshInstance3D = null
var _context_spoke_mesh: MeshInstance3D = null
var _context_spoke_imm: ImmediateMesh = null
var _context_pointer_dot: MeshInstance3D = null
var _context_center_label: Label3D = null
var _context_mode_header: Label3D = null
var _context_slice_nodes: Array[Node3D] = []
var _context_slice_bgs: Array[MeshInstance3D] = []
var _context_slice_rims: Array[MeshInstance3D] = []
var _context_slice_areas: Array[Area3D] = []
var _context_icon_labels: Array[Label3D] = []
var _context_icon_sprites: Array[Sprite3D] = []
var _context_labels: Array[Label3D] = []
var _context_hotkey_labels: Array[Label3D] = []
var _context_slice_mats: Array[StandardMaterial3D] = []
var _context_slice_rim_mats: Array[StandardMaterial3D] = []
var _context_items: Array[Dictionary] = []
var _context_highlight_idx: int = -1
var _context_open_xform: Transform3D = Transform3D.IDENTITY
var _active_kind: String = "object"
var _blender_sel_type: String = "MESH"
var _edit_comp_mode: String = "vertex"


func _ready() -> void:
	name = "ContextRadialMenu"
	_build_radial_3d()


func set_context_metadata(sel_type: String, edit_comp: String) -> void:
	_blender_sel_type = sel_type.to_upper().strip_edges()
	_edit_comp_mode = edit_comp.to_lower().strip_edges()


func is_open() -> bool:
	return _context_root != null and _context_root.visible


func get_active_kind() -> String:
	return _active_kind


func get_active_items() -> Array[Dictionary]:
	return _context_items.duplicate()


func get_highlighted_index() -> int:
	return _context_highlight_idx


## Builds strict 4-way or 8-way compass slice lists for every SpatialBlend context.
## Index 0 is strictly North (12 o'clock) going clockwise; South (index n/2) is destructive/reset.
func get_items_for_context(target_kind: String) -> Array[Dictionary]:
	match target_kind.to_lower().strip_edges():
		"edit":
			if _edit_comp_mode == "edge":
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
			elif _edit_comp_mode == "face":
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
		"gp3_secondary", "gp3_primitives":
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


func _header_for_context(target_kind: String) -> String:
	match target_kind.to_lower().strip_edges():
		"edit":
			return "EDIT MODE • %s" % _edit_comp_mode.to_upper()
		"sculpt":
			return "SCULPT MODE • BRUSH"
		"paint", "texture_paint":
			return "TEXTURE PAINT • 3D UV"
		"weight_paint":
			return "WEIGHT PAINT • ARMATURE"
		"armature_edit":
			return "ARMATURE EDIT • BONES"
		"armature_pose", "pose":
			return "POSE MODE • ARMATURE"
		"animation", "bone":
			return "ANIMATION • TIMELINE"
		"nodes", "node":
			return "SHADER / GEO NODES"
		"orb_select":
			return "ORB SELECT MODE"
		"shading":
			return "VIEWPORT SHADING [Z]"
		"empty":
			return "SPACE RECOVERY & ADD"
		"object_secondary":
			return "OBJECT SECONDARY [SupTrig+A]"
		"edit_secondary":
			return "EDIT SECONDARY [SupTrig+A]"
		"sculpt_secondary":
			return "SCULPT MASK & FILTER"
		"weight_secondary":
			return "WEIGHT TOOLS & LOCKS"
		"pose_secondary":
			return "POSE IN-BETWEENS & IK"
		"gp3_secondary", "gp3_primitives":
			return "GP3 SHAPES & ANIMATION"
		"physics_quick":
			return "PHYSICS QUICK EFFECTS"
		"vertex_paint":
			return "VERTEX PAINT • COLORS"
		"curve_edit":
			return "CURVE / SURFACE EDIT"
		"curves_sculpt":
			return "HAIR CURVES SCULPT"
		"particle_edit":
			return "PARTICLE EDIT • COMB"
		"uv_editor":
			return "UV EDITOR • UNWRAP"
		"timeline_dopesheet":
			return "TIMELINE & KEYING SETS"
		"graph_editor":
			return "GRAPH EDITOR • F-CURVES"
		"nla_editor":
			return "NLA TRACKS & STRIPS"
		"image_editor":
			return "IMAGE EDITOR • SCOPES"
		"vse":
			return "VIDEO SEQUENCER (VSE)"
		"clip_track":
			return "MOVIE CLIP TRACKING"
		"clip_mask":
			return "MASKING • SPLINES"
		_:
			return "OBJECT MODE • %s" % _blender_sel_type


static func _compute_view_aligned_basis(anchor_xform: Transform3D, camera_pos: Vector3) -> Basis:
	if camera_pos != Vector3.ZERO and camera_pos.distance_to(anchor_xform.origin) > 0.05:
		var look_dir: Vector3 = (camera_pos - anchor_xform.origin).normalized()
		var z_axis: Vector3 = look_dir
		var up_ref: Vector3 = Vector3.UP if absf(z_axis.dot(Vector3.UP)) < 0.96 else Vector3.RIGHT
		var x_axis: Vector3 = up_ref.cross(z_axis).normalized()
		var y_axis: Vector3 = z_axis.cross(x_axis).normalized()
		return Basis(x_axis, y_axis, z_axis)
	return anchor_xform.basis.orthonormalized()


static func _resolve_compass_index(disp_2d: Vector2, slice_count: int) -> int:
	if slice_count <= 0 or disp_2d.length_squared() < 1e-8:
		return -1
	var angle: float = atan2(disp_2d.x, disp_2d.y)
	if angle < 0.0:
		angle += TAU
	var sector: float = TAU / float(slice_count)
	return int(floor((angle + sector * 0.5) / sector)) % slice_count


func open_radial(anchor_xform: Transform3D, target_kind: String = "object", camera_pos: Vector3 = Vector3.ZERO) -> void:
	if _context_root == null:
		return
	_active_kind = target_kind.to_lower().strip_edges()
	_context_items = get_items_for_context(_active_kind)
	if _context_mode_header != null:
		_context_mode_header.text = _header_for_context(_active_kind)

	var radial_basis: Basis = _compute_view_aligned_basis(anchor_xform, camera_pos)
	_context_open_xform = Transform3D(radial_basis, anchor_xform.origin)
	_context_root.global_transform = _context_open_xform
	_context_root.visible = true
	_context_highlight_idx = -1
	if _context_pointer_dot != null:
		_context_pointer_dot.position = Vector3(0.0, 0.0, 0.015)
	_redraw_spoke(Vector2.ZERO)
	_refresh_labels()


## Eyes-Free Flick Mode: resolves directional 4- or 8-way compass slice directly from
## hand displacement (or stick peak) without ever rendering or spawning the 3D radial ring!
func resolve_eyes_free_flick(
	open_xform: Transform3D,
	release_xform: Transform3D,
	target_kind: String,
	camera_pos: Vector3 = Vector3.ZERO,
	stick_peak: Vector2 = Vector2.ZERO
) -> String:
	var kind: String = target_kind.to_lower().strip_edges()
	var items: Array[Dictionary] = get_items_for_context(kind)
	if items.is_empty():
		return ""
	var radial_basis: Basis = _compute_view_aligned_basis(open_xform, camera_pos)
	var plane_xform := Transform3D(radial_basis, open_xform.origin)
	var local_rel: Vector3 = plane_xform.affine_inverse() * release_xform.origin
	var disp_2d := Vector2(local_rel.x, local_rel.y)
	var use_stick: bool = (disp_2d.length() <= RADIAL_DEADZONE_M) and (stick_peak.length() >= 0.45)
	if not use_stick and disp_2d.length() <= RADIAL_DEADZONE_M:
		return ""
	var dir_2d: Vector2 = Vector2(stick_peak.x, stick_peak.y) if use_stick else disp_2d
	var idx: int = _resolve_compass_index(dir_2d, items.size())
	if idx < 0 or idx >= items.size():
		return ""
	var act_id: String = str(items[idx].get("id", ""))
	if not act_id.is_empty():
		radial_action_triggered.emit(act_id, true)
	return act_id


func update_hand(cur_xform: Transform3D, stick: Vector2 = Vector2.ZERO) -> void:
	if not is_open() or _context_items.is_empty():
		return
	var local_rel: Vector3 = _context_open_xform.affine_inverse() * cur_xform.origin
	var aim_vec := Vector2(local_rel.x, local_rel.y)
	var disp_m: float = aim_vec.length()

	var fwd_in_plane: Vector3 = _context_open_xform.basis.inverse() * (-cur_xform.basis.z)
	var tilt_vec := Vector2(fwd_in_plane.x, fwd_in_plane.y)

	var active_vec: Vector2 = Vector2.ZERO
	var outside_deadzone: bool = false
	if disp_m > RADIAL_DEADZONE_M:
		active_vec = aim_vec
		outside_deadzone = true
	elif stick.length() >= 0.45:
		active_vec = Vector2(stick.x, stick.y) * RADIAL_RING_RADIUS
		outside_deadzone = true
	elif tilt_vec.length() > 0.36:
		active_vec = tilt_vec * RADIAL_RING_RADIUS
		outside_deadzone = true
	else:
		active_vec = aim_vec

	var clamped_ptr: Vector2 = active_vec.limit_length(RADIAL_RING_RADIUS)
	if _context_pointer_dot != null:
		_context_pointer_dot.position = Vector3(clamped_ptr.x, clamped_ptr.y, 0.015)

	var new_idx: int = -1
	if outside_deadzone:
		new_idx = _resolve_compass_index(active_vec, _context_items.size())

	_redraw_spoke(clamped_ptr if outside_deadzone else Vector2.ZERO)
	if new_idx != _context_highlight_idx:
		_context_highlight_idx = new_idx
		_refresh_labels()
		radial_slice_hovered.emit(_context_highlight_idx)


func hover_slice_by_index(idx: int) -> void:
	if not is_open() or _context_items.is_empty():
		return
	var clamped: int = idx if (idx >= 0 and idx < _context_items.size()) else -1
	if clamped == _context_highlight_idx:
		return
	_context_highlight_idx = clamped
	if clamped >= 0:
		var p2: Vector2 = _slice_pos_2d(clamped, _context_items.size())
		if _context_pointer_dot != null:
			_context_pointer_dot.position = Vector3(p2.x * 0.72, p2.y * 0.72, 0.015)
		_redraw_spoke(p2 * 0.72)
	else:
		if _context_pointer_dot != null:
			_context_pointer_dot.position = Vector3(0.0, 0.0, 0.015)
		_redraw_spoke(Vector2.ZERO)
	_refresh_labels()
	radial_slice_hovered.emit(_context_highlight_idx)


## Hold + Trigger Repeat: fires the currently highlighted slice immediately WITHOUT closing the ring!
func execute_hovered_slice_keep_open() -> String:
	if not is_open():
		return ""
	if _context_highlight_idx < 0 or _context_highlight_idx >= _context_items.size():
		return ""
	var act_id: String = str(_context_items[_context_highlight_idx].get("id", ""))
	if not act_id.is_empty():
		radial_action_triggered.emit(act_id, false)
	return act_id


func activate_hovered_slice() -> String:
	return close_radial(true)


func close_radial(execute: bool = true) -> String:
	if not is_open():
		return ""
	_context_root.visible = false
	_sync_colliders(false)
	var fired: String = ""
	if execute and _context_highlight_idx >= 0 and _context_highlight_idx < _context_items.size():
		fired = str(_context_items[_context_highlight_idx].get("id", ""))
		if not fired.is_empty():
			radial_action_triggered.emit(fired, false)
	_context_highlight_idx = -1
	return fired


func abort_radial() -> void:
	close_radial(false)


func _slice_pos_2d(idx: int, n: int) -> Vector2:
	var ang: float = (TAU * float(idx)) / float(maxi(1, n))
	return Vector2(sin(ang) * RADIAL_RING_RADIUS, cos(ang) * RADIAL_RING_RADIUS)


func _redraw_spoke(end_pt: Vector2) -> void:
	if _context_spoke_imm == null:
		return
	_context_spoke_imm.clear_surfaces()
	if end_pt.length() < 0.012:
		return
	_context_spoke_imm.surface_begin(Mesh.PRIMITIVE_LINES)
	_context_spoke_imm.surface_add_vertex(Vector3(0.0, 0.0, 0.014))
	_context_spoke_imm.surface_add_vertex(Vector3(end_pt.x, end_pt.y, 0.014))
	_context_spoke_imm.surface_end()


func _build_radial_3d() -> void:
	_context_root = Node3D.new()
	_context_root.name = "RadialRingRoot"
	_context_root.visible = false
	add_child(_context_root)

	# Translucent backdrop disc
	var disc := MeshInstance3D.new()
	var cyl := CylinderMesh.new()
	cyl.top_radius = RADIAL_RING_RADIUS + 0.085
	cyl.bottom_radius = RADIAL_RING_RADIUS + 0.085
	cyl.height = 0.002
	cyl.radial_segments = 36
	disc.mesh = cyl
	disc.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	var dmat := StandardMaterial3D.new()
	dmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dmat.albedo_color = Color(0.04, 0.06, 0.11, 0.78)
	dmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	dmat.no_depth_test = true
	dmat.render_priority = 110
	disc.material_override = dmat
	_context_root.add_child(disc)

	# Center deadzone ring (generous 0.095m cancel zone with clear hover glow feedback!)
	_context_ring_mesh = MeshInstance3D.new()
	var tm := TorusMesh.new()
	tm.inner_radius = RADIAL_DEADZONE_M - 0.004
	tm.outer_radius = RADIAL_DEADZONE_M + 0.004
	_context_ring_mesh.mesh = tm
	_context_ring_mesh.rotation_degrees = Vector3(90.0, 0.0, 0.0)
	var rmat := StandardMaterial3D.new()
	rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rmat.albedo_color = Color(0.36, 0.96, 0.78, 0.92)
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.no_depth_test = true
	rmat.render_priority = 114
	_context_ring_mesh.material_override = rmat
	_context_root.add_child(_context_ring_mesh)

	# Selector spoke line
	_context_spoke_imm = ImmediateMesh.new()
	_context_spoke_mesh = MeshInstance3D.new()
	_context_spoke_mesh.mesh = _context_spoke_imm
	var sp_mat := StandardMaterial3D.new()
	sp_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	sp_mat.albedo_color = Color(1.0, 0.86, 0.22, 0.98)
	sp_mat.no_depth_test = true
	sp_mat.render_priority = 120
	_context_spoke_mesh.material_override = sp_mat
	_context_root.add_child(_context_spoke_mesh)

	# Pointer cursor dot
	_context_pointer_dot = MeshInstance3D.new()
	var psph := SphereMesh.new()
	psph.radius = 0.011
	psph.height = 0.022
	_context_pointer_dot.mesh = psph
	var pmat := StandardMaterial3D.new()
	pmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	pmat.albedo_color = Color(1.0, 0.90, 0.25)
	pmat.no_depth_test = true
	pmat.render_priority = 125
	_context_pointer_dot.material_override = pmat
	_context_root.add_child(_context_pointer_dot)

	# Center status readout (fits cleanly inside deadzone torus ring)
	_context_center_label = Label3D.new()
	_context_center_label.pixel_size = 0.00056
	_context_center_label.font_size = 18
	_context_center_label.outline_size = 4
	_context_center_label.position = Vector3(0.0, 0.0, 0.018)
	_context_center_label.modulate = Color(0.84, 0.96, 1.0)
	_context_center_label.no_depth_test = true
	_context_center_label.render_priority = 126
	_context_root.add_child(_context_center_label)

	# Mode header pill above ring
	_context_mode_header = Label3D.new()
	_context_mode_header.text = "OBJECT MODE • MESH"
	_context_mode_header.pixel_size = 0.00090
	_context_mode_header.font_size = 24
	_context_mode_header.outline_size = 6
	_context_mode_header.position = Vector3(0.0, RADIAL_RING_RADIUS + 0.068, 0.018)
	_context_mode_header.modulate = Color(0.42, 0.94, 1.0)
	_context_mode_header.no_depth_test = true
	_context_mode_header.render_priority = 127
	_context_root.add_child(_context_mode_header)

	# 8 compass wedge pills (non-overlapping Area3D colliders, layer 64)
	for i in range(8):
		var snode := Node3D.new()
		snode.name = "RadialSlice_%d" % i
		snode.visible = false
		_context_root.add_child(snode)
		_context_slice_nodes.append(snode)

		var rim := MeshInstance3D.new()
		var rqm := QuadMesh.new()
		rqm.size = Vector2(0.196, 0.074)
		rim.mesh = rqm
		var r_mat := StandardMaterial3D.new()
		r_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		r_mat.albedo_color = Color(0.24, 0.42, 0.62, 0.82)
		r_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		r_mat.cull_mode = BaseMaterial3D.CULL_DISABLED
		r_mat.no_depth_test = true
		r_mat.render_priority = 115
		rim.material_override = r_mat
		snode.add_child(rim)
		_context_slice_rims.append(rim)
		_context_slice_rim_mats.append(r_mat)

		var pill := MeshInstance3D.new()
		var qm := QuadMesh.new()
		qm.size = Vector2(0.186, 0.064)
		pill.mesh = qm
		pill.position = Vector3(0.0, 0.0, 0.001)
		var smat := StandardMaterial3D.new()
		smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		smat.albedo_color = Color(0.07, 0.11, 0.19, 0.95)
		smat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		smat.cull_mode = BaseMaterial3D.CULL_DISABLED
		smat.no_depth_test = true
		smat.render_priority = 116
		pill.material_override = smat
		snode.add_child(pill)
		_context_slice_bgs.append(pill)
		_context_slice_mats.append(smat)

		var area := Area3D.new()
		area.name = "SliceHit_%d" % i
		area.collision_layer = 0
		area.collision_mask = 0
		area.set_meta(&"sb_radial_slice_idx", i)
		var cshape := CollisionShape3D.new()
		var box := BoxShape3D.new()
		box.size = Vector3(0.198, 0.076, 0.036)
		cshape.shape = box
		cshape.disabled = true
		area.add_child(cshape)
		snode.add_child(area)
		_context_slice_areas.append(area)

		var icon_lbl := Label3D.new()
		icon_lbl.pixel_size = 0.0010
		icon_lbl.font_size = 28
		icon_lbl.outline_size = 5
		icon_lbl.position = Vector3(-0.068, 0.002, 0.004)
		icon_lbl.no_depth_test = true
		icon_lbl.render_priority = 123
		snode.add_child(icon_lbl)
		_context_icon_labels.append(icon_lbl)

		var icon_spr := Sprite3D.new()
		icon_spr.name = "SliceBlenderIcon_%d" % i
		icon_spr.pixel_size = 0.00105
		icon_spr.position = Vector3(-0.068, 0.002, 0.005)
		icon_spr.no_depth_test = true
		icon_spr.render_priority = 124
		icon_spr.visible = false
		snode.add_child(icon_spr)
		_context_icon_sprites.append(icon_spr)

		var lbl := Label3D.new()
		lbl.pixel_size = 0.00086
		lbl.font_size = 22
		lbl.outline_size = 5
		lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
		lbl.position = Vector3(-0.042, 0.010, 0.004)
		lbl.no_depth_test = true
		lbl.render_priority = 123
		snode.add_child(lbl)
		_context_labels.append(lbl)

		var hk_lbl := Label3D.new()
		hk_lbl.pixel_size = 0.00074
		hk_lbl.font_size = 17
		hk_lbl.outline_size = 4
		hk_lbl.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
		hk_lbl.position = Vector3(-0.042, -0.015, 0.004)
		hk_lbl.modulate = Color(0.56, 0.84, 0.98)
		hk_lbl.no_depth_test = true
		hk_lbl.render_priority = 123
		snode.add_child(hk_lbl)
		_context_hotkey_labels.append(hk_lbl)


func _sync_colliders(active: bool) -> void:
	var n: int = mini(_context_items.size(), _context_slice_areas.size())
	for i in range(_context_slice_areas.size()):
		var a: Area3D = _context_slice_areas[i]
		var on: bool = active and (i < n)
		a.collision_layer = RADIAL_COLLISION_LAYER if on else 0
		a.monitorable = on
		a.monitoring = on
		for ch in a.get_children():
			if ch is CollisionShape3D:
				(ch as CollisionShape3D).disabled = not on


func _refresh_labels() -> void:
	var n: int = mini(_context_items.size(), _context_slice_nodes.size())
	var open_now: bool = is_open()
	_sync_colliders(open_now)

	if _context_center_label != null:
		if _context_highlight_idx >= 0 and _context_highlight_idx < n:
			var sel_item: Dictionary = _context_items[_context_highlight_idx]
			var sel_txt: String = str(sel_item.get("label", ""))
			var sel_hk: String = str(sel_item.get("hotkey", ""))
			_context_center_label.text = "%s\n[%s]\nTrig: Repeat" % [sel_txt, sel_hk] if not sel_hk.is_empty() else "%s\nTrig: Repeat" % sel_txt
			_context_center_label.modulate = Color(1.0, 0.90, 0.28)
		else:
			_context_center_label.text = "CANCEL\n(Release Here)"
			_context_center_label.modulate = Color(0.45, 0.98, 0.78)
	if _context_ring_mesh != null and _context_ring_mesh.material_override is StandardMaterial3D:
		var rmat_live: StandardMaterial3D = _context_ring_mesh.material_override as StandardMaterial3D
		if _context_highlight_idx < 0:
			rmat_live.albedo_color = Color(0.36, 0.98, 0.78, 0.98)
			_context_ring_mesh.scale = Vector3(1.04, 1.0, 1.04)
		else:
			rmat_live.albedo_color = Color(0.24, 0.62, 0.78, 0.45)
			_context_ring_mesh.scale = Vector3.ONE

	for i in range(_context_slice_nodes.size()):
		var snode: Node3D = _context_slice_nodes[i]
		if i >= n:
			snode.visible = false
			continue
		var p2: Vector2 = _slice_pos_2d(i, n)
		snode.position = Vector3(p2.x, p2.y, 0.010)
		snode.visible = true

		var item: Dictionary = _context_items[i]
		var act_id: String = str(item.get("id", ""))
		var is_del: bool = (act_id == "delete" or act_id == "delete_bone" or act_id == "delete_keyframe" or act_id == "remove_node" or act_id == "clear_selection")
		var accent: Color = item.get("color", Color(0.28, 0.90, 1.0)) as Color
		var hovered: bool = (i == _context_highlight_idx)

		var icon_lbl: Label3D = _context_icon_labels[i]
		var ico_name: String = _icon_for_slice(act_id)
		var ico_tex: Texture2D = BlenderIcons.get_icon(ico_name, 28) if not ico_name.is_empty() else null
		if i < _context_icon_sprites.size() and ico_tex != null:
			var ispr: Sprite3D = _context_icon_sprites[i]
			ispr.texture = ico_tex
			ispr.modulate = Color(0.04, 0.06, 0.10, 1.0) if hovered else accent
			ispr.visible = true
			icon_lbl.visible = false
		else:
			if i < _context_icon_sprites.size():
				_context_icon_sprites[i].visible = false
			icon_lbl.visible = true
			icon_lbl.text = str(item.get("icon", "•"))
			icon_lbl.modulate = Color(0.04, 0.06, 0.10) if hovered else accent

		var lbl: Label3D = _context_labels[i]
		lbl.text = str(item.get("label", ""))
		lbl.modulate = Color(0.04, 0.06, 0.10) if hovered else (Color(1.0, 0.74, 0.74) if is_del else Color(0.95, 0.98, 1.0))

		var hk_lbl: Label3D = _context_hotkey_labels[i]
		var hk_str: String = str(item.get("hotkey", ""))
		hk_lbl.text = "[%s]" % hk_str if not hk_str.is_empty() else ""
		hk_lbl.modulate = Color(0.08, 0.14, 0.22) if hovered else Color(0.58, 0.82, 0.96)

		var smat: StandardMaterial3D = _context_slice_mats[i]
		var rmat: StandardMaterial3D = _context_slice_rim_mats[i]
		if hovered:
			smat.albedo_color = Color(1.0, 0.36, 0.34, 0.99) if is_del else Color(0.28, 0.92, 1.0, 0.99)
			rmat.albedo_color = Color(1.0, 0.92, 0.32, 1.0)
			snode.scale = Vector3(HOVER_SCALE_FACTOR, HOVER_SCALE_FACTOR, HOVER_SCALE_FACTOR)
		else:
			smat.albedo_color = Color(0.22, 0.08, 0.10, 0.94) if is_del else Color(0.07, 0.11, 0.19, 0.94)
			rmat.albedo_color = Color(accent.r, accent.g, accent.b, 0.58)
			snode.scale = Vector3.ONE


func _icon_for_slice(slice_id: String) -> String:
	var sid: String = slice_id.to_lower().strip_edges()
	if sid in ["delete", "delete_bone", "delete_keyframe", "remove_node"]: return "trash"
	if sid == "clear_selection": return "x"
	if sid == "duplicate" or sid == "linked_duplicate" or sid == "duplicate_elements": return "duplicate"
	if sid == "mode:object": return "object_datamode"
	if sid == "mode:edit" or sid == "mode_edit": return "editmode_hlt"
	if sid == "mode:pose": return "pose_hlt"
	if sid.begins_with("sculpt_brush:"): return "sculptmode_hlt"
	if sid == "voxel_remesh": return "mod_remesh"
	if sid.begins_with("weight_"): return "wpaint_hlt"
	if sid.begins_with("paint_"): return "tpaint_hlt"
	if sid.begins_with("uv_"): return "uv"
	if sid in ["insert_keyframe", "cycle_interp", "play_pause", "step_frame_next", "step_frame_prev"]: return "time"
	if sid in ["copy_pose", "paste_pose", "paste_pose_mirror", "reset_pose"]: return "pose_hlt"
	if sid in ["extrude_bone", "add_bone", "subdivide_bone", "symmetrize_armature", "parent_bone_edit", "clear_bone_parent"]: return "bone_data"
	if sid.begins_with("node_") or sid in ["add_node_browser", "pack_nodes", "toggle_nodes_view"]: return "geometry_nodes"
	if sid == "shade:wireframe" or sid == "shade:solid_wire": return "shading_wire"
	if sid == "shade:solid": return "shading_solid"
	if sid == "shade:material": return "shading_texture"
	if sid == "shade:xray" or sid == "toggle_xray": return "xray"
	if sid == "add_cube": return "mesh_cube"
	if sid == "add_quad_sphere": return "mesh_uvsphere"
	if sid == "open_files": return "file_folder"
	if sid == "render_eevee": return "render_still"
	if sid == "frame_selected": return "view_camera"
	if sid == "snap_to_grid": return "snap_on"
	if sid == "open_network": return "outliner_collection"
	if sid in ["extrude", "inset", "bevel", "loop_cut", "subdivide", "merge_verts", "fill_face", "bridge_edge_loops", "select_edge_loop", "dissolve_elements", "flatten_elements"]:
		return "editmode_hlt"
	if sid in ["join_or_parent", "origin_to_geometry", "apply_transforms", "shade_toggle"]:
		return "object_datamode"
	return ""
