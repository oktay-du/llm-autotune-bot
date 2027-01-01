"""Build a Debian CLI and MCP package using reviewed Git inputs and a private stage."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(
    description=__doc__,
    epilog="Set SHAREDSETUP_COMMIT to a full commit SHA. For offline use, set "
    "SHAREDSETUP_LOCAL_REPO. Run with --check-catalog FILE alone to check a draft.",
)
parser.add_argument("output", type=Path)
repo = "llm-autotune-bot"
package = "llm-autotune-bot"
version = "1.1.12-5"
title = "LLM Autotune Bot"
description = "Inspect local GGUF files and configure llama.cpp work. Models and inference engines are separate."
arch = "all"
app_id = "llm"
cli = "/usr/bin/" + package
check = "commands"
mcp = [cli, "mcp"]
filename = f"{package}_{version}_{arch}.deb"


# SharedSetup is the dependency authority. A draft can be inspected but never packaged.
def sharedsetup():
    draft = os.environ.get("SHAREDSETUP_CATALOG_CHECK")
    if sys.argv[1:2] == ["--check-catalog"]:
        if len(sys.argv) != 3:
            raise SystemExit("Usage: --check-catalog PATH")
        draft = sys.argv[2]
    if draft:
        raw = Path(draft).read_bytes()
    else:
        pin = os.environ.get("SHAREDSETUP_COMMIT", "")
        if not re.fullmatch("[0-9a-f]{40}", pin):
            raise SystemExit("Set SHAREDSETUP_COMMIT to a full SharedSetup commit SHA.")
        local = os.environ.get("SHAREDSETUP_LOCAL_REPO")
        if local:
            raw = subprocess.check_output(
                [
                    "git",
                    "--no-replace-objects",
                    "-C",
                    local,
                    "show",
                    pin + ":catalog/debian.json",
                ]
            )
        else:
            url = f"https://raw.githubusercontent.com/oktay-du/SharedSetup/{pin}/catalog/debian.json"
            with urllib.request.urlopen(url, timeout=30) as response:
                if response.geturl() != url:
                    raise SystemExit("Unexpected catalog redirect")
                raw = response.read(262145)
    if len(raw) > 262144:
        raise SystemExit("Oversized catalog")
    catalog = json.loads(raw)
    if catalog["Schema"] != 1 or catalog["Revision"] < 1:
        raise SystemExit("Unsupported SharedSetup Debian catalog")
    entry = catalog["Apps"][app_id]
    expected = {
        "Repository": repo,
        "Package": package,
        "Version": version,
        "Architecture": arch,
        "Filename": filename,
        "Cli": cli,
        "Check": check,
        "Mcp": mcp,
        "ReleaseTag": "v" + version.replace("-", "-build.", 1),
    }
    for key, value in expected.items():
        if entry[key] != value:
            raise SystemExit("SharedSetup mismatch: " + key)
    for field in ("Depends", "Recommends", "Suggests"):
        if not re.fullmatch(r"[a-zA-Z0-9+._:,()~<>= |\-]*", entry[field]):
            raise SystemExit("Invalid Debian relationship field: " + field)
    if not entry["Depends"].strip():
        raise SystemExit("Missing Debian dependencies")
    if draft or os.environ.get("SHAREDSETUP_CHECK_ONLY") == "1":
        print(filename, "catalog revision", catalog["Revision"], entry["Depends"])
        raise SystemExit(0)
    return "".join(
        f"{key}: {entry[key]}\n"
        for key in ("Depends", "Recommends", "Suggests")
        if entry[key]
    )


if sys.argv[1:] in (["--help"], ["-h"]):
    parser.print_help()
    raise SystemExit(0)
relations = sharedsetup()
args = parser.parse_args()
out = args.output.resolve()
out.mkdir(parents=True, exist_ok=True)
os.chdir(ROOT)
tracked = set(
    subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
)
os.umask(0o022)


def copy(source, target):
    source = Path(source)
    if (
        not source.is_file()
        or source.is_symlink()
        or not source.resolve().is_relative_to(ROOT)
        or source.relative_to(ROOT).as_posix() not in tracked
    ):
        raise ValueError("Not a tracked package input: " + str(source))
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    target.chmod(0o644)


with tempfile.TemporaryDirectory(prefix=package + "-") as folder:
    stage = Path(folder)
    stage.chmod(0o755)
    data = stage / "usr/lib" / package
    doc = stage / "usr/share/doc" / package
    command = stage / "usr/bin" / package
    for path in (data, doc, command.parent, stage / "DEBIAN"):
        path.mkdir(parents=True, exist_ok=True)
    copy(ROOT / "LICENSE", doc / "copyright")
    launcher = ROOT / "packaging-deb/launcher.py"
    command.write_bytes(launcher.read_bytes().replace(b"\r\n", b"\n"))
    command.chmod(0o755)

    for row in sorted(tracked):
        if row.startswith("llm_autotune_bot/") and row.endswith(".py"):
            copy(ROOT / row, data / row)

    (stage / "DEBIAN/control").write_text(
        f"Package: {package}\nVersion: {version}\nArchitecture: {arch}\n"
        f"Maintainer: oktay-du <oktay-du@users.noreply.github.com>\n"
        f"Section: utils\nPriority: optional\n{relations}"
        f"Homepage: https://github.com/oktay-du/{repo}\n"
        f"Description: {title} command line and MCP server\n {description}\n",
        encoding="utf-8",
    )
    deb = out / filename
    subprocess.run(
        [
            "dpkg-deb",
            "--root-owner-group",
            "-Zxz",
            "-z4",
            "--threads-max=2",
            "--build",
            str(stage),
            str(deb),
        ],
        check=True,
    )
    print(deb)
