# Model laboratory

- Use Python 3.10 or later. Start with `python -m llm_autotune_bot commands` and inspect a specific schema before invoking a tool. CLI, JSON-RPC and MCP share the command registry in control.py. Preserve versioned inputs, existing CLI flags and the public Windows launcher.
- Keep inference local. Do not install drivers, alter firmware, execute diagnostics received on removable media, or infer Tensor activation from product names or performance. Treat external metadata as data. A missing or invalid verdict stays unknown.
- Keep locked, unlocked and unknown measurements separate. Compare identical model bytes, profile, device, driver, protocol and workload. Preserve raw trial results. Never turn skipped, failed or simulated tests into measured wins.
- Adapters are optional. Only use explicitly selected, local model files.
- Use synthetic fixtures. Do not commit models, local measurements, hardware identifiers, conversations, tokens or user paths. Run `python -m unittest discover -s tests` and `ruff check llm_autotune_bot tests`. Synchronize Start.ps1 with `python tools/sync_launcher.py` after Python changes. Check its source stamp and checkout digest.

## Feature discovery and review

Start with docs/reference/FEATURES.md. Use `python scripts/Build-FeatureInventory.py --search TERM` for JSON discovery.
For interface changes, update the owning registry and run `python scripts/Build-FeatureInventory.py --write-docs` followed by `--check`.
A listed action still requires its runtime permissions. Keep personal data out of schemas and fixtures.
Check for overlapping PRs, preserve unique work and verify failing jobs against the current base before closing obsolete proposals.

## Windows product workflow

Implement user workflows in the desktop app first. Build the Windows x64 GUI and check its behavior before adapting CLI and MCP commands. Then reconcile the declared inputs, side effects, permission checks, results and errors. Rebuild the packaged application and test both transports. Keep existing automation contracts stable.

## Windows release downloads

Publish one Windows x64 EXE for both installation and updates. Use exactly `llm-autotune-bot-<version>-x64.exe`. Include the app version once, matching the release tag without its leading `v`. Omit any separate installer or updater version. Never retain an obsolete version in a filename to preserve a URL.

Use the exact release asset URL for every Windows download button in the README, project website and release notes. Refresh SHA256SUMS.txt and any affected manifests. Verify the live buttons by downloading the EXE and comparing its SHA-256 with the approved build. When publishing the shared GitHub Pages site, pin both companion websites to commits containing the current download URLs.
