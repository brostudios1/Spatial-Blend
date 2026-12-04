#!/usr/bin/env python3
"""
Closed-Loop Flatscreen GPU Self-Verification Runner for SpatialBlend VR UI.

Launches:
  1. relay_server/relay.py (ephemeral port)
  2. Blender 5.3 (--background --python blender_host/host_worker.py)
  3. Godot 4.7.2 (--xr-mode off --path spatial_client --script scripts/tests/vr_ui_visual_audit.gd)
Captures real 1440x900 GPU screenshots across Object, Edit, Weight Paint, Animation, and Nodes states!
"""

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
OUT_DIR = Path(os.environ.get("SB_AUDIT_OUT_DIR", str(ROOT / "tests" / "audit_screenshots")))


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _find_blender() -> str:
    for p in [
        r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe",
        r"C:\Program Files\Blender Foundation\Blender 4.4\blender.exe",
    ]:
        if os.path.isfile(p):
            return p
    return shutil.which("blender") or "blender"


def _find_godot() -> str:
    for p in [
        r"C:\Program Files\Godot_v4.7.2-stable_win64.exe\Godot_v4.7.2-stable_win64_console.exe",
        r"C:\Program Files\Godot_v4.7.2-stable_win64.exe\Godot_v4.7.2-stable_win64.exe",
    ]:
        if os.path.isfile(p):
            return p
    return shutil.which("godot") or "godot"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    port = _find_free_port()
    relay_url = f"ws://127.0.0.1:{port}"
    room = "ui-audit-1"

    relay_proc = subprocess.Popen(
        [sys.executable, str(ROOT / "relay_server" / "relay.py"), "--host", "127.0.0.1", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    time.sleep(0.8)

    blender_exe = _find_blender()
    blender_proc = subprocess.Popen(
        [
            blender_exe,
            "--background",
            "--python",
            str(ROOT / "blender_host" / "host_worker.py"),
            "--",
            "--relay",
            relay_url,
            "--room",
            room,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    time.sleep(2.2)

    godot_exe = _find_godot()
    env = os.environ.copy()
    env["SB_RELAY_URL"] = relay_url
    env["SB_ROOM"] = room
    env["SB_AUDIT_OUT_DIR"] = str(OUT_DIR)

    # Create a minimal temporary scene wrapper that loads vr_ui_visual_audit.gd inside real GPU flatscreen mode
    tmp_tscn = ROOT / "spatial_client" / "scenes" / "_tmp_ui_audit.tscn"
    tmp_tscn.write_text(
        '[gd_scene load_steps=2 format=3]\n\n'
        '[ext_resource type="Script" path="res://scripts/tests/vr_ui_visual_audit.gd" id="1"]\n\n'
        '[node name="UIAuditRunner" type="Node"]\n'
        'script = ExtResource("1")\n',
        encoding="utf-8",
    )

    rc = 1
    try:
        res = subprocess.run(
            [
                godot_exe,
                "--xr-mode",
                "off",
                "--resolution",
                "1440x900",
                "--path",
                str(ROOT / "spatial_client"),
                "res://scenes/_tmp_ui_audit.tscn",
            ],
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

    rep = OUT_DIR / "audit_report.json"
    if rep.exists():
        data = json.loads(rep.read_text(encoding="utf-8"))
        print("\n=== UI AUDIT REPORT ===")
        print(json.dumps(data, indent=2))
        return 0 if data.get("passed") else 1
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
