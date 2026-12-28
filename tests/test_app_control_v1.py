"""Exercise the public CLI and stdio transports against synthetic loopback data."""

import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ["-m", "llm_autotune_bot"]
PREFIX = "LLM"


class AppControlV1Tests(unittest.TestCase):
    def setUp(self):
        self.env = dict(os.environ, APP_CONTROL_GPU_POLICY="standalone")
        self.env.pop(PREFIX + "_V1_NAMESPACED", None)
        self.env.update({PREFIX + "_V1_MODEL_PORT": "", PREFIX + "_ALLOW": "", PREFIX + "_V1_MODEL_NAME": "fixture"})

    def process(self, *args, data="", code=0):
        run = subprocess.run(
            [sys.executable, "-B", *ENTRY, *args],
            cwd=ROOT,
            env=self.env,
            input=data.encode("utf-8"),
            capture_output=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(run.returncode, code, run.stderr[:300])
        if args[0] == "mcp-config":
            return [json.loads(run.stdout)]
        return [json.loads(line) for line in run.stdout.splitlines()]

    def stdio(self, *requests, mode="mcp"):
        data = "".join(json.dumps(dict(jsonrpc="2.0", id=i, method=m, params=p)) + "\n" for i, (m, p) in enumerate(requests))
        responses = self.process(mode, data=data)
        self.assertEqual([r["id"] for r in responses], list(range(len(requests))))
        return [r["result"] for r in responses]

    def test_discovery_and_navigation(self):
        (caps,) = self.process("capabilities")
        self.assertTrue(caps["ok"])
        self.assertIsNone(caps["error"])
        self.assertEqual(caps["result"]["protocolVersion"], "1.0")
        tools = self.process("schema")[0]["result"]["tools"]
        self.assertEqual(len(tools), 8)
        pairs = {a["cli"]: a["mcp"] for a in caps["result"]["actions"]}
        self.assertEqual(pairs, {item["name"].replace("_", "-"): item["name"] for item in tools})
        init, listing, result, invalid = self.stdio(
            ("initialize", {"protocolVersion": "2025-06-18"}),
            ("tools/list", {}),
            ("tools/call", {"name": "capabilities"}),
            ("tools/call", {"name": "ui_navigate", "arguments": {"route": "not-a-route"}}),
        )
        self.assertIn("tools", init["capabilities"])
        self.assertEqual(result["structuredContent"], caps)
        self.assertEqual(json.loads(result["content"][0]["text"]), caps)
        self.assertEqual([t for t in listing["tools"] if t["name"] in pairs.values()], tools)
        self.assertEqual(invalid["structuredContent"]["errorCode"], "INVALID_ARGUMENTS")
        self.assertTrue(invalid["isError"])
        self.assertEqual(self.stdio(("command.execute", {"command": "capabilities"}), mode="json"), [caps])

    def test_session_back_and_current_route(self):
        navigate, current, back = self.stdio(
            ("tools/call", {"name": "ui_navigate", "arguments": {"route": "models"}}),
            ("tools/call", {"name": "ui_current"}),
            ("tools/call", {"name": "ui_back"}),
        )
        self.assertEqual(navigate["structuredContent"]["result"]["route"], "models")
        self.assertEqual(current["structuredContent"]["result"]["scope"], "session")
        self.assertEqual(back["structuredContent"]["result"]["route"], "home")

    def test_namespaced_client_config(self):
        (config,) = self.process("mcp-config", "--namespaced")
        (server,) = config["mcpServers"].values()
        self.assertEqual(server["env"], {PREFIX + "_V1_NAMESPACED": "1"})
        self.env.update(server["env"])
        prefix = PREFIX.lower() + "__"
        listing, tool = self.stdio(("tools/list", {}), ("tools/call", {"name": prefix + "capabilities"}))
        self.assertNotIn("capabilities", {item["name"] for item in listing["tools"]})
        pairs = tool["structuredContent"]["result"]["actions"]
        self.assertEqual(len(pairs), 8)
        self.assertTrue(all(item["mcp"].startswith(prefix) for item in pairs))

    def test_no_implicit_inference(self):
        self.assertEqual(self.process("model-list")[0]["result"], {"configured": False, "models": []})
        self.assertEqual(self.process("model-answer", "-", data="Test", code=1)[0]["errorCode"], "MODEL_NOT_CONFIGURED")
        denied, invalid = self.stdio(
            ("tools/call", {"name": "model_answer", "arguments": {"text": "Test"}}),
            ("tools/call", {"name": "model_summary", "arguments": {"text": "Test", "port": 5000}}),
        )
        self.assertEqual(denied["structuredContent"]["errorCode"], "NOT_ALLOWED")
        self.assertEqual(invalid["structuredContent"]["errorCode"], "INVALID_ARGUMENTS")

    def test_managed_routing(self):
        from unittest.mock import patch

        from llm_autotune_bot.app_control_v1 import Control

        control = Control("fixture", "1", PREFIX.lower(), [], None)
        env = {PREFIX + "_V1_MODEL_PORT": "8091"}
        with patch.dict(os.environ, env, clear=True), patch("http.client.HTTPConnection") as connect:
            conn = connect.return_value
            for status, code in [(429, "MODEL_BUSY"), (503, "MODEL_UNAVAILABLE"), (500, "MODEL_HTTP_ERROR")]:
                conn.getresponse.return_value.status = status
                self.assertEqual(control.model("model-answer", "test")["errorCode"], code)
                self.assertEqual(json.loads(conn.request.call_args.args[2])["model"], "auto")
                connect.assert_called_with("127.0.0.1", 8091, timeout=120)
            os.environ[PREFIX + "_V1_MODEL_NAME"] = "unverified"
            self.assertEqual(control.model("model-answer", "test")["errorCode"], "MODEL_UNAVAILABLE")
            os.environ["APP_CONTROL_GPU_POLICY"] = "managed"
            os.environ[PREFIX + "_V1_MODEL_PORT"] = "8080"
            self.assertEqual(control.model("model-list", "")["errorCode"], "INVALID_CONFIGURATION")
            self.assertEqual(conn.request.call_count, 3)

    def test_local_model_parity(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def reply(self, value):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(value).encode())

            def do_GET(self):
                seen.append(self.path)
                self.reply({"data": [{"id": "fixture"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path, body))
                self.reply({"choices": [{"message": {"content": "Übung"}}]})

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            self.env[PREFIX + "_V1_MODEL_PORT"] = str(server.server_port)
            self.env[PREFIX + "_ALLOW"] = "model-answer,model-summary"
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                self.assertEqual(self.process("model-list")[0]["result"]["models"], ["fixture"])
                self.assertEqual(seen, ["/v1/models"])
                for action in ("model-answer", "model-summary"):
                    prompt = "Grüße\nTest"
                    (value,) = self.process(action, "-", data=prompt)
                    (tool,) = self.stdio(("tools/call", {"name": action.replace("-", "_"), "arguments": {"text": prompt}}))
                    self.assertFalse(tool["isError"])
                    self.assertEqual(value, tool["structuredContent"])
                    self.assertEqual(value["result"], {"model": "fixture", "text": "Übung"})
                    self.assertEqual(seen[-2], seen[-1])
                    path, body = seen[-1]
                    self.assertEqual(path, "/v1/chat/completions")
                    self.assertEqual(set(body), {"model", "messages", "stream", "max_tokens"})
                    self.assertEqual(body["messages"][-1], {"role": "user", "content": prompt})
                    self.assertEqual(len(body["messages"]), 2 if action == "model-summary" else 1)
            finally:
                server.shutdown()
                thread.join()
