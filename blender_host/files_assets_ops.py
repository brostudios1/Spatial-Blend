"""
SpatialBlend Batch 17 - Files & Assets Operations Handler
Blender 5.3 Python API - Strictly typed, concise implementation
"""

import bpy
import os
import re
from typing import Dict, Any, List, Optional, Tuple
from mesh_ops import OpResult as _CanonicalOpResult


def OpResult(ok: bool, op: str = "", oid: str = "", msg: str = "", rev: int = 0, dirty: Any = False, data: Any = None, extra_events: Any = None) -> _CanonicalOpResult:
    dirty_list = list(dirty) if isinstance(dirty, (list, tuple)) else ([oid] if (dirty and oid) else [])
    return _CanonicalOpResult(
        ok=bool(ok),
        op=str(op),
        object_id=str(oid),
        message=str(msg),
        revision=int(rev),
        dirty_objects=dirty_list,
        removed_objects=[],
        extra_events=list(extra_events or []),
        data=data,
    )


class FilesAssetsOpsHandler:
    """Handler for Blender 5.3 file operations, assets, and project settings"""
    
    def __init__(self, engine):
        self.engine = engine
        
    def op_import_export_ext(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Handle all 11 Blender 5.3 import/export formats"""
        direction = params.get("direction", "import")
        filepath = params.get("filepath", "")
        fmt = params.get("format", "")
        
        if not filepath or not fmt:
            return OpResult(False, "import_export_ext", object_id, 
                          "Missing filepath or format", self.engine.revision, False, [], [])
        
        try:
            # USD format
            if fmt == "usd":
                if direction == "import":
                    bpy.ops.wm.usd_import(filepath=filepath, **params.get("options", {}))
                else:
                    bpy.ops.wm.usd_export(filepath=filepath, **params.get("options", {}))
            
            # Alembic format
            elif fmt in ["alembic", "abc"]:
                if direction == "import":
                    bpy.ops.wm.alembic_import(filepath=filepath, **params.get("options", {}))
                else:
                    bpy.ops.wm.alembic_export(filepath=filepath, **params.get("options", {}))
            
            # BVH format
            elif fmt == "bvh":
                if direction == "import":
                    bpy.ops.import_anim.bvh(filepath=filepath, **params.get("options", {}))
                else:
                    bpy.ops.export_anim.bvh(filepath=filepath, **params.get("options", {}))
            
            # SVG Curves
            elif fmt == "svg_curves" and direction == "import":
                bpy.ops.import_curve.svg(filepath=filepath, **params.get("options", {}))
            
            # SVG Grease Pencil
            elif fmt == "svg_gp":
                if direction == "import":
                    bpy.ops.wm.grease_pencil_import_svg(filepath=filepath, **params.get("options", {}))
                else:
                    bpy.ops.wm.grease_pencil_export_svg(filepath=filepath, **params.get("options", {}))
            
            # PDF Grease Pencil export only
            elif fmt == "pdf_gp" and direction == "export":
                bpy.ops.wm.grease_pencil_export_pdf(filepath=filepath, **params.get("options", {}))
            
            # Standard formats (Blender 5.3 wm.* and import_scene/export_scene)
            elif fmt in ["gltf", "glb", "fbx", "obj", "stl", "ply"]:
                op_map = {
                    "obj":  ("wm.obj_import", "wm.obj_export"),
                    "stl":  ("wm.stl_import", "wm.stl_export"),
                    "ply":  ("wm.ply_import", "wm.ply_export"),
                    "gltf": ("import_scene.gltf", "export_scene.gltf"),
                    "glb":  ("import_scene.gltf", "export_scene.gltf"),
                    "fbx":  ("import_scene.fbx", "export_scene.fbx"),
                }
                dotted = op_map[fmt][0] if direction == "import" else op_map[fmt][1]
                mod_name, op_fn = dotted.split(".")
                submod = getattr(bpy.ops, mod_name, None)
                fn = getattr(submod, op_fn, None) if submod is not None else None
                if fn is not None:
                    fn(filepath=filepath, **params.get("options", {}))
                else:
                    return OpResult(False, "import_export_ext", object_id,
                                  f"Operator not found: bpy.ops.{dotted}", self.engine.revision, False, [], [])
            
            else:
                return OpResult(False, "import_export_ext", object_id,
                              f"Unsupported format/direction: {fmt}/{direction}", 
                              self.engine.revision, False, [], [])
            
            return OpResult(True, "import_export_ext", object_id,
                          f"Success: {direction} {fmt}", self.engine.revision, True, [], [])
            
        except Exception as e:
            return OpResult(False, "import_export_ext", object_id,
                          f"Error: {str(e)}", self.engine.revision, False, [], [])
    
    def op_blend_data_ops(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Blend file data operations"""
        action = params.get("action", "")
        
        try:
            if action == "save_incremental":
                src = bpy.data.filepath
                if not src:
                    return OpResult(False, "blend_data_ops", object_id, "No filepath to increment from", self.engine.revision, False, [], [])
                root, ext = os.path.splitext(src)
                base = re.sub(r"_\d{3,}$", "", root)
                n = 1
                while os.path.exists(f"{base}_{n:03d}{ext}"):
                    n += 1
                candidate = f"{base}_{n:03d}{ext}"
                bpy.ops.wm.save_as_mainfile(filepath=candidate, copy=True)
                return OpResult(True, "blend_data_ops", object_id, f"Saved incremental: {candidate}", self.engine.revision, False, [candidate], [])
            
            elif action == "revert":
                bpy.ops.wm.revert_mainfile()
            
            elif action == "pack_resources":
                bpy.ops.file.pack_all()
            
            elif action == "unpack_resources":
                bpy.ops.file.unpack_all(method='USE_LOCAL')
            
            elif action == "purge_orphans":
                bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
            
            elif action == "batch_rename":
                data_type = str(params.get("data_type", "objects")).lower()
                type_aliases = {"object": "objects", "mesh": "meshes", "material": "materials", "collection": "collections", "action": "actions"}
                coll_attr = type_aliases.get(data_type, data_type)
                pattern = str(params.get("pattern", ""))
                find_str = str(params.get("find", ""))
                replace_str = str(params.get("replace", ""))
                collection = getattr(bpy.data, coll_attr, None)
                if collection is not None:
                    if find_str:
                        for item in list(collection):
                            if find_str in item.name:
                                item.name = item.name.replace(find_str, replace_str)
                    elif pattern:
                        for i, item in enumerate(list(collection)):
                            item.name = f"{pattern}_{i:03d}"
            
            elif action == "set_custom_prop":
                obj = bpy.data.objects.get(params.get("object_name", ""))
                if obj:
                    obj[params.get("prop_name", "")] = params.get("prop_value")
            
            elif action == "delete_custom_prop":
                obj = bpy.data.objects.get(params.get("object_name", ""))
                if obj and params.get("prop_name") in obj:
                    del obj[params.get("prop_name")]
            
            elif action == "list_custom_props":
                obj = bpy.data.objects.get(params.get("object_name", ""))
                props = list(obj.keys()) if obj else []
                return OpResult(True, "blend_data_ops", object_id,
                              "Custom properties listed", self.engine.revision, False, props, [])

            elif action == "project_settings":
                scene = bpy.context.scene
                if "project_name" in params:
                    scene["sb_project_name"] = str(params["project_name"])
                if "ocio_config" in params:
                    scene["sb_ocio_config"] = str(params["ocio_config"])
                if "variables" in params and isinstance(params["variables"], dict):
                    scene["sb_project_vars"] = str(params["variables"])
                return OpResult(True, "blend_data_ops", object_id, "Project settings updated", self.engine.revision, False, {
                    "project_name": scene.get("sb_project_name", ""),
                    "ocio_config": scene.get("sb_ocio_config", ""),
                    "variables": scene.get("sb_project_vars", "{}"),
                }, [])

            elif action == "export_all_collections":
                colls = [{"name": c.name, "objects": len(c.objects), "children": len(c.children), "has_exporters": hasattr(c, "exporters")} for c in bpy.data.collections]
                return OpResult(True, "blend_data_ops", object_id, f"Listed {len(colls)} collections", self.engine.revision, False, {"collections": colls}, [])

            elif action == "library_override_make":
                tname = str(params.get("object_name") or object_id)
                obj = bpy.data.objects.get(tname)
                if obj is None:
                    return OpResult(False, "blend_data_ops", object_id, f"Object not found: {tname}", self.engine.revision, False, [], [])
                if getattr(obj, "library", None) is None:
                    return OpResult(True, "blend_data_ops", obj.name, "Object is local (no library override needed)", self.engine.revision, False, {"local": True}, [])
                ov = obj.override_create()
                return OpResult(True, "blend_data_ops", obj.name, f"Override created: {ov.name if ov else ''}", self.engine.revision, True, {"override": ov.name if ov else None}, [])

            elif action == "autosave_list":
                import tempfile
                tmp = tempfile.gettempdir()
                files = [fn for fn in os.listdir(tmp) if fn.lower().endswith(".blend")] if os.path.isdir(tmp) else []
                return OpResult(True, "blend_data_ops", object_id, f"Found {len(files)} autosaves", self.engine.revision, False, {"tempdir": tmp, "files": files}, [])

            elif action == "asset_catalog_list":
                assets = []
                for attr in ("objects", "materials", "actions", "node_groups"):
                    for item in getattr(bpy.data, attr, ()):
                        if getattr(item, "asset_data", None) is not None:
                            assets.append({"name": item.name, "type": attr, "catalog_id": getattr(item.asset_data, "catalog_id", "")})
                return OpResult(True, "blend_data_ops", object_id, f"Found {len(assets)} assets", self.engine.revision, False, {"assets": assets}, [])

            elif action == "copy_attributes":
                src = bpy.data.objects.get(str(params.get("source_name") or object_id))
                if src is None:
                    return OpResult(False, "blend_data_ops", object_id, "Source object not found", self.engine.revision, False, [], [])
                targets = params.get("targets") or []
                if isinstance(targets, str):
                    targets = [targets]
                copied = []
                for tname in targets:
                    tgt = bpy.data.objects.get(str(tname))
                    if tgt is None:
                        continue
                    tgt.location = src.location.copy()
                    tgt.rotation_euler = src.rotation_euler.copy()
                    tgt.scale = src.scale.copy()
                    copied.append(tgt.name)
                return OpResult(True, "blend_data_ops", src.name, f"Copied attributes to {len(copied)} object(s)", self.engine.revision, copied, {"copied": copied}, [])

            elif action == "system_info":
                import platform, sys
                info = {
                    "blender_version": bpy.app.version_string,
                    "platform": platform.platform(),
                    "python_version": sys.version.split()[0],
                    "scene_objects": len(bpy.data.objects),
                }
                return OpResult(True, "blend_data_ops", object_id, f"Blender {info['blender_version']}", self.engine.revision, False, info, [])

            else:
                return OpResult(False, "blend_data_ops", object_id,
                              f"Unknown action: {action}", self.engine.revision, False, [], [])
            
            return OpResult(True, "blend_data_ops", object_id,
                          f"Success: {action}", self.engine.revision, True, [], [])
            
        except Exception as e:
            return OpResult(False, "blend_data_ops", object_id,
                          f"Error: {str(e)}", self.engine.revision, False, [], [])
    
    def op_library_link_append(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Library linking and appending operations"""
        action = params.get("action", "")
        filepath = params.get("filepath", "")
        
        try:
            if action == "browse_blend":
                # data_from attributes are lists of string names, not ID objects.
                with bpy.data.libraries.load(filepath, link=False) as (data_from, _data_to):
                    contents: Dict[str, List[str]] = {}
                    data_list: List[str] = []
                    for attr in dir(data_from):
                        if not attr.startswith('_'):
                            names = getattr(data_from, attr, None)
                            if isinstance(names, (list, tuple)) and len(names) > 0:
                                clean_names = [str(x) for x in names]
                                contents[attr] = clean_names
                                data_list.append(f"{attr}: {clean_names}")
                    return OpResult(True, "library_link_append", object_id,
                                  "Blend file contents", self.engine.revision, False, data_list,
                                  [{"type": "blend_contents_state", "filepath": filepath, "contents": contents}])
            
            elif action == "append":
                bpy.ops.wm.append(filepath=filepath, 
                                 directory=params.get("directory", ""),
                                 filename=params.get("filename", ""))
            
            elif action == "link":
                bpy.ops.wm.link(filepath=filepath,
                               directory=params.get("directory", ""),
                               filename=params.get("filename", ""))
            
            elif action == "make_override":
                bpy.ops.object.make_override_library()
            
            elif action == "make_local":
                bpy.ops.object.make_local(type='SELECT_OBJECT')
            
            elif action == "reload_libraries":
                bpy.ops.wm.lib_reload()
            
            else:
                return OpResult(False, "library_link_append", object_id,
                              f"Unknown action: {action}", self.engine.revision, False, [], [])
            
            return OpResult(True, "library_link_append", object_id,
                          f"Success: {action}", self.engine.revision, True, [], [])
            
        except Exception as e:
            return OpResult(False, "library_link_append", object_id,
                          f"Error: {str(e)}", self.engine.revision, False, [], [])
    
    def op_asset_browser_op(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Asset browser and asset management operations"""
        action = params.get("action", "")
        
        try:
            if action == "list_assets":
                assets = []
                for attr in ("objects", "materials", "node_groups", "collections", "worlds"):
                    for item in getattr(bpy.data, attr, ()):
                        if getattr(item, "asset_data", None) is not None:
                            assets.append({
                                "name": item.name,
                                "type": item.__class__.__name__,
                                "library": getattr(getattr(item, "library", None), "filepath", "") or "Current File",
                            })
                return OpResult(True, "asset_browser_op", object_id,
                              f"{len(assets)} asset(s) listed", self.engine.revision, False, [],
                              [{"type": "asset_browser_state", "assets": assets}])
            
            elif action == "mark_asset":
                tname = params.get("object_name") or params.get("object_id") or object_id
                obj = bpy.data.objects.get(tname)
                if not obj:
                    return OpResult(False, "asset_browser_op", object_id,
                                  f"Object not found: {tname}", self.engine.revision, False, [], [])
                obj.asset_mark()
                return OpResult(True, "asset_browser_op", obj.name,
                              f"Asset marked: {obj.name}", self.engine.revision, True, [],
                              [{"type": "asset_browser_state", "state": "updated", "object_id": obj.name}])
            
            elif action == "clear_asset":
                tname = params.get("object_name") or params.get("object_id") or object_id
                obj = bpy.data.objects.get(tname)
                if not obj or not hasattr(obj, "asset_clear"):
                    return OpResult(False, "asset_browser_op", object_id,
                                  f"Object not found: {tname}", self.engine.revision, False, [], [])
                obj.asset_clear()
                return OpResult(True, "asset_browser_op", obj.name,
                              f"Asset cleared: {obj.name}", self.engine.revision, True, [],
                              [{"type": "asset_browser_state", "state": "updated", "object_id": obj.name}])
            
            elif action == "set_asset_meta":
                tname = params.get("object_name") or params.get("object_id") or object_id
                obj = bpy.data.objects.get(tname)
                if not obj or not getattr(obj, "asset_data", None):
                    return OpResult(False, "asset_browser_op", object_id,
                                  f"Asset not found: {tname}", self.engine.revision, False, [], [])
                for key, value in params.get("metadata", {}).items():
                    if hasattr(obj.asset_data, key):
                        setattr(obj.asset_data, key, value)
                return OpResult(True, "asset_browser_op", obj.name,
                              "Metadata set", self.engine.revision, True, [],
                              [{"type": "asset_browser_state", "state": "updated", "object_id": obj.name}])
            
            elif action == "spawn_asset":
                asset_name = params.get("asset_name") or params.get("object_name") or object_id
                for obj in bpy.data.objects:
                    if obj.name == asset_name and getattr(obj, "asset_data", None) is not None:
                        new_obj = obj.copy()
                        bpy.context.collection.objects.link(new_obj)
                        return OpResult(True, "asset_browser_op", new_obj.name,
                                      f"Asset spawned: {new_obj.name}", self.engine.revision, True, [new_obj.name], [])
                return OpResult(False, "asset_browser_op", object_id,
                              f"Asset not found: {asset_name}", self.engine.revision, False, [], [])
            
            elif action == "list_libraries":
                libs = []
                for lib in bpy.context.preferences.filepaths.asset_libraries:
                    libs.append({
                        'name': lib.name,
                        'path': lib.path,
                        'import_method': lib.import_method
                    })
                return OpResult(True, "asset_browser_op", object_id,
                              "Libraries listed", self.engine.revision, False, libs, [])
            
            else:
                return OpResult(False, "asset_browser_op", object_id,
                              f"Unknown action: {action}", self.engine.revision, False, [], [])
            
        except Exception as e:
            return OpResult(False, "asset_browser_op", object_id,
                          f"Error: {str(e)}", self.engine.revision, False, [], [])
    
    def op_project_settings(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Project settings inspection"""
        try:
            # OCIO config
            ocio_config = {
                'config_path': bpy.context.scene.view_settings.view_transform,
                'display_device': bpy.context.scene.display_settings.display_device,
                'look': bpy.context.scene.view_settings.look
            }
            
            # Asset libraries
            asset_libs = []
            for lib in bpy.context.preferences.filepaths.asset_libraries:
                asset_libs.append({
                    'name': lib.name,
                    'path': lib.path
                })
            
            # Project variables (simplified)
            project_vars = {
                'filepath': bpy.data.filepath,
                'is_dirty': bpy.data.is_dirty,
                'is_saved': bpy.data.is_saved,
                'version': bpy.app.version_string
            }
            
            data = {
                'ocio_config': ocio_config,
                'asset_libraries': asset_libs,
                'project_variables': project_vars
            }
            
            return OpResult(True, "project_settings", object_id,
                          "Project settings retrieved", self.engine.revision, False, [data],
                          [{"type": "prefs_state", "state": "retrieved"}])
            
        except Exception as e:
            return OpResult(False, "project_settings", object_id,
                          f"Error: {str(e)}", self.engine.revision, False, [], [])
