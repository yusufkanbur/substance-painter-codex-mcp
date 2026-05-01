from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

try:
    from .remote_client import PainterClient, PainterConfig, PainterRemoteError, launch_painter_process
except ImportError:  # Allows running this file directly from the source tree.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from substance_painter_codex_mcp.remote_client import (
        PainterClient,
        PainterConfig,
        PainterRemoteError,
        launch_painter_process,
    )


mcp = FastMCP("substance-painter-codex-mcp")


def _client(host: str | None = None, port: int | None = None, timeout: float | None = None) -> PainterClient:
    config = PainterConfig(
        host=host or os.environ.get("SUBSTANCE_PAINTER_HOST", "127.0.0.1"),
        port=port or int(os.environ.get("SUBSTANCE_PAINTER_PORT", "60041")),
        timeout=timeout or float(os.environ.get("SUBSTANCE_PAINTER_TIMEOUT", "120")),
    )
    return PainterClient(config)


def _run_python_json(
    code: str,
    arguments: dict[str, Any] | None = None,
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    try:
        return _client(host, port, timeout=timeout).execute_python_json(code, arguments or {}, timeout=timeout)
    except PainterRemoteError as exc:
        return {"ok": False, "error": str(exc)}


@mcp.tool()
def launch_painter(
    painter_path: str | None = None,
    project_file: str | None = None,
    wait: bool = True,
    wait_timeout: float = 45.0,
    extra_args: list[str] | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Launch Adobe Substance 3D Painter with Remote Scripting enabled."""
    try:
        process = launch_painter_process(painter_path, project_file, extra_args)
        result: dict[str, Any] = {"ok": True, "pid": process.pid}
        if wait:
            result["health"] = _client(host, port, timeout=wait_timeout).wait_until_ready(timeout=wait_timeout)
        return result
    except Exception as exc:  # noqa: BLE001 - returned to the MCP caller.
        return {"ok": False, "error": f"{exc.__class__.__name__}: {exc}"}


@mcp.tool()
def painter_status(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """Return connection, API version, and project status from Painter."""
    client = _client(host, port, timeout=10)
    try:
        connection = client.check_connection(timeout=5)
        js_version = client.execute_js("alg.version.painter", timeout=5)
        project = client.execute_python_json(
            """
import substance_painter as sp
state = {"is_open": sp.project.is_open()}
if state["is_open"]:
    state.update({
        "name": sp.project.name(),
        "file_path": sp.project.file_path(),
        "needs_saving": sp.project.needs_saving(),
        "is_busy": sp.project.is_busy(),
        "is_in_edition_state": sp.project.is_in_edition_state(),
    })
result = state
""",
            timeout=10,
        )
        return {"ok": True, "connection": connection, "painter_version": js_version, "project": project}
    except Exception as exc:  # noqa: BLE001 - returned to the MCP caller.
        return {"ok": False, "error": str(exc)}


@mcp.tool()
def execute_python(
    code: str,
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Execute raw Python in Painter. This exposes the full `substance_painter` Python API."""
    try:
        raw = _client(host, port, timeout=timeout).execute_python(code, timeout=timeout)
        return {"ok": True, "raw": raw}
    except Exception as exc:  # noqa: BLE001 - returned to the MCP caller.
        return {"ok": False, "error": str(exc)}


@mcp.tool()
def execute_python_json(
    code: str,
    arguments: dict[str, Any] | None = None,
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Execute Python in Painter and return JSON. Set a variable named `result` in the code."""
    return _run_python_json(code, arguments, timeout, host, port)


@mcp.tool()
def execute_js(
    code: str,
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Execute raw JavaScript in Painter. This exposes Painter's legacy JS API surface."""
    try:
        return {"ok": True, "result": _client(host, port, timeout=timeout).execute_js(code, timeout=timeout)}
    except Exception as exc:  # noqa: BLE001 - returned to the MCP caller.
        return {"ok": False, "error": str(exc)}


@mcp.tool()
def run_python_file(
    path: str,
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Read a local Python file and execute it in Painter."""
    try:
        code = Path(path).read_text(encoding="utf-8")
    except Exception as exc:  # noqa: BLE001 - returned to the MCP caller.
        return {"ok": False, "error": f"Could not read {path}: {exc}"}
    return execute_python(code, timeout=timeout, host=host, port=port)


@mcp.tool()
def get_api_info(
    symbol: str,
    include_members: bool = True,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Inspect a Painter Python symbol such as `sp.project.create` or `sp.textureset.TextureSet`."""
    return _run_python_json(
        """
import inspect
import substance_painter as sp

namespace = {"sp": sp, "substance_painter": sp}
value = eval(args["symbol"], namespace, namespace)
info = {
    "symbol": args["symbol"],
    "type": type(value).__name__,
    "repr": repr(value),
    "doc": inspect.getdoc(value) or "",
}
try:
    info["signature"] = str(inspect.signature(value))
except Exception:
    pass
if args.get("include_members"):
    info["members"] = [name for name in dir(value) if not name.startswith("__")]
result = info
""",
        {"symbol": symbol, "include_members": include_members},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def list_api_modules(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """List available `substance_painter` Python API modules and their public members."""
    return _run_python_json(
        """
import importlib
import substance_painter as sp

module_names = ["display", "event", "exception", "export", "js", "logging", "project", "resource", "textureset", "ui"]
modules = {}
for name in module_names:
    try:
        module = importlib.import_module(f"substance_painter.{name}")
        modules[name] = [member for member in dir(module) if not member.startswith("_")]
    except Exception as exc:
        modules[name] = {"error": f"{exc.__class__.__name__}: {exc}"}
result = {"substance_painter": [member for member in dir(sp) if not member.startswith("_")], "modules": modules}
""",
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def list_enum_values(
    symbol: str,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """List enum-like values for a Painter symbol, for example `sp.textureset.ChannelType`."""
    return _run_python_json(
        """
import inspect
import substance_painter as sp

namespace = {"sp": sp, "substance_painter": sp}
value = eval(args["symbol"], namespace, namespace)
items = []
for name in dir(value):
    if name.startswith("_"):
        continue
    member = getattr(value, name)
    if inspect.ismethod(member) or inspect.isfunction(member) or inspect.isclass(member):
        continue
    items.append({"name": name, "value": str(member), "repr": repr(member)})
result = {"symbol": args["symbol"], "values": items}
""",
        {"symbol": symbol},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def call_api_function(
    symbol: str,
    positional_args: list[Any] | None = None,
    keyword_args: dict[str, Any] | None = None,
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Call a Painter Python function by symbol with JSON arguments."""
    return _run_python_json(
        """
import substance_painter as sp

namespace = {"sp": sp, "substance_painter": sp}
function = eval(args["symbol"], namespace, namespace)
result = function(*(args.get("positional_args") or []), **(args.get("keyword_args") or {}))
""",
        {
            "symbol": symbol,
            "positional_args": positional_args or [],
            "keyword_args": keyword_args or {},
        },
        timeout=timeout,
        host=host,
        port=port,
    )


@mcp.tool()
def project_info(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """Return current Painter project information."""
    return _run_python_json(
        """
import substance_painter as sp

state = {"is_open": sp.project.is_open()}
if state["is_open"]:
    state.update({
        "name": sp.project.name(),
        "file_path": sp.project.file_path(),
        "needs_saving": sp.project.needs_saving(),
        "is_busy": sp.project.is_busy(),
        "is_in_edition_state": sp.project.is_in_edition_state(),
    })
result = state
""",
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def create_project(
    mesh_file_path: str,
    mesh_map_file_paths: list[str] | None = None,
    template_file_path: str | None = None,
    default_save_path: str | None = None,
    export_path: str | None = None,
    default_texture_resolution: int | None = None,
    normal_map_format: str | None = None,
    tangent_space_mode: str | None = None,
    project_workflow: str | None = None,
    import_cameras: bool | None = None,
    mesh_unit_scale: float | None = None,
    timeout: float = 180.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Create a Painter project from a mesh file."""
    return _run_python_json(
        """
import substance_painter as sp

def enum_value(enum_type, name):
    if name is None:
        return None
    if hasattr(enum_type, name):
        return getattr(enum_type, name)
    available = [item for item in dir(enum_type) if not item.startswith("_")]
    raise ValueError(f"Unknown {enum_type.__name__} value {name!r}. Available: {available}")

settings_kwargs = {
    "default_save_path": args.get("default_save_path"),
    "export_path": args.get("export_path"),
    "default_texture_resolution": args.get("default_texture_resolution"),
    "import_cameras": args.get("import_cameras"),
    "mesh_unit_scale": args.get("mesh_unit_scale"),
}
settings_kwargs = {key: value for key, value in settings_kwargs.items() if value is not None}
if args.get("normal_map_format") is not None:
    settings_kwargs["normal_map_format"] = enum_value(sp.project.NormalMapFormat, args["normal_map_format"])
if args.get("tangent_space_mode") is not None:
    settings_kwargs["tangent_space_mode"] = enum_value(sp.project.TangentSpace, args["tangent_space_mode"])
if args.get("project_workflow") is not None:
    settings_kwargs["project_workflow"] = enum_value(sp.project.ProjectWorkflow, args["project_workflow"])

settings = sp.project.Settings(**settings_kwargs)
sp.project.create(
    mesh_file_path=args["mesh_file_path"],
    mesh_map_file_paths=args.get("mesh_map_file_paths"),
    template_file_path=args.get("template_file_path"),
    settings=settings,
)
result = {"is_open": sp.project.is_open(), "file_path": sp.project.file_path(), "name": sp.project.name()}
""",
        {
            "mesh_file_path": mesh_file_path,
            "mesh_map_file_paths": mesh_map_file_paths,
            "template_file_path": template_file_path,
            "default_save_path": default_save_path,
            "export_path": export_path,
            "default_texture_resolution": default_texture_resolution,
            "normal_map_format": normal_map_format,
            "tangent_space_mode": tangent_space_mode,
            "project_workflow": project_workflow,
            "import_cameras": import_cameras,
            "mesh_unit_scale": mesh_unit_scale,
        },
        timeout=timeout,
        host=host,
        port=port,
    )


@mcp.tool()
def open_project(
    path: str,
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Open a `.spp` project file in Painter."""
    return _run_python_json(
        """
import substance_painter as sp
sp.project.open(args["path"])
result = {"is_open": sp.project.is_open(), "file_path": sp.project.file_path(), "name": sp.project.name()}
""",
        {"path": path},
        timeout=timeout,
        host=host,
        port=port,
    )


@mcp.tool()
def save_project(
    path: str | None = None,
    as_copy: bool = False,
    mode: str = "Incremental",
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Save the current project, save-as to `path`, or save a copy."""
    return _run_python_json(
        """
import substance_painter as sp

save_mode = getattr(sp.project.ProjectSaveMode, args.get("mode") or "Incremental")
if args.get("path") and args.get("as_copy"):
    sp.project.save_as_copy(args["path"], save_mode)
elif args.get("path"):
    sp.project.save_as(args["path"], save_mode)
else:
    sp.project.save(save_mode)
result = {
    "file_path": sp.project.file_path(),
    "name": sp.project.name(),
    "needs_saving": sp.project.needs_saving(),
}
""",
        {"path": path, "as_copy": as_copy, "mode": mode},
        timeout=timeout,
        host=host,
        port=port,
    )


@mcp.tool()
def close_project(timeout: float = 60.0, host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """Close the current Painter project. Unsaved changes are discarded by Painter's API behavior."""
    return _run_python_json(
        """
import substance_painter as sp
sp.project.close()
result = {"is_open": sp.project.is_open()}
""",
        timeout=timeout,
        host=host,
        port=port,
    )


@mcp.tool()
def save_project_template(
    template_file_path: str,
    texture_set_name: str,
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Save a project template based on a Texture Set."""
    return _run_python_json(
        """
import substance_painter as sp
sp.project.save_as_template(args["template_file_path"], args["texture_set_name"])
result = {"template_file_path": args["template_file_path"], "texture_set_name": args["texture_set_name"]}
""",
        {"template_file_path": template_file_path, "texture_set_name": texture_set_name},
        timeout=timeout,
        host=host,
        port=port,
    )


@mcp.tool()
def reload_mesh(
    mesh_file_path: str,
    import_cameras: bool = True,
    preserve_strokes: bool = True,
    timeout: float = 60.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Start Painter's asynchronous mesh reload operation."""
    return _run_python_json(
        """
import substance_painter as sp

_codex_mesh_reload_status = {"state": "started", "mesh_file_path": args["mesh_file_path"]}

def _codex_mesh_reload_callback(status):
    global _codex_mesh_reload_status
    _codex_mesh_reload_status = {
        "state": "finished",
        "mesh_file_path": args["mesh_file_path"],
        "status": getattr(status, "name", str(status)),
        "repr": repr(status),
    }

globals()["_codex_mesh_reload_callback"] = _codex_mesh_reload_callback
globals()["_codex_mesh_reload_status"] = _codex_mesh_reload_status
settings = sp.project.MeshReloadingSettings(
    import_cameras=bool(args.get("import_cameras")),
    preserve_strokes=bool(args.get("preserve_strokes")),
)
sp.project.reload_mesh(args["mesh_file_path"], settings, _codex_mesh_reload_callback)
result = _codex_mesh_reload_status
""",
        {
            "mesh_file_path": mesh_file_path,
            "import_cameras": import_cameras,
            "preserve_strokes": preserve_strokes,
        },
        timeout=timeout,
        host=host,
        port=port,
    )


@mcp.tool()
def mesh_reload_status(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """Return the last asynchronous mesh reload status captured by this MCP session."""
    return _run_python_json(
        """
result = globals().get("_codex_mesh_reload_status", {"state": "unknown"})
""",
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def last_imported_mesh_path(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """Return Painter's last imported mesh path for the current project."""
    return _run_python_json(
        """
import substance_painter as sp
result = {"path": sp.project.last_imported_mesh_path()}
""",
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def project_metadata(
    action: str,
    context: str = "codex_mcp",
    key: str | None = None,
    value: Any | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """List, get, or set project metadata under a context."""
    return _run_python_json(
        """
import substance_painter as sp

metadata = sp.project.Metadata(args.get("context") or "codex_mcp")
action = (args.get("action") or "list").lower()
if action == "list":
    result = {"context": args.get("context"), "keys": metadata.list()}
elif action == "get":
    if not args.get("key"):
        raise ValueError("key is required for action='get'")
    result = {"context": args.get("context"), "key": args["key"], "value": metadata.get(args["key"])}
elif action == "set":
    if not args.get("key"):
        raise ValueError("key is required for action='set'")
    metadata.set(args["key"], args.get("value"))
    result = {"context": args.get("context"), "key": args["key"], "value": metadata.get(args["key"])}
else:
    raise ValueError("action must be 'list', 'get', or 'set'")
""",
        {"action": action, "context": context, "key": key, "value": value},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def list_texture_sets(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """List Texture Sets, stacks, UV tiles, resolutions, and channels."""
    return _run_python_json(
        """
import substance_painter as sp

items = []
for texture_set in sp.textureset.all_texture_sets():
    resolution = texture_set.get_resolution()
    stacks = []
    for stack in texture_set.all_stacks():
        channels = []
        for channel_type, channel in stack.all_channels().items():
            channels.append({
                "type": getattr(channel_type, "name", str(channel_type)),
                "repr": repr(channel),
            })
        stacks.append({
            "name": stack.name(),
            "root_path": str(stack),
            "channels": channels,
        })
    uv_tiles = []
    if hasattr(texture_set, "all_uv_tiles"):
        for tile in texture_set.all_uv_tiles():
            tile_resolution = tile.get_resolution()
            uv_tiles.append({
                "u": tile.u,
                "v": tile.v,
                "resolution": {"width": tile_resolution.width, "height": tile_resolution.height},
            })
    items.append({
        "name": texture_set.name(),
        "is_layered_material": texture_set.is_layered_material(),
        "resolution": {"width": resolution.width, "height": resolution.height},
        "stacks": stacks,
        "uv_tiles": uv_tiles,
    })
result = items
""",
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def get_active_stack(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """Return the currently paintable Texture Set stack."""
    return _run_python_json(
        """
import substance_painter as sp

stack = sp.textureset.get_active_stack()
material = stack.material()
resolution = material.get_resolution()
result = {
    "texture_set": material.name(),
    "stack": stack.name(),
    "root_path": str(stack),
    "is_layered_material": material.is_layered_material(),
    "resolution": {"width": resolution.width, "height": resolution.height},
}
""",
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def set_active_stack(
    texture_set_name: str,
    stack_name: str = "",
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Set the currently paintable Texture Set stack by name."""
    return _run_python_json(
        """
import substance_painter as sp

stack = sp.textureset.Stack.from_name(args["texture_set_name"], args.get("stack_name") or "")
sp.textureset.set_active_stack(stack)
result = {"texture_set": stack.material().name(), "stack": stack.name(), "root_path": str(stack)}
""",
        {"texture_set_name": texture_set_name, "stack_name": stack_name},
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def set_texture_set_resolution(
    width: int,
    height: int,
    texture_set_names: list[str] | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Set resolution for all or selected Texture Sets."""
    return _run_python_json(
        """
import substance_painter as sp

names = set(args.get("texture_set_names") or [])
targets = [item for item in sp.textureset.all_texture_sets() if not names or item.name() in names]
resolution = sp.textureset.Resolution(int(args["width"]), int(args["height"]))
sp.textureset.set_resolutions(targets, resolution)
result = {"updated": [item.name() for item in targets], "resolution": {"width": args["width"], "height": args["height"]}}
""",
        {"width": width, "height": height, "texture_set_names": texture_set_names},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def texture_set_details(
    texture_set_name: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Return detailed Texture Set data including meshes, channels, UV tiles, and mesh maps."""
    return _run_python_json(
        """
import substance_painter as sp

def enum_name(value):
    return getattr(value, "name", str(value))

def resource_id_dict(resource_id):
    if resource_id is None:
        return None
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

requested = args.get("texture_set_name")
texture_sets = [sp.textureset.TextureSet.from_name(requested)] if requested else sp.textureset.all_texture_sets()
items = []
for texture_set in texture_sets:
    resolution = texture_set.get_resolution()
    mesh_maps = {}
    for usage_name in dir(sp.textureset.MeshMapUsage):
        if usage_name.startswith("_"):
            continue
        usage = getattr(sp.textureset.MeshMapUsage, usage_name)
        try:
            mesh_maps[usage_name] = resource_id_dict(texture_set.get_mesh_map_resource(usage))
        except Exception:
            pass
    uv_tiles = []
    if texture_set.has_uv_tiles():
        uv_resolution_map = texture_set.get_uvtiles_resolution()
        for tile in texture_set.all_uv_tiles():
            tile_resolution = uv_resolution_map.get(tile, tile.get_resolution())
            uv_tiles.append({
                "u": tile.u,
                "v": tile.v,
                "resolution": {"width": tile_resolution.width, "height": tile_resolution.height},
                "mesh_names": tile.all_mesh_names(),
            })
    stacks = []
    for stack in texture_set.all_stacks():
        channels = []
        for channel_type, channel in stack.all_channels().items():
            channels.append({
                "type": enum_name(channel_type),
                "format": str(channel.format()),
                "label": channel.label(),
                "is_color": channel.is_color(),
                "is_floating": channel.is_floating(),
                "bit_depth": channel.bit_depth(),
            })
        stacks.append({"name": stack.name(), "root_path": str(stack), "channels": channels})
    items.append({
        "name": texture_set.name(),
        "is_layered_material": texture_set.is_layered_material(),
        "resolution": {"width": resolution.width, "height": resolution.height},
        "mesh_names": texture_set.all_mesh_names(),
        "has_uv_tiles": texture_set.has_uv_tiles(),
        "uv_tiles": uv_tiles,
        "mesh_maps": mesh_maps,
        "stacks": stacks,
    })
result = items[0] if requested else items
""",
        {"texture_set_name": texture_set_name},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def edit_stack_channel(
    action: str,
    texture_set_name: str,
    channel_type: str,
    stack_name: str = "",
    channel_format: str | None = None,
    label: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Add, edit, or remove a channel on a Texture Set stack."""
    return _run_python_json(
        """
import substance_painter as sp

def enum_value(enum_type, name):
    if hasattr(enum_type, name):
        return getattr(enum_type, name)
    available = [item for item in dir(enum_type) if not item.startswith("_")]
    raise ValueError(f"Unknown {enum_type.__name__} value {name!r}. Available: {available}")

stack = sp.textureset.Stack.from_name(args["texture_set_name"], args.get("stack_name") or "")
channel_type = enum_value(sp.textureset.ChannelType, args["channel_type"])
action = (args.get("action") or "").lower()
if action in {"add", "edit"}:
    if not args.get("channel_format"):
        raise ValueError("channel_format is required for add/edit")
    channel_format = enum_value(sp.textureset.ChannelFormat, args["channel_format"])
    if action == "add":
        channel = stack.add_channel(channel_type, channel_format, args.get("label"))
    else:
        stack.edit_channel(channel_type, channel_format, args.get("label"))
        channel = stack.get_channel(channel_type)
elif action == "remove":
    stack.remove_channel(channel_type)
    channel = None
else:
    raise ValueError("action must be 'add', 'edit', or 'remove'")

result = {
    "texture_set": args["texture_set_name"],
    "stack": stack.name(),
    "action": action,
    "channel_type": args["channel_type"],
    "channel": None if channel is None else {
        "format": str(channel.format()),
        "label": channel.label(),
        "is_color": channel.is_color(),
        "is_floating": channel.is_floating(),
        "bit_depth": channel.bit_depth(),
    },
}
""",
        {
            "action": action,
            "texture_set_name": texture_set_name,
            "stack_name": stack_name,
            "channel_type": channel_type,
            "channel_format": channel_format,
            "label": label,
        },
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def set_uv_tile_resolutions(
    texture_set_name: str,
    tiles: list[dict[str, int]],
    reset: bool = False,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Set or reset UV tile resolutions. Tiles use `u`, `v`, `width`, and `height` keys."""
    return _run_python_json(
        """
import substance_painter as sp

texture_set = sp.textureset.TextureSet.from_name(args["texture_set_name"])
requested = {(int(tile["u"]), int(tile["v"])): tile for tile in args.get("tiles", [])}
matched = []
if args.get("reset"):
    reset_tiles = []
    for tile in texture_set.all_uv_tiles():
        if (tile.u, tile.v) in requested:
            reset_tiles.append(tile)
            matched.append({"u": tile.u, "v": tile.v})
    texture_set.reset_uvtiles_resolution(reset_tiles)
else:
    resolutions = {}
    for tile in texture_set.all_uv_tiles():
        tile_args = requested.get((tile.u, tile.v))
        if tile_args is None:
            continue
        resolutions[tile] = sp.textureset.Resolution(int(tile_args["width"]), int(tile_args["height"]))
        matched.append({"u": tile.u, "v": tile.v, "width": int(tile_args["width"]), "height": int(tile_args["height"])})
    texture_set.set_uvtiles_resolution(resolutions)
result = {"texture_set": texture_set.name(), "reset": bool(args.get("reset")), "updated": matched}
""",
        {"texture_set_name": texture_set_name, "tiles": tiles, "reset": reset},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def set_mesh_map_resource(
    texture_set_name: str,
    usage: str,
    resource_url: str | None = None,
    resource_context: str | None = None,
    resource_name: str | None = None,
    resource_version: str | None = None,
    clear: bool = False,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Assign or clear a mesh map resource for a Texture Set."""
    return _run_python_json(
        """
import substance_painter as sp

def resource_id_dict(resource_id):
    if resource_id is None:
        return None
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

texture_set = sp.textureset.TextureSet.from_name(args["texture_set_name"])
usage = getattr(sp.textureset.MeshMapUsage, args["usage"])
if args.get("clear"):
    resource_id = None
elif args.get("resource_url"):
    resource_id = sp.resource.ResourceID.from_url(args["resource_url"])
else:
    resource_id = sp.resource.ResourceID(
        context=args["resource_context"],
        name=args["resource_name"],
        version=args.get("resource_version"),
    )
texture_set.set_mesh_map_resource(usage, resource_id)
result = {
    "texture_set": texture_set.name(),
    "usage": args["usage"],
    "resource": resource_id_dict(texture_set.get_mesh_map_resource(usage)),
}
""",
        {
            "texture_set_name": texture_set_name,
            "usage": usage,
            "resource_url": resource_url,
            "resource_context": resource_context,
            "resource_name": resource_name,
            "resource_version": resource_version,
            "clear": clear,
        },
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def search_resources(
    query: str,
    limit: int = 100,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Search Painter resources. Example query: `p:starter_assets/`."""
    return _run_python_json(
        """
import substance_painter as sp

def resource_id_dict(resource_id):
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

def resource_dict(resource):
    identifier = resource.identifier()
    data = {"identifier": resource_id_dict(identifier), "repr": repr(resource)}
    for attr in ["gui_name", "category", "type", "location", "tags", "usages", "internal_properties"]:
        try:
            value = getattr(resource, attr)()
            if attr in {"type", "location"}:
                value = str(value)
            elif attr == "usages":
                value = [str(item) for item in value]
            data[attr] = value
        except Exception:
            pass
    return data

resources = []
for resource in sp.resource.search(args["query"])[: int(args.get("limit") or 100)]:
    resources.append(resource_dict(resource))
result = resources
""",
        {"query": query, "limit": limit},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def retrieve_resource(
    resource_url: str | None = None,
    context: str | None = None,
    name: str | None = None,
    version: str | None = None,
    location: str = "library",
    limit: int = 20,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Retrieve resources by ResourceID URL, library context/name, project name, or session name."""
    return _run_python_json(
        """
import substance_painter as sp

def resource_id_from_args():
    if args.get("resource_url"):
        return sp.resource.ResourceID.from_url(args["resource_url"])
    location = (args.get("location") or "library").lower()
    if location == "project":
        return sp.resource.ResourceID.from_project(args["name"], args.get("version"))
    if location == "session":
        return sp.resource.ResourceID.from_session(args["name"], args.get("version"))
    return sp.resource.ResourceID(context=args["context"], name=args["name"], version=args.get("version"))

def resource_id_dict(resource_id):
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

def resource_dict(resource):
    data = {"identifier": resource_id_dict(resource.identifier()), "repr": repr(resource)}
    for attr in ["gui_name", "category", "type", "location", "tags", "usages", "internal_properties"]:
        try:
            value = getattr(resource, attr)()
            if attr in {"type", "location"}:
                value = str(value)
            elif attr == "usages":
                value = [str(item) for item in value]
            data[attr] = value
        except Exception:
            pass
    return data

identifier = resource_id_from_args()
resources = sp.resource.Resource.retrieve(identifier)[: int(args.get("limit") or 20)]
result = {"identifier": resource_id_dict(identifier), "resources": [resource_dict(resource) for resource in resources]}
""",
        {
            "resource_url": resource_url,
            "context": context,
            "name": name,
            "version": version,
            "location": location,
            "limit": limit,
        },
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def import_resource(
    file_path: str,
    usage: str,
    scope: str = "project",
    shelf_name: str | None = None,
    name: str | None = None,
    group: str | None = None,
    uuid: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Import a resource into the current project, session, or a shelf."""
    return _run_python_json(
        """
import substance_painter as sp

def resource_id_dict(resource_id):
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

usage = getattr(sp.resource.Usage, args["usage"])
scope = (args.get("scope") or "project").lower()
if scope == "project":
    resource = sp.resource.import_project_resource(args["file_path"], usage, args.get("name"), args.get("group"))
elif scope == "session":
    resource = sp.resource.import_session_resource(args["file_path"], usage, args.get("name"), args.get("group"))
elif scope == "shelf":
    if not args.get("shelf_name"):
        raise ValueError("shelf_name is required when scope='shelf'")
    resource = sp.resource.Shelf(args["shelf_name"]).import_resource(
        args["file_path"], usage, args.get("name"), args.get("group"), args.get("uuid")
    )
else:
    raise ValueError("scope must be 'project', 'session', or 'shelf'")
result = {"scope": scope, "identifier": resource_id_dict(resource.identifier()), "resource": repr(resource)}
""",
        {
            "file_path": file_path,
            "usage": usage,
            "scope": scope,
            "shelf_name": shelf_name,
            "name": name,
            "group": group,
            "uuid": uuid,
        },
        timeout=120,
        host=host,
        port=port,
    )


@mcp.tool()
def list_shelves(
    include_resources: bool = False,
    query: str = "",
    resource_limit: int = 50,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """List Painter shelves and optionally their resources."""
    return _run_python_json(
        """
import substance_painter as sp

def resource_id_dict(resource_id):
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

shelves = []
for shelf in sp.resource.Shelves.all():
    item = {
        "name": shelf.name(),
        "path": shelf.path(),
        "can_import_resources": shelf.can_import_resources(),
        "is_crawling": shelf.is_crawling(),
    }
    if args.get("include_resources"):
        resources = shelf.resources(args.get("query") or "")[: int(args.get("resource_limit") or 50)]
        item["resources"] = [resource_id_dict(resource.identifier()) for resource in resources]
    shelves.append(item)
result = shelves
""",
        {"include_resources": include_resources, "query": query, "resource_limit": resource_limit},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def shelf_action(
    action: str,
    name: str | None = None,
    path: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Add, remove, refresh, or check shelves."""
    return _run_python_json(
        """
import substance_painter as sp

action = (args.get("action") or "").lower()
if action == "add":
    shelf = sp.resource.Shelves.add(args["name"], args["path"])
    result = {"action": action, "name": shelf.name(), "path": shelf.path()}
elif action == "remove":
    sp.resource.Shelves.remove(args["name"])
    result = {"action": action, "name": args["name"]}
elif action == "refresh":
    sp.resource.Shelves.refresh_all()
    result = {"action": action}
elif action == "exists":
    result = {"action": action, "name": args["name"], "exists": sp.resource.Shelves.exists(args["name"])}
elif action == "user":
    shelf = sp.resource.Shelves.user_shelf()
    result = {"action": action, "name": shelf.name(), "path": shelf.path()}
elif action == "application":
    shelf = sp.resource.Shelves.application_shelf()
    result = {"action": action, "name": shelf.name(), "path": shelf.path()}
else:
    raise ValueError("action must be add, remove, refresh, exists, user, or application")
""",
        {"action": action, "name": name, "path": path},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def list_layer_stack_resources(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """List ResourceIDs referenced by layer stacks and mesh maps in the current project."""
    return _run_python_json(
        """
import substance_painter as sp

def resource_id_dict(resource_id):
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

result = [resource_id_dict(resource_id) for resource_id in sp.resource.list_layer_stack_resources()]
""",
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def update_layer_stack_resource(
    old_resource_url: str,
    new_resource_url: str | None = None,
    new_resource_context: str | None = None,
    new_resource_name: str | None = None,
    new_resource_version: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Replace compatible layer stack resources in the current project."""
    return _run_python_json(
        """
import substance_painter as sp

def resource_id_dict(resource_id):
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

old_id = sp.resource.ResourceID.from_url(args["old_resource_url"])
if args.get("new_resource_url"):
    new_id = sp.resource.ResourceID.from_url(args["new_resource_url"])
else:
    new_id = sp.resource.ResourceID(
        context=args["new_resource_context"],
        name=args["new_resource_name"],
        version=args.get("new_resource_version"),
    )
resources = sp.resource.Resource.retrieve(new_id)
if not resources:
    raise RuntimeError(f"No resource found for {new_id.url()}")
replaced = sp.resource.update_layer_stack_resource(old_id, resources[0])
result = {"old": resource_id_dict(old_id), "new": resource_id_dict(resources[0].identifier()), "replaced": [resource_id_dict(item) for item in replaced]}
""",
        {
            "old_resource_url": old_resource_url,
            "new_resource_url": new_resource_url,
            "new_resource_context": new_resource_context,
            "new_resource_name": new_resource_name,
            "new_resource_version": new_resource_version,
        },
        timeout=120,
        host=host,
        port=port,
    )


@mcp.tool()
def display_settings(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """Return display resources and tone mapping for the current project."""
    return _run_python_json(
        """
import substance_painter as sp

def resource_id_dict(resource_id):
    if resource_id is None:
        return None
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

settings = {
    "environment": resource_id_dict(sp.display.get_environment_resource()),
    "color_lut": resource_id_dict(sp.display.get_color_lut_resource()),
}
try:
    tone_mapping = sp.display.get_tone_mapping()
    settings["tone_mapping"] = getattr(tone_mapping, "name", str(tone_mapping))
except Exception as exc:
    settings["tone_mapping_error"] = f"{exc.__class__.__name__}: {exc}"
result = settings
""",
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def set_display_resource(
    kind: str,
    resource_url: str | None = None,
    resource_context: str | None = None,
    resource_name: str | None = None,
    resource_version: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Set the display environment map or color LUT resource."""
    return _run_python_json(
        """
import substance_painter as sp

def resource_id_dict(resource_id):
    if resource_id is None:
        return None
    return {
        "url": resource_id.url(),
        "context": getattr(resource_id, "context", None),
        "name": getattr(resource_id, "name", None),
        "version": getattr(resource_id, "version", None),
        "location": str(resource_id.location()) if hasattr(resource_id, "location") else None,
    }

if args.get("resource_url"):
    resource_id = sp.resource.ResourceID.from_url(args["resource_url"])
else:
    resource_id = sp.resource.ResourceID(
        context=args["resource_context"],
        name=args["resource_name"],
        version=args.get("resource_version"),
    )
kind = (args.get("kind") or "").lower()
if kind in {"environment", "env", "environment_map"}:
    sp.display.set_environment_resource(resource_id)
    current = sp.display.get_environment_resource()
elif kind in {"color_lut", "lut", "color_profile"}:
    sp.display.set_color_lut_resource(resource_id)
    current = sp.display.get_color_lut_resource()
else:
    raise ValueError("kind must be 'environment' or 'color_lut'")
result = {"kind": kind, "resource": resource_id_dict(current)}
""",
        {
            "kind": kind,
            "resource_url": resource_url,
            "resource_context": resource_context,
            "resource_name": resource_name,
            "resource_version": resource_version,
        },
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def set_tone_mapping(
    tone_mapping: str,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Set Painter display tone mapping by enum name, for example `ACES`."""
    return _run_python_json(
        """
import substance_painter as sp

value = getattr(sp.display.ToneMappingFunction, args["tone_mapping"])
sp.display.set_tone_mapping(value)
current = sp.display.get_tone_mapping()
result = {"tone_mapping": getattr(current, "name", str(current))}
""",
        {"tone_mapping": tone_mapping},
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def show_main_window(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """Focus the Substance 3D Painter main window."""
    return _run_python_json(
        """
import substance_painter as sp
sp.ui.show_main_window()
result = {"shown": True}
""",
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def ui_layout(
    action: str,
    mode: str = "Edition",
    layout_base64: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Get, set, or reset Painter UI layout. Layout data is returned as base64."""
    return _run_python_json(
        """
import base64
import substance_painter as sp

ui_mode = getattr(sp.ui.UIMode, args.get("mode") or "Edition")
action = (args.get("action") or "").lower()
if action == "get":
    layout = sp.ui.get_layout(ui_mode)
    result = {"action": action, "mode": args.get("mode"), "layout_base64": base64.b64encode(layout).decode("ascii")}
elif action == "set":
    if not args.get("layout_base64"):
        raise ValueError("layout_base64 is required for action='set'")
    restored = sp.ui.set_layout(base64.b64decode(args["layout_base64"]))
    result = {"action": action, "mode": getattr(restored, "name", str(restored))}
elif action == "reset":
    sp.ui.reset_layout(ui_mode)
    result = {"action": action, "mode": args.get("mode")}
else:
    raise ValueError("action must be 'get', 'set', or 'reset'")
""",
        {"action": action, "mode": mode, "layout_base64": layout_base64},
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def painter_log(
    message: str,
    severity: str = "info",
    channel: str | None = None,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Write a message to Painter's log."""
    return _run_python_json(
        """
import substance_painter as sp

severity = (args.get("severity") or "info").lower()
message = args["message"]
channel = args.get("channel")
if channel:
    enum_name = severity.upper()
    severity_value = getattr(sp.logging, enum_name)
    sp.logging.log(severity_value, channel, message)
elif severity == "info":
    sp.logging.info(message)
elif severity == "warning":
    sp.logging.warning(message)
elif severity == "error":
    sp.logging.error(message)
else:
    raise ValueError("severity must be info, warning, error, or a Severity enum name when channel is set")
result = {"logged": True, "severity": severity, "channel": channel}
""",
        {"message": message, "severity": severity, "channel": channel},
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def baking_common_parameters(
    timeout: float = 60.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Return common baking parameters through Painter's JavaScript API."""
    return execute_js("alg.baking.commonBakingParameters()", timeout=timeout, host=host, port=port)


@mcp.tool()
def set_baking_common_parameters(
    parameters: dict[str, Any],
    timeout: float = 60.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Set common baking parameters through Painter's JavaScript API."""
    code = f"alg.baking.setCommonBakingParameters({json.dumps(parameters)})"
    return execute_js(code, timeout=timeout, host=host, port=port)


@mcp.tool()
def baking_texture_set_parameters(
    texture_set_name: str,
    timeout: float = 60.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Return baking parameters for one Texture Set through Painter's JavaScript API."""
    code = f"alg.baking.textureSetBakingParameters({json.dumps(texture_set_name)})"
    return execute_js(code, timeout=timeout, host=host, port=port)


@mcp.tool()
def set_baking_texture_set_parameters(
    texture_set_name: str,
    parameters: dict[str, Any],
    timeout: float = 60.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Set baking parameters for one Texture Set through Painter's JavaScript API."""
    code = f"alg.baking.setTextureSetBakingParameters({json.dumps(texture_set_name)}, {json.dumps(parameters)})"
    return execute_js(code, timeout=timeout, host=host, port=port)


@mcp.tool()
def baking_curvature_method(
    timeout: float = 60.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Return the current curvature baking method through Painter's JavaScript API."""
    return execute_js("alg.baking.curvatureMethod()", timeout=timeout, host=host, port=port)


@mcp.tool()
def set_baking_curvature_method(
    method: str = "FromMesh",
    timeout: float = 60.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Set the curvature baking method through Painter's JavaScript API."""
    code = f"alg.baking.setCurvatureMethod({json.dumps(method)})"
    return execute_js(code, timeout=timeout, host=host, port=port)


@mcp.tool()
def bake_texture_set(
    texture_set_name: str,
    timeout: float = 600.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Bake mesh maps for one Texture Set through Painter's JavaScript API."""
    code = f"alg.baking.bake({json.dumps(texture_set_name)})"
    return execute_js(code, timeout=timeout, host=host, port=port)


@mcp.tool()
def bake_texture_sets(
    texture_set_names: list[str] | None = None,
    timeout: float = 1200.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Bake mesh maps for selected Texture Sets, or all Texture Sets when no names are provided."""
    return _run_python_json(
        """
import json
import substance_painter as sp

names = args.get("texture_set_names")
if not names:
    names = [texture_set.name() for texture_set in sp.textureset.all_texture_sets()]
results = []
for name in names:
    script = f"alg.baking.bake({json.dumps(name)})"
    results.append({"texture_set": name, "result": sp.js.evaluate(script)})
result = results
""",
        {"texture_set_names": texture_set_names},
        timeout=timeout,
        host=host,
        port=port,
    )


@mcp.tool()
def select_baking_high_definition_meshes(
    timeout: float = 60.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Open Painter's high-definition mesh selector through the baking JavaScript API."""
    return execute_js("alg.baking.selectHighDefinitionMeshes()", timeout=timeout, host=host, port=port)


@mcp.tool()
def select_baking_cage_mesh(
    timeout: float = 60.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Open Painter's cage mesh selector through the baking JavaScript API."""
    return execute_js("alg.baking.selectCageMesh()", timeout=timeout, host=host, port=port)


@mcp.tool()
def execute_baking_js(
    code: str,
    timeout: float = 120.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Execute Painter JavaScript intended for `alg.baking.*` workflows."""
    return execute_js(code, timeout=timeout, host=host, port=port)


@mcp.tool()
def insert_layer(
    layer_type: str = "fill",
    name: str | None = None,
    texture_set_names: list[str] | None = None,
    stack_name: str = "",
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Insert a fill, paint, or group layer using `substance_painter.layerstack` when available."""
    return _run_python_json(
        """
import substance_painter as sp
import substance_painter.layerstack as layerstack

layer_type = (args.get("layer_type") or "fill").lower()
insert_functions = {
    "fill": "insert_fill",
    "paint": "insert_paint",
    "group": "insert_group",
}
if layer_type not in insert_functions:
    raise ValueError(f"layer_type must be one of {sorted(insert_functions)}")
function_name = insert_functions[layer_type]
if not hasattr(layerstack, function_name):
    raise RuntimeError(f"Painter layerstack API has no {function_name}()")

names = set(args.get("texture_set_names") or [])
created = []
for texture_set in sp.textureset.all_texture_sets():
    if names and texture_set.name() not in names:
        continue
    stack = sp.textureset.Stack.from_name(texture_set.name(), args.get("stack_name") or "")
    position = layerstack.InsertPosition.from_textureset_stack(stack)
    node = getattr(layerstack, function_name)(position)
    if args.get("name") and hasattr(node, "set_name"):
        node.set_name(args["name"])
    created.append({
        "texture_set": texture_set.name(),
        "stack": stack.name(),
        "uid": node.uid() if hasattr(node, "uid") else None,
        "repr": repr(node),
    })
result = created
""",
        {
            "layer_type": layer_type,
            "name": name,
            "texture_set_names": texture_set_names,
            "stack_name": stack_name,
        },
        timeout=60,
        host=host,
        port=port,
    )


@mcp.tool()
def selected_layers(host: str | None = None, port: int | None = None) -> dict[str, Any]:
    """Return selected layer stack nodes when `substance_painter.layerstack` is available."""
    return _run_python_json(
        """
import substance_painter as sp
import substance_painter.layerstack as layerstack

stack = sp.textureset.get_active_stack()
items = []
for node in layerstack.get_selected_nodes(stack):
    item = {
        "uid": node.uid() if hasattr(node, "uid") else None,
        "type": str(node.get_type()) if hasattr(node, "get_type") else type(node).__name__,
        "repr": repr(node),
    }
    if hasattr(node, "get_name"):
        item["name"] = node.get_name()
    items.append(item)
result = {"texture_set": stack.material().name(), "stack": stack.name(), "nodes": items}
""",
        timeout=30,
        host=host,
        port=port,
    )


@mcp.tool()
def export_textures(
    export_path: str,
    root_paths: list[str] | None = None,
    preset_context: str = "starter_assets",
    preset_name: str = "PBR Metallic Roughness",
    file_format: str | None = "png",
    bit_depth: str | None = "8",
    padding_algorithm: str = "infinite",
    export_shader_params: bool = False,
    dry_run: bool = False,
    timeout: float = 300.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Export project textures using a built-in or library export preset."""
    return _run_python_json(
        """
import substance_painter as sp

if args.get("root_paths"):
    export_list = [{"rootPath": path} for path in args["root_paths"]]
else:
    export_list = []
    for texture_set in sp.textureset.all_texture_sets():
        for stack in texture_set.all_stacks():
            export_list.append({"rootPath": str(stack)})

export_preset = sp.resource.ResourceID(context=args["preset_context"], name=args["preset_name"])
parameters = {"paddingAlgorithm": args["padding_algorithm"]}
if args.get("file_format") is not None:
    parameters["fileFormat"] = args["file_format"]
if args.get("bit_depth") is not None:
    parameters["bitDepth"] = str(args["bit_depth"])

config = {
    "exportShaderParams": bool(args.get("export_shader_params")),
    "exportPath": args["export_path"],
    "defaultExportPreset": export_preset.url(),
    "exportList": export_list,
    "exportParameters": [{"parameters": parameters}],
}

if args.get("dry_run"):
    to_export = sp.export.list_project_textures(config)
    result = {"config": config, "textures": {str(key): value for key, value in to_export.items()}}
else:
    export_result = sp.export.export_project_textures(config)
    result = {
        "config": config,
        "status": str(export_result.status),
        "message": export_result.message,
        "textures": {str(key): value for key, value in export_result.textures.items()},
    }
""",
        {
            "export_path": export_path,
            "root_paths": root_paths,
            "preset_context": preset_context,
            "preset_name": preset_name,
            "file_format": file_format,
            "bit_depth": bit_depth,
            "padding_algorithm": padding_algorithm,
            "export_shader_params": export_shader_params,
            "dry_run": dry_run,
        },
        timeout=timeout,
        host=host,
        port=port,
    )


@mcp.tool()
def export_textures_with_config(
    config: dict[str, Any],
    dry_run: bool = False,
    timeout: float = 300.0,
    host: str | None = None,
    port: int | None = None,
) -> dict[str, Any]:
    """Export textures with a raw Painter export JSON configuration."""
    return _run_python_json(
        """
import substance_painter as sp

config = args["config"]
if args.get("dry_run"):
    to_export = sp.export.list_project_textures(config)
    result = {"textures": {str(key): value for key, value in to_export.items()}}
else:
    export_result = sp.export.export_project_textures(config)
    result = {
        "status": str(export_result.status),
        "message": export_result.message,
        "textures": {str(key): value for key, value in export_result.textures.items()},
    }
""",
        {"config": config, "dry_run": dry_run},
        timeout=timeout,
        host=host,
        port=port,
    )


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
