"""Build x64 application from locally staged dependencies. See dependencies.json."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

here = Path(__file__).resolve().parent
repo = here.parent
deps, output = (Path(s).resolve() for s in sys.argv[1:])
output.mkdir(exist_ok=True, parents=True)
pins = json.loads((here / "dependencies.json").read_text())
for name, info in pins.items():
    if hashlib.sha256((deps / name).read_bytes()).hexdigest() != info["sha256"]:
        raise ValueError(name)


def contents(name, prefix="", dest=""):
    with zipfile.ZipFile(deps / name) as z:
        return {dest + k[len(prefix) :]: z.read(k) for k in z.namelist() if k.startswith(prefix) and not k.endswith("/")}


def pack(files):
    path = output / "bundle.zip"
    with zipfile.ZipFile(path, "w") as z:
        for key, value in sorted(files.items()):
            if key.startswith("/") or ".." in Path(key).parts:
                raise ValueError(key)
            z.writestr(zipfile.ZipInfo(key, (2026, 1, 1, 0, 0, 0)), value, compress_type=zipfile.ZIP_DEFLATED)
    return hashlib.sha256(path.read_bytes()).hexdigest()


files = contents("python.zip")
files["python314._pth"] = b"python314.zip\n.\nLib/site-packages\n"
for name in pins:
    if name.endswith(".whl"):
        files.update(contents(name, dest="Lib/site-packages/"))
for f in (repo / "llm_autotune_bot").glob("*.py"):
    files["llm_autotune_bot/" + f.name] = f.read_bytes()
files["LICENSE"] = (repo / "LICENSE").read_bytes()
digest = pack(files)
shutil.copyfile(here / "launcher.go", output / "launcher.go")
env = dict(os.environ, GOOS="windows", GOARCH="amd64", CGO_ENABLED="0", GOTOOLCHAIN="local")
subprocess.run(
    [
        "go",
        "build",
        "-trimpath",
        "-buildvcs=false",
        "-ldflags=-s -w -H=windowsgui -X main.digest=" + digest,
        "-o",
        "LLM Autotune Bot.exe",
        "launcher.go",
    ],
    cwd=output,
    env=env,
    check=True,
)
