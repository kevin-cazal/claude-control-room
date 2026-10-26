#!/usr/bin/env bash
# uninstall.sh — stop the sessions and remove what install.sh added.
# Keeps your projects, the control-room folder, Claude's memory and transcripts, and
# ~/.config/claude-agents (your project list). Delete those yourself if you want them gone.
set -u
claude-agents stop 2>/dev/null || true
systemctl --user disable --now claude-agents.service 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/claude-agents.service" "$HOME/.local/bin/claude-tmux" "$HOME/.local/bin/claude-agents"
rm -rf "$HOME/.claude/skills/agent-machine"
systemctl --user daemon-reload
echo "Removed. Kept: ~/.config/claude-agents, your control-room folder, ~/.claude/projects."
