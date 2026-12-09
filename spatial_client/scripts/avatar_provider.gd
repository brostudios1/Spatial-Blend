class_name AvatarProvider
extends RefCounted

## Modular avatar provider interface for SpatialBlend multiplayer presence.
## Default implementation instantiates lightweight procedural RemotePeerAvatar
## nodes; custom or modded avatar loaders can subclass AvatarProvider and pass an
## instance to PeerPresenceManager.set_avatar_provider().


func get_provider_id() -> String:
	return "spatialblend_lightweight"


func create_avatar(peer_id: String, peer_info: Dictionary = {}) -> RemotePeerAvatar:
	var avatar := RemotePeerAvatar.new()
	avatar.setup(peer_id, peer_info)
	return avatar
