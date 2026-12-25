# Security policy

## Supported versions

Security fixes target the latest stable release on the default branch. If you can reproduce an issue in another version, include its tag and the affected component.

## Report a vulnerability privately

Use [Report a vulnerability](https://github.com/oktay-du/llm-autotune-bot/security/advisories/new). Please do not include exploit details in public issues. Include the affected version, expected behavior, actual behavior and a minimal reproduction using synthetic data.

Remove tokens, personal paths, prompts, model weights, screenshots with account information and device identifiers. Never upload a full diagnostic archive. For a vulnerability in a third-party component, notify its maintainer through its own reporting channel.

## Release verification

Use the release asset from this repository and verify its SHA-256 before running it. For attested releases, GitHub CLI can also verify the origin of the file.

    gh attestation verify Start.ps1 --repo oktay-du/llm-autotune-bot

A matching attestation identifies the workflow and source commit. Review the script and its requested changes before running it.
