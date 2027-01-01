"""Opt-in, per-user PyTorch profile. Discovery never executes a candidate."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import zipfile
from contextlib import nullcontext
from pathlib import Path

from . import app_control_v1 as approval
from . import runtime
from .app_control_v1 import PROFILE, ai_profile, env_root, inventory_entries, pinned_root
from .ui_language import t

UV_PATH = "/packages/dd/ef/ceeabf3631117f7354787d9fb1ffe943899e59ed4b887a696ed547e47e76/uv-0.13.9-py3-none-win_amd64.whl"
UV_HASH = "6a44b2ed8111d2f60d2b92627c5dccda3f7ed7570b18ce115e569cd68c28246b"
LOCK = """
cffi @ https://files.pythonhosted.org/packages/a7/06/1c3e01e3ba14c39f6d10bfbac52753b7e22259e38088e5cfe1d704918690/cffi-2.1.1-cp314-cp314-win_amd64.whl --hash=sha256:3222ba5d678f80a030e6afbcc33dc1ae5cb45facabb61cee2c7016b8432fde48
cryptography @ https://files.pythonhosted.org/packages/18/83/bf4889a36372945397435ab22b9129de03c8c3c6ae5f511fdb160e97797f/cryptography-51.0.1-cp311-abi3-win_amd64.whl --hash=sha256:4cff43c6fde29acf0466adca952a9be5832e08fc4486d2e2bc500578b15c4854
cuda-pathfinder @ https://files.pythonhosted.org/packages/57/a1/f429c98a636585afdbfdbcc54b60572b5f355326e2e4d4137640d4fa8bb3/cuda_pathfinder-1.10.2-py3-none-any.whl --hash=sha256:8852df4715c81592b3eda8aa51dc5c1303116507eda5f4e0250305628ae8c8af
cuda-toolkit @ https://files.pythonhosted.org/packages/e6/4a/7d75cd156b6651831473a60f5a4dfa96b5b6f1d04ccb47fcac1f8a08456e/cuda_toolkit-13.5.0-py2.py3-none-any.whl --hash=sha256:d5b168b8284af2bad07f313b4d9fd5af0d1c7d6a26b7b019f735784ef718a737
filelock @ https://files.pythonhosted.org/packages/98/67/9a25620cfe8714d1cbc824dfa137726f51c3f96907d03481d59dc4b9a826/filelock-4.7.0-py3-none-any.whl --hash=sha256:4683ff145006a0a568ae9ebcacedab5b7c36974ff1852beb8d24eb543b68769b
fsspec @ https://files.pythonhosted.org/packages/6c/c0/a98505f18594f1bce828bb159cec0fcf9860562f1a2c85913409fc8f3d9e/fsspec-2026.9.0-py3-none-any.whl --hash=sha256:8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f
isal @ https://files.pythonhosted.org/packages/ed/fd/3d14744bb994ca66900a3bcf6a8559067ced8240baccef5c987b7d534f74/isal-1.9.1-cp314-cp314-win_amd64.whl --hash=sha256:242b472da5e9613acdbb51c4b42e15f62c64758c600fd094196c2b83ad5e461f
jinja2 @ https://files.pythonhosted.org/packages/62/a1/3d680cbfd5f4b8f15abc1d571870c5fc3e594bb582bc3b64ea099db13e56/jinja2-3.1.6-py3-none-any.whl --hash=sha256:85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67
markdown-it-py @ https://files.pythonhosted.org/packages/18/9e/fe8e0e95757f448e97099819bdfcd0efeea28b85abb4944c13fa9165fe16/markdown_it_py-4.4.0-py3-none-any.whl --hash=sha256:54aabf22be5c222fb6267aa11bed4c616658c7cee1ba0dc9bd87a1e3258395ad
markupsafe @ https://files.pythonhosted.org/packages/80/f0/5792ff768a410f93ee3f84fc19345295ffc352d2c936b424cb37e514714c/markupsafe-3.0.4-cp314-cp314-win_amd64.whl --hash=sha256:c1bc67752d5f21013cfe430df4062441714eab79f65a6a05e01505957e9c35fe
mdurl @ https://files.pythonhosted.org/packages/b3/38/89ba8ad64ae25be8de66a6d463314cf1eb366222074cfda9ee839c56a4b4/mdurl-0.1.2-py3-none-any.whl --hash=sha256:84008a41e51615a49fc9966191ff91509e3c40b939176e643fd50a5c2196b8f8
mpmath @ https://files.pythonhosted.org/packages/13/f2/abeec3db71d221ccd3cd89d206be1fabf5a3ee7178862f5fba23a59607e0/mpmath-1.4.1-py3-none-any.whl --hash=sha256:dc4f0ea2304480d4a9a48a94c1020571558ade522b44a6912efac63a586e140f
msgspec @ https://files.pythonhosted.org/packages/3b/a7/c1edad90f9a0bc986450fe3abece2beb26bbb018b537eea51a599a54912c/msgspec-0.23.0-cp314-cp314-win_amd64.whl --hash=sha256:2830b00aa61857a306e692ea3579bc6dc59b3957dd3dedac9f143ea922a555cb
networkx @ https://files.pythonhosted.org/packages/7e/cd/fe58041e9011f307c490e3e17dd48cc516448f7c698a3f2d9d9d65d7e6a8/networkx-3.7-py3-none-any.whl --hash=sha256:e3fd2c13a7814cee3746340d8d7f8598a67f16a58bf47fb7f8793fab6efca1b0
numpy @ https://files.pythonhosted.org/packages/74/e2/494516771374b43060c1b778b371cba53d576abd3aee1275eecd73896e3b/numpy-2.5.5-cp314-cp314-win_amd64.whl --hash=sha256:20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710
nvidia-cublas @ https://files.pythonhosted.org/packages/12/39/e1b1b4adb8b171894d9a89035df0596d448cf73dc403802d24dbe30cc0be/nvidia_cublas-13.10.0.20-py3-none-win_amd64.whl --hash=sha256:c310b749eea855b88fafb906de08d6819b87216c6711640771764fea5dcd8546
nvidia-cuda-cupti @ https://files.pythonhosted.org/packages/19/27/b98e092e7ef8d3596e897809236319ad662a3323c5edff8f65e442821cc2/nvidia_cuda_cupti-13.5.25-py3-none-win_amd64.whl --hash=sha256:b5cd862d221ac1f65dbcc37e98ef231f9dfe2a68ecf7a0484dbd2c009dc16f97
nvidia-cuda-nvrtc @ https://files.pythonhosted.org/packages/9f/6c/241c5155199a6de55bad8862213ed64b487dc9526aae817e4af31afea1a4/nvidia_cuda_nvrtc-13.5.37-py3-none-win_amd64.whl --hash=sha256:e8e6c10b251385707ae3abd7b4ee118de6736fd7678d0f0f4eab4d759f679c21
nvidia-cuda-runtime @ https://files.pythonhosted.org/packages/35/99/e07dd9565d2e0317c1a62ff39ae9fc0542c048f74bcfc777c8be97710347/nvidia_cuda_runtime-13.5.37-py3-none-win_amd64.whl --hash=sha256:f225d3fa5ea6bfbb58fc4979ef72375cbe661d9107f0d8a4ff22cc151525e4a9
nvidia-cudnn-cu13 @ https://files.pythonhosted.org/packages/72/1f/be49a32a69014d8fb1d11542928deb9bb23c187c8164a3b4d091d33986a4/nvidia_cudnn_cu13-9.29.0.40-py3-none-win_amd64.whl --hash=sha256:62d58751d449331dd064c94935a8c89b39c8812b27c10b793e1c457f7a87b0c5
nvidia-cufft @ https://files.pythonhosted.org/packages/94/79/8f2a7125f560b86571c0be3dbf10e33041187bc4a8cf66107541fe8e5cce/nvidia_cufft-12.5.0.14-py3-none-win_amd64.whl --hash=sha256:78e7585159ecf37d73af1ce43a5dea7fd3360e1af71cde08f070c07966a336bc
nvidia-curand @ https://files.pythonhosted.org/packages/ee/b6/5b38490991b6875ae60c4f41e190ac91cadd1e6a1324b152999cc4a3f580/nvidia_curand-10.4.5.25-py3-none-win_amd64.whl --hash=sha256:f6a02a70f5b9715235df31a164a4bf3237a45be1600a5f435f5e4a0d8682eb22
nvidia-cusolver @ https://files.pythonhosted.org/packages/cb/ca/bdf3af194210aad2b34db2b31033698be8b443dab38f566893149142d3d0/nvidia_cusolver-12.4.1.2-py3-none-win_amd64.whl --hash=sha256:6b7be7d7dd60ba0e91cae19357a1d8c57dae321c0df99d92792ec025d791cc88
nvidia-cusparse @ https://files.pythonhosted.org/packages/71/9a/54114b62952d16a67e43a696916014e1e19ed6f495b0c1755d5baa967c7f/nvidia_cusparse-12.9.4.2-py3-none-win_amd64.whl --hash=sha256:2defba1fbe76140c9eedc9fe82d58f11a0e2b7fd2c12dc5fb1267cc076689669
nvidia-cusparselt-cu13 @ https://files.pythonhosted.org/packages/b9/bd/c0841080fff5a356a16b553c3c2db2db50e69573add84ddf2f6bfccc1536/nvidia_cusparselt_cu13-0.8.1.post1-py3-none-win_amd64.whl --hash=sha256:5b226f9048b1c3c0c91f11fb7733721b611ff5c4d77b7ee6c578ec12a238cfd9
nvidia-nvjitlink @ https://files.pythonhosted.org/packages/8c/e0/386cbba6ed9cf24475c44c4e85275c5e3c07fdc7a398c5dc6468cacadb39/nvidia_nvjitlink-13.5.79-py3-none-win_amd64.whl --hash=sha256:999db16f69b485ca0ce1c81fbdd28a308137662d8f6585790ab75b49510c83b8
nvidia-nvtx @ https://files.pythonhosted.org/packages/c7/c5/5329f1b2ec5d46aae386b46a21bf17a41cd104ddfba1152df7ef99450107/nvidia_nvtx-13.5.25-py3-none-win_amd64.whl --hash=sha256:46136235924a6da80a39e12ee315eea2ae37898c097c760b654472f007470970
pillow @ https://files.pythonhosted.org/packages/50/e2/7ad17747517e4c813dca78257d6bb593466f8231baf1384bc98d92745edb/pillow-13.0.0-cp314-cp314-win_amd64.whl --hash=sha256:f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a
psutil @ https://files.pythonhosted.org/packages/b4/90/e2159492b5426be0c1fef7acba807a03511f97c5f86b3caeda6ad92351a7/psutil-7.2.2-cp37-abi3-win_amd64.whl --hash=sha256:eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988
pycparser @ https://files.pythonhosted.org/packages/b6/ae/315bbeee126a769cbde43cf4908acb4b40408d8bf8bbf334dd7368d8dadf/pycparser-3.12-py3-none-any.whl --hash=sha256:a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e
pygments @ https://files.pythonhosted.org/packages/1e/69/7571ad1e4f4bc84a53d917d18e4cf0b75c2c71b2ee5baeb44637a91c47f6/pygments-2.21.1-py3-none-any.whl --hash=sha256:25abec17e464ad42ce80606a0f2f9d9097c59868e168ec41f28620c1d74f15e6
rich @ https://files.pythonhosted.org/packages/82/3b/64d4899d73f91ba49a8c18a8ff3f0ea8f1c1d75481760df8c68ef5235bf5/rich-15.0.0-py3-none-any.whl --hash=sha256:33bd4ef74232fb73fe9279a257718407f169c09b78a87ad3d296f548e27de0bb
setuptools @ https://files.pythonhosted.org/packages/ef/55/6dc6d6bb953bdfc52519a0059592c52b6e3b8ad51cf8256dffceb55b0610/setuptools-84.2.1-py3-none-any.whl --hash=sha256:ca140b45d5325a9478f880e351484f62fef15f336462e449ca0c03c873d589c2
sympy @ https://files.pythonhosted.org/packages/2d/b8/474fd4bbf5d329b0990946163577d67d05178bfed149a4375902ff20f893/sympy-1.15.0rc3-py3-none-any.whl --hash=sha256:1085d1c82ce35726aef3053b25c731d8e40d219f4d6670bc1243ee4964097567
torch @ https://download-r2.pytorch.org/whl/nightly/cu135/torch-2.17.0.dev20261228%2Bcu135-cp314-cp314-win_amd64.whl --hash=sha256:ed85efee285ea4e5ce61f636ccfcb81308d81253c953067b53af53a3bcf7fa09
torchaudio @ https://download-r2.pytorch.org/whl/nightly/cu135/torchaudio-2.11.0.dev20261228%2Bcu135-py3-none-win_amd64.whl --hash=sha256:626e9d065d1682a0b32afac529505a7e80a9a03215da5bf4a5ff341626934fe7
torchvision @ https://download-r2.pytorch.org/whl/nightly/cu135/torchvision-0.30.0.dev20261228%2Bcu135-py3-none-win_amd64.whl --hash=sha256:8af2d01be66ffe814909f34975e4caf36a49fad2bee34b7a8b1a1941deb14717
typing-extensions @ https://files.pythonhosted.org/packages/49/d3/b8441a820a491ddfc024b0b0cf0393375b75ea13866d9c66727e54c2fc80/typing_extensions-4.16.0-py3-none-any.whl --hash=sha256:481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
"""
APPROVED = None
MACHINE_AI = "sharedsetup-v3:ai"


def _machine_worker():
    state, binary = approval._v3_binding("ai")
    if state == "invalid":
        raise ValueError("SharedSetup v3 AI approval invalid.")
    return binary


def candidates():
    state, binary = approval._v3_binding("ai")
    if state == "approved":
        return
    if state == "invalid":
        return
    for row in inventory_entries():
        yield Path(row["interpreter"])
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
                        yield p / "DNA_Software/Windows/Python/cpython-3.14.11-amd64/python.exe"
                else:
                    yield p / "bin/python"


def discover():
    state, binary = approval._v3_binding("ai")
    if state == "approved":
        return [{"path": MACHINE_AI, "torch": "2.17.0.dev20261228+cu135", "managed": True}]
    if state == "invalid":
        return []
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
    machine = _machine_worker()
    if machine is not None:
        explicit = os.getenv("APP_CONTROL_TORCH_PYTHON")
        if explicit and Path(explicit) != machine:
            raise ValueError("Requested worker is outside the machine approval.")
        return machine
    if APPROVED:
        return APPROVED
    if (
        os.getenv("APP_CONTROL_SHARED_PYTHON")
        and not os.getenv("APP_CONTROL_TORCH_PYTHON")
        and (sys.prefix == sys.base_prefix or Path(sys.executable) != Path(os.environ["APP_CONTROL_SHARED_PYTHON"]))
    ):
        raise ValueError("Shared environment unavailable. Select a verified CUDA profile in Settings.")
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


def expected_packages(exe):
    """Only an explicitly selected interpreter may reach the runtime probe."""
    if exe == profile_exe():
        if (exe.parent.parent / "profile.lock").read_text("ascii") != LOCK:
            raise ValueError("The managed environment lock has changed.")
        from urllib.parse import unquote

        return {line.split()[0]: unquote(line.split()[2].rsplit("/", 1)[1].split("-")[1]) for line in LOCK.splitlines() if line}
    rows = [r for r in inventory_entries() if Path(r["interpreter"]) == exe]
    if not rows:
        return None
    packages = rows[0].get("packages")
    if (
        len(rows) != 1
        or not isinstance(packages, dict)
        or not packages
        or not all(isinstance(k, str) and isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", k) and v for k, v in packages.items())
    ):
        raise ValueError("Shared environment inventory is incomplete or ambiguous.")
    return packages


def run(exe, gpu, measure=False):
    machine = _machine_worker()
    if machine is not None and exe != machine:
        raise ValueError("Unapproved worker.")
    runtime.preflight(gpu, 1024)
    worker = Path(__file__).with_name("cuda_worker.py")
    # No inherited Python variables, user site or unsafe import prefix.
    child_env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "__PYVENV_LAUNCHER__"))}
    child_env["PYTHON_JIT"] = "0" if os.getenv("PYTHON_JIT") == "0" else "1"
    cmd = [str(exe), "-P", "-s", "-B", "-X", "utf8", str(worker), str(gpu["index"]), gpu["uuid"], "measure" if measure else "probe"]
    isolate = []
    expected = None if machine is not None else expected_packages(exe)
    if machine is not None:
        # Validate in the worker before loading any third-party code or touching CUDA.
        child_env["PYTHON_JIT"] = "1"
        child_env["APP_CONTROL_V3_CUDA"] = "1"
        check = (
            "import sys,os,runpy; "
            "runtime=runpy.run_path(sys.argv.pop(1)); "
            "runtime['shared_setup_v3']()['verified'] and sys.prefix!=sys.base_prefix or sys.exit(78); "
            "sys.path.append(os.path.join(sys.prefix,'Lib','site-packages')); "
            "sys.argv.pop(0);runpy.run_path(sys.argv[0],run_name='__main__')"
        )
        cmd[6:6] = ["-S", "-c", check, str(worker.with_name("app_control_v1.py"))]
    elif os.getenv("APP_CONTROL_SHARED_PYTHON") and Path(os.environ["APP_CONTROL_SHARED_PYTHON"]) == exe:
        if sys.prefix == sys.base_prefix or exe != Path(sys.executable):
            raise ValueError("Shared environment has not been verified by this session.")
        folder = pinned_root(str(exe), os.getenv("APP_CONTROL_AI_ROOT"))
        site = folder / "Lib/site-packages"
        if folder != Path(sys.prefix) or site.resolve(strict=True) != site or ai_profile(site) != "eligible":
            raise ValueError("Selected AI profile changed.")
        # Do not process .pth files. Only this explicitly approved worker may add its package directory.
        isolate = [
            "-S",
            "-c",
            "import sys,os,runpy; root=sys.argv.pop(1); "
            "os.path.samefile(sys.prefix,root) or sys.exit(78); "
            "sys.path.append(os.path.join(root,'Lib','site-packages')); "
            "sys.argv.pop(0);runpy.run_path(sys.argv[0],run_name='__main__')",
            str(folder),
        ]
        cmd[6:6] = isolate
        if expected is not None and expected.get("torch") != "2.17.0.dev20261228+cu135":
            raise ValueError("Shared Torch package version mismatch.")
    if expected is not None:
        result = subprocess.run(
            [
                str(exe),
                "-P",
                "-s",
                "-B",
                *(["-S"] if isolate else []),
                "-c",
                "import json,runpy,sys,os; "
                "sys.flags.no_site and sys.path.append(os.path.join(sys.prefix,'Lib','site-packages')); "
                "verify=runpy.run_path(sys.argv[1])['verify_environment']; "
                "sys.exit(0 if verify(json.load(sys.stdin))['compatible'] else 1)",
                str(worker.with_name("app_control_v1.py")),
            ],
            cwd=exe.parent,
            env=child_env,
            input=json.dumps(expected).encode("ascii"),
            capture_output=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode:
            raise RuntimeError("Shared Python or package inventory mismatch.")
    with runtime.Monitor(gpu) if measure else nullcontext() as monitor:
        if _machine_worker() != machine:
            raise ValueError("Worker approval changed.")
        with subprocess.Popen(
            cmd,
            cwd=exe.parent,
            env=child_env,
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
            raise RuntimeError(t("Python environment could not run the CUDA test.") + " " + err.decode("utf8", "replace")[-240:]) from exc
        if proc.returncode or data.get("error"):
            error = data.get("error") or "CUDA process stopped."
            prefix, separator, detail = error.partition(": ")
            raise RuntimeError(t(prefix) + separator + detail)
        result = data["result"]
        if exe == profile_exe() and (result.get("cuda") != "13.5" or result.get("torch") != "2.17.0.dev20261228+cu135"):
            raise RuntimeError("Managed CUDA runtime does not match the selected Nightly build.")
        if monitor:
            monitor.check()
            result["telemetry"] = monitor.summary()
        return result


def activate(path, gpu):
    global APPROVED
    machine = _machine_worker()
    if path == MACHINE_AI:
        if machine is None:
            raise ValueError("SharedSetup v3 approval is missing.")
        path = machine
    if machine is not None and Path(path) != machine:
        raise ValueError("Unapproved worker.")
    exe = checked_python(path)
    with runtime.exclusive():
        result = run(exe, gpu)
    if not result.get("verified"):
        raise RuntimeError(t("CUDA not verified."))
    APPROVED = exe
    return dict(result, path=MACHINE_AI if machine else str(exe))


def install():
    """Create an immutable versioned venv, without modifying any discovered environment."""
    if os.name != "nt":
        raise RuntimeError(t("This installation profile requires Windows x64."))
    if _machine_worker() is not None:
        raise ValueError("Use the approved SharedSetup v3 worker.")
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
            # A standalone managed Python can lack the JIT. Prefer an explicitly supplied
            # full CPython or the official Windows runtime, never another app's environment.
            source = os.getenv("APP_CONTROL_BASE_PYTHON")
            if source:
                source = str(checked_python(source))
            invoke("venv", "--no-python-downloads", "--no-managed-python", "--python", source or "3.14.11", str(target))
            probe = subprocess.run(
                [
                    str(profile_exe()),
                    "-P",
                    "-s",
                    "-B",
                    "-c",
                    "import sys,platform;sys.exit(0 if sys.version_info[:3]==(3,14,11) and sys._is_gil_enabled() "
                    "and platform.machine().lower()=='amd64' else 1)",
                ],
                cwd=temp,
                env=dict(env, PYTHON_JIT="0" if os.getenv("PYTHON_JIT") == "0" else "1"),
                timeout=30,
                capture_output=True,
            )
            if probe.returncode:
                raise RuntimeError("The CUDA profile requires regular CPython 3.14.11 x64.")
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
