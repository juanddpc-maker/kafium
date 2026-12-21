# Kafium: start. Same as `python scripts/kafium_dev.py start` on macOS/Linux.
# Usage: .\scripts\start-local.ps1 [options]   (options: python scripts/kafium_dev.py start --help)
. (Join-Path $PSScriptRoot '_kafium.ps1')
Invoke-KafiumDev -Command 'start' -Rest $args
