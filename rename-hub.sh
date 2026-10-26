#!/usr/bin/env bash
# rename-hub.sh OLD_NAME NEW_NAME
# Renames the control-room folder ~/OLD_NAME to ~/NEW_NAME and moves everything tied to the name:
# Claude's memory and transcripts for that folder, the project list, HUB_NAME in the config.
#
# It stops the hub's session first, so the conversation you run it from ends. To make that
# safe it runs itself in the background (systemd-run) after a 20 s delay; the new hub shows up
# in the Claude app as <hostname>-NEW_NAME about a minute later. Log: ~/.local/state/rename-hub.log
set -euo pipefail
OLD=${1:?usage: rename-hub.sh OLD_NAME NEW_NAME}; NEW=${2:?usage: rename-hub.sh OLD_NAME NEW_NAME}
CONF_DIR="$HOME/.config/claude-agents"
LOG="$HOME/.local/state/rename-hub.log"
enc() { printf '%s' "$1" | sed 's/[^A-Za-z0-9]/-/g'; }

[ -d "$HOME/$OLD" ] || { echo "no folder ~/$OLD" >&2; exit 1; }
[ -e "$HOME/$NEW" ] && { echo "~/$NEW already exists" >&2; exit 1; }

if [ "${RENAME_HUB_NOW:-}" != 1 ]; then
  mkdir -p "$(dirname "$LOG")"
  SELF=$(realpath "$0")
  systemd-run --user --quiet --collect --unit="rename-hub-$NEW" --on-active=20 \
    --setenv=RENAME_HUB_NOW=1 --setenv=PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin" \
    /bin/bash -c "'$SELF' '$OLD' '$NEW' >>'$LOG' 2>&1"
  echo "Scheduled: in 20 s the hub '$OLD' stops and comes back as '$NEW'. Log: $LOG"
  exit 0
fi

echo "$(date '+%F %T') rename $OLD -> $NEW"
tmux kill-session -t "=cc-$OLD" 2>/dev/null && echo "stopped cc-$OLD" || true
sleep 3
mv "$HOME/$OLD" "$HOME/$NEW" && echo "moved ~/$OLD to ~/$NEW"

P="$HOME/.claude/projects"; A="$P/$(enc "$HOME/$OLD")"; B="$P/$(enc "$HOME/$NEW")"
if [ -d "$A" ]; then
  if [ -e "$B" ]; then
    mkdir -p "$B/memory"; cp -rn "$A/." "$B/" && mv "$A" "$A.renamed-$(date +%s)"
    echo "merged $A into $B (old copy kept with a .renamed suffix)"
  else
    mv "$A" "$B" && echo "moved $A to $B"
  fi
fi

if [ -f "$CONF_DIR/projects.txt" ]; then
  sed -i "s#^$HOME/$OLD\$#$HOME/$NEW#; s#^~/$OLD\$#~/$NEW#" "$CONF_DIR/projects.txt"
  grep -qxF -e "$HOME/$NEW" -e "~/$NEW" "$CONF_DIR/projects.txt" || echo "$HOME/$NEW" >> "$CONF_DIR/projects.txt"
  echo "updated projects.txt"
fi
if [ -f "$CONF_DIR/config" ]; then
  if grep -q '^HUB_NAME=' "$CONF_DIR/config"; then sed -i "s/^HUB_NAME=.*/HUB_NAME=$NEW/" "$CONF_DIR/config"
  else echo "HUB_NAME=$NEW" >> "$CONF_DIR/config"; fi
  echo "HUB_NAME=$NEW in config"
fi

"$HOME/.local/bin/claude-tmux" "$HOME/$NEW" --detach
echo "$(date '+%F %T') done: the hub runs as cc-$NEW"
