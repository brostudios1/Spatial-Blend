# Changelog

All notable changes to **SpatialBlend** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/) (`MAJOR.MINOR.PATCH-alpha.N` while in alpha).

## [0.1.0-alpha.4] — 2026-12-04

### Changed
- **Top-Left `Network Config` Menu Button:** Moved the connection settings toggle out of the far-right overflow of the top bar and placed **Network Config ▾** directly next to the **SPATIALBLEND** title at the top-left, opening/closing the **Server & Client Setup** dropdown right underneath it.

## [0.1.0-alpha.3] — 2026-12-04

### Changed
- **Persistent Server & Client Setup Panel:**
  - The startup **Server & Client Setup** panel now stays open until you explicitly click **OK** (never auto-hides when the local relay connects).
  - Renamed the top-bar button to **Server / Client...** so you can reopen or hide the panel anytime.
  - Added an explicit **Role** selector (**Host Server (This PC runs Blender)** vs **Client (Join Remote Host)**), a **Use Locally Only (127.0.0.1, Single-User)** checkbox, and a **Share URL** row with **Copy URL** when hosting for LAN collaborators.

## [0.1.0-alpha.2] — 2026-12-04

### Added
- **Host Password Authentication (HMAC-SHA256 Challenge-Response):**
  - `relay_server/relay.py` supports `--password` / `SPATIALBLEND_PASSWORD` with per-session random nonces (`auth_required` → `auth`), preventing plaintext password transmission and rejecting unauthenticated hosts/guests (`4001` close code).
  - `blender_host/host_worker.py` (`--password` / `SPATIALBLEND_PASSWORD`) and `SpatialNetworkClient` authenticate automatically via HMAC-SHA256.
  - Added **Host Password** input, **Show/Hide**, **Generate** (16-char CSPRNG password), and **Copy** controls to the Studio connection panel, plus automatic random password generation for standalone local sessions.
- **Encrypted Traffic (`wss://` TLS):**
  - `relay_server/relay.py` supports `--tls-cert` and `--tls-key` (TLS 1.2+) to encrypt all WebSocket JSON and binary (`SBMS`/`SBTP`/`SBTX`/`SBVP`) traffic.
  - `LocalStackManager` automatically generates a local 2048-bit RSA key & X.509 certificate (`user://tls/server.crt` & `server.key`) and enables `wss://` encryption by default for local studios, with pinned certificate verification in both `host_worker.py` and `SpatialNetworkClient`.

## [0.1.0-alpha.1] — 2026-12-04

### Added
- **Standalone Windows & Linux Releases:** Self-contained `.zip` (Windows x64) and `.tar.gz` (Linux x64) packages bundling the exported Godot 4.7 client alongside `relay_server/` and `blender_host/`.
- **In-Client Local Studio Manager (`LocalStackManager`):**
  - Automatically discovers Blender 5.3+ across Windows, Linux (native, Snap, Flatpak), and macOS.
  - Uses Blender's bundled Python automatically when system Python is not installed — zero separate Python or Godot installation required.
  - One-click **Start Local Studio (Relay + Blender)** from inside SpatialBlend, with automatic startup on standalone builds and clean child-process teardown on exit.
  - Guided **Install Blender** and **Locate...** dependency prompt if Blender is missing.
- **Core SpatialBlend Studio Features:**
  - 3-tier decoupled architecture (`blender_host` ↔ `relay_server` ↔ `spatial_client`) with binary mesh (`SBMS`), BMesh topology (`SBTP`), texture/render (`SBTX`), and window portal (`SBVP`) streaming.
  - OpenXR VR & full Desktop Blender hotkey parity (`G/R/S` modal transforms with World/Local axis locks, `Tab`, `Ctrl+Tab` Mode Pie, `Z` Shading Pie, `F8` Blender flip, `F9` VR/Flat toggle, `F12` Quick Render).
  - Context-bound 3-band Workspace Palette, Hold-Flick Context Radial Menu, Radial Puppet (`F9` Adjust Last Op), and World/Local Transform Gizmos.
  - Object, Edit Mesh (Vertex/Edge/Face), Sculpt, Grease Pencil 3, Armature Edit & Pose Mode with `Bind Auto Weights` and live evaluated depsgraph deformation, Weight Paint, UV Editor, 3D Texture Paint, 3D Geometry/Shader Node Editor, Slotted Actions Spatial Timeline, Shape Keys, Constraints, Physics, and Look-Dev/Compositor/Render Queue.
- **Automated CI & Release Workflows:** GitHub Actions headless E2E verification (`.github/workflows/ci.yml`) and tagged release packaging (`.github/workflows/release.yml`).
