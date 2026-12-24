#Requires -Version 5.1
# LLM Autotune Bot 1.0.1 | PolyForm Noncommercial 1.0.0
# Accept CLI flags exactly as supplied; no flags opens the guided menu.
$ErrorActionPreference = 'Stop'
$flags = @($args)
$version = '1.0.1'
$wheel = 'llm_autotune_bot-1.0.1-py3-none-any.whl'
$expected = 'b9f86f0d1b78436f40cf4b7f21500f3048052bbae196c26b242ced40da431884'
$root = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) "LLM-Autotune-Bot\$version"
$python = Join-Path $root 'env\Scripts\python.exe'
$artifact = Join-Path $root $wheel
$ready = Join-Path $root 'ready.sha256'
function Invoke-Checked {
    param([string]$File, [string[]]$Arguments)
    & $File @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command exited with code $LASTEXITCODE." }
}
function Confirm-Step([string]$Question) {
    $reply = Read-Host "$Question [Y/n]"
    if ($reply -notin @('', 'y', 'yes', 'j', 'ja')) { throw 'Cancelled.' }
}
if ($env:OS -ne 'Windows_NT') { throw 'Use the Python entry point on this platform.' }
if (!(Test-Path -LiteralPath $python) -or !(Test-Path -LiteralPath $ready) -or (Get-Content -LiteralPath $ready -Raw).Trim() -ne $expected) {
    Write-Host "LLM AUTOTUNE BOT  /  $version" -ForegroundColor Green
    $launcher = Get-Command py.exe,python.exe -CommandType Application -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notmatch '\\WindowsApps\\python.exe$' } |
        Select-Object -First 1
    if (!$launcher) {
        Confirm-Step 'Install Python 3.12 with Windows Package Manager?'
        Invoke-Checked 'winget.exe' @('install','--id','Python.Python.3.12','--exact','--source','winget','--scope','user')
        $launcher = Get-Command "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" -CommandType Application
    }
    $prefix = @()
    if ($launcher.Name -eq 'py.exe') { $prefix += '-3' }
    Invoke-Checked $launcher.Source ($prefix + @('-I','-c','import sys; sys.exit(int(sys.version_info < (3,10)))'))
    if (!$flags.Count) { Confirm-Step 'Install the app and Python dependencies into an isolated local environment?' }
    [void][IO.Directory]::CreateDirectory($root)
    if (!(Test-Path -LiteralPath $artifact) -or (Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash -ne $expected) {
        $folder = Join-Path $root ([guid]::NewGuid().ToString('N'))
        [void][IO.Directory]::CreateDirectory($folder)
        $part = Join-Path $folder $wheel
        try {
            Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/oktay-du/llm-autotune-bot/releases/download/v$version/$wheel" -OutFile $part
            if ((Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash -ne $expected) { throw 'Download verification failed.' }
            Copy-Item -LiteralPath $part -Destination $artifact -Force
        } finally {
            if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part }
            [IO.Directory]::Delete($folder)
        }
    }
    if ((Get-FileHash -LiteralPath $artifact -Algorithm SHA256).Hash -ne $expected) { throw 'Wrong package hash.' }
    if (!(Test-Path -LiteralPath $python)) { Invoke-Checked $launcher.Source ($prefix + @('-I','-m','venv',(Join-Path $root 'env'))) }
    Invoke-Checked $python @('-I','-m','pip','install','--only-binary=:all:','--disable-pip-version-check',$artifact)
    Invoke-Checked $python @('-I','-c','import sys, llm_autotune_bot, rich, psutil; assert llm_autotune_bot.__version__==sys.argv[1]',$version)
    Set-Content -LiteralPath $ready -Value $expected -Encoding ascii
}
if (!$flags.Count) {
    $bin = Get-Command llama-server.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    $default = $env:LLAMA_SERVER
    if (!$default -and $bin) { $default = $bin.Source }
    if (!$default -and (Test-Path -LiteralPath '.\llama-server.exe' -PathType Leaf)) { $default = (Resolve-Path '.\llama-server.exe').Path }
    Write-Host 'LLM AUTOTUNE BOT  /  START' -ForegroundColor Green
    Write-Host '  Enter  Guided setup     D  Offline demo     Q  Exit'
    $mode = Read-Host 'Choose'
    if ($mode -eq 'q') { return }
    if ($mode -eq 'd') { $flags = @('--demo') }
    else {
        $entry = (Read-Host "Trusted llama-server.exe or its folder [$default]").Trim(' ','"')
        if (!$entry) { $entry = $default }
        if ($entry -and (Test-Path -LiteralPath $entry -PathType Container)) { $entry = Join-Path $entry 'llama-server.exe' }
        if (!$entry) { Write-Host 'No server selected. Opening offline demo.'; $flags = @('--demo') }
        else {
            if (!(Test-Path -LiteralPath $entry -PathType Leaf)) { throw 'Choose an existing llama-server.exe.' }
            $flags = @('--exe',(Resolve-Path -LiteralPath $entry).Path)
        }
    }
}
Invoke-Checked $python (@('-I','-m','llm_autotune_bot') + $flags)

