from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class PainterRemoteError(RuntimeError):
    """Raised when Painter's Remote Scripting endpoint cannot be reached."""


class PainterScriptError(PainterRemoteError):
    """Raised when Painter reports a script execution error."""


@dataclass(frozen=True)
class PainterConfig:
    host: str = os.environ.get("SUBSTANCE_PAINTER_HOST", "127.0.0.1")
    port: int = int(os.environ.get("SUBSTANCE_PAINTER_PORT", "60041"))
    timeout: float = float(os.environ.get("SUBSTANCE_PAINTER_TIMEOUT", "120"))

    @property
    def run_url(self) -> str:
        return f"http://{self.host}:{self.port}/run.json"


def default_painter_path() -> str:
    candidates = [
        os.environ.get("SUBSTANCE_PAINTER_EXE", ""),
        r"C:\Program Files\Adobe\Adobe Substance 3D Painter\Adobe Substance 3D Painter.exe",
        r"C:\Program Files\Adobe\Adobe Substance 3D Painter 2026\Adobe Substance 3D Painter.exe",
        r"C:\Program Files\Adobe\Adobe Substance 3D Painter 2025\Adobe Substance 3D Painter.exe",
        r"C:\Program Files\Adobe\Adobe Substance 3D Painter 2024\Adobe Substance 3D Painter.exe",
        "Adobe Substance 3D Painter.exe",
    ]
    for candidate in candidates:
        if candidate and (candidate.endswith(".exe") and Path(candidate).exists() or candidate == "Adobe Substance 3D Painter.exe"):
            return candidate
    return "Adobe Substance 3D Painter.exe"


class PainterClient:
    def __init__(self, config: PainterConfig | None = None) -> None:
        self.config = config or PainterConfig()

    def check_connection(self, timeout: float | None = None) -> dict[str, Any]:
        try:
            with socket.create_connection((self.config.host, self.config.port), timeout=timeout or 5):
                return {"ok": True, "host": self.config.host, "port": self.config.port}
        except OSError as exc:
            raise PainterRemoteError(
                f"Substance Painter Remote Scripting is not reachable at {self.config.host}:{self.config.port}. "
                "Start Painter with --enable-remote-scripting."
            ) from exc

    def execute(self, script: str, language: str = "python", timeout: float | None = None) -> Any:
        language = language.lower()
        if language not in {"python", "js"}:
            raise ValueError("language must be 'python' or 'js'")

        encoded = base64.b64encode(script.encode("utf-8")).decode("utf-8")
        body = json.dumps({language: encoded}).encode("utf-8")
        request = urllib.request.Request(
            self.config.run_url,
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.config.timeout) as response:
                data = response.read()
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            raise PainterRemoteError(f"Painter returned HTTP {exc.code}: {text}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise PainterRemoteError(f"Painter Remote Scripting request failed: {exc}") from exc

        return self._decode_response(data, language)

    def execute_python(self, script: str, timeout: float | None = None) -> str:
        value = self.execute(script, "python", timeout=timeout)
        return "" if value is None else str(value)

    def execute_js(self, script: str, timeout: float | None = None) -> Any:
        return self.execute(script, "js", timeout=timeout)

    def execute_python_json(
        self,
        code: str,
        arguments: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        raw = self.execute_python(_wrap_python_json(code, arguments or {}), timeout=timeout)
        return _parse_json_result(raw)

    def wait_until_ready(self, timeout: float = 30.0, interval: float = 0.5) -> dict[str, Any]:
        deadline = time.time() + timeout
        last_error: Exception | None = None
        while time.time() < deadline:
            try:
                self.check_connection(timeout=min(interval, 1.0))
                version = self.execute_js("alg.version.painter", timeout=5)
                return {"ok": True, "host": self.config.host, "port": self.config.port, "version": version}
            except Exception as exc:  # noqa: BLE001 - final connection error is surfaced below.
                last_error = exc
                time.sleep(interval)
        raise PainterRemoteError(f"Painter did not become ready within {timeout:.1f}s: {last_error}")

    @staticmethod
    def _decode_response(data: bytes, language: str) -> Any:
        text = data.decode("utf-8", errors="replace").rstrip()
        if language == "js":
            try:
                value = json.loads(text)
            except json.JSONDecodeError:
                value = text
            if isinstance(value, dict) and "error" in value:
                raise PainterScriptError(str(value["error"]))
            return value

        if not text:
            return ""
        try:
            value = json.loads(text)
        except json.JSONDecodeError:
            return text
        if isinstance(value, dict) and "error" in value:
            raise PainterScriptError(str(value["error"]))
        return value


def launch_painter_process(
    painter_path: str | None = None,
    project_file: str | None = None,
    extra_args: list[str] | None = None,
) -> subprocess.Popen[bytes]:
    exe = painter_path or default_painter_path()
    command = [exe, "--enable-remote-scripting"]
    if project_file:
        command.append(project_file)
    if extra_args:
        command.extend(extra_args)

    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP

    return subprocess.Popen(  # noqa: S603 - executable is explicit MCP input.
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )


def _wrap_python_json(code: str, arguments: dict[str, Any]) -> str:
    args_literal = repr(json.dumps(arguments, ensure_ascii=False))
    helper = r"""
def _codex_mcp_run(_codex_user_code, _codex_args_json):
    import json as _codex_json
    import traceback as _codex_traceback
    from pathlib import Path as _CodexPath
    for _codex_module_name in (
        "substance_painter.display",
        "substance_painter.event",
        "substance_painter.export",
        "substance_painter.js",
        "substance_painter.logging",
        "substance_painter.project",
        "substance_painter.resource",
        "substance_painter.textureset",
        "substance_painter.ui",
    ):
        try:
            __import__(_codex_module_name)
        except Exception:
            pass

    def _codex_json_safe(value, depth=0):
        if depth > 8:
            return repr(value)
        if value is None or isinstance(value, (bool, int, float, str)):
            return value
        if isinstance(value, _CodexPath):
            return str(value)
        if isinstance(value, (list, tuple, set)):
            return [_codex_json_safe(item, depth + 1) for item in value]
        if isinstance(value, dict):
            return {str(key): _codex_json_safe(item, depth + 1) for key, item in value.items()}
        if hasattr(value, "name") and callable(value.name):
            try:
                return {"type": value.__class__.__name__, "name": value.name(), "repr": repr(value)}
            except Exception:
                pass
        if hasattr(value, "uid") and callable(value.uid):
            try:
                return {"type": value.__class__.__name__, "uid": value.uid(), "repr": repr(value)}
            except Exception:
                pass
        try:
            _codex_json.dumps(value)
            return value
        except TypeError:
            return repr(value)

    try:
        _codex_args = _codex_json.loads(_codex_args_json)
        _codex_globals = globals()
        _codex_locals = {"args": _codex_args}
        exec(_codex_user_code, _codex_globals, _codex_locals)
        _codex_result = _codex_locals.get("result", _codex_globals.get("result"))
        _codex_payload = {"ok": True, "result": _codex_json_safe(_codex_result)}
    except BaseException as _codex_exc:
        _codex_payload = {
            "ok": False,
            "error": f"{_codex_exc.__class__.__name__}: {_codex_exc}",
            "traceback": _codex_traceback.format_exc(),
        }
    return _codex_json.dumps(_codex_payload, ensure_ascii=False)
""".strip()
    return f"(__import__('builtins').exec({helper!r}, globals(), globals()), _codex_mcp_run({code!r}, {args_literal}))[1]"


def _parse_json_result(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if not text:
        return {"ok": False, "error": "Painter returned no JSON payload", "raw": raw}

    for candidate in (text, _extract_last_json_object(text)):
        if not candidate:
            continue
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                pass
        if isinstance(value, dict):
            return value
        return {"ok": True, "result": value}

    return {"ok": False, "error": "Could not decode JSON payload from Painter", "raw": raw}


def _extract_last_json_object(text: str) -> str | None:
    end = text.rfind("}")
    if end < 0:
        return None
    depth = 0
    for index in range(end, -1, -1):
        char = text[index]
        if char == "}":
            depth += 1
        elif char == "{":
            depth -= 1
            if depth == 0:
                return text[index : end + 1]
    return None
