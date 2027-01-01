# LLM 1.1.12 · Feature inventory

Generated from source declarations. Availability, permissions and hardware are checked at runtime.
Native dialogs are curated where listed. Options and aliases can refer to the same feature.

Run from the repository root. Use the JSON export for input schemas, annotations and optional MCP namespaces.

```text
python scripts/Build-FeatureInventory.py --json
python scripts/Build-FeatureInventory.py --search ui-back
python -m llm_autotune_bot schema ui-back
```

## Commands

Append the CLI column to `python -m llm_autotune_bot`. Check the schema before supplying arguments.

| CLI | MCP | Read-only hint | Description |
| --- | --- | --- | --- |
| `call app.update.check` | `llm_app__update__check` | True | Check GitHub Releases online for a stable Windows x64 update. |
| `call app.update.install` | `llm_app__update__install` | False | Recheck, download, verify and open interactive Windows setup. User approval required. |
| `call app.update.status` | `llm_app__update__status` | True | Read the app version and stable GitHub release source. |
| `call appearance.accessibility` | `llm_appearance__accessibility` | True | Read text size, contrast and motion preferences. |
| `call appearance.accessibility-set` | `llm_appearance__accessibility_set` | False | Save display preferences for the next desktop session. |
| `call appearance.language` | `llm_appearance__language` | True | Read the saved interface language and supported codes. |
| `call appearance.language-set` | `llm_appearance__language_set` | False | Save the interface language for the next desktop session. |
| `call appearance.matrix` | `llm_appearance__matrix` | True | Read the saved Matrix background setting. |
| `call appearance.matrix-set` | `llm_appearance__matrix_set` | False | Save the Matrix background preference for the next desktop session. |
| `call benchmark.cancel` | `llm_benchmark__cancel` | False | Request cooperative cancellation by job ID. |
| `call benchmark.compare` | `llm_benchmark__compare` | False | Save a matched locked/unlocked comparison. |
| `call benchmark.evaluate` | `llm_benchmark__evaluate` | False | Run a model evaluation using a dedicated local server. |
| `call benchmark.export` | `llm_benchmark__export` | True | Export portable benchmark settings with asset fingerprints. Excludes local paths, prompts, device identifiers and credentials. |
| `call benchmark.list` | `llm_benchmark__list` | True | List saved measurement IDs. |
| `call benchmark.progress` | `llm_benchmark__progress` | True | Read the active evaluation and completed steps. |
| `call benchmark.read` | `llm_benchmark__read` | True | Read a completed measurement. |
| `call benchmark.run` | `llm_benchmark__run` | False | Run a measured GGUF profile, optional CUDA matrix tests and reviewed ComfyUI preview. rounds &gt; 1 tunes profiles. |
| `call benchmark.series` | `llm_benchmark__series` | False | Compare independent pairs supplied as a JSON list of run ID pairs. |
| `capabilities` | `capabilities` | True | Describe this app and available control actions without starting services. |
| `call env.install` | `llm_env__install` | False | Install the pinned Windows CUDA profile and verify the selected device. |
| `call env.list` | `llm_env__list` | True | Find local Python interpreters and torch package metadata without running them. |
| `call env.probe` | `llm_env__probe` | False | Test CUDA, device UUID and FP16 using a host-selected interpreter or the managed profile. |
| `call gpu.releases` | `llm_gpu__releases` | True | Check GitHub stable and preview evidence by PCI ID. No driver changes. |
| `call gpu.scan` | `llm_gpu__scan` | True | Inspect GPU and configured report. Media presence is not activation. |
| `model-answer` | `model_answer` | True | Answer an explicit text prompt on the configured local model. |
| `model-list` | `model_list` | True | List models advertised by the configured local inference server. |
| `model-summary` | `model_summary` | True | Summarize explicit text on the configured local model. |
| `call models.download` | `llm_models__download` | False | Download a selected public GGUF after matching its pinned revision and SHA-256. |
| `call models.launch` | `llm_models__launch` | False | Start a qualifying winner on loopback after verifying the measured assets. |
| `call models.local` | `llm_models__local` | True | List GGUF files in the configured model directory. |
| `call models.recommend` | `llm_models__recommend` | True | Read measured results by tensor state for one installed model. |
| `call models.search` | `llm_models__search` | True | Search public GGUF files and estimate hardware fit. Query goes to Hugging Face. |
| `call models.service` | `llm_models__service` | True | Verify the PID, creation time and command of the last launched server. |
| `call studio.configure` | `llm_studio__configure` | False | Choose a model folder, a trusted llama-server or a diagnostic report. Host-side command. |
| `call studio.status` | `llm_studio__status` | True | Inspect studio settings, active profile and available pages. |
| `ui-back` | `ui_back` | False | Go back one level in the advertised navigation scope. |
| `ui-current` | `ui_current` | True | Read the current route in the advertised navigation scope. |
| `ui-navigate` | `ui_navigate` | False | Select a route without starting a workflow. |
| `ui-routes` | `ui_routes` | True | List valid navigation targets without opening a window. |
| `call ui.back` | `llm_ui__back` | False | Return one level within the control session. |
| `call ui.navigate` | `llm_ui__navigate` | False | Select a control page without executing a task. |
| `call ui.state` | `llm_ui__state` | True | Read this control session's route and available destinations. |

## Cli Options

- `--all` — store_true
- `--areas` — Show the eight suite areas
- `--audio`
- `--base-profile`
- `--benchmark-plan` — Write a frozen benchmark fixture bundle
- `--catalog`
- `--censorship` — Benchmark censorship filter
- `--compare` — Compare two local results.json files
- `--compare-reports` — Compare suite reports
- `--confirm-consent` — Confirm license/source consent for an optional test download
- `--confirm-download` — Confirm the selected dataset download
- `--contexts`
- `--decode-tps` — Estimated or measured decode tok/s for ETA
- `--demo` — Open an offline example with synthetic data
- `--doctor` — Check exe/model folders/output
- `--download-dataset` — Download one official safety dataset after confirmation
- `--draft` — mtp=path or dflash2=path
- `--exe`
- `--export-dir`
- `--generated`
- `--gpu` — Device alias, UUID, or all; repeat to select multiple GPUs
- `--gpu-index`
- `--hardware` — store_true
- `--history` — List previous benchmark/eval results
- `--history-report` — Write history report
- `--install-test` — Install one optional test package
- `--interactive-menu` — Interactive start menu
- `--inventory` — store_true
- `--job` — Job for model ranking
- `--json` — Print machine-readable JSON for suite modes
- `--judge-port` — Local judge llama-server port
- `--kv-candidates`
- `--kv-parity-plan` — Write a KV parity plan against f16/f16
- `--load-seconds` — Estimated model load seconds for ETA
- `--max-candidates`
- `--measured-minimal-seconds` — Measured Minimal wall time used to calibrate Standard/Full ETA
- `--menu` — Show start-menu model/tuning state
- `--mode` — Test length mode
- `--model-catalog` — Show local scanned model catalog
- `--model-dir` — append
- `--model-finder` — Rank installed GGUF models by fit for a purpose
- `--model-id`
- `--model-path`
- `--models` — Selected model names/files for menu/workflow
- `--needle`
- `--output`
- `--plan-only` — store_true
- `--prefill-tps` — Estimated or measured prefill tok/s for ETA
- `--prompt-sizes`
- `--purpose`
- `--purposes`
- `--quality-plan` — Write the built-in quality-eval task plan
- `--quick-test` — store_true
- `--rank-models` — Rank installed models for a job
- `--refine`
- `--repeats`
- `--replay`
- `--report-only` — store_true
- `--reset-censored-settings` — Reset only model censorship answers
- `--run-benchmark` — Run baseline vs tuned benchmark
- `--run-kv-parity` — Run KV parity with --model-path and verified cache configurations
- `--run-modes` — Show Minimal/Standard/Full scaling and ETA
- `--run-quality` — Run quality eval against --target-port
- `--run-security` — Run security eval from --safety-dataset against --target-port
- `--run-suite` — Run tuning then benchmark
- `--run-tuning` — Run live purpose tuning for --model-path
- `--safety-dataset` — Validate a local safety-eval dataset without sending prompts
- `--scan-model` — Scan one model file and insert it into the local catalog
- `--screen` — Prioritize cache, microbatch and draft candidates
- `--section` — Section name when importing an INI profile
- `--security-datasets` — List optional safety-eval datasets
- `--select` — append
- `--set-model-censorship` — Save one model censorship answer
- `--settings` — Show permanent settings
- `--settings-menu` — Interactive permanent settings menu
- `--show-selection` — Show test checkboxes with per-test ETA
- `--state` — ['baseline', 'candidate', 'unknown']
- `--target-port` — Local llama-server port for quality/KV/security
- `--test-selection` — Which tests run: standard has no downloads/duplicates, full has every test
- `--tests` — List local and optional downloadable tests
- `--toggle` — Checkbox toggle; any change switches selection to custom
- `--tuning-plan` — Create per-purpose tuning candidates and a stack plan
- `--vary` — Any supported runtime flag with semicolon-separated values, e.g. threads=4;6;8
- `--vision-expected`
- `--vision-image`
- `--vision-prompt`
- `--vram-reserve` — Free VRAM stop threshold in MiB (minimum 100)
- `--warmups` — Untimed text runs before each workload (0-5)
- `--workflow-plan` — Show tuning-first then benchmark workflow

## Studio Pages

- `bench` — Benchmark & tuning
- `best` — Recommendations
- `compare` — A/B comparison
- `gpu` — Graphics card
- `history` — Test history
- `home` — Overview
- `hub` — Hugging Face
- `launch` — Start server
- `library` — Local models
- `setup` — Settings
- `support` — GPU compatibility

## Ui Routes

- `benchmark`
- `best`
- `compare`
- `deploy`
- `hardware`
- `history`
- `home`
- `hub`
- `models`
- `settings`
- `settings.update`
- `support`

<!-- features-sha256 cfc309f6443e1b3e50d9e48126573132f9d3b60cf640dde1ea7091ac4236d7e1 -->
