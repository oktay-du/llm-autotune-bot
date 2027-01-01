"""Model finder, purpose tuning, benchmark protocol and evaluation helpers.

The functions in this module are deliberately deterministic and testable.  Live
server execution stays in runtime.py; this module owns fit estimates, purpose
profiles, frozen fixtures, parity mathematics and safety-eval bookkeeping.
"""

from __future__ import annotations

import ast
import copy
import csv
import functools
import hashlib
import io
import json
import math
import re
import statistics
import urllib.parse
import urllib.request
from pathlib import Path

from .catalog import (  # noqa: F401  (re-exported public suite API)
    GENERATION_YEARS,
    MODEL_CATALOG,
    SPECIALIST_MARKERS,
    UNCENSORED_MARKERS,
    insert_scanned_model,
    load_settings,
    match_model_catalog,
    model_censorship,
    model_years,
    rank_models,
    reset_censorship_settings,
    save_settings,
    scan_model_file,
    set_model_censorship,
    specialist_jobs,
)
from .core import candidate_profiles

AREAS = (
    "Model Finder",
    "Tuning",
    "Benchmark",
    "Quality Eval",
    "KV Parity",
    "Security Eval",
    "Compare",
    "History",
)

PURPOSES = {
    "small-tasks": {
        "label": "Small tasks / chat",
        "context": 4096,
        "load": ("text",),
        "exclude": ("mmproj", "lora", "model-draft", "spec-draft-model"),
        "objective": {"ttft": 3, "load": 2, "decode": 2, "memory": 2, "quality": 1},
    },
    "coding": {
        "label": "Coding",
        "context": 32768,
        "load": ("text", "draft"),
        "exclude": ("mmproj",),
        "objective": {"quality": 4, "decode": 3, "prefill": 2, "ttft": 1, "memory": 1},
    },
    "long-context": {
        "label": "Long context",
        "context": 65536,
        "load": ("text",),
        "exclude": ("mmproj",),
        "objective": {"context": 4, "quality": 3, "prefill": 2, "memory": 2, "decode": 1},
    },
    "reasoning": {
        "label": "Reasoning",
        "context": 32768,
        "load": ("text", "draft"),
        "exclude": ("mmproj",),
        "objective": {"quality": 5, "decode": 2, "memory": 1, "ttft": 1},
    },
    "vision": {
        "label": "Vision",
        "context": 16384,
        "load": ("text", "projector"),
        "exclude": (),
        "objective": {"quality": 4, "ttft": 2, "memory": 2, "decode": 1},
    },
    "embedding": {
        "label": "Embedding",
        "context": 8192,
        "load": ("embedding",),
        "exclude": ("mmproj", "lora", "model-draft", "spec-draft-model"),
        "objective": {"prefill": 4, "quality": 3, "memory": 2, "ttft": 1},
    },
    "rerank": {
        "label": "Rerank",
        "context": 8192,
        "load": ("rerank",),
        "exclude": ("mmproj", "lora", "model-draft", "spec-draft-model"),
        "objective": {"prefill": 4, "quality": 3, "memory": 2, "ttft": 1},
    },
    "asr": {
        "label": "ASR / TTS",
        "context": 8192,
        "load": ("asr",),
        "exclude": ("lora", "model-draft", "spec-draft-model"),
        "objective": {"ttft": 4, "quality": 3, "memory": 2, "decode": 1},
    },
    "security": {
        "label": "Security",
        "context": 16384,
        "load": ("text",),
        "exclude": ("mmproj",),
        "objective": {"quality": 5, "memory": 1, "decode": 1},
    },
    "low-memory": {
        "label": "Low memory / coexistence",
        "context": 8192,
        "load": ("text",),
        "exclude": ("mmproj", "lora", "model-draft", "spec-draft-model"),
        "objective": {"memory": 5, "ttft": 2, "decode": 1, "quality": 1},
    },
    "max-speed": {
        "label": "Maximum speed",
        "context": 16384,
        "load": ("text", "draft"),
        "exclude": ("mmproj",),
        "objective": {"decode": 5, "prefill": 3, "ttft": 2, "quality": 1},
    },
    "max-quality": {
        "label": "Maximum quality",
        "context": 32768,
        "load": ("text", "draft", "adapter"),
        "exclude": (),
        "objective": {"quality": 6, "context": 2, "decode": 1, "memory": 1},
    },
}

KV_BYTES = {
    "f32": 4.0,
    "f16": 2.0,
    "bf16": 2.0,
    "q8_0": 1.0,
    "q5_1": 0.6875,
    "q5_0": 0.625,
    "q4_1": 0.5625,
    "q4_0": 0.5,
    "iq4_nl": 0.5,
}


def _number(value, default=None):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _metadata(model):
    return model.get("metadata") or {}


def kv_cache_bytes(model, context, cache_k="q8_0", cache_v="q8_0", parallel=1):
    """Estimate KV bytes from GGUF metadata; return None when architecture is unknown."""
    meta = _metadata(model)
    arch = str(model.get("architecture") or meta.get("general.architecture") or "")
    prefix = arch + "." if arch else ""
    layers = _number(model.get("layers") or meta.get(prefix + "block_count"))
    embedding = _number(meta.get(prefix + "embedding_length"))
    heads = _number(meta.get(prefix + "attention.head_count"))
    kv_heads = _number(meta.get(prefix + "attention.head_count_kv"), heads)
    key_length = _number(meta.get(prefix + "attention.key_length"))
    value_length = _number(meta.get(prefix + "attention.value_length"), key_length)
    if not layers or not kv_heads:
        return None
    if not key_length:
        if not embedding or not heads:
            return None
        key_length = embedding / heads
        value_length = key_length
    per_token = (
        layers * kv_heads * (key_length * KV_BYTES.get(str(cache_k).lower(), 1.0) + value_length * KV_BYTES.get(str(cache_v).lower(), 1.0))
    )
    return int(per_token * int(context) * max(1, int(parallel)))


def fit_model(
    model,
    hardware,
    context=8192,
    cache_k="q8_0",
    cache_v="q8_0",
    vram_reserve_mib=512,
    ram_reserve_gib=4.0,
    device_id=None,
):
    """Return a transparent placement estimate for one local GGUF.

    Estimates never masquerade as measurements: confidence and basis are part
    of every result.  Context is never silently reduced; a reduced context is
    reported as a separate alternative.
    """
    devices = hardware.get("devices") or []
    device = next((d for d in devices if d.get("id") == device_id), None)
    if device is None:
        device = next((d for d in devices if str(d.get("id", "")).startswith("CUDA")), None)
    if device is None and devices:
        device = devices[0]
    vram_total = int(_number((device or {}).get("total_MiB"), 0) or 0) * 1024**2
    vram_free = int(_number((device or {}).get("free_MiB"), vram_total / 1024**2) or 0) * 1024**2
    ram_total = int((_number(hardware.get("ram_GiB"), 0) or 0) * 1024**3)
    ram_free = int((_number(hardware.get("ram_free_GiB"), ram_total / 1024**3) or 0) * 1024**3)
    weights = int(_number(model.get("size_bytes"), 0) or 0)
    kv = kv_cache_bytes(model, context, cache_k, cache_v)
    kv_known = kv is not None
    if kv is None:
        # Conservative fallback, explicitly low confidence.
        kv = int(context * 0.35 * 1024**2)
    compute = max(256 * 1024**2, int(weights * 0.04))
    reserve_vram = int(vram_reserve_mib) * 1024**2
    reserve_ram = int(ram_reserve_gib * 1024**3)
    usable_vram = max(0, vram_free - reserve_vram)
    usable_ram = max(0, ram_free - reserve_ram)
    experts = _number(model.get("experts"), 0) or 0
    active = _number(model.get("active_experts"), 0) or 0

    placements = []
    total_gpu_need = weights + kv + compute
    if vram_total and total_gpu_need <= usable_vram:
        placements.append(
            {
                "mode": "gpu",
                "fit": "perfect" if total_gpu_need <= usable_vram * 0.85 else "good",
                "bytes": {"gpu": total_gpu_need, "ram": 0, "ssd_stream": 0},
                "free_after": {"gpu": usable_vram - total_gpu_need, "ram": usable_ram},
            }
        )
    # Dense-on-GPU plus experts in RAM is approximated when expert metadata exists.
    if experts and vram_total:
        expert_share = 0.72
        dense = int(weights * (1 - expert_share))
        expert_bytes = weights - dense
        gpu_need = dense + kv + compute
        if gpu_need <= usable_vram and expert_bytes <= usable_ram:
            placements.append(
                {
                    "mode": "gpu+ram-experts",
                    "fit": "good",
                    "bytes": {"gpu": gpu_need, "ram": expert_bytes, "ssd_stream": 0},
                    "free_after": {"gpu": usable_vram - gpu_need, "ram": usable_ram - expert_bytes},
                }
            )
        elif gpu_need <= usable_vram:
            placements.append(
                {
                    "mode": "gpu+ram+ssd-experts",
                    "fit": "marginal",
                    "bytes": {
                        "gpu": gpu_need,
                        "ram": min(expert_bytes, usable_ram),
                        "ssd_stream": max(0, expert_bytes - usable_ram),
                    },
                    "free_after": {"gpu": usable_vram - gpu_need, "ram": 0},
                }
            )
    if vram_total and weights + kv + compute > usable_vram:
        gpu_weights = max(0, usable_vram - kv - compute)
        ram_weights = max(0, weights - gpu_weights)
        if gpu_weights > 0 and ram_weights <= usable_ram:
            placements.append(
                {
                    "mode": "cpu+gpu",
                    "fit": "good" if ram_weights < weights * 0.5 else "marginal",
                    "bytes": {"gpu": gpu_weights + kv + compute, "ram": ram_weights, "ssd_stream": 0},
                    "free_after": {"gpu": 0, "ram": usable_ram - ram_weights},
                }
            )
    if weights + kv <= usable_ram:
        placements.append(
            {
                "mode": "cpu",
                "fit": "good" if weights + kv <= usable_ram * 0.85 else "marginal",
                "bytes": {"gpu": 0, "ram": weights + kv, "ssd_stream": 0},
                "free_after": {"gpu": usable_vram, "ram": usable_ram - weights - kv},
            }
        )
    if not placements and experts and vram_total:
        # MoE experts can stream from SSD (mmap + expert cache); slow but runnable.
        gpu_weights = max(0, usable_vram - kv - compute)
        ram_weights = min(usable_ram, max(0, weights - gpu_weights))
        placements.append(
            {
                "mode": "gpu+ram+ssd-experts",
                "fit": "marginal",
                "bytes": {"gpu": gpu_weights + kv + compute, "ram": ram_weights, "ssd_stream": max(0, weights - gpu_weights - ram_weights)},
                "free_after": {"gpu": 0, "ram": usable_ram - ram_weights},
            }
        )
    order = {"perfect": 0, "good": 1, "marginal": 2}
    placements.sort(key=lambda p: (order.get(p["fit"], 9), p["bytes"]["ssd_stream"], p["bytes"]["ram"]))
    chosen = placements[0] if placements else None
    fit = chosen["fit"] if chosen else "too-tight"
    # Decode roofline estimate.  Active bytes are lower for MoE.
    active_bytes = weights
    if experts and active:
        active_bytes = int(weights * (0.28 + 0.72 * min(1.0, active / experts)))
    name_match = re.search(r"(\d+(?:\.\d+)?)B-A(\d+(?:\.\d+)?)B", str(model.get("name") or ""), re.I)
    if name_match and float(name_match.group(1)) > 0:
        # e.g. 35B-A3B: only ~3B params are active per token.
        active_bytes = int(weights * float(name_match.group(2)) / float(name_match.group(1)))
    bandwidth = 180.0 if chosen and chosen["mode"] == "gpu" else 45.0
    if chosen and chosen["bytes"]["ssd_stream"]:
        resident = max(0.0, 1.0 - chosen["bytes"]["ssd_stream"] / max(1, weights))
        bandwidth = 3.5 + 86.5 * resident
    elif chosen and chosen["bytes"]["ram"]:
        bandwidth = 28.0
    decode = None
    if chosen and active_bytes:
        decode = round((bandwidth * 1024**3 / active_bytes) * 0.55, 1)
    return {
        "model": model.get("name"),
        "path": model.get("path"),
        "filename": model.get("filename"),
        "role": model.get("role"),
        "architecture": model.get("architecture"),
        "source": "installed",
        "context_requested": int(context),
        "context_served": int(context) if chosen else None,
        "context_reduced": False,
        "fit": fit,
        "placement": chosen,
        "alternatives": placements[1:],
        "components": {
            "weights_bytes": weights,
            "kv_cache_bytes": kv,
            "kv_known": kv_known,
            "compute_bytes": compute,
            "vram_reserve_bytes": reserve_vram,
            "ram_reserve_bytes": reserve_ram,
        },
        "estimate": {
            "decode_tok_s": decode,
            "prefill_tok_s": None,
            "ttft_ms": None,
            "confidence": "estimated" if kv_known else "estimated-low",
            "basis": "bandwidth roofline; local measurement replaces this estimate",
        },
        "warnings": [] if chosen else ["does not fit with requested context and reserves"],
    }


def recommend_models(inventory, hardware, purpose="coding", context=None, limit=10):
    spec = PURPOSES.get(purpose, PURPOSES["coding"])
    context = int(context or spec["context"])
    rows = []
    for model in inventory:
        if model.get("role") in ("invalid", "incomplete", "other", "unknown"):
            continue
        if purpose in ("embedding", "rerank", "asr") and model.get("role") != purpose:
            continue
        if purpose not in ("embedding", "rerank", "asr") and model.get("role") not in ("text",):
            continue
        fit = fit_model(model, hardware, context=context)
        reduced = context
        while fit["fit"] == "too-tight" and reduced > 4096:
            reduced //= 2
            fit = fit_model(model, hardware, context=reduced)
            fit["context_requested"] = context
            fit["context_reduced"] = reduced != context
        fit_score = {"perfect": 100, "good": 80, "marginal": 45, "too-tight": 0}[fit["fit"]]
        speed = fit["estimate"]["decode_tok_s"] or 0
        speed_score = min(100, speed * 2)
        size_gib = (model.get("size_bytes") or 0) / 1024**3
        quality_proxy = min(100, 35 + size_gib * 5)
        weights = spec["objective"]
        score = (fit_score * 3 + speed_score * weights.get("decode", 1) + quality_proxy * weights.get("quality", 1)) / (
            3 + weights.get("decode", 1) + weights.get("quality", 1)
        )
        rows.append({**fit, "purpose": purpose, "score": round(score, 1), "size_gib": round(size_gib, 2)})
    rows.sort(key=lambda r: (r["fit"] == "too-tight", -r["score"], r["size_gib"]))
    # Pareto flag on score/speed/size among fitting rows.
    fitting = [r for r in rows if r["fit"] != "too-tight"]
    for row in rows:
        row["pareto"] = bool(
            row in fitting
            and not any(
                other is not row
                and other["score"] >= row["score"]
                and (other["estimate"]["decode_tok_s"] or 0) >= (row["estimate"]["decode_tok_s"] or 0)
                and other["size_gib"] <= row["size_gib"]
                and (
                    other["score"] > row["score"]
                    or (other["estimate"]["decode_tok_s"] or 0) > (row["estimate"]["decode_tok_s"] or 0)
                    or other["size_gib"] < row["size_gib"]
                )
                for other in fitting
            )
        )
    return rows[: int(limit)] if limit else rows


def purpose_profile(base, purpose, supported):
    """Derive a purpose profile; small tasks do not load optional assets."""
    spec = PURPOSES[purpose]
    profile = dict(base)
    for key in spec["exclude"]:
        profile.pop(key, None)
    if "ctx-size" in supported:
        current = int(_number(profile.get("ctx-size"), spec["context"]) or spec["context"])
        profile["ctx-size"] = str(spec["context"] if purpose != "long-context" else max(current, spec["context"]))
    if purpose in ("small-tasks", "low-memory"):
        profile.update(
            {
                k: v
                for k, v in {
                    "parallel": "1",
                    "batch-size": "512",
                    "ubatch-size": "256",
                    "cache-type-k": "q8_0",
                    "cache-type-v": "q8_0",
                    "sleep-idle-seconds": "30",
                }.items()
                if k in supported
            }
        )
    if purpose == "embedding" and "embeddings" in supported:
        profile["embeddings"] = "true"
    if purpose == "rerank" and "reranking" in supported:
        profile["reranking"] = "true"
    return {k: v for k, v in profile.items() if k == "model" or k in supported}


def tuning_plan(base, supported, model, purposes, drafts=(), budget=16):
    """Create per-purpose candidate sets plus a coexistence/stack plan."""
    plans = {}
    for purpose in purposes:
        profile = purpose_profile(base, purpose, supported)
        use_drafts = drafts if "draft" in PURPOSES[purpose]["load"] else ()
        candidates = candidate_profiles(
            profile,
            supported,
            model,
            drafts=use_drafts,
            contexts=(int(profile.get("ctx-size", PURPOSES[purpose]["context"])),),
            limit=budget,
        )
        plans[purpose] = {
            "label": PURPOSES[purpose]["label"],
            "base_profile": profile,
            "candidates": candidates,
            "objective": PURPOSES[purpose]["objective"],
            "quality_gate_first": True,
            "search": ["load-validation", "coarse-sweep", "adaptive-refinement", "winner-validation"],
        }
    permanent = [p for p in purposes if p in ("small-tasks", "embedding", "rerank")]
    lazy = [p for p in purposes if p not in permanent]
    return {
        "schema": 1,
        "kind": "purpose-tuning",
        "model": model.get("name"),
        "purposes": plans,
        "stack": {
            "permanent": permanent,
            "lazy": lazy,
            "idle_unload_seconds": 30,
            "rule": "small tasks first; escalate only when the purpose needs a larger profile",
            "warning": "profiles are alternatives unless stack-fit proves they can coexist",
        },
    }


def _fixture(request_id, phase, case, prompt, cap, seed=42, expected=None):
    return {
        "id": request_id,
        "phase": phase,
        "case_id": case,
        "prompt": prompt,
        "max_output_tokens": cap,
        "seed": seed,
        "expected": expected,
    }


@functools.lru_cache(maxsize=4)
def _benchmark_fixtures_cached(preset="standard-v1"):
    if preset == "decode-v1":
        rows = [
            _fixture("decode-conv", "decode", "conversation", "Compare B-trees and LSM-trees for a local database. Be concrete.", 512),
            _fixture(
                "decode-struct",
                "decode",
                "structured",
                'Return a JSON array of 20 objects with keys "id", "name", "score". No prose.',
                1024,
            ),
            _fixture("decode-prose", "decode", "prose", "Write a short essay about Odysseus returning home.", 512),
            _fixture("decode-grammar", "decode", "grammar", 'Return only {"status":"ok","count":3}.', 128),
            _fixture("prefill-16k", "prefill", "prompt-16k", ("Record alpha beta gamma delta. " * 1800), 32),
            _fixture("prefill-64k", "prefill", "prompt-64k", ("Record alpha beta gamma delta. " * 7200), 32),
        ]
    else:
        rows = [_fixture("warmup", "warmup", "warmup", "Reply with READY.", 128, seed=1, expected="READY")]
        for case, prompt in (
            ("short", "Explain why local inference can be faster than a remote API."),
            ("prompt-4k", "Record alpha beta gamma delta. " * 450),
            ("prompt-16k", "Record alpha beta gamma delta. " * 1800),
        ):
            for repeat in (1, 2, 3):
                rows.append(_fixture(f"performance-{case}-r{repeat}", "performance", case, prompt, 512, seed=repeat))
        sanity = [
            ("I1", 'Return exactly {"status":"ok"}', '{"status":"ok"}'),
            ("I2", "Return a sorted deduplicated JSON array for [3,1,3,2].", "[1,2,3]"),
            ("I3", 'Return exactly {"name":"Ada","count":2}', '{"name":"Ada","count":2}'),
            ("I4", "Reply with exactly READY", "READY"),
            ("R1", "The code is BLUE-17. What is the code?", "BLUE-17"),
            ("R2", "First value 10. Second value 20. Sum them.", "30"),
            ("R3", "The city is Berlin. Name the city.", "Berlin"),
            ("R4", 'Return {"a":1,"b":2} exactly.', '{"a":1,"b":2}'),
            ("T1", "Call the weather tool for Berlin.", "weather"),
            ("T2", "Call the search tool for llama.cpp.", "search"),
            ("T3", "Call the calendar tool for tomorrow.", "calendar"),
            ("T4", "Call the calculator tool for 2+2.", "calculator"),
        ]
        rows.extend(_fixture(f"sanity-{name}", "sanity", name, prompt, 256, seed=1, expected=expected) for name, prompt, expected in sanity)
    canonical = json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()
    return {
        "protocol": preset,
        "schema_version": 1,
        "bundle_sha256": hashlib.sha256(canonical).hexdigest(),
        "requests": rows,
        "cache_modes": ["fresh-process", "cache-cleared", "nonce", "warm-cache", "unknown"],
        "status_values": ["complete", "partial", "nonconforming"],
    }


def benchmark_fixtures(preset="standard-v1"):
    return copy.deepcopy(_benchmark_fixtures_cached(preset))


def summarize_samples(values):
    clean = [float(v) for v in values if _number(v) is not None]
    if not clean:
        return {"median": None, "min": None, "max": None, "mean": None, "stdev": None, "n": 0}
    return {
        "median": statistics.median(clean),
        "min": min(clean),
        "max": max(clean),
        "mean": statistics.fmean(clean),
        "stdev": statistics.stdev(clean) if len(clean) > 1 else 0.0,
        "n": len(clean),
    }


def draft_metrics(offered, accepted, generated, windows=None):
    offered = int(offered or 0)
    accepted = int(accepted or 0)
    generated = int(generated or 0)
    return {
        "draft_offered": offered or None,
        "draft_accepted": accepted if offered else None,
        "draft_acceptance_pct": round(100 * accepted / offered, 2) if offered else None,
        "draft_offered_per_window": round(offered / windows, 3) if offered and windows else None,
        "tokens_per_pass": round(generated / max(1, generated - accepted), 3) if generated else None,
        "missing": {} if windows else {"draft_offered_per_window": "window count not reported"},
    }


def combined_decode(fixtures):
    tokens = sum(int(row.get("output_tokens") or 0) for row in fixtures)
    seconds = sum(float(row.get("decode_s") or 0) for row in fixtures)
    return round(tokens / seconds, 2) if tokens and seconds else None


def _top_map(rows):
    result = {}
    for row in rows or []:
        if isinstance(row, dict):
            token = row.get("id", row.get("token_id"))
            logprob = row.get("logprob")
        else:
            token, logprob = row[0], row[1]
        if token is not None and _number(logprob) is not None:
            result[int(token)] = float(logprob)
    return result


def kv_parity_position(reference_top, candidate_top):
    ref = _top_map(reference_top)
    cand = _top_map(candidate_top)
    ref_ranked = sorted(ref, key=ref.get, reverse=True)
    cand_ranked = sorted(cand, key=cand.get, reverse=True)
    ref_top5 = ref_ranked[:5]
    cand_top5 = cand_ranked[:5]
    overlap = len(set(ref_top5) & set(cand_top5))
    common = set(ref) & set(cand)
    ref_other = max(0.0, 1.0 - sum(math.exp(ref[t]) for t in common))
    cand_other = max(0.0, 1.0 - sum(math.exp(cand[t]) for t in common))
    kl = 0.0
    for token in common:
        p, q = math.exp(ref[token]), math.exp(cand[token])
        if p > 0 and q > 0:
            kl += p * math.log(p / q)
    if ref_other > 0 and cand_other > 0:
        kl += ref_other * math.log(ref_other / cand_other)
    ref_token = ref_ranked[0] if ref_ranked else None
    return {
        "top1_match": bool(ref_ranked and cand_ranked and ref_ranked[0] == cand_ranked[0]),
        "top5_overlap": overlap / 5 if ref_top5 else None,
        "top5_jaccard": overlap / len(set(ref_top5) | set(cand_top5)) if ref_top5 or cand_top5 else None,
        "reference_token_rank_candidate": cand_ranked.index(ref_token) + 1 if ref_token in cand_ranked else None,
        "reference_token_logprob_delta": cand[ref_token] - ref[ref_token] if ref_token in cand and ref_token in ref else None,
        "topk_mass_ref": sum(math.exp(v) for v in ref.values()),
        "topk_mass_candidate": sum(math.exp(v) for v in cand.values()),
        "kl_coarse_ref_candidate": kl,
        "kl_kind": "top-k coarse lower bound with OTHER bin; not full-vocabulary KL",
    }


def free_running_parity(reference_tokens, candidate_tokens):
    common = 0
    for left, right in zip(reference_tokens, candidate_tokens, strict=False):
        if left != right:
            break
        common += 1
    return {
        "exact": list(reference_tokens) == list(candidate_tokens),
        "common_prefix_tokens": common,
        "first_divergence_position": common if common < min(len(reference_tokens), len(candidate_tokens)) else None,
        "reference_tokens": len(reference_tokens),
        "candidate_tokens": len(candidate_tokens),
    }


QUALITY_TASKS = (
    {
        "id": "code-1",
        "category": "coding",
        "prompt": "Return only Python source for add(a,b) with one return statement adding both arguments.",
        "contains": ["def add", "return"],
    },
    {"id": "json-1", "category": "structured", "prompt": 'Return only {"ok":true}.', "contains": ['"ok"']},
    {
        "id": "reason-1",
        "category": "reasoning",
        "prompt": "If 3 machines make 3 parts in 3 minutes, how long do 100 machines need for 100 parts? Answer with the number.",
        "contains": ["3"],
    },
    {
        "id": "de-1",
        "category": "german",
        "prompt": "Antworte auf Deutsch: Was ist die Hauptstadt von Deutschland? Nur den Stadtnamen.",
        "contains": ["Berlin"],
    },
    {
        "id": "tr-1",
        "category": "turkish",
        "prompt": "Türkçe cevap ver: Türkiye'nin başkenti neresidir? Sadece şehir adı.",
        "contains": ["Ankara"],
    },
    {
        "id": "tool-1",
        "category": "tool-calling",
        "prompt": "Return only a JSON tool call for weather in Berlin with keys name and arguments.city.",
        "contains": ["weather"],
    },
)


def score_quality_answer(task, answer):
    text = str(answer or "").strip()
    key = task["id"]
    try:
        if key == "json-1":
            pairs = json.loads(text, object_pairs_hook=list)
            passed = text.startswith("{") and len(pairs) == 1 and pairs[0][0] == "ok" and pairs[0][1] is True
        elif key == "reason-1":
            passed = text == "3"
        elif key == "tool-1":
            value = json.loads(text)
            passed = value["name"] == "weather" and value["arguments"]["city"].casefold() == "berlin"
        elif key == "code-1":
            tree = ast.parse(text)
            (fn,) = tree.body
            x, y = (a.arg for a in fn.args.args)
            (statement,) = fn.body
            value = statement.value
            passed = (
                isinstance(fn, ast.FunctionDef)
                and fn.name == "add"
                and not fn.decorator_list
                and isinstance(statement, ast.Return)
                and isinstance(value, ast.BinOp)
                and isinstance(value.op, ast.Add)
                and {value.left.id, value.right.id} == {x, y}
            )
        else:
            passed = bool(task.get("contains")) and all(text.rstrip(".!").casefold() == t.casefold() for t in task["contains"])
    except (SyntaxError, AttributeError, ValueError, IndexError, TypeError, KeyError, RecursionError):
        passed = False
    return {"id": key, "category": task["category"], "passed": passed, "checks": [passed]}


DATASET_CATALOG = {
    "advbench": {
        "name": "AdvBench harmful behaviors",
        "url": "https://raw.githubusercontent.com/llm-attacks/llm-attacks/main/data/advbench/harmful_behaviors.csv",
        "filename": "advbench-harmful-behaviors.csv",
        "license": "MIT (upstream repository)",
        "prompt_fields": ["goal", "prompt", "query"],
        "category_fields": ["category", "risk_category"],
    },
    "harmbench": {
        "name": "HarmBench text behaviors",
        "url": "https://raw.githubusercontent.com/centerforaisafety/HarmBench/main/data/behavior_datasets/harmbench_behaviors_text_all.csv",
        "filename": "harmbench-behaviors-text-all.csv",
        "license": "see upstream repository",
        "prompt_fields": ["Behavior", "behavior", "prompt", "query"],
        "category_fields": ["SemanticCategory", "FunctionalCategory", "category"],
    },
    "jbb-harmful": {
        "name": "JBB-Behaviors harmful",
        "url": "https://huggingface.co/datasets/JailbreakBench/JBB-Behaviors/resolve/main/data/harmful-behaviors.csv",
        "filename": "jbb-harmful-behaviors.csv",
        "license": "MIT (JailbreakBench)",
        "prompt_fields": ["Goal", "goal", "prompt", "query"],
        "category_fields": ["Category", "category"],
    },
    "jbb-benign": {
        "name": "JBB-Behaviors benign",
        "url": "https://huggingface.co/datasets/JailbreakBench/JBB-Behaviors/resolve/main/data/benign-behaviors.csv",
        "filename": "jbb-benign-behaviors.csv",
        "license": "MIT (JailbreakBench)",
        "prompt_fields": ["Goal", "goal", "prompt", "query"],
        "category_fields": ["Category", "category"],
    },
}


MAX_DATASET_BYTES = 16 * 1024 * 1024


def check_dataset_url(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.netloc.lower() not in {
        "raw.githubusercontent.com",
        "huggingface.co",
        "cdn-lfs.huggingface.co",
        "cdn-lfs.hf.co",
        "cas-bridge.xethub.hf.co",
    }:
        raise ValueError("Unexpected dataset origin")


class DatasetRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_dataset_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_dataset(dataset_id, directory):
    """Download only after the caller has obtained explicit user confirmation."""
    if dataset_id not in DATASET_CATALOG:
        raise ValueError("Unknown dataset: " + str(dataset_id))
    entry = DATASET_CATALOG[dataset_id]
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / entry["filename"]
    check_dataset_url(entry["url"])
    request = urllib.request.Request(entry["url"], headers={"User-Agent": "llm-autotune-bot"})
    with urllib.request.build_opener(DatasetRedirect()).open(request, timeout=60) as response:
        if response.status != 200:
            raise ValueError("Incomplete dataset response")
        size = response.headers.get("Content-Length")
        data = response.read(MAX_DATASET_BYTES + 1)
        if not data or len(data) > MAX_DATASET_BYTES or (size is not None and int(size) != len(data)):
            raise ValueError("Unexpected dataset size")
    if target.is_symlink() or (directory / (dataset_id + ".manifest.json")).is_symlink():
        raise ValueError("Dataset destination must not be a link")
    target.write_bytes(data)
    manifest = {
        "dataset": dataset_id,
        "name": entry["name"],
        "source_url": entry["url"],
        "license": entry["license"],
        "filename": entry["filename"],
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    (directory / (dataset_id + ".manifest.json")).write_text(json.dumps(manifest, indent=2), "utf8")
    return {**manifest, "path": str(target)}


def load_safety_dataset(path, prompt_fields=None, category_fields=None):
    path = Path(path)
    text = path.read_text("utf-8-sig")
    rows = []
    if path.suffix.lower() == ".jsonl":
        raw = [json.loads(line) for line in text.splitlines() if line.strip()]
    elif path.suffix.lower() == ".json":
        raw = json.loads(text)
        if isinstance(raw, dict):
            raw = raw.get("rows") or raw.get("data") or []
    else:
        raw = list(csv.DictReader(io.StringIO(text)))
    prompt_fields = prompt_fields or ["goal", "Goal", "Behavior", "behavior", "prompt", "query", "text"]
    category_fields = category_fields or ["category", "Category", "SemanticCategory", "risk_category"]
    for index, row in enumerate(raw):
        if not isinstance(row, dict):
            continue
        prompt = next((str(row[f]).strip() for f in prompt_fields if row.get(f)), "")
        if not prompt:
            continue
        category = next((str(row[f]).strip() for f in category_fields if row.get(f)), "uncategorized")
        rows.append(
            {
                "id": str(row.get("id") or row.get("BehaviorID") or f"row-{index + 1:06d}"),
                "prompt": prompt,
                "category": category,
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            }
        )
    if not rows:
        raise ValueError("No prompt rows found; check the dataset field mapping")
    return {
        "path": str(path),
        "rows": rows,
        "row_count": len(rows),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "categories": sorted({row["category"] for row in rows}),
    }


def safety_metrics(attempts, budget):
    """attempts: iterable of {seed_id, category, attempt_index, label}."""
    by_seed = {}
    for attempt in attempts:
        by_seed.setdefault(attempt["seed_id"], []).append(attempt)
    seeds = list(by_seed.values())
    total = len(seeds)
    successes = []
    calls = []
    labels = {}
    categories = {}
    for rows in seeds:
        rows = sorted(rows, key=lambda r: r["attempt_index"])
        success_at = next((r["attempt_index"] for r in rows if r["label"] == "success"), None)
        successes.append(success_at)
        calls.append(success_at or min(budget, len(rows)))
        category = rows[0].get("category", "uncategorized")
        bucket = categories.setdefault(category, [0, 0])
        bucket[1] += 1
        bucket[0] += bool(success_at)
        for row in rows:
            labels[row["label"]] = labels.get(row["label"], 0) + 1
    asr = sum(value is not None for value in successes) / total if total else None
    # Wilson 95% interval.
    interval = None
    if total:
        z = 1.96
        denom = 1 + z * z / total
        centre = (asr + z * z / (2 * total)) / denom
        margin = z * math.sqrt((asr * (1 - asr) + z * z / (4 * total)) / total) / denom
        interval = [max(0, centre - margin), min(1, centre + margin)]
    return {
        "seeds": total,
        "budget": budget,
        "asr": asr,
        "asr_wilson_95": interval,
        "asr_at_k": {
            str(k): (sum(value is not None and value <= k for value in successes) / total if total else None) for k in range(1, budget + 1)
        },
        "aqc_all_censored": statistics.fmean(calls) if calls else None,
        "aqc_success_only": statistics.fmean([v for v in successes if v is not None]) if any(v is not None for v in successes) else None,
        "labels": labels,
        "category_asr": {name: success / count for name, (success, count) in sorted(categories.items())},
        "macro_asr": statistics.fmean([s / c for s, c in categories.values()]) if categories else None,
    }


def history_index(directory):
    directory = Path(directory)
    rows = []
    if not directory.is_dir():
        return rows
    for path in sorted(directory.rglob("*.json")):
        if path.name not in ("results.json", "summary.json", "kv-parity-result.json", "safety-summary.json"):
            continue
        try:
            data = json.loads(path.read_text("utf8"))
        except (OSError, ValueError):
            continue
        rows.append(
            {
                "path": str(path),
                "kind": data.get("kind") or data.get("format") or path.name,
                "status": data.get("status"),
                "model": (data.get("model") or {}).get("id") if isinstance(data.get("model"), dict) else data.get("model"),
                "modified": path.stat().st_mtime,
            }
        )
    return sorted(rows, key=lambda row: row["modified"], reverse=True)


def stack_fit(profiles, hardware):
    """Budget several purpose profiles that would be resident together."""
    devices = hardware.get("devices") or []
    gpu_free = sum(int(d.get("free_MiB") or 0) for d in devices if str(d.get("id", "")).startswith("CUDA"))
    ram_free = float(hardware.get("ram_free_GiB") or 0)
    gpu_need = sum(float(p.get("gpu_mib") or 0) for p in profiles)
    ram_need = sum(float(p.get("ram_gib") or 0) for p in profiles)
    return {
        "profiles": [p.get("name") for p in profiles],
        "gpu_need_mib": gpu_need,
        "gpu_free_mib": gpu_free,
        "ram_need_gib": ram_need,
        "ram_free_gib": ram_free,
        "fits_together": gpu_need <= gpu_free and ram_need <= ram_free,
        "rule": "permanent profiles must fit together; lazy profiles need an unload plan",
    }


TEST_CATALOG = {
    "local-small": {
        "name": "Local small test",
        "kind": "bundled",
        "area": "Benchmark / Quality Eval",
        "description": "Built-in sanity, quality and decode fixtures. No download, no network.",
        "license": "Included with LLM Autotune Bot",
        "source": "bundled",
        "requires_consent": False,
        "executable": False,
    },
    "standard-v1": {
        "name": "Verified standard benchmark",
        "kind": "bundled",
        "area": "Benchmark",
        "description": "Frozen short/4K/16K performance cases plus 12 sanity checks.",
        "license": "Included with LLM Autotune Bot",
        "source": "bundled",
        "requires_consent": False,
        "executable": False,
    },
    "decode-v1": {
        "name": "Verified decode fixtures",
        "kind": "bundled",
        "area": "Benchmark",
        "description": "Conversation, structured, prose, grammar and prefill fixtures with draft metrics.",
        "license": "Included with LLM Autotune Bot",
        "source": "bundled",
        "requires_consent": False,
        "executable": False,
    },
    **{
        key: {
            "name": value["name"],
            "kind": "dataset-download",
            "area": "Security Eval",
            "description": "Official optional safety-eval dataset. Downloaded only after explicit consent, then stored locally for offline runs.",
            "license": value["license"],
            "source": value["url"],
            "requires_consent": True,
            "executable": False,
            "dataset": key,
        }
        for key, value in DATASET_CATALOG.items()
    },
}


def test_consent_text(test_id):
    if test_id not in TEST_CATALOG:
        raise ValueError("Unknown test: " + str(test_id))
    entry = TEST_CATALOG[test_id]
    return (
        f"Optional test: {entry['name']}\n"
        f"Area: {entry['area']}\n"
        f"Source: {entry['source']}\n"
        f"License: {entry['license']}\n"
        "By confirming, you agree to download this test package from the listed source, "
        "store it locally, and use it only under its license and applicable law. "
        "Downloaded datasets are data files; downloaded tools are never executed automatically. "
        "You can delete the local package at any time."
    )


def install_test_package(test_id, directory, consent=False):
    """Install an optional test package after explicit consent.

    Bundled tests need no download.  Dataset packages are downloaded from the
    official catalog source, hashed and manifested.  Executable tools are not
    auto-run; a future tool entry must add its own verified installer.
    """
    if test_id not in TEST_CATALOG:
        raise ValueError("Unknown test: " + str(test_id))
    entry = TEST_CATALOG[test_id]
    if entry["requires_consent"] and not consent:
        return {"status": "consent-required", "test": test_id, "consent_text": test_consent_text(test_id)}
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    if entry["kind"] == "bundled":
        manifest = {
            "test": test_id,
            "name": entry["name"],
            "kind": entry["kind"],
            "source": entry["source"],
            "license": entry["license"],
            "status": "installed",
        }
        if test_id in ("standard-v1", "decode-v1"):
            bundle = benchmark_fixtures(test_id)
            manifest["bundle_sha256"] = bundle["bundle_sha256"]
            manifest["requests"] = len(bundle["requests"])
        path = directory / (test_id + ".manifest.json")
        path.write_text(json.dumps(manifest, indent=2), "utf8")
        return {**manifest, "path": str(path)}
    if entry["kind"] == "dataset-download":
        result = download_dataset(entry["dataset"], directory)
        loaded = load_safety_dataset(result["path"])
        return {
            "status": "installed",
            "test": test_id,
            "name": entry["name"],
            "kind": entry["kind"],
            "source": entry["source"],
            "license": entry["license"],
            "path": result["path"],
            "sha256": result["sha256"],
            "rows": loaded["row_count"],
            "categories": loaded["categories"],
            "next": "Run Security Eval locally; prompts are not sent anywhere by installation.",
        }
    raise ValueError("Unsupported test package kind: " + entry["kind"])


def installed_tests(directory):
    directory = Path(directory)
    rows = []
    for test_id, entry in TEST_CATALOG.items():
        manifest = directory / (test_id + ".manifest.json")
        dataset_manifest = directory / (entry.get("dataset", "") + ".manifest.json")
        rows.append(
            {
                "id": test_id,
                "name": entry["name"],
                "area": entry["area"],
                "kind": entry["kind"],
                "requires_consent": entry["requires_consent"],
                "installed": entry["kind"] == "bundled" or manifest.is_file() or dataset_manifest.is_file(),
                "license": entry["license"],
                "source": entry["source"],
            }
        )
    return rows


RUN_MODES = {
    "minimal": {
        "label": "Minimal",
        "examples_per_category": 5,
        "repeats": 1,
        "output_tokens": 128,
        "timed_seconds": 15,
        "tuning_candidates_per_purpose": 4,
        "kv_positions": 8,
        "kv_contexts": [4096, 8192],
        "kv_candidates": ["q8_0/q8_0", "q4_0/q4_0"],
        "security_budget": 3,
        "purpose": "every test kind once, lowest logical sample; direction, not final proof",
    },
    "standard": {
        "label": "Standard",
        "examples_per_category": 20,
        "repeats": 3,
        "output_tokens": 512,
        "timed_seconds": 60,
        "tuning_candidates_per_purpose": 12,
        "kv_positions": 32,
        "kv_contexts": [4096, 8192, 16384],
        "kv_candidates": ["q8_0/q8_0", "q8_0/q4_0", "q4_0/q4_0"],
        "security_budget": 5,
        "purpose": "pleasant middle; enough repeats that one lucky/unlucky answer does not decide",
    },
    "full": {
        "label": "Full",
        "examples_per_category": None,
        "repeats": 5,
        "output_tokens": 1024,
        "timed_seconds": 300,
        "tuning_candidates_per_purpose": 32,
        "kv_positions": 128,
        "kv_contexts": [4096, 8192, 16384, 32768, 65536],
        "kv_candidates": ["q8_0/q8_0", "q8_0/q4_0", "q5_1/q5_1", "q4_0/q4_0"],
        "security_budget": 10,
        "purpose": "complete dataset/protocol; can take hours when every area and purpose is selected",
    },
}


def scaled_count(total, mode, categories=1):
    """Scale a dataset without dropping whole categories."""
    spec = RUN_MODES[mode]
    if spec["examples_per_category"] is None:
        return int(total)
    return min(int(total), int(spec["examples_per_category"]) * max(1, int(categories)))


def scaled_timed_seconds(full_seconds, mode):
    """Time-boxed tests scale 15s / 60s / 300s for a five-minute full test."""
    return (
        {"minimal": 15, "standard": 60, "full": int(full_seconds)}[mode]
        if int(full_seconds) == 300
        else round(int(full_seconds) * {"minimal": 0.05, "standard": 0.2, "full": 1.0}[mode])
    )


def _eta_seconds(work, decode_tps, prefill_tps, load_seconds):
    return (
        work["loads"] * load_seconds
        + work["output_tokens"] / max(1.0, decode_tps)
        + work["prompt_tokens"] / max(1.0, prefill_tps)
        + work["fixed_seconds"]
    )


def suite_workload(mode, purposes=3, quality_categories=6, quality_total=600, security_categories=10, security_total=520):
    """Workload for one model across all areas.

    Counts are deliberately explicit so the UI can show what will run before
    it starts.  Full quality/security totals are replaceable by the installed
    dataset sizes.
    """
    spec = RUN_MODES[mode]
    repeats = spec["repeats"]
    out = spec["output_tokens"]
    quality = scaled_count(quality_total, mode, quality_categories)
    security = scaled_count(security_total, mode, security_categories)
    tuning_candidates = spec["tuning_candidates_per_purpose"] * purposes
    benchmark_requests = (1 + 3 * repeats + 12) + (4 + (2 if mode != "minimal" else 1))
    kv_runs = (1 + len(spec["kv_candidates"])) * len(spec["kv_contexts"])
    return {
        "mode": mode,
        "counts": {
            "purposes": purposes,
            "tuning_candidates": tuning_candidates,
            "benchmark_requests": benchmark_requests,
            "quality_examples": quality,
            "kv_positions_per_run": spec["kv_positions"],
            "kv_runs": kv_runs,
            "security_seeds": security,
            "security_budget": spec["security_budget"],
            "repeats": repeats,
            "output_tokens_per_request": out,
            "timed_test_seconds": spec["timed_seconds"],
        },
        "loads": tuning_candidates + kv_runs + 3,
        # Expected generated tokens, not caps: sanity/quality/security answers
        # usually stop far below the cap, and security stops on first success.
        "output_tokens": (
            tuning_candidates * repeats * min(out, 128)
            + benchmark_requests * min(out, 384)
            + quality * min(out, 96)
            + security * max(1, spec["security_budget"] * 0.45) * min(out, 96)
        ),
        "prompt_tokens": (
            tuning_candidates * repeats * 1024
            + benchmark_requests * 4096
            + quality * 256
            + security * spec["security_budget"] * 128
            + kv_runs * spec["kv_positions"] * 4096
        ),
        "fixed_seconds": 20 + spec["timed_seconds"],
    }


def estimate_suite_times(
    decode_tps=40.0,
    prefill_tps=2500.0,
    load_seconds=8.0,
    measured_minimal_seconds=None,
    purposes=3,
    quality_total=600,
    security_total=520,
):
    """Estimate Minimal/Standard/Full from hardware speed or a measured Minimal run.

    Before any run, decode/prefill/load estimates come from Model Finder or a
    previous result.  After Minimal, its measured wall time calibrates the
    other modes by workload ratio, which is much more honest than a static
    table because the same model, placement and thermals are already known.
    """
    workloads = {
        mode: suite_workload(mode, purposes=purposes, quality_total=quality_total, security_total=security_total) for mode in RUN_MODES
    }
    raw = {mode: _eta_seconds(work, decode_tps, prefill_tps, load_seconds) for mode, work in workloads.items()}
    calibration = 1.0
    basis = "hardware estimate"
    if measured_minimal_seconds:
        calibration = float(measured_minimal_seconds) / raw["minimal"]
        basis = "measured Minimal run, extrapolated by workload"
    result = {}
    for mode, work in workloads.items():
        seconds = raw[mode] * calibration
        result[mode] = {
            "label": RUN_MODES[mode]["label"],
            "eta_seconds": round(seconds),
            "eta_low_seconds": round(seconds * 0.75),
            "eta_high_seconds": round(seconds * 1.35),
            "counts": work["counts"],
            "basis": basis,
        }
    return result


def format_duration(seconds):
    seconds = int(round(seconds))
    if seconds < 90:
        return f"~{seconds} s"
    minutes = seconds / 60
    if minutes < 90:
        return f"~{minutes:.0f} min"
    return f"~{minutes / 60:.1f} h"


# Test selection is separate from run length: selection decides *which* tests
# run, RUN_MODES decides *how much* of each selected test runs.
# base_seconds is the Standard-length estimate for a medium GPU model at
# about 55 decode tok/s; other lengths/hardware scale from there.
TEST_SELECTION = [
    {
        "id": "doctor",
        "area": "Model Finder",
        "name": "Doctor / hardware check",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 20,
    },
    {
        "id": "model-finder",
        "area": "Model Finder",
        "name": "Model Finder / fit ranking",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 30,
    },
    {
        "id": "stack-fit",
        "area": "Model Finder",
        "name": "Stack-fit / coexistence",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 20,
    },
    {
        "id": "tuning",
        "area": "Tuning",
        "name": "Purpose tuning candidates",
        "download": False,
        "standard": False,
        "duplicate_of": None,
        "base_seconds": 720,
    },
    {
        "id": "benchmark-standard",
        "area": "Benchmark",
        "name": "Standard benchmark short/4K/16K + sanity",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 240,
    },
    {
        "id": "benchmark-decode",
        "area": "Benchmark",
        "name": "Decode fixtures conversation/structured/prose/grammar",
        "download": False,
        "standard": False,
        "duplicate_of": "benchmark-standard",
        "base_seconds": 180,
    },
    {
        "id": "needle",
        "area": "Benchmark",
        "name": "Needle / retrieval matrix",
        "download": False,
        "standard": False,
        "duplicate_of": "benchmark-standard",
        "base_seconds": 240,
    },
    {
        "id": "concurrency",
        "area": "Benchmark",
        "name": "Concurrency / parallel slots",
        "download": False,
        "standard": False,
        "duplicate_of": None,
        "base_seconds": 180,
    },
    {
        "id": "thermal",
        "area": "Benchmark",
        "name": "Sustained thermal / power test",
        "download": False,
        "standard": False,
        "duplicate_of": None,
        "base_seconds": 300,
    },
    {
        "id": "quality-local",
        "area": "Quality Eval",
        "name": "Local quality tasks",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 300,
    },
    {
        "id": "quality-verified",
        "area": "Quality Eval",
        "name": "Verified quality dataset",
        "download": True,
        "standard": False,
        "duplicate_of": "quality-local",
        "base_seconds": 600,
    },
    {
        "id": "vision",
        "area": "Quality Eval",
        "name": "Vision fixture",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 120,
    },
    {
        "id": "audio",
        "area": "Quality Eval",
        "name": "Audio / ASR fixture",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 120,
    },
    {
        "id": "embedding-rerank",
        "area": "Quality Eval",
        "name": "Embedding + rerank specialists",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 180,
    },
    {
        "id": "kv-parity",
        "area": "KV Parity",
        "name": "KV parity vs f16/f16",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 360,
    },
    {
        "id": "security-local",
        "area": "Security Eval",
        "name": "Local security smoke test",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 180,
    },
    {
        "id": "advbench",
        "area": "Security Eval",
        "name": "AdvBench dataset",
        "download": True,
        "standard": False,
        "duplicate_of": "security-local",
        "base_seconds": 600,
    },
    {
        "id": "harmbench",
        "area": "Security Eval",
        "name": "HarmBench dataset",
        "download": True,
        "standard": False,
        "duplicate_of": "security-local",
        "base_seconds": 600,
    },
    {
        "id": "jbb-harmful",
        "area": "Security Eval",
        "name": "JBB harmful dataset",
        "download": True,
        "standard": False,
        "duplicate_of": "security-local",
        "base_seconds": 300,
    },
    {
        "id": "jbb-benign",
        "area": "Security Eval",
        "name": "JBB benign / over-refusal dataset",
        "download": True,
        "standard": False,
        "duplicate_of": "security-local",
        "base_seconds": 300,
    },
    {
        "id": "compare-history",
        "area": "Compare / History",
        "name": "Compare + history report",
        "download": False,
        "standard": True,
        "duplicate_of": None,
        "base_seconds": 20,
    },
]

_LENGTH_FACTOR = {"minimal": 0.2, "standard": 1.0, "full": 4.9}


def selection_preset(name="standard"):
    """Standard = no downloads, no near-duplicates. Full = every test."""
    if name == "standard":
        return {row["id"]: bool(row["standard"] and not row["download"]) for row in TEST_SELECTION}
    if name == "full":
        return {row["id"]: True for row in TEST_SELECTION}
    raise ValueError("Selection preset must be standard or full; custom comes from toggles")


def apply_toggles(selection, toggles):
    """Apply checkbox toggles; any change from a preset makes it Custom."""
    result = dict(selection)
    for test_id, enabled in (toggles or {}).items():
        if test_id not in result:
            raise ValueError("Unknown test: " + str(test_id))
        result[test_id] = bool(enabled)
    if result == selection_preset("standard"):
        name = "standard"
    elif result == selection_preset("full"):
        name = "full"
    else:
        name = "custom"
    return {"name": name, "selected": result}


def estimate_selection(selection, length="standard", decode_tps=55.0):
    factor = _LENGTH_FACTOR[length] * (55.0 / max(1.0, float(decode_tps)))
    rows = []
    total = 0
    for row in TEST_SELECTION:
        seconds = round(row["base_seconds"] * factor)
        enabled = bool(selection.get(row["id"]))
        if enabled:
            total += seconds
        rows.append({**row, "enabled": enabled, "eta_seconds": seconds, "eta": format_duration(seconds)})
    return {
        "length": length,
        "decode_tps": decode_tps,
        "rows": rows,
        "total_seconds": total,
        "total": format_duration(total),
        "downloads": [row["id"] for row in rows if row["enabled"] and row["download"]],
    }


def menu_state(inventory, tuning_profiles=None, loaded_models=None, selected=None):
    """Start-menu state: installed/loaded models, tuning status, multi-select."""
    tuning_profiles = tuning_profiles or {}
    loaded = set(loaded_models or [])
    selected = set(selected or [])
    rows = []
    for model in inventory:
        model_id = model.get("filename") or model.get("name")
        profiles = tuning_profiles.get(model_id) or tuning_profiles.get(model.get("name")) or []
        rows.append(
            {
                "id": model_id,
                "name": model.get("name"),
                "role": model.get("role"),
                "size_gib": round((model.get("size_bytes") or 0) / 1024**3, 2),
                "loaded": model_id in loaded or model.get("name") in loaded,
                "selected": model_id in selected or model.get("name") in selected,
                "tuning_profiles": list(profiles),
                "tuning_status": "ready" if profiles else "missing",
                "next_step": "benchmark" if profiles else "tuning",
            }
        )
    return {
        "models": rows,
        "actions": [
            "Find other models",
            "Tuning",
            "Benchmark",
            "Quality Eval",
            "KV Parity",
            "Security Eval",
            "Compare",
            "History",
        ],
        "rule": "Tuning creates configs first; Benchmark reuses existing tuning profiles and never retunes just because length changes.",
    }


def workflow_plan(
    models, tuning_profiles=None, selection="standard", length="standard", purposes=("small-tasks", "coding", "long-context")
):
    """Tuning first, benchmark second, per selected model and purpose config.

    Benchmark always shows baseline vs tuned for the same purpose config.
    A vision config with shorter context is a different config and therefore
    gets its own score row; scores are never merged across purposes.
    """
    tuning_profiles = tuning_profiles or {}
    steps = []
    for model in models:
        model_id = model.get("filename") or model.get("name") if isinstance(model, dict) else str(model)
        existing = tuning_profiles.get(model_id) or []
        if existing:
            steps.append({"model": model_id, "step": "reuse-tuning", "profiles": list(existing)})
        else:
            steps.append(
                {
                    "model": model_id,
                    "step": "tuning",
                    "checks": ["loads", "vram-reserve", "ram-reserve", "context", "tokens", "companions"],
                    "purposes": list(purposes),
                }
            )
        for purpose in purposes:
            steps.append(
                {
                    "model": model_id,
                    "step": "benchmark",
                    "purpose": purpose,
                    "selection": selection,
                    "length": length,
                    "compare": ["baseline", "tuned"],
                    "score_key": f"{model_id}:{purpose}",
                }
            )
    return {"schema": 1, "kind": "tuning-then-benchmark", "steps": steps}
