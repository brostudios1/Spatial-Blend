"""
SpatialBlend Batch 17 - Files & Assets Operations Handler
Blender 5.3 Python API - Strictly typed, concise implementation
"""

import bpy
import os
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass


@dataclass
class OpResult:
    ok: bool
    op: str
    oid: str
    msg: str
    rev: int
    dirty: bool
    data: List[Any]
    extra_events: List[Dict[str, Any]]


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
            
            # Standard formats with import_scene/export_scene operators
            elif fmt in ["gltf", "glb", "fbx", "obj", "stl", "ply"]:
                op_prefix = "import_scene" if direction == "import" else "export_scene"
                op_name = f"wm.{op_prefix}.{fmt}"
                
                if hasattr(bpy.ops, op_name.split('.')[-1]):
                    getattr(bpy.ops, op_name.split('.')[-1])(
                        filepath=filepath, **params.get("options", {})
                    )
                else:
                    return OpResult(False, "import_export_ext", object_id,
                                  f"Operator not found: {op_name}", self.engine.revision, False, [], [])
            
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
                bpy.ops.wm.save_as_mainfile(filepath=bpy.data.filepath, copy=True)
            
            elif action == "revert":
                bpy.ops.wm.revert_mainfile()
            
            elif action == "pack_resources":
                bpy.ops.file.pack_all()
            
            elif action == "unpack_resources":
                bpy.ops.file.unpack_all(method='USE_LOCAL')
            
            elif action == "purge_orphans":
                bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
            
            elif action == "batch_rename":
                # Simple rename based on data type
                data_type = params.get("data_type", "OBJECT")
                pattern = params.get("pattern", "")
                if data_type in bpy.data and pattern:
                    collection = getattr(bpy.data, data_type.lower())
                    for i, item in enumerate(collection):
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
                # Return list of blend data blocks
                with bpy.data.libraries.load(filepath, link=False) as (data_from, data_to):
                    data_list = []
                    for attr in dir(data_from):
                        if not attr.startswith('_'):
                            collection = getattr(data_from, attr)
                            if len(collection) > 0:
                                data_list.append(f"{attr}: {[item.name for item in collection]}")
                    return OpResult(True, "library_link_append", object_id,
                                  "Blend file contents", self.engine.revision, False, data_list, [])
            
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
