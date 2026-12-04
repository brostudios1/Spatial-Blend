#!/usr/bin/env python3
"""
SpatialBlend v2 — Automated Blender 5.3 Reference Manual Stress-Test & UI Completeness Runner.

Launches the full real production stack on an isolated local port:
  1. `relay_server/relay.py`
  2. Blender 5.3 `--background --python blender_host/host_worker.py`
  3. Godot 4.7.2 `--headless --xr-mode off --path spatial_client --script scripts/tests/vr_ui_harness.gd`

All 8 canonical Blender 5.3 tutorial benchmarks execute end-to-end strictly through
the real Godot UI & VRInputRouter signals -> WebSocket (JSON + SBMS/SBTP/SBTX) ->
relay_server -> Blender 5.3 -> round-trip verification in Godot.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RELAY_SCRIPT = PROJECT_ROOT / "relay_server" / "relay.py"
HOST_WORKER = PROJECT_ROOT / "blender_host" / "host_worker.py"
GODOT_PROJECT = PROJECT_ROOT / "spatial_client"

BLENDER_CANDIDATES = [
    os.environ.get("BLENDER_EXE", ""),
    r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe",
    "blender",
]

GODOT_CANDIDATES = [
    os.environ.get("GODOT_EXE", ""),
    r"C:\Program Files\Godot_v4.7.2-stable_win64.exe\Godot_v4.7.2-stable_win64_console.exe",
    "godot",
]


def _pick_exe(candidates: list[str], label: str) -> str:
    for cand in candidates:
        if cand and os.path.isfile(cand):
            return cand
    raise FileNotFoundError(f"Could not locate {label} executable in {candidates}")


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_port_open(port: int, timeout: float = 12.0) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.4)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.15)
    return False


def _terminate_proc(proc: subprocess.Popen[str] | None, name: str) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=4.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    print(f"[SUITE] Stopped {name} (exit={proc.poll()})")


def main() -> int:
    blender_exe = _pick_exe(BLENDER_CANDIDATES, "Blender 5.3")
    godot_exe = _pick_exe(GODOT_CANDIDATES, "Godot 4.7.2")
    port = _pick_free_port()
    room = "stress-audit"
    relay_url = f"ws://127.0.0.1:{port}"

    print(f"[SUITE] Relay URL : {relay_url} (room='{room}')", flush=True)
    print(f"[SUITE] Blender   : {blender_exe}", flush=True)
    print(f"[SUITE] Godot     : {godot_exe}", flush=True)

    relay_proc: subprocess.Popen[str] | None = None
    blender_proc: subprocess.Popen[str] | None = None
    base_env = os.environ.copy()
    base_env["PYTHONUNBUFFERED"] = "1"

    try:
        # 1. Start Relay Server
        relay_proc = subprocess.Popen(
            [sys.executable, "-u", str(RELAY_SCRIPT), "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(PROJECT_ROOT),
            env=base_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if not _wait_port_open(port, timeout=10.0):
            rem = relay_proc.stdout.read() if relay_proc.stdout else ""
            print(f"[SUITE] FATAL: relay_server failed to open port (rc={relay_proc.poll()}):\n{rem}", file=sys.stderr, flush=True)
            return 2
        print("[SUITE] relay_server online.", flush=True)

        relay_host_ready = threading.Event()

        def _drain_relay() -> None:
            assert relay_proc is not None and relay_proc.stdout is not None
            for ln in relay_proc.stdout:
                txt = ln.rstrip()
                if "host" in txt.lower() and ("joined" in txt.lower() or "registered" in txt.lower() or "connected" in txt.lower()):
                    relay_host_ready.set()
                if "error" in txt.lower() or "traceback" in txt.lower():
                    print(f"  [RELAY] {txt}", flush=True)

        threading.Thread(target=_drain_relay, daemon=True).start()

        # 2. Start Blender 5.3 Headless Host Worker
        blender_cmd = [
            blender_exe,
            "--background",
            "--factory-startup",
            "--python",
            str(HOST_WORKER),
            "--",
            "--relay",
            relay_url,
            "--room",
            room,
            "--name",
            "Blender-StressHost",
        ]
        blender_proc = subprocess.Popen(
            blender_cmd,
            cwd=str(PROJECT_ROOT),
            env=base_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        blender_ready = threading.Event()

        def _drain_blender() -> None:
            assert blender_proc is not None and blender_proc.stdout is not None
            for ln in blender_proc.stdout:
                txt = ln.rstrip()
                low = txt.lower()
                if "joined" in low or "connected" in low or "sync" in low or "ready" in low or "registered" in low:
                    blender_ready.set()
                if txt and ("error" in low or "traceback" in low or "exception" in low or "spatialblend" in low or "joined" in low or "connected" in low):
                    print(f"  [BLENDER] {txt}", flush=True)

        threading.Thread(target=_drain_blender, daemon=True).start()

        # Wait non-blockingly up to 12s for Blender to connect to relay
        t0 = time.monotonic()
        while time.monotonic() - t0 < 12.0:
            if blender_proc.poll() is not None:
                print(f"[SUITE] FATAL: Blender exited early ({blender_proc.returncode})", file=sys.stderr, flush=True)
                return 3
            if blender_ready.is_set() or relay_host_ready.is_set():
                break
            time.sleep(0.15)
        time.sleep(0.5)

        # 3. Launch Godot 4.7.2 Headless Real UI-Path Stress Harness!
        env = base_env.copy()
        env["SB_RELAY_URL"] = relay_url
        env["SB_ROOM"] = room

        godot_cmd = [
            godot_exe,
            "--headless",
            "--xr-mode",
            "off",
            "--path",
            str(GODOT_PROJECT),
            "--script",
            "scripts/tests/vr_ui_harness.gd",
        ]
        print("[SUITE] Launching Godot 4.7.2 VR UI Harness...", flush=True)
        godot_proc = subprocess.Popen(
            godot_cmd,
            cwd=str(PROJECT_ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert godot_proc.stdout is not None
        for ln in godot_proc.stdout:
            print(f"  [GODOT] {ln.rstrip()}", flush=True)

        rc = godot_proc.wait(timeout=240.0)
        print(f"[SUITE] Godot harness finished with exit code {rc}", flush=True)
        return int(rc)
    finally:
        _terminate_proc(blender_proc, "Blender Host")
        _terminate_proc(relay_proc, "Relay Server")


if __name__ == "__main__":
    raise SystemExit(main())
