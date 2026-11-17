#!/usr/bin/env python3
"""The long searches that the daily round gives what is left of its time. Run in WSL (venv).
usage: deep.py run --budget S [--per S=600] [--max-start 3]     the near misses, a long search each (mutations with the flag grid, then the permuter)
       deep.py refnear --budget S [--chunk 25]                  ref_import.py near --overlays, a chunk of overlays per round, again when the reference changes
       deep.py status                                           the rotation state
`run`: the near misses are the drafts that a closer sweep gave up on with a start score of at most --max-start (build/close/sweep_*.log). Every round
takes the next ones in a rotation kept in build/deep_state.json ({"seg fn": {"last", "best", "secs", "tries"}}): never searched first (closest first),
then the one searched longest ago, so each near miss gets hours of search over the days instead of 25 s once. A function gets --per seconds:
a quarter for the mutations of close.py (with the flag grid and a new seed every time), the rest for the permuter; a win is filed like a sweep's.
`refnear`: build/refnear_state.json keeps the overlays already paired for the current reference (its commit and our include/mm); a new reference or new
headers start the list again. The drafts it writes go to the wip folders, where the closer and `run` find them.
Prints `deep: N won of M searched` / `refnear: ...` for the summary of the round."""
import json, re, subprocess, sys, time, types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(d) for d in Path(__file__).resolve().parents[1].glob("*/") if d.name != "vendor"]
STATE = ROOT / "build" / "deep_state.json"
REFNEAR = ROOT / "build" / "refnear_state.json"


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save(path, d):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, sort_keys=True))
    tmp.replace(path)


def candidates(max_start: float) -> dict:
    """{"seg fn": start score} of the drafts a sweep gave up on (`best`) with a start score of at most max_start, last line of each wins."""
    out = {}
    for log in sorted((ROOT / "build" / "close").glob("sweep_*.log")):
        for line in log.read_text(errors="replace").splitlines():
            f = line.split()
            if len(f) >= 5 and f[2] == "start":
                key = f"{f[0]} {f[1]}"
                try:
                    score = float(f[3])
                except ValueError:
                    continue
                if f[4] == "best" and score <= max_start:
                    out[key] = score
                else:
                    out.pop(key, None)   # matched, or out of range now
    return out


def pick(state: dict, cands: dict) -> list:
    """The order of the rotation: never searched first (closest first), then the one searched longest ago; a won function is left out."""
    live = [k for k in cands if not state.get(k, {}).get("won")]
    return sorted(live, key=lambda k: (k in state, state.get(k, {}).get("last", 0), cands[k], k))


def cmd_run(budget: float, per: float, max_start: float):
    import close
    cands = candidates(max_start)
    drafts = {}
    for spec in ("code", "boot", "0000-9999"):
        for seg, fn, path in close.drafts(spec):
            drafts[f"{seg} {fn}"] = path
    state = load(STATE)
    order = [k for k in pick(state, cands) if k in drafts and not close.dest(*k.split()).exists()]
    stats, won, done, t_end = close.Stats(), 0, 0, time.time() + budget
    for key in order:
        left = t_end - time.time()
        if left < min(per, 120):
            break
        seg, fn = key.split()
        secs = min(per, left)
        s = state.setdefault(key, {"best": cands[key], "secs": 0, "tries": 0})
        a = types.SimpleNamespace(time=secs * 0.25, cands=20000, beam=5, per_node=140, seed=s["tries"] + 1, permute=int(secs * 0.75),
                                  permute_max=max_start + 0.6, grid=True, explore=True, retry=True)
        t0 = time.time()
        try:
            status, steps = close.run_target(seg, fn, drafts[key].read_text().replace("\r", ""), a, stats, log=lambda m: None)
        except Exception as e:   # one function must not stop the rotation
            status, steps = f"error {type(e).__name__}", None
        s.update(last=time.time(), secs=s["secs"] + round(time.time() - t0), tries=s["tries"] + 1)
        m = re.match(r"best ([\d.]+)", status)
        if m:
            s["best"] = min(s["best"], float(m.group(1)))
        line = f"{key} deep {status}"
        if steps is not None:
            s["won"] = True
            won += 1
            line += "  " + " > ".join(steps) + "  promote: " + " ".join(map(str, close.promote(seg, fn, (close.WINS / seg / f"{fn}.c").read_text())))
        done += 1
        save(STATE, state)   # after every function: a round killed loses nothing
        print(line, flush=True)
    print(f"deep: {won} won of {done} searched ({len(order)} near misses in the rotation)")


def ref_key() -> str:
    ref = subprocess.run(["git", "-C", str(ROOT / "build/ref/mm"), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    ours = subprocess.run(["git", "-C", str(ROOT), "ls-tree", "-r", "HEAD", "include/mm"], capture_output=True, text=True).stdout
    import hashlib
    return hashlib.sha1((ref + ours).encode()).hexdigest()[:16]


def cmd_refnear(budget: float, chunk: int):
    if not (ROOT / "build/ref/mm").is_dir():
        print("refnear: no reference clone (build/ref/mm)")
        return
    key, st = ref_key(), load(REFNEAR)
    if st.get("key") != key:
        st = {"key": key, "done": []}
    idxs = [l.split()[0] for l in (ROOT / "config/overlays/list.txt").read_text().splitlines() if l.strip() and not l.startswith("#")]
    todo = [i for i in idxs if i not in st["done"]]
    t_end, n = time.time() + budget, 0
    while todo and time.time() + 60 < t_end:
        part, todo = todo[:chunk], todo[chunk:]
        r = subprocess.run([sys.executable, str(ROOT / "tools/search/ref_import.py"), "near", "--overlays", "--only", ",".join(part)],
                           capture_output=True, text=True, timeout=max(60, t_end - time.time()))
        if r.returncode:
            print(f"refnear: chunk {part[0]}..{part[-1]} failed: {(r.stderr or r.stdout).strip()[-200:]}")
            break
        st["done"] += part
        n += len(part)
        save(REFNEAR, st)
    print(f"refnear: {n} overlays paired this round, {len(st['done'])} of {len(idxs)} for this reference")


def main():
    args = sys.argv[1:]
    num = lambda k, d: float(args[args.index(k) + 1]) if k in args else d
    if args[:1] == ["run"]:
        cmd_run(num("--budget", 0), num("--per", 600), num("--max-start", 3))
    elif args[:1] == ["refnear"]:
        try:
            cmd_refnear(num("--budget", 0), int(num("--chunk", 25)))
        except subprocess.TimeoutExpired:
            print("refnear: out of time, the chunk is done again next round")
    elif args[:1] == ["status"]:
        st = load(STATE)
        for k, v in sorted(st.items(), key=lambda kv: -kv[1].get("secs", 0)):
            print(f"{k:28} best {v.get('best')}  {v.get('secs', 0) / 60:6.0f} min  {v.get('tries', 0)} tries{'  WON' if v.get('won') else ''}")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
