# LLM Autotune Bot

[![Latest release](https://img.shields.io/github/v/release/oktay-du/llm-autotune-bot)](https://github.com/oktay-du/llm-autotune-bot/releases/latest) [![Downloads](https://img.shields.io/github/downloads/oktay-du/llm-autotune-bot/total)](https://github.com/oktay-du/llm-autotune-bot/releases) [![Quality](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/quality.yml) [![Security](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/security.yml)

**Tune llama.cpp on your own hardware**

Run the same prompt with different GGUF settings. Compare latency, memory use and output before choosing a profile.

[Windows x64 · EXE](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.1.12-build.5/llm-autotune-bot-1.1.12-x64.exe) · [Debian · DEB](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.1.12-build.5/llm-autotune-bot_1.1.12-5_all.deb)

[Website](https://oktay-du.github.io/llm-autotune-bot/) · [Release v1.1.12-build.5](https://github.com/oktay-du/llm-autotune-bot/releases/tag/v1.1.12-build.5) · [SHA-256](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.1.12-build.5/SHA256SUMS.txt) · [Deutsch](https://oktay-du.github.io/llm-autotune-bot/)

[![LLM Autotune Bot · Windows](docs/images/llm-view-1.png)](https://oktay-du.github.io/llm-autotune-bot/#tour)

## Features · From a GGUF file to a tested profile

<details>
<summary>Find a model that fits your PC</summary>

Scan your local model folder or search Hugging Face for GGUF files. The online search sends your query to Hugging Face and estimates which files might fit. Select a download to verify its revision and SHA-256 checksum.

</details>

<details>
<summary>Check the GPU and runtime</summary>

Inspect the GPU and available Python environments. Choose a trusted llama-server executable and a local model. An optional CUDA test checks half-precision arithmetic on the selected device. Tensor Core status stays unknown without supporting evidence.

</details>

<details>
<summary>See where the waiting time goes</summary>

Run several rounds with the same text model and workload. Compare time to first token, prompt processing speed and output tokens per second. Check the answers and memory readings alongside the timings before selecting a configuration.

</details>

<details>
<summary>Compare saved runs fairly</summary>

Reopen a measurement by ID or compare several matched pairs. The lab keeps results with locked, unlocked and unknown Tensor states separate. A failed quality check rules a trial out of the automatic selection.

</details>

<details>
<summary>Launch locally or share settings</summary>

Start a qualifying profile on a local server. The app checks the model, server, GPU and driver against the original run. Export the benchmark settings to share a configuration without local paths, prompts, device IDs or credentials.

</details>

<details>
<summary>Use the command line, connect an AI assistant or manage a second PC</summary>

Run the first line in PowerShell from the Windows installation folder to list commands. The second line starts the local MCP server. In your AI client, enter the full executable path as the command and supply each argument separately.

```powershell
& ".\LLM Autotune Bot.exe" --cli commands
& ".\LLM Autotune Bot.exe" --cli mcp
```

Ask your assistant to list the GGUF files in the configured local folder with `llm_models__local`. The assistant uses the app’s local permissions.

The suite aims to let one AI assistant manage several apps across your home network. With [SharedSetup](https://github.com/oktay-du/SharedSetup) Network enabled and the Windows PCs paired, use SharedApps to select the target PC explicitly and verify the installed program files for `llm`. Only supported management actions work remotely. App-specific MCP tools run locally and required approvals still apply.

</details>

## Windows

Run the EXE and review the destination and licenses in SharedSetup. The installer includes the desktop, CLI and MCP server. To update, back up your settings, close the app and run the new EXE. Clear **SharedSetup Network** if you do not want its optional per-user startup component.

Select one GGUF file and a fixed prompt. Compare memory use, latency and output before saving a preset. Model weights are separate.

Run these separately in PowerShell from the installation folder. The second command starts the app’s stdio MCP server.

```powershell
& ".\LLM Autotune Bot.exe" --cli commands
& ".\LLM Autotune Bot.exe" --cli mcp
```

## Debian

Supply a GGUF model and a compatible llama.cpp runtime to run a benchmark.

```sh
sudo apt install ./llm-autotune-bot_1.1.12-5_all.deb
llm-autotune-bot commands
llm-autotune-bot mcp
```

[Debian · CLI & MCP](packaging-deb/HOWTO.md)

<details>
<summary>Install or update from the CLI or an MCP client</summary>

From the download folder, review the plan for an empty destination.

```powershell
$setup = ".\llm-autotune-bot-1.1.12-x64.exe"
$ziel = "$env:LOCALAPPDATA\Programs\llm-autotune-bot"
$env:SHAREDSETUP_REPORT = "$env:TEMP\llm-plan.txt"
Start-Process $setup -Wait -ArgumentList "--plan install `"$ziel`" --no-network"
Get-Content $env:SHAREDSETUP_REPORT
```

Run the next command only after reviewing the plan and accepting the licenses shown in the wizard.

```powershell
Start-Process $setup -Wait -PassThru -ArgumentList "--apply install `"$ziel`" --confirm --accept --no-network"
```

To update, use the registered directory and replace `install` with `update` in both commands. For MCP, launch the downloaded installer with `--setup-mcp`. `setup_plan` identifies the operation. `setup_install` / `setup_update` apply it after local review and confirmation.

</details>

<details>
<summary>Source and packaging</summary>

Every Windows release must be an installable SharedSetup EXE. Validate the desktop, CLI, MCP and runtime files against the pinned [SharedSetup catalog](https://github.com/oktay-du/SharedSetup/tree/fa5fb37b516e22ccc8295265cbfc7be0e0c46109/catalog). The Debian builder reads the same repository using `SHAREDSETUP_COMMIT=fa5fb37b516e22ccc8295265cbfc7be0e0c46109`.

[Download Start.ps1 · 1.1.12](Start.ps1) · Source checkout only

SHA-256 `3B036BDE30F973807AB2A6712ACEBCAE8DF0DB80DE7AD7EB1A4732018F7EBC3B`

[Feature list](docs/reference/FEATURES.md)

</details>

[License](LICENSE) · [Issues](https://github.com/oktay-du/llm-autotune-bot/issues) · [Security](https://github.com/oktay-du/llm-autotune-bot/security/policy)
