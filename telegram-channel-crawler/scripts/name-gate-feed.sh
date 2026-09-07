#!/bin/bash
# Live "name -> verdict" feed for the crawler's name gate.  Ctrl-C to stop.
#   ./gatefeed.sh [trace-file]
#
# Two pieces of buffering have to be defeated or this prints nothing for minutes and then
# everything at once:
#   * `lms log stream` block-buffers when its stdout is not a terminal, so it writes to a file
#     and tail follows that.
#   * mawk buffers stdout into a pipe, hence `-W interactive`.
#
# The system prompt is replayed on every call and its examples contain "yes" and "no" dozens
# of times, so this keys strictly on the LAST user turn and on the output block.
TRACE="${1:-/tmp/name-gate-trace.log}"
: > "$TRACE"
~/.lmstudio/bin/lms log stream >> "$TRACE" 2>/dev/null &
trap 'kill %1 2>/dev/null' EXIT
sleep 1
tail -n +1 -F "$TRACE" 2>/dev/null | mawk -W interactive '
  /^type: llm\.prediction\.input/  { block="in";  seen_user=0; next }
  /^type: llm\.prediction\.output/ { block="out"; next }
  block=="in" && /<\|turn>user/ { seen_user=1; next }
  block=="in" && seen_user==1   { name=$0; sub(/<turn\|>.*$/, "", name); seen_user=0; next }
  block=="out" && /^(yes|no)$/  {
      if (name != "") {
          printf "%-46s %s\n", substr(name, 1, 46), ($0 == "yes" ? "CRAWL" : "skip")
          name=""
      }
  }
'
