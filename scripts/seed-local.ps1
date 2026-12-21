# Kafium: seed. Same as `python scripts/kafium_dev.py seed` on macOS/Linux.
# Usage: .\scripts\seed-local.ps1 [options]   (options: python scripts/kafium_dev.py seed --help)
. (Join-Path $PSScriptRoot '_kafium.ps1')
Invoke-KafiumDev -Command 'seed' -Rest $args
