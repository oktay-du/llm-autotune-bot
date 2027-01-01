#!/usr/bin/env python3
"""Index declared interfaces without running any command, model or service."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/reference/FEATURES.md"
DEFAULT = ROOT / "quality-reports" / "feature-inventory.json"


def revision(ref):
    if not (ROOT / ".git").exists() or not ref:
        return None
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--verify", "--end-of-options", ref + "^{commit}"],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def command(spec, action, native, effects):
    return {
        "id": action,
        "cli": (("call " if native else "") + action),
        "mcp": spec["name"],
        "description": spec["description"],
        "inputSchema": spec["inputSchema"],
        "annotations": spec["annotations"],
        "effects": effects,
    }


ENTRY = "python -m llm_autotune_bot"
sys.path.insert(0, str(ROOT))


def collect():
    import ast

    from llm_autotune_bot.control import build
    from llm_autotune_bot.desktop_ui import SECTIONS

    app = build()
    source = ROOT / "llm_autotune_bot/cli.py"
    flags = []
    for call in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "add_argument" and call.args):
            continue
        for arg in call.args:
            if isinstance(arg, ast.Constant) and str(arg.value).startswith("-"):
                row = {"id": arg.value}
                for opt in call.keywords:
                    if opt.arg in ("choices", "help", "action"):
                        try:
                            row[opt.arg] = ast.literal_eval(opt.value)
                        except (ValueError, TypeError):
                            pass
                flags.append(row)
    if not flags:
        raise ValueError("No CLI flags found")
    return bridge_features(
        app, {"cli_options": flags, "studio_pages": [{"id": key, "title": name, "description": desc} for key, name, desc in SECTIONS]}
    )


def bridge_features(app, extra):
    commands = [command(t, t["id"], True, [t["effect"]]) for t in app.listing()]
    return app.v1, {"commands": commands, **extra}, len(app.actions) + len(app.v1.names)


def build_inventory(base_ref="origin/main"):
    control, features, expected = collect()
    for spec in control.tools():
        action = control.names[spec["name"]]
        name = spec["name"].removeprefix(control.prefix + "__")
        row = command(dict(spec, name=name), action, False, [])
        row["namespaced_mcp"] = control.prefix + "__" + name
        features["commands"].append(row)
    features["ui_routes"] = [{"id": route} for route in control.routes]
    for group, rows in features.items():
        rows.sort(key=lambda row: row["id"])
        ids = {row["id"] for row in rows}
        if len(ids) != len(rows) or not all(ids):
            raise ValueError(f"Missing or duplicate identifiers in {group}")
    aliases = features.get("mcp_aliases", [])
    for key in ("mcp", "namespaced_mcp"):
        names = [c.get(key, c["mcp"]) for c in features["commands"]] + [a["id"] for a in aliases]
        if len(names) != expected or len(set(names)) != expected:
            raise ValueError(f"Missing or ambiguous {key} names")
    return {
        "schema_version": 2,
        "app": control.prefix,
        "version": control.version,
        "cli": ENTRY,
        "generated_on_sha": revision("HEAD"),
        "base_sha": revision(base_ref),
        "counts": {k: len(v) for k, v in features.items()},
        "features": features,
    }


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def cell(value):
    return " ".join(str(value).split()).replace("|", r"\|").replace("<", "&lt;").replace(">", "&gt;")


def markdown(inv):
    features = inv["features"]
    fingerprint = hashlib.sha256(encode(features).encode()).hexdigest()
    lines = [
        f"# {inv['app'].upper()} {inv['version']} · Feature inventory",
        "",
        "Generated from source declarations. Availability, permissions and hardware are checked at runtime.",
        "Native dialogs are curated where listed. Options and aliases can refer to the same feature.",
        "",
        "Run from the repository root. Use the JSON export for input schemas, annotations and optional MCP namespaces.",
        "",
        "```text",
        "python scripts/Build-FeatureInventory.py --json",
        "python scripts/Build-FeatureInventory.py --search ui-back",
        inv["cli"] + " schema ui-back",
        "```",
        "",
        "## Commands",
        "",
        f"Append the CLI column to `{inv['cli']}`. Check the schema before supplying arguments.",
        "",
        "| CLI | MCP | Read-only hint | Description |",
        "| --- | --- | --- | --- |",
    ]
    for row in features["commands"]:
        hint = row["annotations"].get("readOnlyHint", "unknown")
        lines.append(f"| `{row['cli']}` | `{row['mcp']}` | {hint} | {cell(row['description'])} |")
    for key, rows in features.items():
        if key == "commands":
            continue
        lines += ["", "## " + key.replace("_", " ").title(), ""]
        for row in rows:
            detail = next((row[k] for k in ("target", "title", "name", "help", "recipe", "choices", "action") if row.get(k)), "")
            lines.append(f"- `{cell(row['id'])}`" + (" — " + cell(detail) if detail else ""))
    return "\n".join(lines + ["", f"<!-- features-sha256 {fingerprint} -->", ""])


def check_transport(inv):
    """Verify the live stdio discovery contract in both MCP naming modes."""
    import os

    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    for ns in ("0", "1"):
        env = {**os.environ, inv["app"].upper() + "_V1_NAMESPACED": ns}
        reply = subprocess.check_output(
            [sys.executable, "-B", *ENTRY.split()[1:], "mcp"], cwd=ROOT, env=env, input=(json.dumps(request) + "\n").encode(), timeout=30
        )
        actual = json.loads(reply)["result"]["tools"]
        groups = inv["features"]
        expected = {(row.get("namespaced_mcp", row["mcp"]) if ns == "1" else row["mcp"]): row["inputSchema"] for row in groups["commands"]}
        expected.update({alias["id"]: alias["inputSchema"] for alias in groups.get("mcp_aliases", [])})
        if len(actual) != len(expected) or {item["name"]: item["inputSchema"] for item in actual} != expected:
            raise ValueError("MCP tools/list differs from the feature inventory")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Fail if docs/reference/FEATURES.md is stale, without writing")
    mode.add_argument("--write-docs", action="store_true", help="Regenerate docs/reference/FEATURES.md")
    mode.add_argument("--json", action="store_true", help="Print the complete JSON inventory")
    mode.add_argument("--search", metavar="TERM", help="Print matching entries as JSON")
    mode.add_argument("--output", type=Path, help="Export JSON (default quality-reports/feature-inventory.json)")
    parser.add_argument("--base-ref", default="origin/main")
    args = parser.parse_args()
    inv = build_inventory(args.base_ref)
    if args.search is not None:
        needle = args.search.casefold()
        hits = [
            {"group": key, **row}
            for key, rows in inv["features"].items()
            for row in rows
            if any(
                needle in str(row.get(k, "")).casefold()
                for k in ("id", "name", "mcp", "namespaced_mcp", "description", "title", "title_de", "target", "help")
            )
        ]
        print(encode({"app": inv["app"], "matches": hits}), end="")
    elif args.json:
        print(encode(inv), end="")
    elif args.check:
        check_transport(inv)
        if not DOC.is_file() or DOC.read_text(encoding="utf-8") != markdown(inv):
            parser.error("Stale docs/reference/FEATURES.md. Run python scripts/Build-FeatureInventory.py --write-docs")
        print(encode(inv["counts"]), end="")
    elif args.write_docs:
        DOC.write_text(markdown(inv), encoding="utf-8", newline="\n")
    else:
        dest = args.output or DEFAULT
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(encode(inv), encoding="utf-8", newline="\n")
        print(encode({"output": str(dest), "counts": inv["counts"]}), end="")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
