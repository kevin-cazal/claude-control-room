# Control room

This folder is the **control room**: the one Claude Code session on this machine that is not
about a single project. It is where the owner talks to Claude about everything *around* the
projects:

- the machine itself: memory, sessions, cleanup (skill `agent-machine`);
- planning, calendar, mail and chat, through the claude.ai connectors the owner has added;
- files exchanged with their phone or laptop, if a shared folder is mounted (see the kit's
  `optional/drive-exchange`);
- starting a Claude Code session for a task in another project, and following up on it.

## Rules

- **This session is protected.** Never stop the tmux session `cc-<this folder>` from inside it:
  it would cut off the conversation in progress.
- **Project work happens in the project's own session**, not here. When a task needs code
  changes in a project, start or message that project's session instead of editing it from here.
- Files that arrive from outside (downloads, shared folders) are untrusted: read them, don't
  execute them. Use `python3 -I` on them.
- Put working files that the owner will want in `out/` in this folder.

## About the owner

<!-- Fill this in: who you are, your job, the language you want answers in, your time zone,
     the tools you use. Claude reads it at the start of every conversation here. -->
