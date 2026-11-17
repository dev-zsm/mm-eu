#!/bin/bash
# Verify every verified C function of the overlays against the ROM, in one process and with a verdict cache, then rebuild every
# overlay file (tools/lib/build_ovl.py) and compare it with the ROM's. Run in WSL.
set -e
cd "$(dirname "$0")/../.."
. ~/mm-venv/bin/activate
python3 tools/check/verify_src.py overlays
# information for now: prints "overlay files rebuilt: N / 616 IDENTICAL to ROM" and the failures; does not fail the check
python3 tools/lib/build_ovl.py all || echo "build_ovl.py failed (information only)"
