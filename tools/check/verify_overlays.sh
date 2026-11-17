#!/bin/bash
# Verify every verified C function of the overlays against the ROM, in one process and with a verdict cache, then rebuild every
# overlay file (tools/lib/build_ovl.py) and compare it with the ROM's. Run in WSL.
# Fails when a function does not match, or when an overlay of config/overlays/identical.txt is no longer identical to its file.
set -e
cd "$(dirname "$0")/../.."
. ~/mm-venv/bin/activate
python3 tools/check/verify_src.py overlays
python3 tools/lib/build_ovl.py all
