"""Check stable releases online and hand off a verified update to Windows."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .ui_language import t

APP = "llm"
VERSION = "1.1.8"
REPO = "oktay-du/llm-autotune-bot"
PUBLIC = "24785cf1999429ad0eb1652ea6dc7cefc79fea10c56c430d22995357121260c5"
TRAILER = 256
ENDPOINT = f"https://api.github.com/repos/{REPO}/releases/latest"
HOSTS = {"api.github.com", "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}


class GitHubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in HOSTS:
            raise ValueError(t("Unexpected update redirect."))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    return urllib.request.build_opener(GitHubRedirect()).open(
        urllib.request.Request(url, headers={"User-Agent": f"{APP}-desktop/{VERSION}", "Accept-Encoding": "identity"}), timeout=25
    )


def latest():
    try:
        with fetch(ENDPOINT) as response:
            raw = response.read(2000001)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ValueError(t("No public stable release available. Try later.")) from None
        raise
    if len(raw) > 2000000:
        raise ValueError(t("Release response too large."))
    release = json.loads(raw)
    tag = release["tag_name"]
    if release.get("draft") is not False or release.get("prerelease") is not False or not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError(t("No valid stable release found."))
    version = tag.removeprefix("v")
    result = dict(latest=version, available=False)
    if tuple(map(int, version.split("."))) <= tuple(map(int, VERSION.split("."))):
        return dict(result, state="current", message=t("No newer update. Installed {0} · GitHub {1}").format(VERSION, version))
    filename = f"{REPO.split('/')[-1]}-{version}-x64.exe"
    legacy = rf"{APP}-{re.escape(version)}-(?:Matrix-)?Updater-[0-9]+\.[0-9]+\.[0-9]+-win-x64\.exe"
    assets = [
        a
        for a in release["assets"]
        if (a["name"] == filename or re.fullmatch(legacy, a["name"])) and a["state"] == "uploaded"
    ]
    if len(assets) != 1:
        return dict(result, state="unavailable", message=t("Version {0} found. No unique Windows x64 update available.").format(version))
    asset = assets[0]
    size = asset["size"]
    digest = asset.get("digest") or ""
    if type(size) is not int or not 320 < size <= 1024**3 or not re.fullmatch("sha256:[0-9a-f]{64}", digest):
        raise ValueError(t("Invalid release size or SHA-256 checksum."))
    target = tag
    review = hashlib.sha256(f"{REPO}/{tag}/{asset['name']}/{asset['id']}/{size}/{digest}".encode()).hexdigest()[:32]
    return dict(
        state="available",
        latest=version,
        available=True,
        target=target,
        review_id=review,
        digest=digest,
        size=size,
        asset=asset["name"],
        message=t("Update {0} available · {1:.1f} MiB · Windows x64").format(version, size / 1048576),
    )


def download(info):
    folder = Path(os.environ["LOCALAPPDATA"]) / "App-Verbund" / "Updates" / APP
    folder.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/{REPO}/releases/download/{info['target']}/{info['asset']}"
    remaining = info["size"]
    digest = hashlib.sha256()
    deadline = time.monotonic() + 600
    with tempfile.NamedTemporaryFile(dir=folder, delete=False, suffix=".part") as out:
        temp = Path(out.name)
    try:
        with fetch(url) as source, temp.open("wb") as output:
            while remaining:
                chunk = source.read(min(remaining, 1024**2))
                if not chunk or time.monotonic() > deadline:
                    raise ValueError(t("Download incomplete. Check again."))
                remaining -= len(chunk)
                digest.update(chunk)
                output.write(chunk)
            if source.read(1) or "sha256:" + digest.hexdigest() != info["digest"]:
                raise ValueError(t("Download differs from the reviewed version."))
        dest = folder / (digest.hexdigest() + ".exe")
        os.replace(temp, dest)
        return dest
    finally:
        temp.unlink(missing_ok=True)


def opened(path):
    if not path.is_absolute() or path.suffix.lower() != ".exe":
        raise ValueError(t("Invalid update path."))
    if os.name != "nt":
        return path.open("rb")
    import ctypes
    import msvcrt
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if (
        not re.fullmatch("[a-zA-Z]:", path.drive)
        or ":" in str(path)[2:]
        or kernel.GetDriveTypeW(path.anchor) != 3
        or path.resolve(strict=True) != path
        or any(os.lstat(p).st_file_attributes & 1024 for p in (path, *path.parents))
    ):
        raise ValueError(t("No safe local update folder."))
    create = kernel.CreateFileW
    create.restype = w.HANDLE
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
    handle = create(str(path), 0x80000000, 1, None, 3, 0, None)
    if handle == w.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb")


def verify(stream):
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError as exc:
        raise ValueError(t("Signature verification unavailable. Use the full desktop EXE.")) from exc
    length = stream.seek(0, 2) - TRAILER - 64
    if not 0 < length <= 1024**3:
        raise ValueError(t("Invalid package size."))
    stream.seek(length)
    meta = stream.read(TRAILER)
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC)).verify(stream.read(64), meta)
    except InvalidSignature as exc:
        raise ValueError(t("Invalid or missing signature. Update cancelled.")) from exc
    data = json.loads(meta)
    if data["format"] != "AV-WIN64-1" or data["app"] != APP:
        raise ValueError(t("Update for a different app or platform."))
    version = data["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError(t("Unknown version."))
    if tuple(map(int, version.split("."))) < tuple(map(int, VERSION.split("."))):
        raise ValueError(t("Update is older than the installed version."))
    stream.seek(0)
    sha = hashlib.sha256()
    while length:
        chunk = stream.read(min(length, 1024**2))
        if not chunk:
            raise ValueError(t("Package incomplete."))
        sha.update(chunk)
        length -= len(chunk)
    if sha.hexdigest() != data["sha256"]:
        raise ValueError(t("Signed package has changed."))
    return version, sha.hexdigest()


def launch(path):
    env = os.environ.copy()
    env.pop("AV_DESKTOP_ROOT", None)
    exe = env.get("APP_CONTROL_DESKTOP_EXE")
    if exe:
        root = Path(exe).parent
        if (root / "Start.ps1").is_file():
            env["AV_DESKTOP_ROOT"] = str(root)
    subprocess.Popen([str(path)], cwd=os.environ["SystemRoot"], env=env, creationflags=subprocess.CREATE_NEW_CONSOLE, close_fds=True)


def installation():
    home = os.getenv("LOCALAPPDATA")
    exe = os.getenv("APP_CONTROL_DESKTOP_EXE")
    if not home or not exe:
        return t("No local installation record")
    path = Path(home) / "App-Verbund" / "Updates" / (APP + "-installed.json")
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 2048:
            return t("No local installation record")
        receipt = json.loads(path.read_text("utf8"))
        state = {"installed": t("New installation"), "applied": t("Upgrade"), "unchanged": t("Installation check")}[receipt["state"]]
        if receipt["version"] != VERSION:
            return t("Last installation record is for another version")
        with open(exe, "rb") as src:
            digest = hashlib.sha256()
            for block in iter(lambda: src.read(1024 * 1024), b""):
                digest.update(block)
            digest = digest.hexdigest()
        return (
            state + (" " + t("· EXE matches the last installation"))
            if digest == receipt["sha256"]
            else t("EXE differs from the last installation")
        )
    except (TypeError, KeyError, OSError, ValueError):
        return t("Installation record unreadable")


def update(action, *, target=None, review_id=None, confirmed=False, include_preview=False):
    base = dict(app=APP, version=VERSION, installed=VERSION, channel="stable", source=ENDPOINT)
    if action == "status":
        return dict(base, message=t("Installed {0} · GitHub Releases · {1}").format(VERSION, installation()))
    if action not in ("check", "install") or include_preview:
        raise ValueError(t("Only stable updates are supported."))
    if action == "install" and (confirmed is not True or not target or not review_id):
        raise ValueError(t("Reviewed target and explicit confirmation required."))
    try:
        info = latest()
        if action == "check":
            return {**base, **info}
        if not info["available"] or target != info["target"] or review_id != info["review_id"]:
            raise ValueError(t("Offer changed. Check again."))
        if os.name != "nt":
            raise ValueError("Die Installation erfordert Windows.")
        path = download(info)
    except urllib.error.HTTPError as exc:
        raise ValueError(t("GitHub returned HTTP {0}. Try later.").format(exc.code)) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise ValueError(t("GitHub unreachable. Check your connection and retry.")) from exc
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError(t("Invalid update response.")) from exc
    with opened(path) as stream:
        version, _ = verify(stream)
        stream.seek(0)
        sha = hashlib.sha256()
        for block in iter(lambda: stream.read(1048576), b""):
            sha.update(block)
        if version != info["latest"] or "sha256:" + sha.hexdigest() != info["digest"]:
            raise ValueError(t("Signed version or checksum does not match the offer."))
        launch(path)
    return dict(base, state="handoff", target=target, message=t("Updater opened. Confirm installation there."))


if __name__ == "__main__":
    try:
        print(json.dumps(update(**json.loads(os.environ["AV_GUI_REQUEST"]))))
    except Exception as exc:
        print(json.dumps(dict(error=str(exc))))
