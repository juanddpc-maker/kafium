# Shared helper: finds Python 3.12+ and runs scripts/kafium_dev.py.
$ErrorActionPreference = 'Stop'

function Invoke-KafiumDev {
    param([Parameter(Mandatory = $true)][string]$Command, [string[]]$Rest = @())

    $script = Join-Path $PSScriptRoot 'kafium_dev.py'
    $candidates = @(
        @{ Exe = 'py'; Args = @('-3') },
        @{ Exe = 'python'; Args = @() },
        @{ Exe = 'python3'; Args = @() }
    )
    foreach ($c in $candidates) {
        if (-not (Get-Command $c.Exe -ErrorAction SilentlyContinue)) { continue }
        # Skip the Microsoft Store alias and anything older than 3.12.
        & $c.Exe @($c.Args) -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' 2>$null
        if ($LASTEXITCODE -ne 0) { continue }
        & $c.Exe @($c.Args) $script $Command @Rest
        exit $LASTEXITCODE
    }
    Write-Host 'error: Python 3.12+ was not found. Install it from https://www.python.org/downloads/ (check "Add python.exe to PATH").' -ForegroundColor Red
    exit 1
}
