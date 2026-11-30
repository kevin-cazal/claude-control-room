---
name: agent-machine
description: Housekeeping for a machine that runs one Claude Code remote-control session per project in tmux (the claude-control-room kit). Show RAM, swap, CPU, disk and every Claude session with its memory, open conversations and idle time; stop idle sessions to free memory; start them again on request. Use this whenever the user asks about the machine's memory, load, "how many sessions", what's running, why it's slow, to clean up, free memory, close or stop idle sessions, or to reopen / restart / bring back a project session ("reopen pypong", "relance la session CTFd"), even if they don't name the machine.
---

# Agent machine housekeeping

Each project listed in `~/.config/claude-agents/projects.txt` runs in a tmux session `cc-<folder>` with `claude remote-control` (started by `~/.local/bin/claude-tmux`; `claude-agents start|stop|status` handles all of them; the user service `claude-agents.service` starts them at boot). A session costs ~260 MB idle. **Every conversation opened in it keeps a worker of ~150–300 MB alive** until the session is stopped, so a project used often can reach 1–2 GB. That's where the memory goes.

Everything goes through one script. Run it with `python3 -I`:

```bash
S=~/.claude/skills/agent-machine/scripts/agentctl.py
python3 -I $S status                      # machine + one line per project
python3 -I $S stop --idle 48 --dry-run    # what would be stopped, and the memory freed
python3 -I $S stop --idle 48              # stop sessions idle for 48 h or more
python3 -I $S stop myproject otherproject # stop by name (folder name, cc- prefix optional)
python3 -I $S start myproject             # bring one back (claude-tmux --detach)
python3 -I $S start --all                 # bring back every registered project that's stopped
python3 -I $S status --all                # every machine of the setup (OTHER_HOSTS in the config)
python3 -I $S stop myproject@kc@pc2       # NAME@HOST: stop / start on another machine, over ssh
python3 -I $S pick                        # which machine has the most room right now
python3 -I $S place https://github.com/org/repo   # start a NEW session on the best machine
python3 -I $S place ~/Work/repo --host kc@pc2     # …or on a machine you choose
```

## Several machines: balancing

A setup can have several machines: one runs the control room (`ROLE=hub`), the others only run project
sessions (`ROLE=worker`, installed with `install.sh --worker`). The hub lists the others in `OTHER_HOSTS`
(ssh targets) and reaches them over ssh.

- **New sessions go where there is room**: start every new project session with `place`, not `claude-tmux`.
  It picks the machine with the most free RAM after the new session's cost, then the lowest load per CPU,
  clones the repo there if needed, and starts it. `pick` shows the ranking without starting anything.
- **Moving a project**: `move NAME --to HOST` stops it, copies its folder (uncommitted work included) and its
  Claude history to the same path on HOST, and starts it there. Both machines must use the same user and home
  path. Only when the user asks, and never a busy session without `--force`. Whether the same conversation
  link reconnects on the new machine depends on Claude's remote-control; if it doesn't, the user opens a new
  conversation there and the history files are on disk. The source folder is kept until the user confirms.
- **The rule (`rebalance`)**: old tasks and closed sessions live on the **weakest** machine, current work runs on
  the **most capable** one ("capable" = total RAM + CPUs, not current load). Old = stopped, or idle for
  `--idle-hours` (48 by default); they are moved to the weakest machine **parked**: folder and history copied,
  registered there, not started, not started at boot either. Current = activity in the last 2 hours on the weakest
  machine; they are moved to the most capable one and started. `rebalance` is a dry run; `--apply` does it, and
  skips busy sessions unless `--force`. Show the plan to the user before `--apply`.
- **Parking**: `park NAME` stops a session and keeps it from starting at boot (listed in
  `~/.config/claude-agents/parked.txt`); `start NAME` un-parks it. `place` sends new work to the most capable
  machine that still has room.
- **One project, one machine.** Before `place`, check with `status --all` that the project isn't already
  registered on another machine; two sessions on two clones of the same repo step on each other's branches.
- When every machine is under ~800 MB free after the new session, say so and propose what to stop first.

## How to report

Give a short summary in simple words: RAM used/available and swap, the number of running sessions, then the 3–5 biggest or most idle ones with their memory. The user often reads this on a phone, so skip the full table unless asked.

## Stopping safely

- **Idle** = time since the last change to any of the project's transcripts (`~/.claude/projects/<encoded path>/*.jsonl`), or since the session started if that's later. tmux activity is useless as a signal, because remote-control prints constantly.
- **Busy** = a transcript changed in the last 30 minutes. The script skips busy sessions unless given `--force`. Only use `--force` when the user explicitly names the project.
- **Protected** projects are never stopped without `--force`: the hub (`HUB_NAME` in `~/.config/claude-agents/config`, `control-room` by default), which usually runs *this* conversation. Stopping it would cut off the conversation you're in. More names can go in `~/.config/claude-agents/protected.txt`, one per line.
- **Always dry-run first** when stopping by idle time, and show the list unless the user already said "go" or gave a threshold.
- Stopping only kills the tmux session. The project **stays registered**, so `start` or a reboot brings it back. While stopped, a conversation's link still opens with its full history (status "disconnected") and a message sent to it is held; after `start`, the same conversation reconnects within ~20 s and answers it. It takes about a minute to reappear in the Claude app as `<hostname>-<folder>`.
- To remove a project for good (not just stop it): `claude-agents remove DIR`. Only do that when the user asks.
- Every stop/start is logged to `~/.local/state/agentctl.log`.

## Automatic cleanup

If the user wants idle sessions closed automatically, the clean way is a systemd **user** timer running `agentctl.py stop --idle <H>` every hour (`agentctl-idle.service` + `agentctl-idle.timer`, `WantedBy=timers.target`). Creating it is a persistent change: ask before doing it.

## Other quick checks

- What eats RAM outside Claude: `ps -eo rss,comm --sort=-rss | head`. Test stacks started by sessions (docker
  compose projects, k3d clusters) are often the biggest: `docker stats --no-stream`. Check that nothing public
  (an ngrok tunnel, a port forwarded) points at a stack before stopping it.
- Swap is normal once RAM is tight. High swap with low "available" RAM means it's time to stop idle sessions.
- Load: a load above the number of CPUs, sustained, means the machine is saturated.
