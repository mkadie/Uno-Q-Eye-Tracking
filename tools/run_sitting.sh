#!/bin/bash
# run_sitting.sh LABEL [talker flags...]  -- runs ON THE DEV MACHINE.
#
# One head-movement sitting of the gaze talker on the gaze board, with the
# protocol SPOKEN through the dev machine's speakers (the subject is not
# watching a terminal), a fixed duration, a clean SIGTERM stop so the talker
# prints its offset report, and the recordings + log pulled back into
# captures/LABEL (gitignored: faces).
#
#   tools/run_sitting.sh A_still            # plain linear mapper
#   tools/run_sitting.sh B_headcomp --headcomp
#
# Protocol after calibration (spoken at the right moments):
#   0:00  head still, select every cell at least once
#   1:00  turn head ~20 deg LEFT, keep selecting
#   1:45  turn head ~20 deg RIGHT
#   2:30  lean IN ~10 cm
#   3:00  lean BACK ~10 cm
#   3:30  sit normally, select every cell once more
#   4:15  warning, 4:30 stop
set -u
LABEL=${1:?label}; shift
BOARD=arduino@192.168.4.128; REMOTE='~/unoq-gaze-spike'
SAY=/home/arduino/dev/claude/bench-say.sh
HERE=$(cd "$(dirname "$0")/.." && pwd)
DUR=${SITTING_SECONDS:-270}
M='$HOME/unoq-gaze-spike/talker/menus/base_fruitjam.menu'; S='$HOME/unoq-gaze-spike/talker'
HEARD=/tmp/bench-heard.log
wait_for_word(){ # wait_for_word WORD TIMEOUT_S  -- a NEW line in the listener log, counted from NOW.
  # Call it AFTER the spoken prompt has finished: the mic hears the speakers
  # too, and a prompt that says "go" would otherwise answer itself.
  local word=$1 limit=$2 start; sleep 1.5; start=$(wc -l < $HEARD 2>/dev/null || echo 0); local t0=$(date +%s)
  while [ $(( $(date +%s) - t0 )) -lt "$limit" ]; do
    if tail -n +$((start + 1)) $HEARD 2>/dev/null | grep -Eqw "^[0-9:]+ (.* )?$word( .*)?$" ; then
      tail -n +$((start + 1)) $HEARD | grep -Ewv "no $word" | grep -Eqw "$word" && return 0; fi
    sleep 1
  done; return 1
}
if [ -f $HEARD ] && pgrep -f "bench-listen.p[y]" >/dev/null; then
  $SAY "Sitting $LABEL. When you are seated in front of the cameras, say the word: go."
  wait_for_word go 600 || { $SAY "I did not hear you. Skipping sitting $LABEL."; exit 2; }
fi
$SAY "Starting sitting $LABEL. Calibration dots first. Sit still, look at each dot until it moves."
ssh $BOARD "cd $REMOTE; export DISPLAY=:0 PYTHONUNBUFFERED=1; rm -rf /tmp/sit_rec; nohup bin/talker --camera csi --quiet --menu $M --sounds $S --dwell 1.2 --points 9 --record /tmp/sit_rec --record-every 2 --record-cam $* > /tmp/sit_$LABEL.log 2>&1 &"
# wait for the fit line (calibration done) or an abort, up to 4 minutes
for i in $(seq 1 240); do
  sleep 1
  if ssh $BOARD "grep -q 'fitted\|aborted\|interrupted' /tmp/sit_$LABEL.log 2>/dev/null"; then break; fi
done
if ssh $BOARD "grep -q 'fitted' /tmp/sit_$LABEL.log"; then
  $SAY "Calibration done. The board is up. Head still: look at each cell until it selects, every cell at least once."
else
  $SAY "Calibration did not complete. Stopping this sitting."; ssh $BOARD "pkill -TERM -f '^python3 .*bin/talker'"; exit 1
fi
t0=$(date +%s)
cue(){ # cue SECONDS TEXT
  while [ $(( $(date +%s) - t0 )) -lt "$1" ]; do sleep 1; done; $SAY "$2"; }
cue  60 "Now turn your head about twenty degrees to the LEFT, keep it there, and keep selecting cells."
cue 105 "Now turn your head about twenty degrees to the RIGHT and keep selecting."
cue 150 "Face forward and lean IN about ten centimetres. Keep selecting."
cue 180 "Lean BACK about ten centimetres past normal. Keep selecting."
cue 210 "Sit normally again and select every cell once more."
cue $((DUR-15)) "Fifteen seconds left."
cue $DUR "Stopping. Thank you."
ssh $BOARD "pkill -TERM -f '^python3 .*bin/talker'; for i in 1 2 3 4 5 6 7 8 9 10; do pgrep -f '^python3 .*bin/talker' >/dev/null || break; sleep 1; done"
mkdir -p "$HERE/captures/$LABEL"
rsync -aq $BOARD:/tmp/sit_rec/ "$HERE/captures/$LABEL/" && scp -q $BOARD:/tmp/sit_$LABEL.log "$HERE/captures/$LABEL/talker.log" && ssh $BOARD "rm -rf /tmp/sit_rec"
echo "=== $LABEL report"; grep -v "Qt\|font\|^saved\|^\[say\]" "$HERE/captures/$LABEL/talker.log" | tail -16
