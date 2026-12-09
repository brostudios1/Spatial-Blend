class_name VoiceChatManager
extends Node

## Built-in low-latency binary voice chat over the SpatialBlend WebSocket relay.
## Captures microphone audio via a muted Godot AudioEffectCapture bus, gates silence
## with RMS voice-activity detection, streams 16 kHz mono PCM16 SBVA frames over
## TLS/WebSocket, and plays per-peer incoming streams with individual mute control.

signal voice_frame_ready(packet: PackedByteArray)
signal speaking_state_changed(peer_id: String, speaking: bool)

const SBVA_HEADER_SIZE: int = 12
const TARGET_SAMPLE_RATE: int = 16000
const PACKET_SAMPLES: int = 640 # 40 ms at 16 kHz (1280 bytes PCM16)
const VAD_RMS_THRESHOLD: float = 0.012
const VAD_HANGOVER_SEC: float = 0.28
const SPEAKING_TIMEOUT_SEC: float = 0.45
const MIC_BUS_NAME: String = "SBMicCapture"

var _self_muted: bool = true
var _self_speaking: bool = false
var _local_peer_id: String = ""
var _muted_peers: Dictionary = {} # peer_id -> true
var _peer_audio: Dictionary = {} # peer_id -> {player, playback, sample_rate, speaking, last_voice_sec}
var _mic_player: AudioStreamPlayer = null
var _mic_capture: AudioEffectCapture = null
var _mic_ready: bool = false
var _capture_accum: PackedFloat32Array = PackedFloat32Array()
var _vad_hangover_left: float = 0.0
var _elapsed_sec: float = 0.0


func _process(delta: float) -> void:
	_elapsed_sec += delta

	for pid in _peer_audio.keys():
		var entry: Dictionary = _peer_audio[pid]
		if bool(entry.get("speaking", false)):
			var age: float = _elapsed_sec - float(entry.get("last_voice_sec", 0.0))
			if age >= SPEAKING_TIMEOUT_SEC:
				entry["speaking"] = false
				speaking_state_changed.emit(str(pid), false)

	if _self_muted or (not _mic_ready) or _mic_capture == null:
		return

	var avail: int = _mic_capture.get_frames_available()
	if avail <= 0:
		return

	var buf: PackedVector2Array = _mic_capture.get_buffer(avail)
	if buf.is_empty():
		return

	var mix_rate: float = maxf(8000.0, float(AudioServer.get_mix_rate()))
	var resampled: PackedFloat32Array = _downsample_stereo_to_target(buf, mix_rate, float(TARGET_SAMPLE_RATE))
	if not resampled.is_empty():
		var old_len: int = _capture_accum.size()
		_capture_accum.resize(old_len + resampled.size())
		for i in range(resampled.size()):
			_capture_accum[old_len + i] = resampled[i]

	while _capture_accum.size() >= PACKET_SAMPLES:
		var chunk: PackedFloat32Array = _capture_accum.slice(0, PACKET_SAMPLES)
		_capture_accum = _capture_accum.slice(PACKET_SAMPLES)
		var chunk_dt: float = float(PACKET_SAMPLES) / float(TARGET_SAMPLE_RATE)
		var pkt: PackedByteArray = process_captured_samples(chunk, chunk_dt)
		if not pkt.is_empty():
			voice_frame_ready.emit(pkt)


func set_local_peer_id(peer_id: String) -> void:
	_local_peer_id = peer_id


func is_self_muted() -> bool:
	return _self_muted


func is_self_speaking() -> bool:
	return _self_speaking and (not _self_muted)


func set_self_muted(muted: bool) -> void:
	if _self_muted == muted:
		return
	_self_muted = muted
	if muted:
		_capture_accum = PackedFloat32Array()
		_vad_hangover_left = 0.0
		if _mic_capture != null:
			_mic_capture.clear_buffer()
		if _mic_player != null:
			_mic_player.stream_paused = true
		if _self_speaking:
			_self_speaking = false
			speaking_state_changed.emit(_local_peer_id, false)
	else:
		if _ensure_mic_capture() and _mic_player != null:
			_mic_player.stream_paused = false
			if not _mic_player.playing:
				_mic_player.play()


func set_peer_muted(peer_id: String, muted: bool) -> void:
	if peer_id.is_empty():
		return
	if muted:
		_muted_peers[peer_id] = true
		if _peer_audio.has(peer_id):
			var entry: Dictionary = _peer_audio[peer_id]
			if bool(entry.get("speaking", false)):
				entry["speaking"] = false
				speaking_state_changed.emit(peer_id, false)
	else:
		_muted_peers.erase(peer_id)


func is_peer_muted(peer_id: String) -> bool:
	return _muted_peers.has(peer_id)


func is_peer_speaking(peer_id: String) -> bool:
	if not _peer_audio.has(peer_id) or is_peer_muted(peer_id):
		return false
	return bool((_peer_audio[peer_id] as Dictionary).get("speaking", false))


func remove_peer(peer_id: String) -> void:
	_muted_peers.erase(peer_id)
	if not _peer_audio.has(peer_id):
		return
	var entry: Dictionary = _peer_audio[peer_id]
	var pl: AudioStreamPlayer = entry.get("player", null) as AudioStreamPlayer
	if pl != null and is_instance_valid(pl):
		pl.queue_free()
	_peer_audio.erase(peer_id)


func clear_all() -> void:
	for pid in _peer_audio.keys():
		var entry: Dictionary = _peer_audio[pid]
		var pl: AudioStreamPlayer = entry.get("player", null) as AudioStreamPlayer
		if pl != null and is_instance_valid(pl):
			pl.queue_free()
	_peer_audio.clear()
	_muted_peers.clear()


func process_captured_samples(mono_samples: PackedFloat32Array, delta: float) -> PackedByteArray:
	if _self_muted or mono_samples.is_empty():
		if _self_speaking:
			_self_speaking = false
			speaking_state_changed.emit(_local_peer_id, false)
		return PackedByteArray()

	var sum_sq: float = 0.0
	for s in mono_samples:
		sum_sq += s * s
	var rms: float = sqrt(sum_sq / float(mono_samples.size()))
	if rms >= VAD_RMS_THRESHOLD:
		_vad_hangover_left = VAD_HANGOVER_SEC
	else:
		_vad_hangover_left = maxf(0.0, _vad_hangover_left - maxf(0.0, delta))

	if _vad_hangover_left <= 0.0:
		if _self_speaking:
			_self_speaking = false
			speaking_state_changed.emit(_local_peer_id, false)
		return PackedByteArray()

	if not _self_speaking:
		_self_speaking = true
		speaking_state_changed.emit(_local_peer_id, true)
	return pack_voice_packet(_local_peer_id, mono_samples, TARGET_SAMPLE_RATE)


func receive_voice_packet(packet: PackedByteArray) -> bool:
	var parsed: Dictionary = unpack_voice_packet(packet)
	if not bool(parsed.get("ok", false)):
		return false
	var pid: String = str(parsed.get("peer_id", ""))
	if pid.is_empty() or (not _local_peer_id.is_empty() and pid == _local_peer_id):
		return false
	if is_peer_muted(pid):
		return false

	var sr: int = int(parsed.get("sample_rate", TARGET_SAMPLE_RATE))
	var samples: PackedFloat32Array = parsed.get("samples", PackedFloat32Array())
	if samples.is_empty():
		return false

	var entry: Dictionary = _ensure_peer_playback(pid, sr)
	var was_speaking: bool = bool(entry.get("speaking", false))
	entry["speaking"] = true
	entry["last_voice_sec"] = _elapsed_sec
	if not was_speaking:
		speaking_state_changed.emit(pid, true)

	var playback: AudioStreamGeneratorPlayback = entry.get("playback", null) as AudioStreamGeneratorPlayback
	if playback != null:
		var avail: int = playback.get_frames_available()
		var n: int = mini(avail, samples.size())
		if n > 0:
			var frames := PackedVector2Array()
			frames.resize(n)
			for i in range(n):
				var v: float = samples[i]
				var sv: float = clampf(v, -1.0, 1.0) if is_finite(v) else 0.0
				frames[i] = Vector2(sv, sv)
			playback.push_buffer(frames)
	return true


static func pack_voice_packet(
	peer_id: String,
	samples: PackedFloat32Array,
	sample_rate: int = TARGET_SAMPLE_RATE,
	flags: int = 0
) -> PackedByteArray:
	var pid_bytes: PackedByteArray = peer_id.to_utf8_buffer()
	var n_samples: int = samples.size()
	var out := PackedByteArray()
	out.resize(SBVA_HEADER_SIZE + pid_bytes.size() + n_samples * 2)
	# Magic "SBVA"
	out[0] = 0x53
	out[1] = 0x42
	out[2] = 0x56
	out[3] = 0x41
	out[4] = 1 # version
	out[5] = flags & 0xFF
	out.encode_u16(6, pid_bytes.size())
	out.encode_u32(8, sample_rate)
	for i in range(pid_bytes.size()):
		out[SBVA_HEADER_SIZE + i] = pid_bytes[i]
	var pcm_off: int = SBVA_HEADER_SIZE + pid_bytes.size()
	for i in range(n_samples):
		var s_in: float = samples[i]
		var s_fin: float = s_in if is_finite(s_in) else 0.0
		var q: int = clampi(int(round(clampf(s_fin, -1.0, 1.0) * 32767.0)), -32768, 32767)
		out.encode_s16(pcm_off + i * 2, q)
	return out


static func unpack_voice_packet(packet: PackedByteArray) -> Dictionary:
	if packet.size() < SBVA_HEADER_SIZE + 2:
		return {}
	if packet[0] != 0x53 or packet[1] != 0x42 or packet[2] != 0x56 or packet[3] != 0x41:
		return {}
	var ver: int = packet[4]
	var flags: int = packet[5]
	var pid_len: int = packet.decode_u16(6)
	var sr: int = packet.decode_u32(8)
	if ver != 1 or sr < 8000 or sr > 48000:
		return {}
	if packet.size() < SBVA_HEADER_SIZE + pid_len + 2:
		return {}
	var pcm_bytes: int = packet.size() - (SBVA_HEADER_SIZE + pid_len)
	if (pcm_bytes % 2) != 0:
		return {}
	var pid: String = packet.slice(SBVA_HEADER_SIZE, SBVA_HEADER_SIZE + pid_len).get_string_from_utf8()
	var n_samples: int = pcm_bytes / 2
	var samples := PackedFloat32Array()
	samples.resize(n_samples)
	var pcm_off: int = SBVA_HEADER_SIZE + pid_len
	for i in range(n_samples):
		samples[i] = clampf(float(packet.decode_s16(pcm_off + i * 2)) / 32767.0, -1.0, 1.0)
	return {
		"ok": true,
		"version": ver,
		"flags": flags,
		"peer_id": pid,
		"sample_rate": sr,
		"samples": samples,
	}


func _ensure_mic_capture() -> bool:
	if _mic_ready:
		return true
	if not _is_audio_io_active():
		return false

	var bus_idx: int = AudioServer.get_bus_index(MIC_BUS_NAME)
	if bus_idx == -1:
		AudioServer.add_bus()
		bus_idx = AudioServer.bus_count - 1
		AudioServer.set_bus_name(bus_idx, MIC_BUS_NAME)
	# Mute monitoring bus so local user does not hear their own microphone echoed.
	AudioServer.set_bus_mute(bus_idx, true)

	_mic_capture = null
	for i in range(AudioServer.get_bus_effect_count(bus_idx)):
		var fx: AudioEffect = AudioServer.get_bus_effect(bus_idx, i)
		if fx is AudioEffectCapture:
			_mic_capture = fx as AudioEffectCapture
			break
	if _mic_capture == null:
		_mic_capture = AudioEffectCapture.new()
		_mic_capture.buffer_length = 0.2
		AudioServer.add_bus_effect(bus_idx, _mic_capture)

	if _mic_player == null:
		_mic_player = AudioStreamPlayer.new()
		_mic_player.name = "VoiceMicInput"
		_mic_player.bus = MIC_BUS_NAME
		_mic_player.stream = AudioStreamMicrophone.new()
		add_child(_mic_player)
	_mic_player.play()
	_mic_ready = true
	return true


func _ensure_peer_playback(peer_id: String, sample_rate: int) -> Dictionary:
	if _peer_audio.has(peer_id):
		return _peer_audio[peer_id]
	var entry: Dictionary = {
		"player": null,
		"playback": null,
		"sample_rate": sample_rate,
		"speaking": false,
		"last_voice_sec": _elapsed_sec,
	}
	if _is_audio_io_active():
		var pl := AudioStreamPlayer.new()
		pl.name = "VoicePeer_" + peer_id.validate_node_name()
		var gen := AudioStreamGenerator.new()
		gen.mix_rate = float(sample_rate)
		gen.buffer_length = 0.25
		pl.stream = gen
		add_child(pl)
		pl.play()
		entry["player"] = pl
		entry["playback"] = pl.get_stream_playback() as AudioStreamGeneratorPlayback
	_peer_audio[peer_id] = entry
	return entry


func _is_audio_io_active() -> bool:
	return DisplayServer.get_name() != "headless" and AudioServer.get_driver_name() != "Dummy"


func _downsample_stereo_to_target(stereo: PackedVector2Array, src_rate: float, dst_rate: float) -> PackedFloat32Array:
	var n_src: int = stereo.size()
	if n_src <= 0:
		return PackedFloat32Array()
	if absf(src_rate - dst_rate) < 1.0:
		var direct := PackedFloat32Array()
		direct.resize(n_src)
		for i in range(n_src):
			direct[i] = 0.5 * (stereo[i].x + stereo[i].y)
		return direct

	var ratio: float = src_rate / dst_rate
	var n_dst: int = maxi(1, int(floor(float(n_src) / ratio)))
	var out := PackedFloat32Array()
	out.resize(n_dst)
	for i in range(n_dst):
		var src_f: float = float(i) * ratio
		var idx0: int = clampi(int(floor(src_f)), 0, n_src - 1)
		var idx1: int = clampi(idx0 + 1, 0, n_src - 1)
		var frac: float = src_f - float(idx0)
		var s0: float = 0.5 * (stereo[idx0].x + stereo[idx0].y)
		var s1: float = 0.5 * (stereo[idx1].x + stereo[idx1].y)
		out[i] = lerpf(s0, s1, frac)
	return out
