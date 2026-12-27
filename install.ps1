# Windows Beta: build locally from this checkout in PowerShell with .\install.ps1.
$ErrorActionPreference = 'Stop'
if (!$PSScriptRoot -or !(Test-Path -LiteralPath (Join-Path $PSScriptRoot 'pyproject.toml'))) {
    throw 'Run .\install.ps1 from a Windows Beta source checkout.'
}
$spec = $PSScriptRoot
$callerPath = $env:Path     # the PATH of the shell that ran this, which is where `freehand` is typed next

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    # throw, not exit: pasted into an open PowerShell window, exit would close the window with the message in it
    throw ("Git for Windows is required. Install it (winget install --id Git.Git -e, or " +
        "https://git-scm.com/download/win), open a new terminal and run this again.")
}

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'Install uv (https://docs.astral.sh/uv/), reopen PowerShell and run .\install.ps1 again.'
}

uv tool install --reinstall --python 3.12 $spec     # warns, with the fix, if the command directory is not on PATH
if ($LASTEXITCODE -ne 0) { throw "uv could not install Freehand (exit code $LASTEXITCODE)." }

$binDir = uv tool dir --bin 2>$null
if (-not $binDir) { $binDir = "$env:USERPROFILE\.local\bin" }
# uv can return a mixed-slash path when a tool directory is set via the environment.
$binDir = $binDir.Replace('/', '\')
# Only change the current process. The user decides whether to persist the directory with update-shell.
if (($env:Path -split ";" | ForEach-Object { $_.TrimEnd("\") }) -notcontains $binDir.TrimEnd("\")) {
    $env:Path = "$binDir;$env:Path"
}
Write-Host ""
Write-Host "Freehand is installed and ready in this terminal. Next:"
if (($callerPath -split ";" | ForEach-Object { $_.TrimEnd("\") }) -notcontains $binDir.TrimEnd("\")) {
    Write-Host "  uv tool update-shell   # optional: add $binDir for future terminals"
}
Write-Host "  freehand doctor     # check Git Bash and the environment without a model call"
Write-Host "  freehand login      # Continue with ChatGPT (or an API key: freehand login openai | anthropic)"
Write-Host "  cd your\project; freehand"
