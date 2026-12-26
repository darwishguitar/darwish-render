#!/bin/bash
# save state on main, then append new videos to the orphan `out` branch (videos/ + upload.txt) — same as Ofek
# 4.12: "nothing new to commit" is success, not a failure (the run used to fail 8 times and exit 1)
set -u
git config user.name darwish-bot; git config user.email bot@darwishguitar.com
for i in 1 2 3 4 5; do
  git add state || true; git commit -qm "state $(date -u +%F-%T)" || break
  git push -q origin HEAD:main && break; git pull -q --rebase origin main
done
# 26.12: drop empty or broken videos so they are never published
for f in out/*.mp4; do [ -e "$f" ] || continue; { [ -s "$f" ] && { ! command -v ffprobe >/dev/null || ffprobe -v error "$f" >/dev/null 2>&1; }; } || rm -f "$f" "${f%.mp4}.json"; done
ls out/*.mp4 >/dev/null 2>&1 || { echo "nothing new"; exit 0; }
mkdir -p /tmp/o && cp out/* /tmp/o/
if ! git ls-remote --exit-code --heads origin out >/dev/null 2>&1; then
  git checkout -q --orphan out && git rm -rqf . && echo "# Darwish Guitar rendered videos" > README.md && touch upload.txt
  git add README.md upload.txt && git commit -qm "out init" && git push -q origin out
fi
for i in 1 2 3 4 5 6 7 8; do
  git fetch -q origin out && git checkout -q -f -B out origin/out
  mkdir -p videos && cp /tmp/o/* videos/
  for f in /tmp/o/*.mp4; do b=$(basename "$f" .mp4); grep -qx "$b" upload.txt 2>/dev/null || echo "$b" >> upload.txt; done
  git add videos upload.txt
  if git diff --cached --quiet; then echo "already published – nothing new"; exit 0; fi
  git commit -qm "videos $(date -u +%F-%T)" && git push -q origin out && { echo published; exit 0; }
  sleep $((RANDOM % 30 + 5))
done
exit 1
