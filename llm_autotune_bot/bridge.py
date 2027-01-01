"""Dependency-free, newline-delimited JSON-RPC and MCP stdio transport."""

import json
import os
import sys

from . import __version__
from .app_control_v1 import ACTIONS, Control


def schema(**fields):
    props = {}
    required = []
    for raw, value in fields.items():
        key = raw.rstrip("_")
        if not raw.endswith("_"):
            required.append(key)
        props[key] = {"type": "string", "enum": list(value)} if isinstance(value, (list, tuple)) else {"type": value}
    return {"type": "object", "properties": props, "required": required, "additionalProperties": False}


def check(spec, params):
    if not isinstance(params, dict) or set(params) - spec["properties"].keys() or set(spec["required"]) - params.keys():
        raise ValueError("Unexpected or missing arguments")
    for key, value in params.items():
        prop = spec["properties"][key]
        if type(value) is not {"string": str, "integer": int, "boolean": bool}[prop["type"]]:
            raise ValueError("Invalid type for " + key)
        if isinstance(value, str) and (not value.strip() or len(value) > 32000 or "\0" in value):
            raise ValueError("Invalid text for " + key)
        if "enum" in prop and value not in prop["enum"]:
            raise ValueError("Unsupported value for " + key)


class Bridge:
    def __init__(self, prefix, routes):
        self.prefix = prefix
        self.stack = [routes[0]]
        self.actions = {}
        self.v1 = Control(
            "llm-autotune-bot",
            __version__,
            prefix,
            routes,
            self.call,
            scope="desktop" if os.getenv("APP_CONTROL_NAVIGATION") == "desktop" else "session",
        )
        self.add(
            "ui.state",
            "Read this control session's route and available destinations.",
            schema(),
            lambda: dict(route=self.stack[-1], routes=routes, depth=len(self.stack)),
        )
        self.add(
            "ui.navigate",
            "Select a control page without executing a task.",
            schema(route=routes),
            self.navigate,
            "navigation",
        )
        self.add("ui.back", "Return one level within the control session.", schema(), self.back, "navigation")

    def navigate(self, route):
        if self.stack[-1] != route:
            self.stack.append(route)
            self.stack = self.stack[-64:]
        return dict(route=route)

    def back(self):
        if len(self.stack) > 1:
            self.stack.pop()
        return dict(route=self.stack[-1])

    def add(self, key, description, spec, fn, effect="read"):
        name = self.prefix + "_" + key.replace(".", "__").replace("-", "_")
        self.actions[key] = (
            dict(
                name=name,
                description=description,
                inputSchema=spec,
                annotations=dict(
                    readOnlyHint=effect in ("read", "online"),
                    openWorldHint=effect in ("online", "download"),
                    destructiveHint=False,
                    idempotentHint=effect == "read",
                ),
            ),
            fn,
            effect,
        )

    def listing(self):
        return [dict(id=k, effect=e, **t) for k, (t, _, e) in self.actions.items()]

    def call(self, key, params, remote=False):
        if remote and key == "studio.configure":
            raise ValueError("Host-only configuration. Set LLM_MODEL_HOME, LLAMA_SERVER or LLM_SSDIAG_REPORT on the host.")
        if key not in self.actions:
            raise ValueError("Unknown command")
        spec, fn, effect = self.actions[key]
        check(spec["inputSchema"], params)
        if self.v1.scope == "desktop" and key in ("ui.navigate", "ui.back", "ui.state"):
            from .desktop_session import desktop

            return desktop(self.prefix, key, params)
        if effect not in ("read", "navigation", "online"):
            confirmation = "confirmed" if key == "app.update.install" else "confirm"
            if not params.get(confirmation):
                raise ValueError(f"Explicit {confirmation}=true required")
            if remote and key not in os.environ.get(self.prefix.upper() + "_ALLOW", "").split(","):
                raise ValueError("Command disabled by operator")
            params = {k: v for k, v in params.items() if k != "confirm"}
        return fn(**params)

    def respond(self, req):
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
            return dict(jsonrpc="2.0", id=None, error=dict(code=-32600, message="Invalid request"))
        if "id" not in req:
            return None
        response = {"jsonrpc": "2.0", "id": req["id"]}
        method = req["method"]
        p = req.get("params", {})
        try:
            if not isinstance(p, dict):
                raise ValueError("Object parameters required")
            if method == "initialize":
                ver = p.get("protocolVersion")
                result = dict(
                    protocolVersion=ver if ver in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25") else "2025-06-18",
                    capabilities={"tools": {}},
                    serverInfo=dict(name=self.prefix, version="1.0"),
                )
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = dict(tools=[v[0] for v in self.actions.values()] + list(self.v1.tools()))
            elif method == "commands.schema" and p.get("command") in ACTIONS:
                result = self.v1.schema(p["command"])
            elif method == "command.execute" and p.get("command") in ACTIONS:
                result = self.v1.execute(p["command"], p.get("arguments", {}), remote=True)
            elif method == "tools/call" and p.get("name") in self.v1.names:
                result = self.v1.mcp(p)
            elif method == "commands.list":
                result = self.listing()
            elif method == "commands.schema":
                result = self.actions[p["command"]][0]["inputSchema"]
            elif method == "command.execute":
                result = self.call(p["command"], p.get("arguments", {}), True)
            elif method == "tools/call":
                key = next((k for k, v in self.actions.items() if v[0]["name"] == p["name"]), None)
                if key is None:
                    raise ValueError("Unknown tool")
                try:
                    value = self.call(key, p.get("arguments", {}), True)
                    result = dict(
                        content=[dict(type="text", text=json.dumps(value, ensure_ascii=False, allow_nan=False))],
                        structuredContent=value if isinstance(value, dict) else {"value": value},
                        isError=False,
                    )
                except Exception as err:
                    result = dict(content=[dict(type="text", text=str(err))], isError=True)
            else:
                return dict(response, error=dict(code=-32601, message="Unknown method"))
            return dict(response, result=result)
        except Exception as err:
            return dict(response, error=dict(code=-32602, message=str(err)))

    def serve(self):
        for line in sys.stdin.buffer:
            try:
                response = self.respond(json.loads(line))
                if response is None:
                    continue
                payload = json.dumps(response, allow_nan=False)
            except (ValueError, RecursionError):
                payload = '{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"Parse error"}}'
            print(payload, flush=True)

    def cli(self, args, entry):
        status = self.v1.cli(args)
        if status is not None:
            return status
        if args in (["mcp"], ["json"]):
            self.serve()
            return 0
        if args == ["commands"]:
            value = self.listing()
        elif args in (["mcp-config"], ["mcp-config", "--namespaced"]):
            server = {"command": sys.executable, "args": [*entry, "mcp"]}
            if os.getenv("APP_CONTROL_DESKTOP_EXE"):
                server = {"command": os.environ["APP_CONTROL_DESKTOP_EXE"], "args": ["--cli", "mcp"]}
            if "--namespaced" in args:
                server["env"] = {self.prefix.upper() + "_V1_NAMESPACED": "1"}
            value = {"mcpServers": {self.prefix: server}}
        elif len(args) == 2 and args[0] == "schema":
            value = self.actions[args[1]][0]["inputSchema"]
        elif len(args) in (2, 3) and args[0] == "call":
            value = self.call(args[1], json.loads(args[2]) if len(args) == 3 else {})
        else:
            raise ValueError("Use commands, schema NAME, call NAME [JSON], mcp-config, json or mcp")
        print(json.dumps(value, indent=2, allow_nan=False))
        return 0
