#!/usr/bin/env python3
"""End-to-end test for SpatialBlend Relay HMAC-SHA256 password authentication."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import socket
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

        await good_client.close()
        await host_ws.close()
    finally:
        await srv.stop()


def main() -> int:
    asyncio.run(_run_auth_tests())
    print("RELAY AUTH TEST: ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
