"""Read-only GPU evidence. Never load or execute firmware, drivers or probe programs."""

import base64
import csv
import ctypes
import hashlib
import io
import json
import os
import platform
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import psutil

from .core import nvidia_devices
from .online import get

WINDOWS = """physicsdolphin/nv-uefi-unlocker
Glat0s/gpu-unlock-windows-generic
GoatNamYSN/RTX-OneUSB
Valac1337/prometheus-unlock
datnv9/windows-gpu-unlock-efi
Siselea/rtx30-unlock-windows-toolkit
vorken/unlatched-gpu-unlock
matrixxx1/gpuunlock-windows
GinzaTech/Windows-GPU-UNLOCK
Zihao-Wu06/gpu-unlock-for-windows
aarvsn/gpu-unlock-windows
steppergg/nv-uefi-unlocker""".split()
LINUX = """Zagitta/gpu-unlock
JustAResearcher/gpu-unlock-ada
miounet11/gpuunlock
nlzy/turing-unlock""".split()
BOTH = ["MindAllik/GPU-Tensor-Unlock-Universal", "KohakuBlueleaf/KohakUnlock", "tbitcs/gpu-unlock-console"]
OTHER = {
    "Panchovix/nvidia-vbios-vix-editor": "VBIOS",
    "aufkrawall/green-curve": "power",
    "martinstark/nvoc": "power",
    "keylase/nvidia-patch": "video",
    "terminatorul/NvStrapsReBar": "BAR",
    "tinygrad/open-gpu-kernel-modules": "P2P",
    "VGPU-Community-Drivers/vGPU-Unlock-patcher": "virtualization",
    "Cyridd/cmpunlocker": "CMP",
}
PROJECTS = WINDOWS + LINUX + BOTH
PCI = r"10de:[0-9a-f]{4}"


def inventory():
    rows = nvidia_devices()
    if not rows:
        return rows
    try:
        raw = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=uuid,pci.device_id,pci.sub_device_id,power.limit",
                "--format=csv,noheader,nounits",
            ],
            timeout=10,
            text=True,
        )
        for uuid, device, sub, power in csv.reader(io.StringIO(raw), skipinitialspace=True):
            for gpu in rows:
                if gpu["uuid"] == uuid and re.fullmatch("0x[0-9A-Fa-f]{4}10[Dd][Ee]", device):
                    gpu.update(pci_id="10de:" + device[2:6].lower(), subsystem=sub.lower(), power_limit=power)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return rows


def device(index):
    result = next((x for x in inventory() if x["index"] == index), None)
    if not result:
        raise ValueError("Selected NVIDIA device unavailable")
    return result


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while data := f.read(4 * 1024**2):
            h.update(data)
    return h.hexdigest()


def read_text(path):
    with path.open("rb") as f:
        data = f.read(4_194_305)
    if len(data) > 4_194_304:
        raise ValueError("Report exceeds 4 MiB")
    return data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig", errors="replace")


def verdict(text, gpu):
    """Accept one explicit verdict for the selected PCI function only."""
    pattern = r"(?im)^\s*GPU\s+\d+\s+PCI:\s*(10de:[\da-f]{4}).*?\bBDF\s+([\da-f:.]+)"
    headers = list(re.finditer(pattern, text))
    matches = []
    for i, h in enumerate(headers):
        bus = gpu.get("pci.bus_id", "").lower()
        if h[1].lower() != gpu.get("pci_id") or not bus or not (":" + bus).endswith(":" + h[2].lower()):
            continue
        section = text[h.end() : headers[i + 1].start() if i + 1 < len(headers) else None]
        matches.extend(re.findall(r"(?im)^\s*VERDICT\s*\[[\w -]+\]:\s*(\w+)\b", section))
    if len(matches) != 1:
        return "unknown"
    return {"UNLOCKED": "unlocked", "NOT_UNLOCKED": "locked", "LOCKED": "locked"}.get(matches[0].upper(), "unknown")


def windows_powershell():
    """Resolve the OS binary without trusting PATH or SystemRoot overrides."""
    buf = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetSystemDirectoryW(buf, len(buf))
    if not 0 < length < len(buf):
        raise OSError("Windows system directory unavailable")
    return Path(buf.value) / "WindowsPowerShell/v1.0/powershell.exe"


def last_resume():
    if os.name != "nt":
        return 0
    script = """$ErrorActionPreference='Stop'
$ev=Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Power-Troubleshooter';Id=1} -MaxEvents 1 -ErrorAction SilentlyContinue
if ($ev) {([DateTimeOffset]$ev.TimeCreated).ToUnixTimeSeconds()} else {0}"""
    try:
        return int(
            subprocess.check_output(
                [str(windows_powershell()), "-NoProfile", "-NonInteractive", "-Command", script],
                timeout=8,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return float("inf")


def evidence(gpu, report=None, usb=None, project=None):
    if project and project not in PROJECTS:
        raise ValueError("Unknown Tensor project")
    now = time.time()
    if not report:
        report = os.environ.get("LLM_SSDIAG_REPORT")
    if not usb:
        usb = os.environ.get("LLM_USB_ROOT")
    data = dict(state="unknown", source="none", project=project, boot=psutil.boot_time(), time=now)
    if usb:
        folder = Path(usb)
        data["media"] = {
            name: digest(folder / name)
            for name in ("loader.log", "tx.ini", "EFI/BOOT/BOOTX64.EFI")
            if (folder / name).is_file() and (folder / name).stat().st_size < 32 * 1024**2
        }
        if "loader.log" in data["media"]:
            log = read_text(folder / "loader.log")
            data["loader_final_records"] = len(re.findall(r"(?im)^.*\bFINAL\b", log))
        if not report and (folder / "ssdiag.txt").is_file():
            report = folder / "ssdiag.txt"
    if report:
        path = Path(report)
        stamp = path.stat().st_mtime
        state = verdict(read_text(path), gpu)
        fresh = stamp >= max(data["boot"], last_resume()) and 0 <= now - stamp <= 300
        data.update(
            source="ssdiag-report",
            report_sha256=digest(path),
            age_s=round(now - stamp, 2),
            state=state if fresh else "unknown",
            reason="reported, not attested" if fresh else "stale, resumed or different boot",
        )
    return data


def scan(gpu=0, report=None, usb=None, project=None):
    all_gpus = inventory()
    selected = next((d for d in all_gpus if d["index"] == gpu), {})
    usb = usb or os.environ.get("LLM_USB_ROOT")
    root = Path(usb) if usb else None
    if not root and os.name == "nt":
        import ctypes

        for part in psutil.disk_partitions():
            if "removable" in part.opts:
                label = ctypes.create_unicode_buffer(261)
                if (
                    ctypes.windll.kernel32.GetVolumeInformationW(part.mountpoint, label, len(label), None, None, None, None, 0)
                    and label.value.upper() == "NVUNLOCK"
                ):
                    root = Path(part.mountpoint)
                    break
    detected = []
    roots = [Path(s).expanduser() for s in os.environ.get("LLM_PROJECT_ROOTS", "").split(os.pathsep) if s]
    if root:
        roots.append(root)
    for folder in roots:
        if not folder.is_dir():
            continue
        files = {p.name.lower() for p in folder.iterdir()} | {folder.name.lower()}
        detected += [
            repo
            for repo in PROJECTS + list(OTHER)
            if any(re.match(re.escape(repo.split("/")[1].lower()) + r"(?:$|[-_.]v?\d|\.exe$)", name) for name in files)
        ]
        if any(n.startswith("ssdiag") for n in files) or {"loader.log", "tx.ini"} <= files:
            detected.append(WINDOWS[0])
    return dict(
        gpus=all_gpus,
        selected=gpu,
        signals=sorted(set(detected)),
        tensor=evidence(selected, report, root, project),
        other_categories=OTHER,
        note="Media and project names are hints only. Repeat diagnosis after sleep or reset.",
    )


def matrix_entry(markdown, pci_id):
    """Parse only explicit device IDs associated with a status in the tagged table."""
    code = pci_id[5:].lower()
    for line in markdown.splitlines():
        if not line.startswith("|"):
            continue
        parts = [x.strip() for x in line.replace("*", "").replace(chr(96), "").strip("|").split("|")]
        if len(parts) != 3 or not re.fullmatch("[A-Z]{2,3}[0-9]{3}M?", parts[0]):
            continue
        if not re.search(r"(?i)\b" + code + r"\b", parts[1]):
            continue
        status = "listed_only"
        for symbol, ids in re.findall(r"([✅🟢])\s+([0-9a-fA-F]{4}(?:/[0-9a-fA-F]{4})*)\b", parts[2]):
            if code in ids.lower().split("/"):
                status = "hardware_evidence" if symbol == "✅" else "community_evidence"
                break
        return dict(family=parts[0], evidence=status, mode_sensitive="hybrid" in parts[2].lower())
    return dict(evidence="not_listed")


def support_table(repo, tag, pci_id):
    if repo != WINDOWS[0]:
        return dict(evidence="no_table_adapter")
    name = "docs/compatibility.en.md"
    ref = quote(tag, safe="")
    source = f"https://github.com/{repo}/blob/{ref}/{name}"
    try:
        response = json.loads(get(f"https://api.github.com/repos/{repo}/contents/{name}?ref={ref}"))
        markdown = base64.b64decode(response["content"]).decode("utf-8")
        return dict(matrix_entry(markdown, pci_id), source=source)
    except (ValueError, KeyError, OSError, TypeError):
        return dict(evidence="table_unavailable", source=source)


def releases(pci_id, system="windows", name="", project=None):
    pci_id = pci_id.lower()
    if not re.fullmatch(PCI, pci_id) or system not in ("windows", "linux"):
        raise ValueError("Expected 10de:xxxx and native windows or linux")
    projects = (WINDOWS if system == "windows" else LINUX) + BOTH
    if project:
        if project not in projects:
            raise ValueError("Project outside platform catalog")
        projects = [project]

    def inspect(repo):
        result = dict(project=repo, url="https://github.com/" + repo + "/releases", channels=[])
        try:
            entries = json.loads(get(f"https://api.github.com/repos/{repo}/releases?per_page=30"))
            for beta in (False, True):
                channel = [r for r in entries if not r["draft"] and r["prerelease"] is beta and r.get("published_at")]
                if not channel:
                    continue
                latest = max(channel, key=lambda r: r["published_at"])
                tag = latest["tag_name"]
                url = f"https://raw.githubusercontent.com/{repo}/{quote(tag, safe='')}/README.md"
                text = latest.get("body") or ""
                doc = False
                try:
                    text += "\n" + get(url).decode("utf8", "replace")
                    doc = True
                except OSError:
                    pass
                exact = bool(re.search(r"(?i)(?<![\da-f])(?:10de:|DEV_)" + pci_id[5:] + r"(?![\da-f])", text))
                table = support_table(repo, tag, pci_id)
                exact = exact or table["evidence"] in ("hardware_evidence", "community_evidence", "listed_only")
                label = re.sub(r"(?i)^NVIDIA (?:GeForce )?| GPU$", "", name).strip()
                model = bool(
                    label
                    and re.fullmatch(r"(?i)RTX \d{4}(?: Ti)?(?: Laptop)?", label)
                    and re.search(r"(?i)\b" + re.escape(label) + r"\b", text)
                )
                result["channels"].append(
                    dict(
                        tag=tag,
                        channel="preview" if beta else "stable",
                        published=latest["published_at"],
                        url=latest["html_url"],
                        documentation=url if doc else None,
                        exact_id_mentioned=exact,
                        model_mentioned=model,
                        table=table,
                    )
                )
            result["status"] = "review_required" if result["channels"] else "no_release_in_window"
        except (OSError, KeyError, ValueError, TypeError):
            result["status"] = "unavailable"
        return result

    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(inspect, projects))
    results.sort(
        key=lambda r: max(
            (
                {"hardware_evidence": 8, "community_evidence": 4}.get(c["table"]["evidence"], 0)
                + 2 * int(c["exact_id_mentioned"])
                + int(c["model_mentioned"])
                for c in r["channels"]
            ),
            default=-1,
        ),
        reverse=True,
    )
    return dict(
        pci_id=pci_id,
        system=system,
        checked_at=time.time(),
        projects=results,
        review_first=next(
            (result["project"] for result in results if any(c["table"]["evidence"] == "hardware_evidence" for c in result["channels"])),
            None,
        ),
        policy="Latest stable and preview among 30 releases per repository. Mentions are leads, not verified compatibility. No patch installation.",
    )


def native_system():
    return "windows" if os.name == "nt" or "microsoft" in platform.release().lower() else "linux"


def guidance(index=0):
    """Keep both measurement tracks visible, even without a confirmed state."""
    data = scan(index)
    gpu = next((d for d in data["gpus"] if d["index"] == index), {})
    system = native_system()
    refs = WINDOWS if system == "windows" else LINUX
    return dict(
        state=data["tensor"]["state"],
        pci_id=gpu.get("pci_id"),
        system=system,
        tracks=["locked", "unlocked"],
        project_references=["https://github.com/" + s for s in refs + BOTH],
        next_check="gpu.releases",
        selection="Verify exact device and release evidence. Compare like-for-like measurements. No assumed speedup.",
    )
