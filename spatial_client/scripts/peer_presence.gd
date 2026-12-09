class_name PeerPresenceManager
extends Node3D

## Modular Multiplayer Collaborator Presence Manager.
## Spawns lightweight RemotePeerAvatar instances through an interchangeable
## AvatarProvider so external/custom avatar loaders can be plugged in later.
## Lives inside WorldRoot so peer coordinates stay anchored to the Blender scene
## even while a local VR user navigates at miniature or giant scale.

var _peers: Dictionary = {} # peer_id (String) -> RemotePeerAvatar
var _hidden_peers: Dictionary = {} # peer_id (String) -> true
var _avatar_provider: AvatarProvider = AvatarProvider.new()


func set_avatar_provider(provider: AvatarProvider) -> void:
	if provider != null:
		_avatar_provider = provider


func get_avatar_provider() -> AvatarProvider:
	return _avatar_provider


func upsert_peer_info(peer_info: Dictionary) -> void:
	var pid: String = str(peer_info.get("peer_id", ""))
	if pid.is_empty():
		return
	var role: String = str(peer_info.get("role", "client"))
	if role == "host":
		return

	var avatar: RemotePeerAvatar = _get_or_create_avatar(pid, peer_info)
	avatar.apply_peer_info(peer_info)


func update_presence(presence: Dictionary) -> void:
	var pid: String = str(presence.get("peer_id", ""))
	if pid.is_empty():
		return

	var avatar: RemotePeerAvatar = _get_or_create_avatar(pid, presence)
	avatar.apply_presence(presence)


func step_all(delta: float) -> void:
	for pid in _peers.keys():
		var avatar: RemotePeerAvatar = _peers[pid]
		if avatar != null:
			avatar.step_interpolation(delta)


func remove_peer(peer_id: String) -> void:
	_hidden_peers.erase(peer_id)
	if not _peers.has(peer_id):
		return
	var avatar: RemotePeerAvatar = _peers[peer_id]
	if is_instance_valid(avatar):
		avatar.queue_free()
	_peers.erase(peer_id)


func clear_all() -> void:
	_hidden_peers.clear()
	for pid in _peers.keys():
		var avatar: RemotePeerAvatar = _peers[pid]
		if is_instance_valid(avatar):
			avatar.queue_free()
	_peers.clear()


func set_peer_ui_hidden(peer_id: String, hidden: bool) -> void:
	if peer_id.is_empty():
		return
	if hidden:
		_hidden_peers[peer_id] = true
	else:
		_hidden_peers.erase(peer_id)
	if _peers.has(peer_id):
		var avatar: RemotePeerAvatar = _peers[peer_id]
		avatar.set_ui_hidden(hidden)


func is_peer_ui_hidden(peer_id: String) -> bool:
	return _hidden_peers.has(peer_id)


func get_peer_list() -> Array[Dictionary]:
	var out: Array[Dictionary] = []
	for pid in _peers.keys():
		var p: RemotePeerAvatar = _peers[pid]
		if p == null:
			continue
		out.append({
			"peer_id": p.peer_id,
			"name": p.display_name,
			"display_name": p.display_name,
			"is_host": p.is_host,
			"mode": p.mode,
			"avatar_scale": p.target_avatar_scale,
			"tool": p.tool_name,
			"color": "#" + p.color.to_html(false),
		})
	out.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		var a_host: bool = bool(a.get("is_host", false))
		var b_host: bool = bool(b.get("is_host", false))
		if a_host != b_host:
			return a_host
		var an: String = str(a.get("name", "")).to_lower()
		var bn: String = str(b.get("name", "")).to_lower()
		if an == bn:
			return str(a.get("peer_id", "")) < str(b.get("peer_id", ""))
		return an < bn
	)
	return out


func has_peer(peer_id: String) -> bool:
	return _peers.has(peer_id)


func get_peer_count() -> int:
	return _peers.size()


func get_peer_avatar(peer_id: String) -> RemotePeerAvatar:
	if _peers.has(peer_id):
		return _peers[peer_id] as RemotePeerAvatar
	return null


func get_peer_name(peer_id: String) -> String:
	if _peers.has(peer_id):
		var p: RemotePeerAvatar = _peers[peer_id]
		return p.display_name
	return "Peer"


func get_peer_camera_world_transform(peer_id: String) -> Transform3D:
	if _peers.has(peer_id):
		var p: RemotePeerAvatar = _peers[peer_id]
		return p.get_head_world_transform()
	return Transform3D.IDENTITY


func _get_or_create_avatar(peer_id: String, peer_info: Dictionary = {}) -> RemotePeerAvatar:
	if _peers.has(peer_id):
		return _peers[peer_id]
	var avatar: RemotePeerAvatar = _avatar_provider.create_avatar(peer_id, peer_info)
	add_child(avatar)
	avatar.set_ui_hidden(_hidden_peers.has(peer_id))
	_peers[peer_id] = avatar
	return avatar
