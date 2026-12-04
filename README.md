# SpatialBlend v2 — Blender 5.3 in VR & Desktop Spatial Suite

**SpatialBlend v2** is a multiplayer, production-grade VR & Desktop spatial interface for **Blender 5.3**, powered by **Godot 4.7+ (OpenXR)** and a zero-dependency Python WebSocket relay ("The Splittening" 3-tier architecture).

It combines Blender 5.3's full modeling, sculpting, Grease Pencil 3, Geometry/Shader Nodes, Slotted Actions animation, and Armature rigging pipeline with consensus-best VR ergonomics drawn from **Gravity Sketch**, **Quill Animator**, **Resonite**, **VRChat**, **Substance 3D Modeler**, **ShapesXR**, **Rec Room**, and **Half-Life: Alyx**.

---

## Architecture at a Glance

| Tier | Folder | Runtime | Role |
| :--- | :--- | :--- | :--- |
| **Tier 1 — Blender 5.3 Host** | [`blender_host/`](blender_host/) | Blender 5.3 (`bpy`/`bmesh`) | Authoritative scene, BMesh topology (`SBTP`), evaluated meshes (`SBMS`), Geometry/Shader Nodes, Slotted Actions, Armatures, EEVEE/Cycles renders |
| **Tier 2 — Relay Hub** | [`relay_server/`](relay_server/) | Python 3.10+ stdlib `asyncio` | Multi-room WebSocket hub, `SBMS`/`SBTP`/`SBVP` binary fan-out & caching, soft object/node-tree leases, lightweight peer presence |
| **Tier 3 — Spatial Client** | [`spatial_client/`](spatial_client/) | Godot 4.7+ (OpenXR + Desktop) | 90–120Hz VR & Desktop viewport, `OpenXRCompositionLayerQuad` spatial panels, 3D Node Editor, Quill Spatial Timeline, VRChat Bone Parenting |

---

## Quick Start (Windows)

Run the one-click launcher from the project root:

```powershell
.\startup.ps1
```

Or launch each tier manually:

```cmd
cmd /c "python relay_server\relay.py --host 0.0.0.0 --port 8765"
cmd /c ""C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --python blender_host\host_worker.py -- --relay ws://127.0.0.1:8765 --room studio-1"
cmd /c ""C:\Program Files\Godot_v4.7.2-stable_win64.exe\Godot_v4.7.2-stable_win64_console.exe" --path spatial_client"
```

---

## Conflict-Free VR Controls (Quest / Pico / OpenXR)

Capacitive touch tooltips (Substance 3D Modeler style) appear next to buttons whenever your thumb rests on them. Left-handed mode swaps Support and Dominant hands cleanly.

| Input | Action |
| :--- | :--- |
| **Both Grips (Hold)** | Gravity-Sketch two-hand world grab, orbit & pinch-scale (haptic tick at `1:1`) |
| **Support `Y` / Dominant `B` Tap (<0.25s)** | Toggle **Main Spatial Workspace Palette** (grab top handle bar to pin in world; 1-tap `Dock` returns to hand) |
| **Support `Y` / Dominant `B` Hold (≥0.25s)** | Open **VRChat Radial Puppet & `F9` Adjust Last Operation** conic dial (scrub with stick; <150ms Flick-and-Release) |
| **Support `X` Tap** | Substance **Scope In / Scope Out** (isolates object & enters Edit Mode dimming the rest of the scene) |
| **Support `X` Hold (Modifier)** | `X` + Dominant Grip = **ShapesXR Clone-Pull** (`Shift+D` / `Alt+D`); `X` + Trigger = Multi-Select / Duplicate Keyframe |
| **Support Stick L / R** | Instant **Undo / Redo** (`Ctrl+Z` / `Ctrl+Shift+Z`) — switches to smooth walk locomotion in `1:1 Architectural Walk Mode` |
| **Support Stick U / D** | Live resize of active Brush, Drag-Sphere, or Proportional Editing radius |
| **Support Grip + Wrist-Flick** | **Half-Life: Alyx Panel Summon** — zips any distant pinned panel smoothly into your hand |
| **Support Trigger** | Axis/Snap Lock during transforms; **Wire Slicing** in 3D Spatial Node Graph |
| **Dominant `A` Tap** | **Resonite Context Radial Ring** (tailored to Object / Edit / Bone / Node / Empty Air); when holding a prop near an Armature, locks **VRChat Bone Parenting Snap** (Blue → Green) |
| **Dominant Grip** | Direct object/bone/node grab, reel-in hand-lock (twist to rotate, stick L/R to scale), **Resonite Drag-to-Slot** binding onto Inspector/Node slots |
| **Dominant Trigger** | Primary UI click, tool apply, analog-pressure sculpt, 3D Ribbon / Grease Pencil 3 stroke, 3D Node wire pull, **Rec Room Drag-Sphere** paint-select |
| **Back of Support Hand** | **Diegetic HUD Strip** showing Mode, Snap, Symmetry `X/Y/Z`, Scale (`Diorama` vs `1:1`), and MR Passthrough status |

---

## Desktop Blender Hotkey Parity

| Shortcut | Action |
| :--- | :--- |
| `MMB` / `Shift+MMB` / `Scroll` | Orbit / Pan / Dolly |
| `Numpad 1 / 3 / 7 / 0` / `F` | Front / Right / Top / Camera View / Focus |
| `Tab` / `Ctrl+Tab` | Object ↔ Edit Mode / Mode Pie (`Object`, `Edit`, `Sculpt`, `Pose`, `Draw`) |
| `1` / `2` / `3` | Vertex / Edge / Face Edit Mode |
| `G` / `R` / `S` + `X/Y/Z` or `Shift+X/Y/Z` + `#` | Modal Grab / Rotate / Scale with axis/plane locks & numeric entry |
| `Shift+A` / `E` / `I` / `Ctrl+B` / `Ctrl+R` / `M` / `F` | Add Menu / Extrude / Inset / Bevel / Loop Cut / Merge / Fill |
| `Z` / `Alt+Z` | Shading Pie (`Solid Clay`, `Wireframe`, `Material`, `X-Ray`, `Face Orientation`) / X-Ray |
| `A` / `Alt+A` / `H` / `Alt+H` / `L` | Select All / None / Hide / Unhide / Select Linked |
| `O` / `Shift+Tab` / `X` | Proportional Editing / Snap Toggle / Delete |
| `T` / `N` / `F3` / `F9` / `Space` / `Ctrl+S` | Toolbar / Properties / Universal Search / Adjust Last Op / Play-Pause / Save |
| `F8` / `F9` (window) / `F12` | Flip to live Desktop Blender window / Toggle VR↔Flat Preview / Render Still |

---

## Key Features (Phases 1–4)

- **Phase 1 — Stability, Ergonomics & Blender Shell:** Conflict-free `VRInputRouter`, `OpenXRCompositionLayerQuad` panels with Desktop fallback, Progressive Disclosure Workspaces (`Simple` → `Layout`, `Modeling`, `Sculpt & Draw`, `Shading`, `GeoNodes`, `Animation`), Substance Dual-Ring Angle Snapping (`15°/45°` inside / fine outside), Diorama vs 1:1 Walk Mode, Mixed Reality Passthrough, 2D Reference Image Boards, VR QWERTY Keyboard, File Lifecycle (`.blend`, `.glb`, `.obj`, `.fbx`, `.usd`, `.stl`), Quad-Sphere, 3D Gaussian Splat bounding proxy, Godot 4.7 `AreaLight3D`, and live Camera Viewfinder Preview Quad.
- **Phase 2 — Real Edit-Mode Topology (`SBTP`), Sculpt & GP3:** Raw BMesh quad/n-gon wireframe streaming with GPU-instanced `MultiMeshInstance3D` vertices, Rec Room Drag-Sphere Select, Knife Bisect, Bridge Edge Loops, Blender 5.3 built-in Relax/Curve Edge Loops, 7 pressure-sensitive Sculpt brushes with X/Y/Z symmetry, Voxel Remesh, 3D Ribbons, and native Blender 5.3 Grease Pencil 3 strokes.
- **Phase 3 — Resonite ProtoFlux 3D Spatial Node Editor:** Real Blender Geometry Nodes & Shader Nodes unpacked into an ergonomic 3D arc of Node Cards (or packed into a glowing Node Orb), official Blender socket colors, live 3D Cubic Bezier wire pulling, drop-in-air type-filtered Add Node Browser, Support Trigger wire slicing, and Drag-to-Slot `Object Info` binding.
- **Phase 4 — Quill Spatial Timeline & VRChat Armature Rigging:** Backed strictly by Blender 5.3 **Slotted Actions**, horizontal pinnable spatial board with Clip Bars, color-coded Diamond Keyframes (Stepped/Linear/Bezier), draggable 3D Playhead Needle, In/Out Loop Brackets, Auto-Key Puppeteering, `frame±1` Onion Skinning, and VRChat Drop-to-Snap Prop-to-Bone Parenting.
- **Phase 5 — Production Surfacing, Deformation, Physics & Look-Dev Output:**
  - **UV Mapping & 2D UV Editor:** Mark/Clear bright-red UV seams (`SBTP_HAS_SEAMS`), Smart/Angle/Cube/Cylinder/Sphere unwrap, Island Packing, Color-Grid Checker toggle, and pinnable floating 2D UV Editor (`ui_uv_editor.gd`).
  - **Zero-Latency 3D Texture & Weight Paint:** Optimistic 90–120Hz local dab stamping + 25Hz batched NumPy pixel updates (`SBTX` `DIRTY_TILE` + stroke-level undo/redo ring buffer) and direct `obj.vertex_groups` Weight Paint rendered via Blender's canonical Blue→Cyan→Green→Yellow→Red heat-map shader (`SBTP_HAS_WEIGHTS`).
  - **Shape Keys & Constraints:** Full Shape Key pipeline with **"Pin to Puppet"** (`Y/B` Hold Radial Puppet expression scrubbing + Slotted Action keyframing), plus Object/Bone Constraints (`TRACK_TO`, `DAMPED_TRACK`, `COPY_*`, `CHILD_OF`, `IK`, `SHRINKWRAP`, `FLOOR`) with **Resonite Drag-to-Slot** binding both Object `target` and Armature Bone `subtarget`.
  - **Stepped Physics & Cache Baking:** Rigid Body (`ACTIVE`/`PASSIVE`), Cloth presets (`Cotton`/`Silk`/`Leather`/`Rubber` + Pin Vertex Group), Soft Body, Collision, and cooperative non-blocking timer-driven baking (`1–2` frames/tick with live `SBMS` streaming & Free All Bakes).
  - **World HDRI, Compositor 5.3 & Non-Blocking Render Queue:** Solid / Nishita Physical Sky / HDRI (`SBTX` `HDRI_PREVIEW` mirrored into Godot `WorldEnvironment`), Blender 5.3 `scene.compositing_node_group` (Glare, Denoise, AgX/Filmic Exposure), and zero-freeze subprocess Cycles/EEVEE rendering (`subprocess.Popen`) with live progress HUD, VR Camera Shutter (`A` while gripping Camera), and pinnable high-res `SBTX` Render Result Quad.

---

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — System design, Blender 5.3 compliance, Godot 4.7+ OpenXR standards, pointer priority & optimistic 90–120Hz sync.
- [`docs/PROTOCOL.md`](docs/PROTOCOL.md) — Wire specification for JSON commands, `SBMS` v1 meshes, `SBTP` v1 Edit-Mode topology, `SBVP` v1 window portal frames, and soft leases.
