# ADR-014 · One cross-platform dev tool behind the PowerShell scripts

Date: 2026-12-21 · Status: Accepted (Phase 1)

## Context
The brief requires `scripts/*.ps1` for Windows and equivalent commands elsewhere. Duplicating logic in PowerShell and Bash would drift.

## Decision
All logic lives in `scripts/kafium_dev.py` (Python standard library only). Each `.ps1` file is a three-line wrapper that finds Python 3.12+ (`py -3`, `python`, `python3`) and calls it. macOS/Linux run `python scripts/kafium_dev.py <command>`.

## Consequences
Same behaviour on every OS, testable in CI. Python 3.12+ is needed before setup (it is needed for the API anyway).
