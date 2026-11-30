#!/usr/bin/env bash
# install.sh — set up a Claude Code "control room" on this machine.
#
#   ./install.sh [--hub-name NAME] [--permission-mode MODE] [--worker] [--no-boot]
#
# --worker: this machine only runs project sessions; the control room (hub) lives on another
#           machine. No hub folder, no hub memory.
#
# Safe to run again: it never overwrites a file you changed (it keeps a .bak copy when it
# replaces one of its own scripts) and never touches your projects.
set -euo pipefail

HUB_NAME=control-room
PERMISSION_MODE=default
BOOT=1
WORKER=0
while [ $# -gt 0 ]; do
  case "$1" in
    --hub-name) HUB_NAME="$2"; shift 2 ;;
    --permission-mode) PERMISSION_MODE="$2"; shift 2 ;;
    --no-boot) BOOT=0; shift ;;
    --worker) WORKER=1; shift ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 1 ;;
  esac
done
case "$PERMISSION_MODE" in default|acceptEdits|plan|auto|bypassPermissions) ;; *)
  echo "--permission-mode must be one of: default acceptEdits plan auto bypassPermissions" >&2; exit 1 ;;
esac

KIT=$(cd "$(dirname "$0")" && pwd)
CONF_DIR="$HOME/.config/claude-agents"
HUB_DIR="$HOME/$HUB_NAME"
say() { printf '\033[1m==> %s\033[0m\n' "$*"; }
note() { printf '    %s\n' "$*"; }
TODO=()

# copy SRC to DST; if DST exists and differs, keep DST.bak first
put() {
  local src=$1 dst=$2
  mkdir -p "$(dirname "$dst")"
  if [ -e "$dst" ] && ! cmp -s "$src" "$dst"; then cp -p "$dst" "$dst.bak"; note "kept your old $dst as $dst.bak"; fi
  cp "$src" "$dst"
}
# copy SRC to DST only if DST does not exist yet
put_once() {
  local src=$1 dst=$2
  mkdir -p "$(dirname "$dst")"
  if [ -e "$dst" ]; then note "exists, left as is: $dst"; else cp "$src" "$dst"; note "created $dst"; fi
}

say "Checking what is needed"
missing=()
for c in tmux python3 git; do command -v "$c" >/dev/null || missing+=("$c"); done
[ "$BOOT" = 1 ] && { command -v systemctl >/dev/null || missing+=(systemctl); }
if [ ${#missing[@]} -gt 0 ]; then
  echo "Missing: ${missing[*]}. On Debian/Ubuntu: sudo apt install ${missing[*]/systemctl/systemd}" >&2; exit 1
fi
if [ ! -x "$HOME/.local/bin/claude" ]; then
  if command -v claude >/dev/null; then
    TODO+=("Claude Code is installed at $(command -v claude), not ~/.local/bin/claude. Set CLAUDE_BIN in $CONF_DIR/config.")
  else
    TODO+=("Install Claude Code:  curl -fsSL https://claude.ai/install.sh | bash")
  fi
fi

say "Installing the scripts in ~/.local/bin"
put "$KIT/bin/claude-tmux" "$HOME/.local/bin/claude-tmux"
put "$KIT/bin/claude-agents" "$HOME/.local/bin/claude-agents"
chmod +x "$HOME/.local/bin/claude-tmux" "$HOME/.local/bin/claude-agents"

say "Writing the settings in $CONF_DIR"
mkdir -p "$CONF_DIR"
if [ -f "$CONF_DIR/config" ]; then
  sed -i "s/^HUB_NAME=.*/HUB_NAME=$HUB_NAME/; s/^PERMISSION_MODE=.*/PERMISSION_MODE=$PERMISSION_MODE/" "$CONF_DIR/config"
  grep -q '^ROLE=' "$CONF_DIR/config" || echo "ROLE=$([ "$WORKER" = 1 ] && echo worker || echo hub)" >> "$CONF_DIR/config"
  grep -q '^OTHER_HOSTS=' "$CONF_DIR/config" || echo 'OTHER_HOSTS=""' >> "$CONF_DIR/config"
  note "updated $CONF_DIR/config"
else
  cat > "$CONF_DIR/config" <<EOF
# claude-control-room settings (read by claude-tmux and agentctl.py)
# HUB_NAME: the control-room folder in your home; its session is never stopped by cleanup.
HUB_NAME=$HUB_NAME
# PERMISSION_MODE for every session: default | acceptEdits | plan | auto | bypassPermissions
# bypassPermissions lets Claude run any command without asking. Only use it on a machine
# that is dedicated to Claude and holds nothing you can't lose.
PERMISSION_MODE=$PERMISSION_MODE
CLAUDE_BIN=\$HOME/.local/bin/claude
# ROLE: hub (runs the control room) or worker (project sessions only).
ROLE=$([ "$WORKER" = 1 ] && echo worker || echo hub)
# OTHER_HOSTS: ssh targets of the other machines of this setup (space-separated, e.g. "kc@pc2"),
# so agentctl.py can show and manage their sessions too. Each needs the kit installed.
OTHER_HOSTS=""
EOF
  note "created $CONF_DIR/config"
fi
if [ ! -f "$CONF_DIR/projects.txt" ]; then
  cat > "$CONF_DIR/projects.txt" <<'EOF'
# One project directory per line. New projects are added here automatically the first time
# you run `claude-tmux` in them; `claude-agents remove DIR` takes one out.
# The boot service (systemctl --user status claude-agents) starts a tmux session cc-<dirname>
# running `claude remote-control` for each line. Each session uses ~300 MB RAM.
EOF
fi
if [ "$WORKER" = 1 ]; then
  say "Worker machine: no control room here (it runs on another machine)"
else
  grep -qxF -e "$HUB_DIR" -e "~/$HUB_NAME" "$CONF_DIR/projects.txt" || { echo "$HUB_DIR" >> "$CONF_DIR/projects.txt"; note "registered $HUB_DIR"; }

  say "Creating the control room in $HUB_DIR"
  mkdir -p "$HUB_DIR/out"
  put_once "$KIT/templates/hub/CLAUDE.md" "$HUB_DIR/CLAUDE.md"
  MEM="$HOME/.claude/projects/$(printf '%s' "$HUB_DIR" | sed 's/[^A-Za-z0-9]/-/g')/memory"
  for f in "$KIT"/templates/memory/*.md; do put_once "$f" "$MEM/$(basename "$f")"; done
fi

say "Installing the agent-machine skill"
put "$KIT/skills/agent-machine/SKILL.md" "$HOME/.claude/skills/agent-machine/SKILL.md"
put "$KIT/skills/agent-machine/scripts/agentctl.py" "$HOME/.claude/skills/agent-machine/scripts/agentctl.py"

if [ "$BOOT" = 1 ]; then
  say "Starting the sessions at boot (systemd user service)"
  put "$KIT/systemd/claude-agents.service" "$HOME/.config/systemd/user/claude-agents.service"
  systemctl --user daemon-reload
  systemctl --user enable claude-agents.service >/dev/null 2>&1 && note "enabled claude-agents.service"
  if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != yes ]; then
    if loginctl enable-linger "$USER" 2>/dev/null || sudo -n loginctl enable-linger "$USER" 2>/dev/null; then
      note "turned on linger: sessions start at boot even before you log in"
    else
      TODO+=("Let sessions start at boot without logging in:  sudo loginctl enable-linger $USER")
    fi
  fi
fi

say "Done"
[ -f "$HOME/.claude/.credentials.json" ] || TODO+=("Log in to Claude once: run  claude  in a terminal and follow the login steps (a claude.ai Pro/Max/Team/Enterprise account).")
if [ "$WORKER" = 1 ]; then
  TODO+=("On the hub machine, add this one to OTHER_HOSTS in ~/.config/claude-agents/config (e.g. $USER@$(hostname -s)) and give the hub an ssh key to it.")
else
  TODO+=("Start everything:  claude-agents start   (or reboot). Then open the Claude app (Code tab): the hub shows up as $(hostname -s)-$HUB_NAME within a minute.")
fi
[ "$WORKER" = 1 ] || TODO+=("Edit $HUB_DIR/CLAUDE.md and tell Claude who you are (section 'About the owner').")
TODO+=("Add a project:  claude-tmux ~/path/to/project --detach   It starts now and at every boot.")
echo; echo "Next steps:"; i=1; for t in "${TODO[@]}"; do echo "  $i. $t"; i=$((i+1)); done
