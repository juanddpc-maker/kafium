# Kafium: reset. Same as `python scripts/kafium_dev.py reset` on macOS/Linux.
# Usage: .\scripts\reset-local.ps1 [options]   (options: python scripts/kafium_dev.py reset --help)
. (Join-Path $PSScriptRoot '_kafium.ps1')
Invoke-KafiumDev -Command 'reset' -Rest $args
