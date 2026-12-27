# Install, start, reinstall and remove the Windows installer, then write the manifest that lets it be published.
# Run only on a fresh build runner: NSIS writes per-user installer registration.
$ErrorActionPreference = 'Stop'
if (!$IsWindows -or !$env:RUNNER_TEMP -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'This check requires a fresh GitHub-hosted Windows runner.'
}
$version = (Get-Content -Raw desktop/package.json | ConvertFrom-Json).version
$name = "Freehand-Setup-$version.exe"
$setup = (Resolve-Path "desktop/dist/$name").Path
$folder = Join-Path $env:RUNNER_TEMP "Freehand Test 测试 $([guid]::NewGuid())"
$app = Join-Path $folder 'Freehand.exe'
$remove = Join-Path $folder 'Uninstall Freehand.exe'

function Invoke-Checked([string]$program, [string]$options = '') {
    $start = @{FilePath = $program; PassThru = $true}
    if ($options) { $start.ArgumentList = $options }
    $process = Start-Process @start
    if (!$process.WaitForExit(120000)) {
        $process.Kill($true)
        throw "Timed out: $program"
    }
    if ($process.ExitCode -ne 0) { throw "$program exited with $($process.ExitCode)" }
}

# NSIS requires the unquoted installation path to be the very last argument.
Invoke-Checked $setup "/S /D=$folder"
try {
    $env:FREEHAND_HOME = Join-Path $env:RUNNER_TEMP "Demo Home 示例 $([guid]::NewGuid())"
    $cli = Join-Path $folder 'resources\freehand\freehand.exe'
    $shown = & $cli --version
    if ($LASTEXITCODE -ne 0 -or $shown -ne "freehand $version") { throw "Unexpected bundled CLI version: $shown" }
    Invoke-Checked $cli 'mcp add demo -- example-command'
    $demo = Join-Path $env:FREEHAND_HOME 'config.json'
    $before = (Get-FileHash $demo -Algorithm SHA256).Hash
    Invoke-Checked $setup "/S /D=$folder"
    if ((Get-FileHash $demo -Algorithm SHA256).Hash -ne $before) { throw 'Reinstallation altered the settings' }
    $update = & $cli update
    if ($LASTEXITCODE -ne 0 -or $update -notmatch 'Desktop') { throw 'The bundled CLI did not point to Desktop' }
    $env:FREEHAND_DESKTOP_SMOKE = '1'
    $env:FREEHAND_DESKTOP_SHOT = Join-Path $env:RUNNER_TEMP 'windows-installer.png'
    Invoke-Checked $app
    # A second-instance exit can also return zero. Require a rendered page from this installation.
    if ((Get-Item -LiteralPath $env:FREEHAND_DESKTOP_SHOT).Length -lt 1024) { throw 'No rendered window' }
} finally {
    Invoke-Checked $remove '/S'
    # The uninstaller can copy itself to a temporary directory before removing the installed files.
    for ($i = 0; $i -lt 60 -and (Test-Path -LiteralPath $app); $i++) { Start-Sleep -Seconds 1 }
    if (Test-Path -LiteralPath $app) { throw 'The installed app was not removed' }
}
if ((Get-FileHash $demo -Algorithm SHA256).Hash -ne $before) { throw 'Uninstalling altered the settings' }

# The publishing job accepts only the bytes that passed. The app does not read this file: Windows updates are manual.
$sha512 = [Convert]::ToBase64String([Security.Cryptography.SHA512]::HashData([IO.File]::ReadAllBytes($setup)))
@("version: '$version'", 'files:', "  - url: $name", "    sha512: $sha512", "    size: $((Get-Item $setup).Length)") |
    Set-Content -Encoding utf8NoBOM desktop/dist/windows-installer.yml
Write-Host "$name installed, started, kept its settings across a reinstall and was removed."
