#!/usr/bin/env python3
"""GPU Visual & Functional Verification Runner for SpatialBlend VR Transform Gizmos (Move / Rotate / Scale)."""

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
OUT_DIR = Path(os.environ.get("SB_GIZMO_OUT_DIR", str(ROOT / "tests" / "gizmo_screenshots")))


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
    room = "gizmo-audit-1"

    relay_proc = subprocess.Popen(
        [sys.executable, str(ROOT / "relay_server" / "relay.py"), "--host", "127.0.0.1", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    time.sleep(0.8)

    blender_proc = subprocess.Popen(
        [_find_blender(), "--background", "--python", str(ROOT / "blender_host" / "host_worker.py"), "--", "--relay", relay_url, "--room", room],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    time.sleep(2.0)

    env = os.environ.copy()
    env["SB_RELAY_URL"] = relay_url
    env["SB_ROOM"] = room
    env["SB_GIZMO_OUT_DIR"] = str(OUT_DIR)

    tmp_tscn = ROOT / "spatial_client" / "scenes" / "_tmp_gizmo_audit.tscn"
    tmp_tscn.write_text(
        '[gd_scene load_steps=2 format=3]\n\n'
        '[ext_resource type="Script" path="res://scripts/tests/vr_gizmo_audit.gd" id="1"]\n\n'
        '[node name="GizmoAuditRunner" type="Node"]\n'
        'script = ExtResource("1")\n',
        encoding="utf-8",
    )

    rc = 1
    try:
        res = subprocess.run(
            [_find_godot(), "--xr-mode", "off", "--resolution", "1440x900", "--path", str(ROOT / "spatial_client"), "res://scenes/_tmp_gizmo_audit.tscn"],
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

    rep = OUT_DIR / "gizmo_report.json"
    if rep.exists():
        data = json.loads(rep.read_text(encoding="utf-8"))
        print("\n=== GIZMO AUDIT REPORT ===")
        print(json.dumps(data, indent=2))
        return 0 if data.get("passed") else 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
