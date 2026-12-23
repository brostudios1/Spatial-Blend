"""
SpatialBlend Blender 5.30 3D Viewport Popovers, N-Panel Sidebar, Secondary Editor
Inspectors (Graph F-Modifiers incl. Envelope, NLA, VSE Strip & 20 Strip Modifiers,
Clip/Mask, Outliner, Asset Meta, 14-Category Preferences) & Dynamic F9 Adjust Last Op.
"""

from __future__ import annotations

from typing import Any

import bpy
from mesh_ops import OpResult
from panel_introspector import introspect_struct_props, _panel, _json_safe


OBJECT_VISIBILITY_TYPES = (
    ("MESH", "Mesh", "outliner_ob_mesh"),
    ("CURVE", "Curve", "outliner_ob_curve"),
    ("SURFACE", "Surface", "outliner_ob_surface"),
    ("META", "Metaball", "outliner_ob_meta"),
    ("FONT", "Text", "outliner_ob_font"),
    ("CURVES", "Hair Curves", "outliner_ob_curves"),
    ("POINTCLOUD", "Point Cloud", "outliner_ob_pointcloud"),
    ("VOLUME", "Volume", "outliner_ob_volume"),
    ("GREASEPENCIL", "Grease Pencil", "outliner_ob_greasepencil"),
    ("ARMATURE", "Armature", "outliner_ob_armature"),
    ("LATTICE", "Lattice", "outliner_ob_lattice"),
    ("EMPTY", "Empty", "outliner_ob_empty"),
    ("LIGHT", "Light", "outliner_ob_light"),
    ("LIGHT_PROBE", "Light Probe", "outliner_ob_lightprobe"),
    ("CAMERA", "Camera", "outliner_ob_camera"),
    ("SPEAKER", "Speaker", "outliner_ob_speaker"),
)

LAST_OP_SCHEMAS: dict[str, tuple[str, list[dict[str, Any]]]] = {
    "bevel": ("Bevel", [
        {"prop": "offset", "label": "Width", "kind": "FLOAT", "subtype": "DISTANCE", "value": 0.08, "soft_min": 0.0, "soft_max": 2.0},
        {"prop": "segments", "label": "Segments", "kind": "INT", "subtype": "NONE", "value": 2, "soft_min": 1, "soft_max": 16},
        {"prop": "profile", "label": "Profile", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.5, "soft_min": 0.0, "soft_max": 1.0},
        {"prop": "clamp_overlap", "label": "Clamp Overlap", "kind": "BOOL", "value": True},
        {"prop": "affect", "label": "Affect", "kind": "ENUM", "value": "EDGES", "options": ["VERTICES", "EDGES"], "option_labels": ["Vertices", "Edges"]},
    ]),
    "extrude": ("Extrude Region", [
        {"prop": "amount", "label": "Distance", "kind": "FLOAT", "subtype": "DISTANCE", "value": 0.25, "soft_min": -5.0, "soft_max": 5.0},
        {"prop": "along_normals", "label": "Along Normals", "kind": "BOOL", "value": True},
    ]),
    "inset": ("Inset Faces", [
        {"prop": "thickness", "label": "Thickness", "kind": "FLOAT", "subtype": "DISTANCE", "value": 0.1, "soft_min": 0.0, "soft_max": 2.0},
        {"prop": "depth", "label": "Depth", "kind": "FLOAT", "subtype": "DISTANCE", "value": 0.0, "soft_min": -2.0, "soft_max": 2.0},
        {"prop": "use_individual", "label": "Individual", "kind": "BOOL", "value": False},
    ]),
    "subdivide": ("Subdivide", [
        {"prop": "cuts", "label": "Number of Cuts", "kind": "INT", "value": 1, "soft_min": 1, "soft_max": 10},
        {"prop": "smoothness", "label": "Smoothness", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.0, "soft_min": 0.0, "soft_max": 1.0},
    ]),
    "loop_cut": ("Loop Cut and Slide", [
        {"prop": "cuts", "label": "Number of Cuts", "kind": "INT", "value": 1, "soft_min": 1, "soft_max": 16},
        {"prop": "smoothness", "label": "Smoothness", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.0, "soft_min": 0.0, "soft_max": 1.0},
        {"prop": "slide", "label": "Factor", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.0, "soft_min": -1.0, "soft_max": 1.0},
    ]),
    "smooth": ("Smooth Vertices", [
        {"prop": "factor", "label": "Smoothing", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.5, "soft_min": 0.0, "soft_max": 1.0},
        {"prop": "iterations", "label": "Repeat", "kind": "INT", "value": 1, "soft_min": 1, "soft_max": 20},
    ]),
    "voxel_remesh": ("Voxel Remesh", [
        {"prop": "voxel_size", "label": "Voxel Size", "kind": "FLOAT", "subtype": "DISTANCE", "value": 0.05, "soft_min": 0.005, "soft_max": 1.0},
        {"prop": "adaptivity", "label": "Adaptivity", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.0, "soft_min": 0.0, "soft_max": 1.0},
    ]),
    "add_primitive": ("Add Primitive", [
        {"prop": "size", "label": "Size", "kind": "FLOAT", "subtype": "DISTANCE", "value": 1.0, "soft_min": 0.05, "soft_max": 10.0},
        {"prop": "segments", "label": "Segments", "kind": "INT", "value": 32, "soft_min": 3, "soft_max": 128},
        {"prop": "radius", "label": "Radius", "kind": "FLOAT", "subtype": "DISTANCE", "value": 0.5, "soft_min": 0.05, "soft_max": 5.0},
    ]),
    "relax_edge_loops": ("Relax Edge Loops", [
        {"prop": "iterations", "label": "Iterations", "kind": "INT", "value": 3, "soft_min": 1, "soft_max": 12},
        {"prop": "factor", "label": "Factor", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.5, "soft_min": 0.05, "soft_max": 1.0},
    ]),
    "curve_edge_loops": ("Curve Edge Loops", [
        {"prop": "factor", "label": "Factor", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.65, "soft_min": 0.05, "soft_max": 1.0},
    ]),
    "space_edge_loops": ("Space Edge Loops", [
        {"prop": "factor", "label": "Factor", "kind": "FLOAT", "subtype": "FACTOR", "value": 1.0, "soft_min": 0.05, "soft_max": 1.0},
    ]),
    "flatten_elements": ("Flatten Elements", [
        {"prop": "factor", "label": "Factor", "kind": "FLOAT", "subtype": "FACTOR", "value": 1.0, "soft_min": 0.0, "soft_max": 1.0},
        {"prop": "method", "label": "Method", "kind": "ENUM", "value": "BEST_FIT", "options": ["BEST_FIT", "NORMAL", "VIEW"], "option_labels": ["Best Fit", "Normal", "View"]},
    ]),
}

_LAST_OP_PARAM_ALIASES: dict[str, tuple[str, ...]] = {
    "offset": ("width",),
    "amount": ("distance",),
    "iterations": ("repeat",),
}

_DEFAULT_OUTLINER_FILTER: dict[str, Any] = {
    "display_mode": "VIEW_LAYER",
    "show_restrict_select": True,
    "show_restrict_viewport": True,
    "show_restrict_render": True,
    "show_restrict_holdout": False,
    "show_restrict_indirect": False,
}


def _iter_fcurves(action: Any) -> list[Any]:
    if action is None:
        return []
    fcurves: list[Any] = []
    if getattr(action, "layers", None):
        for layer in action.layers:
            for strip in getattr(layer, "strips", ()):
                for cb in getattr(strip, "channelbags", ()):
                    fcurves.extend(list(getattr(cb, "fcurves", ())))
    if not fcurves and hasattr(action, "fcurves"):
        fcurves = list(action.fcurves)
    return fcurves


class ViewportInspectorOpsHandler:
    """Handlers for 3D Viewport Popovers, N-Panel Sidebar, Secondary Editor Inspectors & F9 Schema."""

    def __init__(self, engine: Any = None) -> None:
        self.engine = engine

    def _rev(self) -> int:
        return int(getattr(self.engine, "revision", 0)) if self.engine else 0

    def _resolve_obj(self, object_id: str) -> Any:
        if object_id:
            o = bpy.data.objects.get(object_id)
            if o is not None:
                return o
        return getattr(bpy.context.view_layer.objects, "active", None) or (
            bpy.data.objects[0] if len(bpy.data.objects) else None
        )

    # ------------------------------------------------------------------
    # 1. All 8 3D Viewport Header Popovers
    # ------------------------------------------------------------------

    def op_get_viewport_popover(self, object_id: str, params: dict[str, Any]) -> OpResult:
        pop = str(params.get("popover", "snapping")).lower()
        scene = bpy.context.scene
        ts = scene.tool_settings
        header_toggles: list[dict[str, Any]] = []
        panels: list[dict[str, Any]] = []
        title = ""

        if pop == "orientations":
            title = "Transform Orientations"
            slots = getattr(scene, "transform_orientation_slots", None)
            slot = slots[0] if slots else None
            props = introspect_struct_props(slot, ["type"]) if slot else [
                {"prop": "type", "label": "Orientation", "kind": "ENUM", "value": "GLOBAL",
                 "options": ["GLOBAL", "LOCAL", "NORMAL", "GIMBAL", "VIEW", "CURSOR"],
                 "option_labels": ["Global", "Local", "Normal", "Gimbal", "View", "Cursor"]}
            ]
            panels = [_panel("pop_orient", "Transform Orientations", "orientation_slot", props, icon="orientation_global")]

        elif pop == "pivot":
            title = "Transform Pivot Point"
            panels = [_panel("pop_pivot", "Pivot Point", "scene.tool_settings", introspect_struct_props(
                ts, ["transform_pivot_point", "use_transform_pivot_point_align"]
            ), icon="pivot_median")]

        elif pop == "snapping":
            title = "Snapping"
            panels = [_panel("pop_snap", "Snapping", "scene.tool_settings", introspect_struct_props(
                ts, ["use_snap", "snap_target", "snap_elements_base", "use_snap_align_rotation",
                     "use_snap_peel_object", "use_snap_backface_culling", "use_snap_translate",
                     "use_snap_rotate", "use_snap_scale"]
            ), icon="snap_on")]

        elif pop == "proportional":
            title = "Proportional Editing"
            panels = [_panel("pop_prop", "Proportional Editing", "scene.tool_settings", introspect_struct_props(
                ts, ["use_proportional_edit", "use_proportional_connected", "use_proportional_projected",
                     "proportional_edit_falloff", "proportional_size"]
            ), icon="proportional_on")]

        elif pop == "overlays":
            title = "Viewport Overlays"
            panels = [
                _panel("pop_ov_guides", "Guides", "viewport_overlay", [
                    {"prop": "show_floor", "label": "Floor", "kind": "BOOL", "value": True},
                    {"prop": "show_axis_x", "label": "Axes X", "kind": "BOOL", "value": True},
                    {"prop": "show_axis_y", "label": "Axes Y", "kind": "BOOL", "value": True},
                    {"prop": "show_axis_z", "label": "Axes Z", "kind": "BOOL", "value": False},
                    {"prop": "grid_scale", "label": "Grid Scale", "kind": "FLOAT", "value": 1.0, "soft_min": 0.01, "soft_max": 10.0},
                ], icon="overlay"),
                _panel("pop_ov_geo", "Geometry & Objects", "viewport_overlay", [
                    {"prop": "show_wireframes", "label": "Wireframe", "kind": "BOOL", "value": False},
                    {"prop": "show_face_orientation", "label": "Face Orientation", "kind": "BOOL", "value": False},
                    {"prop": "show_stats", "label": "Statistics", "kind": "BOOL", "value": True},
                    {"prop": "show_object_origins", "label": "Origins", "kind": "BOOL", "value": True},
                    {"prop": "show_relationship_lines", "label": "Relationship Lines", "kind": "BOOL", "value": True},
                    {"prop": "show_mesh_normals", "label": "Edit Normals", "kind": "BOOL", "value": False},
                ]),
            ]

        elif pop == "shading":
            title = "Viewport Shading"
            panels = [
                _panel("pop_shading", "Viewport Shading", "viewport_shading", [
                    {"prop": "type", "label": "Mode", "kind": "ENUM", "value": "MATERIAL",
                     "options": ["WIREFRAME", "SOLID", "MATERIAL", "RENDERED"],
                     "option_labels": ["Wireframe", "Solid", "Material Preview", "Rendered"]},
                    {"prop": "light", "label": "Lighting", "kind": "ENUM", "value": "STUDIO",
                     "options": ["STUDIO", "MATCAP", "FLAT"], "option_labels": ["Studio", "MatCap", "Flat"]},
                    {"prop": "color_type", "label": "Color", "kind": "ENUM", "value": "MATERIAL",
                     "options": ["MATERIAL", "OBJECT", "ATTRIBUTE", "SINGLE", "RANDOM"],
                     "option_labels": ["Material", "Object", "Attribute", "Single", "Random"]},
                    {"prop": "show_backface_culling", "label": "Backface Culling", "kind": "BOOL", "value": False},
                    {"prop": "show_xray", "label": "X-Ray", "kind": "BOOL", "value": False},
                    {"prop": "xray_alpha", "label": "X-Ray Alpha", "kind": "FLOAT", "subtype": "FACTOR", "value": 0.5, "soft_min": 0.0, "soft_max": 1.0},
                    {"prop": "show_shadows", "label": "Shadow", "kind": "BOOL", "value": True},
                    {"prop": "show_cavity", "label": "Cavity", "kind": "BOOL", "value": False},
                ], icon="shading_solid"),
            ]

        elif pop == "gizmos":
            title = "Viewport Gizmos"
            panels = [
                _panel("pop_gizmos", "Viewport Gizmos", "viewport_gizmos", [
                    {"prop": "show_gizmo", "label": "Show Gizmos", "kind": "BOOL", "value": True},
                    {"prop": "show_gizmo_navigate", "label": "Navigate", "kind": "BOOL", "value": True},
                    {"prop": "show_gizmo_tool", "label": "Active Tool", "kind": "BOOL", "value": True},
                    {"prop": "show_gizmo_object_translate", "label": "Move", "kind": "BOOL", "value": True},
                    {"prop": "show_gizmo_object_rotate", "label": "Rotate", "kind": "BOOL", "value": True},
                    {"prop": "show_gizmo_object_scale", "label": "Scale", "kind": "BOOL", "value": True},
                    {"prop": "show_gizmo_empty", "label": "Empty", "kind": "BOOL", "value": True},
                    {"prop": "show_gizmo_light", "label": "Light", "kind": "BOOL", "value": True},
                    {"prop": "show_gizmo_camera", "label": "Camera", "kind": "BOOL", "value": True},
                ], icon="gizmo"),
            ]

        elif pop == "object_visibility":
            title = "Object Type Visibility"
            rows = []
            for ot, lbl, ic in OBJECT_VISIBILITY_TYPES:
                count = sum(1 for o in bpy.data.objects if o.type == ot)
                rows.append({
                    "id": ot,
                    "label": f"{lbl} ({count})" if count else lbl,
                    "icon": ic,
                    "visible": True,
                    "selectable": True,
                })
            header_toggles = rows
            panels = [_panel("pop_obj_vis", "Selectability & Visibility", "viewport_object_visibility", [], icon="hide_off")]

        else:
            return OpResult(False, "get_viewport_popover", object_id, f"Unknown popover: {pop}", self._rev())

        return OpResult(
            True,
            "get_viewport_popover",
            object_id,
            f"Popover '{pop}' ready",
            self._rev(),
            extra_events=[{
                "type": "viewport_popover_state",
                "popover": pop,
                "title": title,
                "header_toggles": header_toggles,
                "panels": panels,
            }],
        )

    # ------------------------------------------------------------------
    # 2. 3D Viewport N-Panel Sidebar (Item / Tool / View)
    # ------------------------------------------------------------------

    def op_get_viewport_sidebar(self, object_id: str, params: dict[str, Any]) -> OpResult:
        tab = str(params.get("tab", "tool")).lower()
        obj = self._resolve_obj(object_id)
        oid = obj.name if obj else str(object_id or "")
        scene = bpy.context.scene
        ts = scene.tool_settings
        panels: list[dict[str, Any]] = []

        if tab == "item":
            if obj is not None:
                tf = introspect_struct_props(obj, ["location", "rotation_euler", "scale", "dimensions"])
                lock_map = {"location": "lock_location", "rotation_euler": "lock_rotation", "scale": "lock_scale"}
                for p in tf:
                    lp = lock_map.get(p["prop"])
                    if lp and hasattr(obj, lp):
                        p["lock_prop"] = lp
                        p["locks"] = [bool(x) for x in getattr(obj, lp)]
                panels.append(_panel("n_item_tf", "Transform", "object", tf, icon="object_data"))
                if obj.type == "MESH":
                    panels.append(_panel("n_item_edit", "Edit Mesh Data", "object.data", [
                        {"prop": "_verts", "label": "Vertices", "kind": "INT", "value": len(obj.data.vertices), "readonly": True},
                        {"prop": "_faces", "label": "Faces", "kind": "INT", "value": len(obj.data.polygons), "readonly": True},
                    ]))
        elif tab == "tool":
            panels.append(_panel("n_tool_options", "Active Tool & Options", "scene.tool_settings", introspect_struct_props(
                ts, ["use_mesh_automerge", "double_threshold", "use_transform_correct_face_attributes",
                     "proportional_edit_falloff", "proportional_size"]
            ), icon="tool_settings"))
            sculpt = getattr(ts, "sculpt", None)
            if sculpt is not None:
                panels.append(_panel("n_tool_symmetry", "Symmetry & Dyntopo", "scene.tool_settings.sculpt", introspect_struct_props(
                    sculpt, ["use_symmetry_x", "use_symmetry_y", "use_symmetry_z", "detail_size", "gravity"]
                ), icon="mod_mirror"))
        elif tab == "view":
            panels.append(_panel("n_view_cursor", "3D Cursor", "scene.cursor", introspect_struct_props(
                scene.cursor, ["location", "rotation_euler", "rotation_mode"]
            ), icon="cursor"))
            cam = scene.camera.data if scene.camera and scene.camera.type == "CAMERA" else None
            if cam is not None:
                panels.append(_panel("n_view_lens", "View / Active Camera", "object.data", introspect_struct_props(
                    cam, ["lens", "clip_start", "clip_end"]
                ), icon="camera_data"))
        else:
            return OpResult(False, "get_viewport_sidebar", oid, f"Unknown sidebar tab: {tab}", self._rev())

        return OpResult(
            True,
            "get_viewport_sidebar",
            oid,
            f"Viewport sidebar '{tab}' ({len(panels)} panels)",
            self._rev(),
            extra_events=[{
                "type": "viewport_sidebar_state",
                "tab": tab,
                "object_id": oid,
                "panels": panels,
            }],
        )

    # ------------------------------------------------------------------
    # 3. Secondary Editor Inspectors (Graph/NLA/VSE/Clip/Outliner/Asset/Prefs)
    # ------------------------------------------------------------------

    def _get_outliner_filter_state(self) -> dict[str, Any]:
        if self.engine is not None:
            st = getattr(self.engine, "_outliner_filter_state", None)
            if not isinstance(st, dict):
                st = dict(_DEFAULT_OUTLINER_FILTER)
                setattr(self.engine, "_outliner_filter_state", st)
            return st
        return dict(_DEFAULT_OUTLINER_FILTER)

    def op_get_editor_inspector(self, object_id: str, params: dict[str, Any]) -> OpResult:
        editor = str(params.get("editor", "graph")).lower()
        obj = self._resolve_obj(object_id)
        oid = obj.name if obj else str(object_id or "")
        scene = bpy.context.scene
        panels: list[dict[str, Any]] = []

        if editor == "graph":
            action = obj.animation_data.action if (obj and getattr(obj, "animation_data", None)) else None
            fcurves = _iter_fcurves(action)
            owner_key = oid or (action.name if action is not None else "")
            for fc_idx, fc in enumerate(fcurves[:8]):
                for midx, mod in enumerate(fc.modifiers):
                    rpath = f"fmodifier:{owner_key}:{fc_idx}:{midx}"
                    if mod.type == "ENVELOPE":
                        props = [
                            {"prop": "reference_value", "label": "Reference Value", "kind": "FLOAT", "value": float(mod.reference_value), "soft_min": -100.0, "soft_max": 100.0},
                            {"prop": "default_min", "label": "Default Min", "kind": "FLOAT", "value": float(mod.default_min), "soft_min": -100.0, "soft_max": 100.0},
                            {"prop": "default_max", "label": "Default Max", "kind": "FLOAT", "value": float(mod.default_max), "soft_min": -100.0, "soft_max": 100.0},
                        ]
                        pts = getattr(mod, "control_points", ())
                        subs = [
                            _panel(f"fenv_pts_{midx}", f"Control Points ({len(pts)})", rpath, [
                                {"prop": f"_pt_{i}", "label": f"F {cp.frame:.1f}", "kind": "STRING", "value": f"[{cp.min:.2f}, {cp.max:.2f}]", "readonly": True}
                                for i, cp in enumerate(pts)
                            ])
                        ]
                        panels.append(_panel(
                            f"fmod_{fc.data_path}_{fc.array_index}_{midx}",
                            f"Envelope ({fc.data_path}[{fc.array_index}])",
                            rpath,
                            props,
                            icon="mod_envelope",
                            card_style="stack_card",
                            subpanels=subs,
                            actions=[{"label": "+ Add Control Point", "icon": "add", "op": "fmodifier_op",
                                      "params": {"action": "add_envelope_point", "data_path": fc.data_path, "array_index": fc.array_index, "frame": float(scene.frame_current), "min": -1.0, "max": 1.0}}],
                        ))
                    else:
                        panels.append(_panel(
                            f"fmod_{fc.data_path}_{fc.array_index}_{midx}",
                            f"{mod.type.title()} ({fc.data_path}[{fc.array_index}])",
                            rpath,
                            introspect_struct_props(mod, max_props=12),
                            icon="modifier",
                            card_style="stack_card",
                        ))

        elif editor == "nla":
            tracks = obj.animation_data.nla_tracks if (obj and getattr(obj, "animation_data", None)) else ()
            for tidx, tr in enumerate(tracks):
                for sidx, st in enumerate(tr.strips):
                    panels.append(_panel(f"nla_{tidx}_{sidx}_{st.name}", f"Strip: {st.name}", f"nla_strip:{oid}:{tidx}:{sidx}", introspect_struct_props(
                        st, ["frame_start", "frame_end", "blend_type", "influence", "repeat", "scale", "mute"]
                    ), icon="nla"))

        elif editor == "vse":
            sed = scene.sequence_editor
            strips = (getattr(sed, "strips", None) or getattr(sed, "sequences", None)) if sed else None
            sname = str(params.get("strip_name") or "")
            st = strips.get(sname) if (strips and sname) else (strips[0] if strips and len(strips) else None)
            if st is not None:
                panels.append(_panel("vse_comp", f"Strip: {st.name} — Compositing & Time", f"vse_strip:{st.name}", introspect_struct_props(
                    st, ["blend_type", "blend_alpha", "channel", "frame_start", "frame_final_duration", "mute", "color_saturation", "color_multiply"]
                ), icon="sequence"))
                if getattr(st, "transform", None) is not None:
                    panels.append(_panel("vse_tf", "Transform", f"vse_strip:{st.name}.transform", introspect_struct_props(
                        st.transform, ["offset_x", "offset_y", "scale_x", "scale_y", "rotation", "filter"]
                    )))
                for mod in getattr(st, "modifiers", ()):
                    panels.append(_panel(
                        f"vse_mod_{mod.name}",
                        f"{mod.name} ({mod.type})",
                        f"vse_mod:{st.name}:{mod.name}",
                        introspect_struct_props(mod, max_props=14),
                        icon="modifier",
                        card_style="stack_card",
                    ))

        elif editor == "clip":
            clip = bpy.data.movieclips[0] if len(bpy.data.movieclips) else None
            if clip is not None:
                panels.append(_panel("clip_cam", f"Clip: {clip.name} — Camera", f"clip_camera:{clip.name}", introspect_struct_props(
                    clip.tracking.camera, ["sensor_width", "focal_length", "k1", "k2", "k3"]
                ), icon="tracker"))
            for mk in bpy.data.masks:
                panels.append(_panel(f"mask_{mk.name}", f"Mask: {mk.name}", f"mask:{mk.name}", [
                    {"prop": "_layers", "label": "Layers", "kind": "INT", "value": len(mk.layers), "readonly": True},
                    {"prop": "_frame_start", "label": "Frame Start", "kind": "INT", "value": int(mk.frame_start), "readonly": True},
                ], icon="mod_mask"))

        elif editor == "outliner":
            of = self._get_outliner_filter_state()
            panels.append(_panel("outliner_filter", "Outliner Display & Restriction Filters", "outliner_filter", [
                {"prop": "display_mode", "label": "Display Mode", "kind": "ENUM", "value": str(of.get("display_mode", "VIEW_LAYER")),
                 "options": ["VIEW_LAYER", "SCENES", "BLENDER_FILE", "DATA_API", "ORPHAN_DATA", "LIBRARY_OVERRIDES"],
                 "option_labels": ["View Layer", "Scenes", "Blender File", "Data API", "Orphan Data", "Library Overrides"]},
                {"prop": "show_restrict_select", "label": "Selectable", "kind": "BOOL", "value": bool(of.get("show_restrict_select", True))},
                {"prop": "show_restrict_viewport", "label": "Hide in Viewport", "kind": "BOOL", "value": bool(of.get("show_restrict_viewport", True))},
                {"prop": "show_restrict_render", "label": "Disable in Renders", "kind": "BOOL", "value": bool(of.get("show_restrict_render", True))},
                {"prop": "show_restrict_holdout", "label": "Holdout", "kind": "BOOL", "value": bool(of.get("show_restrict_holdout", False))},
                {"prop": "show_restrict_indirect", "label": "Indirect Only", "kind": "BOOL", "value": bool(of.get("show_restrict_indirect", False))},
            ], icon="outliner"))

        elif editor == "asset":
            ad = getattr(obj, "asset_data", None) if obj else None
            if ad is not None:
                panels.append(_panel("asset_meta", f"Asset Metadata: {obj.name}", f"asset_meta:object:{obj.name}", introspect_struct_props(
                    ad, ["description", "author", "copyright", "license"]
                ), icon="asset_manager"))

        elif editor == "preferences":
            cat = str(params.get("category", "editing")).lower()
            prefs = bpy.context.preferences
            theme0 = prefs.themes[0] if len(prefs.themes) > 0 else None
            cat_map = {
                "interface": ("Interface", "prefs.view", prefs.view, ["ui_scale", "ui_line_width", "show_tooltips", "show_developer_ui", "color_picker_type", "show_splash"]),
                "themes": ("Themes", "prefs.themes", theme0, ["name"] if theme0 else []),
                "viewport": ("Viewport", "prefs.view", prefs.view, ["gizmo_size", "gizmo_size_navigate_v3d", "use_region_overlap", "use_auto_perspective", "pie_tap_timeout"]),
                "lights": ("Lights", "prefs.view", prefs.view, ["show_object_info", "show_view_name", "show_playback_fps"]),
                "editing": ("Editing", "prefs.edit", prefs.edit, ["undo_steps", "undo_memory_limit", "use_global_undo", "keyframe_new_interpolation_type", "use_negative_frames"]),
                "animation": ("Animation", "prefs.edit", prefs.edit, ["keyframe_new_interpolation_type", "keyframe_new_handle_type", "use_keyframe_insert_needed", "use_keyframe_cycle_aware", "fcurve_new_auto_smoothing"]),
                "addons": ("Add-ons", "prefs.view", prefs.view, ["show_developer_ui"]),
                "input": ("Input", "prefs.inputs", prefs.inputs, ["use_mouse_emulate_3_button", "use_emulate_numpad", "use_mouse_continuous", "use_mouse_depth_navigate"]),
                "navigation": ("Navigation", "prefs.inputs", prefs.inputs, ["view_rotate_method", "use_zoom_to_mouse", "use_rotate_around_active", "invert_mouse_zoom", "invert_zoom_wheel"]),
                "keymap": ("Keymap", "prefs.keymap", getattr(prefs, "keymap", None), ["active_keyconfig", "show_ui_keyconfig"]),
                "system": ("System", "prefs.system", prefs.system, ["memory_cache_limit", "scrollback", "anisotropic_filter", "audio_device", "audio_channels"]),
                "save_load": ("Save & Load", "prefs.filepaths", prefs.filepaths, ["use_auto_save_temporary_files", "auto_save_time", "save_version", "use_relative_paths"]),
                "file_paths": ("File Paths", "prefs.filepaths", prefs.filepaths, ["font_directory", "texture_directory", "render_output_directory", "temporary_directory"]),
                "experimental": ("Experimental", "prefs.experimental", getattr(prefs, "experimental", None), ["use_undo_legacy", "use_extended_asset_browser"]),
            }
            lbl, rp, st, pnames = cat_map.get(cat, cat_map["editing"])
            panels.append(_panel(f"prefs_{cat}", lbl, rp, introspect_struct_props(st, pnames) if st is not None else [], icon="preferences"))

        else:
            return OpResult(False, "get_editor_inspector", oid, f"Unknown editor inspector: {editor}", self._rev())

        return OpResult(
            True,
            "get_editor_inspector",
            oid,
            f"Editor inspector '{editor}' ({len(panels)} panels)",
            self._rev(),
            extra_events=[{
                "type": "editor_inspector_state",
                "editor": editor,
                "object_id": oid,
                "panels": panels,
            }],
        )

    # ------------------------------------------------------------------
    # 4. Dynamic F9 Adjust Last Operation Schema
    # ------------------------------------------------------------------

    def op_get_last_op_schema(self, object_id: str, params: dict[str, Any]) -> OpResult:
        rec = getattr(self.engine, "_last_op_record", None) if self.engine else None
        req_op = str(params.get("op") or "").strip().lower()
        if req_op:
            op_name = req_op
            if isinstance(rec, dict) and str(rec.get("op") or "").lower() == req_op:
                oid = str(rec.get("object_id") or object_id or "")
                last_params = dict(rec.get("params") or {})
            else:
                oid = str(object_id or "")
                last_params = {}
        elif isinstance(rec, dict) and rec.get("op"):
            op_name = str(rec["op"]).strip().lower()
            oid = str(rec.get("object_id") or object_id or "")
            last_params = dict(rec.get("params") or {})
        else:
            op_name = ""
            oid = str(object_id or "")
            last_params = {}

        entry = LAST_OP_SCHEMAS.get(op_name)
        if entry is None:
            label = f"{op_name} (Not Adjustable)" if op_name else "No Adjustable Operation"
            return OpResult(
                True,
                "get_last_op_schema",
                oid,
                f"No adjustable schema for '{op_name}'" if op_name else "No adjustable operation",
                self._rev(),
                extra_events=[{
                    "type": "last_op_schema_state",
                    "op": op_name,
                    "label": label,
                    "object_id": oid,
                    "supported": False,
                    "props": [],
                }],
            )

        label, template = entry
        props = []
        for p in template:
            cp = dict(p)
            pkey = cp["prop"]
            if pkey in last_params:
                cp["value"] = _json_safe(last_params[pkey])
            else:
                for alias in _LAST_OP_PARAM_ALIASES.get(pkey, ()):
                    if alias in last_params:
                        cp["value"] = _json_safe(last_params[alias])
                        break
            props.append(cp)

        return OpResult(
            True,
            "get_last_op_schema",
            oid,
            f"Last op schema: {label}",
            self._rev(),
            extra_events=[{
                "type": "last_op_schema_state",
                "op": op_name,
                "label": label,
                "object_id": oid,
                "supported": True,
                "props": props,
            }],
        )
