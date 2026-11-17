#!/bin/bash
# Unattended daily run, no agent needed. In WSL:  tools/run/daily.sh [hours=3]
#   1. permuter over every boot, code and overlay draft (the overlay ones: wip files and m2c drafts of what the passes missed), closest to a match first
#   2. overlays: the m2c draft of every function is tried (tools/search/overlay_auto.py), then the mechanical recipes, then promoted
#   2b. the functions of the reference that compile to the bytes of the ROM (tools/search/ref_import.py), code and overlays; then a chunk of
#       `ref_import.py near --overlays` (drafts paired with the reference by position, again whenever the reference or include/mm changes)
#   2c. the closer over the near misses (skips what the current mutators already tried), then, with all the time that is left but what the final
#       check needs, the deep phase: a long search (mutations with the flag grid, then the permuter) on each near miss of start score <= 3 in
#       turn (tools/search/deep.py, rotation in build/deep_state.json), so the round never ends early while something can still be tried
#   3. what matched is tidied into src/, then names, srcsort and the full check (tools/search/wave_finish.sh)
#   4. only if the check passed: commit and push (set -e stops everything before that otherwise)
# After every step above the work is checked against the ROM with the headers as they are now (checkpoint): a function that no longer
# compiles or matches goes back to wip/, a step that breaks more than a few is dropped whole, and what holds is committed at once, so a
# check that fails at the end costs the last step, not the three hours (the commits are squashed into one when the final check passes).
# Environment: NO_PUSH=1 commits without pushing, NO_COMMIT=1 leaves the result in the working tree.
# Runs at the lowest priority and refuses to start twice. Log: build/daily.log
set -e
cd "$(dirname "$0")/../.."
exec 9>build/daily.lock
flock -n 9 || { echo "daily.sh already running"; exit 0; }
. ~/mm-venv/bin/activate
export PYTHONUNBUFFERED=1
renice -n 19 $$ > /dev/null 2>&1 || true
hours="${1:-3}"
t0=$(date +%s)
python3 tools/check/selftest.py   # a broken tool stops the round before it spends hours

# another machine may have pushed. The fetch URL may need credentials the machine does not have (https on a private repository): then the push URL
# (ssh, which the push already uses) is tried; a round that cannot fetch says so in build/rounds.log instead of running old tools for days
fetched=1
git fetch -q 2>/dev/null || git fetch -q "$(git remote get-url --push origin)" "+refs/heads/main:refs/remotes/origin/main" || fetched=
[ -n "$fetched" ] && { python3 tools/run/clear_untracked.py origin/main; python3 tools/run/rebase_ours.py origin/main; } || true
summary=""   # new C functions kept by each step: build/round_summary.txt, appended to the line of the round in build/rounds.log
trap 'echo "$(date -Is) wins:${summary:- (no step finished)}" >> build/rounds.log' EXIT   # one summary line per round, whatever forever.sh does
[ -n "$fetched" ] || { echo "FETCH FAILED: this round runs the tools of $(git log -1 --format='%h %cr')"; summary=" fetch=FAILED"; echo "wins:$summary" > build/round_summary.txt; }
python3 tools/lib/names.py code --apply-src > /dev/null
python3 tools/check/quarantine.py code
python3 tools/check/quarantine.py boot
python3 tools/search/ref_import.py heal > /dev/null || echo "heal failed: the round goes on (an import must never stop it)"   # links the code segment, and deletes the untracked files (left by a failed import) that keep it from linking
python3 tools/lib/build_seg.py boot build/boot.bin > /dev/null

base=$(git rev-parse HEAD)
git ls-files -o --exclude-standard src include config > build/daily.untracked   # files that are not the round's: never committed, never deleted
lost_functions() {   # the C functions of the last commit that the staged tree no longer has as C (deleted, or moved to a wip folder)
    { git diff --cached -M --name-only --diff-filter=D -- src | grep '\.c$' | grep -v '/wip/'
      git diff --cached -M --name-status --diff-filter=R -- src | awk '$2 !~ /\/wip\// && $3 ~ /\/wip\// {print $2}'; } || true
}
drop_step() {
    echo "step '$1' $2: dropped"
    summary="$summary $1=$3"; echo "wins:$summary" > build/round_summary.txt
    git reset -q --hard HEAD
    git ls-files -o --exclude-standard src include config | grep -vxFf build/daily.untracked | tr '\n' '\0' | xargs -0 -r rm -f
}
checkpoint() {
    if [ -n "${NO_COMMIT:-}" ]; then   # nothing is committed or reverted: the functions that fail only go back to wip
        for s in code boot overlays; do python3 tools/check/quarantine.py $s; done
    elif python3 tools/check/quarantine.py code --max 20 && python3 tools/check/quarantine.py boot --max 20 \
        && python3 tools/check/quarantine.py overlays --max 40; then
        git add -A -- src include config
        xargs -r -d '\n' git reset -q -- < build/daily.untracked
        # regression guard: a function that matched before the step must still be C after it (the quarantine of the step moved it to wip)
        lost=$(lost_functions)
        if [ -n "$lost" ]; then
            drop_step "$1" "lost $(echo "$lost" | wc -l) matched functions ($(echo "$lost" | xargs -n1 basename | head -n 5 | tr '\n' ' '))" regressed
            return
        fi
        summary="$summary $1=$(git diff --cached --name-only --diff-filter=A -- src | grep '\.c$' | grep -vc '/wip/' || true)"
        echo "wins:$summary" > build/round_summary.txt
        git diff --cached --quiet || git commit -q -m "daily: $1"
    else
        drop_step "$1" "broke the check" dropped
    fi
}

nice -n 19 python3 tools/search/permute_list.py --auto --hours "$(awk -v h="$hours" 'BEGIN { print h * 0.6 }')"   # 60%: it takes all it is given, and the closer below lives on what is left
python3 tools/search/tidy_perm.py code
python3 tools/search/tidy_perm.py boot
for d in build/perm_wins/ovl*/; do if [ -d "$d" ]; then python3 tools/search/tidy_perm.py "$(basename "$d")"; fi; done   # the overlays win too: one folder each
checkpoint permuter

nice -n 19 python3 tools/search/overlay_auto.py run 0x400 "${MM_JOBS:-$(nproc)}"
nice -n 19 python3 tools/search/overlay_auto.py recipes 0x200 "${MM_JOBS:-$(nproc)}"
python3 tools/search/overlay_auto.py promote
checkpoint overlays
python3 tools/signatures/retype.py config/overlays/signatures.txt   # type the actor handlers that just matched (kept only if they still match)
for seg in boot code overlays; do python3 tools/signatures/sig_header.py $seg --apply; done   # prototypes of the new functions into the headers, sources switched to them (kept only if they still match)
checkpoint "signatures"   # a header that breaks the files that include it is dropped here, with its step

# what the reference compiles to the bytes of the functions the passes above have just found: a new name or a new match makes more of its
# functions pairable. Each function is checked before it is kept; a failure here only skips this step. The first round clones it (NO_REF=1: skip).
if [ -z "${NO_REF:-}" ]; then
    { [ -d build/ref/mm ] || python3 tools/search/ref_import.py vendor; } && python3 tools/search/ref_import.py run && python3 tools/search/ref_import.py run overlays \
        || echo "reference import skipped"
    checkpoint refimport
    # a chunk of overlays paired with the reference by position (drafts to wip/, for the closer below and the deep phase), up to a quarter of what is left
    left=$(awk -v h="$hours" -v t0="$t0" -v now="$(date +%s)" 'BEGIN { l = (h * 3600 - (now - t0)) / 4; print (l > 2400 ? 2400 : int(l)) }')
    [ "$left" -ge 120 ] && { timeout $((left + 300)) nice -n 19 python3 tools/search/deep.py refnear --budget "$left" | tail -n 3 || echo "refnear: stopped"; }
    checkpoint refnear
fi

# what is left of the time budget goes to the adaptive closer (tools/search/close.py) over the near misses, closest first: code, boot, then the
# overlays, each with an equal share of what remains. The match server is used when it starts on this machine, else the compiles run in
# the process. A win is filed in src/ only after match.py and the style rules agree; wave_finish below checks everything again. NO_CLOSE=1: skip.
if [ -z "${NO_CLOSE:-}" ]; then
    python3 tools/fast/client.py stats > /dev/null 2>&1 || export MM_CLOSE_INPROC=1
    export MM_JOBS="${MM_JOBS:-$(nproc)}"
    specs=(code boot 0000-9999)
    for i in 0 1 2; do
        left=$(awk -v h="$hours" -v t0="$t0" -v now="$(date +%s)" -v n=$((3 - i)) 'BEGIN { l = (h * 3600 - (now - t0)) / n; print (l > 0 ? int(l) : 0) }')
        [ "$left" -ge 60 ] || break
        timeout "$left" nice -n 19 python3 tools/search/close.py sweep "${specs[$i]}" --time 25 --skip-tried || echo "closer on ${specs[$i]}: stopped"
    done
    python3 tools/search/close.py learn > /dev/null || true   # the wins of this round join config/search/close_stats.json
    checkpoint closer
    # all the time that is left, but 20 minutes for the final check, goes to the deep phase (it stops by itself when no near miss is left)
    left=$(( ${hours%.*} * 3600 - $(date +%s) + t0 - 1200 ))
    if [ "$left" -ge 300 ]; then
        timeout $((left + 600)) nice -n 19 python3 tools/search/deep.py run --budget "$left" --per 600 | tee -a build/deep.log | tail -n 1 || echo "deep: stopped"
        python3 tools/search/close.py learn > /dev/null || true
        checkpoint deep
    fi
fi

QUARANTINE=1 bash tools/search/wave_finish.sh   # fails here, so nothing below runs, if a segment differs from the ROM or a style rule breaks
# (the checkpoints stay committed then: tools/run/forever.sh resets to HEAD, and tools/run/push.sh checks and pushes them)
git reset -q --soft "$base"   # the check passed: one commit for the round, below

[ -n "${NO_COMMIT:-}" ] && exit 0
git add README.md docs/PROGRESS.md config/search/close_stats.json config/overlays/identical.txt include src/boot src/code src/overlays
# the counters of docs/PROGRESS.md and README.md change with every check, and the statistics of the closer with every try: a round that found
# no function is not worth a commit (the statistics go with the next one that has)
if ! git diff --cached --name-only | grep -qv '^\(README.md\|docs/PROGRESS.md\|config/search/close_stats.json\)$'; then
    git reset -q README.md docs/PROGRESS.md config/search/close_stats.json; git checkout -q -- README.md docs/PROGRESS.md config/search/close_stats.json
    echo "nothing new today"; exit 0
fi
git commit -q -m "daily run: more verified functions

Found by the permuter and the automatic passes. make check: boot, code and overlays identical to the ROM, style rules OK."
git log -1 --format='committed %h %s'
bash tools/run/push.sh
