# substance-painter-codex-mcp

Codex MCP server for Adobe Substance 3D Painter. It controls Painter through the official Remote Scripting endpoint and exposes both broad API access and practical high-level tools.

This design intentionally does not try to wrap every Painter function by hand. It exposes the full application surface through:

- Raw Painter Python execution through `execute_python`.
- Structured Painter Python execution through `execute_python_json`.
- Raw legacy JavaScript API execution through `execute_js`.
- Project, texture set, resource, display, UI, layer, baking-JS, and export convenience tools.

## Requirements

- Adobe Substance 3D Painter 2021.1 or newer.
- Python 3.11+ for the MCP server.
- The Python `mcp` package.
- Painter must be launched with Remote Scripting enabled:

```powershell
& "C:\Program Files\Adobe\Adobe Substance 3D Painter\Adobe Substance 3D Painter.exe" --enable-remote-scripting
```

The default Remote Scripting endpoint is `127.0.0.1:60041`.

## Codex Configuration

Add this to `~/.codex/config.toml`:

```toml
[mcp_servers.substancePainterCodex]
command = "C:\\Users\\MainComputer\\AppData\\Local\\Programs\\Python\\Python313\\python.exe"
args = ["C:\\Users\\MainComputer\\GitHub\\substance-painter-codex-mcp\\src\\substance_painter_codex_mcp\\server.py"]
env = { SUBSTANCE_PAINTER_HOST = "127.0.0.1", SUBSTANCE_PAINTER_PORT = "60041", SUBSTANCE_PAINTER_EXE = "C:\\Program Files\\Adobe\\Adobe Substance 3D Painter\\Adobe Substance 3D Painter.exe" }
```

Then restart Codex so the tool list is refreshed.

## Quick Start

You can launch Painter from the MCP tool:

```text
launch_painter()
```

Or start Painter manually with `--enable-remote-scripting`, then check:

```text
painter_status()
```

## Important Tools

- `launch_painter`: starts Painter with `--enable-remote-scripting`.
- `painter_status`: checks connection, Painter version, and project state.
- `execute_python`: runs raw Python inside Painter.
- `execute_python_json`: runs Python inside Painter and returns JSON. Set `result = ...` in the code.
- `execute_js`: runs Painter JavaScript API code.
- `list_api_modules`, `get_api_info`, `list_enum_values`, `call_api_function`: inspect and call API surfaces.
- `create_project`, `open_project`, `save_project`, `close_project`, `save_project_template`, `reload_mesh`, `last_imported_mesh_path`, `project_info`, `project_metadata`.
- `list_texture_sets`, `texture_set_details`, `get_active_stack`, `set_active_stack`, `set_texture_set_resolution`, `set_uv_tile_resolutions`, `edit_stack_channel`, `set_mesh_map_resource`.
- `search_resources`, `retrieve_resource`, `import_resource`, `list_shelves`, `shelf_action`, `list_layer_stack_resources`, `update_layer_stack_resource`.
- `display_settings`, `set_display_resource`, `set_tone_mapping`.
- `show_main_window`, `ui_layout`, `painter_log`.
- `baking_common_parameters`, `set_baking_common_parameters`, `baking_texture_set_parameters`, `set_baking_texture_set_parameters`, `bake_texture_set`, `bake_texture_sets`, `execute_baking_js`.
- `insert_layer`, `selected_layers`.
- `export_textures`, `export_textures_with_config`.

## Full API Access Example

```python
import substance_painter as sp

result = {
    "version": sp.__version__,
    "project_open": sp.project.is_open(),
}
```

Send that code through `execute_python_json`. Any available Painter Python API can be used the same way.

## Notes

Adobe's Remote Scripting API executes commands inside the running Painter process. Treat `execute_python` and `execute_js` as powerful local automation tools. They can modify open projects and write files through Painter APIs.

Some layer operations depend on the `substance_painter.layerstack` module available in newer Painter builds. If a convenience layer tool fails because Adobe changed that surface, use `get_api_info` and `execute_python_json` to inspect and call the current API directly.

Baking is exposed by Painter primarily through the JavaScript API surface in Adobe's public examples. Use `baking_common_parameters` and `baking_texture_set_parameters` to inspect settings, `set_baking_common_parameters` and `set_baking_texture_set_parameters` to configure them, and `bake_texture_set` or `bake_texture_sets` to run bakes. `execute_baking_js` remains available for explicit `alg.baking.*` workflows in your installed Painter build.
