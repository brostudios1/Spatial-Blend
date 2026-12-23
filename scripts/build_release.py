#!/usr/bin/env python3
"""
SpatialBlend Cross-Platform Standalone Release Packager.

Exports standalone Godot 4.7+ binaries for Windows x64 and Linux x64 and bundles the
companion `relay_server/` and `blender_host/` scripts alongside each executable so end
users can extract one archive and double-click `SpatialBlend` with zero terminal setup.

Usage:
    python3 scripts/build_release.py --targets windows linux
    python3 scripts/build_release.py --targets linux --godot /path/to/godot
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIENT_DIR = ROOT / "spatial_client"
DIST_DIR = ROOT / "dist"

sys.path.insert(0, str(ROOT / "tests"))
from _paths import find_godot

LINUX_LAUNCHER_SH = """#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="${SCRIPT_DIR}/SpatialBlend.x86_64"

chmod +x "$BIN" "${SCRIPT_DIR}/blender_host/start_host.sh" 2>/dev/null || true

if ! command -v blender >/dev/null 2>&1 \\
   && [[ ! -x /usr/bin/blender ]] \\
   && [[ ! -x /snap/bin/blender ]] \\
   && [[ ! -x /var/lib/flatpak/exports/bin/org.blender.Blender ]] \\
   && [[ ! -x "${HOME}/.local/share/flatpak/exports/bin/org.blender.Blender" ]]; then
  echo "[SpatialBlend] Blender 5.3+ was not detected in standard locations."
  echo "  SpatialBlend will prompt you inside the app to install or locate Blender."
  echo "  Quick install options:"
  echo "    Flatpak : flatpak install flathub org.blender.Blender"
  echo "    Direct  : https://www.blender.org/download/"
fi

exec "$BIN" "$@"
"""

LINUX_DESKTOP_INSTALL_SH = """#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="${HOME}/.local/share/applications"
mkdir -p "$APP_DIR"

cat > "${APP_DIR}/spatialblend.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SpatialBlend
Comment=VR & Desktop Spatial Studio for Blender 5.3+
Exec="${SCRIPT_DIR}/SpatialBlend.sh"
Path=${SCRIPT_DIR}
Terminal=false
Categories=Graphics;3DGraphics;
EOF

echo "Installed desktop launcher at ${APP_DIR}/spatialblend.desktop"
"""

STEAM_FRAME_LAUNCHER_SH = """#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN="${SCRIPT_DIR}/SpatialBlend.arm64"

chmod +x "$BIN" 2>/dev/null || true
exec "$BIN" "$@"
"""

QUICKSTART_STEAM_FRAME_TXT = """SpatialBlend v{version} — Steam Frame Standalone Client (UNTESTED)
================================================================

NOTE: This Steam Frame (Linux ARM64) build is UNTESTED on physical hardware
and is Client-only (no local Blender host functions).

1. Extract this archive on your Steam Frame (SteamOS / Linux ARM64).
2. Run `./SpatialBlend.sh` (or launch `SpatialBlend.arm64` directly).
3. On startup, enter your PC Host's Cloud Relay invite (`wss://spatialblend-relay.fly.dev`,
   Room, Password) or LAN Host URL and tap Connect.

Repository & Bug Reports: https://github.com/brostudios1/Spatial-Blend
"""

QUICKSTART_TXT = """SpatialBlend v{version} — Quick Start
====================================

1. Make sure Blender 5.3+ is installed (https://www.blender.org/download/).
   (No separate Python or Godot installation is required — SpatialBlend uses
   Blender's bundled Python automatically if Python 3 is not installed.)

2. Launch SpatialBlend:
   - Windows: Double-click `SpatialBlend.exe`
   - Linux  : Run `./SpatialBlend.sh` (or double-click `SpatialBlend.x86_64`)

3. SpatialBlend automatically starts the local WebSocket Relay and Blender
   Host in the background and connects. If Blender isn't detected, click
   "Install Blender" or "Locate..." inside the startup panel.

4. Press F8 at any time to toggle between OpenXR VR and Desktop Flatscreen mode.
   To configure Host/Client multiplayer or Local Studio settings, click
   "Network" in the top-left bar (or "Session" on the VR hand palette).

Repository & Bug Reports: https://github.com/brostudios1/Spatial-Blend
"""


_SEMVER_RE = re.compile(
    r"^v?(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)"
    r"(?:-(?P<stage>alpha|beta|rc)(?:\.(?P<pre>\d+))?)?$",
    re.IGNORECASE,
)


def _parse_semver(version: str) -> tuple[int, int, int, str, int]:
    m = _SEMVER_RE.match(version.strip())
    if not m:
        raise ValueError(f"Invalid SemVer string: {version!r}")
    stage = (m.group("stage") or "").lower()
    pre_num = int(m.group("pre")) if m.group("pre") else 0
    return int(m.group("major")), int(m.group("minor")), int(m.group("patch")), stage, pre_num


def compute_android_version_code(version: str) -> int:
    """Compute a strictly monotonic Android versionCode from SemVer (0.1.0-alpha.14 -> 14)."""
    major, minor, patch, stage, pre_num = _parse_semver(version)
    base = max(0, (major * 10000 + minor * 100 + patch) * 1000 - 100000)
    if stage == "":
        stage_offset = 900
    elif stage == "rc":
        stage_offset = 400 + max(1, pre_num)
    elif stage == "beta":
        stage_offset = 200 + max(1, pre_num)
    else:
        stage_offset = max(1, pre_num)
    return max(1, base + stage_offset)


def compute_windows_file_version(version: str) -> str:
    """Compute a 4-part Windows PE FileVersion string (0.1.0-alpha.14 -> 0.1.0.14)."""
    major, minor, patch, _stage, pre_num = _parse_semver(version)
    return f"{major}.{minor}.{patch}.{pre_num}"


def read_app_version(client_dir: Path = CLIENT_DIR) -> str:
    gd_path = client_dir / "scripts" / "local_stack_manager.gd"
    if not gd_path.is_file():
        return ""
    text = gd_path.read_text(encoding="utf-8")
    m = re.search(r'const\s+APP_VERSION\s*:\s*String\s*=\s*"([^"]*)"', text)
    return m.group(1) if m else ""


def validate_version_sync(version: str, root: Path = ROOT, strict: bool = False) -> list[str]:
    """Check VERSION and local_stack_manager.gd APP_VERSION against target version."""
    clean_ver = version.strip().lstrip("vV")
    drift: list[str] = []
    vfile = root / "VERSION"
    if vfile.is_file():
        file_ver = vfile.read_text(encoding="utf-8").strip()
        if file_ver != clean_ver:
            drift.append(f"VERSION file is {file_ver!r} but build version is {clean_ver!r}")
    else:
        drift.append(f"VERSION file missing at {vfile}")

    app_ver = read_app_version(root / "spatial_client")
    if app_ver != clean_ver:
        drift.append(
            f"local_stack_manager.gd APP_VERSION is {app_ver!r} but build version is {clean_ver!r}"
        )

    if strict and drift:
        raise ValueError("\n".join(drift))
    return drift


def sync_export_presets_version(presets_path: Path, version: str) -> bool:
    """Inject version metadata (Windows ProductVersion/FileVersion, Android versionName/versionCode)."""
    if not presets_path.is_file():
        return False
    clean_ver = version.strip().lstrip("vV")
    original = presets_path.read_bytes()
    text = original.decode("utf-8")
    file_version = compute_windows_file_version(clean_ver)
    code = compute_android_version_code(clean_ver)

    text = re.sub(
        r'application/product_version="[^"]*"',
        f'application/product_version="{clean_ver}"',
        text,
    )
    text = re.sub(
        r'application/file_version="[^"]*"',
        f'application/file_version="{file_version}"',
        text,
    )
    text = re.sub(r'version/name="[^"]*"', f'version/name="{clean_ver}"', text)
    text = re.sub(r"version/code=\d+", f"version/code={code}", text)

    new_bytes = text.encode("utf-8")
    if new_bytes == original:
        return False
    presets_path.write_bytes(new_bytes)
    return True


@contextlib.contextmanager
def patched_export_presets_version(presets_path: Path, version: str):
    """Temporarily sync export_presets.cfg version metadata during export and restore afterward."""
    original = presets_path.read_bytes() if presets_path.is_file() else None
    modified = sync_export_presets_version(presets_path, version)
    try:
        yield presets_path
    finally:
        if modified and original is not None:
            presets_path.write_bytes(original)


def normalize_shell_script_lf(src: Path, dst: Path) -> None:
    """Copy a shell script normalizing CRLF/CR to Unix LF and setting 0o755 on POSIX."""
    data = src.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    if os.name != "nt":
        dst.chmod(0o755)


def prune_android_extension_list(client_dir: Path) -> int:
    """Remove stale res://android/ and duplicate entries from .godot/extension_list.cfg."""
    cfg = client_dir / ".godot" / "extension_list.cfg"
    if not cfg.is_file():
        return 0
    raw = cfg.read_bytes()
    lines = raw.decode("utf-8").splitlines()
    seen: set[str] = set()
    kept: list[str] = []
    removed = 0
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.lower().startswith("res://android/"):
            removed += 1
            continue
        if stripped in seen:
            removed += 1
            continue
        seen.add(stripped)
        kept.append(stripped)
    if removed > 0 or b"\r" in raw:
        out_text = ("\n".join(kept) + "\n") if kept else ""
        cfg.write_bytes(out_text.encode("utf-8"))
    return removed


def read_version() -> str:
    vfile = ROOT / "VERSION"
    if vfile.is_file():
        return vfile.read_text(encoding="utf-8").strip()
    return "0.1.0-alpha.1"


def copy_backend_bundle(stage_dir: Path, version: str) -> None:
    """Copy relay_server/, blender_host/, and release docs cleanly into stage_dir."""
    relay_dst = stage_dir / "relay_server"
    relay_dst.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "relay_server" / "relay.py", relay_dst / "relay.py")

    host_dst = stage_dir / "blender_host"
    host_dst.mkdir(parents=True, exist_ok=True)
    for item in (ROOT / "blender_host").iterdir():
        if item.is_file() and item.suffix in (".py", ".sh"):
            if item.suffix == ".sh":
                normalize_shell_script_lf(item, host_dst / item.name)
            else:
                shutil.copy2(item, host_dst / item.name)

    for doc in ("README.md", "LICENSE", "CHANGELOG.md", "VERSION"):
        src = ROOT / doc
        if src.is_file():
            shutil.copy2(src, stage_dir / doc)

    (stage_dir / "QUICKSTART.txt").write_text(QUICKSTART_TXT.format(version=version), encoding="utf-8")


def export_godot(godot_bin: str, preset_name: str, out_binary: Path, debug_export: bool = False) -> None:
    out_binary.parent.mkdir(parents=True, exist_ok=True)
    export_flag = "--export-debug" if debug_export else "--export-release"
    cmd = [
        godot_bin,
        "--headless",
        "--path",
        str(CLIENT_DIR),
        export_flag,
        preset_name,
        str(out_binary),
    ]
    print(f"[BUILD] Exporting '{preset_name}' ({export_flag}) -> {out_binary}", flush=True)
    proc = subprocess.run(cmd, cwd=str(ROOT), check=False)
    if proc.returncode != 0 or not out_binary.is_file():
        raise RuntimeError(
            f"Godot export failed for preset '{preset_name}' (exit={proc.returncode}). "
            "Ensure Godot 4.7.2 export templates are installed."
        )


def write_zip(source_dir: Path, archive_path: Path, root_folder: str) -> None:
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(source_dir.rglob("*")):
            if path.is_file():
                rel = Path(root_folder) / path.relative_to(source_dir)
                zf.write(path, rel.as_posix())


def write_targz(source_dir: Path, archive_path: Path, root_folder: str, exec_names: set[str]) -> None:
    with tarfile.open(archive_path, "w:gz") as tf:
        for path in sorted(source_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = (Path(root_folder) / path.relative_to(source_dir)).as_posix()
            ti = tf.gettarinfo(str(path), arcname=rel)
            if path.suffix == ".sh":
                data = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
                ti.size = len(data)
                ti.mode = 0o755
                tf.addfile(ti, io.BytesIO(data))
                continue
            if path.name in exec_names:
                ti.mode = 0o755
            else:
                ti.mode = 0o644
            with open(path, "rb") as fh:
                tf.addfile(ti, fh)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_target(target: str, godot_bin: str, version: str) -> Path:
    folder_name = f"SpatialBlend-v{version}-{target}-x64"
    stage_dir = DIST_DIR / f"stage-{target}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    if target == "windows":
        out_bin = stage_dir / "SpatialBlend.exe"
        export_godot(godot_bin, "Windows Desktop", out_bin)
        copy_backend_bundle(stage_dir, version)
        archive = DIST_DIR / f"{folder_name}.zip"
        write_zip(stage_dir, archive, folder_name)
    elif target == "linux":
        out_bin = stage_dir / "SpatialBlend.x86_64"
        export_godot(godot_bin, "Linux", out_bin)
        copy_backend_bundle(stage_dir, version)
        sh_path = stage_dir / "SpatialBlend.sh"
        sh_path.write_text(LINUX_LAUNCHER_SH, encoding="utf-8", newline="\n")
        desk_path = stage_dir / "install-desktop-entry.sh"
        desk_path.write_text(LINUX_DESKTOP_INSTALL_SH, encoding="utf-8", newline="\n")
        if os.name != "nt":
            for exe in (out_bin, sh_path, desk_path, stage_dir / "blender_host" / "start_host.sh"):
                if exe.is_file():
                    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        archive = DIST_DIR / f"{folder_name}.tar.gz"
        write_targz(stage_dir, archive, folder_name, {"SpatialBlend.x86_64", "SpatialBlend.sh", "install-desktop-entry.sh", "start_host.sh"})
    elif target == "quest":
        archive = DIST_DIR / f"SpatialBlend-v{version}-quest-arm64.apk"
        use_release_apk = os.environ.get("SPATIALBLEND_ANDROID_RELEASE", "").strip() == "1"
        export_godot(godot_bin, "Meta Quest (Android)", archive, debug_export=not use_release_apk)
    elif target == "steam_frame":
        sf_folder = f"SpatialBlend-v{version}-steam-frame-arm64-untested"
        out_bin = stage_dir / "SpatialBlend.arm64"
        export_godot(godot_bin, "Steam Frame (Linux ARM64)", out_bin)
        sh_path = stage_dir / "SpatialBlend.sh"
        sh_path.write_text(STEAM_FRAME_LAUNCHER_SH, encoding="utf-8", newline="\n")
        for doc in ("README.md", "LICENSE", "CHANGELOG.md", "VERSION"):
            src = ROOT / doc
            if src.is_file():
                shutil.copy2(src, stage_dir / doc)
        (stage_dir / "QUICKSTART-STEAM-FRAME.txt").write_text(
            QUICKSTART_STEAM_FRAME_TXT.format(version=version),
            encoding="utf-8",
        )
        if os.name != "nt":
            for exe in (out_bin, sh_path):
                if exe.is_file():
                    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        archive = DIST_DIR / f"{sf_folder}.tar.gz"
        write_targz(stage_dir, archive, sf_folder, {"SpatialBlend.arm64", "SpatialBlend.sh"})
    else:
        raise ValueError(f"Unsupported target: {target}")

    print(f"[BUILD] Created {archive} ({archive.stat().st_size / (1024 * 1024):.1f} MB)", flush=True)
    return archive


def main() -> int:
    parser = argparse.ArgumentParser(description="Build standalone SpatialBlend release packages.")
    parser.add_argument("--targets", nargs="+", choices=["windows", "linux", "quest", "steam_frame"], default=["windows", "linux"])
    parser.add_argument("--godot", default="", help="Path to Godot 4.7+ executable")
    parser.add_argument("--version", default="", help="Override release version (defaults to VERSION file)")
    args = parser.parse_args()

    version = args.version.strip().lstrip("vV") or read_version()
    godot_bin = args.godot.strip() or find_godot()
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    for drift in validate_version_sync(version):
        print(f"[WARN] Version drift: {drift}", flush=True)

    # Prevent Godot's resource importer from scanning android/build/res/* and creating
    # *.import files that break Android's Gradle resource merger (:mergeStandardDebugResources).
    android_dir = CLIENT_DIR / "android"
    if android_dir.is_dir():
        gdignore = android_dir / ".gdignore"
        if not gdignore.exists():
            gdignore.write_text("", encoding="utf-8")
        android_res = android_dir / "build" / "res"
        if android_res.is_dir():
            for imp in android_res.rglob("*.import"):
                imp.unlink(missing_ok=True)

    removed_pre = prune_android_extension_list(CLIENT_DIR)
    if removed_pre > 0:
        print(f"[BUILD] Pruned {removed_pre} stale/duplicate Android entry(s) from .godot/extension_list.cfg", flush=True)

    # Ensure Godot project resources are imported before exporting in clean CI environments.
    subprocess.run([godot_bin, "--headless", "--path", str(CLIENT_DIR), "--import"], cwd=str(ROOT), check=False)

    removed_post = prune_android_extension_list(CLIENT_DIR)
    if removed_post > 0:
        print(f"[BUILD] Post-import pruned {removed_post} stale/duplicate Android entry(s) from .godot/extension_list.cfg", flush=True)

    archives: list[Path] = []
    with patched_export_presets_version(CLIENT_DIR / "export_presets.cfg", version):
        for t in args.targets:
            archives.append(build_target(t, godot_bin, version))

    sums_path = DIST_DIR / "SHA256SUMS.txt"
    lines = [f"{sha256_file(a)}  {a.name}" for a in archives]
    sums_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"[BUILD] Wrote {sums_path}:\n" + "\n".join(lines), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
