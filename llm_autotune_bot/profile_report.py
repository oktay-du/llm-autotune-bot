"""Evidence-based model ratings and a single annotated llama.cpp INI export."""

from __future__ import annotations

import json
import os
import re
import statistics
from collections import defaultdict
from pathlib import Path

from rich.table import Table
from rich.console import Group
from rich.text import Text

from .core import VOLATILE, fingerprint

CATEGORIES = (
    "short-text",
    "long-text",
    "coding",
    "long-coding",
    "vision",
    "reasoning",
    "math",
    "tool-use",
    "ocr",
    "grounding",
    "embedding",
    "reranking",
    "asr",
    "fast-response",
    "low-memory",
)
LONG_CONTEXT = 16384


# Shared by the live view, rankings, CSV and INI. Values are requested settings.
HELP = dict(
    line.split(" ", 1)
    for line in """
device Rechengerät im Profil, z. B. CUDA0 für die erste sichtbare NVIDIA-GPU
ctx-size Kontext in Tokens für Eingabe und Antwort zusammen
cache-type-k Format der Schlüssel im KV-Speicher für frühere Tokens
cache-type-v Format der Werte im KV-Speicher für frühere Tokens
flash-attn Speichersparende Attention-Berechnung
batch-size Maximal gemeinsam verarbeitete Tokens
ubatch-size Tokens pro physischem Rechenschritt innerhalb eines Batch
threads CPU-Threads für die Ausgabe
threads-batch CPU-Threads für die Eingabeverarbeitung
n-gpu-layers Angeforderte GPU-Schichten, 99 ist kein Nachweis für 99 geladene Schichten
parallel Anzahl paralleler Anfragen, die sich den Kontext teilen können
cpu-moe Expertengewichte im Arbeitsspeicher halten
n-cpu-moe Erste N Schichten mit Expertengewichten im Arbeitsspeicher
moe-cache-mib GPU-Puffer für ausgelagerte Experten in MiB
moe-cache-fit Fehlende Experten- und Cachewerte automatisch an freien Speicher anpassen
moe-cache-cpu-share Anteil der Cache-Fehltreffer für die CPU, 0.1 bedeutet 10 %
spec-type Verfahren für vorab vorgeschlagene Tokens, etwa MTP oder DFlash
spec-draft-n-max Höchstzahl vorgeschlagener Tokens pro Schritt
spec-draft-n-min Mindestzahl vorgeschlagener Tokens
spec-draft-p-min Wahrscheinlichkeitsschwelle für Tokenvorschläge
spec-draft-n-ubatch Größe der Teilblöcke beim Vorschlagen
spec-draft-threads CPU-Threads des Vorschlagsmodells
spec-draft-threads-batch CPU-Threads für dessen Eingabe
spec-draft-type-k Schlüsselformat des Vorschlagsmodells
spec-draft-type-v Werteformat des Vorschlagsmodells
spec-draft-device Gerät des Vorschlagsmodells
spec-draft-model Datei für Tokenvorschläge
n-gpu-layers-draft Angeforderte GPU-Schichten des Vorschlagsmodells
spec-ngram-mod-n-match Länge der gesuchten Tokenfolge
spec-ngram-mod-n-max Maximale Vorschlagslänge per Textsuche
fit Speicherbedarf automatisch anpassen
fit-target Angestrebter freier Gerätespeicher in MiB bei aktivem Fit
cache-ram Limit des Prompt-Caches im RAM in MiB
cache-reuse Mindestlänge für die Wiederverwendung von Tokenblöcken
kv-unified Gemeinsamer KV-Speicher für alle Slots
no-kv-unified Getrennte KV-Speicher pro Slot
no-kv-offload KV-Speicher auf der CPU belassen
no-mmap Speicherabbildung der Modelldatei deaktivieren
load-mode Ladeverfahren der Gewichte
lazy-mode Bestimmte Tensoren erst bei Bedarf lesen
split-mode Aufteilung der Gewichte auf mehrere GPUs
override-tensor Abweichende Speicherzuordnung einzelner Tensoren
mmproj Projektor für Bild- oder Audioeingaben
mmproj-device Gerät für den Projektor
mmproj-offload Projektor auf der GPU berechnen
no-mmproj-offload Projektor auf der CPU belassen
lora Zusätzliche Modellanpassung
model Datei mit den Modellgewichten
embedding Text als Zahlenvektor darstellen
pooling Zusammenfassung von Tokenvektoren
rerank Suchtreffer nach Relevanz bewerten
chat-template-file Vorlage für das Gesprächsformat
chat-template-kwargs Parameter der Gesprächsvorlage
jinja Jinja-Vorlagen für Nachrichten verwenden
reasoning Verarbeitung von Denkschritten
reasoning-budget Tokenbudget für Denkschritte
reasoning-format Ausgabeformat der Denkschritte
temp Temperatur der Tokenwahl, 0 wählt deterministisch
top-k Auswahl auf die K wahrscheinlichsten Tokens begrenzen
top-p Auswahl nach kumulierter Wahrscheinlichkeit
min-p Mindestwahrscheinlichkeit relativ zum wahrscheinlichsten Token
presence-penalty Abschlag für bereits verwendete Tokens
repeat-penalty Gewichtung gegen Wiederholungen, 1 ist neutral
""".strip().splitlines()
)
for alias, original in {
    "draft-p-min": "spec-draft-p-min",
    "model-draft": "spec-draft-model",
    "device-draft": "spec-draft-device",
    "cache-type-k-draft": "spec-draft-type-k",
    "cache-type-v-draft": "spec-draft-type-v",
    "gpu-layers": "n-gpu-layers",
    "gpu-layers-draft": "n-gpu-layers-draft",
}.items():
    HELP[alias] = HELP[original]


def config_values(profile):
    return {
        k: str(profile[k])
        for k in sorted(
            profile.keys() - VOLATILE,
            key=lambda k: (k not in HELP, list(HELP).index(k) if k in HELP else k),
        )
    }


def explain(k):
    return HELP.get(k, "Zusatzoption, siehe llama-server --help für --" + k)


def brief(k, v):
    return (
        Path(v).name
        if k in ("model", "lora", "mmproj", "spec-draft-model", "model-draft", "chat-template-file")
        else v
    )


def config_summary(profile):
    p = config_values(profile)
    groups = [
        ("Kontext", "ctx-size"),
        ("KV K/V", "cache-type-k", "cache-type-v"),
        ("Flash", "flash-attn"),
        ("Batch/Teil", "batch-size", "ubatch-size"),
        ("Threads Ausgabe/Eingabe", "threads", "threads-batch"),
        ("GPU-Layer", "n-gpu-layers"),
        ("Slots", "parallel"),
        ("MoE MiB", "moe-cache-mib"),
        ("MoE Auto", "moe-cache-fit"),
        ("CPU-MoE", "cpu-moe"),
        ("Spekulation", "spec-type"),
        ("Entwurf", "spec-draft-n-max"),
        ("Vision/Audio", "mmproj"),
    ]
    return [
        g[0] + " " + ("/".join(brief(k, p.get(k, "–")) for k in g[1:]))
        for g in groups
        if any(k in p for k in g[1:])
    ]


def config_table(profiles):
    table = Table(
        expand=True,
        title="Profilwerte im Vergleich · – = nicht gesetzt",
        border_style="green",
        header_style="bold bright_green",
        show_lines=False,
        padding=(0, 1),
    )
    table.add_column("Option", ratio=5)
    for i in range(len(profiles)):
        table.add_column(f"Platz {i + 1}", ratio=3)
    table.add_column("Bedeutung", ratio=8)
    for k in config_values({k: v for p in profiles for k, v in p.items()}):
        vals = [str(p.get(k, "–")) for p in profiles]
        style = "bold bright_green" if len(set(vals)) > 1 else "white"
        table.add_row(
            Text(k, style=style), *[Text(brief(k, v), style=style) for v in vals], Text(explain(k))
        )
    table.caption = "Grün = Unterschiede. KV speichert frühere Tokens. q4 / q8 / f16 ≈ 4 / 8 / 16 Bit je Wert. on / off / auto = an / aus / automatisch. Profilvorgaben können pro Anfrage überschrieben werden."
    return table


def run_table(results):
    table = Table(
        expand=True,
        title="Dieser Durchlauf · Profilvorgaben und Messwerte",
        border_style="green",
        header_style="bright_green",
        show_lines=True,
    )
    for name in ("Profil", "Einstellungen", "Gemeldet · Kontext / MoE", "Ausgabe tok/s", "Status"):
        table.add_column(name)
    for r in results:
        m = r.get("resolved", {})
        speed = median(r.get("speed", []), "decode_tok_s")
        vals = config_values(r["profile"])
        table.add_row(
            Text(r["label"]),
            Text(" · ".join(k + "=" + brief(k, v) for k, v in vals.items() if k != "model")),
            str(m.get("context_slot") or "–")
            + " / "
            + (str(m["moe_cache_MiB"]) + " MiB" if m.get("moe_cache_MiB") is not None else "–"),
            f"{speed:.2f}" if speed is not None else "–",
            Text(r["status"] + (" · " + r["note"] if r.get("note") else "")),
        )
    errors = Table(title="Antwortfehler", border_style="green", header_style="bright_green")
    for k in ("Profil", "Aufgabe", "Erwartet", "Antwort", "Befund"):
        errors.add_column(k)
    for r in results:
        for t in r.get("answer_errors", []):
            errors.add_row(
                *[
                    Text(str(v))
                    for v in (r["label"], t["task"], t["expected"], t["answer"], t["reason"])
                ]
            )
    return Group(table, errors) if errors.row_count else table


import ast

EXPECTED = {
    "text": "railway",
    "reasoning": "45",
    "coding-add": "def add(a,b): return a+b",
    "coding-square": "def square(x): return x*x",
    "long-coding-1": "def adjust_cost(x): return x + 731",
    "long-coding-2": "def adjust_total(x): return x + 419",
    "needle": "SUN-73921",
    "embedding": "4 gleich große Vektoren",
    "rerank": "Treffer 0 an erster Stelle",
    "asr": "blue, train, station, morning",
}


def problems(r, vision=None):
    rows = []

    def record(task, t, expected=None):
        if t.get("correct") is not False:
            return
        answer = t.get("answer")
        expected = expected or EXPECTED.get(task, "siehe Prüfprotokoll")
        kind = "Abweichung"
        ok = False
        if answer is None:
            kind = "Nur Prüfergebnis gespeichert"
        elif not answer.strip():
            kind = "Leere Antwort"
        elif "coding" in task:
            try:
                code = re.sub(r"^\x60{3}(?:python)?\s*|\s*\x60{3}$", "", answer.strip(), flags=re.I)
                tree = ast.parse(code)
                for fn in tree.body:
                    if isinstance(fn, ast.FunctionDef) and ast.get_docstring(fn) is not None:
                        fn.body = fn.body[1:]
                same = ast.dump(tree) == ast.dump(ast.parse(expected))
                if (
                    same
                    and task.startswith("long")
                    and (
                        t.get("tokens", 0) < 16384
                        or abs(
                            t["tokens"] - (r.get("needle", {}).get("target_tokens", 17000) - 160)
                        )
                        > 96
                    )
                ):
                    kind = "Kontextlänge verfehlt"
                elif same:
                    kind = "Zusätzlicher Docstring"
                    ok = True
                else:
                    kind = "Code weicht ab"
            except (ValueError, SyntaxError, RecursionError):
                kind = "Python-Syntax oder Ausgabeformat"
        elif task == "reasoning":
            kind = "Rechenfehler" if answer.strip().isdigit() else "Zahl oder Ausgabeformat"
        elif task == "vision":
            kind = "OCR – fehlt oder abweichend: " + ", ".join(
                k for k in vision or [] if k.casefold() not in answer.casefold()
            )
        elif task == "needle" and expected in answer:
            kind = "Kontextlänge verfehlt"
        rows.append(
            dict(
                task=task,
                expected=expected,
                answer=answer,
                reason=kind,
                strict=False,
                body_matches=ok,
            )
        )

    for t in r.get("quality", []):
        record(t["task"], t, " | ".join(vision) if vision and t["task"] == "vision" else None)
    for i, t in enumerate(r.get("long_coding", {}).get("tests", []), 1):
        record(f"long-coding-{i}", t)
    record("needle", r.get("needle", {}))
    for t in r.get("special", []):
        record(r.get("role", "special"), t)
    return rows


def review_result(r, vision=None):
    if r.get("review_version") == 1:
        return r
    from copy import deepcopy

    r = deepcopy(r)
    issues = problems(r, vision)
    r["review_version"] = 1
    r["answer_errors"] = [t for t in issues if not t["body_matches"]]
    for t in issues:
        if not t["body_matches"]:
            continue
        if t["task"].startswith("long-coding"):
            lng = r["long_coding"]
            test = lng["tests"][int(t["task"][-1]) - 1]
            lng.setdefault("strict_correct", lng["correct"])
            lng["correct"] += 1
        else:
            test = next(x for x in r["quality"] if x["task"] == t["task"])
        test.update(strict_correct=False, correct=True, note="Zusätzlicher Docstring")
        r["note"] = "Zusätzlicher Docstring"
    return r


def count(tests):
    return {"correct": sum(x.get("correct") is True for x in tests), "total": len(tests)}


def median(rows, key):
    values = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
    return statistics.median(values) if values else None


def metrics_for(metrics):
    if "speed" in metrics:
        tests = metrics.get("quality", [])
        speed = metrics["speed"]
        needle = metrics.get("needle", {})
        telemetry = metrics.get("telemetry", {})
        special = metrics.get("special", [])
        return {
            "quality": count(tests),
            "coding": count([x for x in tests if x["task"].startswith("coding")]),
            "vision": count([x for x in tests if x["task"] == "vision"]),
            "reasoning": count([x for x in tests if x["task"] == "reasoning"]),
            "text": count([x for x in tests if x["task"] == "text"]),
            "ocr": count(
                [
                    x
                    for x in tests
                    if x["task"] == "vision" and metrics.get("vision_probe_kind") == "ocr"
                ]
            ),
            "special": count(special),
            "role": metrics.get("role", "text"),
            "needle": {
                "correct": needle.get("correct"),
                "tokens": needle.get("prompt_tokens", 0),
                "error": needle.get("error"),
            },
            "long_coding": metrics.get("long_coding", {}),
            "decode_tok_s": median(speed, "decode_tok_s"),
            "prefill_tok_s": median(speed, "prefill_tok_s"),
            "seconds_per_token": median(speed, "seconds_per_token"),
            "load_s": metrics.get("load_s"),
            "special_s": median(special, "seconds"),
            "cache": metrics.get("cache", []),
            "answer_errors": metrics.get("answer_errors", []),
            "note": metrics.get("note", ""),
            "workloads": speed,
            "resources": telemetry,
            "resolved": metrics.get("resolved", {}),
        }
    quality = metrics.get("verified_quality", {})
    tests = []
    if metrics.get("file"):
        try:
            tests = [
                x
                for x in json.loads(Path(metrics["file"]).read_text("utf8")).get("measurements", [])
                if isinstance(x.get("correct"), bool)
            ]
        except (ValueError, OSError):
            pass

    def cases(*names):
        return count([x for x in tests if any(k in x.get("case", "").casefold() for k in names)])

    return {
        "quality": quality,
        "coding": metrics.get("coding", {}),
        "vision": metrics.get("vision", {}),
        "text": cases("ifeval", "control", "format", "translation", "summar"),
        "reasoning": cases("mmlu", "connections", "reasoning"),
        "math": cases("gsm8k", "math", "arithmetic"),
        "tool-use": cases("bfcl", "tool call"),
        "ocr": cases("ocr"),
        "grounding": cases("screenspot", "grounding", "button"),
        "special": quality if metrics.get("special_s") is not None else {},
        "needle": {
            "correct": True if metrics.get("full_context_verified", 0) else None,
            "tokens": metrics.get("full_context_verified", 0),
            "historical_tests": metrics.get("long", {}),
        },
        "long_coding": {},
        "decode_tok_s": metrics.get("text_decode"),
        "prefill_tok_s": metrics.get("text_prefill"),
        "seconds_per_token": 1 / metrics["text_decode"] if metrics.get("text_decode") else None,
        "load_s": metrics.get("load_s"),
        "special_s": metrics.get("special_s"),
        "cache_decode_tok_s": metrics.get("cache_decode"),
        "decode_32k_tok_s": metrics.get("standard_decode_32k"),
        "prefill_32k_tok_s": metrics.get("standard_prefill_32k"),
        "resources": {
            k: metrics.get(k)
            for k in (
                "peak_vram_MiB",
                "headroom_MiB",
                "min_ram_GiB",
                "page_growth_GiB",
                "mean_W",
                "peak_W",
                "peak_C",
                "battery_delta_mWh",
            )
        },
        "measurement_count": metrics.get("measurement_count"),
    }


def assessment(row):
    profile = row["profile"]
    evidence = row["evidence"]
    categories = {key: {"status": "untested"} for key in CATEGORIES}
    observed = [e["metrics"] for e in evidence]

    def apply(category, scores):
        scores = [s for s in scores if s.get("total", 0)]
        if scores:
            # A failed test in either protocol is visible and prevents a blanket pass.
            correct = sum(s["correct"] for s in scores)
            total = sum(s["total"] for s in scores)
            categories[category] = {
                "status": "pass" if correct == total else "partial" if correct else "fail",
                "correct": correct,
                "total": total,
            }

    specialist = (
        "embedding"
        if ("embed" in row["model"] or "embeddings" in profile or "embedding" in profile)
        else "reranking"
        if ("rerank" in row["model"] or "reranking" in profile)
        else "asr"
        if "asr" in row["model"]
        else None
    )
    if "rerank" in profile or "rerank" in row["model"]:
        specialist = "reranking"
    if specialist:
        apply(specialist, [m["special"] for m in observed])
    else:
        for category, key in [
            ("short-text", "text"),
            ("coding", "coding"),
            ("reasoning", "reasoning"),
            ("vision", "vision"),
            ("math", "math"),
            ("tool-use", "tool-use"),
            ("ocr", "ocr"),
            ("grounding", "grounding"),
        ]:
            apply(category, [m.get(key, {}) for m in observed])
        needles = [m["needle"] for m in observed]
        verified = max((n["tokens"] for n in needles if n.get("correct") is True), default=0)
        failed = sorted(n["tokens"] for n in needles if n.get("correct") is False)
        status = (
            "pass"
            if verified >= LONG_CONTEXT and not any(n <= verified for n in failed)
            else "partial"
            if verified
            else "fail"
            if failed
            else "untested"
        )
        categories["long-text"] = {
            "status": status,
            "verified_tokens": verified,
            "failed_at_tokens": failed,
            "minimum_tokens": LONG_CONTEXT,
            "probe_errors": [n["error"] for n in needles if n.get("error")],
        }
        code_evidence = [e for e in evidence if e["metrics"].get("long_coding", {}).get("total")]
        current = (
            preferred_evidence({"evidence": code_evidence})["runtime"] if code_evidence else None
        )
        long_code = [e["metrics"]["long_coding"] for e in code_evidence if e["runtime"] == current]
        if long_code:
            apply("long-coding", long_code)
            categories["long-coding"]["verified_tokens"] = max(
                (
                    x.get("tokens", 0)
                    for x in long_code
                    if x.get("total", 0) and x["correct"] == x["total"]
                ),
                default=0,
            )
        if (
            categories["long-coding"]["status"] == "pass"
            and categories["long-text"]["status"] != "pass"
        ):
            categories["long-coding"]["status"] = "partial"
        categories["long-coding"]["reason"] = (
            "Requires both verified long-context retention and independent long-context coding tasks; short coding and allocation alone are insufficient."
        )
        speeds = [m["decode_tok_s"] for m in observed if m.get("decode_tok_s") is not None]
        if speeds:
            categories["fast-response"] = {
                "status": "pass" if min(speeds) >= 30 else "partial",
                "min_observed_tok_s": min(speeds),
                "threshold_tok_s": 30,
            }
    resources = [m["resources"] for m in observed]
    reserves = [r.get("min_vram_free_MiB", r.get("headroom_MiB")) for r in resources]
    reserves = [v for v in reserves if v is not None]
    ram = [r["min_ram_GiB"] for r in resources if r.get("min_ram_GiB") is not None]
    pages = [r["page_growth_GiB"] for r in resources if r.get("page_growth_GiB") is not None]
    safe = bool(
        reserves and ram and pages and min(reserves) >= 384 and min(ram) >= 4 and max(pages) <= 0.5
    )
    categories["low-memory"] = {
        "status": "pass" if safe else "partial" if reserves else "untested",
        "min_vram_free_MiB": min(reserves, default=None),
        "min_ram_GiB": min(ram, default=None),
        "max_page_growth_GiB": max(pages, default=None),
    }
    return categories


def collect(catalog, directories):
    grouped = {}

    def add(model, state, profile, protocol, metrics, label, device=None, runtime=None):
        key = (model, state, fingerprint(profile))
        row = grouped.setdefault(
            key,
            {
                "model": model,
                "state": state,
                "id": key[2],
                "profile": profile,
                "gpu": device or {"id": profile.get("device", "unknown")},
                "evidence": [],
            },
        )
        item = {
            "protocol": protocol,
            "runtime": runtime or "historical source build (see archive)",
            "label": label,
            "metrics": metrics_for(metrics),
        }
        if device:
            row["gpu"] = device
        if item not in row["evidence"]:
            row["evidence"].append(item)

    for r in catalog.get("models", []):
        for state in ("baseline", "candidate"):
            metrics = r.get(state)
            if metrics and metrics.get("completed", True):
                add(
                    r["model"],
                    state,
                    r["profile"],
                    "matched A/B archive",
                    metrics,
                    " / ".join(r.get("labels", [])),
                )
    for directory in directories:
        for path in sorted(Path(directory).glob("*/results.json")):
            try:
                plan_path = path.parent / "replay-plan.json"
                if not plan_path.exists():
                    plan_path = path.parent / "plan.json"
                plan = json.loads(plan_path.read_text("utf8"))
                hardware = (
                    json.loads((path.parent / "hardware.json").read_text("utf8"))
                    if (path.parent / "hardware.json").exists()
                    else plan["hardware"]
                )
                for r in json.loads(path.read_text("utf8")):
                    r = review_result(r, plan["settings"].get("vision_expected"))
                    if r["status"] == "success":
                        add(
                            plan["model_id"],
                            hardware["state"],
                            r["profile"],
                            "live screening",
                            r,
                            r["label"],
                            next(iter(plan.get("settings", {}).get("gpu_selection") or []), None),
                            hardware.get("runtime_version"),
                        )
            except (OSError, ValueError, KeyError):
                continue
    rows = list(grouped.values())
    for row in rows:
        row["use_cases"] = assessment(row)
    return sorted(rows, key=lambda r: (r["model"], r["state"], r["id"]))


def preferred_evidence(row):
    evidence = row["evidence"]

    def version(item):
        match = re.search(r"build\s+(\d+)", item.get("runtime", ""))
        return int(match.group(1)) if match else -1

    live = [item for item in evidence if item["protocol"] == "live screening"]
    if live:
        return max(enumerate(live), key=lambda pair: (version(pair[1]), pair[0]))[1]
    return evidence[0]


def rank_key(row, purpose=None):
    ratings = row["use_cases"]
    row["evidence"]
    passed = sum(
        ratings[c]["status"] == "pass"
        for c in CATEGORIES
        if c not in ("low-memory", "fast-response")
    )
    partial = sum(x["status"] == "partial" for x in ratings.values())
    selected = ratings.get(purpose, {})
    grade = {"pass": 3, "partial": 2, "untested": 1, "fail": 0}.get(selected.get("status"), 0)
    safe = ratings["low-memory"]["status"] == "pass"
    long = ratings["long-text"].get("verified_tokens", 0)
    # Compare throughput only within the same evidence class; broader tests are ranked first.
    preferred = preferred_evidence(row)
    m = preferred["metrics"]
    q = m["quality"]
    accuracy = q.get("correct", 0) / max(1, q.get("total", 0))
    speed = m.get("decode_tok_s") or 0
    if purpose == "long-coding":
        return (
            grade,
            safe,
            ratings["long-coding"].get("verified_tokens", 0),
            accuracy,
            passed,
            speed,
        )
    if purpose == "long-text":
        return (grade, safe, long, accuracy, passed, speed)
    if purpose == "fast-response":
        return (grade, safe, preferred["protocol"] == "matched A/B archive", speed, accuracy)
    if purpose == "low-memory":
        return (grade, safe, ratings["low-memory"].get("min_vram_free_MiB") or 0, passed, accuracy)
    return (
        grade,
        safe,
        passed,
        accuracy,
        -partial,
        preferred["protocol"] == "matched A/B archive",
        long,
        speed,
    )


def top_three(rows, purpose=None):
    ordered = sorted(rows, key=lambda r: rank_key(r, purpose), reverse=True)
    if purpose or not ordered:
        return ordered[:3]
    # Present three distinct configurations covering general quality, validated context and speed.
    result = [ordered[0]]
    for use in ("long-text", "fast-response"):
        candidates = [
            r
            for r in rows
            if r not in result
            and r["use_cases"][use]["status"] == "pass"
            and r["use_cases"]["low-memory"]["status"] == "pass"
        ]
        if candidates:
            result.append(max(candidates, key=lambda r: rank_key(r, use)))
    result.extend(r for r in ordered if r not in result)
    return result[:3]


def model_groups(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[(row["model"], row["state"])].append(row)
    return groups


def categories_text(row, statuses=("pass",)):
    return ", ".join(c for c in CATEGORIES if row["use_cases"][c]["status"] in statuses) or "—"


def model_table(rows, state):
    table = Table(
        title=f"Model capabilities · {state}",
        border_style="green",
        header_style="bold bright_green",
        show_lines=True,
        caption="Passed and partial refer to measured probes. Unlisted tasks are untested or failed.",
    )
    for label in (
        "Model",
        "Profiles",
        "Passed task probes",
        "Partial / limitations",
        "Long coding",
    ):
        table.add_column(label, overflow="fold")
    for (model, side), group in model_groups(rows).items():
        if side != state:
            continue
        passed = {c for r in group for c in CATEGORIES if r["use_cases"][c]["status"] == "pass"}
        partial = {
            c for r in group for c in CATEGORIES if r["use_cases"][c]["status"] == "partial"
        } - passed
        table.add_row(
            model,
            str(len(group)),
            ", ".join(c for c in CATEGORIES if c in passed) or "—",
            ", ".join(c for c in CATEGORIES if c in partial) or "—",
            next(
                (
                    status
                    for status in ("pass", "partial", "fail", "untested")
                    if any(r["use_cases"]["long-coding"]["status"] == status for r in group)
                ),
                "untested",
            ),
        )
    return table


def top_table(rows, model, state, purpose=None):
    table = Table(
        title=f"Top 3 · {model} · {state}" + (f" · {purpose}" if purpose else ""),
        border_style="green",
        header_style="bold green",
        show_lines=True,
        caption="Overall: quality, verified context, speed. Long coding requires its own test.",
    )
    for label in (
        "Rank / profile",
        "Decode t/s",
        "Allocated / verified",
        "VRAM reserve",
        "Passed probes",
        "Partial / failed",
        "Long coding",
    ):
        table.add_column(label, overflow="fold")
    for i, r in enumerate(
        top_three([x for x in rows if x["model"] == model and x["state"] == state], purpose), 1
    ):
        e = preferred_evidence(r)
        m = e["metrics"]
        speed = m.get("decode_tok_s")
        v = r["use_cases"]["long-text"].get("verified_tokens", 0)
        reserve = r["use_cases"]["low-memory"].get("min_vram_free_MiB")
        label = e["label"].split(" / ")[0]
        build = re.search(r"build\s+(\d+)", e.get("runtime", ""))
        runtime = "b" + build.group(1) if build else "archive"
        table.add_row(
            f"{i}. {label}\n{r['id']} · {r['profile'].get('device', '?')}\n{runtime}",
            f"{speed:.2f}" if speed is not None else "—",
            f"{r['profile'].get('ctx-size', '—')} / {v}",
            f"{reserve} MiB" if reserve is not None else "—",
            categories_text(r),
            categories_text(r, ("partial", "fail")),
            r["use_cases"]["long-coding"]["status"] + (" · " + m["note"] if m.get("note") else ""),
        )
    profiles = [
        r["profile"]
        for r in top_three(
            [x for x in rows if x["model"] == model and x["state"] == state], purpose
        )
    ]
    return Group(table, config_table(profiles)) if profiles else table


def export_report(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "# llama.cpp profile export | schema=2",
        "# All metadata lines are comments. JSON follows the literal prefix # profile-json=.",
        "# Statuses: pass, partial, fail, untested. Short task probes are screening evidence.",
        "# Long-text requires >=16384 checked tokens. Long-coding requires a dedicated long coding probe.",
        "# Choose matching GPU state and case-specific validated settings. Relative performance depends on benchmark protocol.",
    ]
    lines = header + [
        "# Profilvorgaben. Einzelne Anfragen können Vorgaben überschreiben. KV q4/q8/f16: ca. 4/8/16 Bit je Wert."
    ]
    lines.extend(
        "# " + k + " = " + explain(k)
        for k in config_values({k: v for r in rows for k, v in r["profile"].items()})
    )
    groups = model_groups(rows)
    for (model, state), group in groups.items():
        ranks = {r["id"]: i for i, r in enumerate(top_three(group), 1)}
        for row in group:
            section = re.sub(r"[^A-Za-z0-9_.-]+", "-", f"{model}--{state}--{row['id']}")
            metadata = {k: v for k, v in row.items() if k != "profile"}
            metadata["top3_rank"] = ranks.get(row["id"])
            metadata["section"] = section
            metadata["settings"] = config_values(row["profile"])
            lines.extend(
                [
                    "",
                    f"# Model: {model} | State: {state} | Top 3 rank: {ranks.get(row['id'], '—')}",
                    f"# Suitable (passed probes): {categories_text(row)}",
                    f"# Partial or failed: {categories_text(row, ('partial', 'fail'))}",
                    f"# profile-json={json.dumps(metadata, ensure_ascii=False, separators=(',', ':'), allow_nan=False)}",
                    f"[{section}]",
                ]
            )
            lines.append("# Profil: " + " | ".join(config_summary(row["profile"])))
            for e in row["evidence"]:
                m = e["metrics"]
                resource = m["resources"]
                quality = m["quality"]
                needle = m["needle"]
                lng = m.get("long_coding", {})
                if m.get("note"):
                    lines.append("# Hinweis: " + m["note"])
                for issue in m.get("answer_errors", []):
                    lines.append("# Antwortfehler: " + json.dumps(issue, ensure_ascii=False))
                resolved = m.get("resolved") or {}
                if resolved:
                    lines.append(
                        f"# Gemeldet: Kontext je Slot {resolved.get('context_slot') or '–'} Tokens | MoE-Cache {resolved.get('moe_cache_MiB') if resolved.get('moe_cache_MiB') is not None else '–'} MiB"
                    )
                lines.append(
                    f"# Benchmark [{e['protocol']} / {e['runtime'].splitlines()[0]}]: decode={m.get('decode_tok_s')} tok/s | prefill={m.get('prefill_tok_s')} tok/s | load={m.get('load_s')} s | quality={quality.get('correct', 0)}/{quality.get('total', 0)} | VRAM={resource.get('peak_vram_MiB')} MiB | needle={needle.get('tokens', 0)} tokens, correct={needle.get('correct')} | long coding={lng.get('correct', 0)}/{lng.get('total', 0)} @ {lng.get('tokens', 0)} tokens"
                )
            lines.extend(f"{k} = {v}" for k, v in row["profile"].items() if k not in VOLATILE)
    temporary = path.with_suffix(".ini.tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    return path
