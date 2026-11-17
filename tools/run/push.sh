#!/bin/bash
# Push the local commits of a round. In WSL:  tools/run/push.sh
# Several machines may run tools/run/forever.sh on the same repository. When the push is refused because another one pushed first,
# the local commits go on top of the new origin/main (on a conflict the other side wins), the whole tree is checked again against
# the ROM and the progress counters are refreshed.
# Nothing is ever dropped: when the push, the rebase or the check of the merged tree fails, the commits of the round are pushed to a side
# branch `vps/round-<date>` (logged in build/rounds.log) and stay local, so the next round rebases them on the newer main and pushes them then.
cd "$(dirname "$0")/../.."
[ -n "${NO_PUSH:-}" ] && exit 0
park() {   # $1: why. The round's commits go to a side branch; HEAD keeps them for the next try
    local branch="vps/round-$(date -u +%Y%m%d-%H%M)"
    git rebase --abort 2>/dev/null
    if git push -q origin "HEAD:refs/heads/$branch" 2>&1; then
        echo "$(date -Is) PARKED $(git rev-parse --short HEAD) on $branch: $1" | tee -a build/rounds.log
    else
        echo "$(date -Is) NOT PUSHED $(git rev-parse --short HEAD), kept local only: $1" | tee -a build/rounds.log
    fi
    exit 1
}
for try in 1 2 3; do
    out=$(git push -q 2>&1) && exit 0
    echo "push refused: $(echo "$out" | tail -n 2 | tr '\n' ' ')"
    git fetch -q || park "git fetch failed"
    git merge-base --is-ancestor origin/main HEAD && { sleep 30; continue; }   # nothing to rebase: the push failed for another reason, try again
    python3 tools/run/clear_untracked.py origin/main   # files a failed round left untracked that origin/main has now stop the rebase
    python3 tools/run/rebase_ours.py origin/main || park "the rebase on origin/main failed"
    if ! bash tools/search/wave_finish.sh > /dev/null 2>&1; then
        park "the merged tree does not pass the check"
    fi
    git add README.md docs/PROGRESS.md
    git diff --cached --quiet || git commit -q --amend --no-edit
done
park "the push was refused three times"
