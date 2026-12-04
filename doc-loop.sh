#!/usr/bin/env bash
# Runs opencode in short sessions: one fresh session per PLAN.md item.
# Usage: ./doc-loop.sh /path/to/repo [--pre-manual]
#   default       developer docs   (agent doc,        state in docs/_doc/dev/)
#   --pre-manual  user pre-manual  (agent pre-manual, state in docs/_doc/manual/)
# Optional variables:
#   STRATA_URL   (default http://127.0.0.1:8080)
#   STRATA_KEY   (api_key from the strata json; default: $STRATA_API_KEY)
#   RESTART_CMD  (e.g. "systemctl --user restart strata") — used if the server goes down
#   ITEM_TIMEOUT (default 45m)
#   MAX_STALL    (default 3) — consecutive attempts without progress before giving up
#   DOC_MODEL    (default strata/qwen3.8-flash-next-iq2_xs) — always passed to opencode;
#                e.g. DOC_MODEL=strata/inkling-2-mini-sq-20. Only strata/ and lmstudio/ run.
#   DOC_EXTRA    extra instructions added to every session's prompt (e.g. "Prefer short tables")
#   DOC_COMMIT   1 = after each finished item, the loop commits docs/ (message in English;
#                never source code, never loop.log, never pushes). Default 0.
#   NOTES_MAX    (default 4000) — characters; above this, a session first shrinks NOTES.md
#   STRATA_LOG   (default none) — path to the Strata log, e.g. /opt/Strata/strata-iq2_xs.log,
#                when the loop runs on the Strata machine. If set, it must grow during
#                each session, otherwise the loop stops: opencode did not talk to Strata.
set -u

REPO="${1:?pass the repository folder}"
STRATA_URL="${STRATA_URL:-http://127.0.0.1:8080}"
ITEM_TIMEOUT="${ITEM_TIMEOUT:-45m}"
MAX_STALL="${MAX_STALL:-3}"
DOC_MODEL="${DOC_MODEL:-strata/qwen3.8-flash-next-iq2_xs}"
STRATA_LOG="${STRATA_LOG:-none}"
NOTES_MAX="${NOTES_MAX:-4000}"
DOC_EXTRA="${DOC_EXTRA:-}"
DOC_COMMIT="${DOC_COMMIT:-0}"

# Privacy guard: only a local model may receive the code.
case "$DOC_MODEL" in
  strata/*|lmstudio/*) ;;
  *) echo "DOC_MODEL=$DOC_MODEL is not a local provider. Refusing to run."; exit 3;;
esac
if [ "$STRATA_LOG" != none ] && [ ! -f "$STRATA_LOG" ]; then
  echo "STRATA_LOG not found: $STRATA_LOG (fix the path, or STRATA_LOG=none to skip the check)"; exit 3
fi
log_size() { [ "$STRATA_LOG" = none ] && echo 0 || stat -c %s "$STRATA_LOG"; }

if [ "${2:-}" = "--pre-manual" ]; then
  AGENT=pre-manual; STATE_DIR=docs/_doc/manual; PLAN_CMD=/doc-pre-manual-plan
else
  AGENT=doc; STATE_DIR=docs/_doc/dev; PLAN_CMD=/doc-plan
fi
PLAN="$REPO/$STATE_DIR/PLAN.md"
NOTES="$REPO/$STATE_DIR/NOTES.md"
LOG="$REPO/$STATE_DIR/loop.log"

cd "$REPO" || exit 1
[ -f "$PLAN" ] || { echo "Run $PLAN_CMD in opencode first."; exit 1; }

done_count() { grep -c '\[x\]' "$PLAN"; }
pending()    { grep -q '^- \[ \]' "$PLAN"; }

server_ok() {
  curl -sf -m 10 -H "Authorization: Bearer ${STRATA_KEY:-${STRATA_API_KEY:-}}" "$STRATA_URL/v1/models" >/dev/null
}

wait_server() {
  for i in $(seq 1 30); do
    server_ok && return 0
    if [ "$i" -eq 3 ] && [ -n "${RESTART_CMD:-}" ]; then
      echo "$(date '+%F %T') server down, restarting" | tee -a "$LOG"
      sh -c "$RESTART_CMD"
    fi
    sleep 20
  done
  return 1
}

PROMPT="Follow the \"Mandatory cycle\" from your instructions for ONE item.
Read $STATE_DIR/STATE.md, $STATE_DIR/PLAN.md and $STATE_DIR/NOTES.md first.
If STATE.md shows an item in progress, continue from the step it names without starting over.
When the item is done, update PLAN.md, STATE.md and NOTES.md and stop."
[ -n "$DOC_EXTRA" ] && PROMPT="$PROMPT
Extra instructions from the user: $DOC_EXTRA"
[ "$DOC_COMMIT" = 1 ] && PROMPT="$PROMPT
Do not run git yourself: the loop commits after the item."

ticked() { grep -oE '^- \[x\] [^ ]+' "$PLAN" | cut -d' ' -f3 | sort; }
commit_docs() {
  [ "$DOC_COMMIT" = 1 ] || return 0
  git rev-parse --is-inside-work-tree >/dev/null 2>&1 || { echo "DOC_COMMIT: not a git repository, skipping" | tee -a "$LOG"; return 0; }
  ids=$(comm -13 <(echo "$1") <(ticked) | tr '\n' ' ' | sed 's/ $//')
  git add -- docs
  git reset -q -- "$STATE_DIR/loop.log" 2>/dev/null
  git diff --cached --quiet -- docs && return 0
  scope=dev; [ "$AGENT" = pre-manual ] && scope=manual
  if git commit -q -m "docs($scope): ${ids:-progress} done by doc-loop" -- docs ":(exclude)$STATE_DIR/loop.log"; then
    echo "$(date '+%F %T') committed: docs($scope): ${ids:-progress}" | tee -a "$LOG"
  else
    echo "$(date '+%F %T') DOC_COMMIT: git commit failed" | tee -a "$LOG"
  fi
}

DOCS_DIR=docs/dev; [ "$AGENT" = pre-manual ] && DOCS_DIR=docs/manual
NOTES_PROMPT="$STATE_DIR/NOTES.md is too long: it is read by every session. Shrink it.
1. Copy it to NOTES.md.bak in the same folder if no .bak exists yet.
2. For each item in it, open its doc in $DOCS_DIR/. Any bug, caveat or detail from
   NOTES.md that is missing there goes into that doc's Caveats section. Do not read source code.
3. Rewrite NOTES.md as the title, then ONE line per item, at most 150 characters:
   \`- <id>: <one-phrase summary> -> <doc path>\`, then a short Project-wide list.
   It must end under 60 lines and under $NOTES_MAX characters.
4. Do not touch PLAN.md or STATE.md. Stop."
notes_size() { [ -f "$NOTES" ] && wc -c <"$NOTES" || echo 0; }
notes_tries=0

stall=0
while pending; do
  if [ "$(notes_size)" -gt "$NOTES_MAX" ] && [ "$notes_tries" -lt 2 ]; then
    wait_server || { echo "Server did not come back. Stopping." | tee -a "$LOG"; exit 1; }
    notes_tries=$((notes_tries + 1))
    echo "$(date '+%F %T') NOTES.md has $(notes_size) characters, shrinking it" | tee -a "$LOG"
    timeout "$ITEM_TIMEOUT" opencode run --model "$DOC_MODEL" --agent "$AGENT" "$NOTES_PROMPT" </dev/null >>"$LOG" 2>&1
    echo "$(date '+%F %T') NOTES.md now has $(notes_size) characters" | tee -a "$LOG"
    [ "$(notes_size)" -le "$NOTES_MAX" ] && notes_tries=0
  fi
  wait_server || { echo "Server did not come back. Stopping." | tee -a "$LOG"; exit 1; }
  before=$(done_count)
  ticked_before=$(ticked)
  echo "$(date '+%F %T') new session (done: $before)" | tee -a "$LOG"

  slog=$(log_size)
  timeout "$ITEM_TIMEOUT" opencode run --model "$DOC_MODEL" --agent "$AGENT" "$PROMPT" </dev/null >>"$LOG" 2>&1
  if [ "$STRATA_LOG" != none ] && [ "$(log_size)" -eq "$slog" ]; then
    echo "$(date '+%F %T') STOP: Strata log did not change, opencode may be using another model" | tee -a "$LOG"
    exit 3
  fi

  after=$(done_count)
  if [ "$after" -gt "$before" ]; then
    stall=0
    commit_docs "$ticked_before"
  else
    stall=$((stall + 1))
    echo "$(date '+%F %T') no progress ($stall/$MAX_STALL)" | tee -a "$LOG"
    [ "$stall" -ge "$MAX_STALL" ] && { echo "Stuck on the same item. Check STATE.md." | tee -a "$LOG"; exit 2; }
  fi
done
echo "$(date '+%F %T') plan complete" | tee -a "$LOG"
