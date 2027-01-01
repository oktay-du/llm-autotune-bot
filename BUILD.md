# LLM Autotune Bot 1.1.12 | Windows x64

Private source snapshot. Version source is `llm_autotune_bot/__init__.py → __version__`. It must match Version in `scripts/sharedsetup-profile.json`. Desktop entry is `LLM Autotune Bot.exe`. The CLI and MCP adapters are included. SharedSetup v3 client changes are integrated into the source. Packaging uses the pinned SharedSetup v2 engine. A v3 registry approval is optional for building.

## Prerequisites

Use Windows x64, CPython 3.14.11 x64 with the GIL as python.exe on PATH, Git for Windows and PowerShell 7 as pwsh. Use a clean source extraction outside the dependency and output directories. No private build dependencies are known. External toolchains and cached binary packages are not shipped. No signing key, user profile, model or account is required for the app folder.

Go 1.24.5 for Windows x64 must be on PATH as go.exe. The launcher sets GOOS=windows, GOARCH=amd64 and disables CGO. Keep the pinned Linux go.tar.gz in the input folder too. The builder checks its hash even on Windows, but executes the local Go compiler.

Place all files from desktop/dependencies.json below C:\stage\deps using the exact relative keys and SHA-256 values. For a PyPI JSON URL select the matching filename from the urls array. Save the wheel itself. For direct URLs keep the archive unchanged under the key name. Do not unpack these inputs. The desktop builder validates each hash before compilation.

Required paths
- `go.tar.gz`
- `python.zip`
- `wheels/markdown_it_py-4.4.0-py3-none-any.whl`
- `wheels/mdurl-0.1.2-py3-none-any.whl`
- `wheels/psutil-7.2.2-cp37-abi3-win_amd64.whl`
- `wheels/pygments-2.21.1-py3-none-any.whl`
- `wheels/rich-15.0.0-py3-none-any.whl`
- `wheels/cffi-2.1.1-cp314-cp314-win_amd64.whl`
- `wheels/cryptography-51.0.1-cp311-abi3-win_amd64.whl`
- `wheels/pycparser-3.12-py3-none-any.whl`

## Build the app folder before creating an installer

Run in PowerShell from the extracted directory containing BUILD.md. Use an existing dependency folder and a new output directory. Git is used for the local file inventory only. Initialize the index once in this clean copy. This creates no commit or remote.

```powershell
$ErrorActionPreference = 'Stop'
git init -q
if ($LASTEXITCODE) { throw 'Git init failed' }
git -c core.autocrlf=false add -f -N -- .
if ($LASTEXITCODE) { throw 'Git inventory failed' }
$env:PYTHONUTF8 = '1'
$env:PYTHON_JIT = '1'
python -B .\scripts\Build-WindowsPackage.py --dependencies C:\stage\deps --output C:\stage\llm-autotune-bot-1.1.12 --payload-only
if ($LASTEXITCODE) { throw 'App build failed' }
```

The complete pre-installer directory is `C:\stage\llm-autotune-bot-1.1.12\app`. Launch `LLM Autotune Bot.exe` inside it. The parent contains profile.json, payload-sha256.json and build.lock.json. Keep the entire app directory together.

## Installer integration

The installer uses the same program for setup and updates. Preserve the profile's Entry, Id, Folder, Preserve and license entries. Keep both scripts/sharedsetup-baseline files. The engine is an external input from https://github.com/oktay-du/SharedSetup/releases/download/v2/SharedSetup-win-x64.zip . Its SHA-256 is `20f0a15ff538a1cf357650c1f1ef338d671fe5a5f34de6fb9a9b8a8bc17f5398`. The builder verifies the ZIP and the engine. A local archive can be supplied with --setup-zip.

This snapshot contains changes after the previous build of the same version. The historical installer lock is in installer-reference/previous-build.lock.json. It is not a lock for this changed payload. Before packaging for distribution increase the app version and matching profile version, refresh generated version metadata and use a new output directory. The following command is for that next version. The guard rejects a changed payload at the previous version.

```powershell
python -B .\scripts\Build-WindowsPackage.py --dependencies C:\stage\deps --output C:\stage\llm-next --setup-zip C:\stage\deps\SharedSetup-win-x64.zip --previous-lock .\installer-reference\previous-build.lock.json
if ($LASTEXITCODE) { throw 'Installer build failed' }
```

Installer name pattern is `llm-autotune-bot-<Version>-x64.exe`. No installer is shipped in this source archive.

## Verification

SOURCE-SHA256SUMS covers every other archive member. The fingerprint of the 82 application source files before adding handover documents and any Git-ignored setup inputs is `472423887ba7c459e2a2303fd231fb928a998c490434584ee703eadce25d9604`. The build lock generated after extraction also accounts for the indexed handover files.
