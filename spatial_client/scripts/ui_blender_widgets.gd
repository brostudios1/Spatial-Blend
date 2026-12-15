class_name UIBlenderWidgets
extends RefCounted

## SpatialBlend v2 — Blender 5.3 panel & modifier look-and-feel widget factory.
## Replicates Blender 5.3's Envelope Modifier panel: dark charcoal cards, segmented
## blue icon toggles, numeric drag-pills, blue FACTOR progress bars, enum dropdowns,
## pointer target pickers, keyframe decorators, and collapsible sub-panels.
##
## All builders are static and return plain Control nodes so callers can embed them
## in any spatial panel. Zero OS popups — every menu is an embedded VR-safe panel.

const COLOR_CARD: Color = Color("303030")
const COLOR_HEADER: Color = Color("3D3D3D")
const COLOR_ACCENT: Color = Color("4772B3")
const COLOR_PILL: Color = Color("545454")
const COLOR_TEXT: Color = Color("E5E5E5")
const COLOR_TEXT_DIM: Color = Color("A0A0A0")
const COLOR_BORDER: Color = Color("1A1A1A")
const COLOR_SLOT_HL: Color = Color("24FFC7")

const ROW_LABEL_RATIO: float = 0.40
const ROW_CONTROL_RATIO: float = 0.54
const ROW_KEY_RATIO: float = 0.06


# ---------------------------------------------------------------------------
# Inner: BlenderNumberSlider
# ---------------------------------------------------------------------------
class BlenderNumberSlider:
	extends Control

	signal value_changed(new_val: float, record_undo: bool)
	signal driver_expression_entered(expr: String)

	static var _scalar_clipboard: float = 0.0
	static var _scalar_clipboard_valid: bool = false
	var default_value: float = 0.0

	var value: float = 0.0
	var soft_min: float = 0.0
	var soft_max: float = 1.0
	var hard_min: float = -1.0e9
	var hard_max: float = 1.0e9
	var step: float = 0.01
	var is_int: bool = false
	var is_factor: bool = false
	var label_text: String = ""

	var _dragging: bool = false
	var _drag_accum: float = 0.0
	var _drag_start_val: float = 0.0
	var _hover_left: bool = false
	var _hover_right: bool = false
	var _editing: bool = false
	var _edit: LineEdit = null

	const PILL_H: float = 20.0
	const ARROW_W: float = 12.0


	func _init() -> void:
		custom_minimum_size = Vector2(96.0, PILL_H)
		mouse_filter = Control.MOUSE_FILTER_STOP
		focus_mode = Control.FOCUS_NONE
		clip_contents = true


	func configure(p: Dictionary) -> void:
		value = float(p.get("value", 0.0))
		default_value = float(p.get("default", value))
		soft_min = float(p.get("soft_min", 0.0))
		soft_max = float(p.get("soft_max", 1.0))
		hard_min = float(p.get("hard_min", -1.0e9))
		hard_max = float(p.get("hard_max", 1.0e9))
		step = float(p.get("step", 0.01))
		is_int = bool(p.get("is_int", false))
		var subtype: String = str(p.get("subtype", "")).to_upper()
		is_factor = bool(p.get("is_factor", false)) or subtype == "FACTOR" or subtype == "PERCENTAGE"
		label_text = str(p.get("label", ""))
		value = clampf(value, hard_min, hard_max)
		queue_redraw()


	func set_value_no_signal(v: float) -> void:
		value = clampf(v, hard_min, hard_max)
		queue_redraw()


	func _fmt(v: float) -> String:
		if is_int:
			return "%d" % int(round(v))
		return "%.3f" % v


	func _draw() -> void:
		var w: float = size.x
		var h: float = size.y
		var r: float = h * 0.5
		draw_rect(Rect2(Vector2.ZERO, size), COLOR_PILL, true)
		_draw_rounded(Rect2(Vector2.ZERO, size), r, COLOR_PILL)

		if is_factor:
			var span: float = soft_max - soft_min
			var t: float = 0.0
			if absf(span) > 0.000001:
				t = clampf((value - soft_min) / span, 0.0, 1.0)
			var fill_w: float = w * t
			if fill_w > 0.5:
				_draw_rounded(Rect2(Vector2.ZERO, Vector2(fill_w, h)), r, COLOR_ACCENT)
		else:
			if _hover_left:
				draw_rect(Rect2(Vector2.ZERO, Vector2(ARROW_W, h)), COLOR_ACCENT.darkened(0.15), true)
			if _hover_right:
				draw_rect(Rect2(Vector2(w - ARROW_W, 0.0), Vector2(ARROW_W, h)), COLOR_ACCENT.darkened(0.15), true)
			var ac: Color = COLOR_TEXT_DIM
			_draw_chevron(Vector2(ARROW_W * 0.5, h * 0.5), -1.0, ac)
			_draw_chevron(Vector2(w - ARROW_W * 0.5, h * 0.5), 1.0, ac)

		var font: Font = get_theme_default_font()
		if font != null:
			var fs: int = 11
			var txt: String = _fmt(value)
			var tw: float = font.get_string_size(txt, HORIZONTAL_ALIGNMENT_LEFT, -1.0, fs).x
			var pos := Vector2((w - tw) * 0.5, (h + float(fs) * 0.72) * 0.5)
			draw_string(font, pos, txt, HORIZONTAL_ALIGNMENT_LEFT, -1.0, fs, COLOR_TEXT)


	func _draw_rounded(rect: Rect2, radius: float, col: Color) -> void:
		var r: float = minf(radius, minf(rect.size.x, rect.size.y) * 0.5)
		if r <= 0.5:
			draw_rect(rect, col, true)
			return
		var body := Rect2(rect.position + Vector2(r, 0.0), Vector2(rect.size.x - r * 2.0, rect.size.y))
		draw_rect(body, col, true)
		var left := Rect2(rect.position + Vector2(0.0, r), Vector2(r, rect.size.y - r * 2.0))
		draw_rect(left, col, true)
		var right := Rect2(rect.position + Vector2(rect.size.x - r, r), Vector2(r, rect.size.y - r * 2.0))
		draw_rect(right, col, true)
		draw_circle(rect.position + Vector2(r, r), r, col)
		draw_circle(rect.position + Vector2(rect.size.x - r, r), r, col)
		draw_circle(rect.position + Vector2(r, rect.size.y - r), r, col)
		draw_circle(rect.position + Vector2(rect.size.x - r, rect.size.y - r), r, col)


	func _draw_chevron(center: Vector2, dir: float, col: Color) -> void:
		var s: float = 3.5
		var pts := PackedVector2Array([
			center + Vector2(-s * dir, -s),
			center + Vector2(s * dir, 0.0),
			center + Vector2(-s * dir, s),
		])
		draw_polyline(pts, col, 1.5, true)


	func _gui_input(event: InputEvent) -> void:
		if _editing:
			return
		if event is InputEventMouseButton:
			var mb := event as InputEventMouseButton
			if mb.button_index == MOUSE_BUTTON_LEFT:
				if mb.pressed:
					if mb.double_click:
						_begin_edit()
						accept_event()
						return
					if mb.position.x <= ARROW_W and not is_factor:
						_step(-1.0)
						accept_event()
						return
					if mb.position.x >= size.x - ARROW_W and not is_factor:
						_step(1.0)
						accept_event()
						return
					_dragging = true
					_drag_accum = 0.0
					_drag_start_val = value
					accept_event()
				else:
					if _dragging:
						_dragging = false
						value_changed.emit(value, true)
						accept_event()
			elif mb.button_index == MOUSE_BUTTON_RIGHT and mb.pressed:
				_begin_edit()
				accept_event()
		elif event is InputEventMouseMotion:
			var mm := event as InputEventMouseMotion
			if _dragging:
				var prec: float = 0.1 if mm.shift_pressed else 1.0
				_drag_accum += mm.relative.x * step * prec
				var nv: float = clampf(_drag_start_val + _drag_accum, hard_min, hard_max)
				if is_int:
					nv = float(int(round(nv)))
				if not is_equal_approx(nv, value):
					value = nv
					queue_redraw()
					value_changed.emit(value, false)
				accept_event()
			else:
				var hl: bool = mm.position.x <= ARROW_W and not is_factor
				var hr: bool = mm.position.x >= size.x - ARROW_W and not is_factor
				if hl != _hover_left or hr != _hover_right:
					_hover_left = hl
					_hover_right = hr
					queue_redraw()
		elif event is InputEventKey:
			var ke := event as InputEventKey
			if ke.pressed and not ke.echo:
				if (ke.ctrl_pressed or ke.meta_pressed) and ke.keycode == KEY_C:
					_scalar_clipboard = value
					_scalar_clipboard_valid = true
					accept_event()
				elif (ke.ctrl_pressed or ke.meta_pressed) and ke.keycode == KEY_V and _scalar_clipboard_valid:
					value = clampf(_scalar_clipboard, hard_min, hard_max)
					if is_int:
						value = float(int(round(value)))
					queue_redraw()
					value_changed.emit(value, true)
					accept_event()
				elif ke.keycode == KEY_BACKSPACE:
					value = clampf(default_value, hard_min, hard_max)
					queue_redraw()
					value_changed.emit(value, true)
					accept_event()
				elif ke.keycode == KEY_MINUS:
					value = clampf(-value, hard_min, hard_max)
					queue_redraw()
					value_changed.emit(value, true)
					accept_event()


	func _step(dir: float) -> void:
		var d: float = step if step > 0.0 else 0.01
		var nv: float = clampf(value + dir * d, hard_min, hard_max)
		if is_int:
			nv = float(int(round(nv)))
		if not is_equal_approx(nv, value):
			value = nv
			queue_redraw()
			value_changed.emit(value, true)


	func _begin_edit() -> void:
		if _editing:
			return
		_editing = true
		_edit = LineEdit.new()
		_edit.text = _fmt(value)
		_edit.alignment = HORIZONTAL_ALIGNMENT_CENTER
		_edit.add_theme_font_size_override(&"font_size", 11)
		_edit.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		_edit.text_submitted.connect(_on_edit_submit)
		_edit.focus_exited.connect(_on_edit_focus_exit)
		add_child(_edit)
		_edit.grab_focus()
		_edit.select_all()


	func _on_edit_submit(txt: String) -> void:
		_commit_edit(txt)


	func _on_edit_focus_exit() -> void:
		if _editing and _edit != null:
			_commit_edit(_edit.text)


	func _commit_edit(txt: String) -> void:
		if not _editing:
			return
		_editing = false
		var parsed: float = value
		var cleaned: String = txt.strip_edges()
		if cleaned.begins_with("#") and cleaned.length() > 1:
			var expr: String = cleaned.substr(1).strip_edges()
			if _edit != null:
				_edit.queue_free()
				_edit = null
			driver_expression_entered.emit(expr)
			queue_redraw()
			return
		if cleaned.is_valid_float():
			parsed = cleaned.to_float()
		elif cleaned.is_valid_int():
			parsed = float(cleaned.to_int())
		parsed = clampf(parsed, hard_min, hard_max)
		if is_int:
			parsed = float(int(round(parsed)))
		if _edit != null:
			_edit.queue_free()
			_edit = null
		if not is_equal_approx(parsed, value):
			value = parsed
			queue_redraw()
			value_changed.emit(value, true)
		else:
			queue_redraw()


# ---------------------------------------------------------------------------
# Inner: BlenderColorRampControl
# ---------------------------------------------------------------------------
class BlenderColorRampControl:
	extends Control

	signal ramp_changed(elements: Array)

	var elements: Array = []
	var _selected: int = 0
	var _dragging: bool = false
	var _swatch_rect: Rect2 = Rect2()

	const BAR_H: float = 22.0
	const HANDLE_W: float = 8.0


	func _init() -> void:
		custom_minimum_size = Vector2(160.0, 34.0)
		mouse_filter = Control.MOUSE_FILTER_STOP
		if elements.is_empty():
			elements = [
				{"pos": 0.0, "color": Color(0.0, 0.0, 0.0, 1.0)},
				{"pos": 1.0, "color": Color(1.0, 1.0, 1.0, 1.0)},
			]


	func set_elements(els: Array) -> void:
		elements = els.duplicate(true)
		if elements.is_empty():
			elements = [
				{"pos": 0.0, "color": Color(0.0, 0.0, 0.0, 1.0)},
				{"pos": 1.0, "color": Color(1.0, 1.0, 1.0, 1.0)},
			]
		_selected = clampi(_selected, 0, elements.size() - 1)
		queue_redraw()


	func _bar_rect() -> Rect2:
		return Rect2(Vector2(0.0, 0.0), Vector2(size.x, BAR_H))


	func _draw() -> void:
		var bar: Rect2 = _bar_rect()
		var steps: int = maxi(2, int(bar.size.x))
		for i in range(steps):
			var t: float = float(i) / float(steps - 1)
			var col: Color = _sample(t)
			draw_rect(Rect2(Vector2(bar.position.x + float(i), bar.position.y), Vector2(1.0, bar.size.y)), col, true)
		draw_rect(bar, COLOR_BORDER, false, 1.0)

		for idx in range(elements.size()):
			var el: Dictionary = elements[idx] as Dictionary
			var px: float = bar.position.x + clampf(float(el.get("pos", 0.0)), 0.0, 1.0) * bar.size.x
			var hcol: Color = COLOR_ACCENT if idx == _selected else COLOR_TEXT_DIM
			var hrect := Rect2(Vector2(px - HANDLE_W * 0.5, bar.size.y), Vector2(HANDLE_W, 10.0))
			draw_rect(hrect, hcol, true)
			draw_rect(hrect, COLOR_BORDER, false, 1.0)

		_swatch_rect = Rect2(Vector2(0.0, bar.size.y + 12.0), Vector2(28.0, 14.0))
		if _selected >= 0 and _selected < elements.size():
			var sel: Dictionary = elements[_selected] as Dictionary
			draw_rect(_swatch_rect, sel.get("color", Color.WHITE) as Color, true)
			draw_rect(_swatch_rect, COLOR_BORDER, false, 1.0)


	func _sample(t: float) -> Color:
		if elements.is_empty():
			return Color.BLACK
		var sorted: Array = elements.duplicate()
		sorted.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
			return float(a.get("pos", 0.0)) < float(b.get("pos", 0.0))
		)
		if t <= float(sorted[0].get("pos", 0.0)):
			return sorted[0].get("color", Color.BLACK) as Color
		var last: Dictionary = sorted[sorted.size() - 1] as Dictionary
		if t >= float(last.get("pos", 1.0)):
			return last.get("color", Color.WHITE) as Color
		for i in range(sorted.size() - 1):
			var a: Dictionary = sorted[i] as Dictionary
			var b: Dictionary = sorted[i + 1] as Dictionary
			var pa: float = float(a.get("pos", 0.0))
			var pb: float = float(b.get("pos", 1.0))
			if t >= pa and t <= pb:
				var span: float = pb - pa
				var f: float = 0.0 if absf(span) < 0.000001 else (t - pa) / span
				return (a.get("color", Color.BLACK) as Color).lerp(b.get("color", Color.WHITE) as Color, f)
		return Color.WHITE


	func _gui_input(event: InputEvent) -> void:
		if event is InputEventMouseButton:
			var mb := event as InputEventMouseButton
			if mb.button_index == MOUSE_BUTTON_LEFT:
				if mb.pressed:
					if _swatch_rect.has_point(mb.position):
						_open_color_picker()
						accept_event()
						return
					var hit: int = _hit_handle(mb.position)
					if hit >= 0:
						_selected = hit
						_dragging = true
						queue_redraw()
					accept_event()
				else:
					if _dragging:
						_dragging = false
						ramp_changed.emit(elements.duplicate(true))
						accept_event()
			elif mb.button_index == MOUSE_BUTTON_RIGHT and mb.pressed:
				var hit_r: int = _hit_handle(mb.position)
				if hit_r >= 0:
					_remove_stop(hit_r)
					accept_event()
				else:
					_add_stop(_pos_from_x(mb.position.x))
					accept_event()
		elif event is InputEventMouseMotion:
			var mm := event as InputEventMouseMotion
			if _dragging and _selected >= 0 and _selected < elements.size():
				var el: Dictionary = elements[_selected] as Dictionary
				el["pos"] = clampf(_pos_from_x(mm.position.x), 0.0, 1.0)
				elements[_selected] = el
				queue_redraw()
				accept_event()


	func _pos_from_x(x: float) -> float:
		var bar: Rect2 = _bar_rect()
		if bar.size.x <= 0.0:
			return 0.0
		return clampf((x - bar.position.x) / bar.size.x, 0.0, 1.0)


	func _hit_handle(p: Vector2) -> int:
		var bar: Rect2 = _bar_rect()
		if p.y < bar.size.y - 2.0 or p.y > bar.size.y + 12.0:
			return -1
		var best: int = -1
		var best_d: float = HANDLE_W
		for idx in range(elements.size()):
			var el: Dictionary = elements[idx] as Dictionary
			var px: float = bar.position.x + clampf(float(el.get("pos", 0.0)), 0.0, 1.0) * bar.size.x
			var d: float = absf(p.x - px)
			if d <= best_d:
				best_d = d
				best = idx
		return best


	func _add_stop(pos: float) -> void:
		var col: Color = _sample(pos)
		elements.append({"pos": clampf(pos, 0.0, 1.0), "color": col})
		_selected = elements.size() - 1
		queue_redraw()
		ramp_changed.emit(elements.duplicate(true))


	func _remove_stop(idx: int) -> void:
		if elements.size() <= 2:
			return
		if idx < 0 or idx >= elements.size():
			return
		elements.remove_at(idx)
		_selected = clampi(_selected, 0, elements.size() - 1)
		queue_redraw()
		ramp_changed.emit(elements.duplicate(true))


	func _open_color_picker() -> void:
		if _selected < 0 or _selected >= elements.size():
			return
		var el: Dictionary = elements[_selected] as Dictionary
		var cur: Color = el.get("color", Color.WHITE) as Color
		var pop := PopupPanel.new()
		pop.size = Vector2i(240, 300)
		var picker := ColorPicker.new()
		picker.color = cur
		picker.edit_alpha = true
		picker.color_changed.connect(func(c: Color) -> void:
			var e: Dictionary = elements[_selected] as Dictionary
			e["color"] = c
			elements[_selected] = e
			queue_redraw()
			ramp_changed.emit(elements.duplicate(true))
		)
		pop.add_child(picker)
		add_child(pop)
		pop.popup_centered()
		pop.popup_hide.connect(func() -> void:
			pop.queue_free()
		)


# ---------------------------------------------------------------------------
# Inner: BlenderCurveControl
# ---------------------------------------------------------------------------
class BlenderCurveControl:
	extends Control

	signal curve_changed(points: Array)

	var points: Array = []
	var _selected: int = -1
	var _dragging: bool = false

	const PAD: float = 6.0
	const PT_R: float = 4.0


	func _init() -> void:
		custom_minimum_size = Vector2(160.0, 90.0)
		mouse_filter = Control.MOUSE_FILTER_STOP
		if points.is_empty():
			points = [
				{"pos": Vector2(0.0, 0.0), "handle_l": Vector2(-0.15, 0.0), "handle_r": Vector2(0.15, 0.0)},
				{"pos": Vector2(1.0, 1.0), "handle_l": Vector2(-0.15, 0.0), "handle_r": Vector2(0.15, 0.0)},
			]


	func set_points(pts: Array) -> void:
		points = pts.duplicate(true)
		if points.is_empty():
			points = [
				{"pos": Vector2(0.0, 0.0), "handle_l": Vector2(-0.15, 0.0), "handle_r": Vector2(0.15, 0.0)},
				{"pos": Vector2(1.0, 1.0), "handle_l": Vector2(-0.15, 0.0), "handle_r": Vector2(0.15, 0.0)},
			]
		_selected = -1
		queue_redraw()


	func _plot_rect() -> Rect2:
		return Rect2(Vector2(PAD, PAD), Vector2(maxf(1.0, size.x - PAD * 2.0), maxf(1.0, size.y - PAD * 2.0)))


	func _to_screen(p: Vector2) -> Vector2:
		var r: Rect2 = _plot_rect()
		return Vector2(r.position.x + p.x * r.size.x, r.position.y + (1.0 - p.y) * r.size.y)


	func _to_norm(s: Vector2) -> Vector2:
		var r: Rect2 = _plot_rect()
		return Vector2(
			clampf((s.x - r.position.x) / r.size.x, 0.0, 1.0),
			clampf(1.0 - (s.y - r.position.y) / r.size.y, 0.0, 1.0)
		)


	func _draw() -> void:
		var r: Rect2 = _plot_rect()
		draw_rect(r, Color(0.12, 0.12, 0.12, 1.0), true)
		draw_rect(r, COLOR_BORDER, false, 1.0)
		for i in range(1, 4):
			var gx: float = r.position.x + r.size.x * (float(i) / 4.0)
			var gy: float = r.position.y + r.size.y * (float(i) / 4.0)
			draw_line(Vector2(gx, r.position.y), Vector2(gx, r.position.y + r.size.y), Color(1, 1, 1, 0.06), 1.0)
			draw_line(Vector2(r.position.x, gy), Vector2(r.position.x + r.size.x, gy), Color(1, 1, 1, 0.06), 1.0)

		var sorted: Array = points.duplicate()
		sorted.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
			return (a.get("pos", Vector2.ZERO) as Vector2).x < (b.get("pos", Vector2.ZERO) as Vector2).x
		)
		if sorted.size() >= 2:
			var poly := PackedVector2Array()
			for i in range(sorted.size() - 1):
				var a: Dictionary = sorted[i] as Dictionary
				var b: Dictionary = sorted[i + 1] as Dictionary
				var pa: Vector2 = a.get("pos", Vector2.ZERO) as Vector2
				var pb: Vector2 = b.get("pos", Vector2.ZERO) as Vector2
				var ha: Vector2 = pa + (a.get("handle_r", Vector2.ZERO) as Vector2)
				var hb: Vector2 = pb + (b.get("handle_l", Vector2.ZERO) as Vector2)
				var seg: int = 12
				for s in range(seg + 1):
					var t: float = float(s) / float(seg)
					var p: Vector2 = _bezier(pa, ha, hb, pb, t)
					poly.append(_to_screen(p))
			if poly.size() >= 2:
				draw_polyline(poly, COLOR_ACCENT, 2.0, true)

		for idx in range(points.size()):
			var pt: Dictionary = points[idx] as Dictionary
			var sp: Vector2 = _to_screen(pt.get("pos", Vector2.ZERO) as Vector2)
			var col: Color = COLOR_SLOT_HL if idx == _selected else COLOR_TEXT
			draw_circle(sp, PT_R, col)
			draw_arc(sp, PT_R, 0.0, TAU, 12, COLOR_BORDER, 1.0, true)


	func _bezier(p0: Vector2, p1: Vector2, p2: Vector2, p3: Vector2, t: float) -> Vector2:
		var u: float = 1.0 - t
		return u * u * u * p0 + 3.0 * u * u * t * p1 + 3.0 * u * t * t * p2 + t * t * t * p3


	func _hit_point(s: Vector2) -> int:
		for idx in range(points.size()):
			var pt: Dictionary = points[idx] as Dictionary
			if _to_screen(pt.get("pos", Vector2.ZERO) as Vector2).distance_to(s) <= PT_R + 3.0:
				return idx
		return -1


	func _gui_input(event: InputEvent) -> void:
		if event is InputEventMouseButton:
			var mb := event as InputEventMouseButton
			if mb.button_index == MOUSE_BUTTON_LEFT:
				if mb.pressed:
					var hit: int = _hit_point(mb.position)
					if hit >= 0:
						_selected = hit
						_dragging = true
						queue_redraw()
					else:
						var np: Vector2 = _to_norm(mb.position)
						points.append({"pos": np, "handle_l": Vector2(-0.15, 0.0), "handle_r": Vector2(0.15, 0.0)})
						_selected = points.size() - 1
						_dragging = true
						queue_redraw()
						curve_changed.emit(points.duplicate(true))
					accept_event()
				else:
					if _dragging:
						_dragging = false
						curve_changed.emit(points.duplicate(true))
						accept_event()
			elif mb.button_index == MOUSE_BUTTON_RIGHT and mb.pressed:
				var hit_r: int = _hit_point(mb.position)
				if hit_r >= 0 and points.size() > 2:
					points.remove_at(hit_r)
					_selected = -1
					queue_redraw()
					curve_changed.emit(points.duplicate(true))
					accept_event()
		elif event is InputEventMouseMotion:
			var mm := event as InputEventMouseMotion
			if _dragging and _selected >= 0 and _selected < points.size():
				var pt: Dictionary = points[_selected] as Dictionary
				pt["pos"] = _to_norm(mm.position)
				points[_selected] = pt
				queue_redraw()
				accept_event()


# ---------------------------------------------------------------------------
# Static builders
# ---------------------------------------------------------------------------
static func build_stack_card(card_data: Dictionary, callbacks: Dictionary, scene_targets: Array = []) -> PanelContainer:
	var card := PanelContainer.new()
	card.name = str(card_data.get("id", "card"))
	var sb := StyleBoxFlat.new()
	sb.bg_color = COLOR_CARD
	sb.border_color = COLOR_BORDER
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(3)
	sb.content_margin_left = 4.0
	sb.content_margin_right = 4.0
	sb.content_margin_top = 3.0
	sb.content_margin_bottom = 3.0
	card.add_theme_stylebox_override(&"panel", sb)

	var root := VBoxContainer.new()
	root.add_theme_constant_override(&"separation", 2)
	card.add_child(root)

	var header := HBoxContainer.new()
	header.add_theme_constant_override(&"separation", 4)
	root.add_child(header)

	var chevron := Button.new()
	chevron.text = "v"
	chevron.toggle_mode = true
	chevron.button_pressed = bool(card_data.get("open", true))
	chevron.custom_minimum_size = Vector2(18.0, 18.0)
	chevron.focus_mode = Control.FOCUS_NONE
	header.add_child(chevron)

	var icon := TextureRect.new()
	icon.custom_minimum_size = Vector2(16.0, 16.0)
	icon.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	var ico_name: String = str(card_data.get("icon", "modifier")).to_lower()
	icon.texture = BlenderIcons.get_icon(ico_name, 15)
	if icon.texture == null:
		icon.texture = BlenderIcons.get_icon("modifier", 15)
	header.add_child(icon)

	var name_edit := LineEdit.new()
	name_edit.text = str(card_data.get("name", "Modifier"))
	name_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	name_edit.add_theme_font_size_override(&"font_size", 12)
	header.add_child(name_edit)

	var toggles := HBoxContainer.new()
	toggles.add_theme_constant_override(&"separation", 1)
	header.add_child(toggles)
	var toggle_defs: Array = [
		{"key": "edit", "flag": "show_in_editmode", "icon": "editmode_hlt", "tip": "Display in Edit Mode"},
		{"key": "viewport", "flag": "show_viewport", "icon": "restrict_view_off", "tip": "Realtime Viewport"},
		{"key": "render", "flag": "show_render", "icon": "restrict_render_off", "tip": "Render"},
	]
	var toggle_buttons: Dictionary = {}
	for td in toggle_defs:
		var d: Dictionary = td as Dictionary
		var tb := Button.new()
		tb.text = ""
		tb.tooltip_text = str(d.get("tip", ""))
		tb.toggle_mode = true
		tb.button_pressed = bool(card_data.get(str(d.get("flag", "")), card_data.get(str(d.get("key", "")), true)))
		tb.focus_mode = Control.FOCUS_NONE
		tb.custom_minimum_size = Vector2(24.0, 22.0)
		BlenderIcons.apply_button_icon(tb, str(d.get("icon", "")), 13)
		var on_sb := StyleBoxFlat.new()
		on_sb.bg_color = COLOR_ACCENT
		on_sb.set_corner_radius_all(2)
		var off_sb := StyleBoxFlat.new()
		off_sb.bg_color = COLOR_PILL
		off_sb.set_corner_radius_all(2)
		tb.add_theme_stylebox_override(&"normal", off_sb)
		tb.add_theme_stylebox_override(&"hover", off_sb)
		tb.add_theme_stylebox_override(&"pressed", on_sb)
		tb.add_theme_stylebox_override(&"focus", on_sb)
		toggles.add_child(tb)
		toggle_buttons[str(d.get("key", ""))] = tb

	var action_btn := MenuButton.new()
	action_btn.text = "v"
	action_btn.flat = true
	action_btn.focus_mode = Control.FOCUS_NONE
	var pop := action_btn.get_popup()
	pop.add_item("Apply", 0)
	pop.add_item("Duplicate", 1)
	pop.add_item("Move Up", 2)
	pop.add_item("Move Down", 3)
	pop.add_item("Move to First", 4)
	pop.add_item("Move to Last", 5)
	pop.add_item("Pin to Last", 6)
	pop.add_item("Copy to Selected", 7)
	header.add_child(action_btn)

	var del_btn := Button.new()
	del_btn.text = "X"
	del_btn.flat = true
	del_btn.focus_mode = Control.FOCUS_NONE
	header.add_child(del_btn)

	var grip := Label.new()
	grip.text = "::::"
	grip.add_theme_color_override(&"font_color", COLOR_TEXT_DIM)
	header.add_child(grip)

	var body := VBoxContainer.new()
	body.add_theme_constant_override(&"separation", 2)
	body.visible = chevron.button_pressed
	root.add_child(body)

	var props_v: Variant = card_data.get("props", card_data.get("properties", []))
	var props: Array = props_v if props_v is Array else []
	var on_changed: Callable = callbacks.get("on_prop_changed", Callable())
	var on_key: Callable = callbacks.get("on_keyframe_toggle", callbacks.get("on_keyframe", Callable()))
	var on_slot: Callable = callbacks.get("on_slot_armed", Callable())
	for pd in props:
		if not (pd is Dictionary):
			continue
		var prop: Dictionary = pd as Dictionary
		var row: HBoxContainer = build_property_split_row(prop, on_changed, on_key, scene_targets, on_slot)
		body.add_child(row)

	var subs_v: Variant = card_data.get("subpanels", [])
	var subs: Array = subs_v if subs_v is Array else []
	for sd in subs:
		if not (sd is Dictionary):
			continue
		var sub: Dictionary = sd as Dictionary
		var built: Dictionary = build_collapsible_subpanel(str(sub.get("label", sub.get("title", "Panel"))), bool(sub.get("open", false)))
		var sub_root: VBoxContainer = built.get("root", null) as VBoxContainer
		var sub_body: VBoxContainer = built.get("body", sub_root) as VBoxContainer
		if sub_root != null:
			body.add_child(sub_root)
			var sub_props_v: Variant = sub.get("props", sub.get("properties", []))
			var sub_props: Array = sub_props_v if sub_props_v is Array else []
			for spd in sub_props:
				if not (spd is Dictionary):
					continue
				var sprop: Dictionary = spd as Dictionary
				var srow: HBoxContainer = build_property_split_row(sprop, on_changed, on_key, scene_targets, on_slot)
				sub_body.add_child(srow)

	chevron.toggled.connect(func(pressed: bool) -> void:
		body.visible = pressed
	)
	name_edit.text_submitted.connect(func(txt: String) -> void:
		var act_cb: Callable = callbacks.get("on_action", Callable())
		if act_cb.is_valid():
			act_cb.call("rename", txt)
	)
	var flag_key_map := {"edit": "show_in_editmode", "viewport": "show_viewport", "render": "show_render"}
	for key in toggle_buttons.keys():
		var tb2: Button = toggle_buttons[key] as Button
		var real_flag: String = str(flag_key_map.get(str(key), str(key)))
		tb2.toggled.connect(func(pressed: bool) -> void:
			var cb: Callable = callbacks.get("on_toggle_flag", callbacks.get("on_toggle", Callable()))
			if cb.is_valid():
				cb.call(real_flag, pressed)
		)
	var pop_actions := ["apply", "duplicate", "up", "down", "move_first", "move_last", "pin", "copy_selected"]
	pop.id_pressed.connect(func(id: int) -> void:
		var cb: Callable = callbacks.get("on_action", Callable())
		if cb.is_valid() and id >= 0 and id < pop_actions.size():
			cb.call(pop_actions[id], null)
	)
	del_btn.pressed.connect(func() -> void:
		var cb: Callable = callbacks.get("on_action", Callable())
		if cb.is_valid():
			cb.call("remove", null)
	)
	return card


static func build_property_split_row(prop_dict: Dictionary, on_changed: Callable, on_keyframe: Callable = Callable(), scene_targets: Array = [], on_slot_armed: Callable = Callable()) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.add_theme_constant_override(&"separation", 4)

	var label := Label.new()
	label.text = str(prop_dict.get("label", ""))
	label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	label.size_flags_stretch_ratio = ROW_LABEL_RATIO
	label.add_theme_font_size_override(&"font_size", 11)
	label.add_theme_color_override(&"font_color", COLOR_TEXT_DIM)
	row.add_child(label)

	var control_holder := Control.new()
	control_holder.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	control_holder.size_flags_stretch_ratio = ROW_CONTROL_RATIO
	control_holder.custom_minimum_size = Vector2(0.0, 20.0)
	row.add_child(control_holder)

	var ptype: String = str(prop_dict.get("kind", prop_dict.get("type", "FLOAT"))).to_upper()
	if ptype == "BOOLEAN":
		ptype = "BOOL"
	var prop_id: String = str(prop_dict.get("prop", prop_dict.get("id", prop_dict.get("name", ""))))
	var value: Variant = prop_dict.get("value", null)

	match ptype:
		"ENUM":
			var opt := OptionButton.new()
			opt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			opt.add_theme_font_size_override(&"font_size", 10)
			var raw_opts: Array = prop_dict.get("options", prop_dict.get("items", [])) as Array
			var opt_labels: Array = prop_dict.get("option_labels", []) as Array
			var sel_i: int = 0
			for i in range(raw_opts.size()):
				var oid_s: String = str(raw_opts[i])
				var olbl_s: String = str(opt_labels[i]) if i < opt_labels.size() else oid_s
				opt.add_item(olbl_s, i)
				if oid_s == str(value):
					sel_i = i
			if raw_opts.size() > 0:
				opt.select(sel_i)
			opt.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			opt.item_selected.connect(func(idx: int) -> void:
				if on_changed.is_valid() and idx >= 0 and idx < raw_opts.size():
					on_changed.call(prop_id, str(raw_opts[idx]), true)
			)
			control_holder.add_child(opt)
		"FLOAT", "INT":
			var slider := BlenderNumberSlider.new()
			var cfg: Dictionary = prop_dict.duplicate()
			cfg["is_int"] = ptype == "INT"
			slider.configure(cfg)
			slider.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			slider.value_changed.connect(func(v: float, record: bool) -> void:
				if on_changed.is_valid():
					on_changed.call(prop_id, v, record)
			)
			control_holder.add_child(slider)
		"BOOL":
			var cb := CheckBox.new()
			cb.button_pressed = bool(value)
			cb.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			cb.toggled.connect(func(pressed: bool) -> void:
				if on_changed.is_valid():
					on_changed.call(prop_id, pressed)
			)
			control_holder.add_child(cb)
		"STRING":
			var le := LineEdit.new()
			le.text = str(value)
			le.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			le.text_submitted.connect(func(txt: String) -> void:
				if on_changed.is_valid():
					on_changed.call(prop_id, txt)
			)
			control_holder.add_child(le)
		"COLOR":
			var col_btn := ColorRect.new()
			var init_col := Color.WHITE
			if value is Color:
				init_col = value as Color
			elif value is Array and (value as Array).size() >= 3:
				var ca: Array = value as Array
				init_col = Color(float(ca[0]), float(ca[1]), float(ca[2]), float(ca[3]) if ca.size() >= 4 else 1.0)
			col_btn.color = init_col
			col_btn.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			col_btn.mouse_filter = Control.MOUSE_FILTER_STOP
			col_btn.gui_input.connect(func(ev: InputEvent) -> void:
				if ev is InputEventMouseButton:
					var mb := ev as InputEventMouseButton
					if mb.button_index == MOUSE_BUTTON_LEFT and mb.pressed:
						var pop := PopupPanel.new()
						var picker := ColorPicker.new()
						picker.color = col_btn.color
						picker.edit_alpha = true
						picker.color_changed.connect(func(c: Color) -> void:
							col_btn.color = c
							if on_changed.is_valid():
								on_changed.call(prop_id, [c.r, c.g, c.b, c.a], true)
						)
						pop.add_child(picker)
						col_btn.add_child(pop)
						pop.popup_centered()
						pop.popup_hide.connect(func() -> void:
							pop.queue_free()
						)
			)
			control_holder.add_child(col_btn)
		"VECTOR", "VEC3":
			var vec_box := HBoxContainer.new()
			vec_box.add_theme_constant_override(&"separation", 2)
			vec_box.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			var comps: Array[float] = [0.0, 0.0, 0.0]
			if value is Vector3:
				var vv := value as Vector3
				comps = [vv.x, vv.y, vv.z]
			elif value is Array and (value as Array).size() >= 3:
				var va := value as Array
				comps = [float(va[0]), float(va[1]), float(va[2])]
			var axis_names := ["X", "Y", "Z"]
			var locks_v: Variant = prop_dict.get("locks", null)
			var has_locks: bool = locks_v is Array and (locks_v as Array).size() >= 3
			var lock_prop: String = str(prop_dict.get("lock_prop", ""))
			var cur_locks: Array = (locks_v as Array).duplicate() if has_locks else [false, false, false]
			for ci in range(3):
				var comp := BlenderNumberSlider.new()
				comp.configure({"value": comps[ci], "soft_min": -100.0, "soft_max": 100.0, "step": 0.05, "prefix": axis_names[ci] + " "})
				comp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				var idx_c: int = ci
				comp.value_changed.connect(func(nv: float, record: bool) -> void:
					comps[idx_c] = nv
					if on_changed.is_valid():
						on_changed.call(prop_id, [comps[0], comps[1], comps[2]], record)
				)
				vec_box.add_child(comp)
				if has_locks and not lock_prop.is_empty():
					var lb := Button.new()
					lb.toggle_mode = true
					lb.button_pressed = bool(cur_locks[ci])
					lb.text = "L" if lb.button_pressed else "U"
					lb.tooltip_text = "Lock %s" % axis_names[ci]
					lb.focus_mode = Control.FOCUS_NONE
					lb.custom_minimum_size = Vector2(18.0, 20.0)
					lb.add_theme_font_size_override(&"font_size", 9)
					lb.toggled.connect(func(p: bool) -> void:
						cur_locks[idx_c] = p
						lb.text = "L" if p else "U"
						if on_changed.is_valid():
							on_changed.call(lock_prop, cur_locks.duplicate(), true)
					)
					vec_box.add_child(lb)
			control_holder.add_child(vec_box)
		"ENUM_FLAG":
			var flow := HFlowContainer.new()
			flow.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			flow.add_theme_constant_override(&"h_separation", 2)
			flow.add_theme_constant_override(&"v_separation", 2)
			var raw_fopts: Array = prop_dict.get("options", []) as Array
			var opt_flabels: Array = prop_dict.get("option_labels", []) as Array
			var active_flags: Array = value as Array if value is Array else []
			var state_flags: Array = active_flags.duplicate()
			for i in range(mini(raw_fopts.size(), 9)):
				var fid: String = str(raw_fopts[i])
				var flbl: String = str(opt_flabels[i]) if i < opt_flabels.size() else fid
				var fb := Button.new()
				fb.text = flbl
				fb.toggle_mode = true
				fb.focus_mode = Control.FOCUS_NONE
				fb.button_pressed = state_flags.has(fid)
				fb.add_theme_font_size_override(&"font_size", 9)
				fb.custom_minimum_size = Vector2(0.0, 20.0)
				fb.toggled.connect(func(pressed: bool) -> void:
					if pressed and not state_flags.has(fid):
						state_flags.append(fid)
					elif not pressed:
						state_flags.erase(fid)
					if on_changed.is_valid():
						on_changed.call(prop_id, state_flags.duplicate(), true)
				)
				flow.add_child(fb)
			var rows_est: int = int(ceil(float(mini(raw_fopts.size(), 9)) / 3.0))
			control_holder.custom_minimum_size = Vector2(0.0, maxf(24.0, float(rows_est) * 26.0))
			control_holder.add_child(flow)
		"POINTER", "OBJECT":
			var ph := HBoxContainer.new()
			ph.add_theme_constant_override(&"separation", 2)
			ph.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			var oopt := OptionButton.new()
			var card_n: String = str(prop_dict.get("_card_name", ""))
			if not card_n.is_empty():
				oopt.name = "ModTargetOpt_%s_%s" % [card_n, prop_id]
			oopt.size_flags_horizontal = Control.SIZE_EXPAND_FILL
			oopt.add_theme_font_size_override(&"font_size", 10)
			var cur_obj: String = str(prop_dict.get("value", prop_dict.get("target_name", ""))).strip_edges()
			var choices: Array[String] = [""]
			oopt.add_item("(None)", 0)
			for sname in scene_targets:
				var ss: String = str(sname)
				if not ss.is_empty() and not (ss in choices):
					choices.append(ss)
					oopt.add_item(ss, choices.size() - 1)
			if not cur_obj.is_empty() and not (cur_obj in choices):
				choices.append(cur_obj)
				oopt.add_item(cur_obj, choices.size() - 1)
			var sel_o: int = choices.find(cur_obj)
			oopt.select(sel_o if sel_o >= 0 else 0)
			oopt.item_selected.connect(func(ii: int) -> void:
				if ii >= 0 and ii < choices.size() and on_changed.is_valid():
					on_changed.call(prop_id, choices[ii], true)
			)
			ph.add_child(oopt)
			var eye_btn := Button.new()
			eye_btn.custom_minimum_size = Vector2(22, 20)
			eye_btn.tooltip_text = "Arm Drag-to-Slot target binding"
			BlenderIcons.apply_button_icon(eye_btn, "eyedropper", 12)
			eye_btn.pressed.connect(func() -> void:
				if on_slot_armed.is_valid():
					on_slot_armed.call(prop_id)
			)
			ph.add_child(eye_btn)
			control_holder.add_child(ph)
		"COLOR_RAMP":
			var ramp := BlenderColorRampControl.new()
			ramp.set_elements(prop_dict.get("elements", []) as Array)
			ramp.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			ramp.ramp_changed.connect(func(els: Array) -> void:
				if on_changed.is_valid():
					on_changed.call(prop_id, els)
			)
			control_holder.add_child(ramp)
		"CURVE_MAPPING":
			var curve := BlenderCurveControl.new()
			curve.set_points(prop_dict.get("points", []) as Array)
			curve.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			curve.curve_changed.connect(func(pts: Array) -> void:
				if on_changed.is_valid():
					on_changed.call(prop_id, pts)
			)
			control_holder.add_child(curve)
		_:
			var fallback := Label.new()
			fallback.text = str(value)
			fallback.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
			control_holder.add_child(fallback)

	var key_btn := Button.new()
	key_btn.text = "◆" if bool(prop_dict.get("keyframed", false)) else "•"
	key_btn.flat = true
	key_btn.focus_mode = Control.FOCUS_NONE
	key_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	key_btn.size_flags_stretch_ratio = ROW_KEY_RATIO
	key_btn.add_theme_font_size_override(&"font_size", 11)
	key_btn.pressed.connect(func() -> void:
		if on_keyframe.is_valid():
			on_keyframe.call(prop_id)
	)
	row.add_child(key_btn)
	return row


static func build_collapsible_subpanel(title: String, default_open: bool = false) -> Dictionary:
	var root := VBoxContainer.new()
	root.add_theme_constant_override(&"separation", 2)

	var header := Button.new()
	header.text = ("> " if not default_open else "v ") + title
	header.alignment = HORIZONTAL_ALIGNMENT_LEFT
	header.toggle_mode = true
	header.button_pressed = default_open
	header.focus_mode = Control.FOCUS_NONE
	header.add_theme_font_size_override(&"font_size", 11)
	root.add_child(header)

	var content := VBoxContainer.new()
	content.add_theme_constant_override(&"separation", 2)
	content.visible = default_open
	root.add_child(content)

	header.toggled.connect(func(pressed: bool) -> void:
		content.visible = pressed
		header.text = ("v " if pressed else "> ") + title
	)
	return {"root": root, "content": content, "header": header}


static func build_categorized_search_menu(title: String, catalog_items: Array, on_selected: Callable, on_close: Callable = Callable()) -> PanelContainer:
	var panel := PanelContainer.new()
	var sb := StyleBoxFlat.new()
	sb.bg_color = COLOR_CARD
	sb.border_color = COLOR_BORDER
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(4)
	sb.content_margin_left = 6.0
	sb.content_margin_right = 6.0
	sb.content_margin_top = 6.0
	sb.content_margin_bottom = 6.0
	panel.add_theme_stylebox_override(&"panel", sb)

	var root := VBoxContainer.new()
	root.add_theme_constant_override(&"separation", 4)
	panel.add_child(root)

	var title_lbl := Label.new()
	title_lbl.text = title
	title_lbl.add_theme_font_size_override(&"font_size", 12)
	title_lbl.add_theme_color_override(&"font_color", COLOR_TEXT)
	root.add_child(title_lbl)

	var search := LineEdit.new()
	search.placeholder_text = "Search..."
	search.add_theme_font_size_override(&"font_size", 11)
	root.add_child(search)

	var scroll := ScrollContainer.new()
	scroll.custom_minimum_size = Vector2(280.0, 220.0)
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	root.add_child(scroll)

	var columns := HBoxContainer.new()
	columns.add_theme_constant_override(&"separation", 8)
	columns.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	scroll.add_child(columns)

	var categories: Dictionary = {}
	for item in catalog_items:
		var it: Dictionary = item as Dictionary
		var cat: String = str(it.get("category", "General"))
		if not categories.has(cat):
			categories[cat] = []
		(categories[cat] as Array).append(it)

	var cat_keys: Array = categories.keys()
	cat_keys.sort()
	for cat in cat_keys:
		var col := VBoxContainer.new()
		col.add_theme_constant_override(&"separation", 2)
		col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		var cat_lbl := Label.new()
		cat_lbl.text = str(cat)
		cat_lbl.add_theme_font_size_override(&"font_size", 10)
		cat_lbl.add_theme_color_override(&"font_color", COLOR_ACCENT)
		col.add_child(cat_lbl)
		var items: Array = categories[cat] as Array
		for itd in items:
			var it2: Dictionary = itd as Dictionary
			var btn := Button.new()
			btn.text = str(it2.get("name", ""))
			btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
			btn.flat = true
			btn.focus_mode = Control.FOCUS_NONE
			btn.add_theme_font_size_override(&"font_size", 11)
			btn.pressed.connect(func() -> void:
				if on_selected.is_valid():
					on_selected.call(it2)
			)
			col.add_child(btn)
		columns.add_child(col)

	search.text_changed.connect(func(txt: String) -> void:
		var q: String = txt.strip_edges().to_lower()
		for col in columns.get_children():
			var c: VBoxContainer = col as VBoxContainer
			if c == null:
				continue
			for child in c.get_children():
				if child is Button:
					var b: Button = child as Button
					b.visible = q.is_empty() or b.text.to_lower().contains(q)
	)

	var close_btn := Button.new()
	close_btn.text = "Close"
	close_btn.focus_mode = Control.FOCUS_NONE
	close_btn.pressed.connect(func() -> void:
		if on_close.is_valid():
			on_close.call()
	)
	root.add_child(close_btn)
	return panel


static func build_toggle_grid(toggles: Array, on_toggle: Callable, columns: int = 2) -> GridContainer:
	var grid := GridContainer.new()
	grid.columns = maxi(1, columns)
	grid.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	grid.add_theme_constant_override(&"h_separation", 4)
	grid.add_theme_constant_override(&"v_separation", 4)
	for tv in toggles:
		if not (tv is Dictionary):
			continue
		var td: Dictionary = tv as Dictionary
		var btn := Button.new()
		btn.text = str(td.get("label", td.get("id", "")))
		btn.toggle_mode = true
		btn.button_pressed = bool(td.get("active", false))
		btn.focus_mode = Control.FOCUS_NONE
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		btn.custom_minimum_size = Vector2(0.0, 26.0)
		btn.add_theme_font_size_override(&"font_size", 11)
		var ic: String = str(td.get("icon", ""))
		if not ic.is_empty():
			BlenderIcons.apply_button_icon(btn, ic, 13)
		var sb_off := StyleBoxFlat.new()
		sb_off.bg_color = COLOR_HEADER
		sb_off.border_color = COLOR_BORDER
		sb_off.set_border_width_all(1)
		sb_off.set_corner_radius_all(3)
		var sb_on := StyleBoxFlat.new()
		sb_on.bg_color = COLOR_ACCENT
		sb_on.border_color = COLOR_ACCENT.lightened(0.2)
		sb_on.set_border_width_all(1)
		sb_on.set_corner_radius_all(3)
		btn.add_theme_stylebox_override(&"normal", sb_off)
		btn.add_theme_stylebox_override(&"hover", sb_off)
		btn.add_theme_stylebox_override(&"pressed", sb_on)
		btn.pressed.connect(func() -> void:
			if on_toggle.is_valid():
				on_toggle.call(td)
		)
		grid.add_child(btn)
	return grid


static func build_panel_section(panel_data: Dictionary, on_prop_change: Callable, on_keyframe: Callable = Callable(), on_action: Callable = Callable()) -> PanelContainer:
	var card := PanelContainer.new()
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var sb := StyleBoxFlat.new()
	sb.bg_color = COLOR_CARD
	sb.border_color = COLOR_BORDER
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(4)
	sb.content_margin_left = 6.0
	sb.content_margin_right = 6.0
	sb.content_margin_top = 4.0
	sb.content_margin_bottom = 5.0
	card.add_theme_stylebox_override(&"panel", sb)

	var vbox := VBoxContainer.new()
	vbox.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	vbox.add_theme_constant_override(&"separation", 3)
	card.add_child(vbox)

	var label_txt: String = str(panel_data.get("label", panel_data.get("id", "Panel")))
	var is_open: bool = bool(panel_data.get("expanded", true))
	var icon_name: String = str(panel_data.get("icon", ""))
	var rna_path: String = str(panel_data.get("rna_path", ""))

	var hdr_btn := Button.new()
	hdr_btn.toggle_mode = true
	hdr_btn.button_pressed = is_open
	hdr_btn.flat = true
	hdr_btn.alignment = HORIZONTAL_ALIGNMENT_LEFT
	hdr_btn.focus_mode = Control.FOCUS_NONE
	hdr_btn.text = ("v  " if is_open else ">  ") + label_txt
	hdr_btn.add_theme_font_size_override(&"font_size", 11)
	hdr_btn.add_theme_color_override(&"font_color", COLOR_TEXT)
	if not icon_name.is_empty():
		BlenderIcons.apply_button_icon(hdr_btn, icon_name, 13)
	vbox.add_child(hdr_btn)

	var body := VBoxContainer.new()
	body.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	body.add_theme_constant_override(&"separation", 3)
	body.visible = is_open
	vbox.add_child(body)

	hdr_btn.toggled.connect(func(pressed: bool) -> void:
		body.visible = pressed
		hdr_btn.text = ("v  " if pressed else ">  ") + label_txt
	)

	var props_v: Variant = panel_data.get("props", [])
	if props_v is Array:
		for pv in (props_v as Array):
			if not (pv is Dictionary):
				continue
			var pd: Dictionary = pv as Dictionary
			var pid: String = str(pd.get("prop", pd.get("id", "")))
			var row := build_property_split_row(
				pd,
				func(p_id: String, val: Variant, rec: bool = true) -> void:
					if on_prop_change.is_valid():
						on_prop_change.call(rna_path, p_id, val, rec),
				func(p_id: String) -> void:
					if on_keyframe.is_valid():
						on_keyframe.call(rna_path, p_id)
			)
			body.add_child(row)

	var subs_v: Variant = panel_data.get("subpanels", [])
	if subs_v is Array:
		for sv in (subs_v as Array):
			if sv is Dictionary:
				body.add_child(build_panel_section(sv as Dictionary, on_prop_change, on_keyframe, on_action))

	var acts_v: Variant = panel_data.get("actions", [])
	if acts_v is Array and (acts_v as Array).size() > 0:
		var act_row := HFlowContainer.new()
		act_row.add_theme_constant_override(&"h_separation", 4)
		act_row.add_theme_constant_override(&"v_separation", 4)
		for av in (acts_v as Array):
			if not (av is Dictionary):
				continue
			var ad: Dictionary = av as Dictionary
			var ab := Button.new()
			ab.text = str(ad.get("label", "Action"))
			ab.focus_mode = Control.FOCUS_NONE
			ab.custom_minimum_size = Vector2(0.0, 24.0)
			ab.add_theme_font_size_override(&"font_size", 11)
			var aic: String = str(ad.get("icon", ""))
			if not aic.is_empty():
				BlenderIcons.apply_button_icon(ab, aic, 12)
			ab.pressed.connect(func() -> void:
				if on_action.is_valid():
					on_action.call(ad)
			)
			act_row.add_child(ab)
		body.add_child(act_row)

	return card


static func build_panel_tree(parent: Control, panels: Array, on_prop_change: Callable, on_keyframe: Callable = Callable(), on_action: Callable = Callable()) -> void:
	for pv in panels:
		if not (pv is Dictionary):
			continue
		var pd: Dictionary = pv as Dictionary
		var style: String = str(pd.get("card_style", "panel"))
		if style == "stack_card":
			var rna_path: String = str(pd.get("rna_path", ""))
			var card := build_stack_card(pd, {
				"on_prop_changed": func(p_id: String, val: Variant, rec: bool = true) -> void:
					if on_prop_change.is_valid():
						on_prop_change.call(rna_path, p_id, val, rec),
				"on_keyframe": func(p_id: String) -> void:
					if on_keyframe.is_valid():
						on_keyframe.call(rna_path, p_id),
				"on_action": func(act_name: String, _arg: Variant = null) -> void:
					if on_action.is_valid():
						on_action.call({"action": act_name, "panel": pd}),
			})
			parent.add_child(card)
			var acts_v: Variant = pd.get("actions", [])
			if acts_v is Array and (acts_v as Array).size() > 0:
				var arow := HFlowContainer.new()
				for av in (acts_v as Array):
					if av is Dictionary:
						var ad: Dictionary = av as Dictionary
						var ab := Button.new()
						ab.text = str(ad.get("label", "Action"))
						ab.focus_mode = Control.FOCUS_NONE
						ab.add_theme_font_size_override(&"font_size", 11)
						ab.pressed.connect(func() -> void:
							if on_action.is_valid():
								on_action.call(ad)
						)
						arow.add_child(ab)
				parent.add_child(arow)
		else:
			parent.add_child(build_panel_section(pd, on_prop_change, on_keyframe, on_action))
