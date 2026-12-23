#!/usr/bin/env python3
"""Permanent cross-platform unittest suite for SpatialBlend build/release tooling (P1-52, P1-53, P1-55)."""

from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BR_PATH = REPO_ROOT / "scripts" / "build_release.py"
EXPORT_PRESETS = REPO_ROOT / "spatial_client" / "export_presets.cfg"
START_HOST_SH = REPO_ROOT / "blender_host" / "start_host.sh"
GITATTRIBUTES = REPO_ROOT / ".gitattributes"
README = REPO_ROOT / "README.md"
EXTENSION_LIST = REPO_ROOT / "spatial_client" / ".godot" / "extension_list.cfg"

VERSION_LADDER = [
    "0.1.0-alpha.14",
    "0.1.0-alpha.15",
    "0.1.0-beta.1",
    "0.1.0-rc.1",
    "0.1.0",
    "0.1.1",
    "0.2.0",
    "1.0.0",
]

VALUE_FLAGS = ("--relay", "--room", "--name", "--blender", "--file", "--log-level")

FORBIDDEN_BRANDS = (
    "Resonite",
    "Quill",
    "ProtoFlux",
    "VRChat",
    "Gravity Sketch",
    "MARUI",
    "Maya",
    "Alyx",
    "Half-Life",
    "Substance",
    "Rec Room",
    "ShapesXR",
    "Tilt Brush",
    "OpenBrush",
)


def _load_build_release():
    spec = importlib.util.spec_from_file_location("build_release", BR_PATH)
    assert spec and spec.loader, f"Unable to load {BR_PATH}"
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_release"] = mod
    spec.loader.exec_module(mod)
    return mod


br = _load_build_release()


def _bash_available() -> str | None:
    bash_path = shutil.which("bash")
    if not bash_path:
        return None
    try:
        probe = subprocess.run([bash_path, "-c", "echo ok"], capture_output=True, text=True, timeout=15)
        if probe.returncode == 0 and "ok" in probe.stdout:
            return bash_path
    except (OSError, subprocess.SubprocessError):
        return None
    return None


class TestBuildRelease(unittest.TestCase):
    def test_p1_52_version_sync_and_monotonic_codes(self) -> None:
        ver = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(ver, br.read_version())
        self.assertEqual(ver, br.read_app_version())
        self.assertEqual(br.validate_version_sync(br.read_version(), strict=True), [])
        self.assertEqual(br.validate_version_sync("V" + br.read_version(), strict=True), [])
        with self.assertRaises(ValueError):
            br.validate_version_sync("0.1.0-alpha.999", strict=True)

        self.assertEqual(br.compute_android_version_code("0.1.0-alpha.14"), 14)
        self.assertEqual(br.compute_android_version_code("V0.1.0-alpha.14"), 14)
        codes = [br.compute_android_version_code(v) for v in VERSION_LADDER]
        for (va, ca), (vb, cb) in zip(zip(VERSION_LADDER, codes), zip(VERSION_LADDER[1:], codes[1:])):
            self.assertLess(ca, cb, f"Non-monotonic Android versionCode: {va} ({ca}) !< {vb} ({cb})")

        self.assertEqual(br.compute_windows_file_version("0.1.0-alpha.14"), "0.1.0.14")
        self.assertEqual(br.compute_windows_file_version("V1.2.3"), "1.2.3.0")

        cfg = EXPORT_PRESETS.read_text(encoding="utf-8")
        self.assertIn(f'application/product_version="{ver}"', cfg)
        self.assertIn(f'application/file_version="{br.compute_windows_file_version(ver)}"', cfg)
        self.assertIn(f'version/name="{ver}"', cfg)
        self.assertIn(f"version/code={br.compute_android_version_code(ver)}", cfg)

    def test_p1_52_patched_export_presets_normal_and_exception_restore(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_cfg = Path(td) / "export_presets.cfg"
            shutil.copyfile(EXPORT_PRESETS, tmp_cfg)
            original = tmp_cfg.read_bytes()

            with br.patched_export_presets_version(tmp_cfg, "V0.2.0-beta.3"):
                patched = tmp_cfg.read_text(encoding="utf-8")
                self.assertIn('application/product_version="0.2.0-beta.3"', patched)
                self.assertIn('application/file_version="0.2.0.3"', patched)
                self.assertIn('version/name="0.2.0-beta.3"', patched)
                self.assertIn(f"version/code={br.compute_android_version_code('0.2.0-beta.3')}", patched)
            self.assertEqual(tmp_cfg.read_bytes(), original)

            with self.assertRaises(RuntimeError):
                with br.patched_export_presets_version(tmp_cfg, "0.9.0-rc.2"):
                    patched = tmp_cfg.read_text(encoding="utf-8")
                    self.assertIn('application/product_version="0.9.0-rc.2"', patched)
                    self.assertIn('application/file_version="0.9.0.2"', patched)
                    self.assertIn('version/name="0.9.0-rc.2"', patched)
                    self.assertIn(f"version/code={br.compute_android_version_code('0.9.0-rc.2')}", patched)
                    raise RuntimeError("simulated export failure")
            self.assertEqual(tmp_cfg.read_bytes(), original)

    def test_p1_53_start_host_sh_gitattributes_and_tarball(self) -> None:
        raw = START_HOST_SH.read_bytes()
        self.assertNotIn(b"\r", raw, "blender_host/start_host.sh must use LF-only line endings")
        text = raw.decode("utf-8")
        self.assertIn('"$BLENDER_BIN" --version', text)
        self.assertIn("sed -n '1p'", text)
        self.assertNotIn("| head -n 1", text)
        self.assertNotIn("($BLENDER_BIN --version", text)

        for flag in VALUE_FLAGS:
            arm_idx = text.find(f"{flag})")
            self.assertNotEqual(arm_idx, -1, f"start_host.sh missing case arm for {flag}")
            end_idx = text.find(";;", arm_idx)
            self.assertNotEqual(end_idx, -1, f"start_host.sh case arm for {flag} missing ;;")
            arm_body = text[arm_idx:end_idx]
            self.assertIn("$# -ge 2", arm_body, f"{flag} arm must guard with '$# -ge 2'")
            self.assertIn("$2", arm_body)

        self.assertTrue(GITATTRIBUTES.is_file(), ".gitattributes must exist")
        self.assertIn("*.sh text eol=lf", GITATTRIBUTES.read_text(encoding="utf-8"))

        bash_path = _bash_available()
        if bash_path:
            syn = subprocess.run(
                [bash_path, "-n", "blender_host/start_host.sh"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(syn.returncode, 0, f"bash -n failed: {syn.stdout}\n{syn.stderr}")

            missing = subprocess.run(
                [bash_path, "blender_host/start_host.sh", "--relay"],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            combined = (missing.stdout or "") + (missing.stderr or "")
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("requires a value", combined)
            self.assertNotIn("unbound variable", combined)

        with tempfile.TemporaryDirectory() as td:
            root_tmp = Path(td)
            crlf_sh = root_tmp / "crlf.sh"
            crlf_sh.write_bytes(b"#!/usr/bin/env bash\r\necho hi\r\n")
            norm_dst = root_tmp / "out" / "crlf.sh"
            br.normalize_shell_script_lf(crlf_sh, norm_dst)
            self.assertEqual(norm_dst.read_bytes(), b"#!/usr/bin/env bash\necho hi\n")

            stage = root_tmp / "stage"
            stage.mkdir()
            br.copy_backend_bundle(stage, br.read_version())
            staged_sh = stage / "blender_host" / "start_host.sh"
            self.assertTrue(staged_sh.is_file())
            self.assertNotIn(b"\r", staged_sh.read_bytes())

            (stage / "crlf_probe.sh").write_bytes(b"#!/usr/bin/env bash\r\necho ok\r\n")
            binary_payload = b"\x89PNG\r\n\x1a\n\x00\x00\x00\r\nRAW\r\nBIN"
            (stage / "payload.bin").write_bytes(binary_payload)

            archive = root_tmp / "bundle.tar.gz"
            br.write_targz(stage, archive, "SpatialBlend", {"start_host.sh"})
            with tarfile.open(archive, "r:gz") as tf:
                for name in ("SpatialBlend/blender_host/start_host.sh", "SpatialBlend/crlf_probe.sh"):
                    member = tf.getmember(name)
                    self.assertEqual(member.mode, 0o755, f"{name} must be mode 0o755")
                    fh = tf.extractfile(member)
                    assert fh is not None
                    self.assertNotIn(b"\r", fh.read(), f"{name} must be LF-only in tarball")

                bin_member = tf.getmember("SpatialBlend/payload.bin")
                self.assertEqual(bin_member.mode, 0o644)
                bin_fh = tf.extractfile(bin_member)
                assert bin_fh is not None
                self.assertEqual(
                    bin_fh.read(),
                    binary_payload,
                    "write_targz must preserve CRLF bytes in binary files untouched",
                )

    def test_p1_55_prune_android_extension_list_and_presets_exclude(self) -> None:
        canonical = "res://addons/godotopenxrvendors/plugin.gdextension"
        stale_android = (
            "res://android/build/build/intermediates/assets/standardDebug/"
            "mergeStandardDebugAssets/addons/godotopenxrvendors/plugin.gdextension"
        )
        with tempfile.TemporaryDirectory() as td:
            client = Path(td)
            godot_dir = client / ".godot"
            godot_dir.mkdir()
            ext_cfg = godot_dir / "extension_list.cfg"
            ext_cfg.write_bytes(f"{canonical}\r\n{canonical}\r\n{stale_android}\r\n".encode("utf-8"))

            self.assertEqual(br.prune_android_extension_list(client), 2)
            raw = ext_cfg.read_bytes()
            self.assertNotIn(b"\r", raw)
            kept = [ln for ln in raw.decode("utf-8").splitlines() if ln.strip()]
            self.assertEqual(kept, [canonical])
            self.assertEqual(br.prune_android_extension_list(client), 0)

        if EXTENSION_LIST.is_file():
            ws_lines = [ln.strip() for ln in EXTENSION_LIST.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual([ln for ln in ws_lines if ln.lower().startswith("res://android/")], [])
            self.assertEqual(len(ws_lines), len(set(ws_lines)))

        lines = EXPORT_PRESETS.read_text(encoding="utf-8").splitlines()
        preset_sections: list[list[str]] = []
        current: list[str] | None = None
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                header = stripped[1:-1]
                if current is not None:
                    preset_sections.append(current)
                current = [] if (header.startswith("preset.") and not header.endswith(".options")) else None
                continue
            if current is not None:
                current.append(line)
        if current is not None:
            preset_sections.append(current)

        self.assertGreaterEqual(len(preset_sections), 4)
        for idx, section in enumerate(preset_sections):
            exclude_val = None
            for line in section:
                s = line.strip()
                if s.startswith("exclude_filter="):
                    val = s.split("=", 1)[1].strip()
                    exclude_val = val[1:-1] if (val.startswith('"') and val.endswith('"') and len(val) >= 2) else val
                    break
            self.assertIsNotNone(exclude_val, f"[preset.{idx}] missing exclude_filter=")
            assert exclude_val is not None
            self.assertIn("android/*", exclude_val, f"[preset.{idx}] exclude_filter missing android/*")

    def test_readme_and_quickstart_hygiene(self) -> None:
        readme = README.read_text(encoding="utf-8")
        self.assertNotIn("alpha.7", readme)
        for token in (
            "SpatialBlend-v<version>-windows-x64.zip",
            "SpatialBlend-v<version>-linux-x64.tar.gz",
            "SpatialBlend-v<version>-quest-arm64.apk",
            "SpatialBlend-v<version>-steam-frame-arm64-untested.tar.gz",
        ):
            self.assertIn(token, readme)

        f8_vr = False
        f9_adjust = False
        f9_vr = False
        for line in readme.splitlines():
            s = line.strip()
            if not s.startswith("|"):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) < 2:
                continue
            keys = [k.strip("` ") for k in cells[0].split("/")]
            desc = cells[1]
            if "F8" in keys and "Toggle VR" in desc:
                f8_vr = True
            if "F9" in keys and "Adjust Last Operation" in desc:
                f9_adjust = True
            if "F9" in keys and "Toggle VR" in desc:
                f9_vr = True
        self.assertTrue(f8_vr, "README must map F8 -> Toggle VR")
        self.assertTrue(f9_adjust, "README must map F9 -> Adjust Last Operation")
        self.assertFalse(f9_vr, "README must not map F9 -> Toggle VR")

        low = readme.lower()
        for brand in FORBIDDEN_BRANDS:
            self.assertNotIn(brand.lower(), low, f"Forbidden third-party brand name in README: {brand}")

        self.assertIn("F8", br.QUICKSTART_TXT)
        self.assertNotIn("Press F9", br.QUICKSTART_TXT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
