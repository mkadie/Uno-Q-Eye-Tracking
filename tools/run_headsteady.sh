#!/bin/bash
# run_headsteady.sh LABEL [headsteady flags...]  -- on the DEV MACHINE.
# Waits for a spoken "go" (bench listener), runs bin/headsteady on the gaze
# board streaming its output, speaks every "CUE:" line, pulls the artifacts.
set -u
LABEL=${1:?label}; shift
BOARD=arduino@192.168.4.128; SAY=/home/arduino/dev/claude/bench-say.sh
HERE=$(cd "$(dirname "$0")/.." && pwd); HEARD=/tmp/bench-heard.log
wait_for_word(){ local word=$1 limit=$2 start; sleep 1.5; start=$(wc -l < $HEARD 2>/dev/null || echo 0); local t0=$(date +%s)
  while [ $(( $(date +%s) - t0 )) -lt "$limit" ]; do
    tail -n +$((start + 1)) $HEARD 2>/dev/null | grep -Ewv "no $word" | grep -Eqw "$word" && return 0; sleep 1; done; return 1; }
if [ -f $HEARD ] && pgrep -f "bench-listen.p[y]" >/dev/null; then
  $SAY "Head steadiness sitting $LABEL. When you are seated in front of the cameras, say the word: go."
  wait_for_word go 600 || { $SAY "I did not hear you. Skipping."; exit 2; }
fi
mkdir -p "$HERE/captures"
ssh $BOARD "cd ~/unoq-gaze-spike && export DISPLAY=:0 PYTHONUNBUFFERED=1 && bin/headsteady --label $LABEL $*" 2>&1 \
  | grep --line-buffered -v "Qt\|font" | tee "$HERE/captures/headsteady_$LABEL.log" | while IFS= read -r line; do
      case "$line" in
        CUE:*) $SAY "${line#CUE: }" ;;
        WAITGO:*) $SAY "${line#WAITGO: } Say go when you are ready."
                  if wait_for_word go 900; then $SAY "Starting."; else $SAY "No word heard in fifteen minutes, starting anyway."; fi
                  ssh $BOARD "touch /tmp/headsteady_go" ;;
        *) echo "$line" ;;
      esac; done
mkdir -p "$HERE/board_artifacts/headsteady"
scp -q $BOARD:unoq-gaze-spike/board_artifacts/headsteady.jsonl "$HERE/board_artifacts/headsteady.jsonl"
scp -q "$BOARD:unoq-gaze-spike/board_artifacts/headsteady/${LABEL}_frames.jsonl" "$HERE/board_artifacts/headsteady/"
echo "=== pulled board_artifacts/headsteady/${LABEL}_frames.jsonl"
