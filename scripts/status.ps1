# Kafium: status. Same as `python scripts/kafium_dev.py status` on macOS/Linux.
# Usage: .\scripts\status.ps1 [options]   (options: python scripts/kafium_dev.py status --help)
. (Join-Path $PSScriptRoot '_kafium.ps1')
Invoke-KafiumDev -Command 'status' -Rest $args
