# claude-control-room

*[Version française : README.fr.md](README.fr.md)*

Turn a Linux machine into a place where Claude Code is **always on**, one session per project,
and steer it all **from your phone** through the Claude app.

- Every project folder gets its own `claude remote-control` session, in tmux, started at boot.
- One special folder, the **control room**, is not about any project: it's where you ask Claude
  about the machine ("what's taking memory?"), your planning, your files, and where it starts or
  follows up the other sessions.
- A skill, `agent-machine`, lets Claude report RAM and sessions, stop the idle ones and bring them
  back, without ever stopping the control room you are talking to.

```
  phone / browser ── Claude app (Code tab)
                          │
          ┌───────────────┼───────────────────────┐
   <host>-control-room  <host>-project-a   <host>-project-b      ← one tmux session each
     (machine, planning,   (works on          (works on
      files, other         project A)         project B)
      sessions)
```

## What you need

- A Linux machine with systemd, that stays on: an old laptop, a mini PC, a VM, a cloud server.
  Tested on Debian 13. 8 GB of RAM is enough for ~10 projects (see *Memory* below).
- `tmux`, `python3`, `git`: `sudo apt install tmux python3 git`
- A claude.ai account that can use Claude Code (Pro, Max, Team or Enterprise).
- Claude Code: `curl -fsSL https://claude.ai/install.sh | bash`

## Install

```bash
git clone https://github.com/kevin-cazal/claude-control-room.git
cd claude-control-room
./install.sh                 # options: --hub-name NAME  --permission-mode MODE  --no-boot
claude                       # once, to log in; then quit with /exit
claude-agents start
```

Open the Claude app, go to **Code**: your control room appears as `<hostname>-control-room`
within a minute. Open it and say *"what is the status of the machine?"*.

The installer prints the steps it couldn't do for you. It is safe to run again, and it never
overwrites a file you edited (it keeps a `.bak`).

### Or in Docker

```bash
MACHINE_NAME=mybox docker compose up -d --build
docker exec -it control-room claude      # log in once, then /exit
```

Everything runs inside one container; see [docker/README.md](docker/README.md).

### Add a project

```bash
claude-tmux ~/code/my-project --detach    # starts now, and at every boot
```

It appears in the app as `<hostname>-my-project`. Run the same command without `--detach` to
watch the session in your terminal (`Ctrl-b d` to leave it running).

## Everyday commands

| Command | What it does |
|---|---|
| `claude-agents status` | list the running sessions |
| `claude-agents start` / `stop` / `restart` | all registered projects |
| `claude-agents remove DIR` | forget a project (its files are not touched) |
| `python3 -I ~/.claude/skills/agent-machine/scripts/agentctl.py status` | RAM, swap, and each session's memory and idle time |

You rarely type these: ask the control room in plain words ("stop the sessions idle for two
days", "reopen my-project").

## Settings

`~/.config/claude-agents/config`:

- `HUB_NAME`: the control-room folder in your home. Cleanup never stops it.
- `PERMISSION_MODE`: what Claude may do without asking, for every session. `default` asks you
  before each command, in the app. `bypassPermissions` never asks: **only on a machine dedicated
  to Claude, with nothing on it you can't lose**, and never with secrets lying around.
- `CLAUDE_BIN`: where Claude Code is installed.

`~/.config/claude-agents/projects.txt`: one project folder per line. Lines starting with `#`
are ignored.

## Memory

A session costs ~260 MB when idle, plus **~200–300 MB for every conversation you open in it**,
until the session is stopped. That's the number to watch: a busy control room can reach 2 GB.
Ask Claude to stop idle sessions, or stop them yourself; a stopped session keeps its history,
its link still opens, and a message sent to it waits until you start it again.

## Rename the control room

```bash
./rename-hub.sh old-name new-name
```

It moves the folder, Claude's memory and transcripts for it, and the settings. It stops the hub
first, so run it from a terminal or accept that the conversation you run it from ends; it waits
20 s before doing anything.

## Optional extras

- [`optional/drive-exchange`](optional/drive-exchange/README.md): a shared Google Drive folder
  to send files between your phone and the machine.
- **claude.ai connectors** (Google Calendar, Gmail, Microsoft 365, Notion…) are added on
  claude.ai, in *Settings → Connectors*. They belong to your account, not to the machine: nothing
  to install here.

## Uninstall

`./uninstall.sh` stops the sessions and removes the scripts, the service and the skill. It keeps
your projects, the control-room folder and your project list.

## Security, in short

- Anyone who can open your claude.ai account can run commands on this machine. Use a strong
  password and two-factor authentication.
- Files that come from outside (downloads, shared folders) are untrusted. The control room's
  `CLAUDE.md` tells Claude to read them, never execute them.
- Never commit `~/.claude/.credentials.json` or `~/.config/rclone/rclone.conf`.
