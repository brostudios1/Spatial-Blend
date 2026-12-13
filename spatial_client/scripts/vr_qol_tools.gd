class_name VRQoLTools
extends Node3D

## SpatialBlend First-Party VR Quality-of-Life Toolkit.
##
## Features:
##   - Viewpoint Bookmarks (View 1 / View 2 / 1:1 Scale Reset)
##   - 1:1 Scale & Level-Horizon haptic detents during two-hand world navigation
##   - Comfort Snap-Turn cycle (Off / 30 deg / 45 deg)
##   - Live Puppeteer Keyframing (Auto-Key + Play + Grab) & Looping GP3 Stroke Recording flags
##   - Turntable Visual Inspect Mode (smooth 360 preview without mutating Blender scene transforms)
##   - Lightweight collider-free 3D visual helpers:
##       * Translucent Mirror Plane Guide (X=0 plane + vertical symmetry axis)
##       * Projected Surface Brush Ring (conforms flush to sculpted/painted surface normal)
##       * Mid-Grab Axis Guide (subtle glowing X/Y/Z axis line during straight translation)
##   - Live Scene Budget formatter (`Objs • Verts • Tris`)

const SNAP_TURN_STEPS: Array[int] = [0, 30, 45]
const SCALE_DETENT_MIN: float = 0.96
const SCALE_DETENT_MAX: float = 1.04
const SCALE_DETENT_TARGET: float = 1.0
const HORIZON_DETENT_RAD: float = deg_to_rad(3.0)
const PUPPETEER_KEY_INTERVAL: float = 1.0 / 6.0

const AXIS_COLORS: Array[Color] = [
	Color(1.0, 0.30, 0.30, 0.85),
	Color(0.32, 0.98, 0.44, 0.85),
	Color(0.32, 0.62, 1.0, 0.85),
]

var snap_turn_deg: int = 0
var puppeteer_active: bool = false
var gp3_loop_record: bool = false
var turntable_active: bool = false
var turntable_speed_deg: float = 24.0
var mirror_plane_visible: bool = false

var _world_root: Node3D = null
var _viewpoints: Dictionary = {} # slot int -> {"world": Transform3D, "rig": Transform3D}
var _puppeteer_accum: float = 0.0
var _turntable_origin_y: float = 0.0
var _turntable_accum_deg: float = 0.0

var _mirror_root: Node3D = null
var _mirror_quad: MeshInstance3D = null
var _mirror_axis: MeshInstance3D = null
var _brush_ring: MeshInstance3D = null
var _axis_guide: MeshInstance3D = null


func setup(world_root: Node3D) -> void:
	_world_root = world_root


func _ready() -> void:
	_build_visual_helpers()
	set_process(true)


func _process(delta: float) -> void:
	if turntable_active and _world_root != null:
		tick_turntable(delta, _world_root)


# ---------------------------------------------------------------------------
# 1. Viewpoint Bookmarks (View 1 / View 2 / 1:1 Reset)
# ---------------------------------------------------------------------------

func save_viewpoint(slot: int, world_xf: Transform3D, rig_xf: Transform3D) -> void:
	if slot <= 0:
		return
	_viewpoints[slot] = {
		"world": world_xf,
		"rig": rig_xf,
	}


func get_viewpoint(slot: int) -> Dictionary:
	if _viewpoints.has(slot):
		return (_viewpoints[slot] as Dictionary).duplicate(true)
	return {}


func has_viewpoint(slot: int) -> bool:
	return _viewpoints.has(slot)


func get_reset_viewpoint() -> Dictionary:
	return {
		"world": Transform3D.IDENTITY,
		"rig": Transform3D.IDENTITY,
	}


# ---------------------------------------------------------------------------
# 2. 1:1 Scale & Level-Horizon Haptic Detents
# ---------------------------------------------------------------------------

func evaluate_scale_detent(prev_scale: float, cur_scale: float) -> Dictionary:
	var res: Dictionary = {"snapped": false, "scale": cur_scale, "haptic": false}
	if cur_scale >= SCALE_DETENT_MIN and cur_scale <= SCALE_DETENT_MAX:
		var crossed: bool = (prev_scale < SCALE_DETENT_MIN or prev_scale > SCALE_DETENT_MAX)
		res["snapped"] = true
		res["scale"] = SCALE_DETENT_TARGET
		res["haptic"] = crossed
	return res


func evaluate_horizon_detent(tilt_rad: float) -> Dictionary:
	var res: Dictionary = {"snapped": false, "tilt": tilt_rad, "haptic": false}
	if absf(tilt_rad) <= HORIZON_DETENT_RAD:
		res["snapped"] = true
		res["tilt"] = 0.0
		res["haptic"] = true
	return res


# ---------------------------------------------------------------------------
# 3. Comfort Snap-Turn (0 / 30 / 45 deg)
# ---------------------------------------------------------------------------

func cycle_snap_turn() -> int:
	var idx: int = SNAP_TURN_STEPS.find(snap_turn_deg)
	if idx < 0:
		snap_turn_deg = SNAP_TURN_STEPS[0]
		return snap_turn_deg
	snap_turn_deg = SNAP_TURN_STEPS[(idx + 1) % SNAP_TURN_STEPS.size()]
	return snap_turn_deg


# ---------------------------------------------------------------------------
# 4. Live Puppeteer Keyframing
# ---------------------------------------------------------------------------

func should_emit_puppeteer_key(delta: float, is_playing: bool, auto_key: bool) -> bool:
	if not puppeteer_active or not auto_key or not is_playing:
		_puppeteer_accum = 0.0
		return false
	_puppeteer_accum += delta
	if _puppeteer_accum >= PUPPETEER_KEY_INTERVAL:
		_puppeteer_accum = fmod(_puppeteer_accum, PUPPETEER_KEY_INTERVAL)
		return true
	return false


# ---------------------------------------------------------------------------
# 5. Turntable Visual Inspect Mode
# ---------------------------------------------------------------------------

func toggle_turntable(world_root: Node3D = null) -> bool:
	var wr: Node3D = world_root if world_root != null else _world_root
	if wr == null:
		return turntable_active
	if not turntable_active:
		_turntable_origin_y = wr.rotation.y
		_turntable_accum_deg = 0.0
		turntable_active = true
	else:
		turntable_active = false
		wr.rotation.y = _turntable_origin_y
		_turntable_accum_deg = 0.0
	return turntable_active


func tick_turntable(delta: float, world_root: Node3D) -> void:
	if not turntable_active or world_root == null:
		return
	_turntable_accum_deg += turntable_speed_deg * delta
	world_root.rotation.y = _turntable_origin_y + deg_to_rad(_turntable_accum_deg)


# ---------------------------------------------------------------------------
# 6. Collider-Free 3D Visual Helpers
# ---------------------------------------------------------------------------

func set_mirror_plane_visible(vis: bool, world_root: Node3D = null) -> void:
	mirror_plane_visible = vis
	if _mirror_root == null:
		return
	var wr: Node3D = world_root if world_root != null else _world_root
	if vis and wr != null:
		_mirror_root.global_transform = Transform3D(
			wr.global_transform.basis.orthonormalized(),
			wr.global_transform.origin + Vector3(0.0, 1.0, 0.0)
		)
	_mirror_root.visible = vis


func update_surface_brush_ring(
	visible_on: bool,
	hit_pos: Vector3,
	hit_normal: Vector3,
	radius: float,
	ring_color: Color = Color(0.28, 0.94, 1.0, 0.90)
) -> void:
	if _brush_ring == null:
		return
	_brush_ring.visible = visible_on
	if not visible_on:
		return
	var n: Vector3 = hit_normal.normalized()
	if n.is_zero_approx():
		n = Vector3.UP
	var ref: Vector3 = Vector3.RIGHT if absf(n.dot(Vector3.RIGHT)) < 0.9 else Vector3.FORWARD
	var right: Vector3 = ref.cross(n).normalized()
	var fwd: Vector3 = n.cross(right).normalized()
	_brush_ring.global_transform = Transform3D(Basis(right, n, fwd), hit_pos + n * 0.004)
	var r: float = maxf(0.008, radius)
	_brush_ring.scale = Vector3(r, 1.0, r)
	var mat: StandardMaterial3D = _brush_ring.material_override as StandardMaterial3D
	if mat != null:
		mat.albedo_color = ring_color
		mat.emission = ring_color


func update_axis_guide(visible_on: bool, origin: Vector3, axis_idx: int) -> void:
	if _axis_guide == null:
		return
	_axis_guide.visible = visible_on
	if not visible_on:
		return
	var idx: int = clampi(axis_idx, 0, 2)
	var dir: Vector3 = Vector3.RIGHT if idx == 0 else (Vector3.UP if idx == 1 else Vector3.BACK)
	var ref: Vector3 = Vector3.RIGHT if absf(dir.dot(Vector3.RIGHT)) < 0.9 else Vector3.FORWARD
	var right: Vector3 = ref.cross(dir).normalized()
	var fwd: Vector3 = dir.cross(right).normalized()
	_axis_guide.global_transform = Transform3D(Basis(right, dir, fwd), origin)
	var mat: StandardMaterial3D = _axis_guide.material_override as StandardMaterial3D
	if mat != null:
		var c: Color = AXIS_COLORS[idx]
		mat.albedo_color = c
		mat.emission = c


# ---------------------------------------------------------------------------
# 7. Live Scene Budget Formatter
# ---------------------------------------------------------------------------

func format_scene_budget(obj_count: int, vert_count: int, tri_count: int) -> String:
	return "%s obj • %s v • %s tri" % [
		_format_count(obj_count),
		_format_count(vert_count),
		_format_count(tri_count),
	]


func _format_count(n: int) -> String:
	var v: int = maxi(n, 0)
	if v < 1000:
		return str(v)
	var k: float = float(v) / 1000.0
	return ("%.1fk" % k) if k < 100.0 else ("%dk" % int(round(k)))


func _build_visual_helpers() -> void:
	# 1. Translucent Mirror Plane Guide (X=0 plane rotated into YZ)
	_mirror_root = Node3D.new()
	_mirror_root.name = "MirrorPlaneGuide"
	_mirror_root.visible = false
	add_child(_mirror_root)

	var quad := QuadMesh.new()
	quad.size = Vector2(2.6, 2.2)
	_mirror_quad = MeshInstance3D.new()
	_mirror_quad.name = "MirrorQuad"
	_mirror_quad.mesh = quad
	_mirror_quad.rotation = Vector3(0.0, PI * 0.5, 0.0)
	var qmat := StandardMaterial3D.new()
	qmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	qmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	qmat.cull_mode = BaseMaterial3D.CULL_DISABLED
	qmat.albedo_color = Color(0.28, 0.86, 1.0, 0.14)
	qmat.render_priority = 12
	_mirror_quad.material_override = qmat
	_mirror_root.add_child(_mirror_quad)

	var ax_cyl := CylinderMesh.new()
	ax_cyl.top_radius = 0.004
	ax_cyl.bottom_radius = 0.004
	ax_cyl.height = 2.2
	_mirror_axis = MeshInstance3D.new()
	_mirror_axis.name = "MirrorCenterLine"
	_mirror_axis.mesh = ax_cyl
	var amat := StandardMaterial3D.new()
	amat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	amat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	amat.albedo_color = Color(0.38, 0.96, 1.0, 0.72)
	amat.emission_enabled = true
	amat.emission = Color(0.38, 0.96, 1.0)
	amat.emission_energy_multiplier = 1.4
	_mirror_axis.material_override = amat
	_mirror_root.add_child(_mirror_axis)

	# 2. Projected Surface Brush Ring (unit radius torus scaled by brush radius)
	var torus := TorusMesh.new()
	torus.inner_radius = 0.92
	torus.outer_radius = 1.0
	torus.rings = 32
	torus.ring_segments = 12
	_brush_ring = MeshInstance3D.new()
	_brush_ring.name = "SurfaceBrushRing"
	_brush_ring.mesh = torus
	_brush_ring.visible = false
	var rmat := StandardMaterial3D.new()
	rmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	rmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	rmat.albedo_color = Color(0.28, 0.94, 1.0, 0.90)
	rmat.emission_enabled = true
	rmat.emission = Color(0.28, 0.94, 1.0)
	rmat.emission_energy_multiplier = 1.35
	rmat.no_depth_test = true
	rmat.render_priority = 64
	_brush_ring.material_override = rmat
	add_child(_brush_ring)

	# 3. Mid-Grab Axis Guide (crisp glowing axis beam)
	var gcyl := CylinderMesh.new()
	gcyl.top_radius = 0.007
	gcyl.bottom_radius = 0.007
	gcyl.height = 2.6
	_axis_guide = MeshInstance3D.new()
	_axis_guide.name = "MidGrabAxisGuide"
	_axis_guide.mesh = gcyl
	_axis_guide.visible = false
	var gmat := StandardMaterial3D.new()
	gmat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	gmat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	gmat.albedo_color = AXIS_COLORS[0]
	gmat.emission_enabled = true
	gmat.emission = AXIS_COLORS[0]
	gmat.emission_energy_multiplier = 1.5
	gmat.no_depth_test = true
	gmat.render_priority = 62
	_axis_guide.material_override = gmat
	add_child(_axis_guide)
