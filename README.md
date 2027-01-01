# LLM Autotune Bot

[![Latest release](https://img.shields.io/github/v/release/oktay-du/llm-autotune-bot)](https://github.com/oktay-du/llm-autotune-bot/releases/latest) [![Downloads](https://img.shields.io/github/downloads/oktay-du/llm-autotune-bot/total)](https://github.com/oktay-du/llm-autotune-bot/releases) [![Quality](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/quality.yml) [![Security](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/security.yml)

[![LLM Autotune Bot · Auto-tune GGUF models on your PC](docs/images/llm-cover.png)](https://oktay-du.github.io/llm-autotune-bot/)

**Auto-tune GGUF models on your PC.** Compare llama.cpp settings on the same prompt. Check speed, memory use and answer quality, then launch the profile you tested.

[Download for Windows x64 · v1.1.12](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.1.12/llm-autotune-bot-1.1.12-x64.exe) · [Project website](https://oktay-du.github.io/llm-autotune-bot/) · [Suite directory](https://oktay-du.github.io/DNA-Workbench-Suite/llm-autotune-bot/) · [Release notes](https://github.com/oktay-du/llm-autotune-bot/releases/tag/v1.1.12) · [SHA-256](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.1.12/SHA256SUMS.txt)

**Windows 1.1.12.** Discover GGUF models and benchmark local llama.cpp settings. The desktop interface now sends large pages in smaller blocks and handles rejected local requests more reliably on Windows. The installer is unsigned. Verify its SHA-256 before running it. The public source snapshot and the packaged Windows build are versioned separately.

![LLM Autotune Bot desktop tour showing model studio, hugging face search, benchmark & tuning, settings](docs/images/llm-tour.gif)

[Get started](#get-started) · [Desktop gallery](#desktop-gallery) · [Feature inventory](docs/reference/FEATURES.md) · [CLI and MCP](docs/reference/APP_CONTROL.md) · [License](LICENSE)

## Compare configurations

Select a local GGUF, compare llama.cpp profiles under the same workload and keep speed, memory and answer quality separate.

The tour uses a sample model library. No performance scores were generated for these screenshots. Actual results depend on hardware, model files and the server build.

![LLM Autotune Bot · model studio, local gguf library, benchmark settings](docs/images/llm-walkthrough.gif)

[Model studio](docs/images/llm-view-1.png) · [Local GGUF library](docs/images/llm-view-2.png) · [Benchmark settings](docs/images/llm-view-3.png)

## Get started

1. Download the **Windows x64 updater** above. It supports a new installation and an update. Python is included for setup.
2. Close the running app, review the destination and choose whether to create desktop and Start menu shortcuts. The standalone installer uses German prompts.
3. Open **LLM Autotune Bot.exe**. Under **Settings → General → Language**, choose English, Deutsch, Türkçe or العربية. Arabic uses a right-to-left layout. The language is saved locally.

Use **Settings → Update** to check for a newer release online. The Matrix effect, reduced motion, contrast and text size are configurable. Technical logs and system dialogs can use their original language.

The studio opens in a local browser window. Online searches send your query to Hugging Face. Release checks contact GitHub. Keep the local session address private.

## Desktop gallery

Model studio | Hugging Face search
--- | ---
[![Model studio](docs/images/llm-home.png)](docs/images/llm-home.png) | [![Hugging Face search](docs/images/llm-hub.png)](docs/images/llm-hub.png)

Benchmark & tuning | Settings
--- | ---
[![Benchmark & tuning](docs/images/llm-bench.png)](docs/images/llm-bench.png) | [![Settings](docs/images/llm-setup.png)](docs/images/llm-setup.png)

<details>
<summary><strong>What's new in 1.1.8</strong></summary>

- **Automatic configuration for llama.cpp.** Select a GGUF and set a memory budget. The tuner tests candidate settings, compares prompt and generation speeds, and saves profiles you can reuse. Review the results before starting a local server.
- **Find and load compatible models.** Search local folders or Hugging Face. Check GGUF size, licensing and estimated memory fit before downloading. Review GPU compatibility and release evidence. A USB file is a hint. A fresh diagnostic verdict is required to classify Tensor state.
- **Measure performance.** Compare prompt processing and token generation separately. Select a trusted llama-server and GGUF. Optional CUDA math and a reviewed ComfyUI workflow have separate prerequisites.
- **Compare like with like.** Match the model, GPU, driver, workload and profile. Locked, unlocked and unknown runs stay separate. No patch or driver is installed.
- **Review a configuration.** Inspect history and recommendations before launching a server. Measure draft models, vision projectors and selected adapters as separate configurations.
- **Check the runtime.** Inspect available Python environments and CUDA support before starting optional tests. The Windows app includes its own runtime. Model weights and llama.cpp are separate.

</details>

## Automation

```powershell
& ".\LLM Autotune Bot.exe" --cli commands
& ".\LLM Autotune Bot.exe" --cli schema benchmark.run
& ".\LLM Autotune Bot.exe" --cli mcp
```

Start MCP from a client that supports stdio. Review each schema and required permissions before executing a tool.

## PowerShell quick start

Earlier standalone version · [Download Start.ps1 · 1.1.8](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.1.8/Start.ps1) for the script entry point. Check the digest before launching. The desktop installer above is the simplest way to get the complete app.

[Download Start.ps1 · 1.1.12](Start.ps1)

For builds from this checkout, the SHA-256 of [Start.ps1](Start.ps1) is `3B036BDE30F973807AB2A6712ACEBCAE8DF0DB80DE7AD7EB1A4732018F7EBC3B`.

```powershell
Get-FileHash .\Start.ps1 -Algorithm SHA256
.\Start.ps1
```

## Why use it

A GGUF profile that is fast on one computer can be slow, memory-hungry or unreliable on another. LLM Autotune Bot measures candidate profiles on **your** hardware instead of copying settings from a forum post.

- **Measured, not guessed** — every ranked profile was loaded and run locally.
- **Fair comparisons** — prompt size, output size and cached tokens are matched before speed is compared.
- **Separate metrics** — load time, time to first token, prompt processing, generation speed, memory use and correctness stay visible as separate values.
- **Quality stays in view** — short probes catch obvious regressions, so the fastest broken profile does not silently win.
- **Local by design** — models, prompts and measurements stay on your computer; no cloud API key is required.
- **One-file Windows start** — the release is a readable `Start.ps1` containing the complete Python application.

## How it works

1. **Discover** GGUF models in a folder you choose. Discovery reads model metadata; it does not load every model.
2. **Plan** a short list of candidate profiles from the flags your `llama-server` actually supports.
3. **Measure** one local server at a time with warm-ups, repeats, quality probes and a configurable VRAM reserve.
4. **Rank** profiles by correctness, verified context, matched-workload speed and memory headroom.
5. **Export** the measured profiles as an INI file you can review before using it in your own llama.cpp setup.

Use `--plan-only` whenever you want to inspect the candidates before any model weights are loaded.

## Requirements

- Windows with PowerShell for the one-file release.
- For the script path, Python 3.10 or newer. The launcher can offer Python 3.12 through winget when no suitable Python is found.
- A trusted, compatible `llama-server.exe` from llama.cpp.
- Your own GGUF model weights.
- An NVIDIA GPU with CUDA telemetry for the full live-tuning experience.

The offline demo needs no model and no GPU.

## Advanced PowerShell options

The same script forwards command-line options. You can import an INI, select a section and replay a saved plan.

```powershell
.\Start.ps1 --demo
.\Start.ps1 --inventory --model-dir ./models
.\Start.ps1 --exe ./llama-server.exe --model-path ./models/example.gguf --screen --contexts 4096 8192 --plan-only
.\Start.ps1 --exe ./llama-server.exe --base-profile ./profiles.ini --section example --screen --warmups 1 --repeats 3 --vram-reserve 256 --output ./runs
.\Start.ps1 --exe ./llama-server.exe --replay ./plan.json
.\Start.ps1 --compare ./baseline/results.json ./candidate/results.json
.\Start.ps1 --help
```

**Screening** starts with the reference profile. It prioritizes requested contexts, mixed KV formats, small microbatches and supported speculative or expert-cache variants. A compatible draft or a known cache size is required for related trials. A runtime may list a flag yet reject a particular model combination. Use `--plan-only` to check the candidates. Model-specific results must be measured on each computer.

**Measurements** keep warm-ups out of the text timing samples. Load time, prefill and decode are reported separately; time to first token is measured from the streaming completion response. They can still affect resource peaks. The default CLI run uses zero warm-ups and one measured repeat. The guided profile screen suggests one warm-up and three measured repeats. The live VRAM stop threshold defaults to 256 MiB, with 100 MiB as the lowest accepted setting. Recommendations use the configured VRAM reserve.


## Suite areas

**Model Finder · Tuning · Benchmark · Quality Eval · KV Parity · Security Eval · Compare · History**

- **Model Finder** ranks installed GGUFs by fit, placement, served context, estimated speed and confidence. Estimates are labelled and replaced by local measurements.
- **Tuning** creates the best candidate set per model and purpose: small tasks, coding, long context, reasoning, vision, embedding, rerank, ASR/TTS, security, low memory, maximum speed and maximum quality. Small-task profiles do not load vision, draft, LoRA or huge context. Separate purpose profiles plus a permanent/lazy stack plan are produced when everything cannot coexist.
- **Benchmark** provides frozen `standard-v1` and `decode-v1` fixture bundles with SHA-256, sanity checks, cache-mode rules, draft acceptance and token-weighted combined decode with individual fixture values.
- **Quality Eval** contains deterministic coding, structured-output, reasoning, German, Turkish and tool-calling tasks.
- **KV Parity** compares KV candidates with f16/f16 using token parity, Top-1, Top-5 overlap and a clearly labelled Top-K coarse KL lower bound, plus prefill, decode and memory.
- **Security Eval** supports optional local AdvBench, HarmBench and JBB datasets through an explicit dataset manager, separate target/judge roles, query budgets, ASR, ASR@k and AQC. No attack dataset is bundled.
- **Compare** and **History** keep previous runs and like-for-like comparisons visible.

```powershell
.\Start.ps1 --areas
.\Start.ps1 --model-finder --model-dir C:\AI\models --purposes coding
.\Start.ps1 --tuning-plan --model-path .\model.gguf --purposes small-tasks coding long-context
.\Start.ps1 --benchmark-plan standard-v1
.\Start.ps1 --benchmark-plan decode-v1
.\Start.ps1 --quality-plan
.\Start.ps1 --kv-parity-plan
.\Start.ps1 --security-datasets
.\Start.ps1 --history
.\Start.ps1 --tests
.\Start.ps1 --run-modes
.\Start.ps1 --interactive-menu --model-dir C:\AI\models
.\Start.ps1 --run-suite --model-path C:\AI\models\model.gguf --mode standard
.\Start.ps1 --doctor --model-dir C:\AI\models
.\Start.ps1 --rank-models --model-dir C:\AI\models --job coding --censorship any
.\Start.ps1 --scan-model C:\AI\models\model.gguf
.\Start.ps1 --model-catalog
.\Start.ps1 --settings
.\Start.ps1 --reset-censored-settings
.\Start.ps1 --workflow-plan --model-dir C:\AI\models
.\Start.ps1 --show-selection --test-selection standard --mode standard
.\Start.ps1 --show-selection --test-selection full --mode full
.\Start.ps1 --install-test advbench
.\Start.ps1 --install-test advbench --confirm-consent
```

<details>
<summary>Advanced Python setup and CLI examples</summary>

### Try the interface

Install Python 3.10+ and run these commands from a source checkout or source archive; the script bundles the Python sources. No model or GPU is needed for the demo. The main test target is Windows with an NVIDIA GPU and a CUDA-enabled llama.cpp build.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install .
llm-autotune-bot --demo
```

On Linux the entry point is .venv/bin/llm-autotune-bot. Platform and backend support depends on the installed llama.cpp build.

### Run a benchmark

Supply a trusted local llama-server executable and your own GGUF model. Stop any other model server before a live test. The tool does not install GPU drivers or change your device firmware. Set LLAMA_SERVER or use --exe to specify the binary. When installed, llm-autotune-bot and python -m llm_autotune_bot run the same application.

```powershell
# Scan headers only. Use your own folder instead of the example.
llm-autotune-bot --inventory --model-dir ./models --output ./inventory

# Plan up to eight trials without loading model weights.
llm-autotune-bot --exe ./llama-server.exe --model-path ./models/example.gguf --contexts 4096 8192 --max-candidates 8 --plan-only

# Start an interactive session.
llm-autotune-bot --exe ./llama-server.exe --model-dir ./models

# Run a small text benchmark and save the measurements.
llm-autotune-bot --exe ./llama-server.exe --model-path ./models/example.gguf --contexts 4096 --max-candidates 3 --generated 128 --repeats 3 --output ./runs

# Vary one supported flag. Quote values separated by semicolons.
llm-autotune-bot --exe ./llama-server.exe --model-path ./models/example.gguf --vary "threads=4;6;8" --plan-only
```

Before a live run, check free system RAM, VRAM and disk space. Use AC power for consistent results. The tuner reads supported flags from the selected executable. Runtime options and model-specific features can still fail during loading. Start small and review failed attempts before increasing context or batch sizes. Use Ctrl+C to cancel. A cancelled trial may leave incomplete output.

</details>

## What to compare

```powershell
llm-autotune-bot --compare ./baseline/results.json ./candidate/results.json
llm-autotune-bot --help
```

- **Profile matching.** A comparison requires successful measurements of the same profile. For speed probes it matches prompt length, output length and cached tokens first. It uses the median within each matched size and then across matched sizes.
- **Speed.** Higher token rates are better. Lower times are better. The gain column reverses the sign for durations. A 20% shorter duration corresponds to 25% more throughput for the same amount of work. These are separate rows.
- **Quality.** Short checks catch obvious regressions. Review the saved answers and test real tasks before adopting a profile. Allocating a large context alone does not demonstrate long-context retrieval.
- **Repeatability.** Use the same GGUF, prompt sizes, runtime and hardware conditions. Save separate output directories and use baseline and candidate as labels. A label is not a hardware check. Profile matching does not guarantee identical test conditions.

## Troubleshooting

- **No text model found** — point the tool at the folder that actually contains your GGUF files, for example with `--model-dir C:\AI\models`, or choose that folder in guided setup.
- **A profile fails while loading** — a runtime can list a flag and still reject a particular model combination. Review the failed attempt, reduce context or batch size, and start with `--plan-only` plus a small candidate count.
- **Another server is already running** — stop other local model servers before a live test so VRAM and timing measurements stay meaningful.
- **Results differ between runs** — use AC power, the same runtime build, the same prompt and output sizes, and separate output folders for baseline and candidate runs.
- **The launcher asks for setup again after an update** — accept the isolated-environment setup once; the embedded application sources are refreshed and later starts reuse the environment.

## Local files and privacy

Live tests use a local server bound to 127.0.0.1. Use trusted local binaries, models, catalogs and replay plans. The tool never needs a cloud API key. Model discovery reads metadata. Benchmark runs can write absolute paths, hardware identifiers, model names, prompt content, logs, generated answers and configuration files to disk. Keep those directories private. The demo uses built-in fixtures and writes no reports.

The interactive report can export an all-profiles.ini file. Review it before using it with your build. A fresh export directory prevents accidental replacement of old exports. No production service is reconfigured automatically.

## License and commercial use

**Source available under PolyForm Noncommercial 1.0.0.** The license permits use, modification and distribution for permitted purposes subject to its conditions. Include the license and any required notices when redistributing. For a separate commercial license, contact the repository owner via GitHub. Do not post private information, model paths or benchmark files in public issues.

The license covers original code to the extent rights are held. Dependencies and external software keep their own terms: [llama.cpp](https://github.com/ggml-org/llama.cpp), [Rich](https://github.com/Textualize/rich) and [psutil](https://github.com/giampaolo/psutil). No runtime binaries, weights, third-party model licenses or private benchmark results are bundled.


Interactive menu: Arrow keys move, Space selects models, Enter continues, Esc goes back, / searches, ? shows help, q quits.

## Model laboratory and local automation (source checkout)

On Windows open Start.ps1 or run `python -m llm_autotune_bot studio`. The studio opens in the default browser on a random loopback port. Keep the private session link local. Automatic configuration for llama.cpp folder under Einrichtung and select a trusted llama-server executable for text tests. PyTorch with CUDA is optional for matrix measurements. Close with Beenden. Existing published releases can differ from this checkout.

1. **Local** lists local files. **Hugging Face** performs a public online search. It sends the query, fetches metadata and estimates placement from RAM, GPU memory and file size. It does not send hardware identifiers. Check role, context, license and publisher. Estimates are approximate, especially without architecture metadata. Single-file public GGUF downloads require an immutable revision, expected size and SHA-256. No repository code is executed. A hard-link capable destination such as NTFS is required.
2. **GPU scan** reads NVIDIA telemetry and optional evidence. **Release evidence** checks recent stable and preview releases from a curated catalog, including [nv-uefi-unlocker](https://github.com/physicsdolphin/nv-uefi-unlocker/releases). For nv-uefi-unlocker the tagged compatibility table is checked for device IDs, evidence level and hybrid-mode notes. Other projects rely on release notes and README mentions. Set `LLM_PROJECT_ROOTS` to a semicolon-separated list of folders on Windows to check names one level deep. An ID or model mention can occur in an unsupported list. Review the exact tagged source. No patch, EFI image, driver or diagnostic is downloaded for execution. WSL uses the Windows host path for comparisons.
3. **Benchmark** measures a trusted text GGUF on one CUDA GPU. A trial uses one warm-up, three 512-token input and 128-token output samples, cache and quality checks. Increase rounds for profile search. The fastest median decode with all required checks passed can produce measured.ini. **Launch** verifies the matching server and model digests and device before starting the winner at 127.0.0.1. This is an explicit local process, not a system service. Only use on a trusted single-user host. Stop the reported PID before the next benchmark.
4. **Compare** writes one pair JSON with the original records and per-workload deltas. A positive change means a larger value. For latency and elapsed seconds lower is better. Timings describe observations, not a guaranteed benefit. Re-run after changing models, driver, device, add-ons or power settings.

### Measurement protocol

Set `LLM_SSDIAG_REPORT` to an existing read-only text report containing a matching GPU PCI and BDF line followed by a single explicit VERDICT. The report must be from the current boot and at most five minutes old at admission. Modification time is a freshness heuristic, not authenticity. Generate new evidence after sleep or GPU reset. The bot never executes removable-media programs. It can detect a removable volume labelled NVUNLOCK on Windows or read a configured `LLM_USB_ROOT`. It records hashes of selected boot artifacts, counts FINAL records and looks for ssdiag.txt. Project names are hints only. Raw logs are not copied. An optional project argument records operator attribution separately.

`LLM_MAX_C` lowers the 84 °C ceiling. `LLM_MAX_W` sets an optional positive per-sample watt ceiling and fails closed if the power reading is absent. This monitoring is not a hardware limit. The bot does not terminate an external ComfyUI process or cancel other people's queued work.

- Optional `gemm` requires a separately provisioned compatible CUDA PyTorch environment with GPU UUID access and torch.mm FP32 out_dtype support. Use that Python environment directly. The standalone installer does not add PyTorch. The matrix test requests FP16, BF16, TF32 and FP32 with 4096-square inputs, two warmups and five samples. BF16 may be unsupported. An allowed TF32 path is not proof of a specific kernel.
- Optional `image` uses the trusted ComfyUI server at 127.0.0.1:8188. Point `LLM_COMFY_WORKFLOW` to a reviewed API-format graph built from CheckpointLoaderSimple, CLIPTextEncode, EmptyLatentImage, one KSampler, VAEDecode and PreviewImage. Use a local safetensors checkpoint. The seed is fixed to 42. Cached KSampler results are rejected. Use identical checkpoint bytes, ComfyUI configuration and cache state for both runs. The graph hash alone cannot verify the external weight files.
- Optional `draft`, `mmproj` and `lora` paths are relative to the model directory. A combined trial is measured alongside the base. When both qualify, addon_effect reports percentage changes, peak VRAM difference and draft acceptance when available. Menu 8 shows recommendations for a measured model. A projector loading test is not an image-quality score. Choose a compatible local adapter explicitly. The benchmark binds its results to the selected file digest.

### Command contract

Run `python -m llm_autotune_bot commands`, `schema benchmark.run`, `mcp-config`, `json` or `mcp` with the same module prefix. The JSON line protocol supports commands.list, commands.schema and command.execute. The MCP stdio server supports initialize, tools/list and tools/call. No process listens on a control port. Keep stdout reserved for protocol messages. Write, benchmark and launch commands require confirm=true. For MCP and JSON-RPC the operator must separately allow each such command in the comma-separated `LLM_ALLOW` environment variable. The middleware cannot request its own permissions. Read-only online commands perform outbound metadata requests. The UI stack belongs to the current control session.

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"llm_models__search","arguments":{"query":"Qwen3-0.6B","purpose":"coding"}}}
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"llm_gpu__scan","arguments":{}}}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"llm_benchmark__run","arguments":{"model":"demo.gguf","rounds":4,"confirm":true}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"llm_ui__back","arguments":{}}}
```

Use the schema of models.download with the selected repo, revision, filename and sha256. The path returned by the download can be used with benchmark.run. Use benchmark.list, benchmark.read and benchmark.compare for complete measurements. models.recommend lists matching measured profiles separately by Tensor state. models.launch starts the winning profile of a specific run. Unknown results do not participate in locked/unlocked comparisons.

## Common app control v1

Use `capabilities` to discover portable commands and `schema` for their arguments.
Use `mcp-config --namespaced` when combining several servers in one client.
[CLI and MCP reference, local model configuration and error codes](docs/reference/APP_CONTROL.md).
