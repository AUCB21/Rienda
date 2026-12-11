#!/usr/bin/env bash
# One-shot launcher (Git Bash): Python deps, UI build, agent, app window. Needs python, node, Docker Desktop.
# Only the agent starts here: the model and the search engine (Docker + SearXNG) are started from the UI. Closing the app window stops the agent (logs: etc/agent.log).
set -euo pipefail
cd "$(dirname "$0")"
PY=.venv/Scripts/python
URL=http://127.0.0.1:8000

[ -x "$PY" ] || python -m venv .venv
if [ requirements.txt -nt .venv/.installed ]; then # reinstall only when requirements.txt changed
  "$PY" -m pip install -q -r requirements.txt
  touch .venv/.installed
fi

cd web
[ package-lock.json -nt node_modules/.package-lock.json ] && npm ci
if [ ! -f dist/index.html ] || [ -n "$(find src public index.html package.json vite.config.ts -newer dist/index.html -print -quit)" ]; then
  npm run build
fi
cd ..

# the app window: its own Edge profile, so msedge keeps running until the window closes (and gets its own taskbar icon)
EDGE="/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
[ -x "$EDGE" ] || { echo "Edge not found: $EDGE" >&2; exit 1; }
app() { "$EDGE" --app="$URL" --start-maximized --user-data-dir="$(cygpath -w "$PWD/.edge-profile")" --no-first-run || true; }

if curl -sf --connect-timeout 0.1 -o /dev/null "$URL"; then app; exit; fi # agent already running: just open another window
mkdir -p etc
"$PY" backend/main.py >> etc/agent.log 2>&1 & # append: the last session's start/quit/exit lines survive a relaunch
for _ in $(seq 300); do curl -sf --connect-timeout 0.1 -o /dev/null "$URL" && break; sleep 0.1; done
curl -sf --connect-timeout 0.5 -o /dev/null "$URL" || { echo "agent didn't start: see etc/agent.log" >&2; exit 1; }
app # blocks until the window is closed
curl -s -X POST "$URL/api/quit" > /dev/null || true
wait
