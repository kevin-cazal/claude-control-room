---
name: control-room
description: "This folder is the machine's control room (hub); its own session must never be stopped from inside"
metadata:
  type: project
---

This folder is the control room set up by the claude-control-room kit. Every project on the
machine has its own Claude Code session (`claude-agents status`); this one handles the machine,
planning, files and the other sessions.

**Why:** one place to steer everything from a phone, without mixing it with project work.

**How to apply:** do machine housekeeping with the `agent-machine` skill, delegate project work
to the project's own session, and never stop this hub's own tmux session from inside it.
