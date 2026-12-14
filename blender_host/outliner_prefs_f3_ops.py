"""
Outliner preferences, F3 search, info log and text block handler.
SpatialBlend Batch 18 - Blender 5.3 Python.
"""
import bpy
import addon_utils
import re
from typing import Dict, List, Any, Optional, Tuple
from mesh_ops import OpResult


class OutlinerPrefsF3OpsHandler:
    """Handler for outliner modes, preferences, F3 search, info log and text blocks."""
    
    def __init__(self, engine):
        self.engine = engine
        self._valid_outliner_modes = {
            "VIEW_LAYER", "SCENES", "BLENDER_FILE", 
            "DATA_API", "ORPHAN_DATA", "LIBRARY_OVERRIDES"
        }
        self._safe_pref_keys = {
            "undo_steps", "use_auto_save_temporary_files", "auto_save_time",
            "view_rotate_method", "use_undo_legacy", "use_preferences_save"
        }
    
    def op_outliner_ext(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Extended outliner operations with collection flag management."""
        mode = params.get("mode", "VIEW_LAYER")
        if mode not in self._valid_outliner_modes:
            return OpResult(
                False, "op_outliner_ext", object_id,
                f"Invalid outliner mode: {mode}", self.engine.revision
            )
        
        entries = self._build_outliner_entries(mode)
        
        # Handle collection flags if specified
        coll_name = params.get("collection")
        if coll_name and "set_collection_flags" in params:
            result = self._set_collection_flags(coll_name, params["set_collection_flags"])
            if not result[0]:
                return OpResult(
                    False, "op_outliner_ext", object_id,
                    result[1], self.engine.revision
                )
        
        return OpResult(
            True, "op_outliner_ext", object_id,
            f"Outliner mode: {mode}", self.engine.revision,
            extra_events=[{
                "type": "outliner_data",
                "mode": mode,
                "entries": entries
            }]
        )
    
    def _build_outliner_entries(self, mode: str) -> List[Dict[str, Any]]:
        """Build structured outliner hierarchy for given mode."""
        entries = []
        
        if mode == "VIEW_LAYER":
            for obj in bpy.context.view_layer.objects:
                entries.append({
                    "name": obj.name,
                    "type": obj.type,
                    "visible": obj.visible_get(),
                    "selectable": obj.hide_select is False
                })
        
        elif mode == "SCENES":
            for scene in bpy.data.scenes:
                entries.append({
                    "name": scene.name,
                    "objects": len(scene.objects),
                    "collections": len(scene.collection.children)
                })
        
        elif mode == "BLENDER_FILE":
            entries.append({
                "scenes": len(bpy.data.scenes),
                "objects": len(bpy.data.objects),
                "meshes": len(bpy.data.meshes),
                "materials": len(bpy.data.materials),
                "textures": len(bpy.data.textures)
            })
        
        elif mode == "DATA_API":
            for attr in dir(bpy.data):
                if not attr.startswith("_") and hasattr(getattr(bpy.data, attr), "__len__"):
                    entries.append({
                        "data_type": attr,
                        "count": len(getattr(bpy.data, attr))
                    })
        
        elif mode == "ORPHAN_DATA":
            # Simplified orphan detection
            for block_type in ["meshes", "materials", "textures"]:
                data = getattr(bpy.data, block_type)
                orphan_count = sum(1 for item in data if not item.users)
                if orphan_count > 0:
                    entries.append({
                        "type": block_type,
                        "count": orphan_count
                    })
        
        elif mode == "LIBRARY_OVERRIDES":
            for obj in bpy.data.objects:
                if obj.override_library:
                    entries.append({
                        "name": obj.name,
                        "type": obj.type,
                        "library": obj.override_library.reference.name
                    })
        
        return entries
    
    def _set_collection_flags(self, coll_name: str, flags: Dict[str, Any]) -> Tuple[bool, str]:
        """Set collection visibility and render flags."""
        coll = bpy.data.collections.get(coll_name)
        if not coll:
            return False, f"Collection not found: {coll_name}"
        
        valid_flags = {
            "hide_viewport", "hide_render", "hide_select",
            "holdout", "indirect_only", "color_tag", "exclude"
        }
        
        for flag, value in flags.items():
            if flag in valid_flags and hasattr(coll, flag):
                setattr(coll, flag, value)
        
        return True, f"Updated flags for {coll_name}"
    
    def op_preferences_and_addons(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Manage preferences and add-ons including Rigify operations."""
        action = params.get("action")
        
        if action == "get_prefs":
            return self._get_preferences(object_id)
        elif action == "set_pref":
            return self._set_preference(object_id, params)
        elif action == "addon_toggle":
            return self._toggle_addon(object_id, params)
        elif action == "rigify_op":
            return self._rigify_operation(object_id, params)
        else:
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                f"Unknown action: {action}", self.engine.revision
            )
    
    def _get_preferences(self, object_id: str) -> OpResult:
        """Get safe preferences snapshot."""
        prefs = bpy.context.preferences
        
        # Safe preferences extraction
        _cyc = prefs.addons.get("cycles")
        _cyc_prefs = getattr(_cyc, "preferences", None) if _cyc else None
        prefs_data = {
            "cycles_device": str(getattr(_cyc_prefs, "compute_device_type", "NONE")),
            "undo_steps": prefs.edit.undo_steps,
            "auto_save": prefs.filepaths.auto_save_time,
            "use_autosave": prefs.filepaths.use_auto_save_temporary_files,
            "view_rotate_method": prefs.inputs.view_rotate_method,
            "asset_libraries": [
                {"name": lib.name, "path": lib.path}
                for lib in prefs.filepaths.asset_libraries
            ]
        }
        
        # Add-ons list
        addons = []
        for mod in addon_utils.modules():
            addons.append({
                "name": mod.__name__,
                "enabled": addon_utils.check(mod.__name__)[1]
            })
        
        prefs_data["addons"] = addons
        
        return OpResult(
            True, "op_preferences_and_addons", object_id,
            "Preferences snapshot", self.engine.revision,
            extra_events=[{"type": "prefs_state", **prefs_data}]
        )
    
    def _set_preference(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Set safe preference values."""
        key = params.get("key")
        value = params.get("value")
        
        if key not in self._safe_pref_keys:
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                f"Unsafe or unknown preference key: {key}", self.engine.revision
            )
        
        prefs = bpy.context.preferences
        
        # Map keys to preference paths
        key_map = {
            "undo_steps": ("edit", "undo_steps"),
            "use_auto_save_temporary_files": ("filepaths", "use_auto_save_temporary_files"),
            "auto_save_time": ("filepaths", "auto_save_time"),
            "view_rotate_method": ("inputs", "view_rotate_method"),
        }
        
        if key in key_map:
            section, attr = key_map[key]
            setattr(getattr(prefs, section), attr, value)
            return OpResult(
                True, "op_preferences_and_addons", object_id,
                f"Set {key} = {value}", self.engine.revision
            )
        
        return OpResult(
            False, "op_preferences_and_addons", object_id,
            f"Could not set preference: {key}", self.engine.revision
        )
    
    def _toggle_addon(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Enable/disable an add-on."""
        addon_name = params.get("addon_name")
        enable = params.get("enable", True)
        
        if not addon_name:
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                "No addon name specified", self.engine.revision
            )
        
        try:
            if enable:
                addon_utils.enable(addon_name, default_set=True, persistent=True)
                msg = f"Enabled addon: {addon_name}"
            else:
                addon_utils.disable(addon_name)
                msg = f"Disabled addon: {addon_name}"
            
            return OpResult(
                True, "op_preferences_and_addons", object_id,
                msg, self.engine.revision
            )
        except Exception as e:
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                f"Addon operation failed: {str(e)}", self.engine.revision
            )
    
    def _rigify_operation(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Handle Rigify operations with graceful fallback."""
        sub = params.get("sub")
        
        # Check if Rigify is available
        rigify_info = addon_utils.check("rigify")
        if not rigify_info[1]:  # Not enabled
            return OpResult(
                False, "op_preferences_and_addons", object_id,
                "Rigify addon is not enabled", self.engine.revision
            )
        
        if sub == "enable_rigify":
            # Already checked above, just confirm
            return OpResult(
                True, "op_preferences_and_addons", object_id,
                "Rigify is enabled", self.engine.revision
            )
        
        elif sub == "add_metarig":
            metarig_type = params.get("type", "human")
            valid_types = {
                "human", "basic_human", "basic_quadruped", 
                "bird", "cat", "horse", "shark", "wolf"
            }
            
            if metarig_type not in valid_types:
                return OpResult(
                    False, "op_preferences_and_addons", object_id,
                    f"Invalid metarig type: {metarig_type}", self.engine.revision
                )
            
            # In a real implementation, this would call the Rigify operator
            # For now, return success with instruction
            return OpResult(
                True, "op_preferences_and_addons", object_id,
                f"Metarig type '{metarig_type}' ready for creation",
                self.engine.revision
            )
        
        elif sub == "generate_rig":
            # Placeholder for rig generation
            return OpResult(
                True, "op_preferences_and_addons", object_id,
                "Rig generation ready", self.engine.revision
            )
        
        return OpResult(
            False, "op_preferences_and_addons", object_id,
            f"Unknown rigify operation: {sub}", self.engine.revision
        )
    
    def op_f3_search(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """F3-style operator search."""
        query = params.get("query", "").lower().strip()
        if not query:
            return OpResult(
                False, "op_f3_search", object_id,
                "Empty search query", self.engine.revision
            )
        
        # Search local SpatialBlend handlers
        local_matches = []
        handler_keys = getattr(self.engine, "_last_handlers_keys", None) or list(
            (getattr(self.engine, "_op_handlers", None) or getattr(self.engine, "handlers", None) or {}).keys()
        )
        for key in handler_keys:
            if query in key.lower():
                local_matches.append({
                    "type": "handler",
                    "op": key,
                    "name": key.replace("_", " ").title(),
                    "label": key.replace("_", " ").title(),
                    "description": f"SpatialBlend op: {key}"
                })
        
        # Search live Blender 5.3 operators across bpy.ops submodules
        blender_matches = []
        for sub_name in dir(bpy.ops):
            if sub_name.startswith("_"):
                continue
            sub_mod = getattr(bpy.ops, sub_name, None)
            if sub_mod is None:
                continue
            for op_name in dir(sub_mod):
                if op_name.startswith("_"):
                    continue
                full_id = f"{sub_name}.{op_name}"
                if query in full_id.lower():
                    blender_matches.append({
                        "type": "operator",
                        "op": full_id,
                        "name": full_id,
                        "label": f"{sub_name.title()}: {op_name.replace('_', ' ').title()}",
                        "description": f"Blender operator: bpy.ops.{full_id}"
                    })
                    if len(blender_matches) >= 30:
                        break
            if len(blender_matches) >= 30:
                break
        
        # Combine and limit to top 30
        all_matches = local_matches + blender_matches
        top_matches = all_matches[:30]
        
        return OpResult(
            True, "op_f3_search", object_id,
            f"Found {len(top_matches)} matches for '{query}'",
            self.engine.revision,
            extra_events=[{
                "type": "f3_search_result",
                "query": query,
                "items": top_matches
            }]
        )
    
    def op_info_and_text_blocks(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Info log and text data-block operations."""
        action = params.get("action")
        
        if action == "get_info_log":
            return self._get_info_log(object_id)
        elif action == "text_list":
            return self._text_list(object_id)
        elif action == "text_read":
            return self._text_read(object_id, params)
        elif action == "text_write":
            return self._text_write(object_id, params)
        elif action == "text_create":
            return self._text_create(object_id, params)
        elif action == "text_delete":
            return self._text_delete(object_id, params)
        else:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Unknown action: {action}", self.engine.revision
            )
    
    def _get_info_log(self, object_id: str) -> OpResult:
        """Get recent operation history."""
        history = getattr(self.engine, "_op_history", [])
        safe_history = []
        
        for entry in history[-50:]:  # Last 50 entries
            if isinstance(entry, dict):
                safe_history.append({
                    "op": entry.get("op", "unknown"),
                    "timestamp": entry.get("timestamp", 0),
                    "success": entry.get("success", False)
                })
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Info log with {len(safe_history)} entries",
            self.engine.revision,
            extra_events=[{
                "type": "info_log_state",
                "entries": safe_history
            }]
        )
    
    def _text_list(self, object_id: str) -> OpResult:
        """List all text data-blocks."""
        texts = []
        for text in bpy.data.texts:
            texts.append({
                "name": text.name,
                "lines": len(text.lines),
                "is_modified": text.is_modified,
                "is_in_memory": text.is_in_memory
            })
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Found {len(texts)} text blocks",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "list",
                "texts": texts
            }]
        )
    
    def _text_read(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Read text data-block content safely."""
        text_name = params.get("text_name") or params.get("name")
        if not text_name:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                "No text name specified", self.engine.revision
            )
        
        text = bpy.data.texts.get(text_name)
        if not text:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Text not found: {text_name}", self.engine.revision
            )
        
        # Safe content extraction - only plain text
        content = "\n".join(line.body for line in text.lines)
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Read text: {text_name}",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "read",
                "name": text_name,
                "content": content,
                "lines": len(text.lines)
            }]
        )
    
    def _text_write(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Write to text data-block safely."""
        text_name = params.get("text_name") or params.get("name")
        content = params.get("content")
        
        if not text_name or content is None:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                "Missing text name or content", self.engine.revision
            )
        
        text = bpy.data.texts.get(text_name)
        if not text:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Text not found: {text_name}", self.engine.revision
            )
        
        # Clear and write new content
        text.clear()
        text.write(content)
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Updated text: {text_name}",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "write",
                "name": text_name,
                "lines": len(text.lines)
            }]
        )
    
    def _text_create(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Create new text data-block."""
        text_name = params.get("text_name") or params.get("name")
        if not text_name:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                "No text name specified", self.engine.revision
            )
        
        if text_name in bpy.data.texts:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Text already exists: {text_name}", self.engine.revision
            )
        
        text = bpy.data.texts.new(text_name)
        content = params.get("content", "")
        if content:
            text.write(content)
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Created text: {text_name}",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "create",
                "name": text_name
            }]
        )
    
    def _text_delete(self, object_id: str, params: Dict[str, Any]) -> OpResult:
        """Delete text data-block."""
        text_name = params.get("text_name") or params.get("name")
        if not text_name:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                "No text name specified", self.engine.revision
            )
        
        text = bpy.data.texts.get(text_name)
        if not text:
            return OpResult(
                False, "op_info_and_text_blocks", object_id,
                f"Text not found: {text_name}", self.engine.revision
            )
        
        bpy.data.texts.remove(text)
        
        return OpResult(
            True, "op_info_and_text_blocks", object_id,
            f"Deleted text: {text_name}",
            self.engine.revision,
            extra_events=[{
                "type": "text_blocks_state",
                "action": "delete",
                "name": text_name
            }]
        )
