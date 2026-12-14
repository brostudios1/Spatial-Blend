#!/usr/bin/env python3
"""Generate GitHub Release Markdown body from CHANGELOG.md for a tagged release."""

from __future__ import annotations

import argparse
import re
from pathlib import Path


def extract_version_notes(changelog_text: str, version: str) -> str:
    pattern = rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)"
    match = re.search(pattern, changelog_text, flags=re.MULTILINE | re.DOTALL)
    if match:
        return match.group(1).strip()
    return "See [CHANGELOG.md](https://github.com/brostudios1/Spatial-Blend/blob/main/CHANGELOG.md) for full details."


def build_release_body(tag: str, changelog_path: Path) -> str:
    version = tag[1:] if tag.startswith("v") else tag
    changelog_text = changelog_path.read_text(encoding="utf-8")
    notes = extract_version_notes(changelog_text, version)
    return (
        f"> **Alpha Pre-Release (`{tag}`)** — SpatialBlend is in active alpha development "
        f"(primarily developed with Gemini) and bugs are still being worked out.\n\n"
        f"### Quick Start (No Godot or Python Install Required)\n"
        f"1. Install **Blender 5.3+** from [blender.org](https://www.blender.org/download/) "
        f"*(Python is bundled inside Blender)*.\n"
        f"2. Download and extract the package for your OS below:\n"
        f"   - **Windows (x64):** `SpatialBlend-{tag}-windows-x64.zip` → double-click **`SpatialBlend.exe`**\n"
        f"   - **Linux (x64):** `SpatialBlend-{tag}-linux-x64.tar.gz` → run **`./SpatialBlend.sh`**\n"
        f"   - **Meta Quest (Standalone VR — Client-Only):** `SpatialBlend-{tag}-quest-arm64.apk` → sideload with `adb install -r SpatialBlend-{tag}-quest-arm64.apk` and launch from **App Library → Unknown Sources → SpatialBlend** *(joins a PC Cloud Host or LAN Host; host controls stripped)*\n"
        f"   - **Steam Frame (Linux ARM64 — Untested, Client-Only):** `SpatialBlend-{tag}-steam-frame-arm64-untested.tar.gz` → extract and run `./SpatialBlend.sh` *(untested on hardware; joins a PC Cloud Host or LAN Host; host controls stripped)*\n"
        f"   - **macOS:** A macOS release will be done on request since this project is still small and early "
        f"*(macOS users can also run from source — see [`README.md`](https://github.com/brostudios1/Spatial-Blend/blob/main/README.md))*.\n"
        f"3. SpatialBlend automatically starts the local WebSocket Relay and Blender Host in the background and connects. "
        f"If Blender isn't detected automatically, click **Install Blender** or **Locate...** inside the startup panel.\n\n"
        f"**Community & Alpha Testing Discord:** https://discord.gg/GaXM9ApbU\n\n"
        f"### Changelog ({version})\n"
        f"{notes}\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build GitHub Release body Markdown from CHANGELOG.md.")
    parser.add_argument("--tag", required=True, help="Release git tag (e.g. v0.1.0-alpha.6)")
    parser.add_argument("--changelog", default="CHANGELOG.md", help="Path to CHANGELOG.md")
    parser.add_argument("--output", required=True, help="Output Markdown file path")
    args = parser.parse_args()

    body = build_release_body(args.tag, Path(args.changelog))
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(body, encoding="utf-8")


if __name__ == "__main__":
    main()
