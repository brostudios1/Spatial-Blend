#!/usr/bin/env python3
"""
SpatialBlend v2 — Node Registry Extension (Blender 5.3).

Live-introspects `bpy.types` for every registered node subclass, categorizes
them into official Blender menu categories, and provides Node Wrangler-style
operations plus a real evaluated-mesh spreadsheet extractor.

All node idnames are discovered at runtime — nothing is hardcoded beyond the
category heuristics and the shared-utility allowlists required for parity.
"""

from __future__ import annotations

import math
from typing import Any, Optional

try:
    import bpy

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    HAS_BPY = False

try:
    from mesh_ops import OpResult
except ImportError:
    OpResult = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Shared ShaderNode* utilities that are valid inside Geometry / Compositor trees
# ---------------------------------------------------------------------------

_SHARED_UTILITY_NODES: frozenset[str] = frozenset({
    "ShaderNodeMath",
    "ShaderNodeVectorMath",
    "ShaderNodeMix",
    "ShaderNodeMixRGB",
    "ShaderNodeMapRange",
    "ShaderNodeClamp",
    "ShaderNodeValToRGB",
    "ShaderNodeCombineXYZ",
    "ShaderNodeSeparateXYZ",
    "ShaderNodeCombineColor",
    "ShaderNodeSeparateColor",
    "ShaderNodeTexNoise",
    "ShaderNodeTexVoronoi",
    "ShaderNodeTexWave",
    "ShaderNodeTexBrick",
    "ShaderNodeTexChecker",
    "ShaderNodeTexGradient",
    "ShaderNodeTexMagic",
    "ShaderNodeTexMusgrave",
    "ShaderNodeTexWhiteNoise",
    "ShaderNodeTexGabor",
    "ShaderNodeFloatCurve",
    "ShaderNodeVectorCurve",
    "ShaderNodeBlackbody",
    "ShaderNodeGamma",
    "ShaderNodeRGBToBW",
    "ShaderNodeVectorRotate",
    "ShaderNodeVectorTransform",
    "ShaderNodeVectorMath",
    "ShaderNodeTexImage",
    "ShaderNodeTexEnvironment",
    "ShaderNodeTexSky",
    "ShaderNodeTexIES",
    "ShaderNodeTexCoord",
    "ShaderNodeMapping",
    "ShaderNodeNormal",
    "ShaderNodeNormalMap",
    "ShaderNodeBump",
    "ShaderNodeDisplacement",
    "ShaderNodeVectorDisplacement",
    "ShaderNodeHueSaturation",
    "ShaderNodeBrightContrast",
    "ShaderNodeInvert",
    "ShaderNodeRGBCurve",
    "ShaderNodeAttribute",
    "ShaderNodeVertexColor",
    "ShaderNodeObjectInfo",
    "ShaderNodeCameraData",
    "ShaderNodeFresnel",
    "ShaderNodeLayerWeight",
    "ShaderNodeNewGeometry",
    "ShaderNodeWireframe",
    "ShaderNodeValue",
    "ShaderNodeRGB",
    "ShaderNodeSeparateXYZ",
    "ShaderNodeCombineXYZ",
})

# Shared utilities valid in the Blender 5.3 compositor tree
_COMPOSITOR_SHARED: frozenset[str] = frozenset({
    "ShaderNodeMath",
    "ShaderNodeVectorMath",
    "ShaderNodeMix",
    "ShaderNodeMixRGB",
    "ShaderNodeMapRange",
    "ShaderNodeClamp",
    "ShaderNodeValToRGB",
    "ShaderNodeCombineXYZ",
    "ShaderNodeSeparateXYZ",
    "ShaderNodeCombineColor",
    "ShaderNodeSeparateColor",
    "ShaderNodeTexNoise",
    "ShaderNodeTexVoronoi",
    "ShaderNodeTexWave",
    "ShaderNodeTexBrick",
    "ShaderNodeTexChecker",
    "ShaderNodeTexGradient",
    "ShaderNodeTexMagic",
    "ShaderNodeTexWhiteNoise",
    "ShaderNodeTexGabor",
    "ShaderNodeFloatCurve",
    "ShaderNodeVectorCurve",
    "ShaderNodeBlackbody",
    "ShaderNodeGamma",
    "ShaderNodeRGBToBW",
    "ShaderNodeHueSaturation",
    "ShaderNodeBrightContrast",
    "ShaderNodeInvert",
    "ShaderNodeRGBCurve",
    "ShaderNodeValue",
    "ShaderNodeRGB",
})

# Layout / structural nodes shared by every tree kind
_LAYOUT_NODES: frozenset[str] = frozenset({
    "NodeFrame",
    "NodeReroute",
    "NodeGroupInput",
    "NodeGroupOutput",
    "NodeEnableOutput",
})

# Geometry-only structural nodes (bundles / closures / simulation)
_GEOMETRY_STRUCTURAL: frozenset[str] = frozenset({
    "NodeClosureInput",
    "NodeClosureOutput",
    "NodeCombineBundle",
    "NodeSeparateBundle",
    "NodeGetBundleItem",
    "NodeStoreBundleItem",
    "NodeJoinBundle",
    "NodeEnableOutput",
})

# ---------------------------------------------------------------------------
# Category heuristics — ordered, first match wins
# ---------------------------------------------------------------------------

_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Layout", ("NodeFrame", "NodeReroute")),
    ("Bundle/Closure", (
        "NodeClosureInput", "NodeClosureOutput", "NodeCombineBundle",
        "NodeSeparateBundle", "NodeGetBundleItem", "NodeStoreBundleItem",
        "NodeJoinBundle",
    )),
    ("Simulation", ("Simulation",)),
    ("Grease Pencil", ("GreasePencil", "GPencil")),
    ("Hair", ("Hair",)),
    ("Volume", ("Volume",)),
    ("Point", ("Point", "Points")),
    ("Instances", ("Instance",)),
    ("Curve", ("Curve", "Spline")),
    ("Mesh", ("Mesh", "Edge", "Face", "Vertex", "UV", "Subdiv", "Extrude", "Triangulate", "DualMesh")),
    ("Geometry", ("Geometry", "SetPosition", "Transform", "Join", "Separate", "Delete", "Duplicate", "Merge", "Sample", "Raycast", "Proximity", "ConvexHull", "BoundingBox", "Bound")),
    ("Attribute", ("Attribute", "Capture", "StoreNamed", "NamedAttribute", "RemoveNamed")),
    ("Input", ("Input", "ObjectInfo", "CollectionInfo", "SceneTime", "Index", "ID", "Position", "Normal", "Tangent", "TexCoord", "Fresnel", "LayerWeight", "CameraData", "NewGeometry", "Wireframe", "Value", "RGB", "GroupInput", "RLayers", "TrackPos", "Time", "Bokeh", "Image", "MovieClip", "Mask", "Texture")),
    ("Output", ("Output", "Viewer", "GroupOutput", "EnableOutput", "FileOutput", "SplitViewer")),
    ("Shader", ("Bsdf", "Shader", "Emission", "Background", "Holdout", "AddShader", "MixShader", "Subsurface", "Glass", "Glossy", "Refraction", "Translucent", "Velvet", "Toon", "Principled", "Diffuse", "Anisotropic", "Hair", "Volume", "PrincipledVolume", "PrincipledHair", "Sheen")),
    ("Texture", ("Tex", "Texture", "ImageTexture", "Environment", "Sky", "IES")),
    ("Color", ("Color", "Hue", "Bright", "Invert", "Curve", "Balance", "Correction", "AlphaOver", "Posterize", "Tonemap", "ZCombine", "MixRGB", "Gamma", "Blackbody")),
    ("Filter", ("Filter", "Blur", "Glare", "Denoise", "Bilateral", "Defocus", "Despeckle", "Dilate", "Erode", "Pixelate", "SunBeams", "AntiAliasing", "Kuwahara")),
    ("Keying", ("Keying", "Key", "Chroma", "Difference", "Distance", "Luma")),
    ("Mask", ("Mask",)),
    ("Transform", ("Transform", "Translate", "Rotate", "Scale", "Flip", "Crop", "Move")),
    ("Distort", ("Distort", "Lens", "Displace", "MapUV", "PlaneTrack", "CornerPin", "Stabilize")),
    ("Converter", ("Converter", "ValToRGB", "MapRange", "Clamp", "Math", "Boolean", "Float", "Int", "String", "Switch", "Compare", "IndexSwitch", "MenuSwitch", "Separate", "Combine", "ToFloat", "ToInt", "ToColor", "ToVector", "ToRotation", "ToMatrix")),
    ("Vector", ("Vector", "Normal", "Bump", "Displacement", "Mapping", "Rotate", "Transform")),
    ("Math", ("Math", "Arithmetic", "Add", "Subtract", "Multiply", "Divide", "Power", "Logarithm", "Sqrt", "Sine", "Cosine", "Tangent", "Arctan", "Round", "Floor", "Ceil", "Trunc", "Fraction", "Modulo", "Wrap", "Snap", "PingPong", "Smooth", "Minimum", "Maximum", "Absolute", "Sign", "Negate", "Reciprocal", "Exponent", "Radians", "Degrees")),
    ("Matrix", ("Matrix", "Invert", "Transpose", "Determinant", "Multiply")),
    ("Rotation", ("Rotation", "Euler", "Quaternion", "AxisAngle", "AlignEuler", "RotateRotation", "InvertRotation", "CombineRotation", "SeparateRotation")),
    ("Text", ("Text", "String", "Font", "Format")),
    ("Utilities", ("Utility", "Utilities", "Group", "Frame", "Reroute", "Index", "Switch", "Join", "Separate")),
)


def _categorize(idname: str, label: str) -> str:
    """Map a node idname/label to an official Blender menu category."""
    hay = f"{idname} {label}"
    for cat, keys in _CATEGORY_RULES:
        for k in keys:
            if k in hay:
                return cat
    return "Utilities"


def _humanize(idname: str) -> str:
    """Derive a readable label from a node idname (fallback when bl_rna is absent)."""
    name = idname
    for prefix in ("GeometryNode", "FunctionNode", "ShaderNode", "CompositorNode", "TextureNode", "Node"):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    out: list[str] = []
    for ch in name:
        if ch.isupper() and out and not out[-1].endswith(" "):
            out.append(" ")
        out.append(ch)
    return "".join(out).strip() or idname


def _node_label(cls: Any, idname: str) -> str:
    try:
        rna = getattr(cls, "bl_rna", None)
        if rna is not None:
            nm = str(getattr(rna, "name", "") or "")
            if nm and nm != idname:
                return nm
    except Exception:
        pass
    return _humanize(idname)


def _is_node_subclass(cls: Any) -> bool:
    try:
        return isinstance(cls, type) and issubclass(cls, bpy.types.Node)
    except Exception:
        return False


def _collect_idnames(predicate: Any) -> list[str]:
    """Return sorted idnames of every registered Node subclass matching predicate."""
    out: list[str] = []
    if not HAS_BPY:
        return out
    _BASE_NODES = {"Node", "NodeInternal", "GeometryNode", "ShaderNode", "CompositorNode", "TextureNode", "FunctionNode", "GeometryNodeCustomGroup", "ShaderNodeCustomGroup", "CompositorNodeCustomGroup"}
    for name in dir(bpy.types):
        if "Node" not in name or name in _BASE_NODES:
            continue
        cls = getattr(bpy.types, name, None)
        if cls is None or not _is_node_subclass(cls):
            continue
        idname = str(getattr(cls, "bl_idname", "") or name)
        if not idname or idname in _BASE_NODES:
            continue
        try:
            if predicate(idname):
                out.append(idname)
        except Exception:
            continue
    return sorted(set(out))


# ---------------------------------------------------------------------------
# Per-tree-kind catalog builders
# ---------------------------------------------------------------------------

def _build_geometry_idnames() -> list[str]:
    def pred(idname: str) -> bool:
        if idname.startswith("GeometryNode") or idname.startswith("FunctionNode"):
            return True
        if idname in _SHARED_UTILITY_NODES:
            return True
        if idname in _LAYOUT_NODES or idname in _GEOMETRY_STRUCTURAL:
            return True
        return False
    return _collect_idnames(pred)


def _build_shader_idnames() -> list[str]:
    def pred(idname: str) -> bool:
        if idname.startswith("ShaderNode"):
            return True
        if idname in _LAYOUT_NODES:
            return True
        return False
    return _collect_idnames(pred)


def _build_compositor_idnames() -> list[str]:
    def pred(idname: str) -> bool:
        if idname.startswith("CompositorNode"):
            return True
        if idname in _COMPOSITOR_SHARED:
            return True
        if idname in _LAYOUT_NODES:
            return True
        return False
    return _collect_idnames(pred)


def _build_texture_idnames() -> list[str]:
    def pred(idname: str) -> bool:
        if idname.startswith("TextureNode"):
            return True
        if idname in ("NodeFrame", "NodeReroute", "NodeGroupInput", "NodeGroupOutput"):
            return True
        return False
    return _collect_idnames(pred)


_BUILDERS: dict[str, Any] = {
    "geometry": _build_geometry_idnames,
    "shader": _build_shader_idnames,
    "world": _build_shader_idnames,
    "light": _build_shader_idnames,
    "linestyle": _build_shader_idnames,
    "compositor": _build_compositor_idnames,
    "texture": _build_texture_idnames,
}

# Cache: tree_kind -> full sorted catalog (unfiltered)
_CATALOG_CACHE: dict[str, list[dict[str, Any]]] = {}


def build_live_node_catalog(tree_kind: str = "geometry", search_query: str = "") -> list[dict[str, Any]]:
    """Live-introspect every registered Blender 5.3 node valid for `tree_kind`.

    Returns a list of `{"idname", "label", "category", "icon"}` dicts sorted by
    category then label. Results are cached per `tree_kind`; `search_query`
    filters the cached list without rebuilding.
    """
    kind = str(tree_kind or "geometry").strip().lower()
    if kind not in _BUILDERS:
        kind = "geometry"

    cached = _CATALOG_CACHE.get(kind)
    if cached is None:
        builder = _BUILDERS[kind]
        idnames = builder()
        items: list[dict[str, Any]] = []
        for idname in idnames:
            cls = getattr(bpy.types, idname, None) if HAS_BPY else None
            label = _node_label(cls, idname) if cls is not None else _humanize(idname)
            items.append({
                "idname": idname,
                "label": label,
                "category": _categorize(idname, label),
                "icon": "node",
            })
        items.sort(key=lambda it: (it["category"], it["label"].lower(), it["idname"]))
        _CATALOG_CACHE[kind] = items
        cached = items

    q = str(search_query or "").strip().lower()
    if not q:
        return list(cached)
    return [
        it for it in cached
        if q in it["idname"].lower() or q in it["label"].lower() or q in it["category"].lower()
    ]


# ---------------------------------------------------------------------------
# Node tree resolution helpers
# ---------------------------------------------------------------------------

def _resolve_tree(engine: Any, object_id: str, tree_kind: str) -> tuple[Any, Any]:
    """Return (owner_object_or_none, node_tree_or_none) for the given kind."""
    kind = str(tree_kind or "GEOMETRY").upper()
    if not HAS_BPY:
        return None, None

    if kind == "COMPOSITOR":
        scene = engine._scene()
        nt = getattr(scene, "compositing_node_group", None)
        return None, nt

    if kind == "TEXTURE":
        tex = bpy.data.textures.get(object_id)
        if tex is None:
            return None, None
        return None, getattr(tex, "node_tree", None)

    obj = engine._find_object(object_id)
    if obj is None:
        return None, None

    if kind == "SHADER":
        mat = obj.active_material
        if mat is None:
            return obj, None
        return obj, getattr(mat, "node_tree", None)

    # GEOMETRY
    for m in obj.modifiers:
        if m.type == "NODES":
            return obj, m.node_group
    return obj, None


def _find_socket(sockets: Any, ident: str) -> Any:
    if not ident:
        return None
    for s in sockets:
        if s.identifier == ident or s.name == ident:
            return s
    return None


def _first_free_input(node: Any, sock_type: str | None = None) -> Any:
    for s in node.inputs:
        if getattr(s, "hide", False) or s.type == "CUSTOM":
            continue
        if s.is_linked:
            continue
        if sock_type is None or s.type == sock_type:
            return s
    return None


def _first_output(node: Any, sock_type: str | None = None) -> Any:
    for s in node.outputs:
        if getattr(s, "hide", False) or s.type == "CUSTOM":
            continue
        if sock_type is None or s.type == sock_type:
            return s
    return None


def _terminal_output_node(nt: Any, kind: str) -> Any:
    """Find the tree's terminal output node (Group Output / Material Output / Viewer)."""
    kind_u = str(kind).upper()
    if kind_u == "SHADER":
        for n in nt.nodes:
            if n.bl_idname in ("ShaderNodeOutputMaterial", "ShaderNodeOutputWorld", "ShaderNodeOutputLight"):
                return n
    if kind_u == "COMPOSITOR":
        for n in nt.nodes:
            if n.bl_idname in ("CompositorNodeViewer", "CompositorNodeOutputFile"):
                return n
    for n in nt.nodes:
        if n.bl_idname == "NodeGroupOutput":
            return n
    return None


# ---------------------------------------------------------------------------
# Spreadsheet extraction helpers
# ---------------------------------------------------------------------------

_DOMAIN_ATTRS: dict[str, str] = {
    "POINT": "attributes",
    "EDGE": "attributes",
    "FACE": "attributes",
    "CORNER": "attributes",
    "CURVE": "attributes",
    "INSTANCE": "attributes",
    "LAYER": "attributes",
}


def _safe_float(v: Any) -> float:
    try:
        f = float(v)
        return f if math.isfinite(f) else 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _vector_to_list(v: Any, n: int = 3) -> list[float]:
    try:
        return [round(_safe_float(v[i]), 4) for i in range(min(n, len(v)))]
    except Exception:
        return [0.0] * n


def _extract_columns(ev: Any, domain: str, limit: int) -> tuple[list[dict[str, Any]], list[list[Any]], int]:
    """Extract up to `limit` rows of real attribute columns from an evaluated mesh."""
    cols: list[dict[str, Any]] = []
    rows: list[list[Any]] = []
    total = 0

    attrs = getattr(ev, "attributes", None)
    if attrs is None:
        return cols, rows, total

    # Determine row count from the domain
    domain_u = str(domain).upper()
    if domain_u == "POINT":
        total = len(getattr(ev, "vertices", []))
    elif domain_u == "EDGE":
        total = len(getattr(ev, "edges", []))
    elif domain_u == "FACE":
        total = len(getattr(ev, "polygons", []))
    elif domain_u == "CORNER":
        total = len(getattr(ev, "loops", []))
    else:
        total = len(getattr(ev, "vertices", []))

    # Always initialize rows for every domain so named attributes append cleanly
    row_n = min(limit, total)
    if domain_u == "POINT":
        cols.append({"name": "position", "type": "VECTOR", "domain": "POINT"})
        cols.append({"name": "normal", "type": "VECTOR", "domain": "POINT"})
        for i in range(row_n):
            v = ev.vertices[i]
            rows.append([_vector_to_list(v.co, 3), _vector_to_list(v.normal, 3)])
    elif domain_u == "EDGE":
        cols.append({"name": "index", "type": "INT", "domain": "EDGE"})
        cols.append({"name": "verts", "type": "INT2", "domain": "EDGE"})
        for i in range(row_n):
            e = ev.edges[i]
            rows.append([i, [int(e.vertices[0]), int(e.vertices[1])]])
    elif domain_u == "FACE":
        cols.append({"name": "index", "type": "INT", "domain": "FACE"})
        cols.append({"name": "material_index", "type": "INT", "domain": "FACE"})
        cols.append({"name": "area", "type": "FLOAT", "domain": "FACE"})
        for i in range(row_n):
            p = ev.polygons[i]
            rows.append([i, int(p.material_index), round(_safe_float(p.area), 4)])
    elif domain_u == "CORNER":
        cols.append({"name": "index", "type": "INT", "domain": "CORNER"})
        cols.append({"name": "vertex_index", "type": "INT", "domain": "CORNER"})
        cols.append({"name": "edge_index", "type": "INT", "domain": "CORNER"})
        for i in range(row_n):
            lp = ev.loops[i]
            rows.append([i, int(lp.vertex_index), int(lp.edge_index)])
    else:
        cols.append({"name": "index", "type": "INT", "domain": domain_u})
        for i in range(row_n):
            rows.append([i])

    # Named attributes
    try:
        for attr in attrs:
            a_domain = str(getattr(attr, "domain", "")).upper()
            if a_domain != domain_u:
                continue
            a_name = str(getattr(attr, "name", ""))
            a_type = str(getattr(attr, "data_type", "FLOAT")).upper()
            if not a_name:
                continue
            cols.append({"name": a_name, "type": a_type, "domain": a_domain})
            try:
                data = attr.data
                for i in range(min(limit, len(data))):
                    item = data[i]
                    val = getattr(item, "value", None)
                    if val is None:
                        val = getattr(item, "vector", None)
                    if val is None:
                        val = getattr(item, "color", None)
                    if val is None:
                        val = 0.0
                    if hasattr(val, "__len__"):
                        rows[i].append(_vector_to_list(val, len(val)))
                    else:
                        rows[i].append(round(_safe_float(val), 4))
            except Exception:
                continue
    except Exception:
        pass

    # Vertex groups (POINT domain only)
    if domain_u == "POINT":
        try:
            vgs = getattr(ev, "vertex_groups", None)
            if vgs is not None:
                for vg in vgs:
                    cols.append({"name": f"vg:{vg.name}", "type": "FLOAT", "domain": "POINT"})
                    for i in range(min(limit, total)):
                        try:
                            w = vg.weight(i)
                        except Exception:
                            w = 0.0
                        rows[i].append(round(_safe_float(w), 4))
        except Exception:
            pass

    return cols, rows, total


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------

class NodeRegistryExtHandler:
    """Live node catalog + Node Wrangler parity + evaluated spreadsheet extraction."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self._group_stack: list[dict[str, Any]] = []

    # -- 2. Full live catalog ------------------------------------------------

    def op_get_full_node_catalog(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        tree_kind = str(params.get("tree_kind", "geometry")).strip().lower()
        search_query = str(params.get("search_query", ""))
        items = build_live_node_catalog(tree_kind, search_query)
        return OpResult(
            True,
            "get_full_node_catalog",
            object_id,
            f"Live catalog '{tree_kind}': {len(items)} node(s)",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "node_catalog_result",
                "tree_kind": tree_kind,
                "items": items,
                "total_count": len(items),
            }],
        )

    # -- 3. Texture node tree ------------------------------------------------

    def op_texture_node_tree(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        action = str(params.get("action", "")).lower()
        tex_name = str(params.get("texture_name", object_id))
        tex = bpy.data.textures.get(tex_name) if HAS_BPY else None
        if tex is None and HAS_BPY and action == "ensure_tree":
            tex_type = str(params.get("texture_type", "CLOUDS")).upper()
            tex = bpy.data.textures.new(name=tex_name.strip() or "SB_Texture", type=tex_type)
            tex_name = tex.name
        if tex is None:
            return OpResult(
                False, "texture_node_tree", object_id,
                f"Texture '{tex_name}' not found",
                self.engine.revision, [], [],
            )

        self.engine._push_undo()
        try:
            tex.use_nodes = True
        except Exception as exc:
            return OpResult(
                False, "texture_node_tree", object_id,
                f"Texture '{tex_name}' does not support nodes: {exc}",
                self.engine.revision, [], [],
            )

        nt = getattr(tex, "node_tree", None)
        if nt is None:
            return OpResult(
                False, "texture_node_tree", object_id,
                f"Texture '{tex_name}' has no node_tree after use_nodes=True",
                self.engine.revision, [], [],
            )

        # Ensure a terminal output node exists
        has_out = any(n.bl_idname == "TextureNodeOutput" for n in nt.nodes)
        if not has_out:
            try:
                out_n = nt.nodes.new("TextureNodeOutput")
                out_n.location = (260.0, 0.0)
            except Exception:
                pass

        self.engine.revision += 1
        payload = {
            "type": "node_tree_state",
            "object_id": tex_name,
            "tree_kind": "TEXTURE",
            "tree_name": nt.name,
            "use_nodes": True,
            "packed": False,
            "nodes": [
                {
                    "name": n.name,
                    "label": n.label or n.name,
                    "idname": n.bl_idname,
                    "location": [round(float(n.location[0]), 3), round(float(n.location[1]), 3)],
                }
                for n in nt.nodes
            ],
            "links": [
                {
                    "from_node": lk.from_node.name,
                    "from_socket": lk.from_socket.identifier,
                    "to_node": lk.to_node.name,
                    "to_socket": lk.to_socket.identifier,
                }
                for lk in nt.links if lk.is_valid
            ],
        }
        return OpResult(
            True, "texture_node_tree", tex_name,
            f"Texture '{tex_name}' node tree ready ({len(nt.nodes)} nodes)",
            self.engine.revision, [], [],
            extra_events=[payload],
        )

    # -- 4. Node group navigation -------------------------------------------

    def op_node_group_nav(self, object_id: str, params: dict[str, Any]) -> Any:
        """Navigate into/out of node groups."""
        from mesh_ops import OpResult
        action: str = str(params.get("action", ""))
        node_id: str = str(params.get("node_id", ""))
        tree_kind: str = str(params.get("tree_kind", "geometry"))

        if action == "enter":
            _owner, nt = _resolve_tree(self.engine, object_id, tree_kind)
            if nt is None:
                return OpResult(False, "node_group_nav", object_id, f"Could not resolve tree for {object_id}", self.engine.revision, [], [])
            node = next((n for n in nt.nodes if n.name == node_id), None)
            if node is None or not getattr(node, "node_tree", None):
                return OpResult(False, "node_group_nav", object_id, f"Node {node_id} not found or not a group", self.engine.revision, [], [])
            self._group_stack.append({"object_id": object_id, "tree_kind": tree_kind, "tree_name": nt.name})
            inner = node.node_tree
            payload = (
                self.engine.node_ops.serialize_node_tree(object_id, tree_kind, inner, False)
                if hasattr(self.engine.node_ops, "serialize_node_tree")
                else {"object_id": object_id, "tree_kind": str(tree_kind).upper(), "packed": False, "nodes": [n.name for n in inner.nodes], "links": []}
            )
            return OpResult(
                True, "node_group_nav", object_id, f"Entered group {inner.name}", self.engine.revision, [], [],
                extra_events=[{**payload, "type": "node_tree_state", "breadcrumb": [f["tree_name"] for f in self._group_stack] + [inner.name]}],
            )

        if action == "exit":
            if not self._group_stack:
                return OpResult(False, "node_group_nav", object_id, "No group to exit from", self.engine.revision, [], [])
            frame = self._group_stack.pop()
            parent_oid = frame.get("object_id", object_id)
            parent_kind = frame.get("tree_kind", tree_kind)
            parent_nt = bpy.data.node_groups.get(frame.get("tree_name", ""))
            if parent_nt is None:
                _po, parent_nt = _resolve_tree(self.engine, parent_oid, parent_kind)
            if parent_nt is None:
                return OpResult(False, "node_group_nav", object_id, "Could not resolve parent tree", self.engine.revision, [], [])
            payload = (
                self.engine.node_ops.serialize_node_tree(parent_oid, parent_kind, parent_nt, False)
                if hasattr(self.engine.node_ops, "serialize_node_tree")
                else {"object_id": parent_oid, "tree_kind": str(parent_kind).upper(), "packed": False, "nodes": [n.name for n in parent_nt.nodes], "links": []}
            )
            return OpResult(
                True, "node_group_nav", object_id, "Exited group", self.engine.revision, [], [],
                extra_events=[{**payload, "type": "node_tree_state", "breadcrumb": [f["tree_name"] for f in self._group_stack]}],
            )

        return OpResult(False, "node_group_nav", object_id, f"Unknown action: {action}", self.engine.revision, [], [])

    def op_node_wrangler_op(self, object_id: str, params: dict[str, Any]) -> Any:
        """Apply Node Wrangler-style operations."""
        from mesh_ops import OpResult
        action: str = str(params.get("action", ""))
        tree_kind: str = str(params.get("tree_kind", "shader"))

        _owner, nt = _resolve_tree(self.engine, object_id, tree_kind)
        if nt is None:
            return OpResult(False, "node_wrangler_op", object_id, f"Could not resolve tree for {object_id}", self.engine.revision, [], [])

        def _tree_events() -> list[dict[str, Any]]:
            if hasattr(self.engine, "node_ops") and hasattr(self.engine.node_ops, "serialize_node_tree"):
                return [self.engine.node_ops.serialize_node_tree(object_id, tree_kind, nt, False)]
            return []

        if action == "preview_node":
            node_id: str = str(params.get("node_id", ""))
            target = next((n for n in nt.nodes if n.name == node_id), None)
            if target is None:
                return OpResult(False, "node_wrangler_op", object_id, f"Node '{node_id}' not found", self.engine.revision, [], [])
            src = next((s for s in target.outputs if getattr(s, "enabled", True)), None)
            if src is None:
                return OpResult(False, "node_wrangler_op", object_id, f"Node '{node_id}' has no output socket", self.engine.revision, [], [])
            kind_u = tree_kind.upper()
            sink = None
            sink_sock = None
            if kind_u in ("SHADER", "OBJECT"):
                sink = next((n for n in nt.nodes if n.bl_idname in ("ShaderNodeOutputMaterial", "ShaderNodeOutputWorld", "ShaderNodeOutputLight")), None)
                if sink is None:
                    sink = nt.nodes.new("ShaderNodeOutputMaterial")
                sink_sock = sink.inputs[0] if len(sink.inputs) > 0 else None
            elif kind_u == "COMPOSITOR":
                sink = next((n for n in nt.nodes if n.bl_idname == "CompositorNodeViewer"), None)
                if sink is None:
                    sink = nt.nodes.new("CompositorNodeViewer")
                sink_sock = sink.inputs[0] if len(sink.inputs) > 0 else None
            else:
                sink = next((n for n in nt.nodes if n.bl_idname == "GeometryNodeViewer"), None)
                if sink is None:
                    sink = nt.nodes.new("GeometryNodeViewer")
                sink_sock = sink.inputs[0] if len(sink.inputs) > 0 else None
            if sink_sock is not None:
                nt.links.new(src, sink_sock)
            try:
                target.show_preview = True
            except Exception:
                pass
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, f"Preview linked '{node_id}'", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        elif action == "lazy_mix":
            selected = [n for n in nt.nodes if getattr(n, "select", False)]
            if len(selected) < 2:
                return OpResult(False, "node_wrangler_op", object_id, "lazy_mix requires two selected nodes", self.engine.revision, [], [])
            from_node, to_node = selected[0], selected[1]
            mix = nt.nodes.new(type="ShaderNodeMix")
            try:
                mix.data_type = "RGBA"
            except Exception:
                pass
            mix.location = ((from_node.location.x + to_node.location.x) / 2.0, (from_node.location.y + to_node.location.y) / 2.0 - 100.0)
            in_a = next((s for s in mix.inputs if s.name == "A" and getattr(s, "enabled", True)), mix.inputs[6] if len(mix.inputs) > 6 else mix.inputs[0])
            in_b = next((s for s in mix.inputs if s.name == "B" and getattr(s, "enabled", True)), mix.inputs[7] if len(mix.inputs) > 7 else mix.inputs[1])
            for src_n, dst_s in ((from_node, in_a), (to_node, in_b)):
                out_s = next((o for o in src_n.outputs if o.type == "RGBA" and getattr(o, "enabled", True)), None)
                if out_s is None and len(src_n.outputs) > 0:
                    out_s = src_n.outputs[0]
                if out_s is not None:
                    nt.links.new(out_s, dst_s)
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, "Created lazy mix", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        elif action == "swap_links":
            if "node_a" in params or "node_b" in params:
                na = nt.nodes.get(str(params.get("node_a", "")))
                nb = nt.nodes.get(str(params.get("node_b", "")))
                if na is None or nb is None:
                    return OpResult(False, "node_wrangler_op", object_id, "swap_links requires node_a and node_b", self.engine.revision, [], [])
                a_dst = [lk.to_socket for lk in nt.links if lk.from_node == na]
                b_dst = [lk.to_socket for lk in nt.links if lk.from_node == nb]
                for lk in [lk for lk in list(nt.links) if lk.from_node in (na, nb)]:
                    nt.links.remove(lk)
                for d in a_dst:
                    if len(nb.outputs) > 0:
                        nt.links.new(nb.outputs[0], d)
                for d in b_dst:
                    if len(na.outputs) > 0:
                        nt.links.new(na.outputs[0], d)
                self.engine.revision += 1
                return OpResult(True, "node_wrangler_op", object_id, f"Swapped links ({na.name} <-> {nb.name})", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

            link_a_idx: int = int(params.get("link_a", -1))
            link_b_idx: int = int(params.get("link_b", -1))
            if link_a_idx == link_b_idx:
                return OpResult(False, "node_wrangler_op", object_id, "link_a and link_b must differ", self.engine.revision, [], [])
            links_snap = list(nt.links)
            if 0 <= link_a_idx < len(links_snap) and 0 <= link_b_idx < len(links_snap):
                link_a, link_b = links_snap[link_a_idx], links_snap[link_b_idx]
                a_from, a_to = link_a.from_socket, link_a.to_socket
                b_from, b_to = link_b.from_socket, link_b.to_socket
                nt.links.remove(link_a)
                nt.links.remove(link_b)
                nt.links.new(a_from, b_to)
                nt.links.new(b_from, a_to)
                self.engine.revision += 1
                return OpResult(True, "node_wrangler_op", object_id, "Swapped links", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())
            return OpResult(False, "node_wrangler_op", object_id, "Invalid link indices", self.engine.revision, [], [])

        elif action == "delete_unused":
            terminals = {
                "NodeGroupOutput", "ShaderNodeOutputMaterial", "ShaderNodeOutputWorld",
                "ShaderNodeOutputLight", "CompositorNodeViewer", "CompositorNodeOutputFile",
                "CompositorNodeComposite", "GeometryNodeViewer", "TextureNodeOutput",
                "NodeFrame", "NodeReroute",
            }
            removed: int = 0
            for node in list(nt.nodes):
                if node.bl_idname in terminals:
                    continue
                if not any(s.is_linked for s in node.outputs):
                    nt.nodes.remove(node)
                    removed += 1
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, f"Removed {removed} unused nodes", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        elif action == "principled_setup":
            principled = nt.nodes.new(type="ShaderNodeBsdfPrincipled")
            principled.location = (0, 0)
            output = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
            if output and len(output.inputs) > 0:
                nt.links.new(principled.outputs[0], output.inputs[0])
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, "Created principled setup", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        elif action == "texture_setup":
            target = next((n for n in nt.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"), None)
            if target is None:
                target = nt.nodes.new(type="ShaderNodeBsdfPrincipled")
            coord = nt.nodes.new(type="ShaderNodeTexCoord")
            mapping = nt.nodes.new(type="ShaderNodeMapping")
            tex = nt.nodes.new(type="ShaderNodeTexImage")
            coord.location = (target.location.x - 800.0, target.location.y)
            mapping.location = (target.location.x - 600.0, target.location.y)
            tex.location = (target.location.x - 400.0, target.location.y)
            uv_out = coord.outputs.get("UV") or coord.outputs[0]
            nt.links.new(uv_out, mapping.inputs[0])
            nt.links.new(mapping.outputs[0], tex.inputs[0])
            base_in = target.inputs.get("Base Color") or target.inputs[0]
            nt.links.new(tex.outputs[0], base_in)
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, "Created Ctrl+T Texture Setup", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        elif action == "delete_reconnect":
            t = nt.nodes.get(str(params.get("node_name", "")))
            if t is None:
                return OpResult(False, "node_wrangler_op", object_id, "Node not found", self.engine.revision, [], [])
            in_lk = next((lk for lk in nt.links if lk.to_node == t), None)
            src_sock = in_lk.from_socket if in_lk else None
            dst_socks = [lk.to_socket for lk in nt.links if lk.from_node == t]
            for lk in [lk for lk in list(nt.links) if lk.from_node == t or lk.to_node == t]:
                nt.links.remove(lk)
            if src_sock is not None:
                for ds in dst_socks:
                    nt.links.new(src_sock, ds)
            nt.nodes.remove(t)
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, "Deleted node & reconnected links", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        elif action == "frame_selected":
            names = [str(x) for x in (params.get("node_names") or [])]
            tgts = [n for n in nt.nodes if n.name in names] if names else [n for n in nt.nodes if getattr(n, "select", False)]
            if not tgts:
                return OpResult(False, "node_wrangler_op", object_id, "No nodes to frame", self.engine.revision, [], [])
            fr = nt.nodes.new(type="NodeFrame")
            fr.label = str(params.get("label", "Frame"))
            for n in tgts:
                n.parent = fr
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, f"Framed {len(tgts)} nodes", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        elif action == "detach_from_frame":
            names = [str(x) for x in (params.get("node_names") or [])]
            tgts = [n for n in nt.nodes if n.name in names] if names else list(nt.nodes)
            for n in tgts:
                n.parent = None
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, "Detached nodes from frame", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        elif action == "add_reroute":
            rr = nt.nodes.new(type="NodeReroute")
            loc = params.get("location", [0.0, 0.0])
            rr.location = (float(loc[0]), float(loc[1]))
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, f"Added reroute '{rr.name}'", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        elif action == "group_wrap":
            gtype = nt.bl_idname
            grp = bpy.data.node_groups.new(str(params.get("group_name", "NodeGroup")), gtype)
            grp.nodes.new("NodeGroupInput")
            grp.nodes.new("NodeGroupOutput")
            gnode_type = "ShaderNodeGroup" if "Shader" in gtype else ("GeometryNodeGroup" if "Geometry" in gtype else "CompositorNodeGroup")
            gnode = nt.nodes.new(type=gnode_type)
            gnode.node_tree = grp
            self.engine.revision += 1
            return OpResult(True, "node_wrangler_op", object_id, f"Created group '{grp.name}'", self.engine.revision, [object_id] if object_id else [], [], extra_events=_tree_events())

        return OpResult(False, "node_wrangler_op", object_id, f"Unknown action: {action}", self.engine.revision, [], [])

    def op_get_spreadsheet_data(self, object_id: str, params: dict[str, Any]) -> Any:
        """Extract live evaluated spreadsheet data including named attributes & vertex groups."""
        from mesh_ops import OpResult
        domain: str = str(params.get("domain", "POINT")).upper()
        limit: int = min(max(1, int(params.get("limit", 64))), 128)

        obj: Optional[Any] = bpy.data.objects.get(object_id)
        if not obj:
            return OpResult(False, "get_spreadsheet_data", object_id, f"Object {object_id} not found", self.engine.revision, [], [])

        depsgraph = bpy.context.evaluated_depsgraph_get()
        ev_obj = obj.evaluated_get(depsgraph)
        cols: list[dict[str, Any]] = []
        rows: list[list[Any]] = []
        total: int = 0

        if domain == "INSTANCE" and hasattr(ev_obj, "particle_systems"):
            for ps in ev_obj.particle_systems:
                total += len(ps.particles)
            cols = [
                {"name": "system", "type": "STRING"},
                {"name": "location", "type": "VECTOR"},
                {"name": "velocity", "type": "VECTOR"},
            ]
            for ps in ev_obj.particle_systems:
                for p in ps.particles[: max(0, limit - len(rows))]:
                    rows.append([ps.name, _vector_to_list(p.location, 3), _vector_to_list(p.velocity, 3)])
                    if len(rows) >= limit:
                        break
        elif ev_obj.type == "MESH" and ev_obj.data is not None:
            ev_mesh = ev_obj.data
            cols, rows, total = _extract_columns(ev_mesh, domain, limit)
            # Attach vertex group weights on POINT domain from object
            if domain == "POINT" and len(obj.vertex_groups) > 0 and len(rows) > 0:
                for vg in obj.vertex_groups:
                    cols.append({"name": f"vg:{vg.name}", "type": "FLOAT", "domain": "POINT"})
                    for i in range(len(rows)):
                        try:
                            w = vg.weight(i)
                        except Exception:
                            w = 0.0
                        rows[i].append(round(_safe_float(w), 4))
        elif ev_obj.type == "GREASEPENCIL" and ev_obj.data is not None:
            layers = list(getattr(ev_obj.data, "layers", []))
            total = len(layers)
            cols = [
                {"name": "index", "type": "INT"},
                {"name": "name", "type": "STRING"},
                {"name": "opacity", "type": "FLOAT"},
                {"name": "frames", "type": "INT"},
            ]
            for i, ly in enumerate(layers[:limit]):
                rows.append([i, ly.name, round(_safe_float(getattr(ly, "opacity", 1.0)), 3), len(getattr(ly, "frames", []))])
        else:
            cols = [{"name": "index", "type": "INT"}]
            rows = [[0]]
            total = 1

        # Batch 17: optional row filter on column value
        filter_col = str(params.get("filter_col", "")).strip()
        filter_val = params.get("filter_val", None)
        if filter_col and filter_val is not None and cols and rows:
            c_idx = next((i for i, c in enumerate(cols) if c.get("name") == filter_col), -1)
            if c_idx >= 0:
                fop = str(params.get("filter_op", "eq")).lower()
                filtered = []
                for row in rows:
                    rv = row[c_idx] if c_idx < len(row) else None
                    try:
                        if fop == "gt" and float(rv) > float(filter_val):
                            filtered.append(row)
                        elif fop == "lt" and float(rv) < float(filter_val):
                            filtered.append(row)
                        elif fop == "eq" and str(rv) == str(filter_val):
                            filtered.append(row)
                        elif fop == "contains" and str(filter_val).lower() in str(rv).lower():
                            filtered.append(row)
                    except Exception:
                        pass
                rows = filtered

        msg = f"Extracted {len(rows)}/{total} {domain} rows"
        return OpResult(
            True, "get_spreadsheet_data", obj.name, msg, self.engine.revision, [], [],
            extra_events=[{
                "type": "spreadsheet_state",
                "object_id": obj.name,
                "domain": domain,
                "columns": cols,
                "rows": rows,
                "total_count": total,
            }],
        )
