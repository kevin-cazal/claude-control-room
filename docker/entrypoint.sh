#!/usr/bin/env bash
# Container start: (re)install the kit into the home volume, wait for a Claude login,
# start every registered session, and stop them cleanly when the container stops.
set -u
/opt/claude-control-room/install.sh --no-boot --hub-name "$HUB_NAME" --permission-mode "$PERMISSION_MODE" \
  | sed -n '/^Next steps/,$!p' | grep -v '^    exists'

if [ ! -f "$HOME/.claude/.credentials.json" ]; then
  echo
  echo "Not logged in to Claude yet. In another terminal run:"
  echo "    docker exec -it control-room claude      (or your container's name)"
  echo "log in, then type /exit. The sessions start by themselves right after."
  until [ -f "$HOME/.claude/.credentials.json" ]; do sleep 5; done
  echo "Logged in."
fi

trap 'echo "stopping sessions"; claude-agents stop; exit 0' TERM INT
claude-agents start
echo "Control room running. In the Claude app (Code tab) it shows up as $(hostname -s)-$HUB_NAME."
while :; do sleep 3600 & wait $!; done
