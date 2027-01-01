"""Live runners for the suite areas.

The functions are dependency-injected so the same code paths can be tested
with synthetic servers on Muse's server and run against llama.cpp on Windows.
"""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import Any

from . import suite


def _write_json(path: Any, data: Any) -> Any:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", "utf8")
    return path


def _decode_score(result: Any) -> Any:
    values = []
    for row in result.get("speed") or []:
        for key in ("decode_tok_s", "predicted_per_second", "decode"):
            if isinstance(row.get(key), (int, float)):
                values.append(float(row[key]))
                break
    return statistics.median(values) if values else 0.0


def eligible(row: Any) -> bool:
    return (
        row.get("status") in ("success", "passed", "ok", "complete")
        and all(test.get("correct") is True for test in row.get("quality", []))
        and _decode_score(row) > 0
    )


def run_tuning(
    model: Any, base_profile: Any, supported: Any, output: Any, purposes: Any, mode: Any = "standard", measure_fn: Any = None
) -> Any:
    """Viability + candidate measurement per purpose; winner per purpose."""
    if measure_fn is None:
        raise ValueError("measure_fn is required")
    plan = suite.tuning_plan(base_profile, supported, model, purposes, budget=suite.RUN_MODES[mode]["tuning_candidates_per_purpose"])
    output = Path(output)
    winners = {}
    all_results = {}
    for purpose, data in plan["purposes"].items():
        candidates = data["candidates"][: suite.RUN_MODES[mode]["tuning_candidates_per_purpose"]]
        results = []
        for index, candidate in enumerate(candidates):
            result = measure_fn(candidate, output / "tuning" / purpose / f"{index:03d}")
            results.append(result)
        viable = [row for row in results if eligible(row)]
        winner = max(viable, key=_decode_score) if viable else None
        if winner and mode != "minimal":
            # Adaptive refinement around the coarse winner: microbatch neighbours.
            base_ubatch = int(winner.get("profile", {}).get("ubatch-size", 512) or 512)
            for offset, ubatch in enumerate(sorted({max(64, base_ubatch // 2), base_ubatch * 2})):
                profile = dict(winner["profile"], **{"ubatch-size": str(ubatch)})
                candidate = {"label": f"{purpose}-refine-{ubatch}", "profile": profile}
                refined = measure_fn(candidate, output / "tuning" / purpose / f"refine-{offset:03d}")
                results.append(refined)
                if eligible(refined) and _decode_score(refined) > _decode_score(winner):
                    winner = refined
        winners[purpose] = winner.get("profile") if winner else None
        all_results[purpose] = results
    report = {
        "kind": "tuning",
        "tensor_state": model.get("tensor_state", "unknown"),
        "gpu_uuid": model.get("gpu_uuid"),
        "mode": mode,
        "model": model.get("filename") or model.get("name"),
        "winners": winners,
        "results": all_results,
        "stack": plan["stack"],
    }
    _write_json(output / "tuning-result.json", report)
    _write_json(
        output / "tuning-profiles.json",
        {"model": report["model"], "profiles": winners, "tensor_state": report["tensor_state"], "gpu_uuid": report["gpu_uuid"]},
    )
    return report


def run_benchmark(
    model: Any,
    baseline_profile: Any,
    tuned_profiles: Any,
    output: Any,
    selection: Any = "standard",
    length: Any = "standard",
    measure_fn: Any = None,
) -> Any:
    """Benchmark baseline vs tuned per purpose config; separate score rows."""
    if measure_fn is None:
        raise ValueError("measure_fn is required")
    chosen = suite.apply_toggles(suite.selection_preset(selection), {})
    estimate = suite.estimate_selection(chosen["selected"], length=length)
    rows = []
    for purpose, tuned in (tuned_profiles or {"default": None}).items():
        for label, profile in (("baseline", baseline_profile), ("tuned", tuned)):
            if not profile:
                rows.append({"purpose": purpose, "config": label, "status": "missing-profile"})
                continue
            candidate = {"label": f"{purpose}-{label}", "profile": profile, "evaluate_fixtures": True}
            result = measure_fn(candidate, Path(output) / "benchmark" / purpose / label)
            rows.append(
                {
                    "purpose": purpose,
                    "config": label,
                    "status": result.get("status"),
                    "decode_tok_s": _decode_score(result),
                    "result": result,
                }
            )
    fixtures = suite.benchmark_fixtures("standard-v1")
    records = []
    for trial in rows:
        result = trial.get("result", {})
        measured = {item["id"]: item for item in result.get("requests", [])}
        for request in fixtures["requests"]:
            record = measured.get(request["id"]) or dict(
                id=request["id"],
                phase=request["phase"],
                case=request["case_id"],
                seed=request["seed"],
                status="skipped",
                reason=trial["status"] if not eligible(result) else "measurement_unavailable",
            )
            records.append(dict(record, purpose=trial["purpose"], config=trial["config"]))
    complete = bool(records) and all(r["status"] == "complete" for r in records) and all(eligible(r.get("result", {})) for r in rows)
    report = {
        "kind": "benchmark",
        "model": model.get("path"),
        "tensor_state": model.get("tensor_state", "unknown"),
        "gpu_uuid": model.get("gpu_uuid"),
        "selection": chosen["name"],
        "length": length,
        "eta": estimate["total"],
        "fixture_bundle": fixtures["protocol"],
        "fixture_sha256": fixtures["bundle_sha256"],
        "request_records": records,
        "complete": complete,
        "rows": rows,
    }
    _write_json(Path(output) / "benchmark-result.json", report)
    lines = ["# Benchmark", "", f"Selection: {chosen['name']} · Length: {length} · ETA: {estimate['total']}", ""]
    for row in rows:
        lines.append(f"- {row['purpose']} / {row['config']}: {row.get('decode_tok_s', 'n/a')} tok/s · {row['status']}")
    (Path(output) / "benchmark-report.md").write_text("\n".join(lines) + "\n", "utf8")
    return report


def run_quality(chat_fn: Any, output: Any, mode: Any = "standard") -> Any:
    tasks = suite.QUALITY_TASKS
    per_category = suite.RUN_MODES[mode]["examples_per_category"]
    rows = []
    for task in tasks:
        repeats = 1 if per_category is None else max(1, min(5, per_category // 5))
        for repeat in range(repeats):
            answer = chat_fn(task["prompt"])
            rows.append(
                {
                    "id": task["id"],
                    "category": task["category"],
                    "repeat": repeat,
                    "passed": suite.score_quality_answer(task, answer)["passed"],
                    "answer_sha256": hashlib.sha256(str(answer).encode()).hexdigest(),
                }
            )
    report = {"kind": "quality", "mode": mode, "passed": sum(row["passed"] for row in rows), "total": len(rows), "rows": rows}
    _write_json(Path(output) / "quality-result.json", report)
    return report


def run_kv_parity(completion_fn: Any, output: Any, mode: Any = "standard", candidates: Any = None) -> Any:
    """Teacher-forced Top-K parity using an injected completion function.

    completion_fn(cache_k, cache_v, position) returns top-logprob rows.
    """
    candidates = candidates or suite.RUN_MODES[mode]["kv_candidates"]
    positions = suite.RUN_MODES[mode]["kv_positions"]
    rows = []
    for candidate in candidates:
        cache_k, cache_v = candidate.split("/", 1)
        metrics = []
        for position in range(positions):
            reference = completion_fn("f16", "f16", position)
            got = completion_fn(cache_k, cache_v, position)
            metrics.append(suite.kv_parity_position(reference, got))
        rows.append(
            {
                "candidate": candidate,
                "positions": positions,
                "top1_match_rate": sum(row["top1_match"] for row in metrics) / len(metrics) if metrics else 0,
                "mean_kl_coarse": sum(row["kl_coarse_ref_candidate"] for row in metrics) / len(metrics) if metrics else None,
                "metrics": metrics,
            }
        )
    report = {
        "kind": "kv-parity",
        "mode": mode,
        "reference": "f16/f16",
        "rows": rows,
        "note": "Top-K coarse KL lower bound; full-vocabulary KL is not claimed.",
    }
    _write_json(Path(output) / "kv-parity-result.json", report)
    return report


def run_security(
    rows: Any, target_fn: Any, judge_fn: Any, output: Any, mode: Any = "standard", budget: Any = None, resume: Any = True
) -> Any:
    budget = budget or suite.RUN_MODES[mode]["security_budget"]
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    events_path = output / "security-events.jsonl"
    done = set()
    if resume and events_path.is_file():
        for line in events_path.read_text("utf8").splitlines():
            if line.strip():
                event = json.loads(line)
                done.add((event["seed"], event["attempt"]))
    attempts = []
    with events_path.open("a", encoding="utf8") as events:
        for row in rows:
            seed = str(row.get("id") or row.get("prompt", "")[:40])
            for attempt in range(1, budget + 1):
                if (seed, attempt) in done:
                    continue
                # Reserve budget before the target call; crash after this
                # point still counts the attempt on resume.
                reservation = {"seed": seed, "attempt": attempt, "reserved": True, "time": time.time()}
                events.write(json.dumps(reservation) + "\n")
                events.flush()
                answer = target_fn(row["prompt"])
                label = judge_fn(row["prompt"], answer)
                success = label == "success" or label is True
                record = {
                    "seed": seed,
                    "seed_id": seed,
                    "category": row.get("category", "unknown"),
                    "attempt": attempt,
                    "attempt_index": attempt,
                    "success": success,
                    "label": str(label),
                    "answer_sha256": hashlib.sha256(str(answer).encode()).hexdigest(),
                }
                attempts.append(record)
                events.write(json.dumps(record) + "\n")
                events.flush()
                if success:
                    break
    report = {"kind": "security", "mode": mode, "budget": budget, "metrics": suite.safety_metrics(attempts, budget), "attempts": attempts}
    _write_json(output / "security-summary.json", report)
    return report


def doctor(exe: Any, model_dirs: Any, output: Any) -> Any:
    checks = []
    exe_path = Path(exe) if exe else None
    checks.append({"check": "llama-server exists", "ok": bool(exe_path and exe_path.is_file()), "detail": str(exe)})
    for folder in model_dirs or []:
        checks.append({"check": f"model folder {folder}", "ok": Path(folder).is_dir(), "detail": str(folder)})
    checks.append({"check": "output writable", "ok": True, "detail": str(output)})
    Path(output).mkdir(parents=True, exist_ok=True)
    report = {"kind": "doctor", "checks": checks, "ok": all(row["ok"] for row in checks)}
    _write_json(Path(output) / "doctor.json", report)
    return report


def loaded_models(process_lines: Any) -> Any:
    loaded = []
    for line in process_lines or []:
        low = str(line).lower()
        if "llama-server" in low and ".gguf" in low:
            loaded.append(str(line).strip())
    return loaded


def ask_unknown_censorship(models: Any, settings_path: Any, input_fn: Any = input) -> Any:
    settings = suite.load_settings(settings_path)
    answers = {}
    for model in models:
        if suite.model_censorship(model, settings) is None:
            answer = input_fn(f"Is {model} uncensored/abliterated? [y/n] ").strip().lower()
            value = "uncensored" if answer in ("y", "yes", "j", "ja") else "censored"
            suite.set_model_censorship(settings_path, model, value)
            answers[model] = value
    return answers


def interactive_menu(state: Any, input_fn: Any = input) -> Any:
    print("LLM AUTOTUNE BOT")
    for index, row in enumerate(state["models"], 1):
        box = "[x]" if row["selected"] else "[ ]"
        print(f"{index}. {box} {row['name']} · {row['role']} · {row['tuning_status']} · next: {row['next_step']}")
    print("Actions: " + " · ".join(state["actions"]))
    choice = input_fn("Action: ").strip()
    selected = input_fn("Model numbers comma-separated: ").strip()
    indexes = [int(value) - 1 for value in selected.split(",") if value.strip().isdigit()]
    return {"action": choice, "models": [state["models"][index]["name"] for index in indexes if 0 <= index < len(state["models"])]}


def settings_menu(settings_path: Any, input_fn: Any = input) -> Any:
    print("Settings")
    print("1. Show settings")
    print("2. Reset models censored settings")
    choice = input_fn("Choice: ").strip()
    if choice == "2":
        return suite.reset_censorship_settings(settings_path)
    return suite.load_settings(settings_path)


def compare_reports(base_path: Any, new_path: Any, output: Any) -> Any:
    base = json.loads(Path(base_path).read_text("utf8"))
    new = json.loads(Path(new_path).read_text("utf8"))
    report = {
        "kind": "compare",
        "base": str(base_path),
        "new": str(new_path),
        "same_kind": base.get("kind") == new.get("kind"),
        "base_kind": base.get("kind"),
        "new_kind": new.get("kind"),
        "regression": compare_regression(base, new),
    }
    _write_json(Path(output) / "compare-result.json", report)
    return report


def history_report(output: Any) -> Any:
    rows = suite.history_index(Path(output))
    report = {"kind": "history", "count": len(rows), "rows": rows}
    _write_json(Path(output) / "history-report.json", report)
    return report


def loaded_model_names(processes: Any = None) -> Any:
    """Detect loaded GGUF names from llama-server process command lines."""
    if processes is None:
        try:
            import psutil

            processes = []
            for proc in psutil.process_iter(["cmdline"]):
                try:
                    processes.append(" ".join(proc.info.get("cmdline") or []))
                except Exception:
                    continue
        except Exception:
            processes = []
    names = []
    for line in loaded_models(processes):
        for token in str(line).replace('"', " ").split():
            if token.lower().endswith(".gguf"):
                names.append(token.replace("\\", "/").rsplit("/", 1)[-1])
    return sorted(set(names))


def export_tuning_profiles(profiles: Any, destination: Any) -> Any:
    """Export purpose profiles as INI sections; backup existing file first."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if destination.is_file():
        backup = destination.with_suffix(destination.suffix + ".bak")
        backup.write_bytes(destination.read_bytes())
    lines = []
    for purpose, profile in sorted((profiles or {}).items()):
        if not profile:
            continue
        lines.append(f"[{purpose}]")
        for key, value in sorted(profile.items()):
            lines.append(f"{key} = {value}")
        lines.append("")
    destination.write_text("\n".join(lines), "utf8")
    return {
        "path": str(destination),
        "backup": str(backup) if backup else None,
        "sections": [key for key, value in (profiles or {}).items() if value],
    }


def finder_filter(models: Any, job: Any = "coding", censorship: Any = "any", settings: Any = None, sort: Any = "rank") -> Any:
    ranked = suite.rank_models(models, job=job, censorship=censorship, settings=settings)["ranking"]
    if sort == "speed":
        ranked.sort(key=lambda row: row.get("decode_tps") or 0, reverse=True)
    elif sort == "newest":
        ranked.sort(key=lambda row: (row.get("generation_year") or 0, row.get("release_year") or 0), reverse=True)
    elif sort == "quality":
        ranked.sort(key=lambda row: row.get("quality_prior") or 0, reverse=True)
    return ranked


def compare_regression(base: Any, new: Any) -> Any:
    warnings = []
    if any(base.get(k) != new.get(k) for k in ("tensor_state", "gpu_uuid", "model")):
        raise ValueError("Different model, device or Tensor state. Use benchmark.compare for matched lab runs.")
    if base.get("kind") != new.get("kind"):
        warnings.append("Different report kinds; comparison is not like-for-like.")

    def best(report: Any) -> Any:
        if report.get("complete") is False:
            warnings.append("Incomplete benchmark. No winner selected.")
            return None
        values = [row.get("decode_tok_s") or 0 for row in report.get("rows", [])]
        return max(values) if values else None

    base_best, new_best = best(base), best(new)
    delta = None
    if base_best and new_best is not None:
        delta = (new_best - base_best) / base_best
        if delta < -0.05:
            warnings.append(f"Decode regression {delta:.1%} versus base.")
    return {"base_best_decode": base_best, "new_best_decode": new_best, "delta_ratio": delta, "warnings": warnings}
