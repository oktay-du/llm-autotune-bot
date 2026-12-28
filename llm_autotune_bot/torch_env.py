"""Opt-in, per-user PyTorch profile. Discovery never executes a candidate."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import zipfile
from contextlib import nullcontext
from pathlib import Path

from . import runtime
from .app_control_v1 import PROFILE, env_root
from .ui_language import t

UV_PATH = "/packages/dd/ef/ceeabf3631117f7354787d9fb1ffe943899e59ed4b887a696ed547e47e76/uv-0.13.9-py3-none-win_amd64.whl"
UV_HASH = "6a44b2ed8111d2f60d2b92627c5dccda3f7ed7570b18ce115e569cd68c28246b"
LOCK = """
filelock @ https://files.pythonhosted.org/packages/98/67/9a25620cfe8714d1cbc824dfa137726f51c3f96907d03481d59dc4b9a826/filelock-4.7.0-py3-none-any.whl --hash=sha256:4683ff145006a0a568ae9ebcacedab5b7c36974ff1852beb8d24eb543b68769b
fsspec @ https://files.pythonhosted.org/packages/6c/c0/a98505f18594f1bce828bb159cec0fcf9860562f1a2c85913409fc8f3d9e/fsspec-2026.9.0-py3-none-any.whl --hash=sha256:8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f
jinja2 @ https://files.pythonhosted.org/packages/62/a1/3d680cbfd5f4b8f15abc1d571870c5fc3e594bb582bc3b64ea099db13e56/jinja2-3.1.6-py3-none-any.whl --hash=sha256:85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67
markupsafe @ https://files.pythonhosted.org/packages/3f/bf/62495e180b7000aaf30000fff849e933f74264638057176cf46852500adc/markupsafe-3.0.4-cp312-cp312-win_amd64.whl --hash=sha256:11935df9bf455ed0c04eb87bcd720f02b1fe5e02128a9430f23aed6f93336fc7
mpmath @ https://files.pythonhosted.org/packages/43/e3/7d92a15f894aa0c9c4b49b8ee9ac9850d6e63b03c9c32c0367a13ae62209/mpmath-1.3.0-py3-none-any.whl --hash=sha256:a0b2b9fe80bbcd81a6647ff13108738cfb482d481d826cc0e02f5b35e5c88d2c
networkx @ https://files.pythonhosted.org/packages/7e/cd/fe58041e9011f307c490e3e17dd48cc516448f7c698a3f2d9d9d65d7e6a8/networkx-3.7-py3-none-any.whl --hash=sha256:e3fd2c13a7814cee3746340d8d7f8598a67f16a58bf47fb7f8793fab6efca1b0
setuptools @ https://files.pythonhosted.org/packages/ef/55/6dc6d6bb953bdfc52519a0059592c52b6e3b8ad51cf8256dffceb55b0610/setuptools-84.2.1-py3-none-any.whl --hash=sha256:ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2
sympy @ https://files.pythonhosted.org/packages/a2/09/77d55d46fd61b4a135c444fc97158ef34a095e5681d0a6c10b75bf356191/sympy-1.14.0-py3-none-any.whl --hash=sha256:e091cc3e99d2141a0ba2847328f5479b05d94a6635cb96148ccb3f34671bd8f5
typing-extensions @ https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl --hash=sha256:481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
torch @ https://download-r2.pytorch.org/whl/cu128/torch-2.9.1%2Bcu128-cp312-cp312-win_amd64.whl --hash=sha256:3a01f0b64c10a82d444d9fd06b3e8c567b1158b76b2764b8f51bfd8f535064b0
"""
APPROVED = None


def candidates():
    home = Path.home()
    roots = [
        env_root(),
        home / ".virtualenvs",
        home / ".conda" / "envs",
        home / "miniconda3" / "envs",
        home / "anaconda3" / "envs",
        home / ".cache" / "pypoetry" / "virtualenvs",
    ]
    dirs = [env_root() / PROFILE, home / "ComfyUI", home / "Documents" / "ComfyUI", home / "ComfyUI_windows_portable"]
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home))
        roots += [base / "Programs" / "Python", base / "LLM-Autotune-Bot", base / "Programs", Path("C:/AI")]
        dirs += [Path("C:/AI"), Path("C:/ComfyUI"), Path("C:/ComfyUI_windows_portable"), base / "PhiSilicaRTXApp"]
    for k in ("VIRTUAL_ENV", "CONDA_PREFIX", "COMFYUI_HOME"):
        if os.getenv(k):
            dirs.append(Path(os.environ[k]))
    for key in os.getenv("APP_CONTROL_ENV_DIRS", "").split(os.pathsep):
        if key and Path(key).is_absolute():
            dirs.append(Path(key))
    for root in roots:
        try:
            from itertools import islice

            dirs.extend(islice(root.iterdir(), 150))
        except OSError:
            continue
    yield Path(sys.executable)
    for folder in dirs:
        if folder.is_dir():
            for sub in ("", ".venv", "venv", "env", "python_embeded", "python_embedded", "runtime/python", "ComfyUI/.venv"):
                p = folder / sub
                if os.name == "nt":
                    yield p / "Scripts/python.exe"
                    yield p / "python.exe"
                    if sub == "":
                        yield p / "DNA_Software/Windows/Python/cpython-3.12.10-embedded/python.exe"
                else:
                    yield p / "bin/python"


def discover():
    items = []
    seen = set()
    for exe in candidates():
        if exe in seen or not exe.is_file():
            continue
        seen.add(exe)
        parent = exe.parent.parent if exe.parent.name.lower() in ("scripts", "bin") else exe.parent
        try:
            libs = [parent / "Lib/site-packages", *list((parent / "lib").glob("python3.*/site-packages"))]
            version = next((p.name[6:-10] for lib in libs for p in lib.glob("torch-*.dist-info") if p.name[6:7].isdigit()), "")
            items.append(dict(path=str(exe), torch=version, managed=exe == profile_exe()))
        except OSError:
            continue
    return sorted(items, key=lambda r: (not r["managed"], not r["torch"], r["path"]))


def profile_exe():
    return env_root() / PROFILE / "Scripts/python.exe"


def selected():
    if APPROVED:
        return APPROVED
    path = os.getenv("APP_CONTROL_TORCH_PYTHON", sys.executable)
    return checked_python(profile_exe() if path == "managed" else path)


def checked_python(value):
    exe = Path(value)
    if (
        not exe.is_absolute()
        or exe.name.lower() not in ("python.exe", "python", "python3", Path(sys.executable).name.lower())
        or not exe.is_file()
    ):
        raise ValueError(t("Specify the full path to a trusted python.exe."))
    return exe


def run(exe, gpu, measure=False):
    runtime.preflight(gpu, 1024)
    worker = Path(__file__).with_name("cuda_worker.py")
    cmd = [str(exe), "-I", "-B", "-X", "utf8", str(worker), str(gpu["index"]), gpu["uuid"], "measure" if measure else "probe"]
    with runtime.Monitor(gpu) if measure else nullcontext() as monitor:
        with subprocess.Popen(
            cmd,
            cwd=exe.parent,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc:
            try:
                for _ in range(240 if measure else 90):
                    try:
                        out, err = proc.communicate(timeout=1)
                        break
                    except subprocess.TimeoutExpired:
                        if monitor:
                            monitor.check()
                else:
                    raise RuntimeError(t("CUDA check timed out."))
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
        try:
            data = json.loads(out.splitlines()[-1])
        except (ValueError, IndexError) as exc:
            raise RuntimeError(t("Python environment could not run the CUDA test.")+" " + err.decode("utf8", "replace")[-240:]) from exc
        if proc.returncode or data.get("error"):
            error=data.get("error") or "CUDA process stopped."
            prefix,separator,detail=error.partition(": ")
            raise RuntimeError(t(prefix)+separator+detail)
        result = data["result"]
        if monitor:
            monitor.check()
            result["telemetry"] = monitor.summary()
        return result


def activate(path, gpu):
    global APPROVED
    exe = checked_python(path)
    with runtime.exclusive():
        result = run(exe, gpu)
    if not result.get("verified"):
        raise RuntimeError(t("CUDA not verified."))
    APPROVED = exe
    return dict(result, path=str(exe))


def install():
    """Create an immutable versioned venv, without modifying any discovered environment."""
    if os.name != "nt":
        raise RuntimeError(t("This installation profile requires Windows x64."))
    root = env_root()
    target = root / PROFILE
    root.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise ValueError(t("Profile already exists. Check the existing environment."))
    if shutil.disk_usage(root).free < 12 * 2**30:
        raise RuntimeError(t("Free 12 GiB for download and setup."))
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        temp = Path(tmp)
        # Only the pinned wheel on the canonical host, without redirects.
        # Python 3.10+ with explicit certificate and hostname verification.
        tls = ssl.create_default_context()
        connection = http.client.HTTPSConnection(  # nosemgrep: python.lang.security.audit.httpsconnection-detected.httpsconnection-detected
            "files.pythonhosted.org", timeout=90, context=tls
        )
        try:
            connection.request("GET", UV_PATH)
            with connection.getresponse() as response:
                if response.status != 200:
                    raise OSError(f"uv download failed (HTTP {response.status})")
                blob = response.read(64 * 1024**2)
        finally:
            connection.close()
        if hashlib.sha256(blob).hexdigest() != UV_HASH:
            raise RuntimeError(t("Invalid uv checksum."))
        wheel = temp / "uv.whl"
        wheel.write_bytes(blob)
        tool = temp / "uv.exe"
        with zipfile.ZipFile(wheel) as archive:
            tool.write_bytes(archive.read("uv-0.13.9.data/scripts/uv.exe"))
        req = temp / "requirements.txt"
        req.write_text(LOCK.strip() + "\n", encoding="ascii")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("UV_", "PIP_", "PYTHON", "CONDA", "VIRTUAL_ENV"))}
        env.update(UV_PYTHON_INSTALL_DIR=str(root / "interpreters"), UV_CACHE_DIR=str(root / "cache"))

        def invoke(*args):
            p = subprocess.run(
                [str(tool), "--no-config", "--no-progress", *args],
                env=env,
                cwd=temp,
                capture_output=True,
                timeout=5400,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if p.returncode:
                raise RuntimeError(p.stderr.decode("utf8", "replace")[-650:])

        target.mkdir()
        try:
            invoke("venv", "--managed-python", "--python", "3.12.14", str(target))
            invoke(
                "pip",
                "install",
                "--python",
                str(profile_exe()),
                "--no-index",
                "--only-binary",
                ":all:",
                "--require-hashes",
                "--link-mode",
                "copy",
                "-r",
                str(req),
            )
            invoke("pip", "check", "--python", str(profile_exe()))
            (target / "profile.lock").write_text(LOCK, encoding="ascii")
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
    return str(profile_exe())
