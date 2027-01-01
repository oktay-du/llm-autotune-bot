"""Portable model discovery, capability-aware candidate generation and profile export."""

from __future__ import annotations

import configparser
import csv
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

PATH_KEYS = {"model", "mmproj", "lora", "spec-draft-model", "model-draft", "chat-template-file"}
VOLATILE = {
    "alias",
    "port",
    "host",
    "verbosity",
    "log-colors",
    "load-on-startup",
    "sleep-idle-seconds",
}
ALIASES = {
    "spec-draft-model": "model-draft",
    "spec-draft-device": "device-draft",
    "spec-draft-type-k": "cache-type-k-draft",
    "spec-draft-type-v": "cache-type-v-draft",
}


def atomic_ini(path, text, backup=False):
    """Publish each complete file without moving the live INI out of the way."""
    import contextlib
    import shutil

    path = Path(path)
    staged = []
    try:

        def temporary():
            stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".ini-", delete=False)
            staged.append(Path(stream.name))
            return stream

        with temporary() as stream:
            stream.write(text.replace("\n", os.linesep).encode("utf8"))
            stream.flush()
            os.fsync(stream.fileno())
        if backup and path.exists():
            if path.is_symlink():
                raise ValueError("Refusing a linked profile destination")
            with path.open("rb") as previous, temporary() as saved:
                shutil.copyfileobj(previous, saved)
            os.replace(staged[1], path.with_suffix(".ini.bak"))
        os.replace(staged[0], path)
    finally:
        for item in staged:
            with contextlib.suppress(FileNotFoundError):
                item.unlink()


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf8")
    os.replace(temp, path)


def fingerprint(profile):
    values = {ALIASES.get(k, k): str(v) for k, v in profile.items() if k not in VOLATILE}
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:16]


def read_ini(path):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string("[header]\n" + Path(path).read_text("utf-8-sig"))
    return {section: dict(cfg[section]) for section in cfg.sections() if section != "header"}


def command(exe, args):
    result = subprocess.run(
        [str(exe), *args],
        capture_output=True,
        text=True,
        encoding="utf8",
        errors="replace",
        timeout=30,
        cwd=Path(exe).resolve().parent,
    )
    output = result.stdout + "\n" + result.stderr
    if result.returncode:
        raise RuntimeError(f"Runtime command failed ({result.returncode}): " + output.strip()[-500:])
    return output


def options(exe):
    help_text = command(exe, ["--help"])
    catalog = {}
    group = "general"
    current = []
    for line in help_text.splitlines():
        if line.startswith("-----") and line.rstrip("- ").strip():
            group = line.strip("- ")
            current = []
        flags = re.findall(r"(?<![\w-])--([a-z][a-z0-9-]*)", line.split("  ", 1)[0]) if line.startswith("--") else []
        if not flags and re.match(r"^\s*-(?:\w|-)\S*", line):
            flags = re.findall(r"(?<![\w-])--([a-z][a-z0-9-]*)", line.split("   ", 1)[0])
            if not flags:
                flags = re.findall(r"(?<![\w-])--([a-z][a-z0-9-]*)", line[:43])
        if flags:
            current = flags
            for key in flags:
                catalog[key] = {"section": group, "help": line.strip()}
        elif current and line.strip() and line.startswith(" "):
            for key in current:
                catalog[key]["help"] += " " + line.strip()
    # Every detected option is catalogued; only relevant, compatible performance controls enter the default search.
    for key, entry in catalog.items():
        if key.startswith(
            (
                "moe-cache",
                "cpu-moe",
                "n-cpu-moe",
                "spec-",
                "cache-type",
                "cache-ram",
                "fit",
                "gpu-layers",
                "n-gpu-layers",
                "threads",
                "ctx-size",
                "batch-size",
                "ubatch-size",
                "flash-attn",
                "load-mode",
                "lazy-mode",
                "mmap",
                "no-mmap",
                "no-kv-offload",
                "split-mode",
                "tensor-split",
                "parallel",
                "main-gpu",
                "override-tensor",
            )
        ):
            entry["category"] = "performance / memory; candidate when compatible"
        elif key in PATH_KEYS or key in (
            "model-draft",
            "device",
            "mmproj-device",
            "spec-draft-device",
            "device-draft",
            "hf-repo",
            "hf-file",
        ):
            entry["category"] = "model assets or device binding; preserve compatibility"
        elif key.startswith(
            (
                "temp",
                "top-",
                "min-p",
                "seed",
                "repeat",
                "presence",
                "frequency",
                "sampler",
                "grammar",
                "json-schema",
                "reasoning",
                "jinja",
                "chat-template",
            )
        ):
            entry["category"] = "sampling, quality or chat semantics; fixed during performance comparison"
        else:
            entry["category"] = "runtime / ancillary; recorded, not blindly varied"
    return catalog, help_text


def device_list(exe):
    text = command(exe, ["--list-devices"])
    return [
        dict(
            id=m.group(1),
            name=m.group(2).strip(),
            total_MiB=int(m.group(3)),
            free_MiB=int(m.group(4)),
        )
        for m in re.finditer(r"^\s*(\w+\d+):\s*(.*?)\s*\((\d+) MiB,\s*(\d+) MiB free\)", text, re.M)
    ]


def nvidia_devices():
    fields = [
        "index",
        "name",
        "uuid",
        "pci.bus_id",
        "memory.total",
        "memory.free",
        "memory.used",
        "driver_version",
    ]
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=" + ",".join(fields), "--format=csv,noheader,nounits"],
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    result = []
    for row in csv.reader(io.StringIO(out.strip())):
        if len(row) != len(fields):
            continue
        item = dict(zip(fields, [x.strip() for x in row], strict=True))
        try:
            for k in ("index", "memory.total", "memory.free", "memory.used"):
                item[k] = int(float(item[k]))
        except ValueError:
            continue
        result.append(item)
    return result


def default_roots():
    home = Path.home()
    if os.name == "nt":
        paths = [
            home / "models",
            home / ".lmstudio/models",
            home / ".cache/huggingface/hub",
            home / ".cache/llama.cpp",
        ]
    else:
        paths = [
            home / "models",
            home / ".cache/huggingface/hub",
            home / ".cache/llama.cpp",
            home / ".lmstudio/models",
        ]
    if os.environ.get("HF_HOME"):
        paths.append(Path(os.environ["HF_HOME"]) / "hub")
    return list(dict.fromkeys(paths))


# Read only the GGUF metadata header, without loading model tensors. Fixed-length arrays are skipped.
FIXED = {
    0: ("B", 1),
    1: ("b", 1),
    2: ("H", 2),
    3: ("h", 2),
    4: ("I", 4),
    5: ("i", 4),
    6: ("f", 4),
    7: ("?", 1),
    10: ("Q", 8),
    11: ("q", 8),
    12: ("d", 8),
}


_INDEX_FORMAT = 1


def _stamp(path):
    info = path.stat()
    return (_INDEX_FORMAT, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@lru_cache(maxsize=96)
def _indexed_header(path, stamp):
    data = _read_header(path)
    if _stamp(path) != stamp:
        raise ValueError("GGUF changed during scan")
    return tuple(data.items())


def gguf_header(path):
    path = Path(path).resolve(strict=True)
    return dict(_indexed_header(path, _stamp(path)))


def _read_header(path):
    limit = path.stat().st_size
    with path.open("rb") as f:

        def n(fmt):
            size = struct.calcsize("<" + fmt)
            raw = f.read(size)
            if len(raw) != size:
                raise ValueError("truncated GGUF")
            return struct.unpack("<" + fmt, raw)[0]

        def skip(size):
            if size < 0 or f.tell() + size > limit:
                raise ValueError("invalid GGUF field length")
            f.seek(size, 1)

        def string(keep=True):
            size = n("Q")
            if not keep or size > 1024 * 1024:
                skip(size)
                return None
            data = f.read(size)
            if len(data) != size:
                raise ValueError("truncated GGUF string")
            return data.decode("utf8", "replace")

        def value(kind, keep):
            if kind in FIXED:
                fmt, size = FIXED[kind]
                if keep:
                    return n(fmt)
                skip(size)
                return None
            if kind == 8:
                return string(keep)
            if kind == 9:
                kind, count = n("I"), n("Q")
                if kind in FIXED:
                    skip(count * FIXED[kind][1])
                elif kind == 8:
                    if count > (limit - f.tell()) // 8:
                        raise ValueError("truncated GGUF string array")
                    for _ in range(count):
                        string(False)
                else:
                    raise ValueError("unsupported nested GGUF array")
                return None
            raise ValueError(f"unknown GGUF value type {kind}")

        if f.read(4) != b"GGUF":
            raise ValueError("not GGUF")
        version = n("I")
        if version not in (2, 3):
            raise ValueError("unsupported GGUF version")
        _tensors, count = n("Q"), n("Q")
        data = {}
        if count > 500000:
            raise ValueError("invalid GGUF metadata count")
        retained = 0
        for _ in range(count):
            key = string()
            kind = n("I")
            want = bool(
                key
                and (
                    key.startswith(("general.", "split."))
                    or key.endswith(
                        (
                            ".context_length",
                            ".block_count",
                            ".expert_count",
                            ".expert_used_count",
                            ".embedding_length",
                            ".pooling_type",
                        )
                    )
                )
            )
            if want and key in data:
                raise ValueError("duplicate GGUF metadata key")
            v = value(kind, want)
            if want and v is not None:
                retained += len(key) + (len(v) if isinstance(v, str) else 8)
                if retained > 1024 * 1024:
                    raise ValueError("GGUF metadata exceeds inventory budget")
                data[key] = v
        return data


NON_LLM = (
    "stable-diffusion",
    "flux",
    "sdxl",
    "sd3",
    "wan",
    "diffusion",
    "qwen-image",
    "moss-image",
    "krea",
    "anima",
)


def classify(path, meta):
    name = path.name.lower()
    arch = str(meta.get("general.architecture", "")).lower()
    typ = str(meta.get("general.type", "")).lower()
    if "mmproj" in name or arch in ("clip", "siglip", "audio_encoder", "vision_encoder"):
        return "projector"
    if typ == "adapter" or "lora" in name:
        return "adapter"
    if any(x in name for x in ("dflash", "draft", "-mtp-", "mtp-")) or "draft" in typ:
        return "draft"
    parts = {part.lower() for part in path.parts}
    if parts & {"comfyui", "diffusion_models", "checkpoints", "loras", "vae", "text_encoders"}:
        return "other"
    if name.startswith("base_model") or str(meta.get("general.name", "")).lower() == "base_model":
        return "other"
    if any(x in arch for x in NON_LLM) or any(
        x in name
        for x in (
            "diffusion",
            "lustify",
            "krea2",
            "flux",
            "sdxl",
            "wan2.",
            "moss",
            "anima",
            "z-image",
        )
    ):
        return "other"
    if "rerank" in name:
        return "rerank"
    if "embed" in name or "nomic" in name:
        return "embedding"
    if any(x in name for x in ("asr", "whisper", "transcrib")):
        return "asr"
    if not arch:
        return "unknown"
    return "text"


_IGNORED = frozenset((".git", "node_modules", "__pycache__", "$Recycle.Bin", "System Volume Information", "Backups"))


@lru_cache(maxsize=256)
def _members(folder, stamp):
    directories, files = [], []
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.is_dir(follow_symlinks=False):
                if entry.name not in _IGNORED:
                    directories.append(entry.name)
            elif entry.name.lower().endswith(".gguf"):
                files.append(entry.name)
    return tuple(directories), tuple(files)


def _folders(root):
    # Validate every directory on refresh. Content changes invalidate the separate header index.
    pending = [root.resolve()]
    while pending:
        folder = pending.pop()
        try:
            if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)():
                continue
            children, files = _members(folder, _stamp(folder))
        except OSError:
            continue
        pending.extend(folder / child for child in reversed(children))
        yield folder, files


def discover(roots, progress=None):
    found = []
    visited = set()
    for root in roots:
        root = Path(root).expanduser()
        if not root.is_dir():
            continue
        for folder, files in _folders(root):
            parts = {}
            for candidate in files:
                match = re.search(r"-(\d{5})-of-(\d{5})\.gguf$", candidate, re.I)
                if match:
                    parts.setdefault((candidate[: match.start()], match.group(2)), {})[int(match.group(1))] = candidate
            for name in files:
                if not name.lower().endswith(".gguf"):
                    continue
                path = Path(folder) / name
                try:
                    unique = str(path.resolve()).casefold() if os.name == "nt" else str(path.resolve())
                    if unique in visited:
                        continue
                    visited.add(unique)
                    if not path.is_file():
                        continue
                    split = re.search(r"-(\d{5})-of-(\d{5})\.gguf$", name, re.I)
                    if split:
                        group = parts[name[: split.start()], split.group(2)]
                        if int(split.group(1)) != min(group):
                            continue
                    info = path.stat()
                    identity = (info.st_dev, info.st_ino)
                    if info.st_ino and identity in visited:
                        continue
                    if info.st_ino:
                        visited.add(identity)
                    meta = gguf_header(path)
                    role = classify(path, meta)
                    size = path.stat().st_size
                    if split:
                        total = int(split.group(2))
                        size = sum((folder / part).stat().st_size for part in group.values())
                        if not total or len(group) != total or min(group) != 1 or max(group) != total:
                            role = "incomplete"
                    arch = meta.get("general.architecture", "unknown")
                    if not isinstance(arch, str) or not arch:
                        arch = "unknown"
                    prefix = arch + "."
                    display_name = meta.get("general.name")
                    row = dict(
                        path=str(path),
                        name=display_name if isinstance(display_name, str) and display_name else path.stem,
                        filename=name,
                        role=role,
                        architecture=arch,
                        size_bytes=size,
                        context=meta.get(prefix + "context_length"),
                        layers=meta.get(prefix + "block_count"),
                        experts=meta.get(prefix + "expert_count"),
                        active_experts=meta.get(prefix + "expert_used_count"),
                        file_type=meta.get("general.file_type"),
                        metadata=meta,
                    )
                    found.append(row)
                    if progress:
                        progress(len(found), name)
                except (OSError, ValueError, TypeError, struct.error) as error:
                    found.append(
                        dict(
                            path=str(path),
                            name=name,
                            filename=name,
                            role="invalid",
                            error=str(error),
                            size_bytes=0,
                        )
                    )
    return sorted(found, key=lambda row: (row["role"], str(row["name"]).lower()))


def seed_profile(model, supported, device, context=8192):
    if model["role"] not in ("text", "embedding", "rerank", "asr"):
        raise ValueError("GGUF is not an executable base-model candidate")
    try:
        model_context = int(model.get("context") or context)
    except (TypeError, ValueError):
        model_context = context
    if model_context < 1:
        raise ValueError("Model context must be positive")
    result = {
        "model": model["path"],
        "device": device,
        "ctx-size": str(min(model_context, context)),
        "n-gpu-layers": "99",
        "threads": "6",
        "threads-batch": "6",
        "batch-size": "1024",
        "ubatch-size": "512",
        "parallel": "1",
        "flash-attn": "on",
        "cache-type-k": "q8_0",
        "cache-type-v": "q8_0",
    }
    experts = model.get("experts")
    if isinstance(experts, (int, float)) and experts > 0 and "cpu-moe" in supported:
        result["cpu-moe"] = "true"
        if "moe-cache-fit" in supported:
            result["moe-cache-fit"] = "true"
    if model.get("size_bytes", 0) > 6 * 1024**3 and "fit" in supported:
        result["fit"] = "on"
        if "fit-target" in supported:
            result["fit-target"] = "512"
    if model["role"] == "embedding":
        result["embeddings"] = "true"
    if model["role"] == "rerank":
        result["reranking"] = "true"
    return {k: v for k, v in result.items() if k in supported or k == "model"}


def candidate_profiles(base, supported, model, drafts=(), contexts=(), limit=16, variations=()):
    """One-factor screening followed by optional refinement around the best measured seed."""
    variants = []
    seen = set()
    base = dict(base)

    def add(label, profile):
        profile = dict(profile)
        sig = fingerprint(profile)
        if sig in seen:
            return
        seen.add(sig)
        variants.append({"label": label, "profile": profile, "fingerprint": sig})

    def replace(label, **settings):
        if any(k not in supported for k in settings):
            return
        row = dict(base)
        row.update({k: str(v) for k, v in settings.items()})
        add(label, row)

    def set_cache(kind):
        replace("KV " + kind, **{"cache-type-k": kind, "cache-type-v": kind})

    def drop_spec(row):
        return {
            k: v
            for k, v in row.items()
            if not (
                k.startswith("spec-")
                or k
                in (
                    "model-draft",
                    "device-draft",
                    "n-gpu-layers-draft",
                    "gpu-layers-draft",
                    "cache-type-k-draft",
                    "cache-type-v-draft",
                )
            )
        }

    add("baseline", base)
    protected = {
        "host",
        "port",
        "model",
        "mmproj",
        "lora",
        "alias",
        "model-draft",
        "spec-draft-model",
        "device",
        "spec-draft-device",
        "mmproj-device",
        "model-url",
        "model-repo",
        "model-url-draft",
        "hf-repo",
        "hf-file",
        "api-key",
        "api-key-file",
        "path",
        "rpc",
        "models-dir",
        "models-preset",
        "tools",
        "webui",
        "webui-config-file",
        "log-file",
        "ssl-key-file",
        "ssl-cert-file",
        "system-prompt-file",
        "jinja-file",
        "chat-template-file",
    }
    for key, values in variations:
        if key in protected or key.startswith(("hf-", "rpc-", "api-key", "ssl-", "webui-")) or key not in supported:
            raise ValueError("Unsupported or protected variation --" + key)
        for value in values:
            replace(f"custom {key}={value}", **{key: value})
    if "spec-type" in supported and (base.get("spec-type") or drafts):
        row = drop_spec(base)
        row["spec-type"] = "none"
        add("no speculation", row)
        if base.get("spec-draft-model") or base.get("model-draft"):
            for n in (2, 4, 6):
                replace("draft " + str(n), **{"spec-draft-n-max": n})
        for draft in drafts:
            kind, path = draft[:2]
            known = draft[2] if len(draft) > 2 else {}
            if not ({"spec-type", "spec-draft-model", "spec-draft-n-max"} <= set(supported)):
                break
            if not Path(path).is_file():
                continue
            row = drop_spec(base)
            row.update({k: v for k, v in known.items() if k in supported and (k.startswith("spec-") or k == "n-gpu-layers-draft")})
            row.update(
                {
                    "spec-type": "draft-" + kind,
                    "spec-draft-model": str(path),
                    "spec-draft-n-max": str(known.get("spec-draft-n-max", "2" if kind == "mtp" else "4")),
                }
            )
            if "spec-draft-device" in supported and base.get("device"):
                row["spec-draft-device"] = base["device"]
            if "n-gpu-layers-draft" in supported:
                row["n-gpu-layers-draft"] = "99"
            add(kind + " configured draft", row)
    set_cache("q4_0")
    set_cache("q8_0")
    set_cache("f16")
    if model.get("experts") or base.get("cpu-moe") == "true" or any("moe-cache" in k for k in base):
        if "moe-cache-fit" in supported:
            row = dict(base)
            row.pop("moe-cache-mib", None)
            row["moe-cache-fit"] = "true"
            if "cpu-moe" in supported:
                row["cpu-moe"] = "true"
            add("automatic MoE cache", row)
            for margin in (512, 768):
                if "fit-target" in supported:
                    add(
                        "automatic MoE reserve " + str(margin),
                        dict(row, **{"fit-target": str(margin)}),
                    )
        try:
            cache = int(base.get("moe-cache-mib", "0"))
        except ValueError:
            cache = 0
        for amount in (cache - 512, cache - 256, cache + 256, cache + 512):
            if amount >= 256 and cache and "moe-cache-mib" in supported:
                row = dict(base)
                row.pop("moe-cache-fit", None)
                row["moe-cache-mib"] = str(amount)
                add("MoE cache " + str(amount) + " MiB", row)
        for share in ("0", "0.1", "0.25"):
            replace("MoE CPU miss share " + share, **{"moe-cache-cpu-share": share})
    try:
        batch_size = int(base.get("batch-size", "2048"))
    except ValueError:
        batch_size = 2048
    for size in (256, 1024):
        if size <= batch_size:
            replace("microbatch " + str(size), **{"ubatch-size": size})
    for size in (512, 2048):
        row = dict(base)
        row["batch-size"] = str(size)
        try:
            if int(row.get("ubatch-size", "0")) > size:
                row["ubatch-size"] = str(size)
        except ValueError:
            pass
        if "batch-size" in supported:
            add("batch " + str(size), row)
    for ctx in contexts:
        if not model.get("context") or ctx <= int(model["context"]):
            replace("context " + str(ctx), **{"ctx-size": ctx})
    for threads in (4, 8):
        replace("threads " + str(threads), **{"threads": threads, "threads-batch": threads})
    for state in ("on", "auto"):
        replace("flash attention " + state, **{"flash-attn": state})
    for cache in (0, 1024, 4096):
        replace("prompt RAM cache " + str(cache), **{"cache-ram": cache})
    if "fit" in supported:
        replace("automatic layer fit", fit="on")
    if "no-mmap" in supported:
        row = dict(base)
        row.pop("mmap", None)
        row.pop("load-mode", None)
        row["no-mmap"] = "true"
        add("no mmap", row)
    if "load-mode" in supported:
        row = dict(base)
        row.pop("mmap", None)
        row.pop("no-mmap", None)
        row["load-mode"] = "mmap"
        add("mapped weights", row)
    if "no-kv-offload" in supported:
        replace("CPU KV cache", **{"no-kv-offload": "true"})
    if "cache-reuse" in supported:
        for reuse in (0, 128, 256):
            replace("cache reuse " + str(reuse), **{"cache-reuse": reuse})
    if "lazy-mode" in supported:
        for mode in ("on", "off", "auto"):
            replace("lazy " + mode, **{"lazy-mode": mode})
    if "no-kv-unified" in supported:
        row = dict(base)
        row.pop("kv-unified", None)
        row["no-kv-unified"] = "true"
        add("separate KV slots", row)
    if "kv-unified" in supported:
        row = dict(base)
        row.pop("no-kv-unified", None)
        row["kv-unified"] = "true"
        add("unified KV slots", row)
    if "fit" in supported and "fit-target" in supported:
        for margin in (512, 768, 1024):
            replace("fit reserve " + str(margin), fit="on", **{"fit-target": margin})
    if "spec-type" in supported and not base.get("spec-type", "").startswith("draft-"):
        spec_help = supported["spec-type"]["help"]
        for kind in ("ngram-simple", "ngram-mod", "ngram-map-k4v"):
            if kind in spec_help:
                replace("lookup " + kind, **{"spec-type": kind})
    if base.get("spec-type", "").startswith("draft-"):
        for probability in ("0.1", "0.2", "0.5"):
            replace("draft minimum p " + probability, **{"spec-draft-p-min": probability})
        for minimum in (1, 2):
            replace("draft minimum " + str(minimum), **{"spec-draft-n-min": minimum})
        for kind in ("q8_0", "bf16"):
            replace("draft KV " + kind, **{"spec-draft-type-k": kind, "spec-draft-type-v": kind})
        for threads in (2, 4):
            replace(
                "draft threads " + str(threads),
                **{"spec-draft-threads": threads, "spec-draft-threads-batch": threads},
            )
    if "spec-draft-n-ubatch" in supported and base.get("spec-type", "").startswith("draft-"):
        for ub in (64, 128, 256):
            replace("draft microbatch " + str(ub), **{"spec-draft-n-ubatch": ub})
    if limit is None or len(variants) <= limit:
        return variants

    # Keep a small budget representative instead of spending it on one dimension.
    def group(row):
        label = row["label"].lower()
        for name in (
            "custom",
            "draft",
            "kv",
            "moe",
            "microbatch",
            "batch",
            "context",
            "threads",
            "flash",
            "prompt",
            "fit",
            "load",
            "mapped",
            "no mmap",
            "cpu kv",
            "cache",
            "lazy",
            "separate",
            "unified",
            "lookup",
            "automatic",
            "no speculation",
        ):
            if label.startswith(name):
                return name
        return label.split()[0] if label else "other"

    selected = variants[:1]
    counts = {group(variants[0]): 1}
    remaining = variants[1:]
    while remaining and len(selected) < limit:
        progressed = False
        for row in list(remaining):
            if len(selected) >= limit:
                break
            key = group(row)
            if counts.get(key, 0) < 2:
                selected.append(row)
                counts[key] = counts.get(key, 0) + 1
                remaining.remove(row)
                progressed = True
        if not progressed:
            selected.extend(remaining[: limit - len(selected)])
            break
    return selected


def profile_text(name, profile, description):
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(name)).strip("-") or "profile"
    comment = "; " + re.sub(r"[\r\n]+", " ", str(description))
    lines = [comment, "[" + safe + "]"]
    for key, value in profile.items():
        if key in VOLATILE:
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", str(key)):
            raise ValueError("Invalid profile option: " + str(key))
        text = str(value)
        if "\n" in text or "\r" in text:
            raise ValueError("Profile values must not contain line breaks: " + str(key))
        lines.append(f"{key} = {text}")
    return "\n".join(lines) + "\n"


def export_profiles(path, entries):
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    sections = []
    for index, row in enumerate(entries, 1):
        label = f"{row['model']}--{row['purpose']}--{index:02d}"
        description = f"{row.get('status', 'measured')} | {row.get('device_state', 'unknown')} | {row.get('description', '')}"
        content = profile_text(label, row["profile"], description)
        sections.append(content)
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", label).strip("-")
        atomic_ini(directory / (safe + ".ini"), content)
    target = directory / "all-profiles.ini"
    atomic_ini(target, "\n".join(sections), backup=True)
    atomic_json(directory / "profiles.json", entries)


def screening_profiles(candidates, supported, model, contexts):
    """Offer small changes first, retaining the original as the reference."""
    if not candidates:
        return []
    base = dict(candidates[0]["profile"])
    rows = []
    seen = set()

    def add(label, profile):
        key = fingerprint(profile)
        if key not in seen:
            rows.append(dict(label=label, profile=profile, fingerprint=key))
            seen.add(key)

    def vary(label, **settings):
        if all(key in supported for key in settings):
            add(label, {**base, **{k: str(v) for k, v in settings.items()}})

    add(candidates[0]["label"], dict(base))
    for context in contexts:
        if context > 0 and (not model.get("context") or context <= int(model["context"])):
            vary(f"Context {context}", **{"ctx-size": context})
    for k, v in (("q8_0", "q4_0"), ("q4_0", "q4_0"), ("q8_0", "q8_0")):
        vary(f"KV {k}/{v}", **{"cache-type-k": k, "cache-type-v": v})
    for size in (256, 128, 512):
        if size <= int(base.get("batch-size", 2048)):
            vary(f"Microbatch {size}", **{"ubatch-size": size})
    if base.get("spec-type", "").startswith("draft-"):
        for p in ("0.20", "0.50", "0.10"):
            vary("Draft probability " + p, **{"spec-draft-p-min": p})
        vary("Draft up to 8", **{"spec-draft-n-max": 8})
    for item in candidates[1:]:
        if (
            "draft" in item["label"].lower()
            and "model" in " ".join(item["profile"])
            and item["profile"].get("spec-type") != base.get("spec-type")
        ):
            add(item["label"], item["profile"])
    if model.get("experts") or any(key.startswith("moe-cache") for key in base):
        for item in candidates:
            if "automatic moe" in item["label"].lower():
                add(item["label"], item["profile"])
        if "moe-cache-mib" in supported and str(base.get("moe-cache-mib", "")).isdigit():
            for difference in (128, 192, 256, 512):
                size = int(base["moe-cache-mib"]) - difference
                if size >= 256:
                    row = dict(base)
                    row.pop("moe-cache-fit", None)
                    row["moe-cache-mib"] = str(size)
                    add(f"Expert cache {size} MiB", row)
    for item in candidates:
        add(item["label"], item["profile"])
    return rows
