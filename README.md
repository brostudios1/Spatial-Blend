# SpatialBlend — Blender 5.3 in VR & Desktop Spatial Suite

**SpatialBlend** is a cross-platform, multiplayer VR & Desktop spatial studio for **Blender 5.3+** built on **Godot 4.7+ (OpenXR)** and a zero-dependency Python WebSocket relay.

[![Join the SpatialBlend Alpha Discord](https://img.shields.io/badge/Discord-Join%20SpatialBlend%20Alpha-5865F2?logo=discord&logoColor=white)](https://discord.gg/GaXM9ApbU)

![SpatialBlend in VR — floating Workspace Palette, Context Radial Menu, and live Blender scene](docs/images/vr_preview.jpg)
*Live OpenXR VR session showing the floating 3-band Workspace Palette, Hold-Flick Context Radial Menu, diegetic hand HUD, and real-time Blender mesh sync.*

[![SpatialBlend Quick UI Test Demo](https://img.youtube.com/vi/AulY0xhiggU/hqdefault.jpg)](https://youtu.be/AulY0xhiggU)

> **Video:** [Watch the Quick UI Test Demo on YouTube](https://youtu.be/AulY0xhiggU)

> [!NOTE]
> **Alpha Software & AI-Assisted Development Disclosure:** SpatialBlend is in **alpha** and was **primarily developed with Gemini**. Bugs are still being worked out, and many workflows have not yet been thoroughly playtested end-to-end in VR. This is a personal side project with limited development time—I will continue iterating on and improving it as I use it for my own work.

## Why SpatialBlend?

I built this to share something I have always dreamed of having. Dedicated VR 3D apps rarely match the depth of Blender, and while full VR modeling is an edge-case workflow for Blender, it is one many artists would appreciate.

**Why a decoupled overlay instead of a Blender fork?**
Maintaining a deep VR interface inside Blender's low-level C/C++ internals, undo chain, and four-month release cycle would constantly break—trying to fork or replace Blender itself is a fool's errand. Running SpatialBlend as an external Godot/OpenXR overlay over stock Blender keeps the VR viewport locked at 90–120 Hz, insulates the spatial UI from upstream churn, and lets you flip straight back into Desktop Blender whenever a traditional workflow is faster or better suited to the task.

---

## Community & Alpha Testing (Discord)

Join the **SpatialBlend** alpha Discord to coordinate live multiplayer tests, share Blender workflows, and file bug reports:

- **Discord Invite:** **https://discord.gg/GaXM9ApbU**
- **INFO:** `#rules` *(accept rules during onboarding to unlock `@Alpha Tester` access)*, `#welcome-and-setup` *(controls & alpha quick-start)*, `#announcements` *(release drops & scheduled test windows)*
- **LIVE TESTING:** `#session-lobby` *(host URLs/rooms & troubleshooting)* & `Alpha Session Voice` *(live testing voice/screen-share & session recaps)*
- **FEEDBACK & WORKFLOWS:** `#bug-reports` *(Forum with `VR`, `Desktop`, `Blender Sync`, `Avatars/Networking`, `UI`, and `Crash` tags)* & `#blender-workflows` *(modifiers, modeling, and node setups to stress-test)*

---

## Architecture at a Glance

| Tier | Directory | Runtime | Role |
| :--- | :--- | :--- | :--- |
| **Tier 1 — Blender Host** | [`blender_host/`](blender_host/) | Blender 5.3+ (`bpy` / `bmesh`) | Authoritative scene, BMesh topology (`SBTP`), evaluated meshes (`SBMS`), Geometry/Shader Nodes, Slotted Actions, Armatures, EEVEE/Cycles renders |
| **Tier 2 — Relay Hub** | [`relay_server/`](relay_server/) | Python 3.10+ stdlib `asyncio` | Multi-room WebSocket hub, binary geometry/topology/texture fan-out & caching, soft object/node-tree leases, peer presence |
| **Tier 3 — Spatial Client** | [`spatial_client/`](spatial_client/) | Godot 4.7+ (OpenXR + Desktop) | 90–120 Hz VR & Desktop viewport, `OpenXRCompositionLayerQuad` spatial panels, 3D Node Editor, Spatial Timeline, Armature rigging & posing |

---

## Download & Quick Start (Recommended)

No Godot or separate Python installation is required—only **Blender 5.3+** (SpatialBlend uses Blender's bundled Python automatically if Python 3 is not installed).

1. **Install Blender 5.3+** from [blender.org/download](https://www.blender.org/download/) *(or `flatpak install flathub org.blender.Blender` on Linux / `winget install BlenderFoundation.Blender` on Windows)*.
2. **Download the latest alpha package** from **[GitHub Releases](https://github.com/brostudios1/Spatial-Blend/releases)**:
   - **Windows (x64):** Extract `SpatialBlend-v<version>-windows-x64.zip` and double-click **`SpatialBlend.exe`**
   - **Linux (x64):** Extract `SpatialBlend-v<version>-linux-x64.tar.gz` and run **`./SpatialBlend.sh`** *(optionally run `./install-desktop-entry.sh` to add it to your app menu)*
   - **Meta Quest (Android ARM64, Client-Only):** Sideload `SpatialBlend-v<version>-quest-arm64.apk` and connect to a PC Host over LAN or Cloud Relay
   - **Standalone Linux ARM64 Headset (Untested, Client-Only):** Extract `SpatialBlend-v<version>-steam-frame-arm64-untested.tar.gz` and run **`./SpatialBlend.sh`**
   - **macOS:** A macOS release will be provided on request since this project is still small and early (macOS users can also run from source below).
3. **Network Config & Server/Client Setup:** On launch, the **Server & Client Setup** panel stays open in the upper-left corner until you click **OK**. Reopen it anytime by clicking **Network Config ▾** next to **SPATIALBLEND** at the top-left:
   - **Host Local (Single-User / LAN):** Default single-user mode (`127.0.0.1` loopback with local self-signed TLS). Uncheck **Use Locally Only** to allow collaborators on your **same Wi-Fi / LAN** (`LAN URL (Same Wi-Fi Only)`).
   - **Host via Cloud Relay (Fly.io / Internet):** Connects your local Blender outbound over port-`443` **Cloud TLS (`wss://`)** (e.g. `wss://spatialblend-relay.fly.dev`) with a per-room password—no router port forwarding or IP sharing required. Click **Start Cloud Host** and then **Copy Invite** to share in Discord `#session-lobby`.
   - **Client (Join Remote Session):** Switch **Role** to **Client**, click **Paste Invite** (or enter the relay URL, Room, and Room Password), and click **Connect**. See [`docs/CLOUD_RELAY_FLYIO.md`](docs/CLOUD_RELAY_FLYIO.md) to host your own Fly.io relay.

---

## Running from Source & Building Packages

For developers or macOS users running directly from a clone:

- **Prerequisites:** Python 3.10+, Blender 5.3+ (`blender` in `PATH` or `BLENDER_BIN`), Godot 4.7+ (`godot` in `PATH` or `GODOT_BIN`), and an optional OpenXR runtime (Monado / WiVRn / SteamVR on Linux; SteamVR / Virtual Desktop / Meta Quest Link on Windows). Without a headset connected, SpatialBlend boots automatically in Desktop mode.

### Option A — Launch Inside the Client (1 Command)
```bash
godot --path spatial_client
```
Click **Start Local Studio (Relay + Blender)** inside the startup panel.

### Option B — Run Each Tier Manually (Multi-Machine / Docker)

**1. Relay Server:**
```bash
python3 relay_server/relay.py --host 0.0.0.0 --port 8765
# Or via Docker:
docker build -t spatialblend-relay relay_server/ && docker run -p 8765:8765 spatialblend-relay
```

**2. Blender Host:**
```bash
# Linux / macOS helper (add --gui to keep Blender's desktop window open):
./blender_host/start_host.sh --relay ws://127.0.0.1:8765 --room studio-1 --gui

# Any OS direct command (with optional password & TLS):
blender --python blender_host/host_worker.py -- --relay wss://127.0.0.1:8765 --room studio-1 --password "$SPATIALBLEND_PASSWORD"
```

**3. Godot Client:**
```bash
godot --path spatial_client
```

### Building Standalone Packages Locally

With Godot 4.7+ export templates installed:
```bash
python3 scripts/build_release.py --targets windows linux
```
This outputs `dist/SpatialBlend-v<version>-windows-x64.zip`, `dist/SpatialBlend-v<version>-linux-x64.tar.gz`, and `dist/SHA256SUMS.txt`. Pushing a `v*` tag (e.g., `v0.1.0-alpha.1`) automatically builds and publishes both packages via GitHub Actions.

---

## VR Controls (OpenXR)

Left-handed mode swaps Support and Dominant hands cleanly from the Settings panel.

| Input | Action |
| :--- | :--- |
| **Both Grips (Hold)** | Two-hand world grab, orbit & pinch-scale (haptic tick at `1:1`) |
| **Support `Y` / Dominant `B` Tap (<0.25s)** | Toggle **Main Spatial Workspace Palette** (grab top handle bar to pin in world; `Dock` returns to hand) |
| **Support `Y` / Dominant `B` Hold (≥0.25s)** | Open **Radial Puppet & `F9` Adjust Last Operation** conic dial (scrub with stick; fast flick-and-release) |
| **Support `X` Tap** | **Scope In / Scope Out** (isolates active object & enters Edit Mode) |
| **Support `X` Hold (Modifier)** | `X` + Dominant Grip = **Clone-Pull** (`Shift+D` / `Alt+D`); `X` + Trigger = Multi-Select / Duplicate Keyframe |
| **Support Stick L / R** | Instant **Undo / Redo** (`Ctrl+Z` / `Ctrl+Shift+Z`) — switches to smooth walk locomotion in `1:1 Walk Mode` |
| **Support Stick U / D** | Live resize of active Brush, Orb Select, or Proportional Editing radius |
| **Support Grip + Wrist-Flick** | **Panel Summon** — brings any distant pinned panel smoothly to your hand |
| **Support Trigger** | Axis/Snap Lock during transforms; **Wire Slicing** in 3D Spatial Node Graph |
| **Dominant `A` Tap** | **Context Radial Menu** (bound dynamically to Object / Edit / Pose / Weight Paint / Nodes); when holding a prop near an Armature, locks **Bone Parenting Snap** |
| **Dominant Grip** | Direct object/bone/node grab, reel-in hand-lock (twist to rotate, stick L/R to scale), **Drag-to-Slot** target binding onto Inspector/Node slots |
| **Dominant Trigger** | Primary UI click, tool apply, analog-pressure sculpt, 3D Ribbon / Grease Pencil 3 stroke, 3D Node wire pull, **Orb Select** volume-select |
| **Back of Support Hand** | **Diegetic HUD Strip** showing Mode, Snap, Symmetry `X/Y/Z`, Scale (`Diorama` vs `1:1`), and MR Passthrough status |

---

## Desktop Blender Hotkey Parity

| Shortcut | Action |
| :--- | :--- |
| `MMB` / `Shift+MMB` / `Scroll` | Orbit / Pan / Dolly |
| `Numpad 1 / 3 / 7 / 0` / `F` | Front / Right / Top / Camera View / Focus |
| `Tab` / `Ctrl+Tab` | Object ↔ Edit Mode / Mode Pie (`Object`, `Edit`, `Sculpt`, `Pose`, `Draw`) |
| `1` / `2` / `3` | Vertex / Edge / Face Edit Mode |
| `G` / `R` / `S` + `X/Y/Z` (`XX`/`YY`/`ZZ` Local) + `#` | Modal Grab / Rotate / Scale with World/Local axis & plane locks and numeric entry |
| `Shift+A` / `E` / `I` / `Ctrl+B` / `Ctrl+R` / `M` / `F` | Add Menu / Extrude / Inset / Bevel / Loop Cut / Merge / Fill |
| `Z` / `Alt+Z` | Shading Pie (`Material`, `Solid Clay`, `Faces + Wire`, `Wireframe`, `X-Ray`, `Face Orientation`, `UV Grid`) / X-Ray |
| `A` / `Alt+A` / `H` / `Alt+H` / `L` | Select All / Clear Selection / Hide / Unhide / Select Linked |
| `O` / `Shift+Tab` / `X` | Proportional Editing / Snap Toggle / Delete |
| `Ctrl+P` / `Ctrl+J` / `Ctrl+A` | Bind Auto Weights (or Parent Bone in Edit) / Join Meshes / Apply Transforms |
| `T` / `N` / `F3` / `F9` / `Space` / `Ctrl+S` | Toolbar / Properties / Search / Adjust Last Operation (Redo) / Play-Pause / Save |
| `F8` / `F12` | Toggle VR ↔ Desktop Mode / Render Still |

---

## Key Features

- **Workspace & Ergonomics:** Conflict-free `VRInputRouter`, crisp `OpenXRCompositionLayerQuad` spatial panels (with Desktop fallback), progressive workspaces (`Simple`, `Layout`, `Modeling`, `Sculpt & Draw`, `Shading`, `GeoNodes`, `Animation`), World/Local transform gizmos with dual-ring angle snapping, Diorama vs 1:1 Walk Mode, Mixed Reality Passthrough, 2D Reference Boards, VR QWERTY Keyboard, and full file I/O (`.blend`, `.glb`, `.obj`, `.fbx`, `.usd`, `.stl`).
- **Edit Mesh Topology (`SBTP`), Sculpt & GP3:** Raw BMesh quad/n-gon wireframe streaming with GPU-instanced vertices, Orb Select, Knife Bisect, Bridge Edge Loops, LoopTools relax/curve, 7 pressure-sensitive Sculpt brushes with X/Y/Z symmetry, Voxel Remesh, 3D Ribbons, and native Blender 5.3 Grease Pencil 3 strokes.
- **3D Spatial Node Editor:** Real Blender Geometry Nodes & Shader Nodes unpacked into a 3D arc of Node Cards (or packed into a Node Orb), official Blender socket colors, 3D Bezier wire pulling, type-filtered Add Node Browser, wire slicing, and Drag-to-Slot `Object Info` binding.
- **Spatial Timeline & Armature Rigging:** Backed by Blender 5.3 **Slotted Actions** with Clip Bars, color-coded Diamond Keyframes, draggable Playhead, Loop Brackets, Auto-Key, `frame±1` Onion Skinning, full Armature Edit/Pose Mode with `Bind Auto Weights` and live evaluated depsgraph mesh deformation streaming.
- **UV, Texture/Weight Paint, Deformation, Physics & Look-Dev:** UV seam marking, unwrapping, island packing & 2D UV Editor; zero-latency 3D Texture Paint (`SBTX`) and Weight Paint heat-map (`SBTP_HAS_WEIGHTS`); Shape Keys + Object/Bone Constraints; non-blocking Rigid Body, Cloth, Soft Body & Collision baking; Solid / Nishita Sky / HDRI world lighting, Blender 5.3 Compositor, and non-blocking EEVEE/Cycles rendering.

---

## Running Tests

Ensure `blender` and `godot` are in your `PATH` (or set `BLENDER_BIN` / `GODOT_BIN`):

```bash
# Blender 5.3 host workflow & regression suite (headless)
blender --background --factory-startup --python tests/test_blender_workflows.py

# Godot 4.7 client headless E2E suite
godot --headless --xr-mode off --path spatial_client --fixed-fps 60 --script res://tests/test_godot_headless.gd

# Full-stack live WebSocket + GPU playtest verification
python3 tests/vr_playtest_fixes_verify.py
```

---

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — System design, Blender 5.3 compliance, Godot 4.7+ OpenXR standards, pointer priority & optimistic 90–120 Hz sync.
- [`docs/PROTOCOL.md`](docs/PROTOCOL.md) — Wire specification for JSON commands, `SBMS` v1 meshes, `SBTP` v1 Edit-Mode topology, `SBTX` textures/renders, `SBVP` v1 window portal frames, and soft leases.
- [`CHANGELOG.md`](CHANGELOG.md) — Release history and versioned changes (`VERSION` follows SemVer `MAJOR.MINOR.PATCH-alpha.N`).
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — Coding standards and step-by-step guide for adding new modeling tools.
- [`blender_manual_v530_en.html/index.html`](blender_manual_v530_en.html/index.html) — **SpatialBlend VR Reference Manual**, adapted from the official [Blender 5.3 Reference Manual](https://docs.blender.org/manual/en/5.3/) and its contributors under the [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) license, with inline VR controller translations, an interactive Right/Left-hand (`A/B` ↔ `X/Y`) switcher, and embedded SpatialBlend VR interface guides. *(Included in the Git repository; not bundled inside standalone binary releases.)*
