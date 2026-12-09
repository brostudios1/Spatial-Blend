#!/usr/bin/env python3
"""End-to-end test for SpatialBlend Relay HMAC-SHA256 password authentication."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import socket
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "relay_server"))
sys.path.insert(0, str(ROOT / "blender_host"))

import relay  # noqa: E402
from host_worker import AsyncWebSocketClient  # noqa: E402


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
        await blender_host.send_json({"type": "hello", "protocol_version": 1, "role": "host", "room": "collab", "name": "BlenderHost"})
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

        # 6. Lease acquired by guest_vr on 'Cube', then non-host kick attempt must be rejected
        await guest_vr.send_json({"type": "lease_acquire", "object_id": "Cube"})
        lu1 = await _recv_until_type(session_host, "lease_update")
        assert lu1.get("owner_id") == w_g1["peer_id"]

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


def main() -> int:
    asyncio.run(_run_auth_tests())
    asyncio.run(_run_avatar_and_kick_tests())
    print("RELAY AUTH TEST: ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
