#!/usr/bin/env python3
"""Housekeeping for the Claude Code remote-control sessions on this machine.

Each project in ~/.config/claude-agents/projects.txt gets a tmux session cc-<dirname>
running `claude remote-control` (see ~/.local/bin/claude-tmux and claude-agents).

  agentctl.py status [--json]
  agentctl.py stop NAME [NAME...] [--force]
  agentctl.py stop --idle HOURS [--dry-run] [--force]
  agentctl.py start NAME [NAME...] | --all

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
    K, run, now, prot = children_map(), running(), time.time(), protected()
    tick = os.sysconf("SC_CLK_TCK")
    rows = []
    for d in projects():
        name = sess_name(d)[3:]
        row = {"name": name, "dir": d, "exists": os.path.isdir(d), "running": False,
               "protected": name in prot}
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


def log(msg):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def norm(n):
    return n[3:] if n.startswith("cc-") else n


def cmd_status(a):
    m, rows = machine(), collect()
    if a.json:
        print(json.dumps({"machine": m, "sessions": rows}, indent=1)); return
    print(f"RAM {m['ram_total_mb'] - m['ram_available_mb']}/{m['ram_total_mb']} MB used "
          f"({m['ram_available_mb']} MB available) · swap {m['swap_used_mb']}/{m['swap_total_mb']} MB · "
          f"load {' '.join(m['load_1_5_15'])} on {m['cpus']} CPU · disk free {m['disk_free_gb']} GB · up {m['uptime_h']} h")
    tot = 0
    print(f"{'project':32} {'state':8} {'RAM MB':>7} {'conv':>4} {'idle h':>7}  last activity     flags")
    for r in sorted(rows, key=lambda r: (not r["running"], -(r.get("rss_mb") or 0))):
        flags = ",".join(f for f, on in (("protected", r["protected"]), ("busy", r.get("busy")),
                                          ("missing-dir", not r["exists"])) if on)
        if r["running"]:
            tot += r["rss_mb"]
            print(f"{r['name']:32} {'running':8} {r['rss_mb']:7d} {r['conversations']:4d} {r['idle_h']:7.1f}  {r['last_activity'] or '-':17} {flags}")
        else:
            print(f"{r['name']:32} {'stopped':8} {'-':>7} {'-':>4} {'-':>7}  {r['last_activity'] or '-':17} {flags}")
    print(f"total for Claude sessions: {tot} MB · {sum(r['running'] for r in rows)} running / {len(rows)} registered")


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


def cmd_stop(a):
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
        subprocess.run([f"{HOME}/.local/bin/claude-tmux", r["dir"], "--detach"], capture_output=True)
        log(f"start {n}")
        print(f"{n}: started (it shows up in the Claude app as {os.uname().nodename.split('.')[0]}-{os.path.basename(r['dir'])} within a minute)")


def main():
    p = argparse.ArgumentParser()
    sp = p.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("status"); s.add_argument("--json", action="store_true")
    s = sp.add_parser("stop"); s.add_argument("names", nargs="*"); s.add_argument("--idle", type=float)
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--force", action="store_true")
    s = sp.add_parser("start"); s.add_argument("names", nargs="*"); s.add_argument("--all", action="store_true")
    a = p.parse_args()
    if a.cmd == "stop" and not a.names and a.idle is None:
        sys.exit("give project names or --idle HOURS")
    if a.cmd == "start" and not a.names and not a.all:
        sys.exit("give project names or --all")
    {"status": cmd_status, "stop": cmd_stop, "start": cmd_start}[a.cmd](a)


if __name__ == "__main__":
    main()
