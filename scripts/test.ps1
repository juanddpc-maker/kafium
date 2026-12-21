# Kafium: test. Same as `python scripts/kafium_dev.py test` on macOS/Linux.
# Usage: .\scripts\test.ps1 [options]   (options: python scripts/kafium_dev.py test --help)
. (Join-Path $PSScriptRoot '_kafium.ps1')
Invoke-KafiumDev -Command 'test' -Rest $args
