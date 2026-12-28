"""Public GGUF discovery. Immutable, resumable downloads with per-part verification."""

import hashlib
import json
import os
import re
import shutil
import threading
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psutil

from . import suite
from .core import gguf_header, nvidia_devices

HUB = "https://huggingface.co"
REPO = r"[\w-][\w.-]*/[\w-][\w.-]*"


class HTTPSOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise ValueError("Insecure redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url, offset=0):
    if not url.startswith((HUB + "/", "https://api.github.com/repos/", "https://raw.githubusercontent.com/")):
        raise ValueError("Unsupported source")
    return urllib.request.build_opener(HTTPSOnly()).open(
        urllib.request.Request(url, headers={"Range": f"bytes={offset}-"} if offset else {}), timeout=25
    )


def get(url):
    with request(url) as response:
        data = response.read(12_000_001)
    if len(data) > 12_000_000:
        raise ValueError("Metadata limit exceeded")
    return data


def files(repo, revision=None):
    if not re.fullmatch(REPO, repo) or revision is not None and not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Expected owner/repo and a full commit ID")
    suffix = "/revision/" + revision if revision else ""
    meta = json.loads(get(f"{HUB}/api/models/{repo}{suffix}?blobs=true"))
    sha = meta.get("sha", "")
    if not re.fullmatch("[0-9a-f]{40}", sha) or revision and sha != revision or meta.get("gated"):
        raise ValueError("Revision unavailable or access restricted")
    results = []
    groups = {}
    for row in meta["siblings"]:
        name = row["rfilename"]
        digest = (row.get("lfs") or {}).get("sha256", "")
        if (
            not re.fullmatch(r"[\w-][\w.+-]{0,164}\.gguf", name, re.I)
            or re.search(r"mmproj|projector|adapter|lora", name, re.I)
            or not re.fullmatch("[0-9a-f]{64}", digest)
            or not row.get("size")
        ):
            continue
        tag = next((s[8:] for s in meta.get("tags", []) if s.startswith("license:")), "review model card")
        part = dict(filename=name, sha256=digest, size_bytes=row["size"])
        common = dict(repo=repo, revision=sha, license=tag, card=f"{HUB}/{repo}/tree/{sha}")
        match = re.fullmatch(r"(.+)-(\d+)-of-(\d+)\.gguf", name, re.I)
        if match:
            groups.setdefault((match[1], int(match[3])), []).append((int(match[2]), part))
        else:
            results.append(dict(common, **part))
    for (_, count), entries in groups.items():
        if 1 <= count <= 512 and sorted(i for i, _ in entries) == list(range(1, count + 1)):
            parts = [part for _, part in sorted(entries)]
            manifest = hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()
            results.append(
                dict(
                    common,
                    filename=parts[0]["filename"],
                    sha256=manifest,
                    size_bytes=sum(part["size_bytes"] for part in parts),
                    parts=parts,
                )
            )
    return results


def hardware(index):
    ram = psutil.virtual_memory()
    devices = nvidia_devices()
    gpu = next((d for d in devices if d["index"] == index), None)
    if not gpu and (devices or index):
        raise ValueError("Selected GPU unavailable")
    return dict(
        ram_GiB=ram.total / 2**30,
        ram_free_GiB=ram.available / 2**30,
        devices=[
            dict(
                id=f"CUDA{index}",
                name=gpu["name"],
                total_MiB=gpu["memory.total"],
                free_MiB=gpu["memory.free"],
            )
        ]
        if gpu
        else [],
    )


def search(query, purpose="coding", gpu=0, limit=5, context=8192):
    if not query.strip() or purpose not in suite.PURPOSES or not 1 <= limit <= 15 or not 256 <= context <= 1048576:
        raise ValueError("Invalid query, purpose, limit or context")
    hw = hardware(gpu)
    params = urllib.parse.urlencode(dict(search=query, filter="gguf", sort="downloads", limit=limit))
    ids = [x["id"] for x in json.loads(get(HUB + "/api/models?" + params)) if not x.get("private")][:limit]

    def inspect(repo):
        try:
            return files(repo), None
        except (KeyError, OSError, ValueError) as err:
            return [], {"repo": repo, "error": type(err).__name__}

    candidates = []
    skipped = []
    with ThreadPoolExecutor(4) as pool:
        for entries, error in pool.map(inspect, ids):
            if error:
                skipped.append(error)
            candidates.extend(entries)
    recommendations = []
    for file in candidates:
        title = file["repo"] + "/" + file["filename"]
        if re.search(r"(?i)(?:^|[-_/ .])(?:lora|adapter|mmproj)(?:$|[-_/ .])", title):
            continue
        role = next(
            (role for word, role in [("rerank", "rerank"), ("embed", "embedding"), ("whisper", "asr")] if word in title.lower()),
            "text",
        )
        rows = suite.recommend_models([dict(file, name=title, role=role)], hw, purpose, context, 1)
        if not rows:
            continue
        row = rows[0]
        recommendations.append(
            dict(
                file,
                fit=row["fit"],
                score=row["score"],
                placement=(row["placement"] or {}).get("mode"),
                context=row["context_served"],
                role=role,
                confidence="estimated from file size and name",
            )
        )
    recommendations.sort(key=lambda x: (x["fit"] == "too-tight", -x["score"], x["size_bytes"]))
    return dict(
        source="Hugging Face",
        query=query,
        purpose=purpose,
        hardware=hw,
        skipped=skipped,
        models=recommendations,
        limits="Public single-file GGUF. Confirm license, role and context before use. No measured quality or unlock gain assumed.",
    )


def download(repo, revision, filename, sha256, root):
    item = next((x for x in files(repo, revision) if x["filename"] == filename and x["sha256"] == sha256), None)
    if not item:
        raise ValueError("Selection does not match immutable Hub metadata")
    folder = Path(root).resolve() / sha256
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve().parent != Path(root).resolve():
        raise ValueError("Invalid destination")
    parts = item.get("parts") or [item]
    target = folder / filename
    with _downloads:
        if target.exists() or target.is_symlink():
            raise FileExistsError("Destination already exists")
        for part in reversed(parts):
            _transfer(folder, repo, revision, part)
    return dict(item, path=str(target))


_downloads = threading.Lock()


def _transfer(folder, repo, revision, part):
    name, expected, total = part["filename"], part["sha256"], part["size_bytes"]
    final = folder / name
    temp = folder / (expected + ".part")
    if any(p.is_symlink() or (p.exists() and (not p.is_file() or p.stat().st_nlink != 1)) for p in (temp, final)):
        raise ValueError("Unsafe download destination")
    if final.exists():
        if _hash(final) == expected:
            return
        raise ValueError("Existing part changed")
    offset = temp.stat().st_size if temp.exists() else 0
    if offset > total:
        raise ValueError("Invalid partial file size")
    if shutil.disk_usage(folder).free < total - offset + 512 * 2**20:
        raise ValueError("Insufficient disk space")
    url = f"{HUB}/{repo}/resolve/{revision}/" + urllib.parse.quote(name)
    if offset < total:
        with request(url, offset) if offset else request(url) as stream:
            if offset and getattr(stream, "status", 200) == 206:
                if stream.headers.get("Content-Range") != f"bytes {offset}-{total - 1}/{total}":
                    raise ValueError("Unexpected byte range")
            elif offset:
                offset = 0
            with temp.open("ab" if offset else "wb") as f:
                while block := stream.read(1048576):
                    offset += len(block)
                    if offset > total:
                        raise ValueError("Unexpected length")
                    f.write(block)
    if offset != total:
        raise ValueError("Download incomplete. Retry to resume.")
    if _hash(temp) != expected:
        temp.unlink()
        raise ValueError("Model integrity check failed")
    gguf_header(temp)
    os.link(temp, final)
    temp.unlink()


def _hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            digest.update(chunk)
    return digest.hexdigest()
