#!/usr/bin/env python3
"""
SpatialBlend RNA Introspector (Blender 5.3).

Live-introspects Blender RNA for modifiers, Grease Pencil ShaderFX, constraints,
and arbitrary RNA structs. Produces JSON-serializable catalogs and property
descriptors consumed by the SpatialBlend VR panel layer.

All data is derived from `bpy.types.*.bl_rna` at runtime when Blender is
available; a complete static fallback table is provided for headless unit tests.
"""

from __future__ import annotations

import math
from typing import Any

try:
    import bpy  # type: ignore[import-not-found]

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    HAS_BPY = False


# ---------------------------------------------------------------------------
# Modifier icon map (Blender 5.3)
# ---------------------------------------------------------------------------

MODIFIER_ICON_MAP: dict[str, str] = {
    # Mesh / Curve / Surface / Font / Lattice / Volume / PointCloud
    "DATA_TRANSFER": "mod_data_transfer",
    "MESH_CACHE": "mod_meshcache_mordibas",
    "MESH_SEQUENCE_CACHE": "mod_meshcache_mordibas",
    "NORMAL_EDIT": "mod_normal_edit",
    "WEIGHTED_NORMAL": "mod_weighted_normal",
    "UV_PROJECT": "mod_uvproject",
    "UV_WARP": "mod_uvwarp",
    "VERTEX_WEIGHT_EDIT": "mod_vertex_weight_edit",
    "VERTEX_WEIGHT_MIX": "mod_vertex_weight_mix",
    "VERTEX_WEIGHT_PROXIMITY": "mod_vertex_weight_proximity",
    "ARRAY": "mod_array",
    "BEVEL": "mod_bevel",
    "BOOLEAN": "mod_boolean",
    "BUILD": "mod_build",
    "DECIMATE": "mod_decimate",
    "EDGE_SPLIT": "mod_edgesplit",
    "MASK": "mod_mask",
    "MIRROR": "mod_mirror",
    "MULTIRES": "mod_multires",
    "REMESH": "mod_remesh",
    "SCREW": "mod_screw",
    "SKIN": "mod_skin",
    "SOLIDIFY": "mod_solidify",
    "SUBSURF": "mod_subsurf",
    "TRIANGULATE": "mod_triangulate",
    "WELD": "mod_weld",
    "WIREFRAME": "mod_wireframe",
    "ARMATURE": "mod_armature",
    "CAST": "mod_cast",
    "CURVE": "mod_curve",
    "DISPLACE": "mod_displace",
    "HOOK": "mod_hook",
    "LAPLACIANDEFORM": "mod_laplaciandeform",
    "LATTICE": "mod_lattice",
    "MESH_DEFORM": "mod_meshdeform",
    "SHRINKWRAP": "mod_shrinkwrap",
    "SIMPLE_DEFORM": "mod_simpledeform",
    "SMOOTH": "mod_smooth",
    "CORRECTIVE_SMOOTH": "mod_correctivesmooth",
    "LAPLACIANSMOOTH": "mod_laplaciansmooth",
    "SURFACE_DEFORM": "mod_surfacedeform",
    "WARP": "mod_warp",
    "WAVE": "mod_wave",
    "VOLUME_DISPLACE": "mod_displace",
    "CLOTH": "mod_cloth",
    "COLLISION": "mod_collision",
    "DYNAMIC_PAINT": "mod_dynamicpaint",
    "EXPLODE": "mod_explode",
    "FLUID": "mod_fluid",
    "OCEAN": "mod_ocean",
    "PARTICLE_INSTANCE": "mod_particle_instance",
    "PARTICLE_SYSTEM": "mod_particlesystem",
    "SOFT_BODY": "mod_soft",
    "SURFACE": "mod_surface",
    "FLUID_SIMULATION": "mod_fluid",
    "NODES": "geometry_nodes",
    # Grease Pencil (Blender 5.3)
    "GREASE_PENCIL_TEXTURE": "mod_texture",
    "GREASE_PENCIL_TIME": "mod_time",
    "GREASE_PENCIL_VERTEX_WEIGHT_ANGLE": "mod_vertex_weight_angle",
    "GREASE_PENCIL_VERTEX_WEIGHT_PROXIMITY": "mod_vertex_weight_proximity",
    "GREASE_PENCIL_ARRAY": "mod_array",
    "GREASE_PENCIL_BUILD": "mod_build",
    "GREASE_PENCIL_DASH": "mod_dash",
    "GREASE_PENCIL_ENVELOPE": "mod_envelope",
    "GREASE_PENCIL_LENGTH": "mod_length",
    "LINEART": "mod_lineart",
    "GREASE_PENCIL_MIRROR": "mod_mirror",
    "GREASE_PENCIL_MULTIPLY": "mod_multiply",
    "GREASE_PENCIL_OUTLINE": "mod_outline",
    "GREASE_PENCIL_SIMPLIFY": "mod_simplify",
    "GREASE_PENCIL_SUBDIV": "mod_subdiv",
    "GREASE_PENCIL_ARMATURE": "mod_armature",
    "GREASE_PENCIL_HOOK": "mod_hook",
    "GREASE_PENCIL_LATTICE": "mod_lattice",
    "GREASE_PENCIL_NOISE": "mod_noise",
    "GREASE_PENCIL_OFFSET": "mod_offset",
    "GREASE_PENCIL_SHRINKWRAP": "mod_shrinkwrap",
    "GREASE_PENCIL_SMOOTH": "mod_smooth",
    "GREASE_PENCIL_THICKNESS": "mod_thickness",
    "GREASE_PENCIL_COLOR": "mod_color",
    "GREASE_PENCIL_OPACITY": "mod_opacity",
    "GREASE_PENCIL_TINT": "mod_tint",
}


# ---------------------------------------------------------------------------
# Static fallback catalogs (Blender 5.3)
# ---------------------------------------------------------------------------

_FALLBACK_MODIFIER_TYPES: dict[str, str] = {
    "DATA_TRANSFER": "Data Transfer",
    "MESH_CACHE": "Mesh Cache",
    "MESH_SEQUENCE_CACHE": "Mesh Sequence Cache",
    "NORMAL_EDIT": "Normal Edit",
    "WEIGHTED_NORMAL": "Weighted Normal",
    "UV_PROJECT": "UV Project",
    "UV_WARP": "UV Warp",
    "VERTEX_WEIGHT_EDIT": "Vertex Weight Edit",
    "VERTEX_WEIGHT_MIX": "Vertex Weight Mix",
    "VERTEX_WEIGHT_PROXIMITY": "Vertex Weight Proximity",
    "ARRAY": "Array",
    "BEVEL": "Bevel",
    "BOOLEAN": "Boolean",
    "BUILD": "Build",
    "DECIMATE": "Decimate",
    "EDGE_SPLIT": "Edge Split",
    "MASK": "Mask",
    "MIRROR": "Mirror",
    "MULTIRES": "Multiresolution",
    "REMESH": "Remesh",
    "SCREW": "Screw",
    "SKIN": "Skin",
    "SOLIDIFY": "Solidify",
    "SUBSURF": "Subdivision Surface",
    "TRIANGULATE": "Triangulate",
    "WELD": "Weld",
    "WIREFRAME": "Wireframe",
    "ARMATURE": "Armature",
    "CAST": "Cast",
    "CURVE": "Curve",
    "DISPLACE": "Displace",
    "HOOK": "Hook",
    "LAPLACIANDEFORM": "Laplacian Deform",
    "LATTICE": "Lattice",
    "MESH_DEFORM": "Mesh Deform",
    "SHRINKWRAP": "Shrinkwrap",
    "SIMPLE_DEFORM": "Simple Deform",
    "SMOOTH": "Smooth",
    "CORRECTIVE_SMOOTH": "Corrective Smooth",
    "LAPLACIANSMOOTH": "Laplacian Smooth",
    "SURFACE_DEFORM": "Surface Deform",
    "WARP": "Warp",
    "WAVE": "Wave",
    "VOLUME_DISPLACE": "Volume Displace",
    "CLOTH": "Cloth",
    "COLLISION": "Collision",
    "DYNAMIC_PAINT": "Dynamic Paint",
    "EXPLODE": "Explode",
    "FLUID": "Fluid",
    "OCEAN": "Ocean",
    "PARTICLE_INSTANCE": "Particle Instance",
    "PARTICLE_SYSTEM": "Particle System",
    "SOFT_BODY": "Soft Body",
    "SURFACE": "Surface",
    "FLUID_SIMULATION": "Fluid Simulation",
    "NODES": "Geometry Nodes",
    "GREASE_PENCIL_TEXTURE": "Texture",
    "GREASE_PENCIL_TIME": "Time Offset",
    "GREASE_PENCIL_VERTEX_WEIGHT_ANGLE": "Vertex Weight Angle",
    "GREASE_PENCIL_VERTEX_WEIGHT_PROXIMITY": "Vertex Weight Proximity",
    "GREASE_PENCIL_ARRAY": "Array",
    "GREASE_PENCIL_BUILD": "Build",
    "GREASE_PENCIL_DASH": "Dash",
    "GREASE_PENCIL_ENVELOPE": "Envelope",
    "GREASE_PENCIL_LENGTH": "Length",
    "LINEART": "Line Art",
    "GREASE_PENCIL_MIRROR": "Mirror",
    "GREASE_PENCIL_MULTIPLY": "Multiply",
    "GREASE_PENCIL_OUTLINE": "Outline",
    "GREASE_PENCIL_SIMPLIFY": "Simplify",
    "GREASE_PENCIL_SUBDIV": "Subdivide",
    "GREASE_PENCIL_ARMATURE": "Armature",
    "GREASE_PENCIL_HOOK": "Hook",
    "GREASE_PENCIL_LATTICE": "Lattice",
    "GREASE_PENCIL_NOISE": "Noise",
    "GREASE_PENCIL_OFFSET": "Offset",
    "GREASE_PENCIL_SHRINKWRAP": "Shrinkwrap",
    "GREASE_PENCIL_SMOOTH": "Smooth",
    "GREASE_PENCIL_THICKNESS": "Thickness",
    "GREASE_PENCIL_COLOR": "Color",
    "GREASE_PENCIL_OPACITY": "Opacity",
    "GREASE_PENCIL_TINT": "Tint",
}

_GP_CATEGORIES: dict[str, tuple[str, ...]] = {
    "Edit": (
        "GREASE_PENCIL_TEXTURE",
        "GREASE_PENCIL_TIME",
        "GREASE_PENCIL_VERTEX_WEIGHT_ANGLE",
        "GREASE_PENCIL_VERTEX_WEIGHT_PROXIMITY",
    ),
    "Generate": (
        "GREASE_PENCIL_ARRAY",
        "GREASE_PENCIL_BUILD",
        "GREASE_PENCIL_DASH",
        "GREASE_PENCIL_ENVELOPE",
        "GREASE_PENCIL_LENGTH",
        "LINEART",
        "GREASE_PENCIL_MIRROR",
        "GREASE_PENCIL_MULTIPLY",
        "GREASE_PENCIL_OUTLINE",
        "GREASE_PENCIL_SIMPLIFY",
        "GREASE_PENCIL_SUBDIV",
    ),
    "Deform": (
        "GREASE_PENCIL_ARMATURE",
        "GREASE_PENCIL_HOOK",
        "GREASE_PENCIL_LATTICE",
        "GREASE_PENCIL_NOISE",
        "GREASE_PENCIL_OFFSET",
        "GREASE_PENCIL_SHRINKWRAP",
        "GREASE_PENCIL_SMOOTH",
        "GREASE_PENCIL_THICKNESS",
    ),
    "Color": (
        "GREASE_PENCIL_COLOR",
        "GREASE_PENCIL_OPACITY",
        "GREASE_PENCIL_TINT",
    ),
}

_MESH_CATEGORIES: dict[str, tuple[str, ...]] = {
    "Modify": (
        "DATA_TRANSFER",
        "MESH_CACHE",
        "MESH_SEQUENCE_CACHE",
        "NODES",
        "UV_PROJECT",
        "UV_WARP",
        "VERTEX_WEIGHT_EDIT",
        "VERTEX_WEIGHT_MIX",
        "VERTEX_WEIGHT_PROXIMITY",
    ),
    "Generate": (
        "ARRAY",
        "BEVEL",
        "BOOLEAN",
        "BUILD",
        "DECIMATE",
        "EDGE_SPLIT",
        "MASK",
        "MIRROR",
        "MULTIRES",
        "REMESH",
        "SCREW",
        "SKIN",
        "SOLIDIFY",
        "SUBSURF",
        "TRIANGULATE",
        "WELD",
        "WIREFRAME",
    ),
    "Deform": (
        "ARMATURE",
        "CAST",
        "CURVE",
        "DISPLACE",
        "HOOK",
        "LAPLACIANDEFORM",
        "LATTICE",
        "MESH_DEFORM",
        "SHRINKWRAP",
        "SIMPLE_DEFORM",
        "SMOOTH",
        "CORRECTIVE_SMOOTH",
        "LAPLACIANSMOOTH",
        "SURFACE_DEFORM",
        "WARP",
        "WAVE",
        "VOLUME_DISPLACE",
    ),
    "Normals": (
        "NORMAL_EDIT",
        "WEIGHTED_NORMAL",
    ),
    "Physics": (
        "CLOTH",
        "COLLISION",
        "DYNAMIC_PAINT",
        "EXPLODE",
        "FLUID",
        "OCEAN",
        "PARTICLE_INSTANCE",
        "PARTICLE_SYSTEM",
        "SOFT_BODY",
        "SURFACE",
        "FLUID_SIMULATION",
    ),
}

_OBJ_TYPE_ALLOWED: dict[str, frozenset[str]] = {
    "MESH": frozenset(_MESH_CATEGORIES["Modify"] + _MESH_CATEGORIES["Generate"] + _MESH_CATEGORIES["Deform"] + _MESH_CATEGORIES["Normals"] + _MESH_CATEGORIES["Physics"]),
    "CURVE": frozenset({
        "DATA_TRANSFER", "MESH_CACHE", "NODES", "UV_PROJECT", "UV_WARP",
        "VERTEX_WEIGHT_EDIT", "VERTEX_WEIGHT_MIX", "VERTEX_WEIGHT_PROXIMITY",
        "ARRAY", "BEVEL", "BUILD", "DECIMATE", "MIRROR", "SCREW", "SOLIDIFY",
        "SUBSURF", "TRIANGULATE", "WELD", "WIREFRAME",
        "ARMATURE", "CAST", "CURVE", "DISPLACE", "HOOK", "LATTICE",
        "SHRINKWRAP", "SIMPLE_DEFORM", "SMOOTH", "WARP", "WAVE",
        "NORMAL_EDIT", "WEIGHTED_NORMAL",
    }),
    "CURVES": frozenset({
        "NODES", "ARRAY", "BUILD", "DECIMATE", "MIRROR", "SUBSURF",
        "ARMATURE", "CURVE", "DISPLACE", "HOOK", "LATTICE", "SHRINKWRAP",
        "SIMPLE_DEFORM", "SMOOTH", "WAVE",
    }),
    "SURFACE": frozenset({
        "DATA_TRANSFER", "NODES", "ARRAY", "BEVEL", "BUILD", "DECIMATE",
        "MIRROR", "SOLIDIFY", "SUBSURF", "TRIANGULATE", "WELD", "WIREFRAME",
        "ARMATURE", "CAST", "CURVE", "DISPLACE", "HOOK", "LATTICE",
        "SHRINKWRAP", "SIMPLE_DEFORM", "SMOOTH", "WARP", "WAVE",
    }),
    "FONT": frozenset({
        "DATA_TRANSFER", "NODES", "ARRAY", "BEVEL", "BUILD", "DECIMATE",
        "MIRROR", "SOLIDIFY", "SUBSURF", "TRIANGULATE", "WELD", "WIREFRAME",
        "ARMATURE", "CAST", "CURVE", "DISPLACE", "HOOK", "LATTICE",
        "SHRINKWRAP", "SIMPLE_DEFORM", "SMOOTH", "WARP", "WAVE",
    }),
    "LATTICE": frozenset({
        "DATA_TRANSFER", "NODES", "ARRAY", "BUILD", "MIRROR", "SUBSURF",
        "ARMATURE", "CAST", "CURVE", "DISPLACE", "HOOK", "LATTICE",
        "SHRINKWRAP", "SIMPLE_DEFORM", "SMOOTH", "WARP", "WAVE",
    }),
    "VOLUME": frozenset({
        "NODES", "ARRAY", "BUILD", "MIRROR", "SUBSURF",
        "ARMATURE", "CAST", "DISPLACE", "HOOK", "LATTICE",
        "SHRINKWRAP", "SIMPLE_DEFORM", "SMOOTH", "WARP", "WAVE",
        "VOLUME_DISPLACE",
    }),
    "POINTCLOUD": frozenset({
        "NODES", "ARRAY", "BUILD", "MIRROR", "SUBSURF",
        "ARMATURE", "CAST", "DISPLACE", "HOOK", "LATTICE",
        "SHRINKWRAP", "SIMPLE_DEFORM", "SMOOTH", "WARP", "WAVE",
    }),
    "GREASEPENCIL": frozenset(
        _GP_CATEGORIES["Edit"] + _GP_CATEGORIES["Generate"]
        + _GP_CATEGORIES["Deform"] + _GP_CATEGORIES["Color"]
    ),
}

# ---------------------------------------------------------------------------
# Functions section (append to end of file)
# ---------------------------------------------------------------------------

_GP3_INFLUENCE_PROPS = frozenset({
    "tree_node_filter", "use_layer_pass_filter", "layer_pass_filter",
    "invert_layer_filter", "invert_layer_pass_filter", "use_layer_group_filter",
    "material_filter", "use_material_pass_filter", "material_pass_filter",
    "invert_material_filter", "invert_material_pass_filter", "vertex_group_name",
    "invert_vertex_group", "use_custom_curve", "custom_curve"
})

_ENVELOPE_MAIN_ORDER = ["mode", "spread", "thickness", "strength", "mat_nr", "skip"]
_ENVELOPE_DISPLAY_OVERRIDES = {
    "mode": "Mode",
    "spread": "Spread Length",
    "thickness": "Thickness",
    "strength": "Strength",
    "mat_nr": "Material Index",
    "skip": "Skip Segments"
}


def get_modifier_catalog(obj_type: str = "MESH") -> list[dict[str, Any]]:
    """Return live-filtered Blender 5.3 modifier catalog."""
    catalog = []
    
    if HAS_BPY:
        # Get live enum items from RNA
        enum_items = bpy.types.Modifier.bl_rna.properties['type'].enum_items
        for item in enum_items:
            mod_type = item.identifier
            label = item.name
            icon = MODIFIER_ICON_MAP.get(mod_type, "QUESTION")
            
            # Filter by object type
            if obj_type in _OBJ_TYPE_ALLOWED:
                if mod_type not in _OBJ_TYPE_ALLOWED[obj_type]:
                    continue
            
            # Determine category
            category = "Unknown"
            if obj_type == "GREASEPENCIL":
                for cat_name, types in _GP_CATEGORIES.items():
                    if mod_type in types:
                        category = cat_name
                        break
            else:
                for cat_name, types in _MESH_CATEGORIES.items():
                    if mod_type in types:
                        category = cat_name
                        break
            
            catalog.append({
                "type": mod_type,
                "label": label,
                "category": category,
                "icon": icon
            })
    else:
        # Fallback using static data
        allowed_types = _OBJ_TYPE_ALLOWED.get(obj_type, frozenset())
        for mod_type, label in _FALLBACK_MODIFIER_TYPES.items():
            if allowed_types and mod_type not in allowed_types:
                continue
            
            category = "Unknown"
            if obj_type == "GREASEPENCIL":
                for cat_name, types in _GP_CATEGORIES.items():
                    if mod_type in types:
                        category = cat_name
                        break
            else:
                for cat_name, types in _MESH_CATEGORIES.items():
                    if mod_type in types:
                        category = cat_name
                        break
            
            catalog.append({
                "type": mod_type,
                "label": label,
                "category": category,
                "icon": MODIFIER_ICON_MAP.get(mod_type, "QUESTION")
            })
    
    return catalog


def get_shader_fx_catalog() -> list[dict[str, Any]]:
    """Return all 9 ShaderFx types."""
    fx_types = [
        ("FX_BLUR", "Blur", "SHADERFX"),
        ("FX_COLORIZE", "Colorize", "SHADERFX"),
        ("FX_FLIP", "Flip", "SHADERFX"),
        ("FX_GLOW", "Glow", "SHADERFX"),
        ("FX_PIXEL", "Pixel", "SHADERFX"),
        ("FX_RIM", "Rim", "SHADERFX"),
        ("FX_SHADOW", "Shadow", "SHADERFX"),
        ("FX_SWIRL", "Swirl", "SHADERFX"),
        ("FX_WAVE", "Wave", "SHADERFX")
    ]
    
    return [
        {"type": fx_type, "label": label, "icon": icon}
        for fx_type, label, icon in fx_types
    ]


def get_constraint_catalog(is_bone: bool = False) -> list[dict[str, Any]]:
    """Return all Blender 5.3 Constraint types grouped into categories."""
    categories: dict[str, list[tuple[str, str, str]]] = {
        "Motion Tracking": [
            ("CAMERA_SOLVER", "Camera Solver", "CONSTRAINT"),
            ("FOLLOW_TRACK", "Follow Track", "CONSTRAINT"),
            ("OBJECT_SOLVER", "Object Solver", "CONSTRAINT"),
        ],
        "Transform": [
            ("COPY_LOCATION", "Copy Location", "CONSTRAINT_DATA"),
            ("COPY_ROTATION", "Copy Rotation", "CONSTRAINT_DATA"),
            ("COPY_SCALE", "Copy Scale", "CONSTRAINT_DATA"),
            ("COPY_TRANSFORMS", "Copy Transforms", "CONSTRAINT_DATA"),
            ("LIMIT_DISTANCE", "Limit Distance", "CONSTRAINT_DATA"),
            ("LIMIT_LOCATION", "Limit Location", "CONSTRAINT_DATA"),
            ("LIMIT_ROTATION", "Limit Rotation", "CONSTRAINT_DATA"),
            ("LIMIT_SCALE", "Limit Scale", "CONSTRAINT_DATA"),
            ("MAINTAIN_VOLUME", "Maintain Volume", "CONSTRAINT_DATA"),
            ("TRANSFORM", "Transform", "CONSTRAINT_DATA"),
            ("TRANSFORM_CACHE", "Transform Cache", "CONSTRAINT_DATA"),
        ],
        "Tracking": [
            ("CLAMP_TO", "Clamp To", "CONSTRAINT_DATA"),
            ("DAMPED_TRACK", "Damped Track", "CONSTRAINT_DATA"),
            ("LOCKED_TRACK", "Locked Track", "CONSTRAINT_DATA"),
            ("STRETCH_TO", "Stretch To", "CONSTRAINT_DATA"),
            ("TRACK_TO", "Track To", "CONSTRAINT_DATA"),
        ],
        "Relationship": [
            ("ACTION", "Action", "ACTION"),
            ("ARMATURE", "Armature", "CONSTRAINT_DATA"),
            ("CHILD_OF", "Child Of", "CONSTRAINT_DATA"),
            ("FLOOR", "Floor", "CONSTRAINT_DATA"),
            ("FOLLOW_PATH", "Follow Path", "CONSTRAINT_DATA"),
            ("GEOMETRY_ATTRIBUTE", "Geometry Attribute", "CONSTRAINT_DATA"),
            ("PIVOT", "Pivot", "CONSTRAINT_DATA"),
            ("SHRINKWRAP", "Shrinkwrap", "CONSTRAINT_DATA"),
        ],
    }

    if is_bone:
        categories["Tracking"].extend([
            ("IK", "Inverse Kinematics", "CONSTRAINT_BONE"),
            ("SPLINE_IK", "Spline IK", "CONSTRAINT_BONE"),
        ])

    catalog: list[dict[str, Any]] = []
    for category_name, constraints in categories.items():
        for con_type, label, icon in constraints:
            catalog.append({
                "type": con_type,
                "label": label,
                "category": category_name,
                "icon": icon,
            })

    return catalog


_HEADER_SKIP_PROPS: frozenset[str] = frozenset({
    "rna_type", "name", "type", "show_viewport", "show_render", "show_in_editmode",
    "show_on_cage", "show_expanded", "is_active", "use_pin_to_last", "is_override_data",
    "use_apply_on_spline", "execution_time", "persistent_uid", "active", "mute", "enabled",
    "is_valid", "error_location", "error_rotation",
})


def introspect_rna_struct(struct: Any, *, owner_id: Any = None,
                         data_path_prefix: str = "", max_props: int = 64) -> dict[str, Any]:
    """Introspect RNA structure and return properties with subpanels."""
    if not HAS_BPY:
        return {"props": [], "subpanels": []}

    props: list[dict[str, Any]] = []
    subpanels: list[dict[str, Any]] = []
    rna_props = struct.bl_rna.properties if hasattr(struct, 'bl_rna') else []

    is_envelope = hasattr(struct, 'bl_rna') and struct.bl_rna.identifier == "GreasePencilEnvelopeModifier"
    ordered_rna = list(rna_props)
    if is_envelope:
        order_idx = {pid: i for i, pid in enumerate(_ENVELOPE_MAIN_ORDER)}
        ordered_rna.sort(key=lambda pr: (order_idx.get(pr.identifier, 50), pr.identifier))

    for prop in ordered_rna:
        pid = prop.identifier
        if pid in _HEADER_SKIP_PROPS or pid.startswith("open_") or getattr(prop, "is_readonly", False):
            if pid not in ("color_ramp", "curve_mapping", "custom_curve"):
                continue
        if len(props) >= max_props:
            break
        if prop.type == 'BOOLEAN' and int(getattr(prop, 'array_length', 0)) == 3 and pid in ("use_axis", "use_bisect_axis", "use_bisect_flip_axis", "use_mirror_u"):
            try:
                bvec = getattr(struct, pid)
                for ax_i, ax_n in enumerate(("X", "Y", "Z")):
                    props.append({
                        "prop": f"{pid}[{ax_i}]", "name": f"{pid}[{ax_i}]",
                        "label": f"{prop.name or pid} {ax_n}", "kind": "BOOL", "type": "BOOLEAN",
                        "subtype": "NONE", "value": bool(bvec[ax_i]), "animatable": bool(prop.is_animatable),
                        "is_animatable": bool(prop.is_animatable), "keyframed": False,
                        "data_path": f"{data_path_prefix}.{pid}" if data_path_prefix else pid,
                    })
            except Exception:
                pass
            continue
        prop_info = _extract_prop_info(struct, prop, owner_id, data_path_prefix, False)
        if prop_info:
            if is_envelope and pid in _ENVELOPE_DISPLAY_OVERRIDES:
                prop_info["label"] = _ENVELOPE_DISPLAY_OVERRIDES[pid]
            props.append(prop_info)

    if hasattr(struct, 'bl_rna'):
        struct_name = struct.bl_rna.identifier
        if "Constraint" in struct_name or "Modifier" in struct_name or "ShaderFx" in struct_name:
            influence_props = [p for p in props if p.get("prop") in _GP3_INFLUENCE_PROPS]
            if influence_props:
                subpanels.append({
                    "id": "influence",
                    "label": "Influence",
                    "props": influence_props,
                })
                props = [p for p in props if p.get("prop") not in _GP3_INFLUENCE_PROPS]

    return {"props": props, "subpanels": subpanels}


def _extract_prop_info(struct: Any, prop: Any, owner_id: Any,
                      data_path_prefix: str, is_keyframed: bool) -> dict[str, Any] | None:
    """Extract JSON-safe property information from an RNA property."""
    prop_id = prop.identifier
    prop_type = prop.type
    prop_subtype = getattr(prop, 'subtype', 'NONE')
    arr_len = int(getattr(prop, 'array_length', 0))

    if prop_type == 'ENUM' and getattr(prop, 'is_enum_flag', False):
        return None

    try:
        value = getattr(struct, prop_id)
    except (AttributeError, TypeError):
        return None

    kind = "BOOL" if prop_type == "BOOLEAN" else prop_type
    info: dict[str, Any] = {
        "prop": prop_id,
        "name": prop_id,
        "label": str(prop.name or prop_id),
        "kind": kind,
        "type": prop_type,
        "subtype": prop_subtype,
        "animatable": bool(getattr(prop, "is_animatable", False)),
        "is_animatable": bool(getattr(prop, "is_animatable", False)),
        "keyframed": bool(is_keyframed),
        "data_path": f"{data_path_prefix}.{prop_id}" if data_path_prefix else prop_id,
    }

    if prop_type == 'FLOAT':
        if arr_len > 0:
            vals = [float(v) for v in value]
            if prop_subtype in ('COLOR', 'COLOR_GAMMA') and len(vals) in (3, 4):
                info["kind"] = "COLOR"
                info["type"] = "COLOR"
                info["subtype"] = "COLOR"
                info["value"] = vals if len(vals) == 4 else vals + [1.0]
            else:
                info["kind"] = "VECTOR"
                info["type"] = "VECTOR"
                info["value"] = vals
                info["size"] = len(vals)
        else:
            smin = float(max(-1000.0, getattr(prop, 'soft_min', -10.0)))
            smax = float(min(1000.0, getattr(prop, 'soft_max', 10.0)))
            if smax <= smin:
                smin, smax = -10.0, 10.0
            info["value"] = float(value)
            info["min"] = smin
            info["max"] = smax
            info["soft_min"] = smin
            info["soft_max"] = smax
            info["step"] = max(0.005, (smax - smin) / 100.0)
            info["precision"] = int(getattr(prop, 'precision', 3))
            if prop_id in {"thickness", "strength", "factor", "influence", "opacity"}:
                info["subtype"] = "FACTOR"
                info["soft_min"] = 0.0
                info["soft_max"] = 2.0 if prop_id in {"thickness", "strength"} else 1.0

    elif prop_type == 'INT':
        if arr_len > 0:
            info["kind"] = "VECTOR"
            info["type"] = "VECTOR"
            info["value"] = [int(v) for v in value]
            info["size"] = arr_len
        else:
            smin = int(max(-1000, getattr(prop, 'soft_min', -10)))
            smax = int(min(1000, getattr(prop, 'soft_max', 100)))
            if smax <= smin:
                smin, smax = 0, 100
            info["value"] = int(value)
            info["min"] = smin
            info["max"] = smax
            info["soft_min"] = smin
            info["soft_max"] = smax
            info["step"] = 1

    elif prop_type == 'BOOLEAN':
        if arr_len > 0:
            return None
        info["value"] = bool(value)

    elif prop_type == 'ENUM':
        ids = [item.identifier for item in prop.enum_items]
        labels = [item.name for item in prop.enum_items]
        if not ids:
            return None
        info["value"] = str(value)
        info["options"] = ids
        info["items"] = ids
        info["option_labels"] = labels
        info["enum_items"] = [{"identifier": item.identifier, "name": item.name} for item in prop.enum_items]

    elif prop_type == 'STRING':
        info["value"] = str(value)

    elif prop_type == 'POINTER':
        fixed_id = prop.fixed_type.identifier if prop.fixed_type else ""
        if prop_id == "color_ramp" and value is not None and hasattr(value, 'elements'):
            info["kind"] = "COLOR_RAMP"
            info["type"] = "COLOR_RAMP"
            info["elements"] = [{"pos": float(elem.position), "color": [float(c) for c in elem.color]} for elem in value.elements]
            info["value"] = info["elements"]
            return info
        if prop_id in ("curve_mapping", "custom_curve") and value is not None and hasattr(value, 'curves'):
            pts = []
            if len(value.curves) > 0:
                for point in value.curves[0].points:
                    pts.append([float(point.location.x), float(point.location.y), str(point.handle_type)])
            info["kind"] = "CURVE_MAPPING"
            info["type"] = "CURVE_MAPPING"
            info["points"] = pts
            info["value"] = pts
            return info
        info["kind"] = "OBJECT" if fixed_id == "Object" else "POINTER"
        info["value"] = value.name if value is not None else ""
        info["pointer_type"] = fixed_id

    elif prop_type == 'COLLECTION':
        return None
    else:
        return None

    return info


def introspect_modifier_card(obj: Any, mod: Any) -> dict[str, Any]:
    """Introspect a modifier and return card data."""
    if not HAS_BPY:
        return {}
    
    # Basic modifier info
    card = {
        "name": mod.name,
        "type": mod.type,
        "icon": MODIFIER_ICON_MAP.get(mod.type, "QUESTION"),
        "show_viewport": mod.show_viewport,
        "show_render": mod.show_render,
        "show_in_editmode": getattr(mod, 'show_in_editmode', False),
        "show_on_cage": getattr(mod, 'show_on_cage', False),
        "show_expanded": mod.show_expanded,
        "use_pin_to_last": getattr(mod, 'use_pin_to_last', False),
        "props": [],
        "subpanels": []
    }
    
    # Get modifier-specific properties
    struct_intro = introspect_rna_struct(mod, owner_id=obj, data_path_prefix=f"modifiers[\"{mod.name}\"]")
    card["props"] = struct_intro["props"]
    card["subpanels"] = struct_intro["subpanels"]
    
    # Handle Geometry Nodes sockets
    if mod.type == "NODES" and hasattr(mod, 'node_group') and mod.node_group:
        card["props"].extend(_get_gn_sockets(mod))
    
    return card


def _get_gn_sockets(mod: Any) -> list[dict[str, Any]]:
    """Get Geometry Nodes socket properties."""
    sockets: list[dict[str, Any]] = []

    if not hasattr(mod, "node_group") or not mod.node_group:
        return sockets

    # Get input sockets (skip NodeTreeInterfacePanel items which lack .in_out)
    for item in mod.node_group.interface.items_tree:
        if getattr(item, "item_type", "") != "SOCKET":
            continue
        if getattr(item, "in_out", "") != "INPUT":
            continue

        socket_id = f"gn:{item.identifier}"
        socket_info: dict[str, Any] = {
            "name": socket_id,
            "label": item.name,
            "type": item.socket_type,
            "value": None,
            "is_animatable": True,
            "keyframed": False,
            "data_path": f'modifiers["{mod.name}"].{socket_id}',
        }

        # Get socket value
        try:
            socket_info["value"] = mod[item.identifier]
        except (KeyError, TypeError):
            pass

        sockets.append(socket_info)

    return sockets


def introspect_shader_fx_card(obj: Any, fx: Any) -> dict[str, Any]:
    """Introspect a ShaderFx and return card data."""
    if not HAS_BPY:
        return {}
    
    card = {
        "name": fx.name,
        "type": fx.type,
        "icon": "SHADERFX",
        "show_viewport": fx.show_viewport,
        "show_render": fx.show_render,
        "show_expanded": fx.show_expanded,
        "props": [],
        "subpanels": []
    }
    
    struct_intro = introspect_rna_struct(fx, owner_id=obj, data_path_prefix=f'shader_effects["{fx.name}"]')
    card["props"] = struct_intro["props"]
    card["subpanels"] = struct_intro["subpanels"]
    
    return card


def introspect_constraint_card(owner: Any, con: Any, is_bone: bool = False) -> dict[str, Any]:
    """Introspect a constraint and return card data."""
    if not HAS_BPY:
        return {}
    
    card = {
        "name": con.name,
        "type": con.type,
        "icon": "CONSTRAINT_DATA",
        "is_bone": is_bone,
        "enforce": con.influence,
        "show_expanded": False,  # Constraints don't have show_expanded
        "props": [],
        "subpanels": []
    }
    
    data_path = f"constraints[\"{con.name}\"]"
    struct_intro = introspect_rna_struct(con, owner_id=owner, data_path_prefix=data_path)
    card["props"] = struct_intro["props"]
    card["subpanels"] = struct_intro["subpanels"]
    
    return card


def apply_rna_prop_value(struct: Any, prop_name: str, raw_val: Any) -> tuple[bool, str]:
    """Apply a value to an RNA property."""
    if not HAS_BPY:
        return False, "Blender not available"
    
    try:
        # Handle Geometry Nodes socket
        if prop_name.startswith("gn:"):
            socket_id = prop_name[3:]
            if hasattr(struct, '__setitem__'):
                struct[socket_id] = raw_val
                return True, ""
        
        # Handle array index (prop[index])
        elif '[' in prop_name and ']' in prop_name:
            base_name = prop_name.split('[')[0]
            index = int(prop_name.split('[')[1].split(']')[0])
            rprop = struct.bl_rna.properties.get(base_name)
            if rprop is None:
                return False, f"Unknown array property '{prop_name}'"
            cur_vec = list(getattr(struct, base_name))
            if 0 <= index < len(cur_vec):
                cur_vec[index] = bool(raw_val) if rprop.type == 'BOOLEAN' else (int(round(float(raw_val))) if rprop.type == 'INT' else float(raw_val))
                setattr(struct, base_name, tuple(cur_vec))
                return True, ""
            return False, f"Index {index} out of range for '{base_name}'"

        # Handle regular property
        else:
            prop = struct.bl_rna.properties.get(prop_name)
            if prop is None:
                return False, f"Unknown property '{prop_name}'"
            if prop.type == 'POINTER':
                fixed_id = prop.fixed_type.identifier if prop.fixed_type else "Object"
                if prop_name == "color_ramp" and isinstance(raw_val, list):
                    cr = getattr(struct, prop_name)
                    while len(cr.elements) > 2:
                        cr.elements.remove(cr.elements[-1])
                    for i, ed in enumerate(raw_val):
                        pos = float(ed.get("pos", ed.get("position", 0.0)))
                        col = list(ed.get("color", [1.0, 1.0, 1.0, 1.0]))
                        if len(col) == 3:
                            col.append(1.0)
                        elem = cr.elements[i] if i < len(cr.elements) else cr.elements.new(pos)
                        elem.position = pos
                        elem.color = tuple(col[:4])
                    return True, ""
                col_map = {
                    "Object": bpy.data.objects, "Material": bpy.data.materials,
                    "Collection": bpy.data.collections, "Image": bpy.data.images,
                    "Texture": bpy.data.textures, "Action": bpy.data.actions,
                    "NodeTree": bpy.data.node_groups, "Armature": bpy.data.armatures,
                    "MovieClip": bpy.data.movieclips, "Mask": bpy.data.masks,
                }
                if raw_val:
                    data_col = col_map.get(fixed_id, bpy.data.objects)
                    target_val = data_col.get(str(raw_val))
                    setattr(struct, prop_name, target_val)
                else:
                    setattr(struct, prop_name, None)
            elif prop.type == 'FLOAT' and int(getattr(prop, 'array_length', 0)) == 0:
                setattr(struct, prop_name, float(raw_val))
            elif prop.type == 'INT' and int(getattr(prop, 'array_length', 0)) == 0:
                setattr(struct, prop_name, int(round(float(raw_val))))
            elif prop.type == 'BOOLEAN' and int(getattr(prop, 'array_length', 0)) == 0:
                setattr(struct, prop_name, bool(raw_val))
            elif prop.type in ('ENUM', 'STRING'):
                setattr(struct, prop_name, str(raw_val))
            else:
                setattr(struct, prop_name, tuple(raw_val) if isinstance(raw_val, list) else raw_val)
            return True, ""
    
    except Exception as e:
        return False, str(e)
    
    return False, "Unknown property type"


def iter_action_fcurves(owner_id: Any) -> list[Any]:
    """Return F-Curves for owner_id's active action, supporting Blender 5.3 slotted Actions."""
    if not HAS_BPY:
        return []

    ad = getattr(owner_id, "animation_data", None)
    if ad is None:
        return []
    action = getattr(ad, "action", None)
    if action is None:
        return []

    layers = getattr(action, "layers", None)
    if layers is None:
        return list(getattr(action, "fcurves", []) or [])

    slot = getattr(ad, "action_slot", None)
    seen: set[int] = set()
    result: list[Any] = []

    def _collect(fcurves: Any) -> None:
        for fc in fcurves or []:
            try:
                key = fc.as_pointer()
            except Exception:
                key = id(fc)
            if key in seen:
                continue
            seen.add(key)
            result.append(fc)

    for layer in layers:
        for strip in getattr(layer, "strips", []) or []:
            if slot is not None and hasattr(strip, "channelbag"):
                try:
                    channelbag = strip.channelbag(slot)
                except Exception:
                    channelbag = None
                if channelbag is not None:
                    _collect(getattr(channelbag, "fcurves", None))
                    continue
            for channelbag in getattr(strip, "channelbags", []) or []:
                _collect(getattr(channelbag, "fcurves", None))

    return result


def toggle_rna_keyframe(owner_id: Any, data_path: str, frame: int) -> tuple[bool, bool, str]:
    """Toggle keyframe at given frame. Returns (success, is_keyed_after, message)."""
    if not HAS_BPY:
        return False, False, "Blender not available"

    try:
        is_keyed = False
        for fcurve in iter_action_fcurves(owner_id):
            if fcurve.data_path != data_path:
                continue
            for keyframe in fcurve.keyframe_points:
                if math.isclose(keyframe.co.x, frame, abs_tol=0.001):
                    is_keyed = True
                    break
            if is_keyed:
                break

        if is_keyed:
            owner_id.keyframe_delete(data_path, frame=frame)
            return True, False, ""
        owner_id.keyframe_insert(data_path, frame=frame)
        return True, True, ""

    except Exception as e:
        return False, False, str(e)
