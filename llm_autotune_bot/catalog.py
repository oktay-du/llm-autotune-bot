"""Consumer model catalog, ranking, settings and local model scan."""

from __future__ import annotations

import copy
import functools
import json
from pathlib import Path

# Consumer-hardware model knowledge seed. This is deliberately a curated,
# expandable catalog (target: top 500 known consumer models), not a server
# catalog. Scores are prior quality points; measured local speed/quality and
# user settings always override the prior.
MODEL_CATALOG = [
    {
        "pattern": "qwen4",
        "family": "Qwen4",
        "generation": 4.0,
        "quality": 92,
        "jobs": ["coding", "reasoning", "agent", "long-context"],
        "censored": True,
    },
    {
        "pattern": "qwen3.5",
        "family": "Qwen3.5",
        "generation": 3.5,
        "quality": 86,
        "jobs": ["coding", "reasoning", "vision"],
        "censored": True,
    },
    {"pattern": "qwen3", "family": "Qwen3", "generation": 3.0, "quality": 82, "jobs": ["coding", "reasoning"], "censored": True},
    {"pattern": "qwen2.5-coder", "family": "Qwen2.5 Coder", "generation": 2.5, "quality": 78, "jobs": ["coding"], "censored": True},
    {"pattern": "deepseek", "family": "DeepSeek", "generation": 3.0, "quality": 88, "jobs": ["coding", "reasoning"], "censored": True},
    {"pattern": "llama", "family": "Llama", "generation": 3.0, "quality": 80, "jobs": ["chat", "coding"], "censored": True},
    {"pattern": "mistral", "family": "Mistral", "generation": 3.0, "quality": 82, "jobs": ["chat", "coding"], "censored": True},
    {"pattern": "gemma", "family": "Gemma", "generation": 3.0, "quality": 81, "jobs": ["chat", "vision"], "censored": True},
    {"pattern": "phi", "family": "Phi", "generation": 3.0, "quality": 79, "jobs": ["reasoning", "small-tasks"], "censored": True},
    {"pattern": "granite", "family": "Granite", "generation": 3.0, "quality": 76, "jobs": ["small-tasks", "coding"], "censored": True},
    {"pattern": "lfm", "family": "LFM", "generation": 2.5, "quality": 74, "jobs": ["small-tasks", "vision"], "censored": True},
    {"pattern": "ornith", "family": "Ornith", "generation": 3.0, "quality": 84, "jobs": ["vision", "agent"], "censored": True},
    {
        "pattern": "ui-tars",
        "family": "UI-TARS",
        "generation": 3.0,
        "quality": 85,
        "jobs": ["agent", "vision", "computer-use"],
        "censored": True,
    },
    {"pattern": "botpsy", "family": "BotPsy", "generation": 3.0, "quality": 72, "jobs": ["router", "small-tasks"], "censored": True},
    {"pattern": "embedding", "family": "Embedding", "generation": 3.0, "quality": 80, "jobs": ["embedding"], "censored": True},
    {"pattern": "rerank", "family": "Reranker", "generation": 3.0, "quality": 80, "jobs": ["rerank"], "censored": True},
    {"pattern": "asr", "family": "ASR", "generation": 3.0, "quality": 82, "jobs": ["audio", "asr"], "censored": True},
    {"pattern": "whisper", "family": "Whisper", "generation": 3.0, "quality": 84, "jobs": ["audio", "asr"], "censored": True},
    {"pattern": "tts", "family": "TTS", "generation": 3.0, "quality": 80, "jobs": ["audio", "tts"], "censored": True},
]

UNCENSORED_MARKERS = ("heretic", "abliterated", "uncensored", "unrestricted", "dolphin", "wizardlm-uncensored")
SPECIALIST_MARKERS = {
    "cyber": ("cyber", "security", "pentest", "redteam", "exploit"),
    "agent": ("agent", "tool", "computer-use", "ui-tars", "omp"),
    "coding": ("coder", "code", "coding", "devstral"),
    "vision": ("vision", "-vl", "multimodal", "mmproj"),
    "audio": ("asr", "whisper", "tts", "audio", "speech"),
    "embedding": ("embedding", "embed"),
    "rerank": ("rerank", "reranker"),
}


@functools.lru_cache(maxsize=4096)
def _match_model_catalog_cached(low):
    # MODEL_CATALOG is generated longest-pattern useful; scanning once per
    # distinct filename avoids repeated 500-row scans during ranking/menu.
    best = None
    best_len = -1
    for row in MODEL_CATALOG:
        pattern = row["pattern"]
        if len(pattern) > best_len and pattern in low:
            best = row
            best_len = len(pattern)
    return best


def match_model_catalog(name):
    row = _match_model_catalog_cached(str(name).lower())
    return copy.deepcopy(row) if row else None


def model_censorship(name, settings=None):
    """Return True censored, False uncensored, None unknown/needs question."""
    settings = settings or {}
    saved = (settings.get("model_censorship") or {}).get(str(name))
    if saved in ("censored", "uncensored"):
        return saved == "censored"
    low = str(name).lower()
    if any(marker in low for marker in UNCENSORED_MARKERS):
        return False
    catalog = match_model_catalog(name)
    if catalog:
        return bool(catalog["censored"])
    return None


def specialist_jobs(name):
    low = str(name).lower()
    jobs = {job for job, markers in SPECIALIST_MARKERS.items() if any(marker in low for marker in markers)}
    catalog = match_model_catalog(name)
    if catalog:
        jobs.update(catalog["jobs"])
    return sorted(jobs)


def rank_models(models, job="coding", censorship="any", settings=None):
    """Rank by job fit, prior quality, generation modernity and measured speed.

    A tiny speed lead does not beat a newer generation: Qwen3 at 50 tok/s
    loses to Qwen4 at 49 tok/s when quality/generation priors differ.
    Specialist models also get their own placement lists.
    """
    if censorship not in ("any", "censored", "uncensored"):
        raise ValueError("censorship must be any, censored or uncensored")
    rows = []
    unknown = []
    for model in models:
        name = model.get("filename") or model.get("name") if isinstance(model, dict) else str(model)
        censored = model_censorship(name, settings)
        if censored is None:
            unknown.append(name)
        if censorship == "uncensored" and censored is not False:
            continue
        if censorship == "censored" and censored is not True:
            continue
        catalog = match_model_catalog(name) or {}
        jobs = specialist_jobs(name)
        quality = float(model.get("quality", catalog.get("quality", 70))) if isinstance(model, dict) else float(catalog.get("quality", 70))
        generation = float(catalog.get("generation", 1.0))
        decode = float(model.get("decode_tps") or 0) if isinstance(model, dict) else 0
        job_bonus = 12 if job in jobs else 0
        generation_year, release_year = model_years(name, model if isinstance(model, dict) else {})
        # Generation year dominates release year: a later fine-tune of an old
        # generation does not become a newer generation.
        score = (
            quality
            + (generation_year - 2020) * 4
            + min(max(release_year - generation_year, 0), 3) * 0.5
            + job_bonus
            + min(decode, 150) * 0.08
        )
        rows.append(
            {
                "name": name,
                "family": catalog.get("family", "unknown"),
                "generation": generation,
                "generation_year": generation_year,
                "release_year": release_year,
                "quality_prior": quality,
                "decode_tps": decode or None,
                "jobs": jobs,
                "censored": censored,
                "score": round(score, 2),
            }
        )
    rows.sort(key=lambda row: row["score"], reverse=True)
    for index, row in enumerate(rows, 1):
        row["rank"] = index
    specialists = {}
    for row in rows:
        for specialist in row["jobs"]:
            specialists.setdefault(specialist, []).append(row["name"])
    return {"job": job, "censorship": censorship, "ranking": rows, "specialists": specialists, "unknown_censorship": unknown}


def load_settings(path):
    path = Path(path)
    if not path.is_file():
        return {"schema": 1, "model_censorship": {}}
    data = json.loads(path.read_text("utf-8-sig"))
    if not isinstance(data, dict) or type(data.get("schema", 1)) is not int or data.get("schema", 1) != 1:
        raise ValueError("Unknown settings schema. Preserve the file for migration.")
    if not isinstance(data.get("model_censorship", {}), dict):
        raise ValueError("Invalid model settings. Preserve the file for review.")
    data.setdefault("schema", 1)
    data.setdefault("model_censorship", {})
    return data


def save_settings(path, settings):
    from .core import atomic_json

    atomic_json(path, settings)
    return settings


def set_model_censorship(path, model, value):
    if value not in ("censored", "uncensored"):
        raise ValueError("value must be censored or uncensored")
    settings = load_settings(path)
    settings["model_censorship"][str(model)] = value
    return save_settings(path, settings)


def reset_censorship_settings(path):
    """Reset only censorship answers; keep every other permanent setting."""
    settings = load_settings(path)
    settings["model_censorship"] = {}
    return save_settings(path, settings)


# Generation year is the base-model generation. Release year is the concrete
# Hugging Face / fine-tune release. A 2027 fine-tune of a 2023 generation is
# still a 2023 generation; release year only breaks ties inside a generation.
GENERATION_YEARS = {
    "Qwen4": (2026, 2026),
    "Qwen3.5": (2026, 2026),
    "Qwen3": (2025, 2025),
    "Qwen2.5 Coder": (2024, 2024),
    "DeepSeek": (2025, 2025),
    "Llama": (2024, 2024),
    "Mistral": (2025, 2025),
    "Gemma": (2025, 2025),
    "Phi": (2025, 2025),
    "Granite": (2025, 2025),
    "LFM": (2025, 2025),
    "Ornith": (2026, 2026),
    "UI-TARS": (2025, 2025),
    "BotPsy": (2026, 2026),
    "Embedding": (2025, 2025),
    "Reranker": (2025, 2025),
    "ASR": (2025, 2025),
    "Whisper": (2022, 2022),
    "TTS": (2025, 2025),
}
for _row in MODEL_CATALOG:
    _gen_year, _release_year = GENERATION_YEARS.get(_row["family"], (2024, 2024))
    _row.setdefault("generation_year", _gen_year)
    _row.setdefault("release_year", _release_year)


def model_years(name, model=None):
    model = model or {}
    catalog = match_model_catalog(name) or {}
    generation_year = int(model.get("generation_year") or catalog.get("generation_year") or 2024)
    release_year = int(model.get("release_year") or catalog.get("release_year") or generation_year)
    return generation_year, release_year


def scan_model_file(path, settings=None):
    """Scan one GGUF file and build a catalog entry for the local list."""
    from .core import classify, gguf_header

    path = Path(path).expanduser()
    meta = {}
    error = None
    try:
        meta = gguf_header(path) or {}
    except Exception as exc:  # keep scan useful for non-GGUF/partial files
        error = str(exc)
    catalog = match_model_catalog(path.name) or {}
    generation_year, release_year = model_years(path.name)
    arch = meta.get("general.architecture")
    context = None
    for key, value in meta.items():
        if key.endswith(".context_length") and isinstance(value, (int, float)):
            context = int(value)
    return {
        "name": path.name,
        "family": catalog.get("family", "unknown"),
        "role": classify(path, meta) if meta else "unknown",
        "architecture": arch,
        "size_bytes": path.stat().st_size if path.exists() else None,
        "size_gib": round(path.stat().st_size / 1024**3, 3) if path.exists() else None,
        "context_length": context,
        "quantization": meta.get("general.file_type"),
        "generation_year": generation_year,
        "release_year": release_year,
        "jobs": specialist_jobs(path.name),
        "censored": model_censorship(path.name, settings),
        "quality_prior": catalog.get("quality", 70),
        "scan_error": error,
    }


def insert_scanned_model(catalog_path, entry):
    """Insert/update a scanned model in the local catalog, sorted by rank key."""
    catalog_path = Path(catalog_path)
    rows = []
    if catalog_path.is_file():
        rows = json.loads(catalog_path.read_text("utf8"))
    rows = [row for row in rows if row.get("name") != entry["name"]]
    rows.append(entry)
    rows.sort(
        key=lambda row: (
            row.get("generation_year") or 0,
            row.get("release_year") or 0,
            row.get("quality_prior") or 0,
        ),
        reverse=True,
    )
    for index, row in enumerate(rows, 1):
        row["catalog_rank"] = index
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", "utf8")
    return rows


# Preloaded consumer recognition catalog: family x size x variant patterns.
# This is a recognition/ranking prior list for consumer hardware up to large
# 128 GB / multi-GPU PCs, not a claim that every pattern is a verified
# Hugging Face release. Exact local files are scanned and user settings win.
_CATALOG_FAMILIES = [
    ("qwen4", "Qwen4", 2026, 92, ["coding", "reasoning", "agent", "long-context"]),
    ("qwen3.5", "Qwen3.5", 2026, 86, ["coding", "reasoning", "vision"]),
    ("qwen3", "Qwen3", 2025, 82, ["coding", "reasoning"]),
    ("qwen2.5", "Qwen2.5", 2024, 78, ["coding", "chat"]),
    ("deepseek", "DeepSeek", 2025, 88, ["coding", "reasoning"]),
    ("llama", "Llama", 2024, 80, ["chat", "coding"]),
    ("mistral", "Mistral", 2025, 82, ["chat", "coding"]),
    ("ministral", "Ministral", 2025, 79, ["small-tasks", "chat"]),
    ("gemma", "Gemma", 2025, 81, ["chat", "vision"]),
    ("phi", "Phi", 2025, 79, ["reasoning", "small-tasks"]),
    ("granite", "Granite", 2025, 76, ["small-tasks", "coding"]),
    ("lfm", "LFM", 2025, 74, ["small-tasks", "vision"]),
    ("ornith", "Ornith", 2026, 84, ["vision", "agent"]),
    ("ui-tars", "UI-TARS", 2025, 85, ["agent", "vision", "computer-use"]),
    ("command", "Command", 2025, 80, ["chat", "rag"]),
    ("aya", "Aya", 2024, 76, ["chat", "multilingual"]),
    ("yi", "Yi", 2024, 78, ["chat", "coding"]),
    ("internlm", "InternLM", 2024, 79, ["chat", "reasoning"]),
    ("glm", "GLM", 2025, 84, ["coding", "agent"]),
    ("kimi", "Kimi", 2025, 86, ["coding", "long-context"]),
    ("minimax", "MiniMax", 2025, 84, ["chat", "agent"]),
    ("nemotron", "Nemotron", 2025, 85, ["reasoning", "coding"]),
    ("hermes", "Hermes", 2025, 82, ["agent", "chat"]),
    ("dolphin", "Dolphin", 2024, 76, ["chat"]),
    ("wizardlm", "WizardLM", 2023, 72, ["chat", "reasoning"]),
    ("openchat", "OpenChat", 2024, 74, ["chat"]),
    ("starling", "Starling", 2024, 74, ["chat"]),
    ("solar", "Solar", 2024, 76, ["chat", "reasoning"]),
    ("falcon", "Falcon", 2024, 74, ["chat"]),
    ("bloom", "BLOOM", 2022, 66, ["multilingual"]),
    ("whisper", "Whisper", 2022, 84, ["audio", "asr"]),
    ("parakeet", "Parakeet", 2025, 84, ["audio", "asr"]),
    ("kokoro", "Kokoro", 2025, 80, ["audio", "tts"]),
    ("piper", "Piper", 2023, 74, ["audio", "tts"]),
    ("nomic-embed", "Nomic Embed", 2024, 78, ["embedding"]),
    ("bge", "BGE", 2024, 80, ["embedding", "rerank"]),
    ("jina", "Jina", 2025, 82, ["embedding", "rerank"]),
    ("harrier", "Harrier", 2026, 82, ["embedding"]),
    ("e5", "E5", 2024, 78, ["embedding"]),
    ("mxbai", "mxbai", 2024, 78, ["embedding"]),
]
_CATALOG_SIZES = [
    "0.5b",
    "0.8b",
    "1b",
    "1.5b",
    "2b",
    "3b",
    "4b",
    "7b",
    "8b",
    "9b",
    "12b",
    "14b",
    "24b",
    "27b",
    "30b",
    "32b",
    "35b",
    "70b",
    "72b",
    "95b",
]
_CATALOG_VARIANTS = [
    ("instruct", True, []),
    ("coder", True, ["coding"]),
    ("vision", True, ["vision"]),
    ("heretic", False, []),
    ("abliterated", False, []),
    ("uncensored", False, []),
    ("agent", True, ["agent"]),
    ("cyber", True, ["cyber", "security"]),
]
_seen_patterns = {row["pattern"] for row in MODEL_CATALOG}
for _pattern, _family, _year, _quality, _jobs in _CATALOG_FAMILIES:
    for _size in _CATALOG_SIZES:
        for _variant, _censored, _extra_jobs in _CATALOG_VARIANTS:
            _entry_pattern = f"{_pattern}-{_size}-{_variant}"
            if _entry_pattern in _seen_patterns:
                continue
            _seen_patterns.add(_entry_pattern)
            MODEL_CATALOG.append(
                {
                    "pattern": _entry_pattern,
                    "family": _family,
                    "generation": 1.0,
                    "quality": _quality,
                    "jobs": sorted(set(_jobs + _extra_jobs)),
                    "censored": _censored,
                    "generation_year": _year,
                    "release_year": _year,
                    "size": _size,
                    "variant": _variant,
                    "consumer": True,
                }
            )
            if len(MODEL_CATALOG) >= 500:
                break
        if len(MODEL_CATALOG) >= 500:
            break
    if len(MODEL_CATALOG) >= 500:
        break
