"""mihomo proxy server: mieru + hysteria2 + (optional) xhttp inbounds, optional WARP (masque) outbound.

Users: "direct" (v2_uuid / WARP-less) and "warp" (warp_uuid, routed to the WARP
outbound via IN-USER rules).
"""

from io import StringIO

import yaml
from pyinfra import host
from pyinfra.facts.files import File
from pyinfra.facts.server import Arch
from pyinfra.operations import files, server, systemd

from dacite import from_dict
from schema import HostData

d = from_dict(HostData, host.data.dict())
p = d.proxy

MIHOMO_VERSION = "v1.19.34"
MIHOMO_DIR = "/opt/mihomo"
REGISTER = f"{MIHOMO_DIR}/register.sh"
WARP_SERVER = "162.159.198.2"

arch = "arm64" if host.get_fact(Arch) == "aarch64" else "amd64"

users = [("direct", p.v2_uuid)]
if p.warp_uuid:
    users.append(("warp", p.warp_uuid))

files.directory(name=f"Ensure {MIHOMO_DIR} exists", path=MIHOMO_DIR)

server.shell(
    name="Download and extract mihomo",
    commands=[
        f"curl -fsSL -o /tmp/mihomo.gz https://github.com/MetaCubeX/mihomo/releases/download/{MIHOMO_VERSION}/mihomo-linux-{arch}-{MIHOMO_VERSION}.gz",
        f"gunzip -c /tmp/mihomo.gz > {MIHOMO_DIR}/mihomo && chmod +x {MIHOMO_DIR}/mihomo && rm -f /tmp/mihomo.gz",
    ],
    _if=lambda: not host.get_fact(File, path=f"{MIHOMO_DIR}/mihomo"),
)

# self-signed cert for hysteria2; kept inside MIHOMO_DIR so mihomo's SAFE_PATHS accepts a relative path
server.shell(
    name="Generate self-signed TLS cert",
    commands=[
        f"openssl req -x509 -newkey rsa:2048 -keyout {MIHOMO_DIR}/server.key -out {MIHOMO_DIR}/server.crt "
        "-sha256 -days 3650 -nodes -subj '/CN=server'",
    ],
    _if=lambda: not host.get_fact(File, path=f"{MIHOMO_DIR}/server.key"),
)
files.file(name="Set TLS key permission", path=f"{MIHOMO_DIR}/server.key", mode="600")

listeners = [
    {
        "name": "mieru-in",
        "type": "mieru",
        "port": p.mieru_port,
        "listen": "::",
        "transport": "TCP",
        "users": dict(users),
    },
    {
        "name": "hy2-in",
        "type": "hysteria2",
        "port": p.hysteria2_port,
        "listen": "::",
        "users": dict(users),
        "alpn": ["h3"],
        "certificate": "server.crt",
        "private-key": "server.key",
    },
]
if p.xhttp_port:
    listeners.append({
        "name": "xhttp-in",
        "type": "vless",
        "port": p.xhttp_port,
        "listen": "::",
        "users": [{"username": name, "uuid": uuid} for name, uuid in users],
        # mode=auto accepts both stream-up (h2) and auto (h3) clients
        "xhttp-config": {"path": f"/{p.xhttp_path}", "mode": "auto"},
        "allow-insecure": True,
    })

proxies = []
rules = []
if p.warp_private_key:
    proxies.append({
        "name": "WARP",
        "type": "masque",
        "network": "h2",
        "server": WARP_SERVER,
        "port": 443,
        "private-key": p.warp_private_key,
        "public-key": p.warp_public_key,
        "ip": f"{p.warp_ipv4}/32",
        "ipv6": f"{p.warp_ipv6}/128",
        "mtu": 1280,
        "udp": True,
        "remote-dns-resolve": True,
        "dns": ["1.1.1.1", "8.8.8.8"],
    })
    rules.append("IN-USER,warp,WARP")
rules.append("MATCH,DIRECT")

config_content = yaml.safe_dump(
    {
        "mode": "rule",
        "log-level": "warning",
        "ipv6": bool(p.ipv6_sub),
        "listeners": listeners,
        "proxies": proxies,
        "rules": rules,
    },
    allow_unicode=True,
    sort_keys=False,
)

config = files.put(
    name="Put mihomo config",
    src=StringIO(config_content),
    dest=f"{MIHOMO_DIR}/config.yaml",
    mode="600",
)


def reg_line(node_id, subscription):
    return (
        f"curl -s -G '{p.sub_server}?token={p.reg_password}&id={host.name}{node_id}&traffic={p.traffic}' "
        f'--data-urlencode "subscription={{{subscription}}}"\n'
    )


def family_register(suffix, ip_var):
    """Register mieru/hysteria2 nodes for one IP family ($SELF_PUBLIC_IP / $SELF_PUBLIC_IPV6)."""
    srv = f'\\"${ip_var}\\"'
    tp = f", traffic-pattern: {p.mieru_traffic_pattern}" if p.mieru_traffic_pattern not in ("", "0") else ""
    out = ""
    if not p.warp_only_sub:
        out += reg_line(f"_{suffix}mieru",
                        f"name: {host.name}_{suffix}mieru, type: mieru, server: {srv}, port: {p.mieru_port}, transport: TCP, username: direct, password: {p.v2_uuid}{tp}, handshake-mode: HANDSHAKE_NO_WAIT")
        out += reg_line(f"_{suffix}hy2",
                        f"name: {host.name}_{suffix}hy2, type: hysteria2, server: {srv}, port: {p.hysteria2_port}, password: {p.v2_uuid}, skip-cert-verify: true, client-fingerprint: chrome")
    if p.warp_uuid:
        out += reg_line(f"_{suffix}mieru_warp",
                        f"name: {host.name}_{suffix}mieru_warp, type: mieru, server: {srv}, port: {p.mieru_port}, transport: TCP, username: warp, password: {p.warp_uuid}{tp}, handshake-mode: HANDSHAKE_NO_WAIT")
        out += reg_line(f"_{suffix}hy2_warp",
                        f"name: {host.name}_{suffix}hy2_warp, type: hysteria2, server: {srv}, port: {p.hysteria2_port}, password: {p.warp_uuid}, skip-cert-verify: true, client-fingerprint: chrome")
    return out


def xhttp_register():
    if not (p.xhttp_port and p.xhttp_domain):
        return ""
    out = ""
    variants = []
    if not p.warp_only_sub:
        variants.append(("xhttp", p.v2_uuid, "h2", p.xhttp_mode))
        variants.append(("xhttp_h3", p.v2_uuid, "h3", "auto"))
    if p.warp_uuid:
        variants.append(("xhttp_warp", p.warp_uuid, "h2", p.xhttp_mode))
        variants.append(("xhttp_warp_h3", p.warp_uuid, "h3", "auto"))
    for node, uuid, alpn, mode in variants:
        out += reg_line(f"_{node}",
                        f"name: {host.name}_{node}, type: vless, server: {p.xhttp_domain}, port: 443, uuid: {uuid}, encryption: '', network: xhttp, tls: true, udp: true, servername: {p.xhttp_domain}, client-fingerprint: chrome, alpn: [{alpn}], xhttp-opts: {{path: /{p.xhttp_path}, host: {p.xhttp_domain}, mode: {mode}}}")
    return "\n" + out


register_script = "#!/bin/bash\n\n"
if p.ipv4_sub:
    register_script += (
        "SELF_PUBLIC_IP=$(dig -4 @ns1.google.com o-o.myaddr.l.google.com TXT +short | tr -d '\"')\n"
        'if [ -n "$SELF_PUBLIC_IP" ]; then\n'
        f'{family_register("", "SELF_PUBLIC_IP")}fi\n\n'
    )
if p.ipv6_sub:
    register_script += (
        "SELF_PUBLIC_IPV6=$(dig -6 @ns1.google.com o-o.myaddr.l.google.com TXT +short | tr -d '\"')\n"
        'if [ -n "$SELF_PUBLIC_IPV6" ]; then\n'
        f'{family_register("v6_", "SELF_PUBLIC_IPV6")}fi\n'
    )
register_script += xhttp_register()

files.put(
    name="Put mihomo register script",
    src=StringIO(register_script),
    dest=REGISTER,
    mode="755",
)

server.crontab(
    name="Set up mihomo registration cron",
    command=REGISTER,
    minute="*/5",
)

service_content = """[Unit]
Description=mihomo proxy server
After=network.target

[Service]
ExecStart=/opt/mihomo/mihomo -d /opt/mihomo
Restart=on-failure
RestartSec=5
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
"""

files.put(
    name="Put mihomo systemd service",
    src=StringIO(service_content),
    dest="/etc/systemd/system/mihomo.service",
)

systemd.service(
    name="Enable and start mihomo",
    service="mihomo",
    running=True,
    enabled=True,
    daemon_reload=True,
    restarted=config.changed,
)
