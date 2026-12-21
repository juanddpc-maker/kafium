# Kafium: stop. Same as `python scripts/kafium_dev.py stop` on macOS/Linux.
# Usage: .\scripts\stop-local.ps1 [options]   (options: python scripts/kafium_dev.py stop --help)
. (Join-Path $PSScriptRoot '_kafium.ps1')
Invoke-KafiumDev -Command 'stop' -Rest $args
