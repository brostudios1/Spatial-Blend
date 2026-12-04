#!/usr/bin/env python3
"""Cross-platform executable discovery helpers for SpatialBlend test runners."""

from __future__ import annotations

import glob
import os
import shutil
import sys


def find_blender() -> str:
    """Locate the Blender executable via BLENDER_BIN/BLENDER_EXE, PATH, or standard OS install locations."""
    for env_var in ("BLENDER_BIN", "BLENDER_EXE"):
        val = os.environ.get(env_var, "").strip()
        if val and os.path.isfile(val):
            return val

    found = shutil.which("blender")
    if found:
        return found

    if sys.platform == "darwin":
        mac_path = "/Applications/Blender.app/Contents/MacOS/Blender"
        if os.path.isfile(mac_path):
            return mac_path
    elif sys.platform == "win32":
        prog_files = os.environ.get("ProgramFiles", "")
        if prog_files:
            matches = sorted(
                glob.glob(os.path.join(prog_files, "Blender Foundation", "Blender *", "blender.exe")),
                reverse=True,
            )
            if matches:
                return matches[0]

    raise FileNotFoundError(
        "Could not locate Blender. Add `blender` to your PATH or set the BLENDER_BIN environment variable."
    )


def find_godot() -> str:
    """Locate the Godot 4 executable via GODOT_BIN/GODOT_EXE, PATH, or standard OS install locations."""
    for env_var in ("GODOT_BIN", "GODOT_EXE"):
        val = os.environ.get(env_var, "").strip()
        if val and os.path.isfile(val):
            return val

    for name in ("godot", "godot4", "godot-mono"):
        found = shutil.which(name)
        if found:
            return found

    if sys.platform == "darwin":
        mac_path = "/Applications/Godot.app/Contents/MacOS/Godot"
        if os.path.isfile(mac_path):
            return mac_path
    elif sys.platform == "win32":
        prog_files = os.environ.get("ProgramFiles", "")
        if prog_files:
            for pattern in (
                os.path.join(prog_files, "Godot*", "*console.exe"),
                os.path.join(prog_files, "Godot*", "Godot*.exe"),
            ):
                matches = sorted(glob.glob(pattern), reverse=True)
                if matches:
                    return matches[0]

    raise FileNotFoundError(
        "Could not locate Godot. Add `godot` to your PATH or set the GODOT_BIN environment variable."
    )
