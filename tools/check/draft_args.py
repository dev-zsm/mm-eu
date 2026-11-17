#!/usr/bin/env python3
"""List the unmatched drafts whose calls pass fewer arguments than the assembly shows. Run in WSL (venv).
usage: draft_args.py <code|boot|ovlAAAA-BBBB|ovlNNNN> ... [--max-size HEX=0x600] [-v]
For every unmatched draft (src/<seg>/wip, the overlays' wip folders, the m2c drafts of build/auto_drafts) it reads the assembly of the function
(tools/lib/callargs.py: a0-a3 set before each `jal`, the stores to 0x10..0x1C($sp)) and the calls of the draft, and reports each call that has fewer
arguments in the draft than in the assembly: m2c leaves out the first argument when a0 passes through, and the arguments on the stack. The closer
mutator `callargs` (tools/search/close_mut.py) adds them."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(d) for d in Path(__file__).resolve().parents[1].glob("*/") if d.name != "vendor"]
import callargs  # noqa: E402
import close  # noqa: E402
import match  # noqa: E402


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    verbose = "-v" in sys.argv
    total = bad = calls = 0
    for spec in args:
        for seg, fn, path in close.drafts(spec if spec in ("code", "boot") else spec.replace("ovl", "")):
            try:
                if len(match.original(seg, fn)[0]) > 0x600:
                    continue
                text = path.read_text().replace("\r", "")
                tg = close.Target(seg, fn)
                try:
                    name = tg.defined(text)
                finally:
                    tg.cleanup()
                found = callargs.mismatches(seg, fn, text, name)
            except Exception as e:   # a draft that does not parse, a missing function
                print(f"? {seg} {fn}: {type(e).__name__}: {e}", file=sys.stderr)
                continue
            total += 1
            if found:
                bad += 1
                calls += len(found)
                print(f"{seg} {fn}: " + "; ".join(f"{c} #{k + 1}: {have} args in the draft, {want} in the asm {a}" for c, k, have, want, a in found), flush=True)
            elif verbose:
                print(f"ok {seg} {fn}")
    print(f"{total} drafts, {bad} with calls that pass fewer arguments than the assembly ({calls} calls)")


if __name__ == "__main__":
    main()
