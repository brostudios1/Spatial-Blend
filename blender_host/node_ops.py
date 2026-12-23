#!/usr/bin/env python3
"""
SpatialBlend v2 — 3D Spatial Node Editor Backend (Blender 5.3).

Supports real Blender 5.3 Node Trees:
  - Geometry Nodes (`GeometryNodeTree` attached via `NODES` modifier)
  - Shader Nodes (`ShaderNodeTree` on active material)
  - Compositor Nodes (`scene.compositing_node_group` — Blender 5.3 API, never legacy `scene.node_tree`)

Features:
  - Pack / Unpack into 3D Node Orb or spatial 3D Node Card arc
  - Official Blender socket color coding via `socket.draw_color_simple()`
  - Live wire creation (`node_tree.links.new`) & Support Trigger wire slicing (`unlink_sockets`)
  - Physical Drag-to-Slot binding onto `GeometryNodeObjectInfo` / `NodeSocketObject`
  - Inline 3D scalar/int/bool/vector/color scrubbing (`set_node_input`)
  - Type-filtered Add Node Browser (`get_node_catalog`) when dropping a wire in empty air
"""

from __future__ import annotations

import math
from typing import Any

try:
    import bpy

    HAS_BPY = True
except ImportError:
    bpy = None  # type: ignore[assignment]
    HAS_BPY = False


# Official Blender socket colors fallback (RGBA)
SOCKET_TYPE_COLORS: dict[str, list[float]] = {
    "GEOMETRY": [0.0, 0.84, 0.64, 1.0],
    "SHADER": [0.39, 0.78, 0.39, 1.0],
    "VALUE": [0.63, 0.63, 0.63, 1.0],
    "INT": [0.35, 0.55, 0.36, 1.0],
    "BOOLEAN": [0.80, 0.65, 0.84, 1.0],
    "VECTOR": [0.39, 0.39, 0.78, 1.0],
    "RGBA": [0.78, 0.78, 0.16, 1.0],
    "STRING": [0.44, 0.70, 1.0, 1.0],
    "OBJECT": [0.93, 0.62, 0.36, 1.0],
    "MATERIAL": [0.92, 0.46, 0.51, 1.0],
    "COLLECTION": [0.96, 0.96, 0.96, 1.0],
    "ROTATION": [0.65, 0.39, 0.78, 1.0],
    "MATRIX": [0.72, 0.32, 0.55, 1.0],
}

# Curated high-utility Blender 5.3 node catalogs per tree kind
GEOMETRY_NODE_CATALOG: list[dict[str, Any]] = [
    {"idname": "GeometryNodeTransform", "label": "Transform Geometry", "category": "Geometry", "accepts": ["GEOMETRY", "VECTOR"]},
    {"idname": "GeometryNodeSetPosition", "label": "Set Position", "category": "Geometry", "accepts": ["GEOMETRY", "VECTOR", "BOOLEAN"]},
    {"idname": "GeometryNodeSubdivisionSurface", "label": "Subdivision Surface", "category": "Mesh", "accepts": ["GEOMETRY", "INT"]},
    {"idname": "GeometryNodeExtrudeMesh", "label": "Extrude Mesh", "category": "Mesh", "accepts": ["GEOMETRY", "VALUE", "BOOLEAN"]},
    {"idname": "GeometryNodeSetShadeSmooth", "label": "Set Shade Smooth", "category": "Mesh", "accepts": ["GEOMETRY", "BOOLEAN"]},
    {"idname": "GeometryNodeJoinGeometry", "label": "Join Geometry", "category": "Geometry", "accepts": ["GEOMETRY"]},
    {"idname": "GeometryNodeDistributePointsOnFaces", "label": "Distribute Points on Faces", "category": "Points", "accepts": ["GEOMETRY", "VALUE"]},
    {"idname": "GeometryNodeInstanceOnPoints", "label": "Instance on Points", "category": "Instances", "accepts": ["GEOMETRY", "VECTOR"]},
    {"idname": "GeometryNodeRealizeInstances", "label": "Realize Instances", "category": "Instances", "accepts": ["GEOMETRY"]},
    {"idname": "GeometryNodeObjectInfo", "label": "Object Info", "category": "Input", "accepts": ["OBJECT"]},
    {"idname": "GeometryNodeMeshCube", "label": "Cube", "category": "Primitives", "accepts": ["VECTOR", "INT"]},
    {"idname": "GeometryNodeMeshIcoSphere", "label": "Ico Sphere", "category": "Primitives", "accepts": ["VALUE", "INT"]},
    {"idname": "GeometryNodeSetMaterial", "label": "Set Material", "category": "Material", "accepts": ["GEOMETRY", "MATERIAL"]},
    {"idname": "ShaderNodeTexNoise", "label": "Noise Texture", "category": "Texture", "accepts": ["VECTOR", "VALUE"]},
    {"idname": "ShaderNodeMath", "label": "Math", "category": "Utilities", "accepts": ["VALUE"]},
    {"idname": "ShaderNodeVectorMath", "label": "Vector Math", "category": "Utilities", "accepts": ["VECTOR", "VALUE"]},
    {"idname": "ShaderNodeCombineXYZ", "label": "Combine XYZ", "category": "Utilities", "accepts": ["VALUE"]},
    {"idname": "ShaderNodeMix", "label": "Mix", "category": "Utilities", "accepts": ["VALUE", "VECTOR", "RGBA"]},
]

SHADER_NODE_CATALOG: list[dict[str, Any]] = [
    {"idname": "ShaderNodeBsdfPrincipled", "label": "Principled BSDF", "category": "Shader", "accepts": ["RGBA", "VALUE", "VECTOR"]},
    {"idname": "ShaderNodeEmission", "label": "Emission", "category": "Shader", "accepts": ["RGBA", "VALUE"]},
    {"idname": "ShaderNodeMixShader", "label": "Mix Shader", "category": "Shader", "accepts": ["SHADER", "VALUE"]},
    {"idname": "ShaderNodeTexNoise", "label": "Noise Texture", "category": "Texture", "accepts": ["VECTOR", "VALUE"]},
    {"idname": "ShaderNodeTexVoronoi", "label": "Voronoi Texture", "category": "Texture", "accepts": ["VECTOR", "VALUE"]},
    {"idname": "ShaderNodeTexWave", "label": "Wave Texture", "category": "Texture", "accepts": ["VECTOR", "VALUE"]},
    {"idname": "ShaderNodeTexChecker", "label": "Checker Texture", "category": "Texture", "accepts": ["VECTOR", "RGBA", "VALUE"]},
    {"idname": "ShaderNodeValToRGB", "label": "Color Ramp", "category": "Converter", "accepts": ["VALUE"]},
    {"idname": "ShaderNodeHueSaturation", "label": "Hue/Sat/Value", "category": "Color", "accepts": ["RGBA", "VALUE"]},
    {"idname": "ShaderNodeBump", "label": "Bump", "category": "Vector", "accepts": ["VALUE", "VECTOR"]},
    {"idname": "ShaderNodeMapping", "label": "Mapping", "category": "Vector", "accepts": ["VECTOR"]},
    {"idname": "ShaderNodeTexCoord", "label": "Texture Coordinate", "category": "Input", "accepts": []},
    {"idname": "ShaderNodeMath", "label": "Math", "category": "Converter", "accepts": ["VALUE"]},
    {"idname": "ShaderNodeFresnel", "label": "Fresnel", "category": "Input", "accepts": ["VALUE", "VECTOR"]},
    {"idname": "ShaderNodeMix", "label": "Mix", "category": "Converter", "accepts": ["RGBA", "VALUE", "VECTOR"]},
]

COMPOSITOR_NODE_CATALOG: list[dict[str, Any]] = [
    {"idname": "CompositorNodeRLayers", "label": "Render Layers", "category": "Input", "accepts": []},
    {"idname": "NodeGroupOutput", "label": "Group Output", "category": "Output", "accepts": ["RGBA"]},
    {"idname": "CompositorNodeViewer", "label": "Viewer", "category": "Output", "accepts": ["RGBA"]},
    {"idname": "CompositorNodeGlare", "label": "Glare", "category": "Filter", "accepts": ["RGBA", "VALUE"]},
    {"idname": "CompositorNodeBlur", "label": "Blur", "category": "Filter", "accepts": ["RGBA", "VALUE"]},
    {"idname": "CompositorNodeDenoise", "label": "Denoise", "category": "Filter", "accepts": ["RGBA"]},
    {"idname": "CompositorNodeColorBalance", "label": "Color Balance", "category": "Color", "accepts": ["RGBA", "VALUE"]},
    {"idname": "CompositorNodeHueSat", "label": "Hue/Sat/Value", "category": "Color", "accepts": ["RGBA", "VALUE"]},
    {"idname": "CompositorNodeColorCorrection", "label": "Color Correction", "category": "Color", "accepts": ["RGBA"]},
    {"idname": "CompositorNodeAlphaOver", "label": "Alpha Over", "category": "Color", "accepts": ["RGBA", "VALUE"]},
    {"idname": "CompositorNodeTransform", "label": "Transform", "category": "Distort", "accepts": ["RGBA", "VALUE"]},
    {"idname": "CompositorNodeLensdist", "label": "Lens Distortion", "category": "Distort", "accepts": ["RGBA", "VALUE"]},
    {"idname": "CompositorNodeTrackPos", "label": "Track Position", "category": "Input", "accepts": []},
    {"idname": "CompositorNodePlaneTrackDeform", "label": "Plane Track Deform", "category": "Distort", "accepts": ["RGBA"]},
    {"idname": "CompositorNodePosterize", "label": "Posterize", "category": "Color", "accepts": ["RGBA", "VALUE"]},
]


def _socket_color(sock: Any) -> list[float]:
    try:
        if hasattr(sock, "draw_color_simple"):
            c = sock.draw_color_simple()
            return [round(float(c[0]), 3), round(float(c[1]), 3), round(float(c[2]), 3), round(float(c[3]), 3)]
    except Exception:
        pass
    stype = str(getattr(sock, "type", "VALUE")).upper()
    return SOCKET_TYPE_COLORS.get(stype, [0.65, 0.65, 0.65, 1.0])


_SKIP_NODE_ENUMS = {"color_tag", "warning_propagation", "bl_icon", "type"}


def _read_node_enum_props(node: Any) -> list[dict[str, Any]]:
    """Introspect editable Blender 5.3 enum dropdowns on any Shader/Geometry node."""
    out: list[dict[str, Any]] = []
    try:
        for prop in node.bl_rna.properties:
            if prop.type != "ENUM" or prop.is_readonly or prop.identifier in _SKIP_NODE_ENUMS:
                continue
            items = [{"id": it.identifier, "name": it.name} for it in prop.enum_items]
            if not items:
                continue
            cur_val = str(getattr(node, prop.identifier, items[0]["id"]))
            cur_lbl = next((it["name"] for it in items if it["id"] == cur_val), cur_val)
            out.append({
                "identifier": prop.identifier,
                "name": prop.name,
                "value": cur_val,
                "value_label": cur_lbl,
                "items": items[:16],
            })
            if len(out) >= 4:
                break
    except Exception:
        pass
    return out


def _read_socket_bounds(sock: Any) -> tuple[float, float]:
    try:
        prop = sock.bl_rna.properties.get("default_value")
        if prop is not None and prop.type in ("FLOAT", "INT"):
            smin = float(getattr(prop, "soft_min", 0.0))
            smax = float(getattr(prop, "soft_max", 1.0))
            if math.isfinite(smin) and math.isfinite(smax) and smax > smin:
                return round(smin, 4), round(smax, 4)
    except Exception:
        pass
    return 0.0, 1.0


def _read_socket_default(sock: Any) -> Any:
    if not hasattr(sock, "default_value"):
        return None
    val = sock.default_value
    stype = str(getattr(sock, "type", "")).upper()
    if stype == "OBJECT":
        return val.name if val is not None else ""
    if stype == "MATERIAL":
        return val.name if val is not None else ""
    if stype == "COLLECTION":
        return val.name if val is not None else ""
    if isinstance(val, (bool, int, float, str)):
        return val
    try:
        return [round(float(x), 4) for x in val]
    except Exception:
        return None


def _write_socket_default(sock: Any, value: Any) -> bool:
    if not hasattr(sock, "default_value"):
        return False
    stype = str(getattr(sock, "type", "")).upper()
    if stype == "OBJECT":
        sock.default_value = bpy.data.objects.get(str(value)) if value else None
        return True
    if stype == "MATERIAL":
        sock.default_value = bpy.data.materials.get(str(value)) if value else None
        return True
    if stype == "COLLECTION":
        sock.default_value = bpy.data.collections.get(str(value)) if value else None
        return True
    if stype == "BOOLEAN":
        sock.default_value = bool(value)
        return True
    if stype == "INT":
        try:
            fval = float(value)
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(fval):
            return False
        sock.default_value = int(round(fval))
        return True
    if stype == "VALUE":
        try:
            fval = float(value)
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(fval):
            return False
        sock.default_value = fval
        return True
    if stype == "STRING":
        sock.default_value = str(value)
        return True
    if isinstance(value, (list, tuple)):
        cur = sock.default_value
        n = len(cur)
        try:
            floats = [float(x) for x in value[:n]]
        except (TypeError, ValueError, OverflowError):
            return False
        if not all(math.isfinite(x) for x in floats):
            return False
        while len(floats) < n:
            floats.append(1.0 if len(floats) == 3 else 0.0)
        sock.default_value = tuple(floats)
        return True
    return False


class NodeOpsHandler:
    """Manages Geometry Nodes, Shader Nodes, and Blender 5.3 Compositor node graphs."""

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self._unpacked_trees: set[str] = set()

    def _resolve_node_tree(
        self, object_id: str, tree_kind: str = "GEOMETRY", create_if_missing: bool = True
    ) -> tuple[Any, Any, str]:
        """Return (owner_obj_or_none, node_tree, tree_key)."""
        kind = str(tree_kind or "GEOMETRY").upper()

        if kind == "COMPOSITOR":
            scene = self.engine._scene()
            nt = getattr(scene, "compositing_node_group", None)
            if nt is None and create_if_missing:
                nt = bpy.data.node_groups.new("SpatialCompositor", "CompositorNodeTree")
                scene.compositing_node_group = nt
            if nt is not None and create_if_missing and len(nt.nodes) == 0:
                rl = nt.nodes.new("CompositorNodeRLayers")
                rl.location = (-260.0, 0.0)
                out_n = nt.nodes.new("NodeGroupOutput")
                out_n.location = (220.0, 0.0)
                if hasattr(nt, "interface"):
                    try:
                        if not any(
                            getattr(it, "item_type", "") == "SOCKET" and it.in_out == "OUTPUT"
                            for it in nt.interface.items_tree
                        ):
                            nt.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
                    except Exception:
                        pass
                src_s = rl.outputs.get("Image") or (rl.outputs[0] if len(rl.outputs) > 0 else None)
                dst_s = out_n.inputs.get("Image") or (out_n.inputs[0] if len(out_n.inputs) > 0 else None)
                if src_s is not None and dst_s is not None:
                    nt.links.new(src_s, dst_s)
            return None, nt, "COMPOSITOR::Scene"

        obj = self.engine._find_object(object_id)
        if obj is None:
            return None, None, ""

        if kind == "SHADER":
            mat = obj.active_material or self.engine._ensure_material(obj)
            nt = getattr(mat, "node_tree", None)
            if nt is None and create_if_missing:
                mat = self.engine._ensure_material(obj)
                nt = getattr(mat, "node_tree", None)
            return obj, nt, f"SHADER::{obj.name}"

        # Default: GEOMETRY (Geometry Nodes modifier)
        mod = None
        for m in obj.modifiers:
            if m.type == "NODES":
                mod = m
                break
        if mod is None and create_if_missing:
            mod = obj.modifiers.new(name="SpatialGeoNodes", type="NODES")
        if mod is None:
            return obj, None, f"GEOMETRY::{obj.name}"

        nt = mod.node_group
        if nt is None and create_if_missing:
            nt = bpy.data.node_groups.new(f"GeoNodes_{obj.name}", "GeometryNodeTree")
            nt.interface.new_socket(name="Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
            nt.interface.new_socket(name="Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
            n_in = nt.nodes.new("NodeGroupInput")
            n_in.location = (-260.0, 0.0)
            n_out = nt.nodes.new("NodeGroupOutput")
            n_out.location = (260.0, 0.0)
            nt.links.new(n_in.outputs[0], n_out.inputs[0])
            mod.node_group = nt

        return obj, nt, f"GEOMETRY::{obj.name}"

    def serialize_node_tree(self, object_id: str, tree_kind: str, nt: Any, packed: bool) -> dict[str, Any]:
        """Serialize a Blender node tree into spatial 3D Node Cards & cubic Bezier wires."""
        nodes_out: list[dict[str, Any]] = []
        links_out: list[dict[str, Any]] = []

        # Compute bounding box of 2D node locations to map cleanly onto a gentle 3D ergonomic arc
        locs = [tuple(n.location) for n in nt.nodes]
        cx = sum(p[0] for p in locs) / len(locs) if locs else 0.0
        cy = sum(p[1] for p in locs) / len(locs) if locs else 0.0

        for idx, node in enumerate(nt.nodes):
            # Preserve explicit 3D position if the VR user already arranged this node in space
            if "sb_pos3d" in node:
                p3 = [round(float(x), 4) for x in node["sb_pos3d"]]
            else:
                dx = (float(node.location[0]) - cx) / 520.0
                dy = (float(node.location[1]) - cy) / 480.0
                # Arrange in a gentle concave arc facing the user
                angle = max(-1.1, min(1.1, dx * 0.72))
                arc_r = 1.15
                px = math.sin(angle) * arc_r
                pz = -(math.cos(angle) * arc_r - arc_r) * 0.55
                py = max(-0.55, min(0.75, dy * 0.65))
                p3 = [round(px, 4), round(py, 4), round(pz, 4)]

            inputs_out: list[dict[str, Any]] = []
            for s_idx, sock in enumerate(node.inputs):
                if getattr(sock, "hide", False) or sock.type == "CUSTOM":
                    continue
                s_min, s_max = _read_socket_bounds(sock)
                inputs_out.append({
                    "index": s_idx,
                    "name": sock.name,
                    "identifier": sock.identifier,
                    "type": str(sock.type).upper(),
                    "color": _socket_color(sock),
                    "is_linked": bool(sock.is_linked),
                    "value": _read_socket_default(sock),
                    "min": s_min,
                    "max": s_max,
                })

            outputs_out: list[dict[str, Any]] = []
            for s_idx, sock in enumerate(node.outputs):
                if getattr(sock, "hide", False) or sock.type == "CUSTOM":
                    continue
                outputs_out.append({
                    "index": s_idx,
                    "name": sock.name,
                    "identifier": sock.identifier,
                    "type": str(sock.type).upper(),
                    "color": _socket_color(sock),
                    "is_linked": bool(sock.is_linked),
                })

            raw_col = getattr(node, "color", (0.20, 0.28, 0.38))
            node_col = [round(float(raw_col[0]), 3), round(float(raw_col[1]), 3), round(float(raw_col[2]), 3)] if len(raw_col) >= 3 else [0.20, 0.28, 0.38]
            nodes_out.append({
                "name": node.name,
                "label": node.label or node.name,
                "custom_label": str(getattr(node, "label", "")),
                "idname": node.bl_idname,
                "mute": bool(getattr(node, "mute", False)),
                "hide": bool(getattr(node, "hide", False)),
                "use_custom_color": bool(getattr(node, "use_custom_color", False)),
                "color": node_col,
                "enum_props": _read_node_enum_props(node),
                "pos3d": p3,
                "inputs": inputs_out,
                "outputs": outputs_out,
            })

        for link in nt.links:
            if not link.is_valid:
                continue
            from_idx = list(link.from_node.outputs).index(link.from_socket) if link.from_socket in list(link.from_node.outputs) else 0
            to_idx = list(link.to_node.inputs).index(link.to_socket) if link.to_socket in list(link.to_node.inputs) else 0
            links_out.append({
                "from_node": link.from_node.name,
                "from_socket": link.from_socket.identifier,
                "from_index": from_idx,
                "to_node": link.to_node.name,
                "to_socket": link.to_socket.identifier,
                "to_index": to_idx,
                "color": _socket_color(link.from_socket),
            })

        return {
            "type": "node_tree_state",
            "object_id": object_id,
            "tree_kind": str(tree_kind).upper(),
            "tree_name": nt.name,
            "use_nodes": True,
            "packed": packed,
            "nodes": nodes_out,
            "links": links_out,
            "catalog": (
                GEOMETRY_NODE_CATALOG if str(tree_kind).upper() == "GEOMETRY"
                else (COMPOSITOR_NODE_CATALOG if str(tree_kind).upper() == "COMPOSITOR" else SHADER_NODE_CATALOG)
            ),
        }

    # ------------------------------------------------------------------
    # Command Handlers
    # ------------------------------------------------------------------

    def op_unpack_node_tree(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        obj, nt, tkey = self._resolve_node_tree(object_id, kind, create_if_missing=True)
        if nt is None:
            return OpResult(False, "unpack_node_tree", object_id, f"Cannot open {kind} node tree for '{object_id}'", self.engine.revision, [], [])

        self._unpacked_trees.add(tkey)
        payload = self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)
        dirty = [obj.name] if obj is not None and obj.type in ("MESH", "CURVE") else []
        self.engine.revision += 1
        return OpResult(
            True,
            "unpack_node_tree",
            obj.name if obj else "",
            f"Unpacked {kind} Node Tree '{nt.name}' ({len(nt.nodes)} nodes, {len(nt.links)} links)",
            self.engine.revision,
            dirty,
            [],
            extra_events=[payload],
        )

    def op_pack_node_tree(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        obj, nt, tkey = self._resolve_node_tree(object_id, kind, create_if_missing=False)
        self._unpacked_trees.discard(tkey)
        extra = [self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=True)] if nt is not None else []
        return OpResult(
            True,
            "pack_node_tree",
            obj.name if obj else object_id,
            f"Packed {kind} Node Tree into Node Orb",
            self.engine.revision,
            [],
            [],
            extra_events=extra,
        )

    def op_add_node(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        idname = str(params.get("idname", "GeometryNodeSubdivisionSurface"))
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=True)
        if nt is None:
            return OpResult(False, "add_node", object_id, "Node tree unavailable", self.engine.revision, [], [])

        self.engine._push_undo()
        try:
            node = nt.nodes.new(idname)
        except Exception as exc:
            self.engine._discard_last_undo()
            return OpResult(False, "add_node", object_id, f"Unknown node '{idname}': {exc}", self.engine.revision, [], [])

        pos3d = params.get("pos3d")
        if isinstance(pos3d, (list, tuple)) and len(pos3d) == 3:
            try:
                px, py, pz = float(pos3d[0]), float(pos3d[1]), float(pos3d[2])
            except (TypeError, ValueError, OverflowError):
                px, py, pz = float("nan"), 0.0, 0.0
            if not (math.isfinite(px) and math.isfinite(py) and math.isfinite(pz)):
                nt.nodes.remove(node)
                self.engine._discard_last_undo()
                return OpResult(False, "add_node", object_id, "Non-finite pos3d coordinates", self.engine.revision, [], [])
            node["sb_pos3d"] = [px, py, pz]
            node.location = (px * 420.0, py * 420.0)
        else:
            node.location = (0.0, 120.0)

        # Optional auto-link when user dropped a wire into empty air and picked a node!
        auto_from_node = str(params.get("auto_from_node", ""))
        auto_from_socket = str(params.get("auto_from_socket", ""))
        if auto_from_node and auto_from_node in nt.nodes:
            src_node = nt.nodes[auto_from_node]
            src_sock = next((s for s in src_node.outputs if auto_from_socket and (s.identifier == auto_from_socket or s.name == auto_from_socket)), None)
            if src_sock is None and len(src_node.outputs) > 0:
                src_sock = next((s for s in src_node.outputs if s.type != "CUSTOM" and not getattr(s, "hide", False)), src_node.outputs[0])
            if src_sock is not None:
                dst_sock = next((s for s in node.inputs if s.type == src_sock.type and not s.hide), None) or (node.inputs[0] if len(node.inputs) > 0 else None)
                if dst_sock is not None:
                    try:
                        nt.links.new(src_sock, dst_sock)
                    except Exception:
                        pass

        self.engine.revision += 1
        dirty = [obj.name] if obj is not None and obj.type in ("MESH", "CURVE") else []
        return OpResult(
            True,
            "add_node",
            obj.name if obj else "",
            f"Added node '{node.name}' ({idname})",
            self.engine.revision,
            dirty,
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_remove_node(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        node_name = str(params.get("node_name", ""))
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=False)
        if nt is None or node_name not in nt.nodes:
            return OpResult(False, "remove_node", object_id, f"Node '{node_name}' not found", self.engine.revision, [], [])

        node = nt.nodes[node_name]
        if node.bl_idname in ("NodeGroupInput", "NodeGroupOutput", "ShaderNodeOutputMaterial"):
            return OpResult(False, "remove_node", object_id, f"Protected terminal node '{node_name}' cannot be deleted", self.engine.revision, [], [])

        self.engine._push_undo()
        nt.nodes.remove(node)
        self.engine.revision += 1
        dirty = [obj.name] if obj is not None and obj.type in ("MESH", "CURVE") else []
        return OpResult(
            True,
            "remove_node",
            obj.name if obj else "",
            f"Removed node '{node_name}'",
            self.engine.revision,
            dirty,
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_move_node(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        node_name = str(params.get("node_name", ""))
        pos3d = params.get("pos3d")
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=False)
        if nt is None or node_name not in nt.nodes or not isinstance(pos3d, (list, tuple)) or len(pos3d) != 3:
            return OpResult(False, "move_node", object_id, "Invalid move_node parameters", self.engine.revision, [], [])
        try:
            px, py, pz = float(pos3d[0]), float(pos3d[1]), float(pos3d[2])
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "move_node", object_id, "Invalid move_node coordinates", self.engine.revision, [], [])
        if not (math.isfinite(px) and math.isfinite(py) and math.isfinite(pz)):
            return OpResult(False, "move_node", object_id, "Non-finite move_node coordinates", self.engine.revision, [], [])

        node = nt.nodes[node_name]
        node["sb_pos3d"] = [px, py, pz]
        node.location = (px * 420.0, py * 420.0)
        return OpResult(
            True,
            "move_node",
            obj.name if obj else "",
            f"Moved node '{node_name}'",
            self.engine.revision,
            [],
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_link_sockets(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=False)
        if nt is None:
            return OpResult(False, "link_sockets", object_id, "Node tree not found", self.engine.revision, [], [])

        fn = str(params.get("from_node", ""))
        fs = str(params.get("from_socket", ""))
        tn = str(params.get("to_node", ""))
        ts = str(params.get("to_socket", ""))

        if fn not in nt.nodes or tn not in nt.nodes:
            return OpResult(False, "link_sockets", object_id, "Source or target node missing", self.engine.revision, [], [])

        src_node = nt.nodes[fn]
        dst_node = nt.nodes[tn]
        src_sock = None
        if fs:
            src_sock = next((s for s in src_node.outputs if not getattr(s, "hide", False) and s.type != "CUSTOM" and (s.identifier == fs or s.name == fs)), None)
            if src_sock is None:
                src_sock = next((s for s in src_node.outputs if s.identifier == fs or s.name == fs), None)
        if src_sock is None and "from_index" in params:
            idx = int(params["from_index"])
            if 0 <= idx < len(src_node.outputs):
                src_sock = src_node.outputs[idx]
        dst_sock = None
        if ts:
            dst_sock = next((s for s in dst_node.inputs if not getattr(s, "hide", False) and s.type != "CUSTOM" and (s.identifier == ts or s.name == ts)), None)
            if dst_sock is None:
                dst_sock = next((s for s in dst_node.inputs if s.identifier == ts or s.name == ts), None)
        if dst_sock is None and "to_index" in params:
            idx = int(params["to_index"])
            if 0 <= idx < len(dst_node.inputs):
                dst_sock = dst_node.inputs[idx]

        if src_sock is None or dst_sock is None:
            return OpResult(False, "link_sockets", object_id, "Socket not found", self.engine.revision, [], [])

        pre_snap = None
        took_central = False
        if not getattr(self.engine, "_in_adjust_last_op", False):
            if getattr(self.engine, "_pending_central_snap", None) is not None:
                pre_snap = self.engine._pending_central_snap
                self.engine._pending_central_snap = None
                took_central = True
            elif hasattr(self.engine, "_capture_snapshot"):
                pre_snap = self.engine._capture_snapshot()

        prev_links = [(lk.from_socket, lk.to_socket) for lk in nt.links if lk.to_socket == dst_sock] if not getattr(dst_sock, "is_multi_input", False) else []
        lnk = nt.links.new(src_sock, dst_sock)
        if lnk is None or not lnk.is_valid:
            if lnk is not None:
                nt.links.remove(lnk)
            for pf, pt in prev_links:
                try:
                    nt.links.new(pf, pt)
                except Exception:
                    pass
            if pre_snap is not None:
                if took_central:
                    self.engine._pending_central_snap = pre_snap
                elif hasattr(self.engine, "_free_snapshot"):
                    self.engine._free_snapshot(pre_snap)
            return OpResult(
                False,
                "link_sockets",
                obj.name if obj else object_id,
                f"Incompatible socket link: {fn}.{src_sock.name} ({src_sock.type}) -> {tn}.{dst_sock.name} ({dst_sock.type})",
                self.engine.revision,
                [],
                [],
            )
        if pre_snap is not None:
            self.engine._handler_pushed_undo = True
            self.engine._commit_undo_snapshot(pre_snap)
        self.engine.revision += 1
        dirty = [obj.name] if obj is not None and obj.type in ("MESH", "CURVE") else []
        return OpResult(
            True,
            "link_sockets",
            obj.name if obj else "",
            f"Linked {fn}.{src_sock.name} -> {tn}.{dst_sock.name}",
            self.engine.revision,
            dirty,
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_unlink_sockets(self, object_id: str, params: dict[str, Any]) -> Any:
        """Support Trigger wire slicing in 3D Node Graph."""
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=False)
        if nt is None:
            return OpResult(False, "unlink_sockets", object_id, "Node tree not found", self.engine.revision, [], [])

        fn = str(params.get("from_node", ""))
        fs = str(params.get("from_socket", ""))
        tn = str(params.get("to_node", ""))
        ts = str(params.get("to_socket", ""))

        matching = [
            link for link in list(nt.links)
            if ((link.to_node.name == tn) and (not ts or link.to_socket.identifier == ts or link.to_socket.name == ts))
            and ((not fn or link.from_node.name == fn) and (not fs or link.from_socket.identifier == fs or link.from_socket.name == fs))
        ]
        if not matching:
            return OpResult(False, "unlink_sockets", object_id, "No matching node wire found to slice", self.engine.revision, [], [])

        self.engine._push_undo()
        for link in matching:
            nt.links.remove(link)
        removed = len(matching)

        self.engine.revision += 1
        dirty = [obj.name] if obj is not None and obj.type in ("MESH", "CURVE") else []
        return OpResult(
            True,
            "unlink_sockets",
            obj.name if obj else "",
            f"Sliced {removed} node wire(s)",
            self.engine.revision,
            dirty,
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_set_node_input(self, object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        node_name = str(params.get("node_name", ""))
        sock_id = str(params.get("socket", ""))
        value = params.get("value")

        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=False)
        if nt is None or node_name not in nt.nodes:
            return OpResult(False, "set_node_input", object_id, f"Node '{node_name}' not found", self.engine.revision, [], [])

        node = nt.nodes[node_name]
        sock = None
        if sock_id:
            sock = next((s for s in node.inputs if not getattr(s, "hide", False) and s.type != "CUSTOM" and (s.identifier == sock_id or s.name == sock_id)), None)
            if sock is None:
                sock = next((s for s in node.inputs if s.identifier == sock_id or s.name == sock_id), None)
        if sock is None and "socket_index" in params:
            idx = int(params["socket_index"])
            if 0 <= idx < len(node.inputs):
                sock = node.inputs[idx]
        if sock is None:
            return OpResult(False, "set_node_input", object_id, f"Input socket '{sock_id}' not found", self.engine.revision, [], [])

        if not _write_socket_default(sock, value):
            return OpResult(False, "set_node_input", object_id, f"Socket '{sock.name}' is not editable", self.engine.revision, [], [])

        if kind == "SHADER" and obj is not None and node.bl_idname == "ShaderNodeBsdfPrincipled" and sock.name == "Base Color":
            try:
                mat = self.engine._ensure_material(obj)
                bc = list(sock.default_value)
                if len(bc) >= 4:
                    mat["sb_base_color"] = [float(bc[0]), float(bc[1]), float(bc[2]), float(bc[3])]
                    mat.diffuse_color = tuple(mat["sb_base_color"])
            except Exception:
                pass

        self.engine.revision += 1
        dirty = [obj.name] if obj is not None and obj.type in ("MESH", "CURVE") else []
        return OpResult(
            True,
            "set_node_input",
            obj.name if obj else "",
            f"Set {node_name}.{sock.name} = {value}",
            self.engine.revision,
            dirty,
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_bind_object_socket(self, object_id: str, params: dict[str, Any]) -> Any:
        """Physical Drag-to-Slot: drop a 3D object directly onto a Node's Object socket."""
        target_id = str(params.get("target_object_id", ""))
        merged = dict(params)
        merged["value"] = target_id
        if not merged.get("socket") and "socket_index" not in merged:
            merged["socket"] = "Object"
        res = self.op_set_node_input(object_id, merged)
        res.op = "bind_object_socket"
        return res

    def op_get_node_catalog(self, _object_id: str, params: dict[str, Any]) -> Any:
        from mesh_ops import OpResult
        from node_registry_ext import build_live_node_catalog

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        sock_type = str(params.get("socket_type", "")).upper()
        search_q = str(params.get("query", "")).strip()
        base = (
            GEOMETRY_NODE_CATALOG if kind == "GEOMETRY"
            else (COMPOSITOR_NODE_CATALOG if kind == "COMPOSITOR" else SHADER_NODE_CATALOG)
        )
        live_items = build_live_node_catalog(kind.lower(), search_query=search_q)
        seen_ids = {str(n.get("idname", "")) for n in base}
        merged = list(base) + [n for n in live_items if str(n.get("idname", "")) not in seen_ids]
        filtered = [n for n in merged if not sock_type or not n.get("accepts") or sock_type in n.get("accepts", [])] if sock_type else merged
        if search_q:
            ql = search_q.lower()
            filtered = [n for n in filtered if ql in str(n.get("label", "")).lower() or ql in str(n.get("idname", "")).lower()]
        return OpResult(
            True,
            "get_node_catalog",
            "",
            f"Returned {len(filtered)} node entries",
            self.engine.revision,
            [],
            [],
            extra_events=[{
                "type": "node_catalog_result",
                "tree_kind": kind,
                "socket_type": sock_type,
                "nodes": filtered,
            }],
        )

    def op_set_node_props(self, object_id: str, params: dict[str, Any]) -> Any:
        """Update Node Editor N-panel properties (label, custom color, mute, hide)."""
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        node_name = str(params.get("node_name", ""))
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=False)
        if nt is None or node_name not in nt.nodes:
            return OpResult(False, "set_node_props", object_id, f"Node '{node_name}' not found", self.engine.revision, [], [])

        col_tuple: tuple[float, float, float] | None = None
        if "color" in params and params["color"] is not None:
            raw_c = params["color"]
            if not isinstance(raw_c, (list, tuple)) or len(raw_c) < 3:
                return OpResult(False, "set_node_props", object_id, "Invalid node color RGB array", self.engine.revision, [], [])
            try:
                rgb = [float(raw_c[0]), float(raw_c[1]), float(raw_c[2])]
            except (TypeError, ValueError, OverflowError):
                return OpResult(False, "set_node_props", object_id, "Non-numeric node color", self.engine.revision, [], [])
            if not all(math.isfinite(x) for x in rgb):
                return OpResult(False, "set_node_props", object_id, "Node color must be finite", self.engine.revision, [], [])
            col_tuple = (max(0.0, min(1.0, rgb[0])), max(0.0, min(1.0, rgb[1])), max(0.0, min(1.0, rgb[2])))

        enum_change: tuple[str, str] | None = None
        if "enum_prop" in params and isinstance(params["enum_prop"], dict):
            ep_id = str(params["enum_prop"].get("identifier", ""))
            ep_val = str(params["enum_prop"].get("value", ""))
            node_chk = nt.nodes[node_name]
            prop_rna = node_chk.bl_rna.properties.get(ep_id) if ep_id else None
            if prop_rna is None or prop_rna.type != "ENUM" or prop_rna.is_readonly:
                return OpResult(False, "set_node_props", object_id, f"Unknown enum property '{ep_id}'", self.engine.revision, [], [])
            valid_ids = {it.identifier for it in prop_rna.enum_items}
            if ep_val not in valid_ids:
                return OpResult(False, "set_node_props", object_id, f"Invalid enum value '{ep_val}' for '{ep_id}'", self.engine.revision, [], [])
            enum_change = (ep_id, ep_val)

        node = nt.nodes[node_name]
        self.engine._push_undo()
        if "label" in params:
            node.label = str(params["label"])[:64]
        if "use_custom_color" in params:
            node.use_custom_color = bool(params["use_custom_color"])
        if col_tuple is not None:
            node.color = col_tuple
        if "mute" in params:
            node.mute = bool(params["mute"])
        if "hide" in params:
            node.hide = bool(params["hide"])
        if enum_change is not None:
            setattr(node, enum_change[0], enum_change[1])

        self.engine.revision += 1
        dirty = [obj.name] if obj is not None and obj.type in ("MESH", "CURVE") else []
        return OpResult(
            True,
            "set_node_props",
            obj.name if obj else "",
            f"Updated properties on node '{node.name}'",
            self.engine.revision,
            dirty,
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_node_mute(self, object_id: str, params: dict[str, Any]) -> Any:
        """Toggle mute/bypass (M) on target or last non-IO node in active node tree."""
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        node_name = str(params.get("node_name", ""))
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=True)
        if nt is None:
            return OpResult(False, "node_mute", object_id, "No active node tree", self.engine.revision, [], [])
        target = nt.nodes.get(node_name) if node_name else None
        if target is None:
            candidates = [n for n in nt.nodes if n.bl_idname not in ("NodeGroupInput", "NodeGroupOutput", "ShaderNodeOutputMaterial")]
            target = candidates[-1] if candidates else (nt.nodes[-1] if len(nt.nodes) > 0 else None)
        if target is None:
            return OpResult(False, "node_mute", object_id, "No node available to mute", self.engine.revision, [], [])
        target.mute = not bool(target.mute)
        self.engine.revision += 1
        dirty = [obj.name] if obj is not None and obj.type in ("MESH", "CURVE") else []
        return OpResult(
            True,
            "node_mute",
            obj.name if obj else "",
            f"{'Muted' if target.mute else 'Unmuted'} node '{target.name}'",
            self.engine.revision,
            dirty,
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_node_reroute(self, object_id: str, params: dict[str, Any]) -> Any:
        """Spawn a clean Reroute node in the active node tree."""
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=True)
        if nt is None:
            return OpResult(False, "node_reroute", object_id, "No active node tree", self.engine.revision, [], [])
        try:
            rx = float(params.get("x", 0.0))
            ry = float(params.get("y", 120.0))
        except (TypeError, ValueError, OverflowError):
            return OpResult(False, "node_reroute", object_id, "Invalid reroute coordinates", self.engine.revision, [], [])
        if not (math.isfinite(rx) and math.isfinite(ry)):
            return OpResult(False, "node_reroute", object_id, "Non-finite reroute coordinates", self.engine.revision, [], [])
        n = nt.nodes.new(type="NodeReroute")
        n.location = (rx, ry)
        self.engine.revision += 1
        return OpResult(
            True,
            "node_reroute",
            obj.name if obj else "",
            f"Added Reroute node '{n.name}'",
            self.engine.revision,
            [],
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_node_frame(self, object_id: str, params: dict[str, Any]) -> Any:
        """Spawn a NodeFrame (Ctrl+J) to organize nodes visually."""
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=True)
        if nt is None:
            return OpResult(False, "node_frame", object_id, "No active node tree", self.engine.revision, [], [])
        frame = nt.nodes.new(type="NodeFrame")
        frame.label = str(params.get("label", "Spatial Frame"))
        frame.use_custom_color = True
        frame.color = (0.14, 0.24, 0.36)
        self.engine.revision += 1
        return OpResult(
            True,
            "node_frame",
            obj.name if obj else "",
            f"Added Node Frame '{frame.label}'",
            self.engine.revision,
            [],
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )

    def op_node_group(self, object_id: str, params: dict[str, Any]) -> Any:
        """Create a reusable Node Group (Ctrl+G) inside the active node tree."""
        from mesh_ops import OpResult

        kind = str(params.get("tree_kind", "GEOMETRY")).upper()
        obj, nt, _ = self._resolve_node_tree(object_id, kind, create_if_missing=True)
        if nt is None:
            return OpResult(False, "node_group", object_id, "No active node tree", self.engine.revision, [], [])
        if kind == "GEOMETRY":
            tree_type, node_type = "GeometryNodeTree", "GeometryNodeGroup"
        elif kind == "COMPOSITOR":
            tree_type, node_type = "CompositorNodeTree", "CompositorNodeGroup"
        else:
            tree_type, node_type = "ShaderNodeTree", "ShaderNodeGroup"
        grp_tree = bpy.data.node_groups.new(name=str(params.get("name", "SpatialGroup")), type=tree_type)
        grp_tree.nodes.new("NodeGroupInput").location = (-200, 0)
        grp_tree.nodes.new("NodeGroupOutput").location = (200, 0)
        gnode = nt.nodes.new(type=node_type)
        gnode.node_tree = grp_tree
        gnode.location = (0.0, -140.0)
        self.engine.revision += 1
        return OpResult(
            True,
            "node_group",
            obj.name if obj else "",
            f"Created Node Group '{grp_tree.name}'",
            self.engine.revision,
            [],
            [],
            extra_events=[self.serialize_node_tree(obj.name if obj else "", kind, nt, packed=False)],
        )
