## SpatialBlend VR UI & UX Polish Directives

Before asking the user to test changes in VR, self-audit and refactor SpatialBlend's UI using Godot MCP and Blender MCP so it matches Gravity Sketch–level intuitiveness while preserving Blender muscle memory:

1. **Dynamic Context-Bound Radial Menu (`Mode × Selection`):**
   - Bind radial slices dynamically to the active Blender mode and selection type received from `blender_host` (Object, Edit-Vertex/Edge/Face, Weight Paint, Pose/Animation, Shader/Geometry Nodes).
   - Limit primary radial rings to 6–8 slices; move tool settings and sliders to the non-dominant hand context dock.
   - Include a clear icon, concise action verb, and subtle Blender hotkey badge on each slice.

2. **Forgiving Volumetric Selection & Ergonomics:**
   - Replace pinpoint ray-only hits with volumetric sphere/cone proximity detection, generous `Area3D` hit padding, magnetic hover snapping, and visual hover feedback (scale `1.08x`, highlight rim, and haptic tick hook).
   - Ensure zero overlapping colliders and proper render priority on all floating panels and radial wedges.

3. **Closed-Loop Flatscreen Verification (No Headset Required):**
   - Run SpatialBlend in flatscreen mode (or trigger `F8` to toggle VR-to-flatscreen camera control) when launching via Godot MCP `game_start`.
   - Use mouse/keyboard input simulation or mock VR controller nodes to hover and trigger radial menu slices and context dock buttons.
   - Capture Godot viewport screenshots across Object, Edit, Weight Paint, and Animation states driven by Blender MCP to verify menu layout, hitboxes, and legibility before asking the user to test in VR.
