"""Shared interactive and automation entry points."""

import json
import os
from pathlib import Path

from . import gpu_state as gs
from . import lab, online, suite, torch_env
from .bridge import Bridge, schema
from .core import discover

S, I, B = "string", "integer", "boolean"


def models():
    return Path(os.environ.get("LLM_MODEL_HOME", lab.root() / "models")).resolve()


def download(**args):
    return online.download(root=models(), **args)


def compatibility(pci_id=None, system=None, gpu=0, project=None):
    card = {} if pci_id else gs.device(gpu)
    return gs.releases(pci_id or card.get("pci_id", ""), system or gs.native_system(), card.get("name", ""), project)


def benchmark(**args):
    if "draft" in args:
        args["model-draft"] = args.pop("draft")
    return lab.run(**args)


def search(**params):
    result = online.search(**params)
    return {**result, "tensor": gs.guidance(params.get("gpu", 0))}


def env_probe(gpu=0, profile="configured"):
    path = torch_env.profile_exe() if profile == "managed" else torch_env.selected()
    return torch_env.activate(str(path), gs.device(gpu))


def env_install(gpu=0):
    card = gs.device(gpu)
    torch_env.runtime.preflight(card, 1024)
    return torch_env.activate(torch_env.install(), card)


def studio_status():
    from .desktop import status

    report = status()
    for field in ("report", "folder", "server"):
        report[field + "Configured"] = bool(report.get(field))
        report[field] = None
    return report


def studio_configure(kind, path):
    from .desktop import configure

    configure(kind, path)
    return studio_status()


def matrix_setting(enabled=None):
    from .desktop import matrix_setting as preference

    return {"enabled": preference(enabled)}


def build():
    from . import desktop_update, ui_language
    from .desktop import access
    from .evaluations import cancel, evaluate, progress

    app = Bridge(
        "llm",
        [
            "home",
            "models",
            "hardware",
            "benchmark",
            "history",
            "deploy",
            "hub",
            "support",
            "compare",
            "best",
            "settings",
            "settings.update",
        ],
    )
    app.add(
        "appearance.language",
        "Read the saved interface language and supported codes.",
        schema(),
        lambda: {"language": ui_language.language(), "supported": list(ui_language.LANGUAGES)},
    )
    app.add(
        "appearance.language-set",
        "Save the interface language for the next desktop session.",
        schema(language=list(ui_language.LANGUAGES), confirm="boolean"),
        ui_language.select,
        "write",
    )
    app.add(
        "app.update.status", "Read the app version and stable GitHub release source.", schema(), lambda: desktop_update.update("status")
    )
    app.add(
        "app.update.check",
        "Check GitHub Releases online for a stable Windows x64 update.",
        schema(include_preview_="boolean"),
        lambda **kw: desktop_update.update("check", **kw),
        "online",
    )
    app.add(
        "app.update.install",
        "Recheck, download, verify and open interactive Windows setup. User approval required.",
        schema(target="string", review_id="string", confirmed="boolean", include_preview_="boolean"),
        lambda **kw: desktop_update.update("install", **kw),
        "download",
    )
    app.add("appearance.accessibility", "Read text size, contrast and motion preferences.", schema(), access)
    app.add(
        "appearance.accessibility-set",
        "Save display preferences for the next desktop session.",
        schema(zoom="integer", contrast="boolean", reduce="boolean", confirm="boolean"),
        access,
        "write",
    )
    app.add("appearance.matrix", "Read the saved Matrix background setting.", schema(), matrix_setting)
    app.add(
        "appearance.matrix-set",
        "Save the Matrix background preference for the next desktop session.",
        schema(enabled="boolean", confirm="boolean"),
        matrix_setting,
        "write",
    )
    app.add(
        "models.local",
        "List GGUF files in the configured model directory.",
        schema(),
        lambda: discover([models()]),
    )
    app.add(
        "models.search",
        "Search public GGUF files and estimate hardware fit. Query goes to Hugging Face.",
        schema(query=S, purpose_=list(suite.PURPOSES), gpu_=I, limit_=I, context_=I),
        search,
        "online",
    )
    app.add(
        "models.recommend",
        "Read measured results by tensor state for one installed model.",
        schema(model=S, gpu_=I),
        lab.recommend,
    )
    app.add(
        "models.download",
        "Download a selected public GGUF after matching its pinned revision and SHA-256.",
        schema(repo=S, revision=S, filename=S, sha256=S, confirm=B),
        download,
        "download",
    )
    app.add(
        "gpu.scan",
        "Inspect GPU and configured report. Media presence is not activation.",
        schema(gpu_=I, project_=gs.PROJECTS),
        gs.scan,
    )
    app.add(
        "gpu.releases",
        "Check GitHub stable and preview evidence by PCI ID. No driver changes.",
        schema(pci_id_=S, gpu_=I, system_=["windows", "linux"], project_=gs.PROJECTS),
        compatibility,
        "online",
    )
    app.add(
        "benchmark.run",
        "Run a measured GGUF profile, optional CUDA matrix tests and reviewed ComfyUI preview. rounds > 1 tunes profiles.",
        schema(
            model_=S,
            gpu_=I,
            rounds_=I,
            context_=I,
            gemm_=B,
            image_=B,
            project_=gs.PROJECTS,
            draft_=S,
            mmproj_=S,
            lora_=S,
            confirm=B,
        ),
        benchmark,
        "measure",
    )
    app.add(
        "benchmark.list",
        "List saved measurement IDs.",
        schema(),
        lambda: sorted(f.parent.name for f in lab.root().glob("*/measurement.json")),
    )
    app.add(
        "benchmark.export",
        "Export portable benchmark settings with asset fingerprints. Excludes local paths, prompts, device identifiers and credentials.",
        schema(run_id=S),
        lab.portable_config,
    )
    app.add("models.service", "Verify the PID, creation time and command of the last launched server.", schema(), lab.service_status)
    app.add("benchmark.progress", "Read the active evaluation and completed steps.", schema(), progress)
    app.add("benchmark.cancel", "Request cooperative cancellation by job ID.", schema(job_id=S, confirm=B), cancel, "write")
    app.add(
        "benchmark.evaluate",
        "Run a model evaluation using a dedicated local server.",
        schema(kind=["quality", "security", "kv"], model=S, gpu_=I, mode_=list(suite.RUN_MODES), confirm=B),
        lambda **kw: evaluate(confirm=True, **kw),
        "measure",
    )
    app.add(
        "benchmark.series",
        "Compare independent pairs supplied as a JSON list of run ID pairs.",
        schema(pairs=S, confirm=B),
        lambda pairs: lab.series(json.loads(pairs)),
        "write",
    )
    app.add("benchmark.read", "Read a completed measurement.", schema(run_id=S), lab.load)
    app.add(
        "benchmark.compare",
        "Save a matched locked/unlocked comparison.",
        schema(locked=S, unlocked=S, confirm=B),
        lab.compare,
        "write",
    )
    app.add(
        "models.launch",
        "Start a qualifying winner on loopback after verifying the measured assets.",
        schema(run_id=S, port_=I, confirm=B),
        lab.launch,
        "start",
    )
    app.add("studio.status", "Inspect studio settings, active profile and available pages.", schema(), studio_status)
    app.add("env.list", "Find local Python interpreters and torch package metadata without running them.", schema(), torch_env.discover)
    app.add(
        "env.probe",
        "Test CUDA, device UUID and FP16 using a host-selected interpreter or the managed profile.",
        schema(profile_=["configured", "managed"], gpu_=I, confirm=B),
        env_probe,
        "measure",
    )
    app.add(
        "env.install",
        "Install the pinned Windows CUDA profile and verify the selected device.",
        schema(gpu_=I, confirm=B),
        env_install,
        "download",
    )
    app.add(
        "studio.configure",
        "Choose a model folder, a trusted llama-server or a diagnostic report. Host-side command.",
        schema(kind=["models", "server", "report"], path=S, confirm=B),
        studio_configure,
        "write",
    )
    return app


def studio():
    from rich.console import Console
    from rich.prompt import Confirm, IntPrompt, Prompt

    out = Console()
    while True:
        out.print(
            "[bold]Model lab[/] · 1 Local · 2 Hugging Face · 3 GPU scan · 4 Release evidence · 5 Benchmark · 6 Compare · 7 Launch · 8 Recommendations · 9 Export settings · 0 Back"
        )
        choice = Prompt.ask("Action", choices=list("0123456789"), default="0")
        if choice == "0":
            return
        try:
            if choice == "1":
                out.print(str(models()), markup=False)
                paths = [x.get("path") for x in discover([models()])]
                out.print(paths or "No GGUF files. Open the studio to choose a folder or use LLM_MODEL_HOME.")
            elif choice == "2":
                query = Prompt.ask("Hub search")
                purpose = Prompt.ask("Purpose", choices=list(suite.PURPOSES), default="coding")
                gpu = IntPrompt.ask("GPU index", default=0)
                advice = gs.guidance(gpu)
                refs = advice["project_references"]
                reference = refs[0] if isinstance(refs, list) and refs else "No project reference"
                out.print(
                    "Tensor A/B",
                    advice["state"],
                    reference,
                    "· use 4 to review device evidence",
                )
                rows = online.search(query, purpose, gpu)["models"]
                if not isinstance(rows, list):
                    raise ValueError("Invalid catalog response")
                for i, row in enumerate(rows, 1):
                    out.print(
                        f"{i}. {row['repo']} / {row['filename']} · {row['size_bytes'] / 2**30:.2f} GiB · {row['fit']} · {row['license']}",
                        markup=False,
                    )
                if not rows:
                    out.print("No eligible single-file GGUF")
                    continue
                index = IntPrompt.ask("Download number or 0 to go back", default=0)
                if not 1 <= index <= len(rows):
                    continue
                row = rows[index - 1]
                out.print(row)
                if not Confirm.ask("Reviewed license and size, download this revision?", default=False):
                    continue
                item = download(**{k: row[k] for k in ("repo", "filename", "revision", "sha256")})
                out.print(item)
                if Confirm.ask("Tune this model with four trials?", default=False):
                    run = lab.run(item["path"], gpu, rounds=4)
                    out.print(run)
                    report = run.get("llama")
                    if isinstance(report, dict) and report.get("winner") and Confirm.ask("Start winner on loopback?", default=False):
                        out.print(lab.launch(run["run"]))
            elif choice == "3":
                out.print(gs.scan(IntPrompt.ask("GPU index", default=0)))
            elif choice == "4":
                out.print(compatibility(Prompt.ask("PCI ID or Enter to detect", default="") or None))
            elif choice == "5":
                model = Prompt.ask("GGUF path under model directory, optional", default="")
                addons = {}
                if model and Confirm.ask("Compare with compatible local GGUF add-ons?", default=False):
                    for key, label in [
                        ("model-draft", "Draft model"),
                        ("mmproj", "Multimodal projector"),
                        ("lora", "Optional local GGUF adapter"),
                    ]:
                        value = Prompt.ask(label + " or Enter to skip", default="").strip()
                        if value:
                            addons[key] = value
                out.print(
                    lab.run(
                        model,
                        gpu=IntPrompt.ask("GPU index", default=0),
                        rounds=IntPrompt.ask("Trials", default=1),
                        gemm=Confirm.ask("Run CUDA math?", default=False),
                        image=Confirm.ask("Submit reviewed ComfyUI preview?", default=False),
                        **addons,
                    )
                )
            elif choice == "9":
                out.print_json(data=lab.portable_config(Prompt.ask("Measurement ID")))
            elif choice == "8":
                model = Prompt.ask("GGUF path under model directory")
                out.print(lab.recommend(model, IntPrompt.ask("GPU index", default=0)))
            else:
                out.print(build().call("benchmark.list", {}))
                if choice == "6":
                    out.print(lab.compare(Prompt.ask("Locked ID"), Prompt.ask("Unlocked ID"))["deltas"])
                elif Confirm.ask("Start local server?", default=False):
                    out.print(lab.launch(Prompt.ask("Measurement ID")))
        except (OSError, ValueError, RuntimeError, KeyError, ImportError, TypeError) as err:
            out.print(str(err), markup=False)
