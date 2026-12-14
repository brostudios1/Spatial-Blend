"""
SpatialBlend Batch 7 - Mesh Extra Operations Handler
Blender 5.3 Python API - Strictly typed, headless-safe operations
"""

import bpy
import bmesh
import random
import math
from typing import Dict, List, Set, Tuple, Any, Optional
from mathutils import Vector, Matrix
from mesh_ops import OpResult


class MeshExtraOpsHandler:
    """Handler for extended mesh operations in SpatialBlend Batch 7"""
    
    def __init__(self, engine):
        self.engine = engine
    
    # --------------------------------------------------------------------
    # Selection Operations
    # --------------------------------------------------------------------
    
    def op_mesh_select_ext(self, object_id: str, params: Dict) -> OpResult:
        """Extended mesh selection operations"""
        action = params.get("action", "")
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'MESH':
            return OpResult(ok=False, error=f"Invalid mesh object: {object_id}")
        
        # Get current selection from store
        selection = self.engine._selection_store.get(object_id, {})
        verts_sel = selection.get("verts", set())
        edges_sel = selection.get("edges", set())
        faces_sel = selection.get("faces", set())
        
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        
        # Helper to convert bm elements to indices
        def elem_to_idx(elem):
            return elem.index
        
        try:
            if action == "more":
                # Grow selection
                new_verts = set(verts_sel)
                new_edges = set(edges_sel)
                new_faces = set(faces_sel)
                
                # Grow from vertices
                for v_idx in verts_sel:
                    if v_idx < len(bm.verts):
                        vert = bm.verts[v_idx]
                        for edge in vert.link_edges:
                            new_edges.add(edge.index)
                        for face in vert.link_faces:
                            new_faces.add(face.index)
                
                # Grow from edges
                for e_idx in edges_sel:
                    if e_idx < len(bm.edges):
                        edge = bm.edges[e_idx]
                        new_verts.update(v.index for v in edge.verts)
                        for face in edge.link_faces:
                            new_faces.add(face.index)
                
                # Grow from faces
                for f_idx in faces_sel:
                    if f_idx < len(bm.faces):
                        face = bm.faces[f_idx]
                        new_verts.update(v.index for v in face.verts)
                        new_edges.update(e.index for e in face.edges)
                
                verts_sel = new_verts
                edges_sel = new_edges
                faces_sel = new_faces
                
            elif action == "less":
                # Shrink selection
                new_verts = set()
                new_edges = set()
                new_faces = set()
                
                # Keep only elements whose neighbors are also selected
                for v_idx in verts_sel:
                    if v_idx < len(bm.verts):
                        vert = bm.verts[v_idx]
                        if all(e.index in edges_sel for e in vert.link_edges):
                            new_verts.add(v_idx)
                
                for e_idx in edges_sel:
                    if e_idx < len(bm.edges):
                        edge = bm.edges[e_idx]
                        if all(v.index in verts_sel for v in edge.verts):
                            new_edges.add(e_idx)
                
                for f_idx in faces_sel:
                    if f_idx < len(bm.faces):
                        face = bm.faces[f_idx]
                        if all(v.index in verts_sel for v in face.verts):
                            new_faces.add(f_idx)
                
                verts_sel = new_verts
                edges_sel = new_edges
                faces_sel = new_faces
                
            elif action == "checker":
                # Checker pattern selection
                if faces_sel:
                    new_faces = set()
                    for i, f_idx in enumerate(sorted(faces_sel)):
                        if i % 2 == 0:
                            new_faces.add(f_idx)
                    faces_sel = new_faces
                    # Update verts/edges from faces
                    verts_sel.clear()
                    edges_sel.clear()
                    for f_idx in faces_sel:
                        if f_idx < len(bm.faces):
                            face = bm.faces[f_idx]
                            verts_sel.update(v.index for v in face.verts)
                            edges_sel.update(e.index for e in face.edges)
                
            elif action == "similar":
                # Select similar by trait
                trait = params.get("trait", "normal")
                threshold = params.get("threshold", 0.5)
                
                if faces_sel and trait == "normal":
                    # Get average normal of selected faces
                    avg_normal = Vector((0, 0, 0))
                    count = 0
                    for f_idx in faces_sel:
                        if f_idx < len(bm.faces):
                            face = bm.faces[f_idx]
                            avg_normal += face.normal
                            count += 1
                    if count > 0:
                        avg_normal.normalize()
                        
                        # Select faces with similar normal
                        new_faces = set()
                        for face in bm.faces:
                            if face.normal.dot(avg_normal) > 1.0 - threshold:
                                new_faces.add(face.index)
                        faces_sel = new_faces
                        # Update verts/edges
                        verts_sel.clear()
                        edges_sel.clear()
                        for f_idx in faces_sel:
                            face = bm.faces[f_idx]
                            verts_sel.update(v.index for v in face.verts)
                            edges_sel.update(e.index for e in face.edges)
                
            elif action == "sharp_edges":
                # Select sharp edges
                angle = params.get("angle", 30.0)
                sharp_edges = []
                for edge in bm.edges:
                    if edge.calc_face_angle() > math.radians(angle):
                        sharp_edges.append(edge.index)
                edges_sel = set(sharp_edges)
                # Update verts from edges
                verts_sel.clear()
                for e_idx in edges_sel:
                    edge = bm.edges[e_idx]
                    verts_sel.update(v.index for v in edge.verts)
                faces_sel.clear()
                
            elif action == "mirror":
                # Mirror selection across axis
                axis = params.get("axis", "x")
                new_verts = set(verts_sel)
                
                for v_idx in list(verts_sel):
                    if v_idx < len(bm.verts):
                        vert = bm.verts[v_idx]
                        # Find mirror vertex
                        mirror_co = Vector(vert.co)
                        if axis == 'x':
                            mirror_co.x = -mirror_co.x
                        elif axis == 'y':
                            mirror_co.y = -mirror_co.y
                        else:  # z
                            mirror_co.z = -mirror_co.z
                        
                        # Find closest vertex to mirror position
                        closest_dist = float('inf')
                        closest_idx = -1
                        for v in bm.verts:
                            if v.index not in verts_sel:
                                dist = (v.co - mirror_co).length
                                if dist < closest_dist:
                                    closest_dist = dist
                                    closest_idx = v.index
                        
                        if closest_idx != -1 and closest_dist < 0.001:
                            new_verts.add(closest_idx)
                
                verts_sel = new_verts
                # Update edges/faces from verts
                edges_sel.clear()
                faces_sel.clear()
                for v_idx in verts_sel:
                    if v_idx < len(bm.verts):
                        vert = bm.verts[v_idx]
                        edges_sel.update(e.index for e in vert.link_edges)
                        faces_sel.update(f.index for f in vert.link_faces)
                
            elif action == "random":
                # Random selection
                probability = params.get("probability", 0.5)
                element_type = params.get("element_type", "faces")
                
                if element_type == "verts":
                    verts_sel = {v.index for v in bm.verts if random.random() < probability}
                    edges_sel.clear()
                    faces_sel.clear()
                elif element_type == "edges":
                    edges_sel = {e.index for e in bm.edges if random.random() < probability}
                    verts_sel.clear()
                    faces_sel.clear()
                else:  # faces
                    faces_sel = {f.index for f in bm.faces if random.random() < probability}
                    verts_sel.clear()
                    edges_sel.clear()
                
            elif action == "boundary_loops":
                # Select boundary edges
                boundary_edges = []
                for edge in bm.edges:
                    if len(edge.link_faces) < 2:
                        boundary_edges.append(edge.index)
                edges_sel = set(boundary_edges)
                verts_sel.clear()
                for e_idx in edges_sel:
                    edge = bm.edges[e_idx]
                    verts_sel.update(v.index for v in edge.verts)
                faces_sel.clear()
            
            # Update selection store
            self.engine._selection_store[object_id] = {
                "verts": verts_sel,
                "edges": edges_sel,
                "faces": faces_sel
            }
            
            # Apply selection to bmesh
            for vert in bm.verts:
                vert.select = vert.index in verts_sel
            for edge in bm.edges:
                edge.select = edge.index in edges_sel
            for face in bm.faces:
                face.select = face.index in faces_sel
            
            bm.to_mesh(obj.data)
            
            return OpResult(
                success=True,
                topology_objects=[object_id]
            )
            
        except Exception as e:
            return OpResult(ok=False, error=str(e))
        finally:
            bm.free()
    
    # --------------------------------------------------------------------
    # Edit Operations
    # --------------------------------------------------------------------
    
    def op_mesh_edit_ext(self, object_id: str, params: Dict) -> OpResult:
        """Extended mesh edit operations"""
        action = params.get("action", "")
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'MESH':
            return OpResult(ok=False, error=f"Invalid mesh object: {object_id}")
        
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        
        try:
            if action == "clean_up":
                # Remove duplicate/loose geometry
                bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0001)
                loose_geom = [v for v in bm.verts if not v.link_edges]
                bmesh.ops.delete(bm, geom=loose_geom, context='VERTS')
                
            elif action == "convex_hull":
                # Create convex hull from selected vertices
                selected_verts = [v for v in bm.verts if v.select]
                if selected_verts:
                    hull = bmesh.ops.convex_hull(bm, input=selected_verts)
                    # Remove original selected verts inside hull
                    if 'geom_unused' in hull:
                        bmesh.ops.delete(bm, geom=hull['geom_unused'], context='VERTS')
                
            elif action == "symmetrize":
                # Symmetrize mesh
                direction = params.get("direction", "negative_x")
                threshold = params.get("threshold", 0.0001)
                
                bmesh.ops.symmetrize(
                    bm,
                    input=bm.verts[:] + bm.edges[:] + bm.faces[:],
                    direction=direction,
                    threshold=threshold
                )
                
            elif action == "normals":
                # Recalculate normals
                op = params.get("op", "recalc")
                if op == "recalc":
                    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                elif op == "flip":
                    for face in bm.faces:
                        face.normal_flip()
                
            elif action == "grid_fill":
                # Grid fill selected edges
                selected_edges = [e for e in bm.edges if e.select]
                if len(selected_edges) >= 4:
                    bmesh.ops.grid_fill(bm, edges=selected_edges, use_interp_simple=True)
                
            elif action == "beautify_faces":
                # Beautify faces
                selected_faces = [f for f in bm.faces if f.select]
                if selected_faces:
                    bmesh.ops.beautify_fill(bm, faces=selected_faces, edges=[])
                
            elif action == "poke_faces":
                # Poke selected faces
                selected_faces = [f for f in bm.faces if f.select]
                offset = params.get("offset", 0.0)
                if selected_faces:
                    bmesh.ops.poke(bm, faces=selected_faces, offset=offset, center_mode='MEAN_WEIGHTED')
                
            elif action == "triangulate":
                # Triangulate selected faces
                selected_faces = [f for f in bm.faces if f.select] or bm.faces[:]
                quad_method = params.get("quad_method", "BEAUTY")
                ngon_method = params.get("ngon_method", "BEAUTY")
                bmesh.ops.triangulate(bm, faces=selected_faces, quad_method=quad_method, ngon_method=ngon_method)
                
            elif action == "tris_to_quads":
                # Convert triangles to quads
                selected_faces = [f for f in bm.faces if f.select]
                if selected_faces:
                    bmesh.ops.join_triangles(
                        bm,
                        faces=selected_faces,
                        angle_face_threshold=math.radians(30.0),
                        angle_shape_threshold=math.radians(30.0)
                    )
                
            elif action == "solidify_faces":
                # Solidify selected faces
                thickness = params.get("thickness", 0.1)
                selected_faces = [f for f in bm.faces if f.select]
                if selected_faces:
                    # Create solid geometry
                    extruded = bmesh.ops.extrude_face_region(bm, geom=selected_faces)
                    if extruded and 'geom' in extruded:
                        verts = [e for e in extruded['geom'] if isinstance(e, bmesh.types.BMVert)]
                        move_vec = Vector((0, 0, thickness))
                        bmesh.ops.translate(bm, vec=move_vec, verts=verts)
                
            elif action == "wireframe_faces":
                # Create wireframe from faces
                thickness = params.get("thickness", 0.01)
                selected_faces = [f for f in bm.faces if f.select] or bm.faces[:]
                if selected_faces:
                    bmesh.ops.wireframe(
                        bm,
                        faces=selected_faces,
                        thickness=thickness,
                        offset=0.0,
                        replace_faces=True
                    )
                
            elif action == "randomize_verts":
                # Randomize vertex positions
                amount = params.get("amount", 0.1)
                selected_verts = [v for v in bm.verts if v.select] or bm.verts[:]
                for vert in selected_verts:
                    vert.co += Vector((
                        random.uniform(-amount, amount),
                        random.uniform(-amount, amount),
                        random.uniform(-amount, amount)
                    ))
                
            elif action == "subdivide_edge_ring":
                # Subdivide edge rings
                selected_edges = [e for e in bm.edges if e.select]
                cuts = params.get("cuts", 1)
                if selected_edges:
                    bmesh.ops.subdivide_edges(bm, edges=selected_edges, cuts=cuts)
                
            elif action == "unsubdivide":
                # Unsubdivide (simplify)
                iterations = params.get("iterations", 1)
                for _ in range(iterations):
                    bmesh.ops.unsubdivide(bm, verts=bm.verts[:], iterations=1)
                
            elif action == "vertex_crease":
                # Set vertex crease
                value = params.get("value", 1.0)
                selected_verts = [v for v in bm.verts if v.select]
                for vert in selected_verts:
                    for edge in vert.link_edges:
                        edge.crease = value
                
            bm.to_mesh(obj.data)
            return OpResult(ok=True, topology_objects=[object_id])
            
        except Exception as e:
            return OpResult(ok=False, error=str(e))
        finally:
            bm.free()
    
    # --------------------------------------------------------------------
    # Data Layers Operations
    # --------------------------------------------------------------------
    
    def op_mesh_data_layers(self, object_id: str, params: Dict) -> OpResult:
        """Manage mesh data layers (UV maps, color attributes, attributes)"""
        action = params.get("action", "")
        layer_type = params.get("layer_type", "")
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'MESH':
            return OpResult(ok=False, error=f"Invalid mesh object: {object_id}")
        
        mesh = obj.data
        
        try:
            if layer_type == "uv_maps":
                if action == "add":
                    name = params.get("name", "UVMap")
                    mesh.uv_layers.new(name=name)
                    
                elif action == "remove":
                    name = params.get("name", "")
                    if name in mesh.uv_layers:
                        mesh.uv_layers.remove(mesh.uv_layers[name])
                    
                elif action == "set_active":
                    name = params.get("name", "")
                    if name in mesh.uv_layers:
                        mesh.uv_layers.active = mesh.uv_layers[name]
                    
                elif action == "list":
                    uv_names = [uv.name for uv in mesh.uv_layers]
                    return OpResult(ok=True, data={"uv_maps": uv_names})
            
            elif layer_type == "color_attributes":
                if action == "add":
                    name = params.get("name", "Color")
                    domain = params.get("domain", "CORNER")
                    data_type = params.get("data_type", "FLOAT_COLOR")
                    mesh.color_attributes.new(name=name, domain=domain, type=data_type)
                    
                elif action == "remove":
                    name = params.get("name", "")
                    if name in mesh.color_attributes:
                        mesh.color_attributes.remove(mesh.color_attributes[name])
                    
                elif action == "set_active":
                    name = params.get("name", "")
                    if name in mesh.color_attributes:
                        mesh.color_attributes.active_color = mesh.color_attributes[name]
                    
                elif action == "list":
                    colors = []
                    for attr in mesh.color_attributes:
                        colors.append({
                            "name": attr.name,
                            "domain": attr.domain,
                            "data_type": attr.data_type
                        })
                    return OpResult(ok=True, data={"color_attributes": colors})
            
            elif layer_type == "attributes":
                if action == "list":
                    attrs = []
                    for attr in mesh.attributes:
                        attrs.append({
                            "name": attr.name,
                            "domain": attr.domain,
                            "data_type": attr.data_type
                        })
                    return OpResult(ok=True, data={"attributes": attrs})
                    
                elif action == "add":
                    name = params.get("name", "Attribute")
                    domain = params.get("domain", "POINT")
                    data_type = params.get("data_type", "FLOAT")
                    mesh.attributes.new(name=name, domain=domain, type=data_type)
                    
                elif action == "remove":
                    name = params.get("name", "")
                    if name in mesh.attributes:
                        mesh.attributes.remove(mesh.attributes[name])
            
            return OpResult(ok=True, topology_objects=[object_id])
            
        except Exception as e:
            return OpResult(ok=False, error=str(e))
    
    # --------------------------------------------------------------------
    # UV Operations
    # --------------------------------------------------------------------
    
    def op_uv_ext(self, object_id: str, params: Dict) -> OpResult:
        """Extended UV operations"""
        action = params.get("action", "")
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'MESH':
            return OpResult(ok=False, error=f"Invalid mesh object: {object_id}")
        
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        
        # Get active UV layer
        uv_layer = bm.loops.layers.uv.active
        if not uv_layer:
            bm.free()
            return OpResult(ok=False, error="No active UV layer")
        
        try:
            if action == "reset_uvs":
                # Reset UVs to default
                for face in bm.faces:
                    for loop in face.loops:
                        loop[uv_layer].uv = Vector((0, 0))
                
            elif action == "average_islands_scale":
                # Average scale of UV islands
                # Simple implementation: scale all UVs uniformly
                scale = params.get("scale", 1.0)
                for face in bm.faces:
                    for loop in face.loops:
                        uv = loop[uv_layer].uv
                        loop[uv_layer].uv = uv * scale
                
            elif action == "follow_active_quads":
                # Align UVs to active quad
                active_face = None
                for face in bm.faces:
                    if face.select and len(face.verts) == 4:
                        active_face = face
                        break
                
                if active_face:
                    # Get UVs from active face
                    active_uvs = [loop[uv_layer].uv.copy() for loop in active_face.loops]
                    
                    # Apply to other selected quads
                    for face in bm.faces:
                        if face.select and face != active_face and len(face.verts) == 4:
                            for i, loop in enumerate(face.loops):
                                if i < len(active_uvs):
                                    loop[uv_layer].uv = active_uvs[i].copy()
                
            elif action == "udim_add_tile":
                # Add UDIM tile offset
                tile_x = params.get("tile_x", 0)
                tile_y = params.get("tile_y", 0)
                for face in bm.faces:
                    for loop in face.loops:
                        uv = loop[uv_layer].uv
                        loop[uv_layer].uv = Vector((uv.x + tile_x, uv.y + tile_y))
                
            elif action == "udim_remove_tile":
                # Remove UDIM tile offset (wrap to 0-1)
                for face in bm.faces:
                    for loop in face.loops:
                        uv = loop[uv_layer].uv
                        loop[uv_layer].uv = Vector((uv.x % 1.0, uv.y % 1.0))
            
            bm.to_mesh(obj.data)
            return OpResult(ok=True, topology_objects=[object_id])
            
        except Exception as e:
            return OpResult(ok=False, error=str(e))
        finally:
            bm.free()
