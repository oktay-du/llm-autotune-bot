# LLM Autotune Bot

**Find a llama.cpp profile that fits your hardware and your workload.**

LLM Autotune Bot is a local terminal application for GGUF users. It builds a short list of settings, starts one local model server at a time and measures actual inference. It keeps prompt processing, generation speed, load time and correctness separate so a fast but inaccurate configuration stays visible.

[Model selection](#model-selection) · [Live benchmark](#live-benchmark) · [Results](#results) · [License](LICENSE)

## Start from PowerShell

Open **PowerShell on Windows**, paste this single line and press Enter. It downloads and runs the versioned [PowerShell starter](Start.ps1) directly. Review it before running code from the internet.

```powershell
$file = Join-Path $env:TEMP "$([guid]::NewGuid()).ps1"; Invoke-WebRequest -UseBasicParsing 'https://raw.githubusercontent.com/oktay-du/llm-autotune-bot/v1.0.1/Start.ps1' -OutFile $file; if ((Get-FileHash $file).Hash -eq 'BCD2BAA7B812543CBE2599690294C824D6C88DC734DB87CE0B7B9F4E1FD36022') { & $file } else { throw 'Launcher verification failed' }
```

Prefer a local file? Download **[Start.ps1](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.0.1/Start.ps1)** and choose **Run with PowerShell**, or run `.\Start.ps1` from its folder. Both paths use the same menu.

1. Press **Enter** to accept setup. The launcher checks for Python 3.10+ and offers to install Python 3.12 with winget if needed. It verifies the app wheel with SHA-256, creates a per-user environment and installs the dependencies from PyPI. Later starts reuse that environment.
2. Press **D** for an offline example or **Enter** for guided setup. Confirm the detected server or paste the path to a trusted `llama-server.exe`. Pressing Enter without a server opens the demo.
3. Accept the suggested model folders or enter a folder with GGUF files. Use the displayed keys to select models and continue. Review the GPU and planned settings before starting. Use **9** for a short test.

Live tuning requires your own GGUF weights, a compatible llama.cpp server and an NVIDIA GPU with CUDA telemetry. The starter can set up the Python app. Models and GPU runtimes are supplied separately. Run from a writable folder. Keep the results private.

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

**Measurements** keep warm-ups out of the text timing samples. They can still affect resource peaks. The default CLI run uses zero warm-ups and one measured repeat. The guided profile screen suggests one warm-up and three measured repeats. The live VRAM stop threshold defaults to 256 MiB, with 100 MiB as the lowest accepted setting. A completed run can still miss the more conservative recommendation threshold.


### Model selection

![Choosing six of nine example models](images/models.png)

### Live benchmark

![Matrix animation above live throughput and memory figures](images/matrix.gif)

### Results

![Three ranked profiles and their settings](images/results.png)

<details>
<summary>Profile explorer and side-by-side comparison</summary>

![Example profiles](images/explorer.png)

![Comparison of input speed, output speed and time](images/comparison.png)

</details>

All five screens use fictional models and simulated measurements. The offline demo displays the explorer and comparison.

<details>
<summary>Advanced Python setup and CLI examples</summary>

### Try the interface

Install Python 3.10+ and run these commands from the extracted release folder. No model or GPU is needed for the demo. The main test target is Windows with an NVIDIA GPU and a CUDA-enabled llama.cpp build.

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

## Local files and privacy

Live tests use a local server bound to 127.0.0.1. Use trusted local binaries, models, catalogs and replay plans. The tool never needs a cloud API key. Model discovery reads metadata. Benchmark runs can write absolute paths, hardware identifiers, model names, prompt content, logs, generated answers and configuration files to disk. Keep those directories private. The demo uses built-in fixtures and writes no reports.

The interactive report can export an all-profiles.ini file. Review it before using it with your build. A fresh export directory prevents accidental replacement of old exports. No production service is reconfigured automatically.

## License and commercial use

**Source available under PolyForm Noncommercial 1.0.0.** The license permits use, modification and distribution for permitted purposes subject to its conditions. Include the license and any required notices when redistributing. For a separate commercial license, contact the repository owner via GitHub. Do not post private information, model paths or benchmark files in public issues.

The license covers original code to the extent rights are held. Dependencies and external software keep their own terms: [llama.cpp](https://github.com/ggml-org/llama.cpp), [Rich](https://github.com/Textualize/rich) and [psutil](https://github.com/giampaolo/psutil). No runtime binaries, weights, third-party model licenses or private benchmark results are bundled.
