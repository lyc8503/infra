import os
from pyinfra import host, local

MODULE = os.environ.get("MODULE", "")

# a fast path to only update DN42 related stuff
if MODULE == "dn42":
    if host.data.get("dn42"):
        local.include("tasks/dn42.py")
elif MODULE == "clash":
    # a fast path to only update the proxy server (mihomo) related stuff
    if host.data.get("proxy"):
        local.include("tasks/clash.py")
elif MODULE == "guard":
    # a fast path to only update the vnstat traffic guard
    if host.data.get("traffic_guard"):
        local.include("tasks/guard.py")
else:
    # common APT packages, hostname, zram config, BBR
    local.include("tasks/common.py")

    # fancy shell tools
    local.include("tasks/fancy.py")

    # metrics and logging
    if host.data.get("push_endpoint"):
        local.include("tasks/metrics.py")

    # mihomo proxy server (mieru / hysteria2 / xhttp) and registration
    if host.data.get("proxy"):
        local.include("tasks/clash.py")

    # misc server (sub / tgbot / log)
    if host.data.get("misc"):
        local.include("tasks/containers.py")
        local.include("tasks/caddy.py")

    # vnstat traffic guard (daily/monthly limit -> block inbound except tcp/22)
    if host.data.get("traffic_guard"):
        local.include("tasks/guard.py")

    # tor relay
    if host.data.get("tor_relay"):
        local.include("tasks/tor.py")

    # frp server
    if host.data.get("frps_token"):
        local.include("tasks/frps.py")

    # DN42 (bird / wireguard / dnet / looking glass / smokeping)
    if host.data.get("dn42"):
        local.include("tasks/dn42.py")
