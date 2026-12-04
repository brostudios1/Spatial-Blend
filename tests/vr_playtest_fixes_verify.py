#!/usr/bin/env python3
"""GPU Visual & Functional Verification Runner for Live VR Playtest Transcript Fixes."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = Path(os.environ.get("SB_PLAYTEST_OUT_DIR", str(ROOT / "tests" / "playtest_screenshots")))


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _find_blender() -> str:
    for p in [
        r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe",
    ]:
        if os.path.isfile(p):
            return p
    return shutil.which("blender") or "blender"


def _find_godot() -> str:
    for p in [
        r"C:\Program Files\Godot_v4.7.2-stable_win64.exe\Godot_v4.7.2-stable_win64_console.exe",
    ]:
        if os.path.isfile(p):
            return p
    return shutil.which("godot") or "godot"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    port = _find_free_port()
    relay_url = f"ws://127.0.0.1:{port}"
    room = "playtest-audit-1"

    relay_log_path = OUT_DIR / "relay.log"
    blender_log_path = OUT_DIR / "blender_host.log"
    relay_log_f = open(relay_log_path, "w", encoding="utf-8")
    blender_log_f = open(blender_log_path, "w", encoding="utf-8")

    relay_proc = subprocess.Popen(
        [sys.executable, str(ROOT / "relay_server" / "relay.py"), "--host", "127.0.0.1", "--port", str(port)],
        stdout=relay_log_f,
        stderr=subprocess.STDOUT,
    )
    time.sleep(0.8)

    b_env = os.environ.copy()
    b_env["PYTHONUNBUFFERED"] = "1"
    blender_proc = subprocess.Popen(
        [_find_blender(), "--background", "--python", str(ROOT / "blender_host" / "host_worker.py"), "--", "--relay", relay_url, "--room", room],
        env=b_env,
        stdout=blender_log_f,
        stderr=subprocess.STDOUT,
    )
    time.sleep(2.0)

    env = os.environ.copy()
    env["SB_RELAY_URL"] = relay_url
    env["SB_ROOM"] = room
    env["SB_PLAYTEST_OUT_DIR"] = str(OUT_DIR)

    tmp_tscn = ROOT / "spatial_client" / "scenes" / "_tmp_playtest_audit.tscn"
    tmp_tscn.write_text(
        '[gd_scene load_steps=2 format=3]\n\n'
        '[ext_resource type="Script" path="res://scripts/tests/vr_playtest_fixes_audit.gd" id="1"]\n\n'
        '[node name="PlaytestAuditRunner" type="Node"]\n'
        'script = ExtResource("1")\n',
        encoding="utf-8",
    )

    rc = 1
    try:
        res = subprocess.run(
            [_find_godot(), "--xr-mode", "off", "--resolution", "1440x900", "--path", str(ROOT / "spatial_client"), "res://scenes/_tmp_playtest_audit.tscn"],
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        print(res.stdout)
        if res.stderr:
            print(res.stderr, file=sys.stderr)
        rc = res.returncode
    finally:
        if tmp_tscn.exists():
            tmp_tscn.unlink()
        for p in (blender_proc, relay_proc):
            try:
                p.terminate()
                p.wait(timeout=4)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        relay_log_f.close()
        blender_log_f.close()
        if rc != 0 and blender_log_path.exists():
            print("\n=== BLENDER HOST LOG (TAIL) ===")
            print("\n".join(blender_log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]))

    rep = OUT_DIR / "playtest_report.json"
    if rep.exists():
        data = json.loads(rep.read_text(encoding="utf-8"))
        print("\n=== PLAYTEST FIXES AUDIT REPORT ===")
        print(json.dumps(data, indent=2))
        return 0 if data.get("passed") else 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
