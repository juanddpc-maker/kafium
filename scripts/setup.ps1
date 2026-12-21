# Kafium: setup. Same as `python scripts/kafium_dev.py setup` on macOS/Linux.
# Usage: .\scripts\setup.ps1 [options]   (options: python scripts/kafium_dev.py setup --help)
. (Join-Path $PSScriptRoot '_kafium.ps1')
Invoke-KafiumDev -Command 'setup' -Rest $args
