"""vnstat traffic guard: block inbound except tcp/22 when tx exceeds limits."""

from io import StringIO

from dacite import from_dict
from pyinfra import host
from pyinfra.operations import files, systemd

from schema import HostData

g = from_dict(HostData, host.data.dict()).traffic_guard

SCRIPT = """#!/usr/bin/env python3
import datetime, json, subprocess

DAILY_GIB, MONTHLY_GIB = __DAILY__, __MONTHLY__
CHAIN = "TRAFFIC_GUARD"


def run(*a):
    return subprocess.run(a, capture_output=True, text=True)


def tx(period):
    iface = run("ip", "route", "show", "default").stdout.split()[4]
    traffic = json.loads(run("vnstat", "-i", iface, "--json", period).stdout)["interfaces"][0]["traffic"]
    today = datetime.date.today()
    for e in reversed(traffic["day" if period == "d" else "month"]):
        d = e["date"]
        if (d["year"], d["month"]) == (today.year, today.month) and (period == "m" or d["day"] == today.day):
            return e["tx"]
    return 0


d, m = tx("d"), tx("m")
over = d >= DAILY_GIB * 2**30 or m >= MONTHLY_GIB * 2**30
fatal = d >= (DAILY_GIB + 1) * 2**30 or m >= (MONTHLY_GIB + 1) * 2**30
blocked = run("iptables", "-C", "INPUT", "-j", CHAIN).returncode == 0

if over and not blocked:
    run("iptables", "-N", CHAIN)
    run("iptables", "-F", CHAIN)
    run("iptables", "-A", CHAIN, "-i", "lo", "-j", "RETURN")
    run("iptables", "-A", CHAIN, "-p", "tcp", "--dport", "22", "-j", "RETURN")
    run("iptables", "-A", CHAIN, "-j", "DROP")
    run("iptables", "-I", "INPUT", "1", "-j", CHAIN)
    print("blocked: over limits", flush=True)
if fatal:
    run("systemctl", "poweroff")
    print("poweroff: limit + 1GiB", flush=True)
elif blocked and not over:
    run("iptables", "-D", "INPUT", "-j", CHAIN)
    run("iptables", "-F", CHAIN)
    run("iptables", "-X", CHAIN)
    print("unblocked: below limits", flush=True)
""".replace("__DAILY__", str(g.daily_limit_gb)).replace("__MONTHLY__", str(g.monthly_limit_gb))

files.put(
    name="Put traffic-guard script",
    src=StringIO(SCRIPT),
    dest="/usr/local/bin/traffic-guard.py",
    mode="755",
)

files.put(
    name="Put traffic-guard service+timer",
    src=StringIO("""\
[Unit]
Description=traffic-guard
After=network-online.target vnstat.service
Wants=vnstat.service

[Service]
Type=oneshot
ExecStart=/usr/local/bin/traffic-guard.py
"""),
    dest="/etc/systemd/system/traffic-guard.service",
)

files.put(
    name="Put traffic-guard timer",
    src=StringIO("""\
[Unit]
Description=traffic-guard every 5 min

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
Unit=traffic-guard.service

[Install]
WantedBy=timers.target
"""),
    dest="/etc/systemd/system/traffic-guard.timer",
)

systemd.service(
    name="Enable traffic-guard timer",
    service="traffic-guard.timer",
    running=True,
    enabled=True,
    daemon_reload=True,
)
