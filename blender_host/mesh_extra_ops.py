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
            return OpResult(False, "mesh_select_ext", object_id, f"Invalid mesh object: {object_id}", self.engine.revision, [], [])
        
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
                    if len(edge.link_faces) == 2 and edge.calc_face_angle(0.0) > math.radians(angle):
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

            elif action == "select_non_manifold":
                edges_sel = {e.index for e in bm.edges if len(e.link_faces) != 2}
                verts_sel = set()
                for e_idx in edges_sel:
                    verts_sel.update(v.index for v in bm.edges[e_idx].verts)
                faces_sel.clear()

            elif action == "select_loose":
                verts_sel = {v.index for v in bm.verts if not v.link_faces}
                edges_sel = {e.index for e in bm.edges if not e.link_faces}
                faces_sel.clear()

            elif action == "select_random":
                ratio = float(params.get("ratio", 0.5))
                etype = str(params.get("element_type", "faces")).lower()
                verts_sel.clear(); edges_sel.clear(); faces_sel.clear()
                if etype == "verts":
                    verts_sel = {v.index for v in bm.verts if random.random() < ratio}
                elif etype == "edges":
                    edges_sel = {e.index for e in bm.edges if random.random() < ratio}
                else:
                    faces_sel = {f.index for f in bm.faces if random.random() < ratio}

            elif action == "select_checker":
                nth = max(1, int(params.get("nth", 2)))
                skip = max(0, int(params.get("skip", 0)))
                etype = str(params.get("element_type", "faces")).lower()
                verts_sel.clear(); edges_sel.clear(); faces_sel.clear()
                if etype == "verts":
                    verts_sel = {v.index for v in bm.verts if (v.index + skip) % nth == 0}
                elif etype == "edges":
                    edges_sel = {e.index for e in bm.edges if (e.index + skip) % nth == 0}
                else:
                    faces_sel = {f.index for f in bm.faces if (f.index + skip) % nth == 0}

            elif action == "select_mirror":
                axis_idx = {"x": 0, "y": 1, "z": 2}.get(str(params.get("axis", "x")).lower(), 0)
                cell = 1e-3
                buckets: Dict[Tuple[int, int, int], int] = {}
                for v in bm.verts:
                    key = (int(round(v.co.x / cell)), int(round(v.co.y / cell)), int(round(v.co.z / cell)))
                    buckets.setdefault(key, v.index)
                mirrored = set(verts_sel) if bool(params.get("extend", True)) else set()
                for vi in list(verts_sel):
                    if 0 <= vi < len(bm.verts):
                        co = bm.verts[vi].co.copy()
                        co[axis_idx] = -co[axis_idx]
                        hit = buckets.get((int(round(co.x / cell)), int(round(co.y / cell)), int(round(co.z / cell))))
                        if hit is not None:
                            mirrored.add(hit)
                verts_sel = mirrored

            elif action == "select_shortest_path":
                start_idx = int(params.get("start", 0))
                end_idx = int(params.get("end", min(1, len(bm.verts) - 1)))
                if 0 <= start_idx < len(bm.verts) and 0 <= end_idx < len(bm.verts):
                    from collections import deque
                    prev: Dict[int, Optional[int]] = {start_idx: None}
                    q = deque([start_idx])
                    while q:
                        cur = q.popleft()
                        if cur == end_idx:
                            break
                        for e in bm.verts[cur].link_edges:
                            for nv in e.verts:
                                if nv.index not in prev:
                                    prev[nv.index] = cur
                                    q.append(nv.index)
                    if end_idx in prev:
                        verts_sel.clear(); edges_sel.clear(); faces_sel.clear()
                        node: Optional[int] = end_idx
                        while node is not None:
                            verts_sel.add(node)
                            nxt = prev.get(node)
                            if nxt is not None:
                                for e in bm.verts[node].link_edges:
                                    if nxt in (v.index for v in e.verts):
                                        edges_sel.add(e.index)
                                        break
                            node = nxt
            else:
                return OpResult(False, "mesh_select_ext", object_id, f"Unknown selection action: '{action}'", self.engine.revision, [], [])
            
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
            self.engine.revision += 1
            return OpResult(True, "mesh_select_ext", obj.name, f"Applied selection '{action}'", self.engine.revision, [obj.name], [], topology_objects=[obj.name])

        except Exception as e:
            return OpResult(False, "mesh_select_ext", object_id, str(e), self.engine.revision, [], [], error=str(e))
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
            return OpResult(False, "mesh_edit_ext", object_id, f"Invalid mesh object: {object_id}", self.engine.revision, [], [])
        
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        bm.verts.index_update()
        bm.edges.index_update()
        bm.faces.index_update()

        sel_key = obj.name if obj.name in self.engine._selection_store else (object_id if object_id in self.engine._selection_store else None)
        if sel_key is not None:
            sel_store = self.engine._selection_store[sel_key] or {}
            store_v = {int(i) for i in sel_store.get("verts", ()) if 0 <= int(i) < len(bm.verts)}
            store_e = {int(i) for i in sel_store.get("edges", ()) if 0 <= int(i) < len(bm.edges)}
            store_f = {int(i) for i in sel_store.get("faces", ()) if 0 <= int(i) < len(bm.faces)}
            for v in bm.verts:
                v.select = False
            for e in bm.edges:
                e.select = False
            for f in bm.faces:
                f.select = False
            for fi in store_f:
                f = bm.faces[fi]
                f.select = True
                for e in f.edges:
                    e.select = True
                for v in f.verts:
                    v.select = True
            for ei in store_e:
                e = bm.edges[ei]
                e.select = True
                for v in e.verts:
                    v.select = True
            for vi in store_v:
                bm.verts[vi].select = True
        bm.select_flush(True)

        def _no_sel() -> OpResult:
            return OpResult(False, "mesh_edit_ext", obj.name, f"No geometry selected for '{action}'", self.engine.revision, [], [])
        
        try:
            if action == "clean_up":
                # Remove duplicate/loose geometry
                bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0001)
                loose_geom = [v for v in bm.verts if not v.link_edges]
                bmesh.ops.delete(bm, geom=loose_geom, context='VERTS')
                
            elif action == "convex_hull":
                selected_verts = [v for v in bm.verts if v.select]
                if not selected_verts:
                    return _no_sel()
                hull = bmesh.ops.convex_hull(bm, input=selected_verts)
                if 'geom_unused' in hull:
                    bmesh.ops.delete(bm, geom=hull['geom_unused'], context='VERTS')
                
            elif action == "symmetrize":
                # Symmetrize mesh (Blender 5.3 bmesh.ops.symmetrize uses '-X','-Y','-Z','X','Y','Z' and dist=)
                dir_map = {
                    "negative_x": "-X", "-x": "-X", "neg_x": "-X",
                    "positive_x": "X", "+x": "X", "pos_x": "X", "x": "X",
                    "negative_y": "-Y", "-y": "-Y", "neg_y": "-Y",
                    "positive_y": "Y", "+y": "Y", "pos_y": "Y", "y": "Y",
                    "negative_z": "-Z", "-z": "-Z", "neg_z": "-Z",
                    "positive_z": "Z", "+z": "Z", "pos_z": "Z", "z": "Z",
                }
                raw_dir = str(params.get("direction", "negative_x")).strip().lower()
                bm_dir = dir_map.get(raw_dir, "-X")
                threshold = float(params.get("threshold", params.get("dist", 0.0001)))

                bmesh.ops.symmetrize(
                    bm,
                    input=bm.verts[:] + bm.edges[:] + bm.faces[:],
                    direction=bm_dir,
                    dist=threshold,
                )
                
            elif action == "normals":
                # Recalculate normals
                op = str(params.get("op") or params.get("sub") or "recalc")
                if op in ("recalc", "recalc_outside"):
                    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
                elif op == "flip":
                    for face in bm.faces:
                        face.normal_flip()
                else:
                    return OpResult(False, "mesh_edit_ext", obj.name, f"Unknown normals op: '{op}'", self.engine.revision, [], [])
                
            elif action == "grid_fill":
                selected_edges = [e for e in bm.edges if e.select]
                if len(selected_edges) < 4:
                    return _no_sel()
                bmesh.ops.grid_fill(bm, edges=selected_edges, use_interp_simple=True)
                
            elif action == "beautify_faces":
                selected_faces = [f for f in bm.faces if f.select]
                if not selected_faces:
                    return _no_sel()
                bmesh.ops.beautify_fill(bm, faces=selected_faces, edges=[])
                
            elif action == "poke_faces":
                selected_faces = [f for f in bm.faces if f.select]
                if not selected_faces:
                    return _no_sel()
                offset = params.get("offset", 0.0)
                bmesh.ops.poke(bm, faces=selected_faces, offset=offset, center_mode='MEAN_WEIGHTED')
                
            elif action == "triangulate":
                selected_faces = [f for f in bm.faces if f.select]
                if not selected_faces:
                    return _no_sel()
                quad_method = params.get("quad_method", "BEAUTY")
                ngon_method = params.get("ngon_method", "BEAUTY")
                bmesh.ops.triangulate(bm, faces=selected_faces, quad_method=quad_method, ngon_method=ngon_method)
                
            elif action == "tris_to_quads":
                selected_faces = [f for f in bm.faces if f.select]
                if not selected_faces:
                    return _no_sel()
                bmesh.ops.join_triangles(
                    bm,
                    faces=selected_faces,
                    angle_face_threshold=math.radians(30.0),
                    angle_shape_threshold=math.radians(30.0)
                )
                
            elif action == "solidify_faces":
                thickness = params.get("thickness", 0.1)
                selected_faces = [f for f in bm.faces if f.select]
                if not selected_faces:
                    return _no_sel()
                extruded = bmesh.ops.extrude_face_region(bm, geom=selected_faces)
                if extruded and 'geom' in extruded:
                    verts = [e for e in extruded['geom'] if isinstance(e, bmesh.types.BMVert)]
                    move_vec = Vector((0, 0, thickness))
                    bmesh.ops.translate(bm, vec=move_vec, verts=verts)
                
            elif action == "wireframe_faces":
                thickness = params.get("thickness", 0.01)
                selected_faces = [f for f in bm.faces if f.select]
                if not selected_faces:
                    return _no_sel()
                bmesh.ops.wireframe(
                    bm,
                    faces=selected_faces,
                    thickness=float(thickness),
                    offset=float(params.get("offset", 0.0)),
                    use_replace=bool(params.get("use_replace", params.get("replace_faces", True))),
                )
                
            elif action == "randomize_verts":
                amount = params.get("amount", 0.1)
                selected_verts = [v for v in bm.verts if v.select]
                if not selected_verts:
                    return _no_sel()
                for vert in selected_verts:
                    vert.co += Vector((
                        random.uniform(-amount, amount),
                        random.uniform(-amount, amount),
                        random.uniform(-amount, amount)
                    ))
                
            elif action == "subdivide_edge_ring":
                selected_edges = [e for e in bm.edges if e.select]
                if not selected_edges:
                    return _no_sel()
                cuts = params.get("cuts", 1)
                bmesh.ops.subdivide_edges(bm, edges=selected_edges, cuts=cuts)
                
            elif action == "unsubdivide":
                # Unsubdivide (simplify)
                iterations = params.get("iterations", 1)
                for _ in range(iterations):
                    bmesh.ops.unsubdivide(bm, verts=bm.verts[:], iterations=1)
                
            elif action in ("vertex_crease", "edge_crease", "crease"):
                value = float(params.get("value", 1.0))
                vlayer = bm.verts.layers.float.get("crease_vert") or bm.verts.layers.float.new("crease_vert")
                elayer = bm.edges.layers.float.get("crease_edge") or bm.edges.layers.float.new("crease_edge")
                selected_verts = [v for v in bm.verts if v.select]
                selected_edges = [e for e in bm.edges if e.select]
                if not selected_verts and not selected_edges:
                    return _no_sel()
                for vert in selected_verts:
                    vert[vlayer] = value
                crease_edges = set(selected_edges)
                for vert in selected_verts:
                    crease_edges.update(vert.link_edges)
                for edge in crease_edges:
                    edge[elayer] = value

            elif action == "bevel_weight":
                val = float(params.get("value", 1.0))
                blayer = bm.edges.layers.float.get("bevel_weight_edge") or bm.edges.layers.float.new("bevel_weight_edge")
                sel_e = [e for e in bm.edges if e.select]
                if not sel_e:
                    return _no_sel()
                for edge in sel_e:
                    edge[blayer] = val

            elif action in ("mark_sharp", "clear_sharp"):
                smooth_val = (action == "clear_sharp")
                sel_e = [e for e in bm.edges if e.select]
                if not sel_e:
                    return _no_sel()
                for edge in sel_e:
                    edge.smooth = smooth_val

            elif action == "extrude_along_normals":
                offset = float(params.get("offset", 0.1))
                sel_f = [f for f in bm.faces if f.select]
                if not sel_f:
                    return _no_sel()
                res = bmesh.ops.extrude_face_region(bm, geom=sel_f)
                for g in res.get("geom", []):
                    if isinstance(g, bmesh.types.BMVert):
                        g.co += g.normal * offset

            elif action == "extrude_individual":
                offset = float(params.get("offset", 0.1))
                sel_f = [f for f in bm.faces if f.select]
                if not sel_f:
                    return _no_sel()
                for f in sel_f:
                    n = f.normal.copy()
                    res = bmesh.ops.extrude_face_region(bm, geom=[f])
                    for g in res.get("geom", []):
                        if isinstance(g, bmesh.types.BMVert):
                            g.co += n * offset

            elif action == "extrude_to_cursor":
                target = Vector(params.get("target", tuple(bpy.context.scene.cursor.location)))
                sel_f = [f for f in bm.faces if f.select]
                if not sel_f:
                    return _no_sel()
                res = bmesh.ops.extrude_face_region(bm, geom=sel_f)
                verts = [g for g in res.get("geom", []) if isinstance(g, bmesh.types.BMVert)]
                if verts:
                    c = sum((v.co for v in verts), Vector()) / len(verts)
                    delta = (obj.matrix_world.inverted_safe() @ target) - c
                    for v in verts:
                        v.co += delta

            elif action == "connect_vertex_path":
                sel_v = [v for v in bm.verts if v.select]
                if len(sel_v) < 2:
                    return _no_sel()
                bmesh.ops.connect_vert_pair(bm, verts=sel_v[:2])

            elif action == "hook_to_new_object":
                sel_v = [v for v in bm.verts if v.select]
                if not sel_v:
                    return _no_sel()
                sel_idx = [v.index for v in sel_v]
                empty = bpy.data.objects.new(f"{obj.name}_Hook", None)
                empty.location = obj.matrix_world @ (sum((v.co for v in sel_v), Vector()) / len(sel_v))
                bpy.context.scene.collection.objects.link(empty)
                vg = obj.vertex_groups.new(name="HookGroup")
                vg.add(sel_idx, 1.0, "REPLACE")
                mod = obj.modifiers.new(name="Hook", type="HOOK")
                mod.object = empty
                mod.vertex_group = vg.name

            elif action == "bisect":
                plane_co = Vector(params.get("plane_co", (0.0, 0.0, 0.0)))
                plane_no = Vector(params.get("plane_no", (0.0, 0.0, 1.0)))
                res = bmesh.ops.bisect_plane(
                    bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-5,
                    plane_co=plane_co, plane_no=plane_no,
                    clear_inner=bool(params.get("clear_inner", False)),
                    clear_outer=bool(params.get("clear_outer", False)),
                )
                if bool(params.get("use_fill", False)):
                    cut_e = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge)]
                    if cut_e:
                        bmesh.ops.holes_fill(bm, edges=cut_e)

            elif action in ("spin", "screw"):
                steps = max(1, int(params.get("steps", 8)))
                angle = float(params.get("angle", math.pi))
                cent = Vector(params.get("cent", (0.0, 0.0, 0.0)))
                axis = Vector(params.get("axis", (0.0, 0.0, 1.0)))
                dvec = axis.normalized() * float(params.get("screw_offset", 0.25 if action == "screw" else 0.0))
                sel_g = [g for g in (bm.verts[:] + bm.edges[:] + bm.faces[:]) if g.select]
                if not sel_g:
                    return _no_sel()
                bmesh.ops.spin(bm, geom=sel_g, cent=cent, axis=axis, dvec=dvec, angle=angle, steps=steps, use_merge=False)

            elif action == "shrink_fatten":
                offset = float(params.get("offset", 0.05))
                sel_v = [v for v in bm.verts if v.select]
                if not sel_v:
                    return _no_sel()
                for v in sel_v:
                    v.co += v.normal * offset

            elif action == "push_pull":
                dist = float(params.get("distance", 0.1))
                sel_v = [v for v in bm.verts if v.select]
                if not sel_v:
                    return _no_sel()
                c = sum((v.co for v in sel_v), Vector()) / len(sel_v)
                for v in sel_v:
                    d = v.co - c
                    if d.length > 1e-8:
                        v.co += d.normalized() * dist

            elif action == "shear":
                factor = float(params.get("factor", 0.25))
                axis = str(params.get("axis", "x")).lower()
                sel_v = [v for v in bm.verts if v.select]
                if not sel_v:
                    return _no_sel()
                for v in sel_v:
                    if axis == "x":
                        v.co.x += v.co.y * factor
                    elif axis == "y":
                        v.co.y += v.co.x * factor
                    else:
                        v.co.z += v.co.x * factor

            elif action == "to_sphere":
                factor = float(params.get("factor", 1.0))
                sel_v = [v for v in bm.verts if v.select]
                if not sel_v:
                    return _no_sel()
                c = sum((v.co for v in sel_v), Vector()) / len(sel_v)
                rad = max((v.co - c).length for v in sel_v)
                if rad > 1e-8:
                    for v in sel_v:
                        d = v.co - c
                        if d.length > 1e-8:
                            v.co = v.co.lerp(c + d.normalized() * rad, factor)

            elif action == "bend":
                angle = float(params.get("angle", math.pi * 0.5))
                sel_v = [v for v in bm.verts if v.select]
                if not sel_v:
                    return _no_sel()
                if abs(angle) > 1e-5:
                    xs = [v.co.x for v in sel_v]
                    span = max(xs) - min(xs)
                    if span > 1e-5:
                        rad = span / angle
                        x0 = (max(xs) + min(xs)) * 0.5
                        for v in sel_v:
                            theta = (v.co.x - x0) / rad
                            r_eff = rad - v.co.z
                            v.co.x = x0 + math.sin(theta) * r_eff
                            v.co.z = rad - math.cos(theta) * r_eff

            elif action in ("vertex_slide", "edge_slide"):
                factor = float(params.get("factor", 0.2))
                sel_v = [v for v in bm.verts if v.select]
                if not sel_v:
                    return _no_sel()
                for v in sel_v:
                    if v.link_edges:
                        other = v.link_edges[0].other_vert(v)
                        v.co = v.co.lerp(other.co, max(-1.0, min(1.0, factor)))

            elif action == "auto_merge_toggle":
                ts = bpy.context.scene.tool_settings
                ts.use_mesh_automerge = bool(params.get("enabled", not ts.use_mesh_automerge))

            else:
                return OpResult(False, "mesh_edit_ext", object_id, f"Unknown mesh edit action: '{action}'", self.engine.revision, [], [])

            bm.to_mesh(obj.data)
            self.engine.revision += 1
            return OpResult(True, "mesh_edit_ext", obj.name, f"Applied edit '{action}'", self.engine.revision, [obj.name], [], topology_objects=[obj.name])

        except Exception as e:
            return OpResult(False, "mesh_edit_ext", object_id, str(e), self.engine.revision, [], [], error=str(e))
        finally:
            bm.free()
    
    # --------------------------------------------------------------------
    # Data Layers Operations
    # --------------------------------------------------------------------
    
    def op_mesh_data_layers(self, object_id: str, params: Dict) -> OpResult:
        """Manage mesh data layers (UV maps, color attributes, attributes)"""
        action = params.get("action", "")
        layer_type = params.get("layer_type") or params.get("layer_kind") or ""
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'MESH':
            return OpResult(False, "mesh_data_layers", object_id, f"Invalid mesh object: {object_id}", self.engine.revision, [], [])
        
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
                    return OpResult(True, "mesh_data_layers", obj.name, "Listed UV maps", self.engine.revision, [], [], data={"uv_maps": uv_names})
                else:
                    return OpResult(False, "mesh_data_layers", obj.name, f"Unknown uv_maps action: '{action}'", self.engine.revision, [], [])
            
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
                    return OpResult(True, "mesh_data_layers", obj.name, "Listed color attributes", self.engine.revision, [], [], data={"color_attributes": colors})
                else:
                    return OpResult(False, "mesh_data_layers", obj.name, f"Unknown color_attributes action: '{action}'", self.engine.revision, [], [])
            
            elif layer_type == "attributes":
                if action == "list":
                    attrs = []
                    for attr in mesh.attributes:
                        attrs.append({
                            "name": attr.name,
                            "domain": attr.domain,
                            "data_type": attr.data_type
                        })
                    return OpResult(True, "mesh_data_layers", obj.name, "Listed attributes", self.engine.revision, [], [], data={"attributes": attrs})
                    
                elif action == "add":
                    name = params.get("name", "Attribute")
                    domain = params.get("domain", "POINT")
                    data_type = params.get("data_type", "FLOAT")
                    mesh.attributes.new(name=name, domain=domain, type=data_type)
                    
                elif action == "remove":
                    name = params.get("name", "")
                    if name in mesh.attributes:
                        mesh.attributes.remove(mesh.attributes[name])
                else:
                    return OpResult(False, "mesh_data_layers", obj.name, f"Unknown attributes action: '{action}'", self.engine.revision, [], [])
            else:
                return OpResult(False, "mesh_data_layers", obj.name, f"Unknown layer_type: '{layer_type}'", self.engine.revision, [], [])

            self.engine.revision += 1
            return OpResult(True, "mesh_data_layers", obj.name, f"Updated mesh data layer '{layer_type}'", self.engine.revision, [obj.name], [], topology_objects=[obj.name])

        except Exception as e:
            return OpResult(False, "mesh_data_layers", object_id, str(e), self.engine.revision, [], [], error=str(e))
    
    # --------------------------------------------------------------------
    # UV Operations
    # --------------------------------------------------------------------
    
    def op_uv_ext(self, object_id: str, params: Dict) -> OpResult:
        """Extended UV operations"""
        action = params.get("action", "")
        obj = bpy.data.objects.get(object_id)
        if not obj or obj.type != 'MESH':
            return OpResult(False, "uv_ext", object_id, f"Invalid mesh object: {object_id}", self.engine.revision, [], [])

        if action in ("udim_add_tile", "udim_remove_tile"):
            img_name = str(params.get("image_name", ""))
            img = bpy.data.images.get(img_name) if img_name else (bpy.data.images[0] if len(bpy.data.images) > 0 else None)
            tile_num = int(params.get("tile_number", 1002))
            if img is not None:
                try:
                    img.source = 'TILED'
                    if action == "udim_add_tile":
                        if not any(t.number == tile_num for t in img.tiles):
                            img.tiles.new(tile_number=tile_num)
                    else:
                        t_rem = next((t for t in img.tiles if t.number == tile_num), None)
                        if t_rem is not None:
                            img.tiles.remove(t_rem)
                    self.engine.revision += 1
                    return OpResult(True, "uv_ext", obj.name, f"{action} {tile_num} on '{img.name}'", self.engine.revision, [obj.name], [], data={"tiles": [t.number for t in img.tiles]})
                except Exception as exc:
                    return OpResult(False, "uv_ext", object_id, str(exc), self.engine.revision, [], [])
            return OpResult(False, "uv_ext", object_id, f"Image '{img_name}' not found for {action}", self.engine.revision, [], [])

        bm = bmesh.new()
        bm.from_mesh(obj.data)
        uv_layer = bm.loops.layers.uv.active
        if not uv_layer:
            uv_layer = bm.loops.layers.uv.new("UVMap")

        try:
            if action == "reset_uvs":
                unit_corners = (Vector((0.0, 0.0)), Vector((1.0, 0.0)), Vector((1.0, 1.0)), Vector((0.0, 1.0)))
                for face in bm.faces:
                    n = len(face.loops)
                    if n == 4:
                        for i, loop in enumerate(face.loops):
                            loop[uv_layer].uv = unit_corners[i].copy()
                    elif n > 0:
                        for i, loop in enumerate(face.loops):
                            ang = (2.0 * math.pi * i) / n
                            loop[uv_layer].uv = Vector((0.5 + 0.5 * math.cos(ang), 0.5 + 0.5 * math.sin(ang)))

            elif action == "average_islands_scale":
                parent: Dict[int, int] = {}
                def _find(x: int) -> int:
                    while parent[x] != x:
                        parent[x] = parent[parent[x]]
                        x = parent[x]
                    return x
                def _union(a: int, b: int) -> None:
                    ra, rb = _find(a), _find(b)
                    if ra != rb:
                        parent[rb] = ra
                uv_key_id: Dict[tuple, int] = {}
                next_id = 0
                face_roots: Dict[int, int] = {}
                for fi, face in enumerate(bm.faces):
                    ids = []
                    for loop in face.loops:
                        uv = loop[uv_layer].uv
                        key = (int(round(uv.x * 1e4)), int(round(uv.y * 1e4)))
                        if key not in uv_key_id:
                            uv_key_id[key] = next_id
                            parent[next_id] = next_id
                            next_id += 1
                        ids.append(uv_key_id[key])
                    for rid in ids[1:]:
                        _union(ids[0], rid)
                    if ids:
                        face_roots[fi] = ids[0]

                island_3d: Dict[int, float] = {}
                island_uv: Dict[int, float] = {}
                island_loops: Dict[int, list] = {}
                for fi, face in enumerate(bm.faces):
                    if fi not in face_roots or len(face.loops) < 3:
                        continue
                    r = _find(face_roots[fi])
                    island_3d[r] = island_3d.get(r, 0.0) + max(0.0, face.calc_area())
                    uvs = [l[uv_layer].uv for l in face.loops]
                    uv_a = 0.0
                    for i in range(1, len(uvs) - 1):
                        d1 = uvs[i] - uvs[0]
                        d2 = uvs[i + 1] - uvs[0]
                        uv_a += 0.5 * abs(d1.x * d2.y - d1.y * d2.x)
                    island_uv[r] = island_uv.get(r, 0.0) + uv_a
                    island_loops.setdefault(r, []).extend(face.loops)

                ratios = [math.sqrt(island_3d[r] / island_uv[r]) for r in island_3d if island_uv.get(r, 0.0) > 1e-8]
                avg_ratio = (sum(ratios) / len(ratios)) if ratios else 1.0
                for r, loops in island_loops.items():
                    ua = island_uv.get(r, 0.0)
                    a3 = island_3d.get(r, 0.0)
                    if ua <= 1e-8 or a3 <= 1e-8 or not loops:
                        continue
                    cur_ratio = math.sqrt(a3 / ua)
                    scale_f = cur_ratio / max(avg_ratio, 1e-6)
                    cx = sum(l[uv_layer].uv.x for l in loops) / len(loops)
                    cy = sum(l[uv_layer].uv.y for l in loops) / len(loops)
                    c = Vector((cx, cy))
                    for l in loops:
                        l[uv_layer].uv = c + (l[uv_layer].uv - c) * scale_f

            elif action == "follow_active_quads":
                active_face = next((f for f in bm.faces if f.select and len(f.verts) == 4), None)
                if active_face is None:
                    active_face = next((f for f in bm.faces if len(f.verts) == 4), None)
                if active_face:
                    active_uvs = [loop[uv_layer].uv.copy() for loop in active_face.loops]
                    for face in bm.faces:
                        if face.select and face != active_face and len(face.verts) == 4:
                            for i, loop in enumerate(face.loops):
                                loop[uv_layer].uv = active_uvs[i % 4].copy()

            elif action == "udim_add_tile":
                tile_x = float(params.get("tile_x", 1.0))
                tile_y = float(params.get("tile_y", 0.0))
                for face in bm.faces:
                    for loop in face.loops:
                        uv = loop[uv_layer].uv
                        loop[uv_layer].uv = Vector((uv.x + tile_x, uv.y + tile_y))

            elif action == "udim_remove_tile":
                for face in bm.faces:
                    for loop in face.loops:
                        uv = loop[uv_layer].uv
                        loop[uv_layer].uv = Vector((uv.x % 1.0, uv.y % 1.0))

            elif action == "cube_project":
                scale = float(params.get("cube_size", 1.0))
                for face in bm.faces:
                    n = face.normal
                    ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
                    for loop in face.loops:
                        co = loop.vert.co * scale
                        if az >= ax and az >= ay:
                            loop[uv_layer].uv = Vector((co.x * 0.5 + 0.5, co.y * 0.5 + 0.5))
                        elif ax >= ay:
                            loop[uv_layer].uv = Vector((co.y * 0.5 + 0.5, co.z * 0.5 + 0.5))
                        else:
                            loop[uv_layer].uv = Vector((co.x * 0.5 + 0.5, co.z * 0.5 + 0.5))

            elif action == "cylinder_project":
                for face in bm.faces:
                    for loop in face.loops:
                        co = loop.vert.co
                        u = (math.atan2(co.y, co.x) / (2.0 * math.pi)) + 0.5
                        loop[uv_layer].uv = Vector((u, co.z * 0.5 + 0.5))

            elif action == "sphere_project":
                for face in bm.faces:
                    for loop in face.loops:
                        co = loop.vert.co
                        r = max(co.length, 1e-6)
                        u = (math.atan2(co.y, co.x) / (2.0 * math.pi)) + 0.5
                        v = (math.asin(max(-1.0, min(1.0, co.z / r))) / math.pi) + 0.5
                        loop[uv_layer].uv = Vector((u, v))

            elif action in ("weld", "align_x", "align_y"):
                loops = [l for f in bm.faces for l in f.loops if f.select] or [l for f in bm.faces for l in f.loops]
                if loops:
                    avg_u = sum(l[uv_layer].uv.x for l in loops) / len(loops)
                    avg_v = sum(l[uv_layer].uv.y for l in loops) / len(loops)
                    for l in loops:
                        if action == "weld":
                            l[uv_layer].uv = Vector((avg_u, avg_v))
                        elif action == "align_x":
                            l[uv_layer].uv.x = avg_u
                        else:
                            l[uv_layer].uv.y = avg_v

            elif action == "minimize_stretch":
                iters = max(1, min(10, int(params.get("iterations", 3))))
                for _ in range(iters):
                    for face in bm.faces:
                        if len(face.loops) < 3:
                            continue
                        cu = sum(l[uv_layer].uv.x for l in face.loops) / len(face.loops)
                        cv = sum(l[uv_layer].uv.y for l in face.loops) / len(face.loops)
                        center = Vector((cu, cv))
                        for l in face.loops:
                            l[uv_layer].uv = l[uv_layer].uv.lerp(center, 0.08)

            elif action == "live_unwrap_toggle":
                ts = bpy.context.scene.tool_settings
                ts.use_edge_path_live_unwrap = bool(params.get("enabled", not getattr(ts, "use_edge_path_live_unwrap", False)))

            elif action == "uv_sync_selection":
                ts = bpy.context.scene.tool_settings
                ts.use_uv_select_sync = bool(params.get("enabled", not ts.use_uv_select_sync))

            else:
                return OpResult(False, "uv_ext", object_id, f"Unknown UV action: '{action}'", self.engine.revision, [], [])

            bm.to_mesh(obj.data)
            self.engine.revision += 1
            return OpResult(True, "uv_ext", obj.name, f"Applied UV op '{action}'", self.engine.revision, [obj.name], [], topology_objects=[obj.name])

        except Exception as e:
            return OpResult(False, "uv_ext", object_id, str(e), self.engine.revision, [], [], error=str(e))
        finally:
            bm.free()
