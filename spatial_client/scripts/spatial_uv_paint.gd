class_name SpatialUVPaintController
extends Node3D

## SpatialBlend v2 — Phase 5.2 Zero-Latency 3D Spatial Texture Paint & Vertex Weight Paint.
##
## Strictly Router-Governed (ZERO direct Input.is_action_* or raw button polling!):
##   - Registers mode handlers (`texture_paint`, `weight_paint`) with `VRInputRouter`
##   - Consumes ONLY high-level semantic signals:
##       * `primary_stroke_started` / `primary_stroke_moved` / `primary_stroke_ended`
##       * `radial_puppet_changed` (Brush Strength, Hardness, Target Weight)
##       * `radius_adjusted` (live 3D surface-aligned brush ring cursor resize)
##       * `undo_requested` / `redo_requested` (stroke-level SBTX dirty-tile undo/redo!)
##       * `swatch_orb_picked` (instant color pickup from 3D Swatch Orb)
##   - Optimistic 90-120Hz local Image dab stamping + 25Hz batched WebSocket dabs
##   - Async worker `Thread` + `call_deferred` SBTX PNG/RAW texture decoding (zero dropped VR frames!)

signal command_requested(op: String, object_id: String, params: Dictionary)
signal texture_updated(object_id: String, texture: ImageTexture)
signal target_auto_selected(object_id: String)

const SBTX_HEADER_SIZE: int = 32
const SBTX_MAX_DIM: int = 8192
const SBTX_FLAG_FULL_TEXTURE: int = 0x01
const SBTX_FLAG_DIRTY_TILE: int = 0x02
const SBTX_ENC_RAW_RGBA8: int = 0
const SBTX_ENC_PNG: int = 1
const BATCH_INTERVAL_SEC: float = 0.04 # 25Hz throttled network sync

var _router: VRInputRouter = null
var _mesh_builder: SpatialMeshBuilder = null
var _world_root: Node3D = null

var active_mode: String = "" # "" | "texture_paint" | "weight_paint"
var target_object_id: String = "":
	set(value):
		var resolved: String = value
		if not value.is_empty() and _mesh_builder != null:
			if _mesh_builder.is_armature_object(value):
				var skinned: String = _mesh_builder.get_skinned_mesh_for_armature(value)
				if not skinned.is_empty():
					resolved = skinned
				elif active_mode == "weight_paint" and not target_object_id.is_empty() and not _mesh_builder.is_armature_object(target_object_id):
					return
				elif active_mode == "texture_paint":
					return
			elif not active_mode.is_empty():
				var otype: String = str(_mesh_builder.get_object_meta(value).get("obj_type", "")).to_upper()
				if not otype.is_empty() and otype != "MESH":
					if not target_object_id.is_empty():
						return
					resolved = ""
		target_object_id = resolved

# Texture Paint Brush State
var brush_color: Color = Color(0.96, 0.34, 0.18, 1.0)
var brush_radius_world: float = 0.25
var brush_radius_uv: float = 0.035
var brush_strength: float = 0.85
var brush_hardness: float = 0.65
var paint_blend_mode: String = "draw" # draw | soften | smear | erase | erase_alpha

# Weight Paint Brush State
var weight_group_name: String = ""
var weight_target_value: float = 1.0
var weight_mode: String = "MIX" # MIX | ADD | SUB | BLUR
var symmetry_axes: Array[String] = []

# Local Optimistic Texture Cache: object_id -> {image: Image, texture: ImageTexture, width: int, height: int}
var _local_textures: Dictionary = {}
var _hash_to_object: Dictionary = {} # int asset_hash -> String object_id
var _hash_hex_to_object: Dictionary = {} # 16-char lowercase hex asset_hash -> String object_id

# Batched stroke buffers
var _stroke_counter: int = 0
var _active_stroke_id: String = ""
var _pending_dabs: Array[Dictionary] = []
var _pending_weight_hits: Array[Array] = []
var _weight_stroke_active: bool = false
var _batch_accum: float = 0.0

# 3D Surface-Aligned Brush Ring Cursor
var _brush_ring: MeshInstance3D = null
var _brush_ring_mat: StandardMaterial3D = null

# Async SBTX Decode Worker Queue (zero main-thread stalls!)
var _decode_mutex: Mutex = Mutex.new()
var _decode_queue: Array[PackedByteArray] = []
var _decode_thread: Thread = null
var _decode_running: bool = false


func _ready() -> void:
	_build_brush_ring()


func _exit_tree() -> void:
	_decode_running = false
	if _decode_thread != null and _decode_thread.is_started():
		_decode_thread.wait_to_finish()


func setup(router: VRInputRouter, mesh_builder: SpatialMeshBuilder, world_root: Node3D) -> void:
	_router = router
	_mesh_builder = mesh_builder
	_world_root = world_root

	if _router != null:
		_router.register_mode_handler("texture_paint", self)
		_router.register_mode_handler("weight_paint", self)
		_router.primary_stroke_started.connect(_on_primary_stroke_started)
		_router.primary_stroke_moved.connect(_on_primary_stroke_moved)
		_router.primary_stroke_ended.connect(_on_primary_stroke_ended)
		_router.radial_puppet_changed.connect(_on_radial_puppet_changed)
		_router.radius_adjusted.connect(_on_radius_adjusted)
		_router.undo_requested.connect(_on_undo_requested)
		_router.redo_requested.connect(_on_redo_requested)
		_router.swatch_orb_picked.connect(_on_swatch_orb_picked)


func set_paint_mode(mode_name: String, object_id: String) -> void:
	var mode_changed: bool = (mode_name != active_mode)
	var obj_changed: bool = (object_id != target_object_id)
	if mode_changed or obj_changed or mode_name.is_empty():
		if not target_object_id.is_empty() and (_weight_stroke_active or not _pending_dabs.is_empty() or not _pending_weight_hits.is_empty()):
			_flush_pending_batches(true)
		_pending_dabs.clear()
		_pending_weight_hits.clear()
		_active_stroke_id = ""
		_batch_accum = 0.0
		_weight_stroke_active = false
		if mode_name.is_empty() or (not object_id.is_empty() and obj_changed):
			weight_group_name = ""
	active_mode = mode_name
	target_object_id = object_id
	if _router != null:
		_router.set_active_interaction_mode(mode_name if not mode_name.is_empty() else "object")
	if _brush_ring != null:
		_brush_ring.visible = not mode_name.is_empty()
		_update_ring_color()


func set_weight_group(gname: String) -> void:
	weight_group_name = gname
	if not target_object_id.is_empty():
		command_requested.emit("weight_set_active_group", target_object_id, {"group_name": gname})


func trigger_flood_fill() -> void:
	if target_object_id.is_empty():
		return
	_stroke_counter += 1
	var sid: String = "flood_%d" % _stroke_counter
	var entry: Dictionary = _ensure_local_canvas(target_object_id, 1024, 1024)
	var img: Image = entry["image"]
	img.fill(brush_color)
	(entry["texture"] as ImageTexture).update(img)
	texture_updated.emit(target_object_id, entry["texture"])
	command_requested.emit("paint_flood_fill", target_object_id, {
		"stroke_id": sid,
		"rgba": [brush_color.r, brush_color.g, brush_color.b, brush_color.a],
	})


func register_sbtx_meta(meta: Dictionary) -> void:
	var kind: String = str(meta.get("kind", ""))
	if kind != "texture":
		return
	var ahash: int = int(meta.get("asset_hash", 0))
	var hhex: String = str(meta.get("asset_hash_hex", "")).to_lower().strip_edges()
	var oid: String = str(meta.get("object_id", ""))
	if not oid.is_empty():
		if not hhex.is_empty():
			_hash_hex_to_object[hhex] = oid
		if ahash != 0:
			_hash_to_object[ahash] = oid


## Non-blocking SBTX texture ingestion (offloads PNG/RAW parsing onto worker Thread!).
func enqueue_sbtx_packet(packet: PackedByteArray) -> void:
	if packet.size() < SBTX_HEADER_SIZE:
		return
	var flags: int = packet.decode_u16(4)
	if (flags & (SBTX_FLAG_FULL_TEXTURE | SBTX_FLAG_DIRTY_TILE)) == 0:
		return
	_decode_mutex.lock()
	_decode_queue.append(packet)
	var should_start: bool = not _decode_running
	if should_start:
		_decode_running = true
	_decode_mutex.unlock()
	if should_start:
		if _decode_thread != null and _decode_thread.is_started():
			_decode_thread.wait_to_finish()
		_decode_thread = Thread.new()
		_decode_thread.start(_decode_worker_loop)


func _process(delta: float) -> void:
	if _pending_dabs.is_empty() and _pending_weight_hits.is_empty():
		return
	_batch_accum += delta
	if _batch_accum >= BATCH_INTERVAL_SEC:
		_batch_accum = 0.0
		_flush_pending_batches(false)


# ---------------------------------------------------------------------------
# Strict VRInputRouter Semantic Signal Handlers
# ---------------------------------------------------------------------------

func _on_primary_stroke_started(origin: Vector3, dir: Vector3, pressure: float, mode_name: String) -> void:
	if mode_name != active_mode:
		return
	if target_object_id.is_empty():
		if not _auto_bind_target_from_ray(origin, dir):
			return
	_stroke_counter += 1
	_active_stroke_id = "st_%d" % _stroke_counter
	_process_stroke_ray(origin, dir, pressure, mode_name)


func _on_primary_stroke_moved(origin: Vector3, dir: Vector3, pressure: float, mode_name: String) -> void:
	if mode_name != active_mode:
		return
	if target_object_id.is_empty():
		if not _auto_bind_target_from_ray(origin, dir):
			return
	_process_stroke_ray(origin, dir, pressure, mode_name)


func _auto_bind_target_from_ray(origin: Vector3, dir: Vector3) -> bool:
	if active_mode != "texture_paint":
		return false
	var hit: Dictionary = _raycast_target_mesh(origin, dir)
	if hit.is_empty():
		return false
	var col: Object = hit.get("collider", null)
	if col == null or not col.has_meta(&"sb_object_id"):
		return false
	var oid: String = str(col.get_meta(&"sb_object_id"))
	if oid.is_empty():
		return false
	target_object_id = oid
	_ensure_local_canvas(oid, 1024, 1024)
	target_auto_selected.emit(oid)
	return true


func _on_primary_stroke_ended(mode_name: String) -> void:
	if mode_name != active_mode:
		return
	_flush_pending_batches(true)


func _on_radial_puppet_changed(param_name: String, normalized_val: float, mode_name: String) -> void:
	if mode_name == "texture_paint":
		if param_name == "hardness":
			brush_hardness = clampf(normalized_val, 0.05, 0.98)
		else:
			brush_strength = clampf(normalized_val, 0.05, 1.0)
	elif mode_name == "weight_paint":
		if param_name == "strength":
			brush_strength = clampf(normalized_val, 0.05, 1.0)
		else:
			weight_target_value = clampf(normalized_val, 0.0, 1.0)
			_update_ring_color()


func _on_radius_adjusted(delta_r: float) -> void:
	if active_mode.is_empty():
		return
	brush_radius_world = clampf(brush_radius_world + delta_r * 0.6, 0.02, 1.2)
	brush_radius_uv = clampf(brush_radius_uv + delta_r * 0.12, 0.008, 0.22)
	if _brush_ring != null:
		var s: float = brush_radius_world * 2.0
		_brush_ring.scale = Vector3(s, s, s)


func _on_undo_requested() -> void:
	if active_mode == "texture_paint" and not target_object_id.is_empty():
		command_requested.emit("paint_undo", target_object_id, {})


func _on_redo_requested() -> void:
	if active_mode == "texture_paint" and not target_object_id.is_empty():
		command_requested.emit("paint_redo", target_object_id, {})


func _on_swatch_orb_picked(col: Color) -> void:
	brush_color = col
	_update_ring_color()


# ---------------------------------------------------------------------------
# Surface Raycast, Optimistic 90-120Hz Stamping & 25Hz Batch Flush
# ---------------------------------------------------------------------------

## Raycast strictly against `target_object_id`, passing through Armature bone handles or other occluding props.
func _raycast_target_mesh(origin: Vector3, dir: Vector3) -> Dictionary:
	var space_state: PhysicsDirectSpaceState3D = get_world_3d().direct_space_state
	var excluded: Array[RID] = []
	for _attempt in range(8):
		var q := PhysicsRayQueryParameters3D.create(origin, origin + dir * 8.0, 1)
		q.exclude = excluded
		var hit: Dictionary = space_state.intersect_ray(q)
		if hit.is_empty():
			return {}
		var col: Object = hit.get("collider", null)
		if col != null and col.has_meta(&"sb_object_id"):
			var hit_oid: String = str(col.get_meta(&"sb_object_id"))
			if target_object_id.is_empty() or hit_oid == target_object_id:
				return hit
		var rid_v: Variant = hit.get("rid", null)
		if rid_v is RID:
			excluded.append(rid_v as RID)
		else:
			break
	return {}


## Update surface-aligned 3D brush ring while hovering over the mesh BEFORE Trigger is pressed.
func update_hover_cursor(origin: Vector3, dir: Vector3) -> Dictionary:
	if active_mode.is_empty() or _mesh_builder == null:
		if _brush_ring != null:
			_brush_ring.visible = false
		return {}
	var hit: Dictionary = _raycast_target_mesh(origin, dir)
	if hit.is_empty():
		if _brush_ring != null:
			_brush_ring.visible = false
		return {}
	var hit_w: Vector3 = hit.get("position", Vector3.ZERO) as Vector3
	var norm_w: Vector3 = (hit.get("normal", Vector3.UP) as Vector3).normalized()
	_align_brush_ring(hit_w, norm_w)
	return hit


func _process_stroke_ray(origin: Vector3, dir: Vector3, pressure: float, mode_name: String) -> void:
	if _mesh_builder == null or _world_root == null:
		return
	var hit: Dictionary = _raycast_target_mesh(origin, dir)
	if hit.is_empty():
		return

	var hit_w: Vector3 = hit.get("position", Vector3.ZERO) as Vector3
	var norm_w: Vector3 = (hit.get("normal", Vector3.UP) as Vector3).normalized()
	_align_brush_ring(hit_w, norm_w)

	var eff_strength: float = clampf(brush_strength * (0.2 + 0.8 * pressure), 0.02, 1.0)

	if mode_name == "texture_paint":
		var uv_res: Dictionary = _mesh_builder.sample_uv_at_world_point(target_object_id, hit_w, norm_w)
		if uv_res.is_empty():
			var col_fb: Object = hit.get("collider", null)
			if col_fb != null and col_fb.has_meta(&"sb_object_id"):
				var fb_oid: String = str(col_fb.get_meta(&"sb_object_id"))
				if not fb_oid.is_empty() and fb_oid != target_object_id:
					target_object_id = fb_oid
					target_auto_selected.emit(fb_oid)
					uv_res = _mesh_builder.sample_uv_at_world_point(target_object_id, hit_w, norm_w)
			if uv_res.is_empty():
				return
		var uv: Vector2 = uv_res["uv"]
		# Zero-latency optimistic local dab stamp!
		_stamp_local_dab(target_object_id, uv, brush_radius_uv, brush_color, eff_strength, brush_hardness, paint_blend_mode)
		_pending_dabs.append({
			"u": uv.x,
			"v": uv.y,
			"radius_uv": brush_radius_uv,
			"rgba": [brush_color.r, brush_color.g, brush_color.b, brush_color.a],
			"strength": eff_strength,
			"hardness": brush_hardness,
			"blend_mode": paint_blend_mode,
		})
	elif mode_name == "weight_paint":
		var hit_root: Vector3 = _world_root.global_transform.affine_inverse() * hit_w
		_pending_weight_hits.append([hit_root.x, hit_root.y, hit_root.z])


func _flush_pending_batches(is_end: bool) -> void:
	if not _pending_dabs.is_empty() and not target_object_id.is_empty():
		var batch: Array[Dictionary] = _pending_dabs.duplicate()
		_pending_dabs.clear()
		command_requested.emit("paint_dabs", target_object_id, {
			"stroke_id": _active_stroke_id,
			"is_end": is_end,
			"dabs": batch,
		})
	if not _pending_weight_hits.is_empty() and not target_object_id.is_empty():
		var hits: Array[Array] = _pending_weight_hits.duplicate()
		_pending_weight_hits.clear()
		var wp_params: Dictionary = {
			"hits": hits,
			"radius": brush_radius_world,
			"weight": weight_target_value,
			"strength": brush_strength,
			"mode": weight_mode,
			"symmetry_axes": symmetry_axes,
			"record_undo": is_end,
		}
		if not weight_group_name.is_empty():
			wp_params["group_name"] = weight_group_name
		command_requested.emit("weight_paint_stroke", target_object_id, wp_params)
		_weight_stroke_active = not is_end
	elif is_end and _weight_stroke_active and not target_object_id.is_empty():
		var end_params: Dictionary = {
			"hits": [],
			"radius": brush_radius_world,
			"weight": weight_target_value,
			"strength": brush_strength,
			"mode": weight_mode,
			"symmetry_axes": symmetry_axes,
			"record_undo": true,
		}
		if not weight_group_name.is_empty():
			end_params["group_name"] = weight_group_name
		command_requested.emit("weight_paint_stroke", target_object_id, end_params)
		_weight_stroke_active = false


func _ensure_local_canvas(oid: String, w: int, h: int) -> Dictionary:
	if _local_textures.has(oid):
		return _local_textures[oid]
	var safe_w: int = clampi(w, 1, SBTX_MAX_DIM)
	var safe_h: int = clampi(h, 1, SBTX_MAX_DIM)
	var img: Image = Image.create(safe_w, safe_h, false, Image.FORMAT_RGBA8)
	img.fill(Color(0.78, 0.80, 0.84, 1.0))
	var tex: ImageTexture = ImageTexture.create_from_image(img)
	var rec: Dictionary = {"image": img, "texture": tex, "width": safe_w, "height": safe_h}
	_local_textures[oid] = rec
	if _mesh_builder != null:
		_mesh_builder.set_object_paint_texture(oid, tex)
	return rec


func _stamp_local_dab(
	oid: String,
	uv: Vector2,
	rad_uv: float,
	col: Color,
	strength: float,
	hardness: float,
	mode: String
) -> void:
	var rec: Dictionary = _ensure_local_canvas(oid, 1024, 1024)
	var img: Image = rec["image"]
	var w: int = img.get_width()
	var h: int = img.get_height()
	var cx: float = uv.x * float(w)
	var cy: float = uv.y * float(h)
	var rpx: float = maxf(2.0, rad_uv * float(maxi(w, h)))
	var x0: int = maxi(0, int(floor(cx - rpx)))
	var y0: int = maxi(0, int(floor(cy - rpx)))
	var x1: int = mini(w - 1, int(ceil(cx + rpx)))
	var y1: int = mini(h - 1, int(ceil(cy + rpx)))
	var denom: float = maxf(0.01, 1.0 - hardness)
	var norm_mode: String = mode.strip_edges().to_lower().replace("-", "_").replace(" ", "_")
	var is_erase_mode: bool = (norm_mode == "erase" or norm_mode == "erase_alpha" or norm_mode == "eraser")
	var is_soften_mode: bool = (norm_mode == "soften" or norm_mode == "blur")
	var avg_col := Color(0.0, 0.0, 0.0, 1.0)
	if is_soften_mode:
		var cnt: int = 0
		var sr: float = 0.0
		var sg: float = 0.0
		var sb: float = 0.0
		for py in range(y0, y1 + 1):
			for px in range(x0, x1 + 1):
				var pc: Color = img.get_pixel(px, py)
				sr += pc.r
				sg += pc.g
				sb += pc.b
				cnt += 1
		if cnt > 0:
			avg_col = Color(sr / float(cnt), sg / float(cnt), sb / float(cnt), 1.0)

	for py in range(y0, y1 + 1):
		var dy: float = float(py) + 0.5 - cy
		for px in range(x0, x1 + 1):
			var dx: float = float(px) + 0.5 - cx
			var dist: float = sqrt(dx * dx + dy * dy) / rpx
			if dist > 1.0:
				continue
			var t: float = clampf((1.0 - dist) / denom, 0.0, 1.0)
			var a: float = (t * t * (3.0 - 2.0 * t)) * strength
			var dst: Color = img.get_pixel(px, py)
			if is_erase_mode:
				dst.a = maxf(0.0, dst.a * (1.0 - a))
				img.set_pixel(px, py, dst)
			elif is_soften_mode:
				img.set_pixel(px, py, Color(
					lerpf(dst.r, avg_col.r, a),
					lerpf(dst.g, avg_col.g, a),
					lerpf(dst.b, avg_col.b, a),
					dst.a
				))
			else:
				img.set_pixel(px, py, dst.lerp(col, a))

	var tex: ImageTexture = rec["texture"]
	tex.update(img)
	texture_updated.emit(oid, tex)


# ---------------------------------------------------------------------------
# Async Worker Thread for SBTX Binary Decoding (Zero VR Frame Drops!)
# ---------------------------------------------------------------------------

func is_decoding() -> bool:
	_decode_mutex.lock()
	var busy: bool = _decode_running or (not _decode_queue.is_empty())
	_decode_mutex.unlock()
	return busy


## Bounds-validated synchronous SBTX decoder (immune to signed-64 overflow and OOM tiles).
static func decode_sbtx_packet(pkt: PackedByteArray) -> Dictionary:
	if pkt.size() < SBTX_HEADER_SIZE:
		return {"ok": false}
	var flags: int = pkt.decode_u16(4)
	var enc: int = pkt.decode_u16(6)
	var ahash: int = pkt.decode_u64(8)
	var ahash_hex: String = "%02x%02x%02x%02x%02x%02x%02x%02x" % [
		pkt[15], pkt[14], pkt[13], pkt[12], pkt[11], pkt[10], pkt[9], pkt[8]
	]
	var rx: int = pkt.decode_u32(16)
	var ry: int = pkt.decode_u32(20)
	var rw: int = pkt.decode_u32(24)
	var rh: int = pkt.decode_u32(28)
	if rx < 0 or ry < 0 or rx > SBTX_MAX_DIM or ry > SBTX_MAX_DIM:
		return {"ok": false}
	var payload: PackedByteArray = pkt.slice(SBTX_HEADER_SIZE)
	if payload.is_empty():
		return {"ok": false}

	var img: Image = null
	var out_w: int = rw
	var out_h: int = rh
	if enc == SBTX_ENC_PNG:
		var png_img := Image.new()
		if png_img.load_png_from_buffer(payload) != OK:
			return {"ok": false}
		if png_img.is_empty():
			return {"ok": false}
		out_w = png_img.get_width()
		out_h = png_img.get_height()
		if out_w <= 0 or out_h <= 0 or out_w > SBTX_MAX_DIM or out_h > SBTX_MAX_DIM:
			return {"ok": false}
		if (flags & SBTX_FLAG_DIRTY_TILE) != 0 and (rx + out_w > SBTX_MAX_DIM or ry + out_h > SBTX_MAX_DIM):
			return {"ok": false}
		if png_img.get_format() != Image.FORMAT_RGBA8:
			png_img.convert(Image.FORMAT_RGBA8)
		img = png_img
	elif enc == SBTX_ENC_RAW_RGBA8:
		# Enforce strict dimension & offset bounds BEFORE any multiplication to prevent 64-bit signed overflow!
		if rw <= 0 or rh <= 0 or rw > SBTX_MAX_DIM or rh > SBTX_MAX_DIM:
			return {"ok": false}
		if rx + rw > SBTX_MAX_DIM or ry + rh > SBTX_MAX_DIM:
			return {"ok": false}
		var expected_bytes: int = rw * rh * 4
		if expected_bytes <= 0 or payload.size() < expected_bytes:
			return {"ok": false}
		var raw_img: Image = Image.create_from_data(rw, rh, false, Image.FORMAT_RGBA8, payload.slice(0, expected_bytes))
		if raw_img == null or raw_img.is_empty() or raw_img.get_width() != rw or raw_img.get_height() != rh:
			return {"ok": false}
		img = raw_img
	else:
		return {"ok": false}

	if img == null or img.is_empty():
		return {"ok": false}
	return {
		"ok": true,
		"flags": flags,
		"ahash": ahash,
		"ahash_hex": ahash_hex,
		"rx": rx,
		"ry": ry,
		"rw": out_w,
		"rh": out_h,
		"image": img,
	}


func _decode_worker_loop() -> void:
	while true:
		_decode_mutex.lock()
		if _decode_queue.is_empty():
			_decode_running = false
			_decode_mutex.unlock()
			return
		var pkt: PackedByteArray = _decode_queue.pop_front()
		_decode_mutex.unlock()

		var res: Dictionary = decode_sbtx_packet(pkt)
		if bool(res.get("ok", false)):
			var img: Image = res.get("image", null) as Image
			if img != null and not img.is_empty():
				call_deferred(
					"_apply_decoded_sbtx_on_main",
					int(res["flags"]),
					int(res["ahash"]),
					str(res["ahash_hex"]),
					int(res["rx"]),
					int(res["ry"]),
					int(res["rw"]),
					int(res["rh"]),
					img
				)


func _apply_decoded_sbtx_on_main(flags: int, ahash: int, ahash_hex: String, rx: int, ry: int, rw: int, rh: int, tile_img: Image) -> void:
	if tile_img == null or tile_img.is_empty():
		return
	var tw: int = tile_img.get_width()
	var th: int = tile_img.get_height()
	if tw <= 0 or th <= 0 or tw > SBTX_MAX_DIM or th > SBTX_MAX_DIM:
		return
	var oid: String = str(_hash_hex_to_object.get(ahash_hex, ""))
	if oid.is_empty():
		oid = str(_hash_to_object.get(ahash, target_object_id))
	if oid.is_empty():
		return
	if (flags & SBTX_FLAG_FULL_TEXTURE) != 0:
		if _local_textures.has(oid):
			var rec_full: Dictionary = _local_textures[oid]
			var existing_img: Image = rec_full.get("image", null) as Image
			var existing_tex: ImageTexture = rec_full.get("texture", null) as ImageTexture
			if existing_img != null and existing_tex != null and existing_img.get_width() == tw and existing_img.get_height() == th:
				if tile_img.get_format() != existing_img.get_format():
					tile_img.convert(existing_img.get_format())
				existing_img.blit_rect(tile_img, Rect2i(0, 0, tw, th), Vector2i.ZERO)
				existing_tex.update(existing_img)
				if _mesh_builder != null:
					_mesh_builder.set_object_paint_texture(oid, existing_tex)
				texture_updated.emit(oid, existing_tex)
				return
		var tex: ImageTexture = ImageTexture.create_from_image(tile_img)
		if tex == null:
			return
		_local_textures[oid] = {"image": tile_img, "texture": tex, "width": tw, "height": th}
		if _mesh_builder != null:
			_mesh_builder.set_object_paint_texture(oid, tex)
		texture_updated.emit(oid, tex)
	elif (flags & SBTX_FLAG_DIRTY_TILE) != 0:
		if rx < 0 or ry < 0 or rw <= 0 or rh <= 0:
			return
		if rx > SBTX_MAX_DIM or ry > SBTX_MAX_DIM or rx + rw > SBTX_MAX_DIM or ry + rh > SBTX_MAX_DIM:
			return
		var req_w: int = clampi(maxi(1024, rx + rw), 1, SBTX_MAX_DIM)
		var req_h: int = clampi(maxi(1024, ry + rh), 1, SBTX_MAX_DIM)
		var rec: Dictionary = _ensure_local_canvas(oid, req_w, req_h)
		var full_img: Image = rec["image"]
		if full_img == null or full_img.is_empty():
			return
		if rx >= full_img.get_width() or ry >= full_img.get_height():
			return
		var copy_w: int = mini(mini(rw, tw), full_img.get_width() - rx)
		var copy_h: int = mini(mini(rh, th), full_img.get_height() - ry)
		if copy_w <= 0 or copy_h <= 0:
			return
		if tile_img.get_format() != full_img.get_format():
			tile_img.convert(full_img.get_format())
		full_img.blit_rect(tile_img, Rect2i(0, 0, copy_w, copy_h), Vector2i(rx, ry))
		var tex: ImageTexture = rec["texture"]
		tex.update(full_img)
		texture_updated.emit(oid, tex)


# ---------------------------------------------------------------------------
# 3D Surface-Aligned Brush Ring Cursor
# ---------------------------------------------------------------------------

func _build_brush_ring() -> void:
	_brush_ring = MeshInstance3D.new()
	_brush_ring.name = "SurfaceBrushRing"
	_brush_ring.top_level = true
	_brush_ring.visible = false
	var tm := TorusMesh.new()
	tm.inner_radius = 0.46
	tm.outer_radius = 0.50
	_brush_ring.mesh = tm
	_brush_ring_mat = StandardMaterial3D.new()
	_brush_ring_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	_brush_ring_mat.albedo_color = brush_color
	_brush_ring_mat.no_depth_test = true
	_brush_ring.material_override = _brush_ring_mat
	add_child(_brush_ring)


func _align_brush_ring(hit_world: Vector3, norm_world: Vector3) -> void:
	if _brush_ring == null:
		return
	_brush_ring.visible = true
	_brush_ring.global_position = hit_world + norm_world * 0.004
	var up_ref: Vector3 = Vector3.FORWARD if absf(norm_world.dot(Vector3.UP)) > 0.96 else Vector3.UP
	var b: Basis = Basis.looking_at(norm_world, up_ref) * Basis(Vector3.RIGHT, PI * 0.5)
	var d: float = brush_radius_world * 2.0
	_brush_ring.global_basis = b.scaled(Vector3(d, d, d))


func _update_ring_color() -> void:
	if _brush_ring_mat == null:
		return
	if active_mode == "weight_paint":
		_brush_ring_mat.albedo_color = Color(weight_target_value, 1.0 - absf(weight_target_value - 0.5) * 2.0, 1.0 - weight_target_value)
	else:
		_brush_ring_mat.albedo_color = brush_color
