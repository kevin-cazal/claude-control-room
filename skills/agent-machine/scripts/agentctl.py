#!/usr/bin/env python3
"""Housekeeping for the Claude Code remote-control sessions on this machine.

Each project in ~/.config/claude-agents/projects.txt gets a tmux session cc-<dirname>
running `claude remote-control` (see ~/.local/bin/claude-tmux and claude-agents).

  agentctl.py status [--json] [--all]
  agentctl.py stop NAME [NAME...] [--force]       (NAME@HOST acts on another machine)
  agentctl.py stop --idle HOURS [--dry-run] [--force]
  agentctl.py start NAME [NAME...] | --all
  agentctl.py pick                                 which machine has the most room right now
  agentctl.py move NAME --to HOST [--park] [--force]  move a project to another machine (same paths)
  agentctl.py park NAME [NAME...]                  stop it AND keep it from starting at boot (start un-parks)
  agentctl.py rebalance [--idle-hours 48] [--apply]   old work to the weakest machine, current work to the
                                                   most capable one (dry run unless --apply)
  agentctl.py place REPO_URL|FOLDER [--host H]     start a NEW project session on the best machine

NAME is the project folder name (with or without the cc- prefix).
A stopped project stays registered: `start` (or a reboot) brings it back.
Protected projects (default: the hub, HUB_NAME in ~/.config/claude-agents/config) are never stopped without --force.
A session is "busy" (skipped without --force) if any of its transcripts changed in the last
30 minutes. Each open conversation keeps a worker process (~150-250 MB) alive until the
project's session is stopped; "conv" in status counts them.
"""
import argparse, glob, json, os, re, subprocess, sys, time

HOME = os.path.expanduser("~")
LIST = os.environ.get("CLAUDE_AGENTS_PROJECTS", f"{HOME}/.config/claude-agents/projects.txt")
PROTECT_FILE = f"{HOME}/.config/claude-agents/protected.txt"
CONFIG = os.environ.get("CLAUDE_AGENTS_CONFIG", f"{HOME}/.config/claude-agents/config")
LOG = f"{HOME}/.local/state/agentctl.log"
PARKED = os.environ.get("CLAUDE_AGENTS_PARKED", f"{HOME}/.config/claude-agents/parked.txt")
BUSY_MINUTES = 30


def sh(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout


def projects():
    out = []
    if os.path.exists(LIST):
        for l in open(LIST):
            l = l.strip()
            if l and not l.startswith("#"):
                out.append(os.path.realpath(l.replace("~", HOME, 1)))
    return out


def sess_name(d):
    return "cc-" + re.sub(r"[^A-Za-z0-9_-]", "_", os.path.basename(d))


def conf(key, default=""):
    """KEY=value from the shell-style config file written by install.sh."""
    if os.path.exists(CONFIG):
        for l in open(CONFIG):
            m = re.match(r"\s*" + key + r"=['\"]?([^'\"#\n]*)['\"]?", l)
            if m:
                return m.group(1).strip()
    return default


def other_hosts():
    return conf("OTHER_HOSTS").split()


def remote(host, *args):
    """Run agentctl.py on another machine of the setup, over ssh, and print its output."""
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host,
           "python3", "-I", ".claude/skills/agent-machine/scripts/agentctl.py", *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    out = (r.stdout or "") + (r.stderr if r.returncode else "")
    return out.rstrip() or f"{host}: no answer (exit {r.returncode})"


def hub_name():
    """HUB_NAME=... from the shell-style config file written by install.sh."""
    if os.path.exists(CONFIG):
        for l in open(CONFIG):
            m = re.match(r"\s*HUB_NAME=['\"]?([^'\"\s#]+)", l)
            if m:
                return m.group(1)
    return "control-room"


def protected():
    names = {hub_name()}
    if os.path.exists(PROTECT_FILE):
        names |= {l.strip() for l in open(PROTECT_FILE) if l.strip() and not l.startswith("#")}
    return names


def children_map():
    m = {}
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                pp = int(open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[1])
                m.setdefault(pp, []).append(int(p))
            except OSError:
                pass
    return m


def tree(pid, K):
    out = [pid]
    for c in K.get(pid, []):
        out += tree(c, K)
    return out


def rss_kb(pid):
    try:
        for l in open(f"/proc/{pid}/status"):
            if l.startswith("VmRSS"):
                return int(l.split()[1])
    except OSError:
        pass
    return 0


def cpu_ticks(pid):
    try:
        f = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
        return int(f[11]) + int(f[12])
    except OSError:
        return 0


def last_activity(d):
    enc = re.sub(r"[^A-Za-z0-9]", "-", d)
    files = glob.glob(f"{HOME}/.claude/projects/{enc}/*.jsonl")
    return max((os.path.getmtime(f) for f in files), default=0)


def running():
    out = {}
    for l in sh("tmux", "list-panes", "-a", "-F", "#S\t#{pane_pid}\t#{session_created}").splitlines():
        s, pid, created = l.split("\t")
        if s.startswith("cc-"):
            out[s] = (int(pid), int(created))
    return out


def machine():
    mem = {}
    for l in open("/proc/meminfo"):
        k, v = l.split(":")
        mem[k] = int(v.split()[0]) // 1024
    load = open("/proc/loadavg").read().split()[:3]
    st = os.statvfs(HOME)
    return {
        "ram_total_mb": mem["MemTotal"], "ram_available_mb": mem["MemAvailable"],
        "swap_used_mb": mem["SwapTotal"] - mem["SwapFree"], "swap_total_mb": mem["SwapTotal"],
        "load_1_5_15": load, "cpus": os.cpu_count(),
        "disk_free_gb": round(st.f_bavail * st.f_frsize / 2**30, 1),
        "uptime_h": round(float(open("/proc/uptime").read().split()[0]) / 3600, 1),
    }


def collect():
    K, run, now, prot, pk = children_map(), running(), time.time(), protected(), parked()
    tick = os.sysconf("SC_CLK_TCK")
    rows = []
    for d in projects():
        name = sess_name(d)[3:]
        row = {"name": name, "dir": d, "exists": os.path.isdir(d), "running": False,
               "protected": name in prot, "parked": d in pk}
        last = last_activity(d)
        row["last_activity"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(last)) if last else None
        if sess_name(d) in run:
            pid, created = run[sess_name(d)]
            t = tree(pid, K)
            convs = 0
            for x in t:
                try:
                    if "--sdk-url" in open(f"/proc/{x}/cmdline").read():
                        convs += 1
                except OSError:
                    pass
            ref = max(last, created)
            row.update(running=True, rss_mb=sum(rss_kb(p) for p in t) // 1024, procs=len(t),
                       cpu_s=sum(cpu_ticks(p) for p in t) // tick,
                       idle_h=round((now - ref) / 3600, 1),
                       conversations=convs, busy=(now - last) < BUSY_MINUTES * 60)
        rows.append(row)
    return rows


def parked():
    if not os.path.exists(PARKED):
        return set()
    return {os.path.realpath(l.strip().replace("~", HOME, 1)) for l in open(PARKED) if l.strip() and not l.startswith("#")}


def set_parked(d, on):
    cur = parked()
    cur = (cur | {d}) if on else (cur - {d})
    os.makedirs(os.path.dirname(PARKED), exist_ok=True)
    with open(PARKED, "w") as f:
        f.write("# parked projects: registered here, not started at boot (agentctl park / start)\n")
        f.writelines(x + "\n" for x in sorted(cur))


def log(msg):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def norm(n):
    return n[3:] if n.startswith("cc-") else n


def cmd_status(a):
    if a.all and not a.json:
        print(f"== {os.uname().nodename.split('.')[0]} (this machine)")
    m, rows = machine(), collect()
    if a.json:
        print(json.dumps({"machine": m, "sessions": rows}, indent=1)); return
    print(f"RAM {m['ram_total_mb'] - m['ram_available_mb']}/{m['ram_total_mb']} MB used "
          f"({m['ram_available_mb']} MB available) · swap {m['swap_used_mb']}/{m['swap_total_mb']} MB · "
          f"load {' '.join(m['load_1_5_15'])} on {m['cpus']} CPU · disk free {m['disk_free_gb']} GB · up {m['uptime_h']} h")
    tot = 0
    print(f"{'project':32} {'state':8} {'RAM MB':>7} {'conv':>4} {'idle h':>7}  last activity     flags")
    for r in sorted(rows, key=lambda r: (not r["running"], -(r.get("rss_mb") or 0))):
        flags = ",".join(f for f, on in (("protected", r["protected"]), ("busy", r.get("busy")), ("parked", r.get("parked")),
                                          ("missing-dir", not r["exists"])) if on)
        if r["running"]:
            tot += r["rss_mb"]
            print(f"{r['name']:32} {'running':8} {r['rss_mb']:7d} {r['conversations']:4d} {r['idle_h']:7.1f}  {r['last_activity'] or '-':17} {flags}")
        else:
            print(f"{r['name']:32} {'stopped':8} {'-':>7} {'-':>4} {'-':>7}  {r['last_activity'] or '-':17} {flags}")
    print(f"total for Claude sessions: {tot} MB · {sum(r['running'] for r in rows)} running / {len(rows)} registered")
    if a.all:
        for h in other_hosts():
            print(f"\n== {h}")
            print(remote(h, "status"))


def stop_one(r, force, dry):
    if not r["running"]:
        return f"{r['name']}: already stopped"
    if r["protected"] and not force:
        return f"{r['name']}: protected, skipped (use --force)"
    if r.get("busy") and not force:
        return f"{r['name']}: busy (activity < {BUSY_MINUTES} min), skipped (use --force)"
    if dry:
        return f"{r['name']}: would stop (frees ~{r['rss_mb']} MB, idle {r['idle_h']} h)"
    subprocess.run(["tmux", "kill-session", "-t", "=cc-" + r["name"]])
    log(f"stop {r['name']} rss={r['rss_mb']}MB idle={r['idle_h']}h")
    return f"{r['name']}: stopped (freed ~{r['rss_mb']} MB)"


def split_remote(names):
    """NAME@HOST entries go to that machine; the rest stay here."""
    local, by_host = [], {}
    for n in names:
        if "@" in n:
            name, host = n.rsplit("@", 1)
            by_host.setdefault(host, []).append(name)
        else:
            local.append(n)
    return local, by_host


def cmd_stop(a):
    a.names, by_host = split_remote(a.names)
    for h, names in by_host.items():
        flags = (["--force"] if a.force else []) + (["--dry-run"] if a.dry_run else [])
        print(remote(h, "stop", *names, *flags))
    if by_host and not a.names and a.idle is None:
        return
    rows = {r["name"]: r for r in collect()}
    if a.idle is not None:
        targets = [r for r in rows.values() if r["running"] and r["idle_h"] >= a.idle]
        if not targets:
            print(f"nothing idle for {a.idle} h or more")
        for r in targets:
            print(stop_one(r, a.force, a.dry_run))
        return
    for n in map(norm, a.names):
        print(stop_one(rows[n], a.force, a.dry_run) if n in rows else f"{n}: not a registered project")


def cmd_start(a):
    a.names, by_host = split_remote(a.names)
    for h, names in by_host.items():
        print(remote(h, "start", *names))
    if by_host and not a.names and not a.all:
        return
    rows = {r["name"]: r for r in collect()}
    names = [n for n, r in rows.items() if not r["running"]] if a.all else list(map(norm, a.names))
    for n in names:
        r = rows.get(n)
        if not r:
            print(f"{n}: not a registered project"); continue
        if r["running"]:
            print(f"{n}: already running"); continue
        if not r["exists"]:
            print(f"{n}: folder {r['dir']} is missing, skipped"); continue
        set_parked(r["dir"], False)
        subprocess.run([f"{HOME}/.local/bin/claude-tmux", r["dir"], "--detach"], capture_output=True)
        log(f"start {n}")
        print(f"{n}: started (it shows up in the Claude app as {os.uname().nodename.split('.')[0]}-{os.path.basename(r['dir'])} within a minute)")


MIN_FREE_MB = 800      # below this, a new session would push the machine into heavy swap
SESSION_MB = 350       # what a new session costs at start (it grows ~250 MB per conversation)


def capability(m):
    """How capable a machine is, from its hardware only (not its current load)."""
    return m["ram_total_mb"] + 2000 * m["cpus"]


def machines():
    """[(host_or_None, name, machine_dict, rows)] for this machine and every reachable OTHER_HOSTS entry."""
    out = [(None, os.uname().nodename.split(".")[0], machine(), collect())]
    for h in other_hosts():
        try:
            d = json.loads(remote(h, "status", "--json"))
            out.append((h, h, d["machine"], d["sessions"]))
        except ValueError:
            print(f"{h}: unreachable, left out")
    return out


def machine_load(host=None):
    """(name, ram_available_mb, load_per_cpu, running_sessions) for this machine or a remote one."""
    if host is None:
        m, rows = machine(), collect()
        name = os.uname().nodename.split(".")[0]
    else:
        out = remote(host, "status", "--json")
        try:
            d = json.loads(out)
        except ValueError:
            return None
        m, rows, name = d["machine"], d["sessions"], host
    load = float(m["load_1_5_15"][1]) / max(1, m["cpus"])
    return name, m["ram_available_mb"], round(load, 2), sum(r["running"] for r in rows)


def ranking():
    """Machines for CURRENT work, best first: the most capable machine that still has room after a new
    session, then the others by capability. A machine without room goes last."""
    ms = machines()
    def key(x):
        host, name, m, rows = x
        room = m["ram_available_mb"] - SESSION_MB >= MIN_FREE_MB
        return (not room, -capability(m), -m["ram_available_mb"])
    out = []
    for host, name, m, rows in sorted(ms, key=key):
        load = float(m["load_1_5_15"][1]) / max(1, m["cpus"])
        out.append((host or name, m["ram_available_mb"], round(load, 2), sum(r["running"] for r in rows)))
    return out


def cmd_pick(a):
    rows = ranking()
    for name, free, load, n in rows:
        print(f"{name:20} free {free:6d} MB · load/CPU {load:4} · {n} sessions")
    best = rows[0]
    if best[1] - SESSION_MB < MIN_FREE_MB:
        print(f"no machine has room: free memory first (stop --idle 24 on {best[0]})")
    else:
        print(f"best: {best[0]}")


def cmd_place(a):
    me = os.uname().nodename.split(".")[0]
    host = a.host or ranking()[0][0]
    target = a.target
    if re.match(r"^(https://|git@)", target):
        folder = "~/Work/" + re.sub(r"\.git$", "", target.rstrip("/").split("/")[-1].split(":")[-1])
        prep = f"[ -d {folder} ] || git clone -q {target} {folder}"
    else:
        folder, prep = target, f"[ -d {target} ]"
    script = f"{prep} && ~/.local/bin/claude-tmux {folder} --detach"
    if host == me:
        r = subprocess.run(["bash", "-lc", script], capture_output=True, text=True)
    else:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", host, "bash", "-lc", script],
                           capture_output=True, text=True)
    print((r.stdout + r.stderr).strip())
    if r.returncode == 0:
        hostname = host.split("@")[-1].split(".")[0]
        log(f"place {folder} on {host}")
        print(f"placed on {host}: it shows up in the Claude app as {hostname}-{folder.rstrip('/').split('/')[-1]}")


def cmd_move(a):
    """Stop the session here, copy its folder (uncommitted work included) and its Claude history to HOST
    at the same path, unregister it here, register and start it there. Both machines must use the same
    user and home path, so the history folder name (the encoded path) stays valid."""
    rows = {r["name"]: r for r in collect()}
    r = rows.get(norm(a.name))
    if not r:
        sys.exit(f"{a.name}: not a registered project on this machine")
    if r["protected"]:
        sys.exit(f"{r['name']}: protected (the hub), not moved")
    if r.get("busy") and not a.force:
        sys.exit(f"{r['name']}: busy (activity < {BUSY_MINUTES} min); use --force only if nobody is using it")
    d, host = r["dir"], a.to
    hist = f"{HOME}/.claude/projects/" + re.sub(r"[^A-Za-z0-9]", "-", d)
    ssh = ["ssh", "-o", "BatchMode=yes", host]
    if subprocess.run(ssh + ["test", "-e", d], capture_output=True).returncode == 0 and not a.force:
        sys.exit(f"{host} already has {d}; not overwriting it (use --force to merge into it)")
    if r["running"]:
        subprocess.run(["tmux", "kill-session", "-t", "=cc-" + r["name"]])
    steps = [ssh + ["mkdir", "-p", os.path.dirname(d), os.path.dirname(hist)],
             ["rsync", "-a", d + "/", f"{host}:{d}/"]]
    if os.path.isdir(hist):
        steps.append(["rsync", "-a", hist + "/", f"{host}:{hist}/"])
    for cmd in steps:
        if subprocess.run(cmd).returncode != 0:
            print(f"copy failed at: {' '.join(cmd)}; the project is still registered here, nothing removed")
            return
    then = (f"python3 -I ~/.claude/skills/agent-machine/scripts/agentctl.py park {r['name']}" if a.park
            else f"~/.local/bin/claude-tmux {d} --detach")
    out = subprocess.run(ssh + ["bash", "-lc", f"~/.local/bin/claude-agents add {d} >/dev/null && {then}"],
                         capture_output=True, text=True)
    print(out.stdout.strip() or out.stderr.strip())
    if out.returncode != 0:
        print("could not start it there; it stays registered here (stopped). Start it again with: start " + r["name"])
        return
    subprocess.run([f"{HOME}/.local/bin/claude-agents", "remove", d], capture_output=True)
    log(f"move {r['name']} -> {host}")
    hostname = host.split("@")[-1].split(".")[0]
    state = "is parked on" if a.park else "now runs on"
    print(f"moved: {r['name']} {state} {host} (app name {hostname}-{os.path.basename(d)}). "
          f"Its folder here is kept as a copy; delete it once the move is confirmed.")


def cmd_park(a):
    rows = {r["name"]: r for r in collect()}
    for n in map(norm, a.names):
        r = rows.get(n)
        if not r:
            print(f"{n}: not a registered project"); continue
        if r["protected"]:
            print(f"{n}: protected, not parked"); continue
        if r["running"]:
            print(stop_one(r, a.force, False))
            if r.get("busy") and not a.force:
                continue
        set_parked(r["dir"], True)
        log(f"park {n}")
        print(f"{n}: parked (registered here, not started at boot; 'start {n}' brings it back)")


def cmd_rebalance(a):
    """Kevin's rule: old tasks and closed sessions live on the weakest machine; current work runs on the most
    capable one. Old = idle for idle_hours or more, or stopped. Current = activity in the last 2 hours."""
    ms = machines()
    if len(ms) < 2:
        print("only one machine reachable: nothing to balance (set OTHER_HOSTS in the config)"); return
    ms.sort(key=lambda x: capability(x[2]))
    weak, strong = ms[0], ms[-1]
    me = os.uname().nodename.split(".")[0]
    plan = []
    for host, name, m, rows in ms[1:]:
        for r in rows:
            if r["protected"]:
                continue
            old = (not r["running"]) or r.get("idle_h", 0) >= a.idle_hours
            if old:
                plan.append(("park on weak", name, host, r, weak))
    for r in weak[3]:
        if r["running"] and not r["protected"] and r.get("idle_h", 99) < 2:
            plan.append(("run on strong", weak[1], weak[0], r, strong))
    if not plan:
        print(f"balanced: old work is on {weak[1]}, current work on {strong[1]}"); return
    for what, src, host, r, dst in plan:
        note = " (busy right now: will wait unless --force)" if r.get("busy") else ""
        print(f"{what:14} {r['name']:30} {src} -> {dst[1]}{note}")
    if not a.apply:
        print("dry run: add --apply to do it"); return
    for what, src, host, r, dst in plan:
        if r.get("busy") and not a.force:
            continue
        args = ["move", r["name"], "--to", dst[0] or me] + (["--park"] if what.startswith("park") else [])
        if host is None:
            print(subprocess.run([sys.executable, "-I", os.path.abspath(__file__), *args], capture_output=True, text=True).stdout.strip())
        else:
            print(remote(host, *args))


def main():
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("status"); s.add_argument("--json", action="store_true")
    s.add_argument("--all", action="store_true", help="also the machines in OTHER_HOSTS")
    s = sp.add_parser("stop"); s.add_argument("names", nargs="*"); s.add_argument("--idle", type=float)
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--force", action="store_true")
    s = sp.add_parser("start"); s.add_argument("names", nargs="*"); s.add_argument("--all", action="store_true")
    sp.add_parser("pick")
    s = sp.add_parser("move"); s.add_argument("name"); s.add_argument("--to", required=True)
    s.add_argument("--force", action="store_true"); s.add_argument("--park", action="store_true")
    s = sp.add_parser("park"); s.add_argument("names", nargs="+"); s.add_argument("--force", action="store_true")
    s = sp.add_parser("rebalance"); s.add_argument("--idle-hours", type=float, default=48)
    s.add_argument("--apply", action="store_true"); s.add_argument("--force", action="store_true")
    s = sp.add_parser("place"); s.add_argument("target"); s.add_argument("--host")
    a = p.parse_args()
    if a.cmd == "stop" and not a.names and a.idle is None:
        sys.exit("give project names or --idle HOURS")
    if a.cmd == "start" and not a.names and not a.all:
        sys.exit("give project names or --all")
    {"status": cmd_status, "stop": cmd_stop, "start": cmd_start,
     "pick": cmd_pick, "place": cmd_place, "move": cmd_move,
     "park": cmd_park, "rebalance": cmd_rebalance}[a.cmd](a)


if __name__ == "__main__":
    main()
