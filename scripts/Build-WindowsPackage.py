"""Build a Windows x64 payload and package it with the pinned SharedSetup release."""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "oktay-du/SharedSetup"
TAG = "v2"
RELEASE_SHA = "20f0a15ff538a1cf357650c1f1ef338d671fe5a5f34de6fb9a9b8a8bc17f5398"
ENGINE_SHA = "ae4ee28c659efdd6b86be05d7963a298085c35e5c28c849826bf063a462ddeeb"
PROFILE = ROOT / "scripts/sharedsetup-profile.json"
BASELINE = ROOT / "scripts/sharedsetup-baseline.json"
BASELINE_PIN = ROOT / "scripts/sharedsetup-baseline.sha256"


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(file):
    return json.loads(file.read_text(encoding="utf-8"))


def write_json(file, value):
    file.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def source_digest():
    names = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT)
    fingerprint = hashlib.sha256()
    for name in sorted(set(names.split(b"\0")) - {b""}):
        path = ROOT / name.decode("utf-8")
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise ValueError("Unsupported source entry " + path.name)
        fingerprint.update(name + b"\0" + bytes.fromhex(digest(path)))
    return fingerprint.hexdigest()


def run(*args, cwd=ROOT):
    subprocess.run(args, cwd=cwd, check=True)


def validate_release_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in {
        "api.github.com",
        "github.com",
        "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
    }:
        raise ValueError("Unexpected release URL")


class ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_release_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_release(url, target, limit, timeout):
    validate_release_url(url)
    opener = urllib.request.build_opener(ReleaseRedirect())
    with opener.open(url, timeout=timeout) as response:
        validate_release_url(response.geturl())
        while chunk := response.read(min(65536, limit + 1)):
            limit -= len(chunk)
            if limit < 0:
                raise ValueError("SharedSetup download exceeds limit")
            target.write(chunk)


def resolve(zip_path, folder):
    if not zip_path:
        zip_path = folder / "SharedSetup-win-x64.zip"
        url = f"https://github.com/{REPOSITORY}/releases/download/{TAG}/{zip_path.name}"
        with zip_path.open("xb") as out:
            fetch_release(url, out, 256 * 1024 * 1024, 90)
    if digest(zip_path) != RELEASE_SHA:
        raise ValueError("SharedSetup archive digest mismatch")
    engine = folder / "SharedSetup.exe"
    with zipfile.ZipFile(zip_path) as release, release.open("SharedSetup.exe") as member, engine.open("xb") as out:
        shutil.copyfileobj(member, out)
    if digest(engine) != ENGINE_SHA:
        raise ValueError("SharedSetup engine digest mismatch")
    return engine


def check_latest(lock_path):
    lock = read_json(lock_path)
    if lock["setupVersion"] != TAG or lock["releaseDigest"].lower() != RELEASE_SHA or lock["setupDigest"].lower() != ENGINE_SHA:
        raise ValueError("The lock does not match the approved pin")
    url = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
    with io.BytesIO() as data:
        fetch_release(url, data, 4 * 1024 * 1024, 30)
        release = json.loads(data.getvalue())
    tag = release["tag_name"]
    assets = [item for item in release["assets"] if item["name"] == "SharedSetup-win-x64.zip"]
    if (
        release["draft"]
        or release["prerelease"]
        or not tag.startswith("v")
        or not tag[1:].isdigit()
        or int(tag[1:]) < int(TAG[1:])
        or len(assets) != 1
    ):
        raise ValueError("Invalid stable SharedSetup release")
    if tag == TAG and assets[0].get("digest") != "sha256:" + RELEASE_SHA:
        raise ValueError("SharedSetup asset changed at the pinned tag")
    print(json.dumps({"approved": TAG, "latest": tag, "rebuildRequired": tag != TAG}))


def extract(path, destination, prefix=""):
    seen = set()
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            name = member.filename
            parts = name.split("/")
            if (
                "\\" in name
                or any(part in ("", ".", "..") or ":" in part for part in parts)
                or name.casefold() in seen
                or member.external_attr >> 16 & 0o170000 == 0o120000
            ):
                raise ValueError("Unsafe build archive path")
            seen.add(name.casefold())
            file = destination / prefix / name
            file.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as stream, file.open("xb") as out:
                shutil.copyfileobj(stream, out)


def checked_profile():
    profile = read_json(PROFILE)
    if profile["Id"] == "dna":
        version = read_json(ROOT / "DNA_Software/Launcher/install-lock.json")["app_version"]
    else:
        import ast

        version_file, variable = (
            ("llm_autotune_bot/__init__.py", "__version__") if profile["Id"] == "llm" else ("desktop_update.py", "VERSION")
        )
        module = ast.parse((ROOT / version_file).read_text(encoding="utf-8-sig"))
        version = next(
            ast.literal_eval(node.value)
            for node in module.body
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == variable for t in node.targets)
        )
    if profile["Version"] != version:
        raise ValueError("App version does not match SharedSetup profile")
    return profile


def stage_payload(profile, dependencies, build, payload, cross_dna=None):
    app = profile["Id"]
    if app != "dna":
        run(sys.executable, ROOT / "desktop/build.py", dependencies, build)
        shutil.copyfile(build / profile["Entry"], payload / profile["Entry"])
        files = ["LICENSE", "Start.ps1"]
        if app == "llm":
            files.extend(p.relative_to(ROOT).as_posix() for p in (ROOT / "llm_autotune_bot").glob("*.py"))
        else:
            files.extend(("agent.py", "app_control_v1.py", "bridge.py", "desktop_session.py", "desktop_update.py", "ui_language.py"))
        for name in files:
            target = payload / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        return

    launcher = ROOT / "DNA_Software/Launcher"
    if cross_dna:
        binary, archive = cross_dna
    else:
        run("pwsh", "-NoProfile", "-File", launcher / "build.ps1", "-Architecture", "x64")
        binary = ROOT / profile["Entry"]
        archive = launcher / "core-payload.zip"
    extract(archive, payload)
    for name in (
        "DNA.cmd",
        "LICENSE",
        "THIRD_PARTY.md",
        "DNA_Software/Launcher/Public/LICENSE",
        "DNA_Software/Launcher/Public/THIRD_PARTY.md",
    ):
        target = payload / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, target)
    shutil.copyfile(binary, payload / profile["Entry"])
    install_lock = read_json(launcher / "install-lock.json")
    pin = next(item for item in install_lock["items"] if item["id"] == "python-windows")
    archive = dependencies / "python-full.zip"
    if digest(archive) != pin["expected_sha256"]:
        raise ValueError("Portable Python digest mismatch")
    runtime = payload / f"DNA_Software/Windows/Python/cpython-{pin['version']}-amd64"
    extract(archive, runtime)
    wheels = read_json(ROOT / "scripts/sharedsetup-dna-wheels.json")
    for name, expected in wheels.items():
        wheel = dependencies / "wheels" / name
        if digest(wheel) != expected:
            raise ValueError("Desktop wheel digest mismatch " + name)
        extract(wheel, runtime / "Lib/site-packages")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dependencies", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--setup-zip", type=Path)
    parser.add_argument("--payload-only", action="store_true")
    parser.add_argument("--cross-dna", type=Path, nargs=2, metavar=("APP_EXE", "CORE_ZIP"))
    parser.add_argument("--check", type=Path, metavar="LOCK")
    parser.add_argument("--test-id", help="Pack under an isolated qa-* ID")
    parser.add_argument("--previous-lock", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--baseline-sha256")
    opts = parser.parse_args()
    if opts.check:
        check_latest(opts.check)
        return
    if opts.test_id and not re.fullmatch(r"qa-[a-z0-9-]{1,55}", opts.test_id):
        parser.error("The test ID must start with qa- and contain lowercase ASCII letters, digits or hyphens")
    if not opts.dependencies or not opts.output:
        parser.error("--dependencies and --output are required")
    if os.name != "nt" and not opts.payload_only:
        parser.error("Use Windows x64 for SharedSetup --pack, or --payload-only to stage the files")
    output = opts.output.resolve()
    if output.is_relative_to(ROOT):
        parser.error("--output must be outside the source tree")
    output.mkdir(parents=True, exist_ok=False)
    profile = checked_profile()
    if bool(opts.baseline) != bool(opts.baseline_sha256):
        parser.error("--baseline and --baseline-sha256 must be supplied together")
    if opts.test_id and opts.baseline:
        parser.error("A production baseline cannot be used with a QA ID")
    baseline = opts.baseline or BASELINE
    pin = opts.baseline_sha256 or BASELINE_PIN.read_text(encoding="ascii").strip()
    if not opts.test_id and (not re.fullmatch(r"[a-fA-F0-9]{64}", pin) or digest(baseline) != pin.lower()):
        raise ValueError("SharedSetup baseline digest mismatch")
    previous = read_json(opts.previous_lock) if opts.previous_lock else None
    if previous:
        version = previous["setupVersion"]
        pins = {
            "v1": (
                "252000c0f05a75595153f1045ddb3be25ddae4d4277cd663a898151663a69049",
                "39246463914b3c94dcf891d39e013614ae0bebf7c691f6abea71a08a9eeea61b",
            ),
            TAG: (RELEASE_SHA, ENGINE_SHA),
        }
        if pins.get(version) != (previous["releaseDigest"].lower(), previous["setupDigest"].lower()):
            raise ValueError("Previous lock does not match an approved engine")
        if previous["appId"] != profile["Id"] and not opts.test_id:
            raise ValueError("Previous lock belongs to a different application")
    stamp = source_digest()
    payload = output / "app"
    payload.mkdir()
    with tempfile.TemporaryDirectory(prefix="sharedsetup-build-") as work:
        staging = Path(work)
        stage_payload(profile, opts.dependencies.resolve(), staging / "build", payload, opts.cross_dna)
        if any(not (payload / item).is_file() for item in [profile["Entry"], *profile["Licenses"]]):
            raise ValueError("App starter or required license missing")
        inventory = {f.relative_to(payload).as_posix(): digest(f) for f in sorted(payload.rglob("*")) if f.is_file()}
        write_json(output / "payload-sha256.json", inventory)
        if opts.test_id:
            profile = {**profile, "Id": opts.test_id, "Folder": opts.test_id, "AllowMove": False}
        write_json(output / "profile.json", profile)
        lock = {
            "appId": profile["Id"],
            "appVersion": profile["Version"],
            "appSourceDigest": stamp,
            "profileDigest": digest(output / "profile.json"),
            "payloadManifestDigest": digest(output / "payload-sha256.json"),
            "setupVersion": TAG,
            "setupDigest": ENGINE_SHA,
            "releaseDigest": RELEASE_SHA,
            "repository": REPOSITORY,
        }
        if not opts.test_id:
            lock["baselineDigest"] = pin.lower()
        if previous:
            before = tuple(map(int, previous["appVersion"].split(".")))
            after = tuple(map(int, profile["Version"].split(".")))
            if after < before:
                raise ValueError("Application version downgrade")
            if before == after and previous["payloadManifestDigest"].lower() != lock["payloadManifestDigest"]:
                raise ValueError("A changed payload requires a new application version")
        if not opts.payload_only:
            engine = resolve(opts.setup_zip, staging)
            installer = output / f"{profile['Folder'].lower()}-{profile['Version']}-x64.exe"
            with tempfile.TemporaryDirectory(dir=output) as packing:
                candidate = Path(packing) / installer.name
                baseline_args = () if opts.test_id else (baseline.resolve(), pin)
                run(engine, "--pack", output / "profile.json", payload, candidate, *baseline_args)
                details = read_json(candidate.with_suffix(".exe.lock.json"))
                for key in ("setupVersion", "setupDigest", "profileDigest"):
                    if details[key].lower() != lock[key].lower():
                        raise ValueError("SharedSetup lock mismatch " + key)
                if baseline_args and details["baselineDigest"].lower() != pin.lower():
                    raise ValueError("SharedSetup baseline mismatch")
                if details["installerDigest"].lower() != digest(candidate):
                    raise ValueError("Installer digest mismatch")
                lock.update(installerDigest=details["installerDigest"], payloadDigest=details["payloadDigest"])
                candidate.replace(installer)
                write_json(installer.with_suffix(".exe.lock.json"), lock)
        write_json(output / "build.lock.json", lock)


if __name__ == "__main__":
    main()
