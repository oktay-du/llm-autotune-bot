# LLM Autotune Bot

[![Latest release](https://img.shields.io/github/v/release/oktay-du/llm-autotune-bot)](https://github.com/oktay-du/llm-autotune-bot/releases/latest) [![Downloads](https://img.shields.io/github/downloads/oktay-du/llm-autotune-bot/total)](https://github.com/oktay-du/llm-autotune-bot/releases) [![Quality](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/quality.yml) [![Security](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/security.yml/badge.svg?branch=main)](https://github.com/oktay-du/llm-autotune-bot/actions/workflows/security.yml)

**Tune llama.cpp on your own hardware**

Run the same prompt with different GGUF settings. Compare latency, memory use and output before choosing a profile.

[Windows x64 · EXE](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.1.12-build.5/llm-autotune-bot-1.1.12-x64.exe) · [Debian · DEB](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.1.12-build.5/llm-autotune-bot_1.1.12-5_all.deb)

[Website](https://oktay-du.github.io/llm-autotune-bot/) · [Release v1.1.12-build.5](https://github.com/oktay-du/llm-autotune-bot/releases/tag/v1.1.12-build.5) · [SHA-256](https://github.com/oktay-du/llm-autotune-bot/releases/download/v1.1.12-build.5/SHA256SUMS.txt) · [Deutsch](https://oktay-du.github.io/llm-autotune-bot/)

[![LLM Autotune Bot · Windows](docs/images/llm-view-1.png)](https://oktay-du.github.io/llm-autotune-bot/#tour)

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
