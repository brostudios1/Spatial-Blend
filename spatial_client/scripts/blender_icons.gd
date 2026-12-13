class_name BlenderIcons
extends RefCounted

## Crisp cached loader for official Blender 5.3 SVG UI icons (`res://assets/blender_icons/`).
## Blender's `icons_svg/*.svg` files use a 100x coordinate grid (1000..1800 units), so we
## rasterize at supersampled 0.04x (~48-72px) and downscale with Lanczos to exact `size_px`
## so every button, tab, and TextureRect renders razor-sharp in VR, Desktop, and headless CI.

const ICON_DIR: String = "res://assets/blender_icons/"
static var _cache: Dictionary = {} # "name:size_px" -> ImageTexture


static func get_icon(icon_name: String, size_px: int = 16) -> Texture2D:
	var key_name: String = icon_name.strip_edges().to_lower()
	if key_name.is_empty():
		return null
	var px: int = clampi(size_px, 10, 64)
	var cache_key: String = "%s:%d" % [key_name, px]
	if _cache.has(cache_key):
		return _cache[cache_key] as Texture2D

	var path: String = ICON_DIR + key_name + ".svg"
	var img: Image = null
	if FileAccess.file_exists(path):
		var bytes: PackedByteArray = FileAccess.get_file_as_bytes(path)
		if not bytes.is_empty():
			var raw := Image.new()
			# Blender 5.3 SVGs are authored at 1000..1800 units -> 0.04x yields crisp ~56-72px supersample
			var err: int = raw.load_svg_from_buffer(bytes, 0.04)
			if err == OK and not raw.is_empty():
				img = raw

	if img == null and ResourceLoader.exists(path):
		var res_tex: Texture2D = load(path) as Texture2D
		if res_tex != null:
			var rimg: Image = res_tex.get_image()
			if rimg != null and not rimg.is_empty():
				img = rimg.duplicate()

	if img == null or img.is_empty():
		return null

	var w: int = img.get_width()
	var h: int = img.get_height()
	var max_dim: int = maxi(w, h)
	if max_dim > 0 and max_dim != px:
		var scale_r: float = float(px) / float(max_dim)
		var nw: int = maxi(1, int(round(float(w) * scale_r)))
		var nh: int = maxi(1, int(round(float(h) * scale_r)))
		img.resize(nw, nh, Image.INTERPOLATE_LANCZOS)

	# Center on a uniform px x px transparent canvas so TabContainer & Button rows align evenly
	if img.get_width() != px or img.get_height() != px:
		var canvas := Image.create(px, px, false, Image.FORMAT_RGBA8)
		canvas.fill(Color(0.0, 0.0, 0.0, 0.0))
		var ox: int = int((px - img.get_width()) / 2)
		var oy: int = int((px - img.get_height()) / 2)
		if img.get_format() != Image.FORMAT_RGBA8:
			img.convert(Image.FORMAT_RGBA8)
		canvas.blit_rect(img, Rect2i(Vector2i.ZERO, img.get_size()), Vector2i(ox, oy))
		img = canvas

	var tex: ImageTexture = ImageTexture.create_from_image(img)
	_cache[cache_key] = tex
	return tex


static func apply_button_icon(btn: Button, icon_name: String, size_px: int = 16) -> void:
	if btn == null:
		return
	var tex: Texture2D = get_icon(icon_name, size_px)
	if tex == null:
		return
	btn.icon = tex
	btn.expand_icon = false
	btn.add_theme_constant_override(&"icon_max_width", size_px)
	if btn.text.is_empty():
		btn.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
		if btn.custom_minimum_size.x < float(size_px + 10):
			btn.custom_minimum_size.x = float(size_px + 10)
		if btn.custom_minimum_size.y < float(size_px + 8):
			btn.custom_minimum_size.y = float(size_px + 8)


static func apply_tab_icon(tabs: TabContainer, tab_idx: int, icon_name: String, size_px: int = 15) -> void:
	if tabs == null or tab_idx < 0 or tab_idx >= tabs.get_tab_count():
		return
	var tex: Texture2D = get_icon(icon_name, size_px)
	if tex != null:
		tabs.set_tab_icon(tab_idx, tex)


static func make_icon_rect(icon_name: String, size_px: int = 15, tint: Color = Color(0.86, 0.94, 1.0, 0.95)) -> TextureRect:
	var tr := TextureRect.new()
	tr.texture = get_icon(icon_name, size_px)
	tr.custom_minimum_size = Vector2(size_px, size_px)
	tr.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	tr.modulate = tint
	return tr
