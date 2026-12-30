#!/usr/bin/env python3
"""
SpatialBlend Blender Host Worker (Outbound WebSocket Client <-> Blender bpy Main Thread).

Runs inside Blender GUI (`blender --python host_worker.py`) for live bidirectional VR <-> Desktop Blender sync, OR headless (`blender --background --python host_worker.py`).

Features:
  - Zero third-party Python dependencies (pure stdlib asyncio RFC-6455 ws:// & wss:// client)
  - Thread-safe command queue bridging network thread <-> Blender main thread
  - Bidirectional GUI Live Sync: edits made directly in Desktop Blender (sculpt, modifiers,
    shaders, cameras, lights, rigs) automatically stream back to VR & remote guests
  - Streams `render_result` base64 PNG previews back to VR hand menus on `render_still`
"""

from __future__ import annotations

import argparse
import asyncio
import atexit
import base64
import hashlib
import hmac
import json
import logging
import math
import os
import queue
import secrets
import signal
import ssl
import struct
import sys
import threading
import time
from typing import Any
from urllib.parse import urlparse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from mesh_ops import BlenderMeshEngine, HAS_BPY
from window_portal import capture_hwnd_sbvp, find_blender_hwnds, send_portal_input

if HAS_BPY:
    import bpy

PROTOCOL_VERSION = 1
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA

MAX_PAYLOAD_BYTES = 32 * 1024 * 1024
RECV_IDLE_TIMEOUT_SEC = 35.0
TERMINAL_ERROR_CODES: frozenset[str] = frozenset({"host_replaced", "auth_failed", "host_forbidden"})
TERMINAL_CLOSE_CODES: frozenset[int] = frozenset({4000, 4001, 4003})

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("spatialblend.host")


# ---------------------------------------------------------------------------
# Zero-Dependency Stdlib RFC-6455 WebSocket Client (ws:// and wss://)
# ---------------------------------------------------------------------------

def mask_payload(payload: bytes, mask_key: bytes) -> bytes:
    n = len(payload)
    if n == 0:
        return b""
    full_mask = (mask_key * ((n // 4) + 1))[:n]
    masked_int = int.from_bytes(payload, "big") ^ int.from_bytes(full_mask, "big")
    return masked_int.to_bytes(n, "big")


def encode_client_frame(opcode: int, payload: bytes) -> bytes:
    first_byte = 0x80 | (opcode & 0x0F)
    length = len(payload)
    mask_key = secrets.token_bytes(4)
    if length < 126:
        header = struct.pack("!BB", first_byte, 0x80 | length)
    elif length < 65536:
        header = struct.pack("!BBH", first_byte, 0x80 | 126, length)
    else:
        header = struct.pack("!BBQ", first_byte, 0x80 | 127, length)
    return header + mask_key + mask_payload(payload, mask_key)


class AsyncWebSocketClient:
    """Minimal RFC-6455 async WebSocket client with zero third-party deps."""

    def __init__(self, url: str, tls_cert: str = "", tls_insecure: bool = False) -> None:
        self.url = url
        self.tls_cert = tls_cert.strip()
        self.tls_insecure = tls_insecure
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.closed = True
        self._write_lock = asyncio.Lock()
        self.last_close_code: int | None = None
        self.last_close_reason: str = ""
        self.last_rx_time: float = 0.0

    async def connect(self) -> None:
        parsed = urlparse(self.url)
        scheme = parsed.scheme.lower()
        if scheme not in ("ws", "wss"):
            raise ValueError(f"Unsupported URL scheme '{scheme}'; use ws:// or wss://")

        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if scheme == "wss" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        ssl_ctx: ssl.SSLContext | None = None
        if scheme == "wss":
            ssl_ctx = ssl.create_default_context()
            if self.tls_cert:
                ssl_ctx.load_verify_locations(cafile=self.tls_cert)
                ssl_ctx.check_hostname = False
            elif self.tls_insecure:
                ssl_ctx.check_hostname = False
                ssl_ctx.verify_mode = ssl.CERT_NONE
        self.reader, self.writer = await asyncio.wait_for(
            asyncio.open_connection(host, port, ssl=ssl_ctx),
            timeout=10.0,
        )

        ws_key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        host_header = f"{host}:{port}" if parsed.port else host
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {ws_key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"\r\n"
        ).encode("ascii")
        self.writer.write(request)
        await self.writer.drain()

        raw_resp = await asyncio.wait_for(self.reader.readuntil(b"\r\n\r\n"), timeout=10.0)
        lines = raw_resp.decode("iso-8859-1", errors="replace").split("\r\n")
        if not lines or "101" not in lines[0]:
            raise ConnectionError(f"WebSocket upgrade rejected: {lines[0] if lines else 'empty'}")

        resp_headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                resp_headers[k.strip().lower()] = v.strip()

        expected_accept = base64.b64encode(
            hashlib.sha1((ws_key + WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        if resp_headers.get("sec-websocket-accept") != expected_accept:
            raise ConnectionError("Invalid Sec-WebSocket-Accept from server")

        self.closed = False
        self.last_close_code = None
        self.last_close_reason = ""
        self.last_rx_time = time.monotonic()

    async def send_frame(self, opcode: int, payload: bytes) -> None:
        if self.closed or self.writer is None:
            return
        frame = encode_client_frame(opcode, payload)
        async with self._write_lock:
            if self.closed or self.writer is None:
                return
            self.writer.write(frame)
            await self.writer.drain()

    async def send_json(self, obj: dict[str, Any]) -> None:
        data = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        await self.send_frame(OP_TEXT, data)

    async def send_binary(self, data: bytes) -> None:
        await self.send_frame(OP_BINARY, data)

    async def recv_message(self) -> tuple[int, bytes]:
        if self.reader is None or self.closed:
            raise ConnectionError("WebSocket is not connected")

        fragments: list[bytes] = []
        message_opcode: int | None = None

        while True:
            hdr = await self.reader.readexactly(2)
            b1, b2 = hdr[0], hdr[1]
            fin = bool(b1 & 0x80)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F

            if length == 126:
                length = struct.unpack("!H", await self.reader.readexactly(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", await self.reader.readexactly(8))[0]

            if length > MAX_PAYLOAD_BYTES:
                raise ConnectionError("Incoming frame exceeds max payload size")

            mask_key = await self.reader.readexactly(4) if masked else b""
            payload = await self.reader.readexactly(length) if length > 0 else b""
            if masked:
                payload = mask_payload(payload, mask_key)

            self.last_rx_time = time.monotonic()

            if opcode == OP_CLOSE:
                if len(payload) >= 2:
                    self.last_close_code = struct.unpack("!H", payload[:2])[0]
                    self.last_close_reason = payload[2:].decode("utf-8", errors="replace")
                self.closed = True
                raise ConnectionError(f"Server closed WebSocket (code={self.last_close_code})")
            if opcode == OP_PING:
                await self.send_frame(OP_PONG, payload)
                continue
            if opcode == OP_PONG:
                continue

            if opcode in (OP_TEXT, OP_BINARY):
                message_opcode = opcode
                fragments = [payload]
            elif opcode == OP_CONT and message_opcode is not None:
                fragments.append(payload)

            if fin and message_opcode is not None:
                return message_opcode, b"".join(fragments)

    async def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            if self.writer is not None:
                self.writer.write(encode_client_frame(OP_CLOSE, struct.pack("!H", 1000)))
                await self.writer.drain()
                self.writer.close()
                await self.writer.wait_closed()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Host Bridge: Async Network Thread <-> Blender Main Thread + Live GUI Sync
# ---------------------------------------------------------------------------

class BlenderHostBridge:
    """Bridges outbound WebSocket traffic with Blender's single-threaded bpy core."""

    GUI_SYNC_DEBOUNCE_SEC = 0.14
    DRAG_STATE_INTERVAL_SEC: float = 0.1

    def __init__(
        self,
        relay_url: str,
        room: str,
        name: str,
        keep_scene: bool = False,
        password: str = "",
        tls_cert: str = "",
        tls_insecure: bool = False,
        host_token: str = "",
    ) -> None:
        self.relay_url = relay_url
        self.room = room
        self.name = name
        self.password = password
        self.tls_cert = tls_cert.strip()
        self.tls_insecure = tls_insecure
        self.host_token = host_token.strip()
        self.engine = BlenderMeshEngine(keep_default_scene=keep_scene)

        self._inbound_queue: queue.Queue[dict[str, Any]] = queue.Queue()
        self._outbound_queue: asyncio.Queue[tuple[int, bytes]] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._supervisor_task: asyncio.Task[Any] | None = None
        self._stop_event = threading.Event()
        self._net_thread: threading.Thread | None = None
        self._last_rx_time: float = 0.0

        # Bidirectional Desktop Blender GUI dirty tracking
        self._applying_remote_cmd = False
        self._gui_dirty_objects: set[str] = set()
        self._gui_scene_dirty = False
        self._gui_last_edit_time = 0.0

        # Mid-drag scene_state throttle (see _is_drag_step)
        self._last_drag_state_time = 0.0
        self._drag_state_pending = False
        self._last_context_sig: tuple[Any, ...] = ()
        self._last_context_poll_time = 0.0
        self._depsgraph_handler: Any = None
        self._gui_timer_cb: Any = None

        # Floating Blender Window Portal streaming state (Milestone 4)
        self._portal_active = False
        self._portal_hwnd: int = 0
        self._portal_fps: float = 8.0
        self._portal_max_width: int = 864
        self._portal_thread: threading.Thread | None = None
        self._portal_owner_peer_id: str = ""
        self._portal_gen: int = 0
        self._portal_stop_ev: threading.Event | None = None
        self._portal_lock = threading.Lock()

    def start_network_thread(self) -> None:
        self._net_thread = threading.Thread(
            target=self._run_asyncio_thread,
            name="SpatialBlendHostNet",
            daemon=True,
        )
        self._net_thread.start()

    def _stop_portal_capture(self) -> None:
        with self._portal_lock:
            self._portal_active = False
            self._portal_gen += 1
            self._portal_owner_peer_id = ""
            ev = self._portal_stop_ev
            self._portal_stop_ev = None
            if ev is not None:
                ev.set()

    def _unregister_depsgraph_handler(self) -> None:
        handler = self._depsgraph_handler
        self._depsgraph_handler = None
        if HAS_BPY and handler is not None:
            try:
                if handler in bpy.app.handlers.depsgraph_update_post:
                    bpy.app.handlers.depsgraph_update_post.remove(handler)
            except Exception:
                pass

    def stop(self) -> None:
        self._stop_event.set()
        self._stop_portal_capture()
        if hasattr(self.engine, "render_ops"):
            try:
                self.engine.render_ops.shutdown()
            except Exception as exc:
                logger.warning("Failed shutting down render_ops: %s", exc)
        on_main = threading.current_thread() is threading.main_thread()
        if on_main:
            self._unregister_depsgraph_handler()
        loop = self._loop
        if loop is not None and loop.is_running():
            def _cancel_supervisor() -> None:
                if self._supervisor_task is not None and not self._supervisor_task.done():
                    self._supervisor_task.cancel()

            try:
                loop.call_soon_threadsafe(_cancel_supervisor)
            except RuntimeError:
                pass
        if on_main and self._net_thread is not None and self._net_thread.is_alive():
            self._net_thread.join(timeout=1.5)

    def _enqueue_outbound(self, opcode: int, payload: bytes) -> None:
        if self._loop is None or self._outbound_queue is None or self._stop_event.is_set():
            return

        def _put() -> None:
            if self._outbound_queue is not None:
                self._outbound_queue.put_nowait((opcode, payload))

        try:
            self._loop.call_soon_threadsafe(_put)
        except RuntimeError:
            pass

    def send_json(self, obj: dict[str, Any]) -> None:
        raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        self._enqueue_outbound(OP_TEXT, raw)

    def send_binary(self, data: bytes) -> None:
        self._enqueue_outbound(OP_BINARY, data)

    def _run_asyncio_thread(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._supervisor_task = self._loop.create_task(self._network_supervisor())
            self._loop.run_until_complete(self._supervisor_task)
        except (asyncio.CancelledError, RuntimeError):
            pass
        finally:
            self._supervisor_task = None
            try:
                pending = [t for t in asyncio.all_tasks(self._loop) if not t.done()]
                for t in pending:
                    t.cancel()
                if pending:
                    self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            except Exception:
                pass
            self._loop.close()

    async def _network_supervisor(self) -> None:
        backoff = 1.0
        while not self._stop_event.is_set():
            client = AsyncWebSocketClient(
                self.relay_url,
                tls_cert=self.tls_cert,
                tls_insecure=self.tls_insecure,
            )
            self._outbound_queue = asyncio.Queue()
            try:
                logger.info("Connecting Blender host to %s (room='%s')...", self.relay_url, self.room)
                await client.connect()
                backoff = 1.0
                self._last_rx_time = time.monotonic()

                hello_payload: dict[str, Any] = {
                    "type": "hello",
                    "protocol_version": PROTOCOL_VERSION,
                    "role": "host",
                    "room": self.room,
                    "name": self.name,
                }
                if self.password:
                    from urllib.parse import urlparse
                    parsed_url = urlparse(self.relay_url)
                    host_name = (parsed_url.hostname or "").lower()
                    if parsed_url.scheme == "wss" or host_name in ("127.0.0.1", "localhost", "::1"):
                        hello_payload["room_password"] = self.password
                    else:
                        logger.warning(
                            "Omitting room_password in hello over non-loopback ws://; "
                            "HMAC auth challenge will still answer existing passworded rooms "
                            "(use wss:// to configure a new per-room password)."
                        )
                if self.host_token:
                    hello_payload["host_token"] = self.host_token
                await client.send_json(hello_payload)

                sender_task = asyncio.create_task(self._sender_loop(client))
                heartbeat_task = asyncio.create_task(self._heartbeat_loop(client))
                try:
                    await self._receiver_loop(client)
                finally:
                    sender_task.cancel()
                    heartbeat_task.cancel()
                    await asyncio.gather(sender_task, heartbeat_task, return_exceptions=True)
                    await client.close()

            except asyncio.CancelledError:
                break
            except Exception as exc:
                if client.last_close_code in TERMINAL_CLOSE_CODES:
                    logger.error(
                        "Stopping host worker due to terminal relay close code %s (%s)",
                        client.last_close_code,
                        client.last_close_reason,
                    )
                    self._stop_event.set()
                    break
                if self._stop_event.is_set():
                    break
                logger.warning("Relay connection lost (%s); reconnecting in %.1fs...", exc, backoff)
                try:
                    await asyncio.sleep(backoff)
                except asyncio.CancelledError:
                    break
                backoff = min(backoff * 1.7, 15.0)

    async def _sender_loop(self, client: AsyncWebSocketClient) -> None:
        assert self._outbound_queue is not None
        while not self._stop_event.is_set() and not client.closed:
            opcode, payload = await self._outbound_queue.get()
            await client.send_frame(opcode, payload)

    async def _heartbeat_loop(self, client: AsyncWebSocketClient) -> None:
        while not self._stop_event.is_set() and not client.closed:
            await asyncio.sleep(15.0)
            try:
                await client.send_json({"type": "ping", "t": time.time()})
            except Exception:
                break

    async def _receiver_loop(self, client: AsyncWebSocketClient) -> None:
        while not self._stop_event.is_set() and not client.closed:
            try:
                opcode, raw = await asyncio.wait_for(
                    client.recv_message(),
                    timeout=RECV_IDLE_TIMEOUT_SEC,
                )
            except asyncio.TimeoutError:
                logger.warning("Relay receive timeout (%.1fs idle); closing to reconnect.", RECV_IDLE_TIMEOUT_SEC)
                raise ConnectionError("Relay heartbeat/receive timeout")
            self._last_rx_time = time.monotonic()
            if opcode != OP_TEXT:
                continue
            try:
                msg = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue

            mtype = msg.get("type")
            if mtype == "pong":
                continue
            if mtype == "auth_required":
                nonce = str(msg.get("nonce", ""))
                if not self.password:
                    logger.error("Relay requires a host password (--password / SPATIALBLEND_PASSWORD)")
                proof = hmac.new(
                    self.password.encode("utf-8"),
                    f"{nonce}:{self.room}:host".encode("utf-8"),
                    hashlib.sha256,
                ).hexdigest()
                await client.send_json({"type": "auth", "proof": proof})
            elif mtype == "welcome":
                logger.info(
                    "Connected to room '%s' as host id=%s (peers=%d)",
                    msg.get("room"),
                    msg.get("peer_id"),
                    len(msg.get("peers") or []),
                )
                self._inbound_queue.put({"type": "sync_request", "reason": "initial_connect"})
            elif mtype in ("cmd", "sync_request", "peer_left", "peer_kicked"):
                self._inbound_queue.put(msg)
            elif mtype == "error":
                code = str(msg.get("code") or "").strip().lower()
                logger.error("Relay error [%s]: %s", code, msg.get("message"))
                if code in TERMINAL_ERROR_CODES:
                    logger.error("Stopping host worker due to terminal relay error '%s'", code)
                    self._stop_event.set()
                    return

    # ------------------------------------------------------------------
    # Blender Main-Thread Command Processor
    # ------------------------------------------------------------------

    def process_pending_on_main_thread(self, max_items: int = 16) -> int:
        processed = 0
        while processed < max_items:
            try:
                msg = self._inbound_queue.get_nowait()
            except queue.Empty:
                break
            try:
                self._handle_main_thread_msg(msg)
            except Exception as exc:
                logger.exception("Unhandled error handling main-thread message: %s", exc)
            processed += 1

        # Poll live Blender mode / active object / edit select mode changes (GUI or Blender MCP!)
        now_m = time.monotonic()
        if (now_m - self._last_context_poll_time) >= 0.15 and not self._applying_remote_cmd:
            self._last_context_poll_time = now_m
            self._poll_blender_context_change()

        # Send the scene_state held back by the drag throttle once its interval has passed.
        if self._drag_state_pending and (now_m - self._last_drag_state_time) >= self.DRAG_STATE_INTERVAL_SEC:
            self._last_drag_state_time = now_m
            self._drag_state_pending = False
            self.send_json(self.engine.build_scene_state())

        # Flush any debounced edits made directly inside Desktop Blender GUI back to VR.
        if self._gui_scene_dirty and (time.monotonic() - self._gui_last_edit_time) >= self.GUI_SYNC_DEBOUNCE_SEC:
            self._flush_gui_edits()

        # Phase 5.4: Cooperative stepped physics bake tick (1-2 frames/tick, never blocks WebSocket)
        if self.engine.physics_ops.is_baking():
            dirty_phys, phys_evt = self.engine.physics_ops.tick_bake_step()
            if dirty_phys:
                self.engine.revision += 1
            if phys_evt is not None:
                self.send_json(phys_evt)
            for pname in dirty_phys:
                pobj = bpy.data.objects.get(pname)
                if pobj is not None and pobj.type == "MESH":
                    self.send_binary(self.engine.serialize_object_mesh(pobj))
            if phys_evt is not None and not phys_evt.get("active", True):
                self.send_json(self.engine.build_scene_state())
                self.send_json(self.engine.anim_ops.build_timeline_state())

        # Phase 5.5C: Drain non-blocking subprocess render queue progress & SBTX result packets
        for kind, payload in self.engine.render_ops.poll_events():
            if kind == "json":
                self.send_json(payload)
            elif kind == "binary":
                self.send_binary(payload)

        return processed

    def _poll_blender_context_change(self) -> None:
        """Detect live Blender mode, active object, or select-mode switches and broadcast immediately."""
        ctx = self.engine._build_blender_context_state()
        scene = self.engine._scene()
        sig = (
            ctx.get("active_object", ""),
            ctx.get("active_mode", ""),
            ctx.get("edit_select_mode", ""),
            ctx.get("ui_context_mode", ""),
            int(scene.frame_current),
        )
        if sig == self._last_context_sig:
            return
        self._last_context_sig = sig
        self.send_json(self.engine.build_scene_state())
        active_name = str(ctx.get("active_object", ""))
        active_mode = str(ctx.get("active_mode", ""))
        if active_name and ("EDIT" in active_mode or "WEIGHT" in active_mode):
            aobj = bpy.data.objects.get(active_name)
            if aobj is not None and aobj.type == "MESH":
                self.send_binary(self.engine.serialize_object_topology(aobj))

    def _flush_gui_edits(self) -> None:
        dirty = list(self._gui_dirty_objects)
        self._gui_dirty_objects.clear()
        self._gui_scene_dirty = False
        self.engine.revision += 1

        self.send_json(self.engine.build_scene_state())
        if dirty:
            for name in dirty:
                obj = bpy.data.objects.get(name)
                if obj is not None and obj.type == "MESH" and obj.name in self.engine._scene().objects:
                    self.send_binary(self.engine.serialize_object_mesh(obj))
        else:
            for obj in self.engine._get_mesh_objects():
                self.send_binary(self.engine.serialize_object_mesh(obj))

    def _publish_full_scene(self, removed: list[str] | None = None, sender_id: str = "") -> None:
        t0 = time.perf_counter()
        state = self.engine.build_scene_state(removed=removed)
        if sender_id:
            state["sender_id"] = sender_id
        self.send_json(state)
        count = 0
        total_bytes = 0
        for obj in self.engine._get_mesh_objects():
            pkt = self.engine.serialize_object_mesh(obj)
            self.send_binary(pkt)
            count += 1
            total_bytes += len(pkt)
            if obj.name in self.engine._edit_mode_objects and obj.type == "MESH":
                tpkt = self.engine.serialize_object_topology(obj)
                self.send_binary(tpkt)
                total_bytes += len(tpkt)
            tex_res = self.engine.uv_paint.serialize_object_image_texture(obj)
            if tex_res is not None:
                sbtx_meta, sbtx_pkt = tex_res
                self.send_json(sbtx_meta)
                self.send_binary(sbtx_pkt)
                total_bytes += len(sbtx_pkt)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        logger.info("Published full scene (%d meshes, %.1f KiB) in %.2f ms", count, total_bytes / 1024.0, dt_ms)

    @staticmethod
    def _is_drag_step(op: str, params: dict[str, Any]) -> bool:
        """Uncommitted step of an object drag. The releasing command always has record_undo=True."""
        return op in ("transform", "transform_multi") and not bool(params.get("record_undo", True))

    def _handle_main_thread_msg(self, msg: dict[str, Any]) -> None:
        mtype = msg.get("type")
        if mtype == "sync_request":
            self._publish_full_scene()
            return
        if mtype in ("peer_kicked", "peer_left"):
            pid = str(msg.get("peer_id") or "")
            if pid and hasattr(self.engine, "_active_drag_op"):
                self.engine._active_drag_op = ""
            if hasattr(self.engine, "_open_drag_undo") and isinstance(self.engine._open_drag_undo, set):
                self.engine._open_drag_undo.clear()
            if self._portal_active and (not self._portal_owner_peer_id or not pid or pid == self._portal_owner_peer_id):
                self._stop_portal_capture()
            logger.info("Cleared transient state for departed peer '%s' (%s)", pid, mtype)
            return
        if mtype != "cmd":
            return

        t0 = time.perf_counter()
        req_id = str(msg.get("req_id") or "")
        sender_id = str(msg.get("sender_id") or "")
        op = str(msg.get("op") or "").strip().lower()
        object_id = str(msg.get("object_id") or "")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

        # Milestone 4: Floating Live Blender Window Portal commands
        if op == "portal_start":
            try:
                raw_win_idx = int(params.get("window_index", 0))
                raw_fps = float(params.get("fps", 8.0))
                raw_max_w = int(params.get("max_width", 864))
                if not math.isfinite(raw_fps):
                    raise ValueError("fps must be finite")
            except (TypeError, ValueError, OverflowError) as exc:
                self.send_json({
                    "type": "cmd_ack",
                    "req_id": req_id,
                    "sender_id": sender_id,
                    "ok": False,
                    "op": "portal_start",
                    "object_id": "",
                    "message": f"Invalid portal_start parameters: {exc}",
                    "revision": self.engine.revision,
                })
                return
            hwnds = find_blender_hwnds()
            if bpy.app.background or not hwnds:
                self.send_json({
                    "type": "cmd_ack",
                    "req_id": req_id,
                    "sender_id": sender_id,
                    "ok": False,
                    "op": "portal_start",
                    "object_id": "",
                    "message": "Blender GUI window not available (launch Blender without --background for Live Portal)",
                    "revision": self.engine.revision,
                })
                return
            win_idx = min(max(0, raw_win_idx), len(hwnds) - 1)
            sel_hwnd, sel_title = hwnds[win_idx]
            fps_val = max(2.0, min(15.0, raw_fps))
            max_w_val = max(320, min(1280, raw_max_w))
            with self._portal_lock:
                if self._portal_stop_ev is not None:
                    self._portal_stop_ev.set()
                self._portal_gen += 1
                gen = self._portal_gen
                stop_ev = threading.Event()
                self._portal_stop_ev = stop_ev
                self._portal_hwnd = sel_hwnd
                self._portal_fps = fps_val
                self._portal_max_width = max_w_val
                self._portal_owner_peer_id = sender_id
                self._portal_active = True
                self._portal_thread = threading.Thread(
                    target=self._portal_capture_loop,
                    args=(gen, stop_ev, sel_hwnd, fps_val, max_w_val),
                    name=f"SBWindowPortal-{gen}",
                    daemon=True,
                )
                self._portal_thread.start()
            self.send_json({
                "type": "cmd_ack",
                "req_id": req_id,
                "sender_id": sender_id,
                "ok": True,
                "op": "portal_start",
                "object_id": "",
                "message": f"Streaming live Blender window '{sel_title}' to VR portal",
                "revision": self.engine.revision,
            })
            return

        if op == "portal_stop":
            self._stop_portal_capture()
            self.send_json({
                "type": "cmd_ack",
                "req_id": req_id,
                "sender_id": sender_id,
                "ok": True,
                "op": "portal_stop",
                "object_id": "",
                "message": "Closed live Blender window portal",
                "revision": self.engine.revision,
            })
            return

        if op == "portal_input":
            try:
                p_action = str(params.get("action", "move"))
                p_u = float(params.get("u", 0.5))
                p_v = float(params.get("v", 0.5))
                p_btn = str(params.get("button", "left"))
                p_wheel = int(params.get("wheel_delta", 0))
                if not (math.isfinite(p_u) and math.isfinite(p_v)):
                    raise ValueError("portal_input coordinates must be finite")
            except (TypeError, ValueError, OverflowError) as exc:
                self.send_json({
                    "type": "cmd_ack",
                    "req_id": req_id,
                    "sender_id": sender_id,
                    "ok": False,
                    "op": "portal_input",
                    "object_id": "",
                    "message": f"Invalid portal_input parameters: {exc}",
                    "revision": self.engine.revision,
                })
                return
            if self._portal_hwnd:
                try:
                    send_portal_input(self._portal_hwnd, p_action, p_u, p_v, p_btn, p_wheel)
                except Exception as exc:
                    logger.warning("send_portal_input error: %s", exc)
            return

        self._applying_remote_cmd = True
        try:
            cmd_params = {k: v for k, v in params.items() if k not in ("_sender_id", "_sender_is_host", "sender_is_host")}
            cmd_params["_sender_id"] = sender_id
            cmd_params["_sender_is_host"] = bool(msg.get("sender_is_host", False))
            result = self.engine.execute_command(op, object_id, cmd_params)
        except Exception as exc:
            logger.exception("Unhandled exception executing op=%s obj='%s': %s", op, object_id, exc)
            self.send_json({
                "type": "cmd_ack",
                "req_id": req_id,
                "sender_id": sender_id,
                "ok": False,
                "op": op,
                "object_id": object_id,
                "message": f"Host error in '{op}': {exc}",
                "revision": self.engine.revision,
            })
            return
        finally:
            self._applying_remote_cmd = False

        err_str = result.error if isinstance(result.error, str) else ""
        ack_msg = result.message or err_str
        ack_payload: dict[str, Any] = {
            "type": "cmd_ack",
            "req_id": req_id,
            "sender_id": sender_id,
            "ok": result.ok,
            "op": result.op or op,
            "object_id": result.object_id,
            "message": ack_msg,
            "revision": result.revision,
        }
        if err_str:
            ack_payload["error"] = err_str
        if result.data is not None:
            try:
                ack_payload["data"] = json.loads(json.dumps(result.data, default=str))
            except Exception:
                ack_payload["data"] = str(result.data)
        self.send_json(ack_payload)

        if not result.ok:
            logger.warning("Command '%s' on '%s' rejected: %s", op, object_id, result.message)
            return

        for extra in result.extra_events:
            extra_msg = dict(extra)
            extra_msg.setdefault("sender_id", sender_id)
            self.send_json(extra_msg)

        if op == "prepare_gui_handoff":
            hdata = result.data if isinstance(result.data, dict) else {}
            if bool(hdata.get("shutdown", True)):
                logger.info("GUI handoff prepared; scheduling clean host shutdown.")
                self._schedule_handoff_shutdown(0.25)
            return

        if result.full_sync:
            self._publish_full_scene(removed=result.removed_objects, sender_id=sender_id)
        else:
            # Drags stream at ~25 Hz, but every scene_state describes the whole scene, so limit those.
            now_m = time.monotonic()
            hold_state = (
                self._is_drag_step(op, params)
                and (now_m - self._last_drag_state_time) < self.DRAG_STATE_INTERVAL_SEC
            )
            self._drag_state_pending = hold_state
            if not hold_state:
                self._last_drag_state_time = now_m
                sc_state = self.engine.build_scene_state(removed=result.removed_objects)
                if sender_id:
                    sc_state["sender_id"] = sender_id
                self.send_json(sc_state)
            for dirty_name in result.dirty_objects:
                obj = bpy.data.objects.get(dirty_name)
                if obj is not None and obj.type in ("MESH", "CURVE"):
                    self.send_binary(self.engine.serialize_object_mesh(obj))

        # Stream SBTP v1 Edit-Mode topology packets for any active Edit-Mode / Weight-Paint objects
        for topo_name in result.topology_objects:
            tobj = bpy.data.objects.get(topo_name)
            if tobj is not None and tobj.type == "MESH":
                self.send_binary(self.engine.serialize_object_topology(tobj))

        # Phase 5: Stream any binary SBTX texture / tile / render / HDRI packets
        for bpkt in result.extra_binary_packets:
            self.send_binary(bpkt)

        dt_ms = (time.perf_counter() - t0) * 1000.0
        logger.info("Executed op=%s obj='%s' rev=%d in %.2f ms -> %s", result.op, result.object_id, result.revision, dt_ms, result.message)

    def _schedule_handoff_shutdown(self, delay_sec: float = 0.25) -> None:
        """Flush queued WebSocket frames, then stop the bridge and exit GUI Blender cleanly."""
        self._stop_portal_capture()

        def _delayed_stop() -> None:
            time.sleep(delay_sec)
            self.stop()

        threading.Thread(
            target=_delayed_stop,
            name="SpatialBlendHandoffShutdown",
            daemon=True,
        ).start()

        if HAS_BPY and not bpy.app.background:
            def _quit_blender() -> None:
                try:
                    bpy.ops.wm.quit_blender()
                except Exception as exc:
                    logger.warning("quit_blender failed during handoff: %s", exc)
                return None

            try:
                bpy.app.timers.register(
                    _quit_blender,
                    first_interval=delay_sec + 0.05,
                    persistent=False,
                )
            except Exception as exc:
                logger.warning("Failed to register handoff quit timer: %s", exc)

    def _portal_capture_loop(
        self,
        gen: int,
        stop_ev: threading.Event,
        hwnd: int,
        fps: float,
        max_width: int,
    ) -> None:
        while (
            not stop_ev.is_set()
            and not self._stop_event.is_set()
            and self._portal_active
            and self._portal_gen == gen
        ):
            t0 = time.monotonic()
            frame = capture_hwnd_sbvp(hwnd, max_width=max_width)
            if frame is not None and not stop_ev.is_set():
                self.send_binary(frame)
            elapsed = time.monotonic() - t0
            sleep_t = max(0.02, (1.0 / max(1.0, fps)) - elapsed)
            stop_ev.wait(timeout=sleep_t)

    def run_forever_background(self) -> None:
        logger.info("Running in headless --background mode (Ctrl+C to stop)")

        def _handle_sig(_signum: int, _frame: Any) -> None:
            self.stop()

        for sig_name in ("SIGINT", "SIGTERM"):
            sig = getattr(signal, sig_name, None)
            if sig is not None:
                try:
                    signal.signal(sig, _handle_sig)
                except ValueError:
                    pass

        try:
            while not self._stop_event.is_set():
                try:
                    msg = self._inbound_queue.get(timeout=0.02)
                    try:
                        self._handle_main_thread_msg(msg)
                    except Exception as exc:
                        logger.exception("Unhandled host message error: %s", exc)
                except queue.Empty:
                    pass
                try:
                    self.process_pending_on_main_thread(max_items=32)
                except Exception as exc:
                    logger.exception("Unhandled main-thread tick error: %s", exc)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
            logger.info("Blender host worker shut down cleanly")

    def register_gui_timer(self) -> None:
        """Non-blocking main-thread timer + depsgraph watcher for live Desktop Blender <-> VR sync."""
        logger.info("Running inside Blender GUI (live bidirectional Desktop <-> VR sync enabled)")

        @bpy.app.handlers.persistent
        def _on_depsgraph_update(_scene: Any, depsgraph: Any) -> None:
            if self._applying_remote_cmd or self._stop_event.is_set():
                return
            changed = False
            for upd in depsgraph.updates:
                id_data = upd.id
                if isinstance(id_data, bpy.types.Object):
                    if id_data.type == "MESH":
                        self._gui_dirty_objects.add(id_data.name)
                    elif id_data.type == "ARMATURE":
                        for skinned in self.engine.rig_ops._find_skinned_children(id_data):
                            self._gui_dirty_objects.add(skinned)
                    changed = True
                elif isinstance(id_data, (bpy.types.Mesh, bpy.types.Material, bpy.types.Camera, bpy.types.Light, bpy.types.Armature)):
                    changed = True
            if changed:
                self._gui_scene_dirty = True
                self._gui_last_edit_time = time.monotonic()

        self._unregister_depsgraph_handler()
        self._depsgraph_handler = _on_depsgraph_update
        if _on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
            bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph_update)

        def _timer_callback() -> float | None:
            if self._stop_event.is_set():
                self._unregister_depsgraph_handler()
                return None
            try:
                self.process_pending_on_main_thread(max_items=16)
            except Exception as exc:
                logger.exception("Unhandled GUI timer callback error: %s", exc)
            return 0.01

        self._gui_timer_cb = _timer_callback
        bpy.app.timers.register(_timer_callback, first_interval=0.05, persistent=True)


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    argv = sys.argv
    user_argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser(description="SpatialBlend Blender Host Worker")
    parser.add_argument("--relay", default=os.environ.get("SPATIALBLEND_RELAY", "ws://127.0.0.1:8765"))
    parser.add_argument("--room", default=os.environ.get("SPATIALBLEND_ROOM", "studio-1"))
    parser.add_argument("--name", default=os.environ.get("SPATIALBLEND_HOST_NAME", "BlenderHost"))
    parser.add_argument("--password", default=os.environ.get("SPATIALBLEND_PASSWORD", ""))
    parser.add_argument("--host-token", default=os.environ.get("SPATIALBLEND_HOST_TOKEN", ""))
    parser.add_argument("--tls-cert", default=os.environ.get("SPATIALBLEND_TLS_CERT", ""))
    parser.add_argument(
        "--tls-insecure",
        action="store_true",
        default=os.environ.get("SPATIALBLEND_TLS_INSECURE", "").strip().lower() in ("1", "true", "yes"),
    )
    parser.add_argument("--keep-scene", action="store_true")
    parser.add_argument("--handoff-cleanup", default="")
    parser.add_argument("--original-filepath", default="")
    parser.add_argument("--log-level", default=os.environ.get("SPATIALBLEND_LOG_LEVEL", "INFO"), choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser.parse_args(user_argv)


_ACTIVE_BRIDGE: BlenderHostBridge | None = None


def main() -> None:
    global _ACTIVE_BRIDGE
    args = _parse_args()
    logging.getLogger().setLevel(getattr(logging, args.log_level))

    if not HAS_BPY:
        logger.error("bpy module not found. Launch via Blender:\n  blender --python blender_host/host_worker.py -- --relay ws://127.0.0.1:8765 --room studio-1")
        sys.exit(1)

    bridge = BlenderHostBridge(
        relay_url=args.relay,
        room=args.room,
        name=args.name,
        keep_scene=args.keep_scene,
        password=args.password,
        tls_cert=args.tls_cert,
        tls_insecure=args.tls_insecure,
        host_token=args.host_token,
    )
    _ACTIVE_BRIDGE = bridge
    atexit.register(bridge.stop)

    from file_ops import cleanup_handoff_blend, cleanup_stale_handoff_blends, set_handoff_original_filepath

    if args.handoff_cleanup:
        if cleanup_handoff_blend(args.handoff_cleanup):
            logger.info("Cleaned up temporary handoff blend file: %s", args.handoff_cleanup)
        set_handoff_original_filepath(args.original_filepath)
    elif args.original_filepath:
        set_handoff_original_filepath(args.original_filepath)

    swept = cleanup_stale_handoff_blends()
    if swept > 0:
        logger.info("Swept %d stale handoff blend file(s) from .handoff/", swept)

    bridge.start_network_thread()

    if bpy.app.background:
        bridge.run_forever_background()
    else:
        bridge.register_gui_timer()


if __name__ == "__main__":
    main()
