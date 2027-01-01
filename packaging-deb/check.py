"""Smoke-test an extracted .deb without scripts, system services, or the operator's home."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def test(path):
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        subprocess.run(["dpkg-deb", "-x", str(path), temp], check=True)
        exe, = (stage / "usr/bin").iterdir()
        home = stage / "home"
        home.mkdir()

        def run(*args, input_data=""):
            return subprocess.run(
                [str(exe), *args], input=input_data, text=True,
                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", "HOME": str(home)},
                cwd=home, capture_output=True, timeout=60, check=True,
            ).stdout

        if not json.loads(run("commands")):
            raise ValueError("Empty command list")
        messages = [
            dict(jsonrpc="2.0", id=1, method="initialize", params={
                "protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "package-check", "version": "1"},
            }),
            dict(jsonrpc="2.0", method="notifications/initialized"),
            dict(jsonrpc="2.0", id=2, method="tools/list", params={}),
            dict(jsonrpc="2.0", id=3, method="tools/call", params={
                "name": "capabilities", "arguments": {},
            }),
        ]
        output=run("mcp",input_data="".join(json.dumps(m)+"\n" for m in messages))
        responses={r["id"]:r["result"] for r in map(json.loads,output.splitlines())}
        names=[t["name"] for t in responses[2]["tools"]]
        if "capabilities" not in names or responses[3].get("isError") or not responses[3].get("content"):
            raise ValueError("MCP tool failed")
        print(exe.name, responses[1]["serverInfo"]["name"], len(names), "tools, CLI and MCP passed")


if __name__=="__main__":
    test(Path(sys.argv[1]))
