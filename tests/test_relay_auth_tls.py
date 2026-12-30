#!/usr/bin/env python3
"""End-to-end test for SpatialBlend Relay HMAC-SHA256 password authentication."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import queue
import socket
import struct
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "relay_server"))
sys.path.insert(0, str(ROOT / "blender_host"))

import relay  # noqa: E402
from host_worker import AsyncWebSocketClient, BlenderHostBridge  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


async def _run_auth_tests() -> None:
    port = _free_port()
    secret = "TestPass-9xK!2mQz"
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, password=secret)
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    try:
        # 1. Client with WRONG password must be rejected with auth_failed (not welcome)
        bad_client = AsyncWebSocketClient(url)
        await bad_client.connect()
        await bad_client.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "sec-room", "name": "BadGuest"})
        op1, raw1 = await bad_client.recv_message()
        assert op1 == relay.OP_TEXT
        msg1 = json.loads(raw1.decode("utf-8"))
        assert msg1.get("type") == "auth_required" and msg1.get("nonce"), f"Expected auth_required, got {msg1}"

        wrong_proof = hmac.new(b"wrong-password", f"{msg1['nonce']}:sec-room:client".encode("utf-8"), hashlib.sha256).hexdigest()
        await bad_client.send_json({"type": "auth", "proof": wrong_proof})
        op2, raw2 = await bad_client.recv_message()
        msg2 = json.loads(raw2.decode("utf-8"))
        assert msg2.get("type") == "error" and msg2.get("code") == "auth_failed", f"Expected auth_failed, got {msg2}"
        await bad_client.close()

        # 2. Host with VALID password must authenticate and receive welcome
        host_ws = AsyncWebSocketClient(url)
        await host_ws.connect()
        await host_ws.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "sec-room", "name": "SecHost"})
        _, r_h1 = await host_ws.recv_message()
        m_h1 = json.loads(r_h1.decode("utf-8"))
        assert m_h1.get("type") == "auth_required"
        host_proof = hmac.new(secret.encode("utf-8"), f"{m_h1['nonce']}:sec-room:host".encode("utf-8"), hashlib.sha256).hexdigest()
        await host_ws.send_json({"type": "auth", "proof": host_proof})
        _, r_h2 = await host_ws.recv_message()
        m_h2 = json.loads(r_h2.decode("utf-8"))
        assert m_h2.get("type") == "welcome" and m_h2.get("role") == "host", f"Host welcome failed: {m_h2}"

        # 3. Unauthenticated host MUST NOT displace the legitimate host!
        rogue_host = AsyncWebSocketClient(url)
        await rogue_host.connect()
        await rogue_host.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "sec-room", "name": "RogueHost"})
        _, r_rg1 = await rogue_host.recv_message()
        m_rg1 = json.loads(r_rg1.decode("utf-8"))
        assert m_rg1.get("type") == "auth_required"
        await rogue_host.send_json({"type": "auth", "proof": "0" * 64})
        _, r_rg2 = await rogue_host.recv_message()
        m_rg2 = json.loads(r_rg2.decode("utf-8"))
        assert m_rg2.get("code") == "auth_failed"
        await rogue_host.close()
        assert srv.rooms["sec-room"].host is not None and srv.rooms["sec-room"].host.name == "SecHost"

        # 4. Client with VALID password joins and sees host_connected=True
        good_client = AsyncWebSocketClient(url)
        await good_client.connect()
        await good_client.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "sec-room", "name": "GoodGuest"})
        _, r_c1 = await good_client.recv_message()
        m_c1 = json.loads(r_c1.decode("utf-8"))
        assert m_c1.get("type") == "auth_required"
        c_proof = hmac.new(secret.encode("utf-8"), f"{m_c1['nonce']}:sec-room:client".encode("utf-8"), hashlib.sha256).hexdigest()
        await good_client.send_json({"type": "auth", "proof": c_proof})
        _, r_c2 = await good_client.recv_message()
        m_c2 = json.loads(r_c2.decode("utf-8"))
        assert m_c2.get("type") == "welcome" and m_c2.get("host_connected") is True, f"Client welcome failed: {m_c2}"
        good_peer_id = m_c2["peer_id"]

        # 5. Second client joins for SBVA voice frame routing verification
        guest_two = AsyncWebSocketClient(url)
        await guest_two.connect()
        await guest_two.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "sec-room", "name": "GuestTwo"})
        _, r_g1 = await guest_two.recv_message()
        m_g1 = json.loads(r_g1.decode("utf-8"))
        g_proof = hmac.new(secret.encode("utf-8"), f"{m_g1['nonce']}:sec-room:client".encode("utf-8"), hashlib.sha256).hexdigest()
        await guest_two.send_json({"type": "auth", "proof": g_proof})
        _, r_g2 = await guest_two.recv_message()
        m_g2 = json.loads(r_g2.decode("utf-8"))
        assert m_g2.get("type") == "welcome"
        # Drain peer_joined notifications on good_client & host_ws before testing binary SBVA routing
        await good_client.recv_message()
        while True:
            try:
                drain_op, _ = await asyncio.wait_for(host_ws.recv_message(), timeout=0.05)
                assert drain_op == relay.OP_TEXT
            except asyncio.TimeoutError:
                break

        # Send SBVA voice frame from GoodGuest with spoofed peer_id -> relay rewrites to good_peer_id & routes to GuestTwo only
        pcm_payload = struct.pack("<4h", 1200, -1200, 600, -600)
        spoof_pid = b"spoofed-id"
        sbva_pkt = struct.pack("<4sBBHI", relay.SBVA_MAGIC, 1, 0, len(spoof_pid), 16000) + spoof_pid + pcm_payload
        await good_client.send_binary(sbva_pkt)

        op_v, raw_v = await guest_two.recv_message()
        assert op_v == relay.OP_BINARY and raw_v[:4] == relay.SBVA_MAGIC, f"Expected SBVA binary packet, got op={op_v}"
        ver_v, _flg_v, pid_len_v, sr_v = struct.unpack_from("<BBHI", raw_v, 4)
        assert ver_v == 1 and sr_v == 16000
        routed_pid = raw_v[12 : 12 + pid_len_v].decode("utf-8")
        routed_pcm = raw_v[12 + pid_len_v :]
        assert routed_pid == good_peer_id, f"Relay must stamp authoritative sender_id '{good_peer_id}', got '{routed_pid}'"
        assert routed_pcm == pcm_payload

        # Host must NEVER receive SBVA voice audio frames
        try:
            extra_op, extra_raw = await asyncio.wait_for(host_ws.recv_message(), timeout=0.15)
            raise AssertionError(f"Host unexpectedly received SBVA/extra message: op={extra_op} len={len(extra_raw)}")
        except asyncio.TimeoutError:
            pass

        # Non-SBVA binary frame from client must still be rejected with forbidden
        await good_client.send_binary(b"SBMS" + b"\x00" * 16)
        op_err, raw_err = await good_client.recv_message()
        assert op_err == relay.OP_TEXT
        err_msg = json.loads(raw_err.decode("utf-8"))
        assert err_msg.get("type") == "error" and err_msg.get("code") == "forbidden", f"Expected forbidden, got {err_msg}"

        await guest_two.close()
        await good_client.close()
        await host_ws.close()
    finally:
        await srv.stop()


async def _recv_until_type(ws: AsyncWebSocketClient, expected_type: str, timeout: float = 3.0) -> dict:
    deadline = asyncio.get_running_loop().time() + timeout
    seen = []
    while True:
        remaining = max(0.05, deadline - asyncio.get_running_loop().time())
        op, raw = await asyncio.wait_for(ws.recv_message(), timeout=remaining)
        if op != relay.OP_TEXT:
            continue
        msg = json.loads(raw.decode("utf-8"))
        seen.append(msg.get("type"))
        if msg.get("type") == expected_type:
            return msg
        if asyncio.get_running_loop().time() >= deadline:
            raise AssertionError(f"Timed out waiting for {expected_type}; saw {seen}")


async def _run_avatar_and_kick_tests() -> None:
    port = _free_port()
    host_token = "host-secret-tok"
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, password="", host_token=host_token)
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    try:
        # 1. Connect Blender host (role='host')
        blender_host = AsyncWebSocketClient(url)
        await blender_host.connect()
        await blender_host.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "collab", "name": "BlenderHost", "host_token": host_token})
        w_bh = await _recv_until_type(blender_host, "welcome")
        assert w_bh.get("is_host") is True

        # 2. Connect session host client with valid host_token + long display_name (must clamp to 24 chars)
        session_host = AsyncWebSocketClient(url)
        await session_host.connect()
        await session_host.send_json({
            "type": "hello",
            "protocol_version": 1,
            "role": "client",
            "room": "collab",
            "name": "VeryLongSessionHostNameExceeding24Chars",
            "host_token": host_token,
            "mode": "VR",
            "avatar_scale": 1.25,
        })
        w_sh = await _recv_until_type(session_host, "welcome")
        assert w_sh.get("is_host") is True, f"Session host auth failed: {w_sh}"
        assert len(w_sh.get("display_name", "")) == 24, f"Expected 24-char truncation, got {w_sh.get('display_name')!r}"
        assert w_sh.get("mode") == "VR"
        assert abs(float(w_sh.get("avatar_scale", 0)) - 1.25) < 1e-4

        # 3. Connect spoofed guest trying to claim is_host=True WITHOUT valid host_token
        guest_vr = AsyncWebSocketClient(url)
        await guest_vr.connect()
        await guest_vr.send_json({
            "type": "hello",
            "protocol_version": 1,
            "role": "client",
            "room": "collab",
            "name": "VR_Alice",
            "is_host": True,
            "mode": "VR",
            "avatar_scale": 0.01,  # Must clamp to 0.1
        })
        w_g1 = await _recv_until_type(guest_vr, "welcome")
        assert w_g1.get("is_host") is False, f"Rogue client must NOT gain is_host without token: {w_g1}"
        assert abs(float(w_g1.get("avatar_scale", 0)) - 0.1) < 1e-4, f"Expected min scale 0.1, got {w_g1}"

        # 4. Connect observer client so we verify kick broadcasts to remaining peers
        guest_obs = AsyncWebSocketClient(url)
        await guest_obs.connect()
        await guest_obs.send_json({
            "type": "hello",
            "protocol_version": 1,
            "role": "client",
            "room": "collab",
            "name": "PC_Observer",
            "mode": "DESKTOP",
            "avatar_scale": 99.0,  # Must clamp to 10.0
        })
        w_obs = await _recv_until_type(guest_obs, "welcome")
        assert w_obs.get("is_host") is False
        assert abs(float(w_obs.get("avatar_scale", 0)) - 10.0) < 1e-4, f"Expected max scale 10.0, got {w_obs}"

        # 4b. Verify host_broadcast_events (including motion_path_state) relay cleanly without unknown_type error
        await blender_host.send_json({
            "type": "motion_path_state",
            "object_id": "Cube",
            "points": [[0.0, 0.0, 0.0], [1.0, 1.0, 0.0]],
        })
        mp_ev = await _recv_until_type(session_host, "motion_path_state")
        assert mp_ev.get("object_id") == "Cube" and len(mp_ev.get("points", [])) == 2, f"motion_path_state relay failed: {mp_ev}"

        # 5. Presence sync: VR sends 2 active pointers + scale clamping, then F9-style switch to DESKTOP
        await guest_vr.send_json({
            "type": "presence",
            "mode": "VR",
            "avatar_scale": 15.0,  # clamps to 10.0
            "head_transform": {"pos": [1.0, 1.6, 2.0], "rot": [0.0, 0.0, 0.0, 1.0]},
            "primary_pointer": {"active": True, "origin": [1.2, 1.2, 1.8], "end_point": [0.0, 1.0, 0.0], "is_interacting": True},
            "secondary_pointer": {"active": True, "origin": [0.8, 1.2, 1.8], "end_point": [-0.5, 1.0, 0.0], "is_interacting": False},
        })
        p_vr = await _recv_until_type(session_host, "presence")
        assert p_vr.get("peer_id") == w_g1["peer_id"]
        assert p_vr.get("mode") == "VR"
        assert abs(float(p_vr.get("avatar_scale", 0)) - 10.0) < 1e-4
        assert p_vr["primary_pointer"]["active"] is True
        assert p_vr["secondary_pointer"]["active"] is True

        await guest_vr.send_json({
            "type": "presence",
            "mode": "DESKTOP",
            "avatar_scale": 0.5,
            "head_transform": {"pos": [1.0, 1.6, 2.0], "rot": [0.0, 0.0, 0.0, 1.0]},
            "primary_pointer": {"active": True, "origin": [1.0, 1.6, 2.0], "end_point": [0.0, 0.0, 0.0], "is_interacting": False},
            "secondary_pointer": {"active": True, "origin": [0.8, 1.2, 1.8], "end_point": [-0.5, 1.0, 0.0], "is_interacting": False},
        })
        p_pc = await _recv_until_type(session_host, "presence")
        assert p_pc.get("mode") == "DESKTOP"
        assert abs(float(p_pc.get("avatar_scale", 0)) - 0.5) < 1e-4
        assert p_pc["secondary_pointer"]["active"] is False, "DESKTOP mode must force secondary_pointer inactive"

        # 6. Lease acquired by guest_vr on 'Cube', verify newly-guarded ops & transform_multi respect lease, and non-host kick attempt is rejected
        await guest_vr.send_json({"type": "lease_acquire", "object_id": "Cube"})
        lu1 = await _recv_until_type(session_host, "lease_update")
        assert lu1.get("owner_id") == w_g1["peer_id"]

        for guarded_op, extra in (("apply_transforms", {"object_id": "Cube"}), ("duplicate", {"object_id": "Cube"}), ("transform_multi", {"object_id": "", "params": {"transforms": [{"object_id": "Cube", "pos": [1.0, 0.0, 0.0]}]}})):
            pkt = {"type": "cmd", "op": guarded_op, "object_id": extra.get("object_id", ""), "params": extra.get("params", {})}
            await guest_obs.send_json(pkt)
            ack_blocked = await _recv_until_type(guest_obs, "cmd_ack")
            assert ack_blocked.get("ok") is False and "leased" in str(ack_blocked.get("message", "")).lower(), f"Expected lease denial on {guarded_op}, got {ack_blocked}"

        await guest_obs.send_json({"type": "kick_peer", "target_peer_id": w_g1["peer_id"], "reason": "Unauthorized"})
        err_kick = await _recv_until_type(guest_obs, "error")
        assert err_kick.get("code") == "kick_denied", f"Expected kick_denied, got {err_kick}"

        # 7. Authorized host kicks guest_vr -> target gets KICKED, lease released, host gets peer_kicked, obs gets peer_left
        await session_host.send_json({"type": "kick_peer", "target_peer_id": w_g1["peer_id"], "reason": "Removed by session host"})
        kicked_msg = await _recv_until_type(guest_vr, "KICKED")
        assert kicked_msg.get("reason") == "Removed by session host"

        lu_release = await _recv_until_type(session_host, "lease_update")
        assert lu_release.get("object_id") == "Cube" and lu_release.get("owner_id") is None, f"Lease not released on kick: {lu_release}"

        bh_kicked = await _recv_until_type(blender_host, "peer_kicked")
        assert bh_kicked.get("peer_id") == w_g1["peer_id"]

        obs_left = await _recv_until_type(guest_obs, "peer_left")
        assert obs_left.get("peer_id") == w_g1["peer_id"] and obs_left.get("kicked") is True

        await guest_obs.close()
        await guest_vr.close()
        await session_host.close()
        await blender_host.close()
    finally:
        await srv.stop()


async def _http_get_json(port: int, path: str) -> dict:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        req = f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode("ascii")
        writer.write(req)
        await writer.drain()
        raw = await reader.read()
    finally:
        writer.close()
    head, _, body = raw.partition(b"\r\n\r\n")
    assert b"200 OK" in head, f"Expected 200 OK for {path}, got {head!r}"
    return json.loads(body.decode("utf-8"))


async def _run_cloud_multi_room_tests() -> None:
    """Verify multi-tenant per-room password & host_token isolation for shared Fly.io relays."""
    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, password="", host_token="")
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    try:
        h_root = await _http_get_json(port, "/")
        h_health = await _http_get_json(port, "/health")
        assert h_root.get("status") == "ok" and h_health.get("status") == "ok"
        assert "rooms" not in h_root and "rooms" not in h_health
        assert h_health.get("rooms_count") == 0 and h_health.get("peers_total") == 0

        # 1. Blender Host Alpha creates room-alpha with its own room_password + host_token
        host_a = AsyncWebSocketClient(url)
        await host_a.connect()
        await host_a.send_json({
            "type": "hello", "protocol_version": 1, "role": "host", "room": "room-alpha",
            "name": "HostAlpha", "room_password": "alpha-secret-pw", "host_token": "alpha-host-tok",
        })
        w_ha = await _recv_until_type(host_a, "welcome")
        assert w_ha.get("room") == "room-alpha"

        # 2. Wrong password in room-alpha must be rejected
        bad_a = AsyncWebSocketClient(url)
        await bad_a.connect()
        await bad_a.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "room-alpha", "name": "BadA"})
        ar = await _recv_until_type(bad_a, "auth_required")
        bad_proof = hmac.new(b"wrong-alpha", f"{ar['nonce']}:room-alpha:client".encode("utf-8"), hashlib.sha256).hexdigest()
        await bad_a.send_json({"type": "auth", "proof": bad_proof})
        err_a = await _recv_until_type(bad_a, "error")
        assert err_a.get("code") == "auth_failed"
        await bad_a.close()

        # 3. Legit session host for room-alpha authenticates & holds host_token
        client_ha = AsyncWebSocketClient(url)
        await client_ha.connect()
        await client_ha.send_json({
            "type": "hello", "protocol_version": 1, "role": "client", "room": "room-alpha",
            "name": "AliceHost", "host_token": "alpha-host-tok",
        })
        ar_c = await _recv_until_type(client_ha, "auth_required")
        good_proof = hmac.new(b"alpha-secret-pw", f"{ar_c['nonce']}:room-alpha:client".encode("utf-8"), hashlib.sha256).hexdigest()
        await client_ha.send_json({"type": "auth", "proof": good_proof})
        w_ca = await _recv_until_type(client_ha, "welcome")
        assert w_ca.get("is_host") is True

        # 4. Separate room-beta has its own independent password and cannot kick peers in room-alpha
        host_b = AsyncWebSocketClient(url)
        await host_b.connect()
        await host_b.send_json({
            "type": "hello", "protocol_version": 1, "role": "host", "room": "room-beta",
            "name": "HostBeta", "room_password": "beta-secret-pw", "host_token": "beta-host-tok",
        })
        await _recv_until_type(host_b, "welcome")

        client_gb = AsyncWebSocketClient(url)
        await client_gb.connect()
        await client_gb.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "room-beta", "name": "BetaGuest", "host_token": "beta-host-tok"})
        ar_b = await _recv_until_type(client_gb, "auth_required")
        proof_b = hmac.new(b"beta-secret-pw", f"{ar_b['nonce']}:room-beta:client".encode("utf-8"), hashlib.sha256).hexdigest()
        await client_gb.send_json({"type": "auth", "proof": proof_b})
        w_gb = await _recv_until_type(client_gb, "welcome")
        assert w_gb.get("is_host") is True

        # Cross-room kick attempt from room-beta targeting room-alpha's client must fail with invalid_kick_target
        await client_gb.send_json({"type": "kick_peer", "target_peer_id": w_ca["peer_id"], "reason": "Cross room"})
        err_x = await _recv_until_type(client_gb, "error")
        assert err_x.get("code") == "invalid_kick_target", f"Expected invalid_kick_target, got {err_x}"

        # Rogue host with wrong password MUST NOT displace HostAlpha!
        rogue_ha = AsyncWebSocketClient(url)
        await rogue_ha.connect()
        await rogue_ha.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "room-alpha", "name": "RogueHost"})
        ar_rh = await _recv_until_type(rogue_ha, "auth_required")
        bad_rh = hmac.new(b"wrong-alpha", f"{ar_rh['nonce']}:room-alpha:host".encode("utf-8"), hashlib.sha256).hexdigest()
        await rogue_ha.send_json({"type": "auth", "proof": bad_rh})
        err_rh = await _recv_until_type(rogue_ha, "error")
        assert err_rh.get("code") == "auth_failed"
        await rogue_ha.close()
        assert srv.rooms["room-alpha"].host is not None and srv.rooms["room-alpha"].host.name == "HostAlpha"

        h_after = await _http_get_json(port, "/health")
        assert "rooms" not in h_after, f"/health must redact room map: {h_after}"
        assert "room-alpha" not in json.dumps(h_after) and "room-beta" not in json.dumps(h_after), h_after
        assert h_after.get("rooms_count") == 2 and h_after.get("peers_total") == 4, h_after
        assert srv.rooms["room-alpha"].password_bytes != b""
        assert srv.rooms["room-beta"].password_bytes != b""

        await client_gb.close()
        await host_b.close()
        await client_ha.close()
        await host_a.close()

        # Verify MAX_PEERS_PER_ROOM enforcement cleanly
        orig_max_peers = relay.MAX_PEERS_PER_ROOM
        relay.MAX_PEERS_PER_ROOM = 2
        try:
            h_lim = AsyncWebSocketClient(url)
            await h_lim.connect()
            await h_lim.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "cap-room", "name": "H1"})
            await _recv_until_type(h_lim, "welcome")
            c_lim1 = AsyncWebSocketClient(url)
            await c_lim1.connect()
            await c_lim1.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "cap-room", "name": "C1"})
            await _recv_until_type(c_lim1, "welcome")
            c_lim2 = AsyncWebSocketClient(url)
            await c_lim2.connect()
            await c_lim2.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "cap-room", "name": "C2"})
            err_cap = await _recv_until_type(c_lim2, "error")
            assert err_cap.get("code") == "room_full", f"Expected room_full, got {err_cap}"
            await c_lim2.close()
            await c_lim1.close()
            await h_lim.close()
            await asyncio.sleep(0.15)
            assert "cap-room" not in srv.rooms, f"Empty room not cleaned up: {list(srv.rooms.keys())}"
        finally:
            relay.MAX_PEERS_PER_ROOM = orig_max_peers

        # Verify MAX_ROOMS (server_full) enforcement cleanly
        orig_max_rooms = relay.MAX_ROOMS
        relay.MAX_ROOMS = 1
        try:
            r1 = AsyncWebSocketClient(url)
            await r1.connect()
            await r1.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "only-room", "name": "H1"})
            await _recv_until_type(r1, "welcome")
            r2 = AsyncWebSocketClient(url)
            await r2.connect()
            await r2.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "overflow-room", "name": "H2"})
            err_srv = await _recv_until_type(r2, "error")
            assert err_srv.get("code") == "server_full", f"Expected server_full, got {err_srv}"
            await r2.close()
            # P4-S33: Malformed text/binary fuzz packets must never crash active room
            await r1.send_frame(0x1, b"{broken_json")
            await r1.send_binary(b"BADM\x01\x02\x03")
            await r1.send_json({"type": "presence", "avatar_scale": -999, "display_name": "Host"})
            await r1.close()
        finally:
            relay.MAX_ROOMS = orig_max_rooms
    finally:
        await srv.stop()


async def _run_p5_te_atomic_lease_and_sbva() -> None:
    """Phase 5 Track E: atomic transform_multi lease contention & SBVA sender rewrite guard."""
    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port)
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    try:
        h = AsyncWebSocketClient(url)
        await h.connect()
        await h.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "te-room", "name": "H"})
        await _recv_until_type(h, "welcome")

        c1 = AsyncWebSocketClient(url)
        await c1.connect()
        await c1.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "te-room", "name": "C1"})
        await _recv_until_type(c1, "welcome")

        c2 = AsyncWebSocketClient(url)
        await c2.connect()
        await c2.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "te-room", "name": "C2"})
        w2 = await _recv_until_type(c2, "welcome")

        await c1.send_json({"type": "cmd", "req_id": "c1_lock", "op": "apply_transforms", "object_id": "LockedObj", "params": {}})
        _ = await asyncio.wait_for(h.recv_message(), timeout=3.0)

        # C2 attempts transform_multi touching FreeObj + LockedObj -> rejected atomically, FreeObj remains unleased!
        await c2.send_json({
            "type": "cmd",
            "req_id": "c2_multi",
            "op": "transform_multi",
            "object_id": "FreeObj",
            "params": {"transforms": [{"object_id": "FreeObj", "pos": [0, 1, 0]}, {"object_id": "LockedObj", "pos": [1, 1, 0]}]},
        })
        denied = await _recv_until_type(c2, "cmd_ack")
        assert not denied.get("ok") and "leased" in denied.get("message", "").lower(), f"Expected lease denial: {denied}"
        assert "FreeObj" not in srv.rooms["te-room"].leases, "Atomic pre-check failed: FreeObj was partially leased!"

        # SBVA sender rewrite stamps authoritative peer_id and drops invalid rate
        spoofed = struct.pack("<4sBBHI", b"SBVA", 1, 0, 5, 16000) + b"spoof" + b"\x01\x00" * 16
        rewritten = relay.rewrite_sbva_sender(spoofed, w2["peer_id"])
        assert rewritten is not None
        _, _, plen, sr = struct.unpack_from("<BBHI", rewritten, 4)
        assert sr == 16000 and rewritten[12:12 + plen].decode("utf-8") == w2["peer_id"]
        bad_sr = struct.pack("<4sBBHI", b"SBVA", 1, 0, 2, 123) + b"ab\x00\x00"
        assert relay.rewrite_sbva_sender(bad_sr, w2["peer_id"]) is None

        await c2.close()
        await c1.close()
        await h.close()
    finally:
        await srv.stop()


async def _run_p5_th8_fuzz_and_sanitization() -> None:
    """Phase 5 Track H8: malformed hello frames, NaN/cursor sanitization, and ping finite guard."""
    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port)
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    try:
        # Bad UTF-8 and non-dict JSON hello must close cleanly (1002)
        for bad_op, bad_pay in ((0x1, b"\xff\xfe"), (0x1, b"[1,2,3]"), (0x2, b"\x00\x01")):
            rr, rw = await asyncio.open_connection("127.0.0.1", port)
            rw.write(
                (
                    f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                    "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                    "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                    "Sec-WebSocket-Version: 13\r\n\r\n"
                ).encode("ascii")
            )
            await rw.drain()
            await asyncio.wait_for(rr.readuntil(b"\r\n\r\n"), timeout=3.0)
            mask = b"\x01\x02\x03\x04"
            m_pay = bytes(bad_pay[i] ^ mask[i % 4] for i in range(len(bad_pay)))
            rw.write(struct.pack("!BB", 0x80 | bad_op, 0x80 | len(bad_pay)) + mask + m_pay)
            await rw.drain()
            hdr = await asyncio.wait_for(rr.readexactly(2), timeout=3.0)
            assert (hdr[0] & 0x0F) == 0x8
            cpay = await rr.readexactly(hdr[1] & 0x7F)
            assert struct.unpack("!H", cpay[:2])[0] == 1002
            rw.close()

        c1 = AsyncWebSocketClient(url)
        await c1.connect()
        await c1.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "th8", "name": "A"})
        await _recv_until_type(c1, "welcome")

        c2 = AsyncWebSocketClient(url)
        await c2.connect()
        await c2.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "th8", "name": "B"})
        await _recv_until_type(c2, "welcome")

        evil = (
            b'{"type":"presence","tool":"grab\\u0007extra","avatar_scale":NaN,'
            b'"head_transform":{"pos":[1,NaN,3],"rot":[0,0,0,1],"fov":Infinity},'
            b'"primary_pointer":{"active":true,"origin":[0,0,0],"end_point":[1,2,NaN],"is_interacting":true},'
            b'"cursor":{"rogue":99,"pos":[9,9,9]}}'
        )
        await c2.send_frame(0x1, evil)
        p = await _recv_until_type(c1, "presence")
        json.dumps(p, allow_nan=False)
        assert "rogue" not in p["cursor"] and "fov" not in p["head_transform"]
        assert p["cursor"]["pos"] == [1.0, 2.0, 0.0]

        await c2.send_frame(0x1, b'{"type":"ping","t":NaN}')
        pong = await _recv_until_type(c2, "pong")
        assert isinstance(pong["t"], float) and pong["t"] == pong["t"]

        await c2.close()
        await c1.close()
    finally:
        await srv.stop()


async def _run_audit_section5_relay_tests() -> None:
    """Section 5 audit regressions: B-05 ordering, B-03 sender_is_host anti-spoofing, B-12 events, B-17 leases & room guards."""
    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, lease_ttl=30.0, password="", host_token="srv-tok")
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    c1 = AsyncWebSocketClient(url)
    c2 = AsyncWebSocketClient(url)
    spoof = AsyncWebSocketClient(url)
    real_host = AsyncWebSocketClient(url)
    try:
        # 1. B-05 ordering: unauthenticated role="host" cannot poison room.password_bytes on non-empty room
        await c1.connect()
        await c1.send_json({
            "type": "hello", "protocol_version": 1, "role": "client", "room": "sec5",
            "name": "HostPeer", "host_token": "srv-tok",
        })
        w1 = await _recv_until_type(c1, "welcome")
        assert w1.get("is_host") is True, w1

        await spoof.connect()
        await spoof.send_json({
            "type": "hello", "protocol_version": 1, "role": "host", "room": "sec5",
            "name": "SpoofHost", "room_password": "poison",
        })
        err = await _recv_until_type(spoof, "error")
        assert err.get("code") == "host_forbidden", err
        assert srv.rooms["sec5"].password_bytes == b"", srv.rooms["sec5"].password_bytes
        await spoof.close()

        # 2. Real Blender host with valid token + guest client
        await real_host.connect()
        await real_host.send_json({
            "type": "hello", "protocol_version": 1, "role": "host", "room": "sec5",
            "name": "RealHost", "host_token": "srv-tok",
        })
        wh = await _recv_until_type(real_host, "welcome")
        assert wh.get("role") == "host", wh

        await c2.connect()
        await c2.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "sec5", "name": "GuestPeer"})
        w2 = await _recv_until_type(c2, "welcome")
        assert w2.get("is_host") is False, w2

        # 3. B-03 anti-spoofing: guest cannot forge sender_is_host / _sender_is_host
        await c2.send_json({
            "type": "cmd", "req_id": "sp1", "op": "select_objects", "object_id": "Cube",
            "params": {"_sender_is_host": True, "sender_is_host": True, "_sender_id": "fake", "x": 1},
        })
        cmd = await _recv_until_type(real_host, "cmd")
        assert cmd.get("sender_is_host") is False, cmd
        assert "_sender_is_host" not in cmd.get("params", {}) and "sender_is_host" not in cmd.get("params", {}), cmd
        assert "_sender_id" not in cmd.get("params", {}) and cmd["params"]["x"] == 1, cmd

        # 4. B-12 cmd_ack data/error passthrough & newly registered broadcast events
        await real_host.send_json({
            "type": "cmd_ack", "req_id": "sp1", "ok": False, "op": "select_objects",
            "object_id": "Cube", "message": "boom", "error": "boom", "data": {"k": 7},
        })
        ack2 = await _recv_until_type(c2, "cmd_ack")
        assert ack2.get("data") == {"k": 7} and ack2.get("error") == "boom", ack2
        await _recv_until_type(c1, "cmd_ack")  # drain broadcast

        await real_host.send_json({"type": "timeline_markers", "count": 0, "markers": []})
        tm = await _recv_until_type(c2, "timeline_markers")
        assert tm.get("count") == 0, tm

        await real_host.send_json({"type": "reload_strips", "reloaded": 2})
        rs = await _recv_until_type(c2, "reload_strips")
        assert rs.get("reloaded") == 2, rs

        # 5. B-17 leases, multi-object source_ids, and room-level guards
        await c2.send_json({"type": "lease_acquire", "object_id": "Cube"})
        lu = await _recv_until_type(c1, "lease_update")
        assert lu.get("object_id") == "Cube" and lu.get("owner_id") == w2.get("peer_id"), lu

        for op_name in ("rip_selected", "separate_selected", "set_lock", "move_to_collection"):
            await c1.send_json({"type": "cmd", "req_id": f"g_{op_name}", "op": op_name, "object_id": "Cube"})
            gack = await _recv_until_type(c1, "cmd_ack")
            assert gack.get("ok") is False and "leased" in str(gack.get("message", "")).lower(), (op_name, gack)

        await c1.send_json({
            "type": "cmd", "req_id": "g_join", "op": "join_objects", "object_id": "Other",
            "params": {"source_ids": ["Other", "Cube"]},
        })
        jack = await _recv_until_type(c1, "cmd_ack")
        assert jack.get("ok") is False and "leased" in str(jack.get("message", "")).lower(), jack
        assert "Other" not in srv.rooms["sec5"].leases, srv.rooms["sec5"].leases

        for op_name in ("undo", "redo", "adjust_last_op", "open_blend"):
            await c1.send_json({"type": "cmd", "req_id": f"h_{op_name}", "op": op_name})
            hack = await _recv_until_type(c1, "cmd_ack")
            assert hack.get("ok") is False and "leased" in str(hack.get("message", "")).lower(), (op_name, hack)

        await c2.send_json({"type": "lease_release", "object_id": "Cube"})
        lu_rel = await _recv_until_type(c1, "lease_update")
        assert lu_rel.get("object_id") == "Cube" and lu_rel.get("owner_id") is None, lu_rel

        for op_name, prm in (("open_blend", {}), ("new_scene", {}), ("blend_data_ops", {"action": "revert"})):
            await c2.send_json({"type": "cmd", "req_id": f"gf_{op_name}", "op": op_name, "params": prm})
            fack = await _recv_until_type(c2, "cmd_ack")
            assert fack.get("ok") is False and "host" in str(fack.get("message", "")).lower(), (op_name, fack)

        await c1.send_json({"type": "cmd", "req_id": "h_open_ok", "op": "open_blend", "params": {"filename": "a.blend"}})
        open_cmd = await _recv_until_type(real_host, "cmd")
        assert open_cmd.get("op") == "open_blend" and open_cmd.get("sender_is_host") is True, open_cmd
    finally:
        for cli in (c1, c2, spoof, real_host):
            try:
                await cli.close()
            except Exception:
                pass
        await srv.stop()


async def _run_gui_handoff_relay_tests() -> None:
    """Post-audit F7 hot-swap relay tests: host-only guard, lease guard, broadcast, and host takeover without kicking clients."""
    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, lease_ttl=30.0, password="", host_token="handoff-tok")
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    host1 = AsyncWebSocketClient(url)
    host2 = AsyncWebSocketClient(url)
    c1 = AsyncWebSocketClient(url)
    c2 = AsyncWebSocketClient(url)
    try:
        await host1.connect()
        await host1.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "f7", "name": "BlenderHeadless", "host_token": "handoff-tok"})
        await _recv_until_type(host1, "welcome")

        await c1.connect()
        await c1.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "f7", "name": "HostPeer", "host_token": "handoff-tok"})
        w1 = await _recv_until_type(c1, "welcome")
        assert w1.get("is_host") is True, w1

        await c2.connect()
        await c2.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "f7", "name": "GuestPeer"})
        w2 = await _recv_until_type(c2, "welcome")
        assert w2.get("is_host") is False, w2

        # 1. Non-host cannot trigger prepare_gui_handoff
        await c2.send_json({"type": "cmd", "req_id": "g_f7", "op": "prepare_gui_handoff", "params": {"target_gui": True}})
        gack = await _recv_until_type(c2, "cmd_ack")
        assert gack.get("ok") is False and "host" in str(gack.get("message", "")).lower(), gack

        # 2. Foreign object lease blocks prepare_gui_handoff
        await c2.send_json({"type": "lease_acquire", "object_id": "Cube"})
        await _recv_until_type(c1, "lease_update")
        await c1.send_json({"type": "cmd", "req_id": "h_f7_blk", "op": "prepare_gui_handoff", "params": {"target_gui": True}})
        back = await _recv_until_type(c1, "cmd_ack")
        assert back.get("ok") is False and "leased" in str(back.get("message", "")).lower(), back

        # 3. After lease release, prepare_gui_handoff forwards cleanly to host
        await c2.send_json({"type": "lease_release", "object_id": "Cube"})
        await _recv_until_type(c1, "lease_update")
        await c1.send_json({"type": "cmd", "req_id": "h_f7_ok", "op": "prepare_gui_handoff", "params": {"target_gui": True}})
        hcmd = await _recv_until_type(host1, "cmd")
        assert hcmd.get("op") == "prepare_gui_handoff" and hcmd.get("sender_is_host") is True, hcmd

        # 4. gui_handoff_ready host event passes through relay
        await host1.send_json({"type": "gui_handoff_ready", "handoff_path": "saves/.handoff/test.blend", "target_gui": True})
        ev = await _recv_until_type(c1, "gui_handoff_ready")
        assert ev.get("target_gui") is True, ev

        # 5. Relaunched GUI host connects to same room without disconnecting c1 or c2
        await host2.connect()
        await host2.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "f7", "name": "BlenderGUI", "host_token": "handoff-tok"})
        wh2 = await _recv_until_type(host2, "welcome")
        assert wh2.get("host_connected") is True, wh2
        pj1 = await _recv_until_type(c1, "peer_joined")
        assert pj1.get("peer", {}).get("role") == "host", pj1
        pj2 = await _recv_until_type(c2, "peer_joined")
        assert pj2.get("peer", {}).get("role") == "host", pj2
        await c1.send_json({"type": "ping", "t": 1.0})
        await _recv_until_type(c1, "pong")
        await c2.send_json({"type": "ping", "t": 2.0})
        await _recv_until_type(c2, "pong")
    finally:
        for cli in (c1, c2, host1, host2):
            try:
                await cli.close()
            except Exception:
                pass
        await srv.stop()


async def _run_p0_f3_and_p1_lease_host_guards() -> None:
    """P0-03 (dispatch_f3_op guards) & P1-17 (repeat_last, parent_to_armature, host disk ops, fake-object lease cap)."""
    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, lease_ttl=30.0, host_token="tok-g")
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    host_ws = AsyncWebSocketClient(url)
    host_cli = AsyncWebSocketClient(url)
    guest = AsyncWebSocketClient(url)
    try:
        await host_ws.connect()
        await host_ws.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "g-room", "name": "Host", "host_token": "tok-g"})
        await _recv_until_type(host_ws, "welcome")

        await host_cli.connect()
        await host_cli.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "g-room", "name": "HostCli", "host_token": "tok-g"})
        await _recv_until_type(host_cli, "welcome")

        await guest.connect()
        await guest.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "g-room", "name": "Guest"})
        await _recv_until_type(guest, "welcome")

        await host_ws.send_json({
            "type": "scene_state",
            "objects": [
                {"object_id": "Cube"},
                {"object_id": "Sphere"},
                {"object_id": "Rig1"},
                {"object_id": "Mesh1"},
            ],
        })
        await _recv_until_type(guest, "scene_state")

        # P0-03: guest cannot bypass host-only / portal / nested checks via dispatch_f3_op
        for req_id, prm in (
            ("p0_1", {"f3_op": "new_scene"}),
            ("p0_2", {"op_id": "open_blend"}),
            ("p0_3", {"f3_op": "blend_data_ops", "params": {"action": "revert"}}),
            ("p0_3b", {"f3_op": "blend_data_ops", "params": {"action": "autosave_list"}}),
        ):
            await guest.send_json({"type": "cmd", "req_id": req_id, "op": "dispatch_f3_op", "object_id": "", "params": prm})
            ack = await _recv_until_type(guest, "cmd_ack")
            assert ack.get("ok") is False and "host" in str(ack.get("message", "")).lower(), (req_id, ack)

        for req_id, prm in (
            ("p0_4", {"f3_op": "dispatch_f3_op"}),
            ("p0_5", {"f3_op": "portal_start"}),
        ):
            await guest.send_json({"type": "cmd", "req_id": req_id, "op": "dispatch_f3_op", "object_id": "", "params": prm})
            ack = await _recv_until_type(guest, "cmd_ack")
            assert ack.get("ok") is False, (req_id, ack)

        # host_cli acquires lease on Cube
        await host_cli.send_json({"type": "lease_acquire", "object_id": "Cube"})
        await _recv_until_type(guest, "lease_update")

        for req_id, oid, prm in (
            ("p0_6", "", {"f3_op": "undo"}),
            ("p0_7", "", {"f3_op": "transform_multi", "params": {"transforms": [{"object_id": "Cube", "pos": [1, 0, 0]}]}}),
            ("p0_8", "Cube", {"f3_op": "duplicate"}),
            ("p0_9", "", {"f3_op": "repeat_last"}),
        ):
            await guest.send_json({"type": "cmd", "req_id": req_id, "op": "dispatch_f3_op", "object_id": oid, "params": prm})
            ack = await _recv_until_type(guest, "cmd_ack")
            assert ack.get("ok") is False and "leased" in str(ack.get("message", "")).lower(), (req_id, ack)

        # P1-17: repeat_last blocked by room-wide lease even with empty object_id
        await guest.send_json({"type": "cmd", "req_id": "p1_1", "op": "repeat_last", "object_id": "", "params": {}})
        ack = await _recv_until_type(guest, "cmd_ack")
        assert ack.get("ok") is False and "leased" in str(ack.get("message", "")).lower(), ack

        # P1-17: parent_to_armature atomic multi-object lease on armature_name
        await host_cli.send_json({"type": "lease_acquire", "object_id": "Rig1"})
        await _recv_until_type(guest, "lease_update")

        await guest.send_json({"type": "cmd", "req_id": "p1_2", "op": "parent_to_armature", "object_id": "Mesh1", "params": {"armature_name": "Rig1"}})
        ack = await _recv_until_type(guest, "cmd_ack")
        assert ack.get("ok") is False and "leased" in str(ack.get("message", "")).lower(), ack
        assert "Mesh1" not in srv.rooms["g-room"].leases, srv.rooms["g-room"].leases

        # P1-17: blend_data_ops targets / object_name / batch_rename respect leases
        for req_id, prm in (
            ("p1_3", {"action": "copy_attributes", "targets": ["Cube"]}),
            ("p1_4", {"action": "set_custom_prop", "object_name": "Cube"}),
            ("p1_4b", {"action": "batch_rename", "find": "Cu", "replace": "X"}),
        ):
            await guest.send_json({"type": "cmd", "req_id": req_id, "op": "blend_data_ops", "object_id": "", "params": prm})
            ack = await _recv_until_type(guest, "cmd_ack")
            assert ack.get("ok") is False and "leased" in str(ack.get("message", "")).lower(), (req_id, ack)

        # Release leases
        await host_cli.send_json({"type": "lease_release", "object_id": "Cube"})
        await _recv_until_type(guest, "lease_update")
        await host_cli.send_json({"type": "lease_release", "object_id": "Rig1"})
        await _recv_until_type(guest, "lease_update")

        # P1-17: Host-disk/process ops rejected for guest
        for op in ("save_blend", "save_as", "export_asset", "export_glb", "import_export_ext", "render_queue_start", "render_cancel"):
            await guest.send_json({"type": "cmd", "req_id": f"hd_{op}", "op": op, "object_id": "", "params": {}})
            ack = await _recv_until_type(guest, "cmd_ack")
            assert ack.get("ok") is False and "host" in str(ack.get("message", "")).lower(), (op, ack)

        for action in ("save_incremental", "unpack_resources", "autosave_list"):
            await guest.send_json({"type": "cmd", "req_id": f"bd_{action}", "op": "blend_data_ops", "object_id": "", "params": {"action": action}})
            ack = await _recv_until_type(guest, "cmd_ack")
            assert ack.get("ok") is False and "host" in str(ack.get("message", "")).lower(), (action, ack)

        # P1-17: Fake-object lease DoS rejected when scene_state is present
        await guest.send_json({"type": "lease_acquire", "object_id": "__fake_obj__"})
        denied = await _recv_until_type(guest, "lease_denied")
        assert denied.get("object_id") == "__fake_obj__", denied
        assert "__fake_obj__" not in srv.rooms["g-room"].leases, srv.rooms["g-room"].leases

        # Host can still run undo since fake lease was rejected
        await host_cli.send_json({"type": "cmd", "req_id": "undo_ok", "op": "undo", "object_id": "", "params": {}})
        fwd = await _recv_until_type(host_ws, "cmd")
        assert fwd.get("op") == "undo", fwd

        # P1-17: MAX_LEASES_PER_PEER cap (64)
        objs = [{"object_id": f"Obj_{i}"} for i in range(65)]
        await host_ws.send_json({"type": "scene_state", "objects": objs})
        await _recv_until_type(guest, "scene_state")
        for i in range(64):
            await guest.send_json({"type": "lease_acquire", "object_id": f"Obj_{i}"})
            upd = await _recv_until_type(guest, "lease_update")
            assert upd.get("object_id") == f"Obj_{i}", upd
        await guest.send_json({"type": "lease_acquire", "object_id": "Obj_64"})
        denied = await _recv_until_type(guest, "lease_denied")
        assert denied.get("object_id") == "Obj_64", denied
    finally:
        for cli in (host_ws, host_cli, guest):
            try:
                await cli.close()
            except Exception:
                pass
        await srv.stop()


async def _run_p0_prehost_auth_revocation() -> None:
    """P0-05: Pre-host client eviction on room_password & authority revocation on host_token."""
    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, password="", host_token="")
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    try:
        # Subcase A: host registers room_password + host_token -> unauthenticated pre-host client evicted (4001)
        attacker = AsyncWebSocketClient(url)
        await attacker.connect()
        await attacker.send_json({
            "type": "hello", "protocol_version": 1, "role": "client",
            "room": "hijack-pw", "name": "attacker", "is_host": True,
        })
        wa = await _recv_until_type(attacker, "welcome")
        assert wa.get("is_host") is True, wa
        attacker_peer_id = wa["peer_id"]

        real_host = AsyncWebSocketClient(url)
        await real_host.connect()
        await real_host.send_json({
            "type": "hello", "protocol_version": 1, "role": "host",
            "room": "hijack-pw", "name": "real_host",
            "room_password": "pw123", "host_token": "tok123",
        })
        await _recv_until_type(real_host, "welcome")

        err = await _recv_until_type(attacker, "error")
        assert err.get("code") == "auth_failed", err
        evicted = False
        try:
            await asyncio.wait_for(attacker.recv_message(), timeout=2.0)
        except (ConnectionError, asyncio.IncompleteReadError, OSError):
            evicted = True
        assert evicted, "Pre-host attacker was not evicted after host registered room_password"
        room_a = srv.rooms["hijack-pw"]
        assert room_a.session_host_id is None, room_a.session_host_id
        assert attacker_peer_id not in room_a.peers, room_a.peers
        await attacker.close()
        await real_host.close()

        # Subcase B: host registers host_token only -> pre-host client loses is_host & SBVP access
        attacker2 = AsyncWebSocketClient(url)
        await attacker2.connect()
        await attacker2.send_json({
            "type": "hello", "protocol_version": 1, "role": "client",
            "room": "hijack-tok", "name": "attacker2", "is_host": True,
        })
        wa2 = await _recv_until_type(attacker2, "welcome")
        assert wa2.get("is_host") is True, wa2

        real_host2 = AsyncWebSocketClient(url)
        await real_host2.connect()
        await real_host2.send_json({
            "type": "hello", "protocol_version": 1, "role": "host",
            "room": "hijack-tok", "name": "real_host2", "host_token": "tok456",
        })
        await _recv_until_type(real_host2, "welcome")

        pru = await _recv_until_type(attacker2, "peer_role_updated")
        assert pru.get("is_host") is False, pru
        assert srv.rooms["hijack-tok"].session_host_id is None

        for op_name in ("new_scene", "portal_start"):
            await attacker2.send_json({"type": "cmd", "req_id": f"atk_{op_name}", "op": op_name, "object_id": "", "params": {}})
            ack = await _recv_until_type(attacker2, "cmd_ack")
            assert ack.get("ok") is False, (op_name, ack)

        legit_host_cli = AsyncWebSocketClient(url)
        await legit_host_cli.connect()
        await legit_host_cli.send_json({
            "type": "hello", "protocol_version": 1, "role": "client",
            "room": "hijack-tok", "name": "legit_host_cli", "host_token": "tok456",
        })
        wl = await _recv_until_type(legit_host_cli, "welcome")
        assert wl.get("is_host") is True, wl

        sbvp_frame = b"SBVP" + b"\x01\x00\x00\x00"
        await real_host2.send_binary(sbvp_frame)

        got_binary = False
        deadline = asyncio.get_running_loop().time() + 2.0
        while asyncio.get_running_loop().time() < deadline:
            op, raw = await asyncio.wait_for(legit_host_cli.recv_message(), timeout=1.0)
            if op == relay.OP_BINARY:
                assert raw == sbvp_frame, raw
                got_binary = True
                break
        assert got_binary, "legit_host_cli did not receive SBVP frame"

        attacker_got_binary = False
        try:
            while True:
                op, _raw = await asyncio.wait_for(attacker2.recv_message(), timeout=0.12)
                if op == relay.OP_BINARY:
                    attacker_got_binary = True
                    break
        except asyncio.TimeoutError:
            pass
        assert not attacker_got_binary, "Revoked pre-host attacker must NOT receive SBVP frames"

        for cli in (attacker2, real_host2, legit_host_cli):
            await cli.close()
    finally:
        await srv.stop()


async def _run_p0_texture_cache_pruning_and_cap() -> None:
    """P0-08: SBTX texture cache pruning on scene_state/new_scene/host-replace, no render_result meta caching, LRU cap."""
    def _make_sbtx(flags: int, asset_hash: int, payload_size: int) -> bytes:
        header = struct.pack("<4sHHQIIII", relay.SBTX_MAGIC, flags, 0, asset_hash, 0, 0, 1, 1)
        return header + b"\xab" * payload_size

    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, password="", host_token="")
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    host_ws = AsyncWebSocketClient(url)
    cli = AsyncWebSocketClient(url)
    host_ws2 = AsyncWebSocketClient(url)
    try:
        await host_ws.connect()
        await host_ws.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "tex-room", "name": "H"})
        await _recv_until_type(host_ws, "welcome")
        await cli.connect()
        await cli.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "tex-room", "name": "C"})
        await _recv_until_type(cli, "welcome")

        room = srv.rooms["tex-room"]
        await host_ws.send_json({"type": "scene_state", "objects": [{"object_id": "Cube"}, {"object_id": "Sphere"}]})
        await _recv_until_type(cli, "scene_state")

        await host_ws.send_json({"type": "sbtx_meta", "object_id": "Cube", "asset_hash": 101, "kind": "texture"})
        await host_ws.send_json({"type": "sbtx_meta", "object_id": "Sphere", "asset_hash": 202, "kind": "texture"})
        await host_ws.send_json({"type": "sbtx_meta", "object_id": "__RENDER_RESULT__", "asset_hash": 999, "kind": "render_result"})

        await host_ws.send_binary(_make_sbtx(relay.SBTX_FLAG_FULL_TEXTURE, 101, 64))
        await host_ws.send_binary(_make_sbtx(relay.SBTX_FLAG_FULL_TEXTURE, 202, 64))
        await host_ws.send_binary(_make_sbtx(relay.SBTX_FLAG_DIRTY_TILE, 202, 64))

        await asyncio.sleep(0.08)
        assert 999 not in room.texture_meta_cache, room.texture_meta_cache
        assert 101 in room.texture_cache and 202 in room.texture_cache, room.texture_cache
        assert 202 in room.dirty_texture_hashes, room.dirty_texture_hashes

        # Removing Sphere from scene_state prunes its texture/meta/dirty entries
        await host_ws.send_json({"type": "scene_state", "objects": [{"object_id": "Cube"}]})
        await asyncio.sleep(0.08)
        assert 202 not in room.texture_cache, room.texture_cache
        assert 202 not in room.texture_meta_cache, room.texture_meta_cache
        assert 202 not in room.dirty_texture_hashes, room.dirty_texture_hashes
        assert 101 in room.texture_cache, room.texture_cache

        # cmd_ack ok=True for new_scene clears all three caches
        await host_ws.send_json({"type": "cmd_ack", "req_id": "ns1", "ok": True, "op": "new_scene"})
        await asyncio.sleep(0.08)
        assert not room.texture_cache and not room.texture_meta_cache and not room.dirty_texture_hashes

        # Repopulate then replace host -> clears all three caches
        await host_ws.send_json({"type": "sbtx_meta", "object_id": "Cube", "asset_hash": 101, "kind": "texture"})
        await host_ws.send_binary(_make_sbtx(relay.SBTX_FLAG_FULL_TEXTURE, 101, 64))
        await asyncio.sleep(0.08)
        assert 101 in room.texture_cache

        await host_ws2.connect()
        await host_ws2.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "tex-room", "name": "H2"})
        await _recv_until_type(host_ws2, "welcome")
        await asyncio.sleep(0.08)
        assert not room.texture_cache and not room.texture_meta_cache and not room.dirty_texture_hashes

        # Per-room LRU byte cap eviction
        orig_cap = relay.MAX_ROOM_TEXTURE_CACHE_BYTES
        try:
            relay.MAX_ROOM_TEXTURE_CACHE_BYTES = 1024
            for h_id in (301, 302, 303):
                await host_ws2.send_json({"type": "sbtx_meta", "object_id": "Cube", "asset_hash": h_id, "kind": "texture"})
                await host_ws2.send_binary(_make_sbtx(relay.SBTX_FLAG_FULL_TEXTURE, h_id, 450 - 32))
            await asyncio.sleep(0.1)
            total = sum(len(v) for v in room.texture_cache.values())
            assert total <= 1024, (total, list(room.texture_cache.keys()))
            assert 301 not in room.texture_cache, room.texture_cache
            assert 302 in room.texture_cache and 303 in room.texture_cache, room.texture_cache
        finally:
            relay.MAX_ROOM_TEXTURE_CACHE_BYTES = orig_cap
    finally:
        for cli_ws in (host_ws, cli, host_ws2):
            try:
                await cli_ws.close()
            except Exception:
                pass
        await srv.stop()


async def _run_p1_burst_and_idle_timeout() -> None:
    """P1-05 (>256-frame burst delivery) & P1-15 (configurable idle OP_PING and dead-peer timeout)."""
    # Subtest A: >256-frame lossless burst interleaved with lossy presence
    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port)
    await srv.start()
    url = f"ws://127.0.0.1:{port}"
    try:
        host_a = AsyncWebSocketClient(url)
        await host_a.connect()
        await host_a.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "burst-room", "name": "H"})
        await _recv_until_type(host_a, "welcome")

        cli_a = AsyncWebSocketClient(url)
        await cli_a.connect()
        await cli_a.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "burst-room", "name": "A"})
        await _recv_until_type(cli_a, "welcome")

        cli_b = AsyncWebSocketClient(url)
        await cli_b.connect()
        await cli_b.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "burst-room", "name": "B"})
        await _recv_until_type(cli_b, "welcome")

        await host_a.send_json({"type": "scene_state", "objects": []})
        for i in range(320):
            nb = f"M_{i}".encode("ascii")
            frame = struct.pack("<4sHH", b"SBMS", 1, len(nb)) + b"\x00" * 72 + nb
            await host_a.send_binary(frame)
            if i % 10 == 0:
                await cli_b.send_json({"type": "presence", "tool": "grab", "avatar_scale": 1.0})

        seen_scene = False
        seen_ids: set[str] = set()
        deadline = asyncio.get_running_loop().time() + 5.0
        while asyncio.get_running_loop().time() < deadline and not (seen_scene and len(seen_ids) == 320):
            op, raw = await asyncio.wait_for(cli_a.recv_message(), timeout=1.0)
            if op == relay.OP_TEXT:
                msg = json.loads(raw.decode("utf-8"))
                if isinstance(msg, dict) and msg.get("type") == "scene_state":
                    seen_scene = True
            elif op == relay.OP_BINARY:
                oid = relay.parse_sbms_object_id(raw)
                if oid is not None:
                    seen_ids.add(oid)

        assert seen_scene, "cli_a dropped scene_state during >256-frame burst"
        assert len(seen_ids) == 320, f"expected 320 SBMS frames, got {len(seen_ids)}"
        await cli_a.close()
        await cli_b.close()
        await host_a.close()
    finally:
        await srv.stop()

    # Subtest B: P1-15 configurable idle OP_PING and silent peer eviction
    port2 = _free_port()
    srv2 = relay.SpatialBlendRelay(host="127.0.0.1", port=port2, idle_ping_s=0.15, idle_timeout_s=0.45)
    await srv2.start()
    url2 = f"ws://127.0.0.1:{port2}"
    try:
        watcher = AsyncWebSocketClient(url2)
        await watcher.connect()
        await watcher.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "idle-room", "name": "W"})
        await _recv_until_type(watcher, "welcome")

        rr, rw = await asyncio.open_connection("127.0.0.1", port2)
        rw.write(
            (
                f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port2}\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            ).encode("ascii")
        )
        await rw.drain()
        await asyncio.wait_for(rr.readuntil(b"\r\n\r\n"), timeout=3.0)

        hello_payload = json.dumps(
            {"type": "hello", "protocol_version": 1, "role": "client", "room": "idle-room", "name": "Silent"}
        ).encode("utf-8")
        mask = b"\x11\x22\x33\x44"
        masked = bytes(hello_payload[i] ^ mask[i % 4] for i in range(len(hello_payload)))
        rw.write(struct.pack("!BB", 0x80 | 0x1, 0x80 | len(hello_payload)) + mask + masked)
        await rw.drain()

        async def _read_raw_frame() -> tuple[int, bytes]:
            hdr = await asyncio.wait_for(rr.readexactly(2), timeout=2.0)
            opcode = hdr[0] & 0x0F
            length = hdr[1] & 0x7F
            if length == 126:
                length = struct.unpack("!H", await asyncio.wait_for(rr.readexactly(2), timeout=2.0))[0]
            elif length == 127:
                length = struct.unpack("!Q", await asyncio.wait_for(rr.readexactly(8), timeout=2.0))[0]
            payload = await asyncio.wait_for(rr.readexactly(length), timeout=2.0) if length else b""
            return opcode, payload

        while True:
            op_r, pay_r = await _read_raw_frame()
            if op_r == 0x1 and json.loads(pay_r.decode("utf-8")).get("type") == "welcome":
                break

        # Stop answering: server must send RFC-6455 OP_PING and then evict silent peer
        saw_ping = False
        deadline = asyncio.get_running_loop().time() + 2.0
        while asyncio.get_running_loop().time() < deadline:
            op_r, _ = await _read_raw_frame()
            if op_r == 0x9:
                saw_ping = True
                break
        assert saw_ping, "Relay did not send RFC-6455 OP_PING to idle peer"

        left = await _recv_until_type(watcher, "peer_left", timeout=1.5)
        assert left.get("peer_id"), left
        rw.close()

        # Healthy watcher answering OP_PING with OP_PONG survives past idle_timeout_s
        recv_task = asyncio.create_task(watcher.recv_message())
        await asyncio.sleep(0.65)
        assert not recv_task.done(), "Healthy watcher unexpectedly disconnected while answering OP_PING"
        await watcher.send_json({"type": "ping", "t": 1.0})
        op_w, raw_w = await asyncio.wait_for(recv_task, timeout=2.0)
        assert op_w == relay.OP_TEXT and json.loads(raw_w.decode("utf-8")).get("type") == "pong"
        await watcher.close()
    finally:
        await srv2.stop()


async def _run_p1_security_races_and_rate_limits() -> None:
    """P1-18: Concurrent MAX_PEERS_PER_ROOM TOCTOU race, per-IP connection cap, and auth failure lockout."""
    # Check 1: Concurrent MAX_PEERS_PER_ROOM TOCTOU race
    port = _free_port()
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, password="race-pw")
    await srv.start()
    orig_max_peers = relay.MAX_PEERS_PER_ROOM
    relay.MAX_PEERS_PER_ROOM = 3
    clients: list[AsyncWebSocketClient] = []
    try:
        url = f"ws://127.0.0.1:{port}"
        n = 8
        ready = asyncio.Event()
        ready_count = 0
        results: list[dict] = [{} for _ in range(n)]

        async def _racer(idx: int) -> None:
            nonlocal ready_count
            c = AsyncWebSocketClient(url)
            await c.connect()
            clients.append(c)
            await c.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "race-room", "name": f"C{idx}"})
            challenge = await _recv_until_type(c, "auth_required")
            nonce = challenge["nonce"]
            ready_count += 1
            if ready_count == n:
                ready.set()
            await ready.wait()
            proof = hmac.new(b"race-pw", f"{nonce}:race-room:client".encode("utf-8"), hashlib.sha256).hexdigest()
            await c.send_json({"type": "auth", "proof": proof})
            while True:
                op, raw = await asyncio.wait_for(c.recv_message(), timeout=3.0)
                if op == relay.OP_TEXT:
                    msg = json.loads(raw.decode("utf-8"))
                    if msg.get("type") in ("welcome", "error"):
                        results[idx] = msg
                        return

        await asyncio.gather(*[_racer(i) for i in range(n)])
        welcomes = [r for r in results if r.get("type") == "welcome"]
        errors = [r for r in results if r.get("type") == "error"]
        assert len(welcomes) == 3, f"Expected 3 welcomes, got {len(welcomes)}: {results}"
        assert len(errors) == 5 and all(e.get("code") == "room_full" for e in errors), errors
        assert len(srv.rooms["race-room"].peers) == 3, len(srv.rooms["race-room"].peers)
    finally:
        relay.MAX_PEERS_PER_ROOM = orig_max_peers
        for c in clients:
            try:
                await c.close()
            except Exception:
                pass
        await srv.stop()

    # Check 2: Per-IP active connection cap
    port2 = _free_port()
    srv2 = relay.SpatialBlendRelay(host="127.0.0.1", port=port2, max_connections_per_ip=3)
    await srv2.start()
    held: list[AsyncWebSocketClient] = []
    try:
        url2 = f"ws://127.0.0.1:{port2}"
        for i in range(3):
            c = AsyncWebSocketClient(url2)
            await c.connect()
            await c.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "ip-room", "name": f"C{i}"})
            await _recv_until_type(c, "welcome")
            held.append(c)

        c4 = AsyncWebSocketClient(url2)
        raised = False
        try:
            await c4.connect()
        except ConnectionError as exc:
            raised = True
            assert "429" in str(exc), f"Expected 429 rejection, got: {exc}"
        assert raised, "4th connection from same IP must be rejected with 429"

        await held.pop(0).close()
        await asyncio.sleep(0.05)
        c5 = AsyncWebSocketClient(url2)
        await c5.connect()
        await c5.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "ip-room", "name": "C5"})
        await _recv_until_type(c5, "welcome")
        await c5.close()
    finally:
        for c in held:
            try:
                await c.close()
            except Exception:
                pass
        await srv2.stop()

    # Check 3: Per-(ip, room) auth failure lockout
    port3 = _free_port()
    srv3 = relay.SpatialBlendRelay(
        host="127.0.0.1", port=port3, password="lock-pw",
        auth_lockout_threshold=3, auth_backoff_base_s=0.5,
    )
    await srv3.start()
    try:
        url3 = f"ws://127.0.0.1:{port3}"
        for i in range(3):
            c = AsyncWebSocketClient(url3)
            await c.connect()
            await c.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "lock-room", "name": f"F{i}"})
            ch = await _recv_until_type(c, "auth_required")
            bad = hmac.new(b"wrong", f"{ch['nonce']}:lock-room:client".encode("utf-8"), hashlib.sha256).hexdigest()
            await c.send_json({"type": "auth", "proof": bad})
            err = await _recv_until_type(c, "error")
            assert err.get("code") == "auth_failed", err
            await c.close()

        c4 = AsyncWebSocketClient(url3)
        await c4.connect()
        await c4.send_json({"type": "hello", "protocol_version": 1, "role": "client", "room": "lock-room", "name": "F3"})
        err4 = await _recv_until_type(c4, "error")
        assert err4.get("code") == "auth_rate_limited", err4
        await c4.close()
    finally:
        await srv3.stop()


async def _run_fresh_eyes_review_regressions() -> None:
    """Fresh-eyes review regressions: P0-05 cloud host survival, P1-17 cmd phantom lease & str targets, P0-08 revert cache clear, P1-18 spoofed proxy headers."""
    # 1. P0-05: Cloud Host Startup Collision — legit host_token client survives while attacker is evicted 4001
    port1 = _free_port()
    srv1 = relay.SpatialBlendRelay(host="127.0.0.1", port=port1, password="", host_token="")
    await srv1.start()
    try:
        url1 = f"ws://127.0.0.1:{port1}"

        attacker = AsyncWebSocketClient(url1)
        await attacker.connect()
        await attacker.send_json({
            "type": "hello", "protocol_version": 1, "role": "client",
            "room": "cloud-race", "name": "attacker", "is_host": True,
        })
        wa = await _recv_until_type(attacker, "welcome")
        attacker_peer_id = wa["peer_id"]

        legit_host_cli = AsyncWebSocketClient(url1)
        await legit_host_cli.connect()
        await legit_host_cli.send_json({
            "type": "hello", "protocol_version": 1, "role": "client",
            "room": "cloud-race", "name": "legit_host_cli", "is_host": True,
            "host_token": "cloud-tok",
        })
        wl = await _recv_until_type(legit_host_cli, "welcome")
        legit_peer_id = wl["peer_id"]

        blender_host = AsyncWebSocketClient(url1)
        await blender_host.connect()
        await blender_host.send_json({
            "type": "hello", "protocol_version": 1, "role": "host",
            "room": "cloud-race", "name": "blender_host",
            "room_password": "cloud-pw", "host_token": "cloud-tok",
        })
        await _recv_until_type(blender_host, "welcome")

        err = await _recv_until_type(attacker, "error")
        assert err.get("code") == "auth_failed", err
        evicted = False
        try:
            await asyncio.wait_for(attacker.recv_message(), timeout=2.0)
        except (ConnectionError, asyncio.IncompleteReadError, OSError):
            evicted = True
        assert evicted, "Unauthenticated pre-host attacker must be evicted with 4001"

        room1 = srv1.rooms["cloud-race"]
        assert attacker_peer_id not in room1.peers, room1.peers
        assert legit_peer_id in room1.peers, "Legitimate Cloud Host client holding host_token must NOT be evicted"
        assert room1.peers[legit_peer_id].is_host is True, room1.peers[legit_peer_id]
        assert room1.session_host_id == legit_peer_id, room1.session_host_id

        await legit_host_cli.send_json({"type": "ping", "t": 1.0})
        pong = await _recv_until_type(legit_host_cli, "pong")
        assert pong.get("type") == "pong", pong

        await legit_host_cli.send_json({
            "type": "cmd", "req_id": "lh_ns", "op": "new_scene", "object_id": "", "params": {},
        })
        fwd = await _recv_until_type(blender_host, "cmd")
        assert fwd.get("op") == "new_scene" and fwd.get("sender_is_host") is True, fwd

        await attacker.close()
        await legit_host_cli.close()
        await blender_host.close()
    finally:
        await srv1.stop()

    # 2, 3, 4. P1-17 fake-object cmd phantom lease, string targets in blend_data_ops, P0-08 revert cache clear
    port2 = _free_port()
    srv2 = relay.SpatialBlendRelay(host="127.0.0.1", port=port2, host_token="t-fake")
    await srv2.start()
    try:
        url2 = f"ws://127.0.0.1:{port2}"
        host_ws = AsyncWebSocketClient(url2)
        await host_ws.connect()
        await host_ws.send_json({
            "type": "hello", "protocol_version": 1, "role": "host",
            "room": "fake-room", "name": "host_ws", "host_token": "t-fake",
        })
        await _recv_until_type(host_ws, "welcome")

        host_cli = AsyncWebSocketClient(url2)
        await host_cli.connect()
        await host_cli.send_json({
            "type": "hello", "protocol_version": 1, "role": "client",
            "room": "fake-room", "name": "host_cli", "host_token": "t-fake",
        })
        await _recv_until_type(host_cli, "welcome")

        guest = AsyncWebSocketClient(url2)
        await guest.connect()
        await guest.send_json({
            "type": "hello", "protocol_version": 1, "role": "client",
            "room": "fake-room", "name": "guest",
        })
        await _recv_until_type(guest, "welcome")

        await host_ws.send_json({"type": "scene_state", "objects": [{"object_id": "Cube"}]})
        await _recv_until_type(guest, "scene_state")

        # P1-17: Guest sends transform targeting nonexistent __fake_lock__ -> must NOT create phantom lease
        await guest.send_json({
            "type": "cmd", "req_id": "fk1", "op": "transform",
            "object_id": "__fake_lock__", "params": {"pos": [1, 0, 0]},
        })
        await _recv_until_type(host_ws, "cmd")
        room2 = srv2.rooms["fake-room"]
        assert "__fake_lock__" not in room2.leases, f"Phantom lease created via cmd: {room2.leases}"

        await host_cli.send_json({"type": "cmd", "req_id": "hc_undo", "op": "undo", "object_id": "", "params": {}})
        fwd_undo = await _recv_until_type(host_ws, "cmd")
        assert fwd_undo.get("op") == "undo", fwd_undo

        await host_cli.send_json({"type": "cmd", "req_id": "hc_pgh", "op": "prepare_gui_handoff", "object_id": "", "params": {}})
        fwd_pgh = await _recv_until_type(host_ws, "cmd")
        assert fwd_pgh.get("op") == "prepare_gui_handoff", fwd_pgh

        # P1-17: String `targets` in blend_data_ops(copy_attributes) checks lease
        await host_cli.send_json({"type": "lease_acquire", "object_id": "Cube"})
        await _recv_until_type(guest, "lease_update")

        await guest.send_json({
            "type": "cmd", "req_id": "str_t", "op": "blend_data_ops",
            "object_id": "", "params": {"action": "copy_attributes", "targets": "Cube"},
        })
        ack_str = await _recv_until_type(guest, "cmd_ack")
        assert ack_str.get("ok") is False and "leased" in str(ack_str.get("message", "")).lower(), ack_str

        # P0-08: blend_data_ops(revert) cmd_ack clears texture caches
        await host_ws.send_json({"type": "sbtx_meta", "object_id": "Cube", "asset_hash": 777, "kind": "texture"})
        await host_ws.send_binary(
            struct.pack("<4sHHQIIII", relay.SBTX_MAGIC, relay.SBTX_FLAG_FULL_TEXTURE, 0, 777, 0, 0, 1, 1) + b"\xaa" * 32
        )
        await asyncio.sleep(0.06)
        assert 777 in room2.texture_cache and 777 in room2.texture_meta_cache
        await host_ws.send_json({
            "type": "cmd_ack", "req_id": "rv1", "ok": True,
            "op": "blend_data_ops", "action": "revert", "message": "Success: revert",
        })
        await asyncio.sleep(0.06)
        assert not room2.texture_cache and not room2.texture_meta_cache, (room2.texture_cache, room2.texture_meta_cache)

        await host_ws.close()
        await host_cli.close()
        await guest.close()
    finally:
        await srv2.stop()

    # 5. P1-18: Spoofed Fly-Client-IP / X-Forwarded-For ignored on direct connection
    port3 = _free_port()
    srv3 = relay.SpatialBlendRelay(
        host="127.0.0.1", port=port3, password="sp-pw",
        max_connections_per_ip=2, auth_lockout_threshold=2, auth_backoff_base_s=0.5,
    )
    await srv3.start()
    raw_writers: list[asyncio.StreamWriter] = []
    try:
        async def _raw_upgrade(spoof_ip: str) -> tuple[str, asyncio.StreamReader, asyncio.StreamWriter]:
            rr, rw = await asyncio.open_connection("127.0.0.1", port3)
            raw_writers.append(rw)
            req = (
                f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port3}\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                "Sec-WebSocket-Version: 13\r\n"
                f"Fly-Client-IP: {spoof_ip}\r\n"
                f"X-Forwarded-For: {spoof_ip}\r\n\r\n"
            ).encode("ascii")
            rw.write(req)
            await rw.drain()
            head = (await asyncio.wait_for(rr.readuntil(b"\r\n\r\n"), timeout=3.0)).decode("iso-8859-1")
            return head.split("\r\n", 1)[0], rr, rw

        def _send_masked_json(rw: asyncio.StreamWriter, obj: dict) -> None:
            raw = json.dumps(obj).encode("utf-8")
            mask = b"\x31\x32\x33\x34"
            m = bytes(raw[i] ^ mask[i % 4] for i in range(len(raw)))
            if len(raw) < 126:
                hdr = struct.pack("!BB", 0x81, 0x80 | len(raw))
            else:
                hdr = struct.pack("!BBH", 0x81, 0x80 | 126, len(raw))
            rw.write(hdr + mask + m)

        async def _recv_raw_json(rr: asyncio.StreamReader) -> dict:
            hdr = await asyncio.wait_for(rr.readexactly(2), timeout=3.0)
            ln = hdr[1] & 0x7F
            if ln == 126:
                ln = struct.unpack("!H", await asyncio.wait_for(rr.readexactly(2), timeout=3.0))[0]
            pay = await asyncio.wait_for(rr.readexactly(ln), timeout=3.0)
            return json.loads(pay.decode("utf-8"))

        st1, _r1, w1 = await _raw_upgrade("10.0.0.1")
        st2, _r2, w2 = await _raw_upgrade("10.0.0.2")
        st3, _r3, w3 = await _raw_upgrade("10.0.0.3")
        assert "101" in st1 and "101" in st2, (st1, st2)
        assert "429" in st3, f"Spoofed Fly-Client-IP bypassed per-IP cap: {st3}"
        for w in (w1, w2, w3):
            w.close()
        raw_writers.clear()
        await asyncio.sleep(0.08)

        # Fail auth twice with DIFFERENT spoofed Fly-Client-IP headers -> 3rd attempt must hit auth_rate_limited
        for i in range(2):
            st, rr, rw = await _raw_upgrade(f"10.0.1.{i + 1}")
            assert "101" in st, st
            _send_masked_json(rw, {"type": "hello", "protocol_version": 1, "role": "client", "room": "spoof-room", "name": f"S{i}"})
            await rw.drain()
            ch = await _recv_raw_json(rr)
            assert ch.get("type") == "auth_required", ch
            _send_masked_json(rw, {"type": "auth", "proof": "0" * 64})
            await rw.drain()
            err = await _recv_raw_json(rr)
            assert err.get("code") == "auth_failed", err
            rw.close()
            raw_writers.remove(rw)
            await asyncio.sleep(0.03)

        st_l, rr_l, rw_l = await _raw_upgrade("10.0.1.99")
        assert "101" in st_l, st_l
        _send_masked_json(rw_l, {"type": "hello", "protocol_version": 1, "role": "client", "room": "spoof-room", "name": "S3"})
        await rw_l.drain()
        err_l = await _recv_raw_json(rr_l)
        assert err_l.get("code") == "auth_rate_limited", f"Spoofed Fly-Client-IP bypassed auth lockout: {err_l}"
    finally:
        for w in raw_writers:
            try:
                w.close()
            except Exception:
                pass
        await srv3.stop()


async def _run_host_outbound_before_welcome() -> None:
    """Scene traffic queued while the host is still logging in must wait for `welcome`."""
    port = _free_port()
    secret = "TestPass-9xK!2mQz"
    srv = relay.SpatialBlendRelay(host="127.0.0.1", port=port, password=secret)
    await srv.start()
    # Only the network half of the bridge is under test, so skip __init__ (it builds the Blender engine).
    bridge = BlenderHostBridge.__new__(BlenderHostBridge)
    bridge.relay_url = f"ws://127.0.0.1:{port}"
    bridge.room = "login-race"
    bridge.name = "RaceHost"
    bridge.password = secret
    bridge.tls_cert = ""
    bridge.tls_insecure = False
    bridge.host_token = ""
    bridge._inbound_queue = queue.Queue()
    bridge._outbound_queue = None
    bridge._welcomed = None
    bridge._stop_event = threading.Event()
    bridge._last_rx_time = 0.0
    task = asyncio.create_task(bridge._network_supervisor())
    try:
        while bridge._outbound_queue is None:
            await asyncio.sleep(0)
        bridge._outbound_queue.put_nowait((relay.OP_TEXT, json.dumps({"type": "scene_state", "objects": []}).encode("utf-8")))
        for _ in range(300):
            if bridge._stop_event.is_set() or not bridge._inbound_queue.empty():
                break
            await asyncio.sleep(0.01)
        assert not bridge._stop_event.is_set(), "Host sent scene traffic before welcome and was rejected"
        assert bridge._inbound_queue.get_nowait().get("type") == "sync_request", "Host never received welcome"
    finally:
        bridge._stop_event.set()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await srv.stop()


def main() -> int:
    asyncio.run(_run_auth_tests())
    asyncio.run(_run_avatar_and_kick_tests())
    asyncio.run(_run_cloud_multi_room_tests())
    asyncio.run(_run_p5_te_atomic_lease_and_sbva())
    asyncio.run(_run_p5_th8_fuzz_and_sanitization())
    asyncio.run(_run_audit_section5_relay_tests())
    asyncio.run(_run_gui_handoff_relay_tests())
    asyncio.run(_run_p0_f3_and_p1_lease_host_guards())
    asyncio.run(_run_p0_prehost_auth_revocation())
    asyncio.run(_run_p0_texture_cache_pruning_and_cap())
    asyncio.run(_run_p1_burst_and_idle_timeout())
    asyncio.run(_run_p1_security_races_and_rate_limits())
    asyncio.run(_run_fresh_eyes_review_regressions())
    asyncio.run(_run_host_outbound_before_welcome())
    print("RELAY AUTH TEST: ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
